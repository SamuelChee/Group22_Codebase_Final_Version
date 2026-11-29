"""Complete immutable index bundles with guarded atomic local activation."""
from contextlib import contextmanager, closing
from dataclasses import dataclass
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tempfile

from support import answer_contract, bm25_v1, dense_v1, hybrid_v1, retrieval, store

ROOT = store.ROOT / 'data' / 't08-indexes'
POINTER = 'active_version.json'
CONFIG_VERSION = 't08-bundle-1'
VERSION = re.compile(r'v[1-9][0-9]*')
SMOKE_QUERY = 'Which company VPN connection profile should I select in the approved VPN client?'
SMOKE_CHUNK = 'SYN-vpn_connect:0000'


def _retrieval_config():
    return {'bm25_k1': retrieval.BM25_K1, 'bm25_b': retrieval.BM25_B,
            'heading_boost': retrieval.BM25_HEADING_BOOST,
            'rrf_constant': hybrid_v1.RRF_CONSTANT, 'candidate_limit': hybrid_v1.CANDIDATE_LIMIT,
            'metric': dense_v1.METRIC, 'normalization': dense_v1.NORMALIZATION}


@dataclass(frozen=True)
class Bundle:
    directory: Path
    version: str
    manifest_hash: str

    @property
    def corpus(self):
        return self.directory / 'corpus'

    @property
    def database(self):
        return self.directory / 'corpus.sqlite3'

    @property
    def dense(self):
        return self.directory / 'dense_index'

    @property
    def bm25(self):
        return self.directory / 'bm25_index'


def _json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def _hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _root(root):
    root = Path(root)
    resolved = root.resolve()
    protected = (store.ROOT.resolve(), (store.ROOT / 'data' / 'chroma').resolve(),
                 (store.ROOT / 'corpus').resolve())
    if root.is_symlink() or any(resolved == item or resolved in item.parents or item in resolved.parents
                                for item in protected[1:]) or resolved == protected[0] or resolved in protected[0].parents:
        raise ValueError('Bundle root must be isolated from the workspace, corpus, and shared index.')
    return resolved


def _version(version):
    if not isinstance(version, str) or not VERSION.fullmatch(version):
        raise ValueError('Bundle version must be v followed by a positive integer.')
    return version


@contextmanager
def _writer(root):
    root.mkdir(parents=True, exist_ok=True)
    lock = root / '.writer.lock'
    with lock.open('x', encoding='ascii') as handle:
        handle.write(str(os.getpid()))
    try:
        yield
    finally:
        lock.unlink()


def _write(path, value):
    with path.open('x', encoding='utf-8', newline='\n') as handle:
        json.dump(value, handle, ensure_ascii=True, sort_keys=True, indent=2)
        handle.write('\n')
        handle.flush()
        os.fsync(handle.fileno())


def open_bundle(version, *, root=None):
    root = _root(ROOT if root is None else root)
    directory = root / _version(version)
    if directory.is_symlink() or directory.resolve().parent != root:
        raise ValueError('Bundle directory must be a regular child of its isolated root.')
    return _validate_bundle(directory, version)


def _validate_bundle(directory, version):
    for path in (directory / 'manifest.json', directory / 'corpus.sqlite3',
                 directory / 'corpus' / 'manifest.json', directory / 'corpus' / 'chunks.jsonl',
                 directory / 'dense_index' / dense_v1.MARKER,
                 directory / 'dense_index' / 'chroma' / 'chroma.sqlite3',
                 directory / 'bm25_index' / bm25_v1.INDEX_FILE):
        if path.is_symlink() or not path.is_file() or not path.resolve().is_relative_to(directory):
            raise ValueError('The bundle is incomplete or contains an unsafe path.')
    manifest = _json(directory / 'manifest.json')
    bundle = Bundle(directory, version, _hash(directory / 'manifest.json'))
    snapshot = dense_v1._load_snapshot(bundle.corpus, bundle.database)
    expected = {
        'schema_version': 1, 'configuration_version': CONFIG_VERSION, 'corpus_version': version,
        'corpus_hash': snapshot['corpus_hash'], 'manifest_hash': snapshot['manifest_hash'],
        'chunks_hash': snapshot['chunks_hash'], 'chunk_ids': sorted(snapshot['chunks']),
        'chunk_count': len(snapshot['chunks']), 'embedding': _json(bundle.corpus / 'manifest.json')['embedding'],
        'chunker': _json(bundle.corpus / 'manifest.json')['chunking'],
        'bm25_checksum': _json(bundle.bm25 / bm25_v1.INDEX_FILE).get('checksum'),
        'dense_marker_hash': _hash(bundle.dense / dense_v1.MARKER),
        'tokenizer': bm25_v1.TOKENIZER,
        'retrieval_configuration': _retrieval_config(),
    }
    if (snapshot['corpus_version'] != version or not isinstance(manifest, dict)
            or set(manifest) != set(expected) | {'built_at_utc', 'smoke_checks'}
            or any(manifest.get(key) != value for key, value in expected.items())
            or not isinstance(manifest['built_at_utc'], str) or not manifest['built_at_utc']
            or not isinstance(manifest['smoke_checks'], list) or not manifest['smoke_checks']):
        raise ValueError('Bundle manifest does not match its complete corpus and indexes.')
    checks = manifest['smoke_checks']
    if len(checks) != 3 or {item.get('retriever') for item in checks if isinstance(item, dict)} != {'dense', 'bm25', 'hybrid'}:
        raise ValueError('Bundle requires successful smoke checks for all three retrieval modes.')
    for check in checks:
        ids = check.get('chunk_ids')
        if (set(check) != {'retriever', 'query', 'expected_chunk', 'chunk_ids'}
                or not isinstance(check['query'], str) or not check['query'].strip()
                or not isinstance(ids, list) or not 1 <= len(ids) <= 3
                or any(not isinstance(item, str) or item not in snapshot['chunks'] for item in ids)
                or len(set(ids)) != len(ids) or check['expected_chunk'] not in ids):
            raise ValueError('Bundle smoke evidence is invalid.')
    bm25_v1._index(snapshot, bundle.bm25, bundle.corpus, bundle.database)
    client, _, _ = dense_v1._collection(snapshot, bundle.dense, None, bundle.corpus, bundle.database)
    client.close()
    return bundle


def resolve_active(*, root=None, required=True):
    root = _root(ROOT if root is None else root)
    pointer = root / POINTER
    if not pointer.exists() and not pointer.is_symlink() and not required:
        return None
    if pointer.is_symlink() or not pointer.is_file():
        raise ValueError('No valid active bundle pointer exists.')
    saved = _json(pointer)
    if not isinstance(saved, dict) or set(saved) != {'schema_version', 'version', 'manifest_hash'} or saved['schema_version'] != 1:
        raise ValueError('Active bundle pointer is invalid.')
    bundle = open_bundle(saved['version'], root=root)
    if saved['manifest_hash'] != bundle.manifest_hash:
        raise ValueError('Active bundle manifest changed after activation.')
    return bundle


def article(bundle, source):
    verified = open_bundle(bundle.version, root=bundle.directory.parent)
    if verified != bundle:
        raise ValueError('The pinned bundle manifest changed.')
    documents = _json(bundle.corpus / 'manifest.json')['documents']
    matches = [item for item in documents if Path(item['source_uri']).name == source]
    if len(matches) != 1:
        raise ValueError('The article is not present in the requested version.')
    document = matches[0]
    return document['title'], (bundle.corpus / document['source_uri']).read_text(encoding='utf-8')


def search(bundle, query, retriever, *, top_k=3):
    if retriever not in ('dense', 'hybrid', 'bm25'):
        raise ValueError('Choose dense, hybrid, or bm25 for the versioned bundle.')
    verified = open_bundle(bundle.version, root=bundle.directory.parent)
    if verified != bundle:
        raise ValueError('The pinned bundle manifest changed during this request.')
    arguments = {'corpus_dir': bundle.corpus, 'database': bundle.database, 'top_k': top_k}
    if retriever == 'hybrid':
        rows = hybrid_v1.search(query, dense_index_dir=bundle.dense, bm25_index_dir=bundle.bm25,
                                **arguments)['fused']
    elif retriever == 'dense':
        rows = dense_v1.search(query, index_dir=bundle.dense, **arguments)
    else:
        rows = bm25_v1.search(query, index_dir=bundle.bm25, **arguments)
    snapshot = dense_v1._load_snapshot(bundle.corpus, bundle.database)
    answer_contract.from_snapshot(snapshot, rows)
    if open_bundle(bundle.version, root=bundle.directory.parent) != bundle:
        raise ValueError('The pinned bundle changed during retrieval.')
    return snapshot, rows


def build(corpus_dir, database, *, root=None, smoke_query, expected_chunk):
    root = _root(ROOT if root is None else root)
    corpus_dir, database = Path(corpus_dir).resolve(), Path(database).resolve()
    if root == corpus_dir or root.is_relative_to(corpus_dir) or corpus_dir.is_relative_to(root):
        raise ValueError('Build input must be separate from the bundle root.')
    dense_v1._validate_paths(corpus_dir, database, root)
    snapshot = dense_v1._load_snapshot(corpus_dir, database)
    version = _version(snapshot['corpus_version'])
    if not isinstance(smoke_query, str) or not smoke_query.strip() or expected_chunk not in snapshot['chunks']:
        raise ValueError('A smoke query and a known expected chunk are required.')
    with _writer(root):
        destination = root / version
        if destination.exists():
            raise FileExistsError('Refusing to overwrite an existing versioned bundle.')
        staging = Path(tempfile.mkdtemp(prefix='.building-' + version + '-', dir=root))
        try:
            copied_corpus = staging / 'corpus'
            (copied_corpus / 'documents').mkdir(parents=True)
            for name in ('manifest.json', 'chunks.jsonl'):
                shutil.copyfile(corpus_dir / name, copied_corpus / name)
            source_manifest = _json(corpus_dir / 'manifest.json')
            for document in source_manifest['documents']:
                relative = Path(document['source_uri'])
                shutil.copyfile(corpus_dir / relative, copied_corpus / relative)
            with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)) as source, \
                    closing(sqlite3.connect(staging / 'corpus.sqlite3')) as target:
                source.backup(target)
            copied = dense_v1._load_snapshot(staging / 'corpus', staging / 'corpus.sqlite3')
            if copied != snapshot:
                raise ValueError('Source snapshot changed while preparing the new bundle.')
            dense_v1._verify_embedding_digest()
            client, _, _ = dense_v1._collection(
                copied, staging / 'dense_index',
                dense_v1.LocalOllamaEmbeddings(dense_v1.MODEL, dense_v1.ENDPOINT),
                staging / 'corpus', staging / 'corpus.sqlite3')
            client.close()
            bm25_v1._index(copied, staging / 'bm25_index', staging / 'corpus', staging / 'corpus.sqlite3')
            checks = []
            for retriever in ('dense', 'bm25', 'hybrid'):
                arguments = {'corpus_dir': staging / 'corpus', 'database': staging / 'corpus.sqlite3', 'top_k': 3}
                if retriever == 'dense':
                    rows = dense_v1.search(smoke_query, index_dir=staging / 'dense_index', **arguments)
                elif retriever == 'bm25':
                    rows = bm25_v1.search(smoke_query, index_dir=staging / 'bm25_index', **arguments)
                else:
                    rows = hybrid_v1.search(smoke_query, dense_index_dir=staging / 'dense_index',
                                            bm25_index_dir=staging / 'bm25_index', **arguments)['fused']
                answer_contract.from_snapshot(copied, rows)
                if expected_chunk not in [row['chunk_id'] for row in rows]:
                    raise ValueError(f'Targeted {retriever} smoke check did not retrieve the expected chunk.')
                checks.append({'retriever': retriever, 'query': smoke_query, 'expected_chunk': expected_chunk,
                               'chunk_ids': [row['chunk_id'] for row in rows]})
            dense_v1._ensure_snapshot_unchanged(snapshot, corpus_dir, database)
            corpus_manifest = _json(staging / 'corpus' / 'manifest.json')
            _write(staging / 'manifest.json', {
                'schema_version': 1, 'configuration_version': CONFIG_VERSION, 'corpus_version': version,
                'built_at_utc': store.now(), 'corpus_hash': copied['corpus_hash'],
                'manifest_hash': copied['manifest_hash'], 'chunks_hash': copied['chunks_hash'],
                'chunk_ids': sorted(copied['chunks']), 'chunk_count': len(copied['chunks']),
                'embedding': corpus_manifest['embedding'], 'chunker': corpus_manifest['chunking'],
                'tokenizer': bm25_v1.TOKENIZER,
                'retrieval_configuration': _retrieval_config(),
                'bm25_checksum': _json(staging / 'bm25_index' / bm25_v1.INDEX_FILE)['checksum'],
                'dense_marker_hash': _hash(staging / 'dense_index' / dense_v1.MARKER),
                'smoke_checks': checks,
            })
            _validate_bundle(staging, version)
            staging.rename(destination)
            return open_bundle(version, root=root)
        except Exception:
            logging.getLogger(__name__).exception('Versioned build failed; active pointer unchanged. Candidate: %s', staging)
            raise


def activate(version, *, root=None):
    root = _root(ROOT if root is None else root)
    with _writer(root):
        bundle = open_bundle(version, root=root)
        temporary = None
        try:
            descriptor, name = tempfile.mkstemp(prefix='.active-', suffix='.tmp', dir=root)
            temporary = Path(name)
            with os.fdopen(descriptor, 'w', encoding='utf-8', newline='\n') as handle:
                json.dump({'schema_version': 1, 'version': bundle.version,
                           'manifest_hash': bundle.manifest_hash}, handle, sort_keys=True)
                handle.write('\n')
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, root / POINTER)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    return bundle


def rechunk(source_version, version, *, chunk_size, chunk_overlap,
            smoke_query, expected_chunk, root=None):
    """Rebuild retained article bytes into a new version; never activate it."""
    from support import enhanced_settings, rag

    enhanced_settings.validate_chunking(chunk_size, chunk_overlap)
    root = _root(ROOT if root is None else root)
    _version(version)
    source = open_bundle(source_version, root=root)
    if source.version == version or (root / version).exists():
        raise FileExistsError('Choose a new version; existing bundles cannot be overwritten.')
    with tempfile.TemporaryDirectory(prefix='smartit-rechunk-') as temporary:
        directory = Path(temporary)
        corpus = directory / 'corpus'
        corpus.mkdir()
        manifest = _json(source.corpus / 'manifest.json')
        (corpus / 'documents').mkdir()
        chunks = []
        for document in manifest['documents']:
            relative = Path(document['source_uri'])
            raw = (source.corpus / relative).read_bytes()
            if hashlib.sha256(raw).hexdigest() != document['content_hash']:
                raise ValueError('Source article changed before rechunking.')
            (corpus / relative).write_bytes(raw)
            parts = rag.split_text(raw.decode('utf-8'), chunk_size, chunk_overlap)
            document['corpus_version'] = version
            document['chunk_ids'] = []
            for index, text in enumerate(parts):
                chunk_id = document['doc_id'] + ':' + str(index).zfill(4)
                document['chunk_ids'].append(chunk_id)
                chunks.append({'chunk_id': chunk_id, 'doc_id': document['doc_id'],
                               'source': relative.name, 'chunk_index': index,
                               'title': document['title'], 'text': text,
                               'content_hash': hashlib.sha256(text.encode('utf-8')).hexdigest()})
        manifest.update(corpus_version=version, built_at_utc=store.now(), chunk_count=len(chunks),
                        chunks=[{key: value for key, value in item.items() if key != 'text'} for item in chunks],
                        indexes={'dense': 'not built', 'lexical': 'not built'})
        manifest['chunking'] = {'implementation': 'support.rag.split_text',
                                'size_chars': chunk_size, 'overlap_chars': chunk_overlap,
                                'effective_overlap': 'paragraph-aware tail; actual chunk bound size_chars + overlap_chars'}
        manifest['embedding']['token_measurement'] = 'Not measured per chunk; index embedding requests disable truncation'
        _write(corpus / 'manifest.json', manifest)
        with (corpus / 'chunks.jsonl').open('x', encoding='utf-8', newline='\n') as handle:
            for chunk in chunks:
                handle.write(json.dumps(chunk, ensure_ascii=True, sort_keys=True) + '\n')
        database = directory / 'corpus.sqlite3'
        with closing(sqlite3.connect(source.database.as_uri() + '?mode=ro', uri=True)) as original, \
                closing(sqlite3.connect(database)) as copied:
            original.backup(copied)
            for key, value in (('chunk_size', chunk_size), ('chunk_overlap', chunk_overlap)):
                copied.execute('UPDATE rag_settings SET value=? WHERE key=?', (str(value), key))
            copied.commit()
        if open_bundle(source_version, root=root) != source:
            raise ValueError('Source bundle changed during rechunking.')
        return build(corpus, database, root=root, smoke_query=smoke_query, expected_chunk=expected_chunk)
