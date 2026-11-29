"""Retrieval configuration and index inspection for the RAG pipeline.

Settings are stored in SQLite so the Streamlit process and the stdio MCP
subprocess read exactly the same values. Environment variables only provide the
defaults; a saved value wins until it is reset. The embedding model itself is
configured in the Models workspace (``support.model_settings``).
"""
import json
import os
import re
import urllib.request
from hashlib import sha256

from support import model_settings, store

MODES = ('lexical', 'chroma', 'hybrid')
MODE_LABELS = {
    'lexical': 'Sparse · lexical BM25',
    'chroma': 'Dense · vector similarity',
    'hybrid': 'Hybrid · dense + sparse',
}
LIMITS = {'top_k': (1, 10), 'chunk_size': (200, 4000), 'chunk_overlap': (0, 600)}
MODEL_PATTERN = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._/@:-]{0,200}$')


def defaults():
    mode = (os.getenv('RETRIEVAL_BACKEND') or 'lexical').strip().lower()
    if mode not in MODES:
        mode = 'lexical'
    return {'retrieval_mode': mode, 'top_k': 3, 'chunk_size': 1000, 'chunk_overlap': 150}


def _rows():
    try:
        with store.connection() as db:
            values = {}
            for row in db.execute('SELECT key, value, updated_at FROM rag_settings'):
                values[row['key']] = row['value']
                values['updated_at'] = max(values.get('updated_at', ''), row['updated_at'])
            return values
    except Exception:
        return {}


def _coerce(values):
    base = defaults()
    merged, stamp = dict(base), ''
    for key, value in (values or {}).items():
        if key == 'updated_at':
            stamp = value
        elif key in base:
            merged[key] = value
    settings = {'retrieval_mode': merged['retrieval_mode'] if merged['retrieval_mode'] in MODES else base['retrieval_mode']}
    for key, (low, high) in LIMITS.items():
        try:
            value = int(merged[key])
        except (TypeError, ValueError):
            value = base[key]
        settings[key] = max(low, min(high, value))
    settings['updated_at'] = stamp
    settings['saved'] = bool(stamp)
    return settings


def get_settings():
    rows = _rows()
    settings = _coerce(rows)
    models = model_settings.get()
    settings['embedding_provider'] = models['embedding_provider']
    settings['embedding_model'] = models['embedding_model'] or rows.get('embedding_model') or 'nomic-embed-text'
    settings['embedding_base_url'] = models['embedding_base_url']
    settings['embedding_key_set'] = bool(models['embedding_api_key'])
    return settings


def validate(retrieval_mode, top_k, chunk_size, chunk_overlap, embedding_model):
    problems = []
    if retrieval_mode not in MODES:
        problems.append('Choose sparse, dense, or hybrid retrieval.')
    for label, value, key in [('Top-N passages', top_k, 'top_k'), ('Chunk size', chunk_size, 'chunk_size'),
                              ('Chunk overlap', chunk_overlap, 'chunk_overlap')]:
        low, high = LIMITS[key]
        try:
            number = int(value)
        except (TypeError, ValueError):
            problems.append(f'{label} must be a whole number between {low} and {high}.')
            continue
        if not low <= number <= high:
            problems.append(f'{label} must be between {low} and {high}.')
    try:
        if int(chunk_overlap) >= int(chunk_size):
            problems.append('Chunk overlap must be smaller than the chunk size.')
    except (TypeError, ValueError):
        pass
    model = (embedding_model or '').strip()
    if not model or not MODEL_PATTERN.match(model):
        problems.append('Embedding model must be an installed model name, for example nomic-embed-text.')
    if problems:
        raise ValueError(' '.join(problems))
    return model


def save_settings(retrieval_mode, top_k, chunk_size, chunk_overlap, embedding_model=None):
    current = model_settings.embedding()
    model = validate(retrieval_mode, top_k, chunk_size, chunk_overlap,
                     embedding_model or current['model'])
    stamp = store.now()
    values = [('retrieval_mode', retrieval_mode), ('top_k', int(top_k)), ('chunk_size', int(chunk_size)),
              ('chunk_overlap', int(chunk_overlap))]
    with store.connection() as db:
        for key, value in values:
            db.execute('INSERT INTO rag_settings (key, value, updated_at) VALUES (?,?,?) '
                       'ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at',
                       (key, str(value), stamp))
    if embedding_model and embedding_model.strip() != current['model']:
        model_settings.save_embedding(current['provider'], model, current['base_url'], None)
    store.record_event('Retrieval', 'save_settings',
                       detail=f'{retrieval_mode} · top_n={int(top_k)} · chunk={int(chunk_size)}/{int(chunk_overlap)}')
    return get_settings()


def reset_settings():
    with store.connection() as db:
        db.execute('DELETE FROM rag_settings')
    store.record_event('Retrieval', 'reset_settings', detail='Environment defaults restored')
    return get_settings()


def _split_block(block, size):
    if len(block) <= size:
        return [block]
    atoms, sentence = [], block
    for part in re.split(r'(?<=[.!?])\s+', block):
        part = part.strip()
        while len(part) > size:
            cut = part.rfind(' ', 0, size)
            cut = cut if cut > size // 2 else size
            atoms.append(part[:cut].strip())
            part = part[cut:].strip()
        if part:
            atoms.append(part)
    return [atom for atom in atoms if atom]


def _tail(tail):
    tail = tail.strip()
    if not tail:
        return ''
    cut = tail.find(' ')
    return tail[cut + 1:].strip() if cut != -1 else ''


def split_text(text, chunk_size=1000, chunk_overlap=150):
    """Paragraph-aware, deterministic chunking shared by every retrieval mode."""
    text = (text or '').replace('\r\n', '\n').strip()
    if not text:
        return []
    size = max(200, min(4000, int(chunk_size or 1000)))
    overlap = max(0, min(int(chunk_overlap or 0), size - 50))
    atoms = []
    for block in re.split(r'\n\s*\n', text):
        block = block.strip()
        if block:
            atoms.extend(_split_block(block, size))
    chunks, current = [], ''
    for atom in atoms:
        if not current:
            current = atom
        elif len(current) + 2 + len(atom) <= size:
            current += '\n\n' + atom
        else:
            chunks.append(current)
            tail = _tail(current[-overlap:]) if overlap else ''
            current = (tail + '\n\n' + atom).strip() if tail else atom
    if current:
        chunks.append(current)
    return chunks


def corpus_stats(audience='internal', settings=None):
    from support.content import list_articles
    settings = settings or get_settings()
    rows, total_chars = [], 0
    for article in list_articles(audience):
        count = len(split_text(article['body'], settings['chunk_size'], settings['chunk_overlap']))
        total_chars += len(article['body'])
        rows.append({'source': article['source'], 'title': article['title'], 'visibility': article['visibility'],
                     'characters': len(article['body']), 'chunks': count})
    return {'articles': rows, 'article_count': len(rows), 'chunk_count': sum(row['chunks'] for row in rows),
            'characters': total_chars}


def collection_name(audience, settings, articles):
    fingerprint = '|'.join([audience, settings.get('embedding_provider', 'ollama'), settings['embedding_model'],
                            str(settings['chunk_size']), str(settings['chunk_overlap'])] +
                           [a['source'] + ':' + sha256(a['body'].encode('utf-8')).hexdigest()[:10] for a in articles])
    return 'contoso-' + audience + '-' + sha256(fingerprint.encode('utf-8')).hexdigest()[:12]


def installed_models():
    base = (model_settings.embedding()['base_url'] or model_settings.DEFAULT_OLLAMA_BASE).rstrip('/')
    with urllib.request.urlopen(base + '/api/tags', timeout=4) as response:
        return [model.get('name', '') for model in json.load(response).get('models', [])]


def embedding_status(model=None):
    """Fast availability check; the Models workspace runs the full health test."""
    settings = model_settings.embedding()
    model = model or settings['model']
    provider = settings['provider']
    if provider == 'openai':
        configured = bool(settings['base_url'] and model)
        return {'available': configured, 'provider': provider, 'model': model,
                'detail': 'OpenAI-compatible embeddings endpoint configured' if configured
                          else 'Set an endpoint and model in the Models workspace.'}
    try:
        models = installed_models()
    except Exception as exc:
        return {'available': False, 'provider': provider, 'model': model, 'installed': [],
                'detail': f'Ollama is not reachable ({type(exc).__name__}).'}
    available = model in models or (':' not in model and model + ':latest' in models)
    detail = 'installed' if available else f'not installed — run: ollama pull {model}'
    return {'available': available, 'provider': provider, 'model': model, 'installed': models, 'detail': detail}


def _chroma_path():
    return str(store.ROOT / 'data' / 'chroma')


def index_status(audience='internal', settings=None):
    from support.content import list_articles
    settings = settings or get_settings()
    articles = list_articles(audience)
    stats = corpus_stats(audience, settings)
    status = {'audience': audience, 'collection': collection_name(audience, settings, articles),
              'expected_chunks': stats['chunk_count'], 'directory': _chroma_path(), 'collections': [],
              'built': False, 'indexed_chunks': 0, 'error': '', 'embedding': embedding_status(settings['embedding_model'])}
    try:
        import chromadb
        client = chromadb.PersistentClient(path=status['directory'])
        collections = client.list_collections()
    except Exception as exc:
        status['error'] = f'{type(exc).__name__}: {exc}'[:240]
        return status
    for item in collections:
        name = getattr(item, 'name', None) or str(item)
        try:
            count = item.count() if hasattr(item, 'count') else client.get_collection(name).count()
        except Exception:
            count = None
        status['collections'].append({'name': name, 'chunks': count})
    active = next((entry for entry in status['collections'] if entry['name'] == status['collection']), None)
    if active and active['chunks']:
        status['built'] = True
        status['indexed_chunks'] = active['chunks']
    status['collections'].sort(key=lambda entry: entry['name'])
    return status


def rebuild_index(audience='internal'):
    import chromadb
    from langchain_chroma import Chroma
    from support.content import list_articles

    settings = get_settings()
    ready = embedding_status(settings['embedding_model'])
    if not ready['available']:
        raise ValueError(f"Embedding model '{settings['embedding_model']}' is unavailable — {ready['detail']}")
    articles = list_articles(audience)
    if not articles:
        raise ValueError('There is no published knowledge to index for this audience.')
    name = collection_name(audience, settings, articles)
    try:
        chromadb.PersistentClient(path=_chroma_path()).delete_collection(name)
    except Exception:
        pass
    texts, metadatas, ids = [], [], []
    for article in articles:
        parts = split_text(article['body'], settings['chunk_size'], settings['chunk_overlap'])
        for index, chunk in enumerate(parts):
            texts.append(chunk)
            ids.append(f"{article['source']}-{index}")
            metadatas.append({'source': article['source'], 'title': article['title'], 'visibility': article['visibility'],
                              'origin_url': article['origin_url'], 'topic': article['topic'], 'doc_id': article['id'],
                              'chunk_index': index, 'chunk_count': len(parts)})
    vector = Chroma(collection_name=name, persist_directory=_chroma_path(),
                    embedding_function=model_settings.build_embeddings())
    vector.add_texts(texts, metadatas=metadatas, ids=ids)
    store.record_event('Retrieval', 'rebuild_index', detail=f'{name} · {len(ids)} chunks')
    return {'collection': name, 'chunks': len(ids)}


def clear_indexes():
    import chromadb
    client = chromadb.PersistentClient(path=_chroma_path())
    names = [getattr(item, 'name', None) or str(item) for item in client.list_collections()]
    for name in names:
        client.delete_collection(name)
    store.record_event('Retrieval', 'clear_indexes', detail=f'{len(names)} collections removed')
    return len(names)
