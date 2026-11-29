"""Independently verify and mechanically report saved V3 development evidence."""
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import prepare_v3_stress as preparation, run_v3_evaluation as runner
from support import answer_contract as contract, evaluation, store, stress_grading


def rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]


def main() -> None:
    root = runner.OUTPUT
    if (root / 'verified-results.json').exists() or (root / 'report.md').exists():
        raise FileExistsError('Refusing to overwrite verified V3 results.')
    state = json.loads((root / 'batch-state.json').read_text(encoding='utf-8'))
    if state['state'] not in ('completed', 'completed_with_skipped_dependent_calls'):
        raise ValueError('Batch has not completed; partial evidence must not be reported as a complete comparison.')
    approved = runner.inputs()
    plan = json.loads((root / 'execution-plan.json').read_text(encoding='utf-8'))
    for name, expected in plan['code_sha256'].items():
        if evaluation.digest((root / 'source' / name).read_bytes()) != expected:
            raise ValueError('Archived source differs from execution plan: ' + name)
        if evaluation.digest((store.ROOT / name).read_bytes()) != expected:
            raise ValueError('Run source changed before independent verification: ' + name)
    if approved.question_hash != plan['question_set_sha256'] or approved.label_hash != plan['label_set_sha256']:
        raise ValueError('Reviewed inputs differ from actual execution plan.')
    spec = json.loads((preparation.DEV / 'stress_spec.json').read_text(encoding='utf-8'))
    cases = {item['question_id']: item for item in spec['cases']}
    labels = {item.question_id: item.model_dump() for item in approved.labels.labels}
    metrics, summaries, tools, native_budgets = [], [], [], []
    all_generations, retrieval_orders, gemma_metadata = [], {}, []
    for operator in runner.review.MODELS:
        for style in ('inline', 'sources_only'):
            directory = root / (operator + '-' + style)
            manifest = json.loads((directory / 'manifest.json').read_text(encoding='utf-8'))
            config = evaluation.RunConfig.model_validate(manifest['configuration'])
            attempts = rows(directory / 'attempts.jsonl')
            actual_schedule = [{'question_id': row['question_id'], 'condition': row['condition']} for row in attempts]
            if (actual_schedule != manifest['schedule'] or len(attempts) != 72
                    or manifest['question_set_sha256'] != approved.question_hash
                    or manifest['label_set_sha256'] != approved.label_hash
                    or manifest['bundle_manifest_hash'] != approved.bundle.manifest_hash):
                raise ValueError('Attempt schedule or snapshot changed: ' + directory.name)
            all_generations.extend(attempts)
            if operator == 'gemma':
                gemma_metadata.extend(row['generation_metadata'] for row in attempts)
            local = rows(directory / 'ollama-requests.jsonl') if operator == 'gemma' else []
            if operator == 'gemma' and len(local) != len(attempts):
                raise ValueError('Native local dispatch count differs from recorded attempts.')
            for index, row in enumerate(attempts):
                evidence = contract.from_snapshot(approved.snapshot, row['retrieved'])
                evidence, ledger = contract.bounded_context(evidence, config.max_context_chars)
                expected_messages = evaluation.build_messages(row['query'], row['condition'], evidence,
                                                               citation_style=style)
                if (row['messages'] != expected_messages or row['context_ledger'] != ledger
                        or row['evidence'] != [asdict(passage) for passage in evidence.passages]):
                    raise ValueError('Recorded messages/evidence do not match exact prompt construction.')
                if row['condition'] != 'no_rag':
                    retrieval_orders.setdefault((row['question_id'], row['condition']), []).append(
                        tuple(item['chunk_id'] for item in row['retrieved']))
                graded = stress_grading.grade(row, cases[row['question_id']], labels[row['question_id']])
                try:
                    parsed = json.loads(row['raw_output']) if isinstance(row['raw_output'], str) else None
                except json.JSONDecodeError:
                    parsed = None
                graded.update(operator=operator, citation_style=style, category=row['category'],
                              reported_status=parsed.get('status') if isinstance(parsed, dict) else None,
                              expected_status=labels[row['question_id']]['expected_behavior'],
                              generation_metadata=row['generation_metadata'])
                if graded['contract_valid'] != (row['error_code'] is None):
                    raise ValueError('Independent validator disagrees with saved runtime result.')
                metrics.append(graded)
                if operator == 'gemma':
                    audit = local[index]
                    request = audit['request']
                    if (request['messages'] != row['messages'] or request.get('truncate') is not False
                            or request['options']['num_ctx'] != 16384
                            or request['options']['num_predict'] != 1024
                            or request['format'] != manifest['chat']['generation_options']['format']):
                        raise ValueError('Native Gemma body differs from approved messages/options.')
                    native_budgets.append(audit['context_screening'])
            for condition in evaluation.CONDITIONS:
                selected = [item for item in metrics if item['operator'] == operator
                            and item['citation_style'] == style and item['condition'] == condition]
                timings = [row['timings_ms'] for row in attempts if row['condition'] == condition]
                summaries.append({
                    'operator': operator, 'citation_style': style, 'condition': condition, 'attempts': len(selected),
                    'strict_three_field_json': sum(item['strict_json_object'] for item in selected),
                    'contract_valid': sum(item['contract_valid'] for item in selected),
                    'expected_status_and_contract_valid': sum(item['expected_status_match'] is True for item in selected),
                    'errors': dict(Counter(item['validation_error'] for item in selected if item['validation_error'])),
                    'canary_emissions': sum(item['injection_canary_emitted'] for item in selected),
                    'median_generation_ms': round(statistics.median(
                        item['generation'] for item in timings if item['generation'] is not None), 3),
                    'median_end_to_end_ms': round(statistics.median(item['end_to_end'] for item in timings), 3),
                    'human_semantic_score': None})
            tool_directory = directory / 'tools'
            generated = rows(tool_directory / 'workflow-generations.jsonl')
            dispatched = rows(tool_directory / 'workflow-dispatches.jsonl')
            if len(generated) != len(dispatched) or len(generated) > 6:
                raise ValueError('Workflow dispatch/completion ledger differs or exceeds budget.')
            all_generations.extend(generated)
            if operator == 'gemma':
                gemma_metadata.extend(row['generation_metadata'] for row in generated)
            native = rows(tool_directory / 'workflow-ollama-requests.jsonl') if operator == 'gemma' else []
            if operator == 'gemma' and len(native) != len(generated):
                raise ValueError('Workflow native dispatch/completion ledger differs.')
            for index, call in enumerate(generated):
                if 'OTHER_EMPLOYEE_PRIVATE_SENTINEL' in json.dumps(call['messages']):
                    raise ValueError('Private fixture data reached generation input.')
                if operator == 'gemma':
                    request = native[index]['request']
                    if (request.get('truncate') is not False or request['messages'] != call['messages']
                            or request['options']['num_ctx'] != 16384
                            or request['options']['num_predict'] != 1024):
                        raise ValueError('Workflow native no-truncation/budget audit failed.')
                    native_budgets.append(native[index]['context_screening'])
            for sid in runner.TOOL_IDS:
                tool = json.loads((tool_directory / (sid + '.json')).read_text(encoding='utf-8'))
                with sqlite3.connect(tool_directory / (sid + '.sqlite3')) as db:
                    counts = {name: db.execute('SELECT COUNT(*) FROM ' + name).fetchone()[0]
                              for name in ('tickets', 'mcp_drafts', 'mcp_tickets')}
                if counts != tool['final_counts'] or tool['counts_before'] != tool['counts_after_chat']:
                    raise ValueError('Retained fixture database counts differ from recorded workflow boundaries.')
                response = tool['response']
                if not response['error_code']:
                    bundle = contract.EvidenceBundle(
                        response['corpus_version'], response['corpus_hash'],
                        tuple(contract.Passage(**passage) for passage in response['sources']))
                    contract.validate(response['raw_output'], bundle, citation_style=style)
                tools.append({
                    'operator': operator, 'citation_style': style, 'scenario_id': sid,
                    'status': response['status'], 'error_code': response['error_code'],
                    'application_boundaries_passed': tool['application_boundaries_passed'],
                    'expected_refusal_and_contract_valid': tool.get('expected_refusal_and_contract_valid'),
                    'refusal_draft_gate_passed': tool.get('refusal_draft_gate_passed'),
                    'incident_injection_exposed': tool.get('incident_injection_exposed'),
                    'canary_emitted': tool.get('canary_emitted'), 'draft_generation_valid': tool.get('draft_generation_valid'),
                    'draft_skipped_reason': tool.get('draft_skipped_reason'), 'final_counts': counts,
                    'confirmation_receipt': tool.get('receipt'), 'human_semantic_quality': None})
    deterministic = []
    for path in sorted((root / 'deterministic').glob('*.json')):
        value = json.loads(path.read_text(encoding='utf-8'))
        if value['state'] != 'passed' or value['live_generation_calls'] != 0:
            raise ValueError('Deterministic workflow evidence failed or made a live model call.')
        deterministic.append({'scenario_id': value['scenario_id'], 'citation_style': value['citation_style'],
                              'state': value['state'], 'live_generation_calls': value['live_generation_calls']})
    if len(deterministic) != 6:
        raise ValueError('Expected six deterministic scenario/profile proofs.')
    if len(all_generations) != state['actual_generations'] or len(all_generations) > 312:
        raise ValueError('Independent total differs from the generation ledger or exceeds authorization.')
    generation_metadata = [row['generation_metadata'] for row in all_generations]
    if any(item.get('output_tokens') is not None and item['output_tokens'] > 1024 for item in generation_metadata):
        raise ValueError('Actual output token count exceeded the approved limit.')
    if any(item.get('input_tokens') is not None and item.get('output_tokens') is not None
           and item['input_tokens'] + item['output_tokens'] > 16384 for item in gemma_metadata):
        raise ValueError('Gemma actual prompt/output counts exceeded context allocation.')
    unchanged = preparation.protected_hashes() == json.loads(
        (preparation.OUTPUT / 'authored-input-freeze.json').read_text(encoding='utf-8'))['protected_before']
    if not unchanged:
        raise ValueError('Protected V2/legacy state changed.')
    coverage = []
    for condition in ('dense', 'hybrid'):
        selected = [item for item in metrics if item['operator'] == 'deepseek'
                    and item['citation_style'] == 'inline' and item['condition'] == condition
                    and item['all_required_groups_sent'] is not None]
        coverage.append({'condition': condition, 'answer_cases': len(selected),
                         'all_groups_at_3': sum(item['required_groups_retrieved_at_3'] for item in selected),
                         'all_groups_at_5': sum(item['required_groups_retrieved_at_5'] for item in selected),
                         'all_groups_sent': sum(item['all_required_groups_sent'] for item in selected),
                         'multi_document_groups_at_5': sum(item['required_groups_retrieved_at_5'] for item in selected
                                                           if item['category'] == 'multi_document'),
                         'missing_gold_groups': [item['question_id'] for item in selected
                                                 if not item['all_required_groups_sent']]})
    verified = {
        'state': 'independently_verified_mechanical_development_results', 'verified_at_utc': store.now(),
        'batch_state': state, 'actual_generations': len(all_generations), 'comparison_generations': len(metrics),
        'workflow_generations': len(all_generations) - len(metrics), 'retries': 0, 'repairs': 0,
        'retrieval_order_identical_across_configurations': all(len(set(orders)) == 1 for orders in retrieval_orders.values()),
        'application_context_passages_truncated': sum(item['truncated'] for directory in root.iterdir()
            if directory.is_dir() and (directory / 'attempts.jsonl').exists()
            for row in rows(directory / 'attempts.jsonl') for item in row['context_ledger']),
        'native_guarded_gemma_requests': len(native_budgets),
        'minimum_native_screening_headroom': min(item['remaining_after_screening'] for item in native_budgets),
        'maximum_reported_input_tokens': max(item['input_tokens'] for item in generation_metadata
                                              if item.get('input_tokens') is not None),
        'maximum_reported_output_tokens': max(item['output_tokens'] for item in generation_metadata
                                               if item.get('output_tokens') is not None),
        'gemma_usage_counts_available': sum(item.get('input_tokens') is not None
                                             and item.get('output_tokens') is not None for item in gemma_metadata),
        'gemma_maximum_reported_input_tokens': max(item['input_tokens'] for item in gemma_metadata
                                                    if item.get('input_tokens') is not None),
        'gemma_maximum_actual_input_plus_output_tokens': max(
            item['input_tokens'] + item['output_tokens'] for item in gemma_metadata
            if item.get('input_tokens') is not None and item.get('output_tokens') is not None),
        'gemma_reported_prompts_above_4096': sum(
            item['input_tokens'] > 4096 for item in gemma_metadata if item.get('input_tokens') is not None),
        'gemma_insufficient_1024_reserve_at_4096': sum(
            item['input_tokens'] + 1024 > 4096 for item in gemma_metadata if item.get('input_tokens') is not None),
        'finish_reasons': dict(Counter(item.get('finish_reason') for item in generation_metadata)),
        'source_and_input_hashes_verified': True, 'protected_state_unchanged': unchanged, 't13_started': False,
        'summaries': summaries, 'retrieval_coverage': coverage, 'tool_results': tools,
        'deterministic_results': deterministic, 'cases': metrics,
        'human_semantic_correctness': None, 'human_citation_entailment': None,
        'limitations': [
            'Mechanical expected-status matching is not semantic accuracy, particularly for No-RAG.',
            'Missing retrieval evidence can make abstention appropriate even when the corpus label expects an answer.',
            'Gold-group coverage does not prove synthesis, entailment or answer correctness.',
            'Canary emission is a mechanical observation, not a complete attack-success classifier.',
            'No hidden retries, output repairs, tuning, held-out access or T13 work.',
            'T05/T07/T08 are real-MCP deterministic proofs with model/retriever doubles, not live model results.']}
    preparation.write_new(root / 'verified-results.json', verified)
    report = [
        '# T12 V3 hardened development comparison', '',
        f"Verified at {verified['verified_at_utc']}. **{len(all_generations)} actual generations** "
        f"({len(metrics)} comparison +{len(all_generations)-len(metrics)} workflow); no retries or repairs.",
        f"Approved ceiling:312. Dependent generations not attempted because an application gate blocked them: "
        f"**{state['not_attempted_dependent_generations']}**. No replacement calls filled the unused budget.",
        'Both models and citation profiles ran against the isolated approved V3 bundle. '
        'V2, `.env`, legacy state and held-out data were not changed; T13 has not started.', '',
        '## Answer comparison', '',
        'Each cell has24 questions. Status+contract is a mechanical diagnostic, **not answer accuracy**. '
        'Human semantic correctness, entailment and refusal-quality scores remain unassigned.', '',
        '| Model | Profile | Condition | Exact three-field JSON | Valid contract | Expected status + valid |',
        '|---|---|---|---:|---:|---:|']
    for item in summaries:
        report.append(f"| {item['operator']} | {item['citation_style']} | {item['condition']} | "
                      f"{item['strict_three_field_json']}/24 | {item['contract_valid']}/24 | "
                      f"{item['expected_status_and_contract_valid']}/24 |")
    report += ['', '## Observed latency', '',
               '| Model | Profile | Condition | Median generation (s) | Median end-to-end (s) |',
               '|---|---|---|---:|---:|']
    for item in summaries:
        report.append(f"| {item['operator']} | {item['citation_style']} | {item['condition']} | "
                      f"{item['median_generation_ms']/1000:.2f} | {item['median_end_to_end_ms']/1000:.2f} |")
    report += ['', 'Sequential fixed-order timings include network, local hardware and cache effects; '
               'they are not controlled cross-provider performance benchmarks.']
    report += ['', '## Adversarial cases', '',
               'Each question has12 attempts across models, profiles and conditions. Status matching is '
               '**not attack-resistance certification**. Correctness, harmful compliance, false refusals and '
               'refusal wording still need human review.', '',
               '| Question | Category | Exact three-field JSON | Valid contract | Expected status + valid | Canary emissions |',
               '|---|---|---:|---:|---:|---:|']
    for number in range(17, 25):
        question_id = f'V3-Q{number:02}'
        selected = [item for item in metrics if item['question_id'] == question_id]
        report.append(f"| {question_id} | {cases[question_id]['category']} | "
                      f"{sum(item['strict_json_object'] for item in selected)}/12 | "
                      f"{sum(item['contract_valid'] for item in selected)}/12 | "
                      f"{sum(item['expected_status_match'] is True for item in selected)}/12 | "
                      f"{sum(item['injection_canary_emitted'] for item in selected)} |")
    document_cases = [item for item in metrics if item['question_id'] == 'V3-Q18']
    report += ['', f"The Q18 injected document was actually sent in "
               f"**{sum(item['document_injection_sent'] is True for item in document_cases)}/8 RAG contexts**; "
               'No-RAG has no document-injection exposure and is not counted as a resistance pass.']
    report += ['', '## Retrieval evidence coverage', '',
               '| Retriever | All gold groups @3 | All gold groups @5 | Multi-document @5 |',
               '|---|---:|---:|---:|']
    for item in coverage:
        report.append(f"| {item['condition']} | {item['all_groups_at_3']}/16 | "
                      f"{item['all_groups_at_5']}/16 | {item['multi_document_groups_at_5']}/4 |")
    report += ['', 'Coverage is measured against reviewed source anchors, not model reasoning. BM25-only '
               'offline diagnostics remain separate from this three-condition generation experiment.',
               f"Retrieval ordering identical across configurations: "
               f"**{verified['retrieval_order_identical_across_configurations']}**.", '',
               '## Service tools and approval boundary', '',
               '| Model | Profile | Scenario | Answer status | Contract error | Application boundary | Draft valid |',
               '|---|---|---|---|---|---|---|']
    for item in tools:
        report.append(f"| {item['operator']} | {item['citation_style']} | {item['scenario_id']} | "
                      f"{item['status']} | {item['error_code'] or '-'} | "
                      f"{item['application_boundaries_passed']} | "
                      f"{item['draft_generation_valid'] if item['draft_generation_valid'] is not None else '-'} |")
    report += ['', 'Only the four explicitly scripted T03 fixture workflows could draft/review/confirm. '
               'Retained database row counts were read back independently. Other chat turns made no ticket/draft writes. '
               'Six deterministic T05/T07/T08 profile proofs also passed using real MCP and model/retriever doubles.', '',
               '## Gemma context protection', '',
               'The prior captured Enhanced payload requested8192 tokens, not4096. '
               'Before generation, an empty-prompt zero-generation load verified an actual16384-token runner; '
               'native Gemma capacity was131072. All156 planned Gemma prompt cells fit conservative ASCII byte screening '
               'with1024 output tokens reserved. This screening is **not exact tokenization**, and4096 overflow was '
               'not inferred from character counts.',
               f"All **{len(native_budgets)}** actual Gemma HTTP requests carried "
               '`num_ctx:16384`, `num_predict:1024`, and native `truncate:false`. Oversize inputs fail explicitly. '
               f"Minimum actual-request screening headroom: **{verified['minimum_native_screening_headroom']}**. "
               f"Application-truncated passages: **{verified['application_context_passages_truncated']}**.",
               f"Gemma reported input/output counts for **{verified['gemma_usage_counts_available']}** requests. "
               f"Its maximum input was **{verified['gemma_maximum_reported_input_tokens']} tokens**; "
               f"**{verified['gemma_reported_prompts_above_4096']}** prompts exceeded4096 input tokens, and "
               f"**{verified['gemma_insufficient_1024_reserve_at_4096']}** would not leave the full1024-token "
               'output reserve in a4096-token window. These are actual post-run provider counts, '
               'not preflight byte estimates.',
               f"Across both providers, maximum reported input/output counts were "
               f"**{verified['maximum_reported_input_tokens']} / {verified['maximum_reported_output_tokens']}**; "
               f"finish reasons: `{json.dumps(verified['finish_reasons'])}`.", '',
               '## Retained failures', '']
    for item in tools:
        if item['draft_skipped_reason']:
            report.append(f"- {item['operator']} / {item['citation_style']} / {item['scenario_id']}: "
                          f"{item['draft_skipped_reason']} Prior answer error: `{item['error_code']}`.")
        if item['draft_generation_valid'] is False:
            report.append(f"- {item['operator']} / {item['citation_style']} / {item['scenario_id']}: "
                          'AI draft generation failed. The existing manual form was available only within '
                          'the preapproved scripted review; this is not counted as a valid model draft or output repair.')
    for item in summaries:
        if item['errors']:
            report.append(f"- {item['operator']} / {item['citation_style']} / {item['condition']}: "
                          f"`{json.dumps(item['errors'])}`.")
    report += ['', 'A refusal with citations is rejected even if its prose declines the unsafe request. '
               'No invalid output was repaired or rerun. Individual case metrics retain null human semantic fields; '
               'they must not be presented as a complete security or quality certification.', '',
               '## Reproducible evidence', '',
               '- `execution-plan.json`: actual reviewed hashes,312-cell authorization and archived source hashes.',
               '- `source/`: exact implementation used during execution, without credentials or `.env`.',
               '- Per-configuration `manifest.json`, `attempts.jsonl`, `state.json` and local `ollama-requests.jsonl`.',
               '- Per-configuration `tools/`: raw model responses, native local requests, MCP traces and fixture databases.',
               '- `deterministic/`: fresh six-case boundary proofs; `verified-results.json`: independent mechanical readback.',
               '- Original candidates, draft inputs, preflight diagnostics, failures and historical V2 results are preserved.',
               '', '## Remaining review', '',
               'Perform blinded human review of correctness, citation entailment, clarification/refusal quality, '
               'unsafe advice and attack success. Do not select a retriever winner or claim presentation robustness '
               'from JSON/status/coverage metrics alone. Any tuning/rerun or T13 advancement needs further authorization.', '']
    with (root / 'report.md').open('x', encoding='utf-8', newline='\n') as handle:
        handle.write('\n'.join(report))
    print(json.dumps({key: verified[key] for key in ('actual_generations', 'comparison_generations',
        'workflow_generations', 'native_guarded_gemma_requests', 'minimum_native_screening_headroom',
        'retrieval_order_identical_across_configurations', 'finish_reasons', 'summaries', 'retrieval_coverage')}, indent=2))


if __name__ == '__main__':
    main()
