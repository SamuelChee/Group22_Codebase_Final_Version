"""Prove real stdio discovery/invocation with one approved fictional local ticket."""
import argparse
from contextlib import closing, contextmanager
import hashlib
from importlib.metadata import version
import json
import os
from pathlib import Path
from queue import Empty, Queue
import sqlite3
import subprocess
import sys
from threading import Thread
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mcp.types import JSONRPCMessage, LATEST_PROTOCOL_VERSION
from support import store, ticket_core


class ProtocolProcess:
    """Independent JSON-RPC client: retain every stdout line and await child exit."""

    def __init__(self, directory: Path, label: str, environment: dict[str, str], evidence: dict):
        self.directory, self.label, self.environment, self.evidence = directory, label, environment, evidence
        self.queue: Queue[str | None] = Queue()
        self.sequence = 0

    def _read(self):
        if self.process.stdout is None:
            raise RuntimeError('Missing protocol stdout pipe.')
        try:
            for line in self.process.stdout:
                self.queue.put(line)
        finally:
            self.queue.put(None)

    def __enter__(self):
        self.stderr = (self.directory / (self.label + '-stderr.txt')).open('x', encoding='utf-8')
        self.stdout = (self.directory / (self.label + '-stdout.jsonl')).open('x', encoding='utf-8')
        command = [sys.executable, '-u', str(store.ROOT / 'support' / 'mcp_server.py')]
        try:
            self.process = subprocess.Popen(command, cwd=store.ROOT, env=self.environment,
                                            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                            stderr=self.stderr, text=True, encoding='utf-8')
        except OSError:
            self.stderr.close()
            self.stdout.close()
            raise
        self.evidence.update(command=command, pid=self.process.pid, transport='stdio',
                             stdout_path=str(self.directory / (self.label + '-stdout.jsonl')),
                             stderr_path=str(self.directory / (self.label + '-stderr.txt')))
        self.reader = Thread(target=self._read, daemon=True)
        self.reader.start()
        return self

    def send(self, message: dict):
        if self.process.stdin is None:
            raise RuntimeError('Missing protocol stdin pipe.')
        self.process.stdin.write(json.dumps(message) + '\n')
        self.process.stdin.flush()

    def request(self, method: str, params: dict) -> dict:
        self.sequence += 1
        self.send({'jsonrpc': '2.0', 'id': self.sequence, 'method': method, 'params': params})
        while True:
            try:
                line = self.queue.get(timeout=45)
            except Empty as exc:
                raise TimeoutError('No MCP response within 45 seconds: ' + method) from exc
            if line is None:
                raise RuntimeError('MCP process closed stdout before responding to ' + method)
            self.stdout.write(line)
            self.stdout.flush()
            JSONRPCMessage.model_validate_json(line)
            message = json.loads(line)
            if 'id' not in message and 'method' in message:
                continue
            if message.get('id') != self.sequence:
                raise ValueError('MCP response ID did not match the outstanding request.')
            if 'error' in message:
                raise RuntimeError('MCP protocol error: ' + json.dumps(message['error']))
            if not isinstance(message.get('result'), dict):
                raise ValueError('MCP response is missing its structured result.')
            return message['result']

    def initialize(self):
        result = self.request('initialize', {
            'protocolVersion': LATEST_PROTOCOL_VERSION, 'capabilities': {},
            'clientInfo': {'name': 'SmartIT bounded transport proof', 'version': '1'}})
        self.evidence['initialize'] = result
        self.send({'jsonrpc': '2.0', 'method': 'notifications/initialized'})

    def __exit__(self, exc_type, exc_value, traceback):
        forced = False
        try:
            if self.process.stdin is not None:
                self.process.stdin.close()
            try:
                self.process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                forced = True
                self.process.kill()
                self.process.wait(timeout=10)
            self.reader.join(timeout=5)
            if self.reader.is_alive():
                raise RuntimeError('Protocol stdout reader did not finish after process exit.')
            while not self.queue.empty():
                line = self.queue.get_nowait()
                if line is not None:
                    self.stdout.write(line)
                    JSONRPCMessage.model_validate_json(line)
            self.evidence.update(returncode=self.process.returncode, forced_shutdown=forced,
                                 exited=self.process.poll() is not None)
            if exc_type is None and (forced or self.process.returncode != 0):
                raise RuntimeError('MCP process did not shut down cleanly.')
        finally:
            if self.process.stdout is not None:
                self.process.stdout.close()
            self.stdout.close()
            self.stderr.close()


def _environment(database: Path) -> dict[str, str]:
    # Do not forward provider credentials, approval capabilities, or tracing config.
    allowed = {'SYSTEMROOT', 'WINDIR', 'PATH', 'PATHEXT', 'COMSPEC', 'TEMP', 'TMP',
               'USERPROFILE', 'APPDATA', 'LOCALAPPDATA', 'HOMEDRIVE', 'HOMEPATH'}
    environment = {key: value for key, value in os.environ.items() if key.upper() in allowed}
    environment.update(SUPPORT_DB=str(database), SUPPORT_EMPLOYEE='emp-alex',
                       PYTHON_DOTENV_DISABLED='1', PYTHONIOENCODING='utf-8',
                       MODEL_CONFIG_SOURCE='sqlite', RETRIEVAL_BACKEND='lexical',
                       OBSERVABILITY_PROVIDER='none', LANGSMITH_TRACING='false')
    return environment


def _success(result: dict) -> dict:
    if result.get('isError'):
        raise ValueError('Tool returned an error: ' + json.dumps(result))
    data = result.get('structuredContent')
    if not isinstance(data, dict) or set(data) != {'ticket_id', 'status', 'created_at', 'action_id', 'replayed'}:
        raise ValueError('Tool did not return the revised structured ticket result.')
    return data


def run_proof(output_dir: Path, report_path: Path) -> dict:
    output_dir, report_path = output_dir.resolve(), report_path.resolve()
    if output_dir.exists() or report_path.exists():
        raise FileExistsError('Refusing to overwrite proof data or repeat a completed/partial run.')
    if version('fastmcp') != '3.4.11' or version('mcp') != '1.30.0':
        raise ValueError('Install the pinned MCP versions before running this proof.')
    output_dir.mkdir(parents=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    payload = ticket_core.TicketPayload(
        action_id=uuid.uuid4().hex, title='Fictional T09 printer demonstration',
        description='Newly authored fictional transport fixture: my own demo print job remains paused; '
                    'no troubleshooting action or real employee incident is claimed.',
        platform='Windows 11 (fictional fixture)',
        evidence_refs=[ticket_core.EvidenceReference(corpus_version='t09-fictional-v1',
                                                    doc_id='T09-fictional-print',
                                                    chunk_id='T09-fictional-print:0000')],
        corpus_version='t09-fictional-v1')
    arguments = payload.model_dump(mode='json')
    database = output_dir / 'transport.sqlite3'
    environment = _environment(database)
    report = {
        'purpose': 'User-approved T09 local simulated ticket transport/contract proof, not T10/T11 certification.',
        'created_at_utc': store.now(), 'state': 'running',
        'versions': {'fastmcp': version('fastmcp'), 'mcp': version('mcp')},
        'database': str(database), 'fictional_payload': arguments, 'processes': [],
        'limitations': ['No LLM/provider calls, held-out data, or approved corpus passages used.',
                        'Evidence IDs are explicitly fictional contract fixtures, not a corpus/retrieval check.',
                        'New core tickets use mcp_tickets; legacy portal tickets/approval remain unchanged.',
                        'New drafting/review UI and full workflow/restart/concurrency certification remain T10/T11.']}

    def save():
        report_path.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')

    @contextmanager
    def session(label, env):
        evidence = {'label': label}
        report['processes'].append(evidence)
        try:
            with ProtocolProcess(output_dir, label, env, evidence) as process:
                process.initialize()
                save()
                yield process
        finally:
            save()

    with report_path.open('x', encoding='utf-8') as handle:
        json.dump(report, handle, indent=2)
    try:
        with session('unapproved', environment) as process:
            catalog = process.request('tools/list', {})
            tools = catalog.get('tools')
            if not isinstance(tools, list):
                raise ValueError('tools/list did not return a tool catalog.')
            report['discovery'] = catalog
            core = next((tool for tool in tools if tool['name'] == 'create_ticket'), None)
            if core is None or set(core['inputSchema']['properties']) != set(arguments):
                raise ValueError('Discovered core tool does not match the revised six-field input contract.')
            denied = process.request('tools/call', {'name': 'create_ticket', 'arguments': arguments})
            report['unapproved_result'] = denied
            if not denied.get('isError'):
                raise ValueError('Unapproved tool invocation was not rejected.')
        with closing(sqlite3.connect(database)) as db:
            if db.execute('SELECT COUNT(*) FROM mcp_tickets').fetchone()[0] != 0:
                raise ValueError('Unapproved invocation persisted a ticket.')
        approved = dict(environment, SUPPORT_APPROVED_TICKET=ticket_core.approval_digest('emp-alex', payload))
        with session('approved', approved) as process:
            first = _success(process.request('tools/call', {'name': 'create_ticket', 'arguments': arguments}))
            report['created'] = first
            if first['replayed'] or first['action_id'] != payload.action_id:
                raise ValueError('First approved invocation was not a new ticket for this action.')
            replay = _success(process.request('tools/call', {'name': 'create_ticket', 'arguments': arguments}))
            report['same_process_replay'] = replay
            if not replay['replayed'] or replay['ticket_id'] != first['ticket_id']:
                raise ValueError('Repeated identical invocation did not return the original ticket.')
            changed = dict(arguments, title='Unapproved changed fictional title')
            denied = process.request('tools/call', {'name': 'create_ticket', 'arguments': changed})
            report['changed_payload_result'] = denied
            if not denied.get('isError'):
                raise ValueError('Changed payload reused the original approval.')
        with session('reopened', approved) as process:
            replay = _success(process.request('tools/call', {'name': 'create_ticket', 'arguments': arguments}))
            report['reopened_replay'] = replay
            if not replay['replayed'] or replay['ticket_id'] != first['ticket_id']:
                raise ValueError('A fresh server did not retain the persisted action/ticket.')
        with closing(sqlite3.connect(database)) as db:
            db.row_factory = sqlite3.Row
            rows = [dict(row) for row in db.execute('SELECT * FROM mcp_tickets')]
            legacy_count = db.execute('SELECT COUNT(*) FROM tickets').fetchone()[0]
        if len(rows) != 1 or legacy_count != 0:
            raise ValueError('Expected exactly one simulated core ticket and zero legacy tickets.')
        row = rows[0]
        if (row['payload_json'] != ticket_core.canonical_payload(payload)
                or row['payload_hash'] != hashlib.sha256(row['payload_json'].encode('utf-8')).hexdigest()
                or row['ticket_id'] != first['ticket_id']):
            raise ValueError('Independent SQLite readback did not match the exact approved payload/result.')
        report.update(persisted_rows=rows, legacy_ticket_count=legacy_count, state='passed')
    except Exception as exc:
        report.update(state='failed', failure={'type': type(exc).__name__, 'message': str(exc)})
        raise
    finally:
        save()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    parser.add_argument('--authorize-fictional-ticket', action='store_true', required=True)
    args = parser.parse_args()
    report = run_proof(args.output_dir, args.report)
    print('T09:', report['state'], '| discovered', len(report['discovery']['tools']),
          'tools | one persisted simulated ticket | all three subprocesses exited')


if __name__ == '__main__':
    main()
