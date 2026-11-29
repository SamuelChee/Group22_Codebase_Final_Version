"""Run synthetic development queries against the isolated dense snapshot."""
import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from support import dense_v1, store


def inspect(queries_path, output_path, corpus_dir, database, index_dir, top_k=3):
    if output_path.exists():
        raise FileExistsError(f'Refusing to overwrite an existing inspection result: {output_path}')
    payload = json.loads(queries_path.read_text(encoding='utf-8'))
    queries = payload.get('queries')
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
                'metric': dense_v1.METRIC, 'normalization': dense_v1.NORMALIZATION,
                'embedding_model': dense_v1.MODEL, 'top_k': top_k, 'queries': []}
    for identifier, query in inputs:
        existed = index_dir.exists()
        started = perf_counter()
        results = dense_v1.search(query, corpus_dir=corpus_dir, database=database,
                                  index_dir=index_dir, top_k=top_k)
        if not isinstance(results, list) or not results:
            raise ValueError('Dense inspection returned no results for a nonempty corpus.')
        duration = round((perf_counter() - started) * 1000, 1)
        evidence['queries'].append({
            'id': identifier, 'original_query': query, 'resolved_query': None,
            'index_state': 'reused' if existed else 'created',
            'retrieval_duration_ms': duration, 'results': results,
        })
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open('x', encoding='utf-8', newline='\n') as handle:
        json.dump(evidence, handle, ensure_ascii=False, indent=2)
        handle.write('\n')
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--queries', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--corpus-dir', type=Path, required=True)
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--index-dir', type=Path, required=True)
    parser.add_argument('--top-k', type=int, default=3)
    args = parser.parse_args()
    evidence = inspect(args.queries, args.output, args.corpus_dir, args.database, args.index_dir, args.top_k)
    print(f"Inspected {len(evidence['queries'])} synthetic development queries.")
    for item in evidence['queries']:
        print(f"{item['id']}: {len(item['results'])} results; {item['index_state']}; "
              f"{item['retrieval_duration_ms']} ms")
    print('Results are development observations, not scored benchmark claims.')


if __name__ == '__main__':
    main()
