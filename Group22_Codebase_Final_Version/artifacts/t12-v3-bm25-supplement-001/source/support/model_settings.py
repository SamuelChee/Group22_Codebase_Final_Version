"""Chat and embedding model selection, including OpenAI-compatible endpoints.

Configuration uses SQLite by default, or environment variables when explicitly
selected. API keys are never logged and are masked in the UI.
"""
import json
import os
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from httpx import AsyncClient

from support import store

PROVIDERS = ('ollama', 'openai')
PROVIDER_LABELS = {'ollama': 'Ollama (local)', 'openai': 'OpenAI-compatible API'}
DEFAULT_OPENAI_BASE = 'https://api.openai.com/v1'
DEFAULT_OLLAMA_BASE = 'http://127.0.0.1:11434'
LIMITS = {'model': 200, 'base_url': 400, 'api_key': 400}


def provider_label(provider, base_url='', display_name=''):
    if display_name.strip():
        return display_name.strip()
    if provider == 'openai' and base_url:
        return 'API · ' + (urlsplit(base_url).hostname or 'Unknown endpoint')
    return PROVIDER_LABELS.get(provider, provider or 'Unavailable')


def _ollama_base():
    return (os.getenv('OLLAMA_BASE_URL') or DEFAULT_OLLAMA_BASE).rstrip('/')


def config_source():
    source = (os.getenv('MODEL_CONFIG_SOURCE') or 'sqlite').strip().lower()
    if source not in ('sqlite', 'environment'):
        raise ValueError('MODEL_CONFIG_SOURCE must be sqlite or environment.')
    return source


def defaults():
    if config_source() == 'environment':
        chat_provider = os.getenv('CHAT_PROVIDER', '').strip().lower()
        embedding_provider = os.getenv('EMBEDDING_PROVIDER', '').strip().lower()
        if chat_provider not in PROVIDERS or embedding_provider not in PROVIDERS:
            raise ValueError('Model providers must be ollama or openai.')
        chat_model = os.getenv('CHAT_MODEL', '').strip()
        embedding_model = os.getenv('EMBEDDING_MODEL', '').strip()
        if not chat_model or not embedding_model:
            raise ValueError('CHAT_MODEL and EMBEDDING_MODEL must be set in the environment.')
        return {'chat_provider': chat_provider,
                'chat_provider_label': os.getenv('CHAT_PROVIDER_LABEL', '').strip(),
                'chat_model': chat_model,
                'chat_base_url': (os.getenv('CHAT_BASE_URL') or (_ollama_base() if chat_provider == 'ollama' else '')).strip().rstrip('/'),
                'chat_api_key': os.getenv('CHAT_API_KEY', '').strip(),
                'embedding_provider': embedding_provider,
                'embedding_model': embedding_model,
                'embedding_base_url': (os.getenv('EMBEDDING_BASE_URL') or (_ollama_base() if embedding_provider == 'ollama' else '')).strip().rstrip('/'),
                'embedding_api_key': os.getenv('EMBEDDING_API_KEY', '').strip()}
    return {'chat_provider': 'ollama',
            'chat_provider_label': '',
            'chat_model': os.getenv('SUPPORT_MODEL', 'gemma4:latest'),
            'chat_base_url': _ollama_base(),
            'chat_api_key': '',
            'embedding_provider': 'ollama',
            'embedding_model': os.getenv('EMBEDDING_MODEL', 'nomic-embed-text'),
            'embedding_base_url': _ollama_base(),
            'embedding_api_key': ''}


def _read():
    try:
        with store.connection() as db:
            return {row['key']: row['value'] for row in db.execute('SELECT key, value FROM model_settings')}
    except Exception:
        return {}


def get():
    values = defaults()
    if config_source() == 'environment':
        return values
    saved = _read()
    for key in values:
        if key in saved:
            values[key] = saved[key]
    return values


def masked(values=None):
    values = dict(values or get())
    for key in ('chat_api_key', 'embedding_api_key'):
        values[key] = '••••••••' if values.get(key) else ''
    return values


def _validate(provider, model, base_url, api_key):
    problems = []
    if provider not in PROVIDERS:
        problems.append('Choose Ollama or an OpenAI-compatible endpoint.')
    model = (model or '').strip()
    if not model or len(model) > LIMITS['model']:
        problems.append('Provide a model name (1–200 characters).')
    base_url = (base_url or '').strip().rstrip('/')
    if provider == 'openai':
        if not base_url.startswith(('http://', 'https://')):
            problems.append('The endpoint must start with http:// or https://.')
        elif len(base_url) > LIMITS['base_url']:
            problems.append('The endpoint is too long.')
    elif base_url and not base_url.startswith(('http://', 'https://')):
        problems.append('The Ollama endpoint must start with http:// or https://.')
    if len(api_key or '') > LIMITS['api_key']:
        problems.append('The API key is too long.')
    if problems:
        raise ValueError(' '.join(problems))
    return model, base_url


def _write(values):
    if config_source() == 'environment':
        raise ValueError('Model configuration is controlled by the environment; edit the environment and restart.')
    stamp = store.now()
    with store.connection() as db:
        for key, value in values.items():
            db.execute('INSERT INTO model_settings (key, value, updated_at) VALUES (?,?,?) '
                       'ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at',
                       (key, str(value), stamp))
    store.record_event('Models', 'save_settings', detail=', '.join(sorted(values)))


def save_chat(provider, model, base_url, api_key=None, *, provider_display_name=''):
    model, base_url = _validate(provider, model, base_url, api_key)
    if len(provider_display_name.strip()) > 100:
        raise ValueError('Provider display name must be at most 100 characters.')
    values = {'chat_provider': provider, 'chat_provider_label': provider_display_name.strip(),
              'chat_model': model, 'chat_base_url': base_url or _ollama_base()}
    if api_key is not None:
        values['chat_api_key'] = api_key.strip()
    _write(values)
    return get()


def save_embedding(provider, model, base_url, api_key=None):
    model, base_url = _validate(provider, model, base_url, api_key)
    values = {'embedding_provider': provider, 'embedding_model': model, 'embedding_base_url': base_url or _ollama_base()}
    if api_key is not None:
        values['embedding_api_key'] = api_key.strip()
    _write(values)
    return get()


def chat(values=None):
    values = values or get()
    return {'provider': values['chat_provider'], 'model': values['chat_model'],
            'provider_label': provider_label(values['chat_provider'], values['chat_base_url'],
                                             values.get('chat_provider_label', '')),
            'base_url': values['chat_base_url'], 'api_key': values['chat_api_key']}


def embedding(values=None):
    values = values or get()
    return {'provider': values['embedding_provider'], 'model': values['embedding_model'],
            'base_url': values['embedding_base_url'], 'api_key': values['embedding_api_key']}


def _validate_connection(settings):
    _validate(settings['provider'], settings['model'], settings['base_url'], settings['api_key'])
    if config_source() == 'environment' and settings['provider'] == 'openai' and not settings['api_key']:
        raise ValueError('Provide an API key in the environment for the OpenAI-compatible provider.')


def build_chat_model(values=None, *, max_retries=None, http_async_client: AsyncClient | None = None,
                     ollama_async_client_kwargs: dict | None = None):
    settings = chat(values)
    _validate_connection(settings)
    if settings['provider'] == 'openai':
        from langchain_openai import ChatOpenAI
        return ChatOpenAI(model=settings['model'], base_url=settings['base_url'],
                          api_key=settings['api_key'] or 'not-required', temperature=0, timeout=180,
                          **({'max_retries': max_retries} if max_retries is not None else {}),
                          **({'http_async_client': http_async_client} if http_async_client is not None else {}))
    from langchain_ollama import ChatOllama
    return ChatOllama(model=settings['model'], base_url=settings['base_url'] or _ollama_base(),
                      temperature=0, reasoning=False, num_ctx=8192, num_predict=3000,
                      client_kwargs={'timeout': 180},
                      async_client_kwargs={'timeout': 180, **(ollama_async_client_kwargs or {})})


def build_embeddings(values=None):
    settings = embedding(values)
    _validate_connection(settings)
    if settings['provider'] == 'openai':
        from langchain_openai import OpenAIEmbeddings
        return OpenAIEmbeddings(model=settings['model'], base_url=settings['base_url'],
                                api_key=settings['api_key'] or 'not-required')
    from langchain_ollama import OllamaEmbeddings
    return OllamaEmbeddings(model=settings['model'], base_url=settings['base_url'] or _ollama_base())


def _request(url, headers=None, payload=None, timeout=10):
    data = json.dumps(payload).encode('utf-8') if payload is not None else None
    request = urllib.request.Request(url, data=data, headers=headers or {},
                                     method='POST' if data is not None else 'GET')
    started = time.perf_counter()
    with urllib.request.urlopen(request, timeout=timeout) as response:
        body = json.load(response)
    return body, round((time.perf_counter() - started) * 1000, 1)


def probe(target='chat', values=None):
    """Bounded health test: reach the endpoint and confirm the model answers."""
    settings = chat(values) if target == 'chat' else embedding(values)
    provider, model = settings['provider'], settings['model']
    base = (settings['base_url'] or (_ollama_base() if provider == 'ollama' else '')).rstrip('/')
    result = {'target': target, 'provider': provider, 'model': model, 'endpoint': base,
              'ok': False, 'detail': '', 'latency_ms': None, 'models': []}
    headers = {'Content-Type': 'application/json'}
    if settings['api_key']:
        headers['Authorization'] = 'Bearer ' + settings['api_key']
    try:
        _validate_connection(settings)
        if provider == 'ollama':
            body, latency = _request(base + '/api/tags')
            names = [item.get('name', '') for item in body.get('models', [])]
            available = model in names or (':' not in model and model + ':latest' in names)
            result.update(latency_ms=latency, models=names[:12])
            if available:
                result.update(ok=True, detail=f'{model} is installed and the endpoint responded.')
            else:
                result['detail'] = f'Endpoint responded, but {model} is not installed.'
        else:
            body, latency = _request(base + '/models', headers)
            ids = [item.get('id', '') for item in body.get('data', [])]
            result.update(models=ids[:12])
            call = ({'model': model, 'messages': [{'role': 'user', 'content': 'ping'}], 'max_tokens': 128}
                    if target == 'chat' else {'model': model, 'input': 'ping'})
            path = '/chat/completions' if target == 'chat' else '/embeddings'
            reply, call_latency = _request(base + path, headers, call)
            if target == 'chat':
                choices = reply.get('choices', [])
                message = choices[0].get('message', {}) if choices and isinstance(choices[0], dict) else {}
                content = message.get('content') if isinstance(message, dict) else None
                if not isinstance(content, str) or not content.strip():
                    raise ValueError('Chat endpoint returned no answer text.')
            result.update(ok=True, latency_ms=call_latency,
                          detail=f'Endpoint answered a test {target} request with {model}.')
    except ValueError as exc:
        result['detail'] = str(exc)
    except urllib.error.HTTPError as exc:
        result['detail'] = f'Endpoint returned HTTP {exc.code}. Check the model name, endpoint path, and API key.'
    except urllib.error.URLError as exc:
        result['detail'] = f'Endpoint unreachable ({exc.reason}).'
    except Exception as exc:
        result['detail'] = f'Health test failed ({type(exc).__name__}).'
    store.record_event('Models', 'health_test', 'ok' if result['ok'] else 'error',
                       result['latency_ms'], detail=f'{target} · {provider}')
    return result
