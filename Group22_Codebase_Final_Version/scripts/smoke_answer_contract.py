"""Run ten explicitly authorized fictional format checks, without chat activation."""
import argparse
import asyncio
import hashlib
import json
import sys
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from support import answer_contract as contract, model_settings, store


def load_cases(path: Path):
    payload = json.loads(path.read_text(encoding='utf-8'))
    if (not isinstance(payload, dict) or not isinstance(payload.get('purpose'), str)
            or not isinstance(payload.get('passages'), list)
            or not isinstance(payload.get('cases'), list) or len(payload['cases']) != 10):
        raise ValueError('The format smoke fixture requires a purpose, passages, and exactly ten cases.')
    chunks = {}
    for item in payload['passages']:
        if (not isinstance(item, dict) or set(item) != {'chunk_id', 'source', 'title', 'text'}
                or any(not isinstance(value, str) or not value.strip() for value in item.values())
                or item['chunk_id'] in chunks):
            raise ValueError('Synthetic passages require unique chunk IDs and nonempty text metadata.')
        chunks[item['chunk_id']] = item
    corpus_hash = hashlib.sha256(json.dumps(payload['passages'], sort_keys=True,
                                           separators=(',', ':')).encode('utf-8')).hexdigest()
    seen, cases = set(), []
    for case in payload['cases']:
        if (not isinstance(case, dict) or set(case) != {'id', 'coverage', 'query', 'chunks'}
                or any(not isinstance(case.get(key), str) or not case[key].strip()
                       for key in ('id', 'coverage', 'query'))
                or case['id'] in seen or not isinstance(case['chunks'], list)
                or any(not isinstance(key, str) or key not in chunks for key in case['chunks'])
                or len(set(case['chunks'])) != len(case['chunks'])):
            raise ValueError('Synthetic cases require unique IDs, queries, coverage, and known chunk IDs.')
        seen.add(case['id'])
        passages = tuple(contract.Passage(f'E{rank}', **chunks[key], corpus_version='format-dev-v1',
                                         corpus_hash=corpus_hash)
                         for rank, key in enumerate(case['chunks'], 1))
        cases.append((case, contract.EvidenceBundle('format-dev-v1', corpus_hash, passages)))
    return payload['purpose'], cases


async def run(model, *, cases_path: Path, output_path: Path, provider: str, model_name: str):
    if output_path.exists():
        raise FileExistsError(f'Refusing to overwrite existing smoke evidence: {output_path}')
    purpose, cases = load_cases(cases_path)
    report = {'purpose': purpose, 'created_at_utc': store.now(), 'contract_version': contract.CONTRACT_VERSION,
              'prompt_sha256': hashlib.sha256(contract.PROMPT.encode('utf-8')).hexdigest(),
              'provider': provider, 'model': model_name, 'response_format': {'type': 'json_object'},
              'max_retries': 0, 'repair_attempts': 0, 'cases': []}
    output_path.parent.mkdir(parents=True, exist_ok=True)
    # Reserve the destination before any API call; preserve completed cases if interrupted.
    with output_path.open('x', encoding='utf-8', newline='\n') as handle:
        json.dump(report, handle, ensure_ascii=True, indent=2)
        handle.write('\n')
    for case, bundle in cases:
        started = perf_counter()
        result = await contract.generate(model, case['query'], bundle)
        report['cases'].append({'id': case['id'], 'coverage': case['coverage'], 'query': case['query'],
                                'bundle': asdict(bundle), 'duration_ms': round((perf_counter() - started) * 1000, 1),
                                'result': asdict(result)})
        with output_path.open('w', encoding='utf-8', newline='\n') as handle:
            json.dump(report, handle, ensure_ascii=True, indent=2)
            handle.write('\n')
        print(f"{case['id']}: {result.status}; error={result.error_code}; "
              f"{report['cases'][-1]['duration_ms']} ms", flush=True)
        if result.error_code == 'generation_failed':
            print('Stopping after a provider/transport failure; inspect preserved evidence before retrying.', flush=True)
            break
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cases', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--authorize-synthetic-api', action='store_true', required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError('Refusing to overwrite existing smoke evidence.')
    load_cases(args.cases)
    from dotenv import load_dotenv
    from langchain_openai import ChatOpenAI

    load_dotenv(store.ROOT / '.env', override=False)
    if model_settings.config_source() != 'environment':
        raise ValueError('The isolated API smoke requires explicit environment-controlled configuration.')
    settings = model_settings.chat()
    model_settings._validate_connection(settings)
    if settings['provider'] != 'openai' or settings['model'] != 'deepseek-flash':
        raise ValueError('Only the user-approved DeepSeek deepseek-flash configuration is authorized.')
    model = ChatOpenAI(model=settings['model'], base_url=settings['base_url'], api_key=settings['api_key'],
                       temperature=0, timeout=180, max_retries=0).bind(response_format={'type': 'json_object'})
    report = asyncio.run(run(model, cases_path=args.cases, output_path=args.output,
                             provider='deepseek', model_name=settings['model']))
    failed = len(report['cases']) != 10 or any(item['result']['status'] == 'runtime_error' for item in report['cases'])
    print('Format smoke only; citation syntax/membership is not factual correctness or entailment.')
    raise SystemExit(1 if failed else 0)


if __name__ == '__main__':
    main()
