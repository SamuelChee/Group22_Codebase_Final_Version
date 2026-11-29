"""Reciprocal-rank fusion over the pinned v1 dense and BM25 snapshots."""
from pathlib import Path
from urllib.parse import quote

from support import bm25_v1, dense_v1, retrieval

CANDIDATE_LIMIT = 20
RRF_CONSTANT = 60


def _validate_candidates(candidates, snapshot, rank_field):
    seen = set()
    for rank, item in enumerate(candidates, 1):
        chunk_id = item.get('chunk_id')
        expected = snapshot['chunks'].get(chunk_id)
        if (not expected or chunk_id in seen or item.get(rank_field) != rank
                or item.get('corpus_hash') != snapshot['corpus_hash']
                or item.get('corpus_version') != snapshot['corpus_version']
                or any(item.get(key) != expected[key] for key in ('doc_id', 'source', 'title', 'text', 'chunk_index'))):
            raise ValueError('Candidate results do not match the pinned corpus snapshot.')
        seen.add(chunk_id)


def search(query, *, corpus_dir, database, dense_index_dir, bm25_index_dir, top_k=3):
    if not isinstance(query, str) or not query.strip():
        raise ValueError('Provide a nonempty development query.')
    if type(top_k) is not int or not 1 <= top_k <= 10:
        raise ValueError('Top-k must be an integer between 1 and 10.')
    corpus_dir, database, bm25_index_dir = dense_v1._validate_paths(corpus_dir, database, bm25_index_dir)
    bm25_v1._validate_index_path(bm25_index_dir)
    _, _, dense_index_dir = dense_v1._validate_paths(corpus_dir, database, Path(dense_index_dir))
    if (dense_index_dir == bm25_index_dir or dense_index_dir.is_relative_to(bm25_index_dir)
            or bm25_index_dir.is_relative_to(dense_index_dir)):
        raise ValueError('Dense and BM25 index locations must be separate.')

    snapshot = dense_v1._load_snapshot(corpus_dir, database)
    sparse = bm25_v1._search_snapshot(query, snapshot, bm25_index_dir, corpus_dir, database, CANDIDATE_LIMIT)
    dense = dense_v1.search(query, corpus_dir=corpus_dir, database=database,
                            index_dir=dense_index_dir, top_k=CANDIDATE_LIMIT)
    dense_v1._ensure_snapshot_unchanged(snapshot, corpus_dir, database)
    if len(dense) != min(CANDIDATE_LIMIT, len(snapshot['chunks'])) or len(sparse) > CANDIDATE_LIMIT:
        raise ValueError('Candidate counts do not match the pinned corpus snapshot.')
    _validate_candidates(dense, snapshot, 'dense_rank')
    _validate_candidates(sparse, snapshot, 'bm25_rank')
    ranked = retrieval._rank_fusion(dense, sparse, lambda item: item['chunk_id'], RRF_CONSTANT)
    dense_by_id = {item['chunk_id']: item for item in dense}
    sparse_by_id = {item['chunk_id']: item for item in sparse}
    fused = []
    for rank, entry in enumerate(ranked[:top_k], 1):
        chunk_id = entry['key']
        item = dict(snapshot['chunks'][chunk_id])
        item.update({
            'retrieval': 'hybrid_snapshot', 'fused_rank': rank,
            'dense_rank': entry['dense_rank'], 'bm25_rank': entry['bm25_rank'],
            'dense_distance': dense_by_id[chunk_id]['distance'] if chunk_id in dense_by_id else None,
            'bm25_score': sparse_by_id[chunk_id]['bm25_score'] if chunk_id in sparse_by_id else None,
            'rrf_score': entry['score'], 'score': entry['score'], 'metric': 'rrf',
            'corpus_version': snapshot['corpus_version'], 'corpus_hash': snapshot['corpus_hash'],
            'embedding_model': dense_v1.MODEL,
            'citation_url': '/knowledge?article=' + quote(item['source'], safe=''),
        })
        fused.append(item)
    dense_v1._ensure_snapshot_unchanged(snapshot, corpus_dir, database)
    return {
        'original_query': query, 'resolved_query': None,
        'corpus_version': snapshot['corpus_version'], 'corpus_hash': snapshot['corpus_hash'],
        'candidate_limit': CANDIDATE_LIMIT, 'rrf_constant': RRF_CONSTANT,
        'dense': dense, 'bm25': sparse, 'fused': fused,
    }
