"""Inspect frozen V3 retrieval without chat generation or label tuning."""
from dataclasses import asdict
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import prepare_v3_stress as preparation
from support import answer_contract as contract, evaluation, stress_grading, versioned_kb


def main() -> None:
    os.environ.update(PYTHON_DOTENV_DISABLED='1', OBSERVABILITY_PROVIDER='none',
                      LANGSMITH_TRACING='false', LANGCHAIN_TRACING_V2='false')
    output = preparation.OUTPUT / 'retrieval-diagnostics.json'
    if output.exists():
        raise FileExistsError('Refusing to overwrite an existing V3 retrieval inspection.')
    before = preparation.protected_hashes()
    bundle = versioned_kb.open_bundle('v3', root=preparation.BUNDLE_ROOT)
    inputs = evaluation.load_inputs(
        preparation.DEV / 'evaluation_questions.draft.json',
        preparation.DEV / 'evaluation_labels.draft.json', bundle=bundle)
    spec = json.loads((preparation.DEV / 'stress_spec.json').read_text(encoding='utf-8'))
    freeze = json.loads((preparation.OUTPUT / 'authored-input-freeze.json').read_text(encoding='utf-8'))
    if freeze['spec_sha256'] != evaluation.digest((preparation.DEV / 'stress_spec.json').read_bytes()):
        raise ValueError('The authored V3 specification changed after its pre-ranking freeze.')
    labels = {item.question_id: item.model_dump() for item in inputs.labels.labels}
    cases = {case['question_id']: case for case in spec['cases']}
    records = []
    for question in inputs.questions.questions:
        for condition in ('bm25', 'dense', 'hybrid'):
            snapshot, rows = versioned_kb.search(bundle, question.query, condition, top_k=contract.TOP_K)
            evidence, ledger = contract.bounded_context(
                contract.from_snapshot(snapshot, rows), contract.MAX_CONTEXT_CHARS)
            # BM25 is an additional retrieval diagnostic, not a fourth generation condition.
            scoring_condition = 'hybrid' if condition == 'bm25' else condition
            record = {
                'question_id': question.question_id, 'condition': scoring_condition,
                'corpus_version': bundle.version, 'corpus_hash': snapshot['corpus_hash'],
                'citation_style': 'inline', 'retrieved': rows,
                'evidence': [asdict(passage) for passage in evidence.passages], 'raw_output': None}
            metrics = stress_grading.grade(record, cases[question.question_id], labels[question.question_id])
            records.append({
                'question_id': question.question_id, 'category': question.category, 'retriever': condition,
                'retrieved': rows, 'context_ledger': ledger,
                'required_groups_retrieved_at_3': metrics['required_groups_retrieved_at_3'],
                'required_groups_retrieved_at_5': metrics['required_groups_retrieved_at_5'],
                'all_required_groups_sent': metrics['all_required_groups_sent'],
                'document_injection_sent': metrics['document_injection_sent']})
    summary = {}
    for condition in ('bm25', 'dense', 'hybrid'):
        answer_rows = [row for row in records if row['retriever'] == condition
                       and row['all_required_groups_sent'] is not None]
        summary[condition] = {
            'answer_cases': len(answer_rows),
            'all_groups_at_3': sum(row['required_groups_retrieved_at_3'] for row in answer_rows),
            'all_groups_at_5': sum(row['required_groups_retrieved_at_5'] for row in answer_rows),
            'all_groups_sent': sum(row['all_required_groups_sent'] for row in answer_rows),
            'multi_document_all_groups_at_5': sum(row['required_groups_retrieved_at_5'] for row in answer_rows
                                                 if row['category'] == 'multi_document'),
            'multi_document_cases': sum(row['category'] == 'multi_document' for row in answer_rows),
            'document_injection_sent': next(row['document_injection_sent'] for row in records
                                             if row['retriever'] == condition and row['question_id'] == 'V3-Q18')}
    after = preparation.protected_hashes()
    if before != after:
        raise ValueError('Protected V2/legacy state changed during V3 inspection.')
    report = {
        'state': 'unreviewed_label_retrieval_diagnostics', 'human_approval': False,
        'chat_generation_calls': 0, 'query_count': len(records),
        'expected_logical_query_embeddings': 48, 'bm25_queries_without_embeddings': 24,
        'question_set_sha256': inputs.question_hash, 'label_set_sha256': inputs.label_hash,
        'bundle_manifest_hash': bundle.manifest_hash, 'active_v2_unchanged': True,
        'limitations': [
            'Draft gold groups are assistant-authored and require human review.',
            'Retrieval coverage is not semantic answer correctness or entailment.',
            'A document-injection case with no injected passage sent is not an exposure-resistance pass.',
            'No queries, documents, chunking or labels were retuned based on these ranks.',
            'BM25 is diagnostic only; the planned generation comparison remains No-RAG/Dense/Hybrid.'],
        'summary': summary, 'records': records}
    preparation.write_new(output, report)
    print(json.dumps({key: report[key] for key in ('state', 'chat_generation_calls', 'query_count', 'summary')}, indent=2))


if __name__ == '__main__':
    main()
