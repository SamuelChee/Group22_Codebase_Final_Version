"""Isolated BM25 inspection over the verified synthetic v1 chunk snapshot."""
import hashlib
import json
import re
from collections import Counter
from urllib.parse import quote

from support import dense_v1, retrieval, store

TOKENIZER = 'support_identifiers_v1'
INDEX_FILE = 'index.json'
TOKEN_PATTERN = re.compile(
    r'(?:[a-z]:)?[\\/][a-z0-9_.-]+(?:[\\/][a-z0-9_.-]+)*'
    r'|--?[a-z0-9][a-z0-9_.-]*(?:=[a-z0-9_.-]+)?'
    r'|[a-z0-9]+(?:[._-][a-z0-9]+)*',
    re.IGNORECASE,
)


def tokenize(text):
    terms = []
    for match in TOKEN_PATTERN.finditer((text or '').casefold()):
        raw = match.group()
        variants, seen = [], set()

        def add(value):
            if value and value not in retrieval.STOP and value not in seen:
                variants.append(value)
                seen.add(value)

        add(raw)
        for segment in re.split(r'[=:/\\]', raw):
            add(segment.strip('-'))
            for component in re.findall(r'[a-z0-9]+', segment):
                add(component)
        terms.extend(variants)
    return terms


def _validate_index_path(index_dir):
    dense_dir = (store.ROOT / 'data' / 't04-corpus-v1-chroma').resolve()
    if (index_dir == dense_dir or index_dir.is_relative_to(dense_dir)
            or dense_dir.is_relative_to(index_dir)):
        raise ValueError('The BM25 index must be separate from the dense index.')


def _build_core(snapshot):
    documents, frequencies = [], Counter()
    for chunk_id in sorted(snapshot['chunks']):
        chunk = snapshot['chunks'][chunk_id]
        counts = Counter(tokenize(chunk['text']))
        frequencies.update(counts.keys())
        documents.append({
            'chunk_id': chunk_id, 'length': sum(counts.values()),
            'terms': dict(sorted(counts.items())),
            'heading_terms': sorted(set(tokenize(chunk['title'] + ' ' + chunk['source']))),
        })
    average = sum(item['length'] for item in documents) / len(documents) or 1.0
    return {
        'schema_version': 1, 'corpus_version': snapshot['corpus_version'],
        'corpus_hash': snapshot['corpus_hash'], 'manifest_hash': snapshot['manifest_hash'],
        'chunks_hash': snapshot['chunks_hash'], 'tokenizer': TOKENIZER,
        'stopwords': sorted(retrieval.STOP),
        'parameters': {'k1': retrieval.BM25_K1, 'b': retrieval.BM25_B,
                       'heading_boost': retrieval.BM25_HEADING_BOOST},
        'document_count': len(documents), 'average_length': average,
        'document_frequencies': dict(sorted(frequencies.items())), 'documents': documents,
    }


def _checksum(core):
    return hashlib.sha256(json.dumps(core, ensure_ascii=True, sort_keys=True,
                                     separators=(',', ':')).encode('utf-8')).hexdigest()


def _index(snapshot, index_dir, corpus_dir, database):
    expected = _build_core(snapshot)
    path = index_dir / INDEX_FILE
    if index_dir.exists():
        if not index_dir.is_dir() or path.is_symlink() or not path.is_file():
            raise ValueError('The isolated BM25 index directory is incomplete or unowned.')
        try:
            saved = json.loads(path.read_text(encoding='utf-8'))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError('The isolated BM25 index file is invalid.') from exc
        if (not isinstance(saved, dict) or saved.get('core') != expected
                or saved.get('checksum') != _checksum(expected)
                or not isinstance(saved.get('built_at_utc'), str) or not saved['built_at_utc']):
            raise ValueError('The isolated BM25 index does not match the pinned snapshot.')
        return saved['core']

    dense_v1._ensure_snapshot_unchanged(snapshot, corpus_dir, database)
    index_dir.mkdir(parents=True, exist_ok=False)
    payload = {'built_at_utc': store.now(), 'checksum': _checksum(expected), 'core': expected}
    try:
        with path.open('x', encoding='utf-8', newline='\n') as handle:
            json.dump(payload, handle, ensure_ascii=True, sort_keys=True, indent=2)
            handle.write('\n')
        if json.loads(path.read_text(encoding='utf-8')) != payload:
            raise ValueError('The written BM25 index does not match the prepared index.')
    except Exception as exc:
        raise RuntimeError(f'Isolated BM25 index build failed; inspect the incomplete directory: {index_dir}') from exc
    return expected


def _search_snapshot(query, snapshot, index_dir, corpus_dir, database, top_k):
    index = _index(snapshot, index_dir, corpus_dir, database)
    terms = list(dict.fromkeys(tokenize(query)))
    if not terms:
        return []
    scores = []
    for document in index['documents']:
        score = retrieval._bm25_score(
            terms, document['terms'], document['length'], index['document_frequencies'],
            index['document_count'], index['average_length'], set(document['heading_terms']))
        if score > 0:
            scores.append((score, document['chunk_id']))
    scores.sort(key=lambda item: (-item[0], item[1]))
    results = []
    for rank, (score, chunk_id) in enumerate(scores[:top_k], 1):
        item = dict(snapshot['chunks'][chunk_id])
        item.update({'retrieval': 'bm25_snapshot', 'bm25_rank': rank, 'bm25_score': score,
                     'score': score, 'metric': 'bm25', 'corpus_version': snapshot['corpus_version'],
                     'corpus_hash': snapshot['corpus_hash'],
                     'citation_url': '/knowledge?article=' + quote(item['source'], safe='')})
        results.append(item)
    return results


def search(query, *, corpus_dir, database, index_dir, top_k=3):
    if not isinstance(query, str) or not query.strip():
        raise ValueError('Provide a nonempty development query.')
    if type(top_k) is not int or not 1 <= top_k <= 20:
        raise ValueError('Top-k must be an integer between 1 and 20.')
    corpus_dir, database, index_dir = dense_v1._validate_paths(corpus_dir, database, index_dir)
    _validate_index_path(index_dir)
    snapshot = dense_v1._load_snapshot(corpus_dir, database)
    results = _search_snapshot(query, snapshot, index_dir, corpus_dir, database, top_k)
    dense_v1._ensure_snapshot_unchanged(snapshot, corpus_dir, database)
    return results
