"""Build a synthetic corpus manifest and ingest it into a new isolated database."""
import argparse
import hashlib
import json
import os
import re
import sys
import urllib.request
from contextlib import contextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from support import content, model_settings, rag, store

CORPUS_VERSION = 'v1'
EMBEDDING_MODEL = 'qwen3-embedding:0.6b'
EMBEDDING_DIGEST = 'ac6da0dfba84a81fdbfbaf330198c33cd77c4cdfc53e8bc50eb581914a15621d'
EMBEDDING_ENDPOINT = model_settings.DEFAULT_OLLAMA_BASE
CHUNK_SIZE = 4000
CHUNK_OVERLAP = 300
SYNTHETIC_LABEL = 'Synthetic organizational policy created for this prototype.'
TOPICS = {
    'vpn': 'Remote access',
    'email': 'Email & access',
    'mfa': 'Account security',
    'wifi': 'Connectivity',
    'printing': 'Workplace technology',
}


def _json_request(path, payload=None):
    data = json.dumps(payload).encode('utf-8') if payload is not None else None
    request = urllib.request.Request(
        EMBEDDING_ENDPOINT + path, data=data,
        headers={'Content-Type': 'application/json'}, method='POST' if data is not None else 'GET')
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)


def _verify_embedding_model():
    models = _json_request('/api/tags').get('models', [])
    matches = [item for item in models if item.get('name') == EMBEDDING_MODEL]
    if len(matches) != 1 or matches[0].get('digest') != EMBEDDING_DIGEST:
        raise ValueError('The installed embedding model does not match the recorded model and digest.')


def _token_count(text):
    result = _json_request('/api/embed', {'model': EMBEDDING_MODEL, 'input': text})
    embeddings = result.get('embeddings')
    count = result.get('prompt_eval_count')
    if (result.get('model') != EMBEDDING_MODEL or not isinstance(embeddings, list)
            or len(embeddings) != 1 or not embeddings[0] or type(count) is not int or count <= 0):
        raise ValueError('The local embedding service returned an invalid token measurement.')
    return count


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def prepare(source_dir, *, version=CORPUS_VERSION):
    if not re.fullmatch(r'v[1-9][0-9]*', version):
        raise ValueError('Corpus version must be v followed by a positive integer.')
    paths = sorted(source_dir.glob('*.md'))
    if not 15 <= len(paths) <= 30:
        raise ValueError('The synthetic corpus must contain 15–30 Markdown documents.')
    _verify_embedding_model()
    documents, chunks, topics = [], [], set()
    for path in paths:
        if not re.fullmatch(r'(vpn|email|mfa|wifi|printing)_[a-z0-9_]+\.md', path.name):
            raise ValueError(f'Unexpected synthetic document name: {path.name}')
        if path.is_symlink() or not path.is_file():
            raise ValueError(f'Synthetic document must be a regular, non-symlink file: {path.name}')
        raw = path.read_bytes()
        body = raw.decode('utf-8')
        lines = body.splitlines()
        if not lines or not lines[0].startswith('# ') or SYNTHETIC_LABEL not in body:
            raise ValueError(f'Missing heading or synthetic label: {path.name}')
        topic_key = path.stem.split('_', 1)[0]
        topics.add(topic_key)
        doc_id = 'SYN-' + path.stem
        parts = rag.split_text(body, CHUNK_SIZE, CHUNK_OVERLAP)
        if len(parts) != 1 or not parts[0].startswith(lines[0]):
            raise ValueError(f'Expected one heading-bearing chunk for {path.name}.')
        token_count = _token_count(parts[0])
        if not 350 <= token_count <= 500:
            raise ValueError(f'Chunk for {path.name} is outside 350–500 Qwen input tokens: {token_count}.')
        chunk_id = doc_id + ':0000'
        documents.append({
            'doc_id': doc_id, 'title': lines[0][2:].strip(),
            'source_uri': str(Path('documents') / path.name),
            'platform': None, 'product_version': None, 'document_version': '1',
            'effective_date': None, 'corpus_version': version,
            'content_hash': _hash(raw), 'source_type': 'synthetic_generated',
            'topic': TOPICS[topic_key], 'chunk_ids': [chunk_id],
        })
        chunks.append({
            'chunk_id': chunk_id, 'doc_id': doc_id, 'source': path.name, 'chunk_index': 0,
            'title': lines[0][2:].strip(), 'text': parts[0],
            'content_hash': _hash(parts[0].encode('utf-8')), 'qwen_input_tokens': token_count,
        })
    if topics != set(TOPICS):
        raise ValueError('The corpus must cover all five approved support topics.')
    return documents, chunks


@contextmanager
def _isolated_environment(database):
    keys = {'SUPPORT_DB': str(database), 'MODEL_CONFIG_SOURCE': 'sqlite'}
    previous = {key: os.environ.get(key) for key in keys}
    os.environ.update(keys)
    try:
        yield
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def build_manifest(documents, chunks, stamp, *, version=CORPUS_VERSION):
    corpus_hash = _hash(json.dumps(
        [(item['doc_id'], item['content_hash']) for item in documents],
        ensure_ascii=True, separators=(',', ':')).encode('utf-8'))
    return {
        'schema_version': 1, 'corpus_version': version, 'built_at_utc': stamp,
        'corpus_hash': corpus_hash, 'document_count': len(documents), 'chunk_count': len(chunks),
        'embedding': {'provider': 'ollama', 'model': EMBEDDING_MODEL, 'digest': EMBEDDING_DIGEST,
                      'token_measurement': 'Ollama /api/embed prompt_eval_count'},
        'chunking': {'implementation': 'support.rag.split_text', 'size_chars': CHUNK_SIZE,
                     'overlap_chars': CHUNK_OVERLAP, 'effective_overlap': 'not applicable: one chunk per document'},
        'indexes': {'dense': 'not built', 'lexical': 'not built'},
        'documents': documents,
        'chunks': [{key: value for key, value in chunk.items() if key != 'text'} for chunk in chunks],
    }


def ingest(source_dir, database, manifest_path, chunks_path, *, version=CORPUS_VERSION):
    source_dir = source_dir.resolve()
    database, manifest_path, chunks_path = (path.resolve() for path in (database, manifest_path, chunks_path))
    if database == (store.ROOT / 'data' / 'support.db').resolve():
        raise ValueError('The default application database is not an allowed ingestion target.')
    if len({database, manifest_path, chunks_path}) != 3:
        raise ValueError('Database, manifest, and chunks must have distinct paths.')
    for path in (database, manifest_path, chunks_path):
        if path.exists():
            raise FileExistsError(f'Refusing to overwrite an existing destination: {path}')
    documents, chunks = prepare(source_dir, version=version)
    stamp = store.now()
    manifest = build_manifest(documents, chunks, stamp, version=version)

    for path in (database, manifest_path, chunks_path):
        path.parent.mkdir(parents=True, exist_ok=True)
    with database.open('xb'):
        pass
    with _isolated_environment(database):
        store.initialize()
        with store.connection() as db:
            for source, _, _, _ in content.SEED_ARTICLES:
                result = db.execute('UPDATE knowledge SET published=0 WHERE id=?',
                                    ('KB-' + source.removesuffix('.md'),))
                if result.rowcount != 1:
                    raise ValueError(f'Expected a bundled seed record for {source}.')
            for index, (document, chunk) in enumerate(zip(documents, chunks)):
                body = (source_dir / chunk['source']).read_bytes().decode('utf-8')
                if _hash(body.encode('utf-8')) != document['content_hash']:
                    raise ValueError(f'Source changed during ingestion: {document["source_uri"]}')
                db.execute(
                    'INSERT INTO knowledge VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (document['doc_id'], chunk['source'], document['title'],
                     'Synthetic prototype document: ' + document['title'], body, document['topic'],
                     'internal', '', 1, 0, 0, index, stamp, stamp))
        rag.save_settings('lexical', 3, CHUNK_SIZE, CHUNK_OVERLAP)
        model_settings.save_embedding('ollama', EMBEDDING_MODEL, EMBEDDING_ENDPOINT)

    with chunks_path.open('x', encoding='utf-8', newline='\n') as handle:
        for chunk in chunks:
            handle.write(json.dumps(chunk, ensure_ascii=False, sort_keys=True) + '\n')
    with manifest_path.open('x', encoding='utf-8', newline='\n') as handle:
        json.dump(manifest, handle, ensure_ascii=False, indent=2)
        handle.write('\n')
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-dir', type=Path, default=store.ROOT / 'corpus' / CORPUS_VERSION / 'documents')
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--chunks', type=Path, required=True)
    parser.add_argument('--version', default=CORPUS_VERSION)
    args = parser.parse_args()
    manifest = ingest(args.source_dir, args.database, args.manifest, args.chunks, version=args.version)
    print(f"Built {manifest['document_count']} synthetic documents and {manifest['chunk_count']} chunks.")
    print(f"Corpus SHA-256: {manifest['corpus_hash']}")
    print('Dense and lexical indexes were not built.')


if __name__ == '__main__':
    main()
