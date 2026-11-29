"""Record synthetic development-only dense, BM25, and RRF snapshot rankings."""
import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from support import hybrid_v1, store


def inspect(queries_path, output_path, corpus_dir, database, dense_index_dir, bm25_index_dir):
    if output_path.exists():
        raise FileExistsError(f'Refusing to overwrite an existing inspection result: {output_path}')
    payload = json.loads(queries_path.read_text(encoding='utf-8'))
    queries = payload.get('queries') if isinstance(payload, dict) else None
    if not isinstance(queries, list) or not queries:
        raise ValueError('The development query file must contain a nonempty query list.')
    seen, inputs = set(), []
    for item in queries:
        if not isinstance(item, dict):
            raise ValueError('Each development query must be an object.')
        identifier, query = item.get('id'), item.get('query')
        if (not isinstance(identifier, str) or not identifier.strip() or identifier in seen
                or not isinstance(query, str) or not query.strip()):
            raise ValueError('Development queries require unique nonempty IDs and text.')
        seen.add(identifier)
        inputs.append((identifier, query))
    evidence = {'purpose': payload.get('purpose', ''), 'created_at_utc': store.now(),
                'top_k': 3, 'candidate_limit': hybrid_v1.CANDIDATE_LIMIT,
                'rrf_constant': hybrid_v1.RRF_CONSTANT, 'queries': []}
    pinned = None
    for identifier, query in inputs:
        states = {'dense': 'reused' if dense_index_dir.exists() else 'created',
                  'bm25': 'reused' if bm25_index_dir.exists() else 'created'}
        started = perf_counter()
        response = hybrid_v1.search(query, corpus_dir=corpus_dir, database=database,
                                    dense_index_dir=dense_index_dir, bm25_index_dir=bm25_index_dir, top_k=3)
        snapshot = (response['corpus_version'], response['corpus_hash'])
        if pinned is not None and pinned != snapshot:
            raise ValueError('Development inspection queries used different corpus snapshots.')
        pinned = snapshot
        evidence['queries'].append({'id': identifier, 'index_state': states,
                                    'retrieval_duration_ms': round((perf_counter() - started) * 1000, 1),
                                    **response})
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open('x', encoding='utf-8', newline='\n') as handle:
        json.dump(evidence, handle, ensure_ascii=False, indent=2)
        handle.write('\n')
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ('queries', 'output', 'corpus-dir', 'database', 'dense-index-dir', 'bm25-index-dir'):
        parser.add_argument('--' + argument, type=Path, required=True)
    args = parser.parse_args()
    evidence = inspect(args.queries, args.output, args.corpus_dir, args.database,
                       args.dense_index_dir, args.bm25_index_dir)
    for item in evidence['queries']:
        print(f"{item['id']}: dense {len(item['dense'])}; BM25 {len(item['bm25'])}; "
              f"fused {len(item['fused'])}; {item['index_state']}; {item['retrieval_duration_ms']} ms")
    print('Development observations only; no scored benchmark or calibrated confidence claim.')


if __name__ == '__main__':
    main()
