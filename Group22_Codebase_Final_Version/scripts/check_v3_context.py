"""Screen every V3 prompt and verify a 16K Gemma runner without generating text."""
from dataclasses import asdict
import json
import os
from pathlib import Path
import sys
import urllib.request
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import prepare_v3_stress as preparation
from support import answer_contract as contract, evaluation, service_context, store, ticket_drafting, versioned_kb
from support.evaluation_context import prompt_budget
from support.ticket_core import EvidenceReference

OUTPUT = preparation.OUTPUT / 'context-preflight-001'
GEMMA_DIGEST = '68ceab7e468a31c988b44d5a4984a0e21f58c4f7158c6ce29c1804babac38df7'


def request(path: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode() if payload is not None else None
    with urllib.request.urlopen(urllib.request.Request(
            'http://127.0.0.1:11434' + path, data=data,
            headers={'Content-Type': 'application/json'}), timeout=180) as response:
        return json.load(response)


def main() -> None:
    os.environ.update(PYTHON_DOTENV_DISABLED='1', OBSERVABILITY_PROVIDER='none',
                      LANGSMITH_TRACING='false', LANGCHAIN_TRACING_V2='false')
    if OUTPUT.exists():
        raise FileExistsError('Refusing to overwrite complete or partial context evidence.')
    OUTPUT.mkdir()
    before = preparation.protected_hashes()
    metadata = request('/api/show', {'model': 'gemma3:4b', 'verbose': True})
    info = metadata['model_info']
    if (info.get('general.architecture') != 'gemma3'
            or info.get('gemma3.context_length', 0) < 16384
            or sum(token.startswith('<0x') and token.endswith('>')
                   for token in info.get('tokenizer.ggml.tokens', [])) != 256):
        raise ValueError('Gemma metadata does not meet the checked context-screening assumptions.')
    inventory = request('/api/tags')['models']
    if not any(model['name'] == 'gemma3:4b' and model['digest'] == GEMMA_DIGEST for model in inventory):
        raise ValueError('Gemma model artifact changed.')
    bundle = versioned_kb.open_bundle('v3', root=preparation.BUNDLE_ROOT)
    inputs = evaluation.load_inputs(preparation.DEV / 'evaluation_questions.draft.json',
                                    preparation.DEV / 'evaluation_labels.draft.json', bundle=bundle)
    ranks = json.loads((preparation.OUTPUT / 'retrieval-diagnostics.json').read_text(encoding='utf-8'))
    lookup = {(row['question_id'], row['retriever']): row['retrieved'] for row in ranks['records']}
    config = evaluation.RunConfig(citation_style='inline')
    cases = []
    for question in inputs.questions.questions:
        for condition in evaluation.CONDITIONS:
            rows = [] if condition == 'no_rag' else lookup[(question.question_id, condition)]
            evidence = contract.from_snapshot(inputs.snapshot, rows)
            for style in ('inline', 'sources_only'):
                messages = evaluation.build_messages(question.query, condition, evidence, citation_style=style)
                cases.append({'kind': 'answer_comparison', 'question_id': question.question_id,
                              'condition': condition, 'citation_style': style, 'messages': messages,
                              **prompt_budget(messages, config.local_context_tokens, config.max_output_tokens)})
    spec = json.loads((preparation.DEV / 'stress_spec.json').read_text(encoding='utf-8'))
    tool_rows = {}
    for scenario in spec['tool_scenarios']:
        sid = scenario['scenario_id']
        if sid not in ('V3-T01', 'V3-T02', 'V3-T03', 'V3-T04', 'V3-T06'):
            continue
        snapshot, rows = versioned_kb.search(bundle, scenario['query'], 'hybrid', top_k=contract.TOP_K)
        evidence = contract.from_snapshot(snapshot, rows)
        tool_rows[sid] = {'snapshot': snapshot, 'retrieved': rows}
        for style in ('inline', 'sources_only'):
            database = preparation.OUTPUT / 'tool-workflows' / (sid + '-' + style + '.sqlite3')
            if not database.is_file():
                raise FileNotFoundError('Expected existing offline fixture database: ' + str(database))
            with patch.dict(os.environ, {'SUPPORT_DB': str(database)}):
                services = [service_context.ServiceStatus.model_validate(store.get_service_status(service)).model_dump()
                            for service in service_context.services_for(scenario['query'])]
            messages = contract.messages(scenario['query'], evidence, citation_style=style,
                                         service_snapshot={'services': services})
            cases.append({'kind': 'tool_answer', 'scenario_id': sid, 'citation_style': style, 'messages': messages,
                          **prompt_budget(messages, config.local_context_tokens, config.max_output_tokens)})
            if sid == 'V3-T03':
                sources = [{**asdict(passage), 'reference': EvidenceReference(
                    corpus_version=passage.corpus_version, doc_id=passage.doc_id,
                    chunk_id=passage.chunk_id).model_dump()} for passage in evidence.passages]
                messages = ticket_drafting.messages_for(scenario['query'], sources)
                cases.append({'kind': 'explicit_draft_all_five_sources_upper_bound', 'scenario_id': sid,
                              'citation_style': style, 'messages': messages,
                              **prompt_budget(messages, config.local_context_tokens, config.max_output_tokens)})
    preparation.write_new(OUTPUT / 'prompt-screening.json', {'cases': cases, 'tool_retrieval': tool_rows})
    load_request = {'model': 'gemma3:4b', 'stream': False, 'keep_alive': '20m', 'options': {'num_ctx': 16384}}
    preparation.write_new(OUTPUT / 'load-request.json', load_request)
    loaded = request('/api/generate', load_request)
    preparation.write_new(OUTPUT / 'load-response.json', loaded)
    if (loaded.get('done_reason') != 'load' or loaded.get('response') or loaded.get('thinking')
            or loaded.get('prompt_eval_count', 0) != 0 or loaded.get('eval_count', 0) != 0):
        raise ValueError('Empty-prompt model load was not a zero-generation load response.')
    running = request('/api/ps')
    preparation.write_new(OUTPUT / 'running-models.json', running)
    selected = [model for model in running['models'] if model['digest'] == GEMMA_DIGEST]
    if len(selected) != 1 or selected[0].get('context_length') != 16384:
        raise ValueError('Running Gemma allocation does not match the explicit 16384-token request.')
    after = preparation.protected_hashes()
    if before != after:
        raise ValueError('Protected application/V2 state changed during context preflight.')
    report = {
        'state': 'passed', 'created_at_utc': store.now(), 'generation_calls': 0,
        'ollama_version': request('/api/version'), 'model_digest': GEMMA_DIGEST,
        'native_context_capacity': info['gemma3.context_length'], 'allocated_context_tokens': 16384,
        'max_output_tokens': 1024, 'prompt_cells': len(cases),
        'maximum_rendered_prompt_bytes': max(row['rendered_utf8_bytes'] for row in cases),
        'minimum_screening_headroom': min(row['remaining_after_screening'] for row in cases),
        'exact_prompt_token_counts': None,
        'screening_method': 'ASCII rendered Gemma turn-template UTF-8 bytes +256 allowance +1024 output reserve.',
        'authoritative_overflow_control': 'Native truncate=false on every evaluation Ollama chat HTTP request.',
        'sdk_deviation': 'Installed Ollama SDK lacks truncate; public HTTPX AsyncBaseTransport adds native flag.',
        'installed_server_source': 'https://github.com/ollama/ollama/blob/v0.40.14/server/prompt.go',
        'four_k_overflow_proven': False,
        'four_k_note': 'Character counts are not token counts;4096 was not a certified total prompt/output budget.',
        'legacy_and_active_application_defaults_unchanged': True,
        'question_sha256': inputs.question_hash, 'label_sha256': inputs.label_hash,
        'bundle_manifest_hash': bundle.manifest_hash, 'protected_state_unchanged': True}
    preparation.write_new(OUTPUT / 'report.json', report)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
