"""Two explicitly authorized synthetic policy-evidence generations, no fallback."""
import argparse
import asyncio
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
from time import perf_counter

from httpx import AsyncClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from support import answer_contract as contract, model_settings, store, versioned_kb as kb

QUERY = ('What exact VPN connection profile name should I select in the approved VPN client? '
         'Use only the supplied synthetic policy. If no exact name is documented, say so.')
PROFILE = 'Contoso-Demo-VPN-v2'


def _save(path, report):
    with path.open('w', encoding='utf-8', newline='\n') as handle:
        json.dump(report, handle, ensure_ascii=True, indent=2)
        handle.write('\n')


async def run(output, *, root=None):
    settings_values = model_settings.get()
    settings = model_settings.chat(settings_values)
    if settings['provider'] != 'openai' or settings['model'] != 'deepseek-flash':
        raise ValueError('Only the approved DeepSeek deepseek-flash configuration may run this smoke.')
    model_settings._validate_connection(settings)
    if kb.resolve_active(root=root).version != 'v1':
        raise ValueError('Start this explicitly authorized demonstration with v1 active.')
    for version in ('v1', 'v2'):
        kb.open_bundle(version, root=root)
    report = {
        'purpose': 'Two authorized fictional VPN policy-change checks; not held-out evaluation or fallback certification.',
        'created_at_utc': store.now(), 'provider': settings['provider'],
        'provider_label': settings['provider_label'], 'model': settings['model'],
        'prompt_sha256': hashlib.sha256(contract.PROMPT.encode('utf-8')).hexdigest(),
        'max_retries': 0, 'repair_attempts': 0, 'attempted_calls': 0, 'cases': [],
        'evidence_scope': 'Only SYN-vpn_connect:0000 selected from actual active-bundle hybrid top-three results.',
        'limitation': 'Generation contract integration; full three-passage chat and browser generation are not exercised by these two calls.',
        'fallback_rehearsal': 'Deferred by explicit user decision.',
    }
    with output.open('x', encoding='utf-8') as handle:
        json.dump(report, handle, indent=2)
    for version in ('v1', 'v2'):
        if version == 'v2':
            kb.activate('v2', root=root)
        pinned = kb.resolve_active(root=root)
        snapshot, rows = kb.search(pinned, kb.SMOKE_QUERY, 'hybrid')
        selected = [row for row in rows if row['chunk_id'] == kb.SMOKE_CHUNK]
        if len(selected) != 1 or pinned.version != version:
            raise ValueError('The active retrieval did not supply the approved policy document.')
        bundle = contract.from_snapshot(snapshot, selected)
        report['attempted_calls'] += 1
        _save(output, report)
        started = perf_counter()
        async with AsyncClient(timeout=180) as client:
            model = model_settings.build_chat_model(
                settings_values, max_retries=0, http_async_client=client).bind(response_format={'type': 'json_object'})
            result = await contract.generate(model, QUERY, bundle)
        report['cases'].append({
            'version': version, 'query': QUERY, 'bundle_manifest_hash': pinned.manifest_hash,
            'retrieved_chunk_ids': [row['chunk_id'] for row in rows],
            'bundle': asdict(bundle), 'result': asdict(result),
            'duration_ms': round((perf_counter() - started) * 1000, 1),
        })
        _save(output, report)
        print(f'{version}: {result.status}; error={result.error_code}; {report["cases"][-1]["duration_ms"]} ms',
              flush=True)
        if result.error_code:
            raise RuntimeError('Smoke generation failed; preserved raw evidence. No retry or repair authorized.')
    first, second = report['cases']
    if (PROFILE in first['result']['answer'] or PROFILE not in second['result']['answer']
            or second['result']['status'] != 'answer'
            or not second['result']['evidence_ids']):
        raise ValueError('The two generated answers did not demonstrate the required synthetic policy change.')
    kb.activate('v1', root=root)
    if kb.resolve_active(root=root).version != 'v1':
        raise ValueError('Rollback verification failed.')
    kb.activate('v2', root=root)
    if kb.resolve_active(root=root).version != 'v2':
        raise ValueError('Reactivation verification failed.')
    report['verification'] = {
        'same_query': first['query'] == second['query'],
        'different_corpus_hashes': first['bundle']['corpus_hash'] != second['bundle']['corpus_hash'],
        'v1_does_not_invent_new_profile': True, 'v2_names_new_profile': True,
        'rollback_to_v1': True, 'final_active_version': 'v2',
        'no_mixed_version_evidence': all(
            all(passage['corpus_version'] == case['version'] for passage in case['bundle']['passages'])
            for case in report['cases']),
    }
    _save(output, report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--authorize-two-synthetic-api-calls', action='store_true', required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError('Refusing to overwrite previous generation evidence or repeat its calls.')
    from dotenv import load_dotenv
    load_dotenv(store.ROOT / '.env', override=False)
    asyncio.run(run(args.output))
    print('Two calls only; no retries, repairs, held-out data, or fallback rehearsal.')


if __name__ == '__main__':
    main()
