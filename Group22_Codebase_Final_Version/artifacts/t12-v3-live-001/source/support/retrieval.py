"""Retrieval over published knowledge: sparse BM25, dense vectors, or hybrid fusion.

Every mode returns the same result shape, with source, title and a portal
citation URL so the assistant can attach document reference links.
"""
import math
import os
import re
from collections import Counter
from time import perf_counter
from urllib.parse import quote

from support import rag, store
from support.content import list_articles

STOP = set('a an the is are was were i my me it to for on of and with can not how do please help company'.split())
BM25_K1 = 1.2
BM25_B = 0.75
BM25_HEADING_BOOST = 2.0


def tokens(text):
    return {term for term in re.findall(r'[a-z0-9]+', (text or '').lower()) if term not in STOP}


def _terms(text):
    return [term for term in re.findall(r'[a-z0-9]+', (text or '').lower()) if term not in STOP]


def documents(audience='internal'):
    return [(article['source'], article['body']) for article in list_articles(audience)]


def _chunks(articles, settings):
    chunks = []
    for article in articles:
        parts = rag.split_text(article['body'], settings['chunk_size'], settings['chunk_overlap'])
        for index, text in enumerate(parts):
            chunks.append({'source': article['source'], 'title': article['title'], 'text': text,
                           'chunk_index': index, 'chunk_count': len(parts), 'visibility': article['visibility'],
                           'origin_url': article['origin_url'], 'topic': article['topic'], 'doc_id': article['id']})
    return chunks


def _result(chunk, retrieval, score):
    result = dict(chunk)
    result['retrieval'] = retrieval
    result['score'] = round(float(score), 4)
    result['citation_url'] = '/knowledge?article=' + quote(chunk['source'], safe='')
    return result


def _bm25_score(query_terms, counts, length, document_frequency, total, average, heading):
    score = 0.0
    for term in query_terms:
        frequency = counts.get(term, 0)
        if not frequency:
            continue
        inverse = math.log(1 + (total - document_frequency[term] + 0.5) / (document_frequency[term] + 0.5))
        score += inverse * (frequency * (BM25_K1 + 1.0)) / (
            frequency + BM25_K1 * (1.0 - BM25_B + BM25_B * length / average))
    return score + BM25_HEADING_BOOST * sum(1.0 for term in query_terms if term in heading)


def _sparse(query, chunks, k):
    terms = _terms(query)
    if not terms or not chunks:
        return []
    stats, document_frequency = [], Counter()
    for chunk in chunks:
        counts = Counter(_terms(chunk['text']))
        stats.append((counts, sum(counts.values())))
        for term in set(counts):
            document_frequency[term] += 1
    total = len(chunks)
    average = (sum(length for _, length in stats) / total) or 1.0
    query_terms = list(dict.fromkeys(terms))
    scored = []
    for chunk, (counts, length) in zip(chunks, stats):
        heading = tokens(chunk['title'] + ' ' + chunk['source'])
        score = _bm25_score(query_terms, counts, length, document_frequency, total, average, heading)
        if score > 0:
            scored.append((score, chunk))
    scored.sort(key=lambda pair: (-pair[0], pair[1]['source'], pair[1]['chunk_index']))
    return [_result(chunk, 'lexical', score) for score, chunk in scored[:k]]


def _dense(query, chunks, settings, k, collection):
    ready = rag.embedding_status(settings['embedding_model'])
    if not ready['available']:
        raise RuntimeError(ready['detail'])
    from langchain_chroma import Chroma
    from langchain_core.documents import Document
    from support import model_settings

    vector = Chroma(collection_name=collection, persist_directory=str(store.ROOT / 'data' / 'chroma'),
                    embedding_function=model_settings.build_embeddings())
    if vector._collection.count() == 0:
        documents_ = [Document(page_content=chunk['text'], metadata={
            'source': chunk['source'], 'title': chunk['title'], 'visibility': chunk['visibility'],
            'origin_url': chunk['origin_url'], 'topic': chunk['topic'], 'doc_id': chunk['doc_id'],
            'chunk_index': chunk['chunk_index'], 'chunk_count': chunk['chunk_count']}) for chunk in chunks]
        vector.add_documents(documents_, ids=[f"{chunk['source']}-{chunk['chunk_index']}" for chunk in chunks])
    matches = vector.similarity_search_with_score(query, k=min(k, len(chunks)))
    results = []
    for document, distance in matches:
        metadata = document.metadata
        chunk = {'source': metadata['source'], 'title': metadata['title'], 'text': document.page_content,
                 'chunk_index': int(metadata['chunk_index']), 'chunk_count': int(metadata['chunk_count']),
                 'visibility': metadata['visibility'], 'origin_url': metadata['origin_url'],
                 'topic': metadata['topic'], 'doc_id': metadata['doc_id']}
        results.append(_result(chunk, 'chroma', 1.0 / (1.0 + max(float(distance), 0.0))))
    return results


def _rank_fusion(dense, sparse, key_for, constant=60):
    if type(constant) is not int or constant <= 0:
        raise ValueError('The RRF constant must be a positive integer.')
    entries = {}
    for results, rank_field in ((dense, 'dense_rank'), (sparse, 'bm25_rank')):
        seen = set()
        for rank, result in enumerate(results, 1):
            key = key_for(result)
            if key in seen:
                raise ValueError('A candidate ranking contains a duplicate key.')
            seen.add(key)
            entry = entries.setdefault(key, {'key': key, 'item': result, 'score': 0.0,
                                             'dense_rank': None, 'bm25_rank': None})
            entry['score'] += 1.0 / (constant + rank)
            entry[rank_field] = rank
    return sorted(entries.values(), key=lambda entry: (-entry['score'], entry['key']))


def _fuse(dense, sparse, k):
    """Reciprocal rank fusion keeps both dense and sparse evidence in one ranked list."""
    ordered = _rank_fusion(dense, sparse, lambda item: (item['source'], item['chunk_index']))
    fused = []
    for entry in ordered[:k]:
        result = dict(entry['item'])
        result['retrieval'] = 'hybrid'
        result['score'] = round(entry['score'], 4)
        fused.append(result)
    return fused


def _record(mode, audience, returned, total, k, note, started):
    detail = f'{audience} · top_n={k} · {returned}/{total} chunks'
    if note:
        detail += ' · ' + note
    store.record_event('Retrieval', mode + '_search', duration_ms=round((perf_counter() - started) * 1000, 1), detail=detail)


def search(query, backend=None, audience='internal', k=None, chunk_size=None, chunk_overlap=None, strict=False):
    """Retrieve passages for an audience.

    ``strict`` surfaces dense-retrieval failures to the caller (developer
    inspection). The chat path leaves it False so hybrid and dense modes fall
    back to sparse evidence instead of failing the turn.
    """
    settings = rag.get_settings()
    mode = (backend or settings['retrieval_mode']).strip().lower()
    if mode not in rag.MODES:
        raise ValueError('Retrieval mode must be lexical (sparse), chroma (dense), or hybrid.')
    settings['chunk_size'] = int(chunk_size if chunk_size is not None else settings['chunk_size'])
    settings['chunk_overlap'] = int(chunk_overlap if chunk_overlap is not None else settings['chunk_overlap'])
    top_k = max(1, min(10, int(k if k is not None else settings['top_k'])))
    start = perf_counter()
    articles = list_articles(audience)
    if not articles:
        _record(mode, audience, 0, 0, top_k, 'no published knowledge', start)
        return []
    chunks = _chunks(articles, settings)
    collection = rag.collection_name(audience, settings, articles)
    note = ''
    if mode == 'lexical':
        results = _sparse(query, chunks, top_k)
    elif mode == 'chroma':
        try:
            results = _dense(query, chunks, settings, top_k, collection)
        except Exception as exc:
            if strict:
                raise
            note = 'dense unavailable: ' + type(exc).__name__
            results = _sparse(query, chunks, top_k)
    else:
        try:
            results = _fuse(_dense(query, chunks, settings, top_k, collection), _sparse(query, chunks, top_k), top_k)
        except Exception as exc:
            if strict:
                raise
            note = 'hybrid fell back to sparse: ' + type(exc).__name__
            results = _sparse(query, chunks, top_k)
    if note:
        for result in results:
            result['fallback'] = note
    _record(mode, audience, len(results), len(chunks), top_k, note, start)
    return results
