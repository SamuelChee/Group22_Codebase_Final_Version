"""Bounded health probes. No shell execution, generation requests, or cloud tracing probes."""
import asyncio
import importlib.metadata
import json
import os
from time import perf_counter
from urllib.request import urlopen

from support import model_settings, rag, store
from support.content import list_articles


def model_inventory():
    base = (model_settings.chat()['base_url'] or model_settings.DEFAULT_OLLAMA_BASE).rstrip('/')
    with urlopen(base + '/api/tags', timeout=4) as response:
        return json.load(response).get('models', [])


def check_components(employee_id):
    results = []

    def add(component, status, detail, latency=None):
        results.append({'component': component, 'status': status, 'detail': detail,
                        'latency_ms': latency, 'checked_at': store.now()})

    add('Web application', 'healthy', 'Streamlit ' + importlib.metadata.version('streamlit') + ' is serving this portal.')
    add('Agent runtime', 'ready', 'LangChain ' + importlib.metadata.version('langchain') +
        '; Enhanced uses bounded application-controlled orchestration; POC uses its legacy tool loop. No inference.')
    started = perf_counter()
    try:
        with store.connection() as db:
            result = db.execute('PRAGMA quick_check').fetchone()[0]
        add('SQLite database', 'healthy' if result == 'ok' else 'error', 'Integrity check: ' + result,
            round((perf_counter()-started)*1000, 1))
    except Exception as exc:
        add('SQLite database', 'error', type(exc).__name__)

    models = None
    started = perf_counter()
    chat = model_settings.chat()
    model = chat['model']
    component = 'Ollama / chat model' if chat['provider'] == 'ollama' else 'Chat model (API)'
    try:
        if chat['provider'] == 'ollama':
            models = [m['name'] for m in model_inventory()]
            available = model in models or (':' not in model and model + ':latest' in models)
            add(component, 'healthy' if available else 'attention',
                f'{model}: {"installed" if available else "not installed"}. Available: ' + ', '.join(models),
                round((perf_counter()-started)*1000, 1))
        else:
            outcome = model_settings.probe('chat')
            add(component, 'healthy' if outcome['ok'] else 'attention',
                f"{model} at {chat['base_url']}: {outcome['detail']}", outcome.get('latency_ms'))
    except Exception as exc:
        add(component, 'error', f'Model endpoint could not be reached ({type(exc).__name__}).')

    started = perf_counter()
    try:
        from support.assistant import client_for, call

        async def probe():
            async with client_for(employee_id) as client:
                tools = await client.list_tools()
                await call(client, 'get_service_status', {'service_id': 'vpn'}, [])
                return [t.name for t in tools]

        async def bounded():
            return await asyncio.wait_for(probe(), timeout=20)

        names = asyncio.run(bounded())
        required = {'get_service_status', 'find_existing_ticket', 'create_ticket', 'create_support_ticket', 'prepare_support_ticket', 'update_support_ticket_draft', 'search_knowledge_base'}
        add('MCP server', 'healthy' if required.issubset(names) else 'attention',
            'Real stdio connection and read-only status call verified; ticket creation is not tested here. Tools: ' + ', '.join(names), round((perf_counter()-started)*1000, 1))
    except Exception as exc:
        add('MCP server', 'error', f'Connection or status probe failed ({type(exc).__name__}).')

    try:
        articles = list_articles()
        public_count = sum(a['visibility'] == 'public' for a in articles)
        add('Knowledge store', 'healthy' if articles else 'attention',
            f'{len(articles)} published articles: {public_count} public, {len(articles)-public_count} internal.')
    except Exception as exc:
        add('Knowledge store', 'error', type(exc).__name__)

    try:
        settings = rag.get_settings()
        mode = settings['retrieval_mode']
        summary = (f"{rag.MODE_LABELS[mode]}; top_n={settings['top_k']}; "
                   f"chunk_size={settings['chunk_size']}; chunk_overlap={settings['chunk_overlap']}")
        if mode == 'lexical':
            started = perf_counter()
            from support.retrieval import search
            passages = search('VPN', backend='lexical')
            add('RAG retrieval', 'healthy', f'{summary}. Local BM25 lookup returned {len(passages)} passages.',
                round((perf_counter()-started)*1000, 1))
        else:
            add('RAG retrieval', 'ready', summary + '. Configured for vector retrieval; no embedding call is made by this probe.')
    except Exception as exc:
        settings = {'retrieval_mode': 'lexical', 'embedding_model': 'nomic-embed-text'}
        add('RAG retrieval', 'error', f'Retrieval configuration failed ({type(exc).__name__}).')

    mode = settings['retrieval_mode']
    embedding = settings['embedding_model']
    ready = rag.embedding_status(embedding)
    if mode == 'lexical':
        add('Embedding model', 'disabled', 'Not required by sparse retrieval. Select dense or hybrid to use it.')
    else:
        add('Embedding model', 'ready' if ready['available'] else 'attention', f'{embedding}: {ready["detail"]}.')
    try:
        index = rag.index_status('internal', rag.get_settings())
        if mode == 'lexical':
            add('Chroma vector index', 'disabled',
                f'Sparse retrieval is active. {len(index["collections"])} stored vector collection(s) are unused.')
        elif index['error']:
            add('Chroma vector index', 'error', index['error'])
        elif index['built']:
            add('Chroma vector index', 'ready', f'Collection {index["collection"]} holds {index["indexed_chunks"]} chunks.')
        else:
            add('Chroma vector index', 'attention',
                f'No collection for the current model/chunk settings yet ({index["expected_chunks"]} chunks expected). Build it in RAG settings.')
    except Exception as exc:
        add('Chroma vector index', 'error', type(exc).__name__)

    for row in results:
        if row['component'] in ('Knowledge store', 'RAG retrieval', 'Embedding model', 'Chroma vector index'):
            row['component'] = 'Legacy POC / ' + row['component']
    try:
        from support import enhanced_settings, versioned_kb
        runtime = enhanced_settings.get()
        bundle = versioned_kb.resolve_active(required=False)
        add('Enhanced runtime', 'ready', f"{runtime['retriever']}; top_n={runtime['top_k']}; "
            f"evidence_chars={runtime['max_context_chars']}; output_tokens={runtime['max_output_tokens']}; "
            f"local_context={runtime['local_context_tokens']}; citations={runtime['citation_style']}. No generation.")
        if bundle is None:
            add('Enhanced knowledge bundle', 'attention', 'No active bundle; original pinned V1 fallback is selected.')
        else:
            manifest = json.loads((bundle.directory / 'manifest.json').read_text(encoding='utf-8'))
            add('Enhanced knowledge bundle', 'ready',
                f"Verified {bundle.version}: {manifest['chunk_count']} chunks; both indexes match the bundle.")
            from support import dense_v1
            with urlopen(dense_v1.ENDPOINT + '/api/tags', timeout=4) as response:
                inventory = json.load(response).get('models', [])
            available = any(item.get('name') == dense_v1.MODEL and
                            item.get('digest') == dense_v1.MODEL_DIGEST for item in inventory)
            add('Enhanced pinned embeddings', 'ready' if available else 'attention',
                f'{dense_v1.MODEL}: pinned local digest {"matches" if available else "not available"}.')
    except Exception as exc:
        add('Enhanced configuration', 'error', type(exc).__name__)

    provider = (os.getenv('OBSERVABILITY_PROVIDER') or 'none').strip().lower()
    if provider not in ('none', 'langsmith'):
        add('Observability', 'error', 'Invalid OBSERVABILITY_PROVIDER configuration. Use none or langsmith.')
    enabled = provider == 'langsmith'
    missing = [key for key in ('LANGSMITH_API_KEY',) if not os.getenv(key)]
    detail = 'Disabled in configuration.' if not enabled else ('Missing: ' + ', '.join(missing) if missing else 'Credentials configured. Remote delivery has not been tested by this check.')
    add('Legacy POC LangSmith', 'disabled' if not enabled else ('attention' if missing else 'ready'), detail)
    from support import enhanced_tracing
    enhanced = enhanced_tracing.status()
    add('Enhanced LangSmith', 'attention' if enhanced['warning'] else (
        'ready' if enhanced['enabled'] else 'disabled'),
        enhanced['warning'] or ('Opt-in full-content tracing configured. This check does not test remote delivery.'
                               if enhanced['enabled'] else 'Enhanced cloud tracing is disabled; local traces remain active.'))
    store.record_event('Diagnostics', 'component_checks', 'error' if any(r['status'] == 'error' for r in results) else 'ok', detail=f'{len(results)} components checked')
    return results
