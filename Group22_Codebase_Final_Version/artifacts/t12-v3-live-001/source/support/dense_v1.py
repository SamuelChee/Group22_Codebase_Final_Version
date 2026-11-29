"""Pinned, isolated dense inspection for a synthetic corpus snapshot."""
import hashlib
import json
import math
import re
import sqlite3
import urllib.request
from pathlib import Path
from urllib.parse import quote

import chromadb
from chromadb.config import Settings

from support import model_settings, rag, store

MODEL = 'qwen3-embedding:0.6b'
MODEL_DIGEST = 'ac6da0dfba84a81fdbfbaf330198c33cd77c4cdfc53e8bc50eb581914a15621d'
ENDPOINT = model_settings.DEFAULT_OLLAMA_BASE
METRIC = 'squared_l2'
NORMALIZATION = 'l2_unit'
MARKER = 'dense-snapshot.json'
BATCH_SIZE = 4


class LocalOllamaEmbeddings:
    def __init__(self, model, base_url):
        self.model = model
        self.base_url = base_url.rstrip('/')

    def embed_documents(self, texts):
        payload = json.dumps({'model': self.model, 'input': texts, 'truncate': False}).encode('utf-8')
        request = urllib.request.Request(
            self.base_url + '/api/embed', data=payload,
            headers={'Content-Type': 'application/json'}, method='POST')
        with urllib.request.urlopen(request, timeout=180) as response:
            result = json.load(response)
        embeddings = result.get('embeddings')
        if result.get('model') != self.model or not isinstance(embeddings, list) or len(embeddings) != len(texts):
            raise ValueError('The local embedding service returned an invalid response.')
        return embeddings

    def embed_query(self, text):
        return self.embed_documents([text])[0]


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _verify_embedding_digest():
    with urllib.request.urlopen(ENDPOINT + '/api/tags', timeout=10) as response:
        models = json.load(response).get('models', [])
    matches = [item for item in models if item.get('name') == MODEL]
    if len(matches) != 1 or matches[0].get('digest') != MODEL_DIGEST:
        raise ValueError('The local embedding model does not match the pinned model digest.')


def _validate_paths(corpus_dir, database, index_dir):
    corpus_dir, database, index_dir = (path.resolve() for path in (corpus_dir, database, index_dir))
    default_db = (store.ROOT / 'data' / 'support.db').resolve()
    shared_index = (store.ROOT / 'data' / 'chroma').resolve()
    if database == default_db:
        raise ValueError('The default application database is not an allowed snapshot target.')
    if (index_dir == shared_index or index_dir.is_relative_to(shared_index)
            or shared_index.is_relative_to(index_dir)):
        raise ValueError('The shared Chroma directory is not an allowed snapshot index.')
    if (index_dir == corpus_dir or index_dir.is_relative_to(corpus_dir)
            or corpus_dir.is_relative_to(index_dir)):
        raise ValueError('The isolated index must be separate from the corpus files.')
    if not database.is_file():
        raise FileNotFoundError('The isolated corpus database does not exist.')
    return corpus_dir, database, index_dir


def _load_snapshot(corpus_dir, database):
    manifest_path = corpus_dir / 'manifest.json'
    chunks_path = corpus_dir / 'chunks.jsonl'
    manifest_bytes = manifest_path.read_bytes()
    chunks_bytes = chunks_path.read_bytes()
    manifest = json.loads(manifest_bytes)
    chunks = [json.loads(line) for line in chunks_bytes.splitlines()]
    documents = manifest.get('documents', [])
    if (manifest.get('schema_version') != 1
            or not re.fullmatch(r'v[1-9][0-9]*', str(manifest.get('corpus_version', '')))
            or manifest.get('document_count') != len(documents)
            or manifest.get('chunk_count') != len(chunks) or not chunks):
        raise ValueError('The corpus manifest has invalid document or chunk counts.')
    embedding = manifest.get('embedding', {})
    if (embedding.get('provider') != 'ollama' or embedding.get('model') != MODEL
            or embedding.get('digest') != MODEL_DIGEST):
        raise ValueError('The corpus manifest does not match the pinned embedding model.')
    chunking = manifest.get('chunking', {})
    if chunking.get('implementation') != 'support.rag.split_text':
        raise ValueError('The corpus manifest uses an unsupported chunking implementation.')
    size, overlap = chunking.get('size_chars'), chunking.get('overlap_chars')
    if (type(size) is not int or type(overlap) is not int
            or not rag.LIMITS['chunk_size'][0] <= size <= rag.LIMITS['chunk_size'][1]
            or not rag.LIMITS['chunk_overlap'][0] <= overlap <= rag.LIMITS['chunk_overlap'][1]
            or overlap >= size):
        raise ValueError('The corpus manifest has invalid chunking settings.')
    corpus_hash = _hash(json.dumps(
        [(item['doc_id'], item['content_hash']) for item in documents],
        ensure_ascii=True, separators=(',', ':')).encode('utf-8'))
    if manifest.get('corpus_hash') != corpus_hash:
        raise ValueError('The corpus hash does not match the manifest documents.')
    summaries = [{key: value for key, value in item.items() if key != 'text'} for item in chunks]
    if manifest.get('chunks') != summaries:
        raise ValueError('The chunk export does not match the corpus manifest.')

    connection = sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    try:
        if connection.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
            raise ValueError('The isolated corpus database failed its integrity check.')
        rows = connection.execute(
            'SELECT id,source,title,body,topic,visibility,origin_url FROM knowledge WHERE published=1').fetchall()
        settings = dict(connection.execute('SELECT key,value FROM rag_settings').fetchall())
    finally:
        connection.close()
    if settings.get('chunk_size') != str(size) or settings.get('chunk_overlap') != str(overlap):
        raise ValueError('The isolated database chunk settings do not match the manifest.')
    by_id = {row['id']: row for row in rows}
    document_map = {item['doc_id']: item for item in documents}
    if len(by_id) != len(rows) or len(document_map) != len(documents) or set(by_id) != set(document_map):
        raise ValueError('The isolated database documents do not match the corpus manifest.')

    for doc_id, document in document_map.items():
        relative = Path(document['source_uri'])
        if relative.is_absolute() or len(relative.parts) != 2 or relative.parts[0] != 'documents':
            raise ValueError('A corpus source path is outside the approved documents directory.')
        source = corpus_dir / relative
        if source.is_symlink() or not source.is_file() or source.parent.resolve() != (corpus_dir / 'documents').resolve():
            raise ValueError('A corpus source is missing or is not a regular document.')
        row = by_id[doc_id]
        if (_hash(source.read_bytes()) != document['content_hash']
                or _hash(row['body'].encode('utf-8')) != document['content_hash']
                or row['source'] != relative.name or row['title'] != document['title']
                or row['topic'] != document['topic'] or row['visibility'] != 'internal'
                or document.get('corpus_version') != manifest['corpus_version']
                or document.get('source_type') != 'synthetic_generated'):
            raise ValueError('A corpus source or database record does not match the manifest.')

    chunk_map = {}
    for chunk in chunks:
        doc_id, index = chunk['doc_id'], chunk['chunk_index']
        if doc_id not in by_id or type(index) is not int or index < 0:
            raise ValueError('The chunk export contains an invalid document or chunk index.')
        row = by_id[doc_id]
        parts = rag.split_text(row['body'], size, overlap)
        expected_id = doc_id + ':' + str(index).zfill(4)
        if (index >= len(parts) or chunk['chunk_id'] != expected_id or expected_id in chunk_map
                or chunk['source'] != row['source'] or chunk['title'] != row['title']
                or chunk['text'] != parts[index]
                or _hash(chunk['text'].encode('utf-8')) != chunk['content_hash']):
            raise ValueError('An exported chunk does not match its source and stable ID.')
        chunk_map[expected_id] = {
            'chunk_id': expected_id, 'doc_id': doc_id, 'source': row['source'],
            'title': row['title'], 'text': chunk['text'], 'chunk_index': index,
            'chunk_count': len(parts), 'topic': row['topic'], 'visibility': row['visibility'],
            'origin_url': row['origin_url'],
        }
    for doc_id, document in document_map.items():
        actual = sorted(key for key, value in chunk_map.items() if value['doc_id'] == doc_id)
        if actual != sorted(document.get('chunk_ids', [])):
            raise ValueError('Document-to-chunk mapping does not match the corpus manifest.')

    return {
        'corpus_version': manifest['corpus_version'], 'corpus_hash': corpus_hash,
        'manifest_hash': _hash(manifest_bytes), 'chunks_hash': _hash(chunks_bytes),
        'chunks': chunk_map,
    }


def _normalize(vector):
    if not vector or any(not math.isfinite(float(value)) for value in vector):
        raise ValueError('The embedding contains invalid values.')
    norm = math.sqrt(math.fsum(float(value) * float(value) for value in vector))
    if not math.isfinite(norm) or norm <= 0:
        raise ValueError('The embedding has an invalid or zero norm.')
    return [float(value) / norm for value in vector]


def _metadata(snapshot, dimensions):
    return {
        'hnsw:space': 'l2', 'schema_version': 1, 'corpus_version': snapshot['corpus_version'],
        'corpus_hash': snapshot['corpus_hash'], 'manifest_hash': snapshot['manifest_hash'],
        'chunks_hash': snapshot['chunks_hash'], 'embedding_model': MODEL,
        'embedding_digest': MODEL_DIGEST, 'embedding_dimensions': dimensions,
        'metric': METRIC, 'normalization': NORMALIZATION,
    }


def _validate_collection(collection, snapshot, metadata):
    if (collection.metadata != metadata
            or collection.configuration_json.get('hnsw', {}).get('space') != 'l2'):
        raise ValueError('The isolated dense index metadata or metric does not match the pinned snapshot.')
    stored = collection.get(include=['documents', 'metadatas', 'embeddings'])
    ids, texts, metadatas, embeddings = stored['ids'], stored['documents'], stored['metadatas'], stored['embeddings']
    if (texts is None or metadatas is None or embeddings is None or len(ids) != len(snapshot['chunks'])
            or set(ids) != set(snapshot['chunks']) or len(texts) != len(ids)
            or len(metadatas) != len(ids) or len(embeddings) != len(ids)):
        raise ValueError('The isolated dense index is incomplete or contains unexpected chunks.')
    for chunk_id, text, item, vector in zip(ids, texts, metadatas, embeddings):
        expected = snapshot['chunks'][chunk_id]
        expected_meta = {key: value for key, value in expected.items() if key != 'text'}
        norm = math.sqrt(math.fsum(float(value) * float(value) for value in vector))
        if (text != expected['text'] or item != expected_meta
                or len(vector) != metadata['embedding_dimensions']
                or not math.isfinite(norm) or abs(norm - 1.0) > 0.0001):
            raise ValueError('The isolated dense index contains mismatched content or embeddings.')


def _client(index_dir):
    return chromadb.PersistentClient(
        path=str(index_dir / 'chroma'),
        settings=Settings(anonymized_telemetry=False, chroma_otel_collection_endpoint=''))


def _ensure_snapshot_unchanged(snapshot, corpus_dir, database):
    current = _load_snapshot(corpus_dir, database)
    if current != snapshot:
        raise ValueError('The corpus snapshot changed during dense retrieval.')


def _collection(snapshot, index_dir, model, corpus_dir, database):
    identity = _hash((snapshot['corpus_hash'] + snapshot['manifest_hash'] + snapshot['chunks_hash']
                      + MODEL_DIGEST + METRIC + NORMALIZATION).encode('ascii'))
    name = 't04-v1-' + identity[:24]
    marker_path = index_dir / MARKER
    if index_dir.exists():
        if (not index_dir.is_dir() or marker_path.is_symlink() or not marker_path.is_file()
                or not (index_dir / 'chroma' / 'chroma.sqlite3').is_file()):
            raise ValueError('The isolated index directory is incomplete or not owned by this snapshot.')
        marker = json.loads(marker_path.read_text(encoding='utf-8'))
        dimensions = marker.get('embedding_dimensions')
        if type(dimensions) is not int or dimensions <= 0:
            raise ValueError('The isolated index marker has invalid embedding dimensions.')
        metadata = _metadata(snapshot, dimensions)
        if marker != {'collection': name, **metadata}:
            raise ValueError('The isolated index marker does not match the pinned snapshot.')
        client = _client(index_dir)
        try:
            collection = client.get_collection(name)
            _validate_collection(collection, snapshot, metadata)
        except Exception:
            client.close()
            raise
        return client, collection, metadata

    ordered = [snapshot['chunks'][key] for key in sorted(snapshot['chunks'])]
    vectors = []
    for start in range(0, len(ordered), BATCH_SIZE):
        batch = ordered[start:start + BATCH_SIZE]
        _verify_embedding_digest()
        embedded = model.embed_documents([item['text'] for item in batch])
        _verify_embedding_digest()
        if len(embedded) != len(batch):
            raise ValueError('The embedding service returned an unexpected document count.')
        vectors.extend(_normalize(vector) for vector in embedded)
    dimensions = len(vectors[0])
    if any(len(vector) != dimensions for vector in vectors):
        raise ValueError('The embedding service returned inconsistent dimensions.')
    _ensure_snapshot_unchanged(snapshot, corpus_dir, database)
    metadata = _metadata(snapshot, dimensions)
    index_dir.mkdir(parents=True, exist_ok=False)
    client = None
    try:
        client = _client(index_dir)
        collection = client.create_collection(name, metadata=metadata)
        collection.add(
            ids=[item['chunk_id'] for item in ordered], embeddings=vectors,
            documents=[item['text'] for item in ordered],
            metadatas=[{key: value for key, value in item.items() if key != 'text'} for item in ordered])
        _validate_collection(collection, snapshot, metadata)
        with marker_path.open('x', encoding='utf-8', newline='\n') as handle:
            json.dump({'collection': name, **metadata}, handle, indent=2)
            handle.write('\n')
    except Exception as exc:
        if client is not None:
            client.close()
        raise RuntimeError(f'Isolated index build failed; inspect the incomplete directory: {index_dir}') from exc
    return client, collection, metadata


def search(query, *, corpus_dir, database, index_dir, top_k=3):
    if not isinstance(query, str) or not query.strip():
        raise ValueError('Provide a nonempty development query.')
    if type(top_k) is not int or not 1 <= top_k <= 20:
        raise ValueError('Top-k must be an integer between 1 and 20.')
    corpus_dir, database, index_dir = _validate_paths(corpus_dir, database, index_dir)
    snapshot = _load_snapshot(corpus_dir, database)
    _verify_embedding_digest()
    model = LocalOllamaEmbeddings(model=MODEL, base_url=ENDPOINT)
    client, collection, metadata = _collection(snapshot, index_dir, model, corpus_dir, database)
    try:
        query_vector = _normalize(model.embed_query(query))
        _verify_embedding_digest()
        if len(query_vector) != metadata['embedding_dimensions']:
            raise ValueError('The query embedding dimension does not match the index.')
        _ensure_snapshot_unchanged(snapshot, corpus_dir, database)
        response = collection.query(
            query_embeddings=[query_vector], n_results=min(top_k, len(snapshot['chunks'])),
            include=['distances', 'documents', 'metadatas'])
        ids, distances = response['ids'][0], response['distances'][0]
        if len(ids) != min(top_k, len(snapshot['chunks'])) or len(distances) != len(ids) or len(set(ids)) != len(ids):
            raise ValueError('The isolated dense index returned an incomplete result set.')
        results = []
        for rank, (chunk_id, distance) in enumerate(zip(ids, distances), 1):
            if chunk_id not in snapshot['chunks'] or not math.isfinite(float(distance)) or float(distance) < 0:
                raise ValueError('The isolated dense index returned an invalid result.')
            item = dict(snapshot['chunks'][chunk_id])
            item.update({'retrieval': 'dense_snapshot', 'dense_rank': rank, 'distance': float(distance),
                         'score': 1.0 / (1.0 + float(distance)), 'metric': METRIC,
                         'corpus_version': snapshot['corpus_version'], 'corpus_hash': snapshot['corpus_hash'],
                         'embedding_model': MODEL, 'citation_url': '/knowledge?article=' + quote(item['source'], safe='')})
            results.append(item)
        _ensure_snapshot_unchanged(snapshot, corpus_dir, database)
        return results
    finally:
        client.close()
