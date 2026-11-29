"""Opt-in synthetic-demo traces; all LangSmith I/O runs off the request thread."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, is_dataclass
from datetime import datetime, timezone
from functools import wraps
import json
import logging
import os
from queue import Empty, Full, Queue
from threading import Lock, Thread
from time import monotonic, sleep
from typing import Literal
from urllib.parse import urlsplit
from uuid import uuid4

from langsmith import Client, tracing_context
from pydantic import BaseModel
from urllib3.util.retry import Retry

RunType = Literal['chain', 'llm', 'tool', 'retriever']
LOGGER = logging.getLogger(__name__)
_current: ContextVar = ContextVar('enhanced_demo_span', default=None)
_exporter = None
_exporter_lock = Lock()
_setup_warning = None


@dataclass(frozen=True)
class Settings:
    api_key: str
    project: str
    endpoint: str
    workspace: str | None


def configuration() -> tuple[Settings | None, str | None]:
    # LANGCHAIN_TRACING=true is the removed V1 SDK tracer, not our on-switch.
    legacy = os.getenv('LANGCHAIN_TRACING', '').strip().lower()
    if legacy in ('false', '0'):
        return None, None
    if legacy:
        return None, 'Unset LANGCHAIN_TRACING; use SMARTIT_ENHANCED_TRACING=true. The SDK V1 tracer is unsupported.'
    flag = os.getenv('SMARTIT_ENHANCED_TRACING', 'false')
    flag = flag.strip().lower()
    if flag in ('false', '0', ''):
        return None, None
    if flag not in ('true', '1'):
        return None, 'Invalid tracing switch; use true or false.'
    key = os.getenv('LANGSMITH_API_KEY', '').strip()
    project = os.getenv('LANGSMITH_PROJECT', 'smartit-enhanced-demo').strip()
    endpoint = os.getenv('LANGSMITH_ENDPOINT', 'https://api.smith.langchain.com').strip().rstrip('/')
    try:
        parsed = urlsplit(endpoint)
        hostname = parsed.hostname
    except ValueError:
        return None, 'LANGSMITH_ENDPOINT is invalid.'
    if not key:
        return None, 'LANGSMITH_API_KEY is missing; Enhanced tracing is unavailable.'
    if not project:
        return None, 'LANGSMITH_PROJECT must be nonempty.'
    if (parsed.scheme != 'https' or not hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment):
        return None, 'LANGSMITH_ENDPOINT must be an HTTPS URL without credentials, query or fragment.'
    return Settings(key, project, endpoint, os.getenv('LANGSMITH_WORKSPACE_ID') or None), None


def _json_default(value):
    if isinstance(value, BaseModel):
        return value.model_dump(mode='json')
    if is_dataclass(value) and not isinstance(value, type):
        return asdict(value)
    raise TypeError('Unsupported trace value: ' + type(value).__name__)


def _snapshot(value: dict) -> dict:
    return json.loads(json.dumps(value, default=_json_default, ensure_ascii=True))


def _http_status(exc: Exception) -> int | None:
    seen = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        response = getattr(current, 'response', None)
        code = getattr(response, 'status_code', None)
        if type(code) is int:
            return code
        current = current.__cause__ or current.__context__
    return None


def failure_reason(exc: Exception) -> str:
    """Expose only HTTP status and exception types, never server bodies or keys."""
    code = _http_status(exc)
    if code is not None:
        guidance = {
                400: 'Trace request rejected. Check the trace schema and workspace configuration.',
                401: 'Authentication rejected. Check the API key and regional endpoint.',
                403: 'Access denied. Check API-key permissions, workspace access and regional endpoint.',
                404: 'Endpoint or resource not found. Check the deployment endpoint.',
                413: 'Trace payload is too large.',
                429: 'Rate limit or quota reached. Check LangSmith usage limits.',
        }.get(code, 'LangSmith service returned an error.' if code >= 500 else 'Request rejected.')
        return f'HTTP {code}: {guidance}'
    return type(exc).__name__


class Exporter:
    """Bounded, best-effort delivery. Dropped exports never retry app operations."""

    def __init__(self, settings: Settings, *, client_factory=Client, capacity: int = 16):
        self.settings = settings
        self._factory = client_factory
        self._queue: Queue = Queue(maxsize=capacity)
        self._lock = Lock()
        self._closed = False
        self._sent = 0
        self._dropped = 0
        self._error = None
        self._urls: dict[str, str] = {}
        self._worker = Thread(target=self._run, name='smartit-langsmith-export', daemon=True)
        self._worker.start()

    def _warning(self, message: str):
        with self._lock:
            self._error = message
        LOGGER.warning('%s', message)

    def enqueue(self, runs: list[dict]) -> bool:
        try:
            if self._closed:
                raise Full
            self._queue.put_nowait(runs)
            return True
        except Full:
            with self._lock:
                self._dropped += 1
            self._warning('LangSmith export queue unavailable/full; a trace was dropped. Local operations continue.')
            return False

    def snapshot(self) -> dict:
        with self._lock:
            return {'sent': self._sent, 'dropped': self._dropped, 'pending': self._queue.unfinished_tasks,
                    'warning': self._error, 'urls': dict(self._urls)}

    def close(self):
        self._closed = True

    def _read_exported_run(self, client, run_id):
        # Accepted writes can take several seconds to become queryable.
        for delay in (1, 2, 4):
            try:
                return client.read_run(run_id)
            except Exception as exc:
                if _http_status(exc) != 404:
                    raise
                sleep(delay)
        return client.read_run(run_id)

    def _run(self):
        client = None
        retry_after = 0.0
        try:
            while not self._closed or not self._queue.empty():
                try:
                    runs = self._queue.get(timeout=0.1)
                except Empty:
                    continue
                try:
                    if monotonic() < retry_after:
                        with self._lock:
                            self._dropped += 1
                        self._warning('LangSmith export paused after a failure; a trace was dropped. Local operations continue.')
                        continue
                    if client is None:
                        client = self._factory(
                            api_url=self.settings.endpoint, api_key=self.settings.api_key,
                            workspace_id=self.settings.workspace, auto_batch_tracing=False,
                            timeout_ms=(1000, 1000), retry_config=Retry(total=0),
                            omit_traced_runtime_info=True, tracing_sampling_rate=1.0,
                            tracing_mode='langsmith', otel_enabled=False)
                    for run in runs:
                        client.create_run(**run)
                    with self._lock:
                        self._sent += 1
                        self._error = None
                    try:
                        root = self._read_exported_run(client, runs[0]['id'])
                        url = client.get_run_url(run=root)
                        with self._lock:
                            self._urls[str(runs[0]['id'])] = url
                            if len(self._urls) > 100:
                                self._urls.pop(next(iter(self._urls)))
                    except Exception as exc:
                        reason = ('HTTP 404: Trace resource remains unavailable after bounded lookup. '
                                  'Check the project in LangSmith.'
                                  if _http_status(exc) == 404 else failure_reason(exc))
                        self._warning('LangSmith trace sent, but its dashboard link could not be resolved (' +
                                      reason + ').')
                except Exception as exc:
                    retry_after = monotonic() + 10
                    with self._lock:
                        self._dropped += 1
                    self._warning('LangSmith export failed (' + failure_reason(exc) +
                                  '); trace may be incomplete. Local operations continue.')
                finally:
                    self._queue.task_done()
        finally:
            if client is not None:
                try:
                    client.close()
                except Exception as exc:
                    self._warning('LangSmith exporter cleanup failed (' + type(exc).__name__ + ').')


def _get_exporter(settings: Settings) -> Exporter:
    global _exporter
    with _exporter_lock:
        if _exporter is None or _exporter.settings != settings:
            if _exporter is not None:
                _exporter.close()
            _exporter = Exporter(settings)
        return _exporter


def status() -> dict:
    settings, warning = configuration()
    result = {'enabled': settings is not None, 'project': settings.project if settings else None,
              'warning': warning or (_setup_warning if settings else None),
              'sent': 0, 'dropped': 0, 'pending': 0, 'urls': {}}
    if settings and _exporter is not None and _exporter.settings == settings:
        result.update(_exporter.snapshot())
    return result


class Span:
    def __init__(self, name: str, inputs: dict, run_type: RunType, *,
                 settings: Settings | None = None, parent=None, metadata: dict | None = None):
        self.enabled = settings is not None or parent is not None
        self.settings = settings if settings is not None else parent.settings if parent else None
        self.runs = parent.runs if parent else []
        self.run = None
        if not self.enabled:
            return
        stamp = datetime.now(timezone.utc)
        run_id = uuid4()
        order = stamp.strftime('%Y%m%dT%H%M%S%fZ') + str(run_id)
        self.run = {
            'id': run_id, 'name': name, 'run_type': run_type, 'start_time': stamp,
            'inputs': _snapshot(inputs), 'project_name': self.settings.project,
            'trace_id': parent.run['trace_id'] if parent else run_id,
            'dotted_order': parent.run['dotted_order'] + '.' + order if parent else order,
            'extra': {'metadata': _snapshot({
                **(parent.run['extra']['metadata'] if parent else {}), **(metadata or {})})},
            'tags': ['smartit', 'enhanced', 'synthetic-demo'],
        }
        if parent:
            self.run['parent_run_id'] = parent.run['id']
        self.runs.append(self.run)

    def reference(self) -> dict | None:
        return {'run_id': str(self.run['trace_id']), 'project': self.settings.project} if self.run else None

    def metadata(self, value: dict):
        if self.run is not None:
            self.run['extra']['metadata'].update(_snapshot(value))

    def output(self, value: dict):
        if self.run is not None:
            try:
                self.run.setdefault('outputs', {}).update(_snapshot(value))
            except (TypeError, ValueError, OverflowError) as exc:
                self.fail('trace_serialization_' + type(exc).__name__)
                LOGGER.warning('LangSmith output serialization failed (%s); local operations continue.', type(exc).__name__)

    def fail(self, code: str):
        if self.run is not None:
            self.run['error'] = code

    def finish(self):
        if self.run is not None:
            self.run['end_time'] = datetime.now(timezone.utc)


@contextmanager
def span(name: str, inputs: dict | None = None, *, run_type: RunType = 'chain',
         metadata: dict | None = None):
    parent = _current.get()
    with tracing_context(enabled=False, parent=False):
        try:
            current = Span(name, inputs or {}, run_type, parent=parent, metadata=metadata)
        except (TypeError, ValueError, OverflowError) as exc:
            LOGGER.warning('LangSmith input serialization failed (%s); local operations continue.', type(exc).__name__)
            current = Span(name, {}, run_type)
        token = _current.set(current if current.enabled else None)
        try:
            yield current
        except BaseException as exc:
            current.fail(type(exc).__name__)
            raise
        finally:
            current.finish()
            _current.reset(token)


@contextmanager
def operation(name: str, inputs: dict, *, enabled: bool = True, metadata: dict | None = None):
    global _setup_warning
    settings, warning = configuration() if enabled else (None, None)
    if warning:
        LOGGER.warning('%s', warning)
    with tracing_context(enabled=False, parent=False):
        try:
            root = Span(name, inputs if settings else {}, 'chain', settings=settings, metadata=metadata)
        except (TypeError, ValueError, OverflowError) as exc:
            _setup_warning = 'LangSmith root serialization failed (' + type(exc).__name__ + '). Local operations continue.'
            LOGGER.warning('%s', _setup_warning)
            root = Span(name, {}, 'chain')
            settings = None
        token = _current.set(root if root.enabled else None)
        try:
            yield root
        except BaseException as exc:
            root.fail(type(exc).__name__)
            raise
        finally:
            root.finish()
            _current.reset(token)
            if settings:
                try:
                    _get_exporter(settings).enqueue(root.runs)
                except Exception as exc:
                    _setup_warning = 'LangSmith exporter unavailable (' + type(exc).__name__ + '). Local operations continue.'
                    LOGGER.warning('%s', _setup_warning)


def traced(name: str):
    """Instrument explicit synchronous workflow actions, only inside a demo root."""
    def decorate(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            with span(name) as current:
                result = function(*args, **kwargs)
                current.output({'result': result})
                return result
        return wrapped
    return decorate


def annotate(value: dict):
    current = _current.get()
    if current is not None:
        current.metadata(value)


def record_output(value: dict):
    current = _current.get()
    if current is not None:
        current.output(value)


def event(name: str, value: dict):
    current = _current.get()
    if current is not None and current.run is not None:
        current.run.setdefault('events', []).append({
            'name': name, 'time': datetime.now(timezone.utc).isoformat(), 'kwargs': _snapshot(value)})
