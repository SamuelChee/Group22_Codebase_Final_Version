"""Explicitly authorized 48-answer DeepSeek BM25 supplement, preserving historical V3."""
import argparse
import asyncio
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import run_v3_evaluation as original
from support import answer_contract as contract, evaluation, model_settings, store, versioned_kb

OUT = store.ROOT / 'artifacts' / 't12-v3-bm25-supplement-001'
STYLES: tuple[contract.CitationStyle, ...] = ('inline', 'sources_only')
RUNTIME = OUT / 'runtime'
AUTHORIZATION = {
    'models': 'DeepSeek only, both inline and sources-only: 48 new answers',
    'test_surface': 'Evaluation pipeline: BM25 retrieval → model → validation → saved evidence and semantic grading',
    'judge': 'Same approach as before: assistant assessment plus blinded separate-context Copilot judge',
    'comparison': 'Generate BM25 only and compare with the saved historical three conditions',
    'evidence': True,
}


def read(path: Path):
    return json.loads(path.read_text(encoding='utf-8'))


def hashes() -> dict[str, str]:
    paths = [store.ROOT / 'data' / 't03-corpus-v1.sqlite3',
             store.ROOT / 'data' / 't08-indexes' / 'active_version.json',
             store.ROOT / 'SMARTIT-AI-ANALYSIS-PACKET.md',
             store.ROOT / 'SMARTIT-STAGE0-T14-EVIDENCE.md']
    for relative in (
        r'data\t08-indexes\v3', r'data\t12-v3-indexes-002\v3',
        r'artifacts\t12-v3-live-001', r'artifacts\t12-v3-semantic-review-001',
        r'artifacts\t14-final-report-001', r'artifacts\ai-analysis-packet-001',
    ):
        paths.extend(path for path in (store.ROOT / relative).rglob('*') if path.is_file())
    if any(not path.is_file() for path in paths):
        raise FileNotFoundError('A protected original evidence/state file is missing.')
    return {str(path.relative_to(store.ROOT)): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in sorted(set(paths))}


def config(style: contract.CitationStyle) -> evaluation.RunConfig:
    return evaluation.RunConfig(citation_style=style, local_context_tokens=16384,
                                max_output_tokens=1024, max_context_chars=12000, seed=0)


def settings() -> dict:
    return dict(original.review.MODELS['deepseek'])


def isolated_inputs() -> evaluation.Inputs:
    dev = original.preparation.DEV
    return evaluation.load_inputs(
        dev / 'evaluation_questions.reviewed.json', dev / 'evaluation_labels.reviewed.json',
        approval_path=dev / 'evaluation_approval.json', require_approval=True,
        bundle=versioned_kb.open_bundle('v3', root=RUNTIME))


def preflight() -> None:
    OUT.mkdir(exist_ok=True)
    if (OUT / 'preflight.json').exists():
        raise FileExistsError('Preflight already recorded; do not overwrite.')
    before = hashes()
    evaluation._write(OUT / 'isolated-original-before.json', {'hashes': before, 'created_at_utc': store.now()})
    source_bundle = original.preparation.BUNDLE_ROOT / 'v3'
    shutil.copytree(source_bundle, RUNTIME / 'v3')
    copied_before = {str(path.relative_to(RUNTIME / 'v3')): evaluation.digest(path.read_bytes())
                     for path in (RUNTIME / 'v3').rglob('*') if path.is_file()}
    source_hashes = {str(path.relative_to(source_bundle)): evaluation.digest(path.read_bytes())
                     for path in source_bundle.rglob('*') if path.is_file()}
    if copied_before != source_hashes:
        raise AssertionError('Isolated copy is not initially byte-identical.')
    inputs = isolated_inputs()
    copied_after = {str(path.relative_to(RUNTIME / 'v3')): evaluation.digest(path.read_bytes())
                    for path in (RUNTIME / 'v3').rglob('*') if path.is_file()}
    changed = [name for name in set(copied_before) | set(copied_after)
               if copied_before.get(name) != copied_after.get(name)]
    if any(not name.startswith('dense_index\\chroma\\') for name in changed):
        raise AssertionError('Validation changed non-Chroma isolated evidence.')
    evaluation._write(OUT / 'isolated-validation-diagnostic.json', {
        'initial_copy_byte_identical': True, 'before_hashes': copied_before, 'after_hashes': copied_after,
        'changed_files': sorted(changed), 'original_hashes_unchanged': before == hashes(),
        'generation_calls': 0, 'embedding_calls': 0,
        'initial_failure_limitation': 'The first failed original preflight did not retain its before hashes; '
                                      'this isolated replay cannot certify the exact first-run changed files.',
    })
    pointer = read(store.ROOT / 'data' / 't08-indexes' / 'active_version.json')
    if pointer['manifest_hash'] != inputs.bundle.manifest_hash or inputs.approval is None:
        raise ValueError('Active and original primary V3 bundle differ.')
    manifest_checks, retrieval_records = [], []
    for style in STYLES:
        old = read(original.OUTPUT / ('deepseek-' + style) / 'manifest.json')
        new = evaluation.manifest(inputs, config(style), settings(), execution='live_development',
                                  conditions=('bm25',))
        for key in ('question_set_sha256', 'label_set_sha256', 'corpus_hash', 'bundle_manifest_hash',
                    'configuration', 'prompts', 'top_k'):
            if old[key] != new[key]:
                raise ValueError(f'Historical comparison mismatch: {style}/{key}')
        if old['chat']['generation_options'] != new['chat']['generation_options']:
            raise ValueError('Generation request settings differ from historical DeepSeek.')
        manifest_checks.append({'profile': 'deepseek-' + style, 'matched': True,
                                'original_manifest_sha256': evaluation.digest(
                                    (original.OUTPUT / ('deepseek-' + style) / 'manifest.json').read_bytes())})
    for question in inputs.questions.questions:
        snapshot, rows = evaluation.retrieve(inputs, question.query, 'bm25')
        if snapshot != inputs.snapshot or len(rows) != 5:
            raise ValueError('BM25 snapshot or Top5 changed.')
        bundle, ledger = contract.bounded_context(contract.from_snapshot(snapshot, rows), 12000)
        if len(bundle.passages) != 5 or any(row.get('truncated') for row in ledger):
            raise ValueError('BM25 evidence was truncated.')
        retrieval_records.append({'question_id': question.question_id, 'retrieved': rows,
                                  'evidence': [asdict(passage) for passage in bundle.passages],
                                  'context_ledger': ledger})
    after = hashes()
    if before != after:
        raise AssertionError('Protected original state changed during read-only preflight.')
    source = OUT / 'source'
    source.mkdir(exist_ok=False)
    for name in ('scripts\\run_v3_bm25_supplement.py', 'support\\evaluation.py',
                 'support\\answer_contract.py', 'support\\bm25_v1.py', 'support\\versioned_kb.py',
                 'support\\model_settings.py', 'support\\enhanced_workflow.py'):
        target = source / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(store.ROOT / name, target)
    evaluation._write(OUT / 'authorization.json', {
        'user_response': AUTHORIZATION, 'recorded_at_utc': store.now(),
        'approved_answer_ceiling': 48, 'condition': 'bm25', 'models': ['deepseek-flash'],
        'citation_styles': list(STYLES), 'retries': 0, 'repair_attempts': 0,
        'external_judge_api_calls': 0, 'held_out_access': False, 'ui_changes_authorized': False,
        'original_input_approval': inputs.approval.model_dump(),
    })
    evaluation._write(OUT / 'retrieval-preflight.json', {'records': retrieval_records})
    evaluation._write(OUT / 'preflight.json', {
        'state': 'passed', 'created_at_utc': store.now(), 'generation_calls': 0,
        'query_embedding_calls': 0, 'manifest_checks': manifest_checks,
        'planned_answer_generations': 48, 'retrieval_questions': 24,
        'question_hash': inputs.question_hash, 'label_hash': inputs.label_hash,
        'protected_hashes': before,
        'comparison_limit': 'Later run; same requested API model is not a frozen provider implementation.',
    })
    print(json.dumps({'state': 'preflight_passed', 'matched_profiles': 2, 'retrieval_questions': 24,
                      'generation_calls': 0, 'query_embedding_calls': 0, 'planned_generations': 48}))


def run() -> None:
    pre = read(OUT / 'preflight.json')
    if pre['state'] != 'passed' or pre['protected_hashes'] != hashes():
        raise ValueError('Preflight or protected original state changed.')
    if any((OUT / ('deepseek-' + style)).exists() for style in STYLES):
        raise FileExistsError('Existing complete/partial answers cannot be retried or overwritten.')
    values = {**settings(), 'chat_api_key': original.credentials()}
    selected = model_settings.chat(values)
    if (selected['model'] != 'deepseek-flash' or selected['provider'] != 'openai'
            or selected['base_url'] != 'https://api.deepseek.com/v1'):
        raise ValueError('Approved provider/model endpoint mismatch.')
    results = []
    try:
        for style in STYLES:
            outcome = asyncio.run(evaluation.run_live(
                isolated_inputs(), config(style), values, OUT / ('deepseek-' + style), conditions=('bm25',)))
            results.append({'profile': 'deepseek-' + style, **outcome})
            evaluation._write(OUT / 'batch-state.json', {'state': 'running', 'profiles': results})
            print(json.dumps(results[-1]), flush=True)
            if outcome['state'] not in ('completed', 'completed_with_errors'):
                raise RuntimeError('Stop on technical failure; no retries or replacement generations.')
        total = sum(row['model_invocations'] for row in results)
        if total != 48 or pre['protected_hashes'] != hashes():
            raise AssertionError('48-call outcome or original-state integrity mismatch.')
        evaluation._write(OUT / 'batch-state.json', {
            'state': 'completed', 'profiles': results, 'actual_model_invocations': total,
            'protected_original_state_unchanged': True, 'finished_at_utc': store.now(),
            'dispatch_count_limitation': 'Model invocations with retries disabled; not an independently audited wire ledger.',
        })
    except BaseException as exc:
        evaluation._write(OUT / 'batch-state.json', {
            'state': 'stopped_on_failure', 'error_type': type(exc).__name__,
            'profiles': results, 'finished_at_utc': store.now(),
            'protected_original_state_unchanged': pre['protected_hashes'] == hashes(),
        })
        raise


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('preflight', 'run'))
    args = parser.parse_args()
    os.environ.update(PYTHON_DOTENV_DISABLED='1', OBSERVABILITY_PROVIDER='none',
                      LANGSMITH_TRACING='false', LANGCHAIN_TRACING_V2='false')
    preflight() if args.action == 'preflight' else run()
