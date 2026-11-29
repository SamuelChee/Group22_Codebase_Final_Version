import asyncio
from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from langchain_core.messages import AIMessage, HumanMessage
from httpx import AsyncClient, MockTransport, Response
from openai import LengthFinishReasonError
from openai.types.chat import ChatCompletion

from support import answer_contract as contract, evaluation, model_settings, store, versioned_kb


VALUES = {'chat_provider': 'openai', 'chat_provider_label': 'Fictional offline operator',
          'chat_model': 'offline-fixture-model', 'chat_base_url': 'https://example.test/v1',
          'chat_api_key': 'SECRET-MUST-NOT-BE-LOGGED',
          'embedding_provider': 'ollama', 'embedding_model': 'qwen3-embedding:0.6b',
          'embedding_base_url': 'http://127.0.0.1:11434', 'embedding_api_key': ''}
QUESTIONS = store.ROOT / 'corpus' / 'dev' / 'evaluation_candidates_v2.json'
LABELS = store.ROOT / 'corpus' / 'dev' / 'evaluation_labels_v2.draft.json'


class DevelopmentHarnessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Verify the approved synthetic bundle locally; this does not embed or generate.
        cls.inputs = evaluation.load_inputs(QUESTIONS, LABELS, bundle=versioned_kb.open_bundle('v2'))

    def setUp(self):
        active = patch.object(versioned_kb, 'resolve_active', return_value=self.inputs.bundle)
        active.start()
        self.addCleanup(active.stop)
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.config = evaluation.RunConfig()
        self.rows = [dict(chunk, corpus_version=self.inputs.bundle.version,
                          corpus_hash=self.inputs.snapshot['corpus_hash'])
                     for chunk in list(self.inputs.snapshot['chunks'].values())[:5]]
        self.retriever = Mock(return_value=(self.inputs.snapshot, self.rows))

    def model(self):
        def response(messages, **_kwargs):
            user = json.loads(messages[1]['content'])
            passages = user.get('passages', [])
            answer = 'Offline fixture response [E1].' if passages else 'Offline fixture response.'
            return AIMessage(content=json.dumps({'status': 'answer', 'answer': answer,
                                                 'evidence_ids': ['E1'] if passages else []}))
        model = Mock()
        model.ainvoke = AsyncMock(side_effect=response)
        model.bind.return_value = model
        return model

    def reserve(self, name='run', inputs=None, config=None):
        inputs, config = inputs or self.inputs, config or self.config
        return evaluation.prepare_output(
            self.root / name, evaluation.manifest(inputs, config, VALUES, execution='offline_test_doubles'), inputs)

    def records(self, output):
        return [json.loads(line) for line in (output / 'attempts.jsonl').read_text(encoding='utf-8').splitlines()]

    def execute(self, output, model=None, inputs=None, config=None):
        return asyncio.run(evaluation.execute(inputs or self.inputs, config or self.config,
                                              model or self.model(), output, retrieve_fn=self.retriever))

    def approved_inputs(self):
        label_set = self.inputs.labels.model_copy(update={'human_approval': True})
        label_bytes = label_set.model_dump_json().encode('utf-8')
        label_hash = evaluation.digest(label_bytes)
        approval = evaluation.Approval(
            schema_version=1, set_id=self.inputs.questions.set_id,
            question_set_sha256=self.inputs.question_hash, label_set_sha256=label_hash,
            bundle_manifest_hash=self.inputs.bundle.manifest_hash,
            approved_by='Fictional unit-test reviewer, not real approval', approved_at_utc=store.now())
        return replace(self.inputs, labels=label_set, approval=approval, label_hash=label_hash, label_bytes=label_bytes)

    def test_candidate_set_is_explicitly_unapproved_and_source_groups_are_real(self):
        self.assertIsNone(self.inputs.approval)
        self.assertFalse(self.inputs.labels.human_approval)
        self.assertEqual(len(self.inputs.questions.questions), 12)
        self.assertEqual(sum(item.expected_behavior == 'answer' for item in self.inputs.labels.labels), 8)
        self.assertEqual(sum(item.expected_behavior == 'clarify' for item in self.inputs.labels.labels), 2)
        self.assertEqual(sum(item.expected_behavior == 'insufficient_evidence' for item in self.inputs.labels.labels), 2)

    def test_questions_sound_like_employees_without_leaking_gold_or_corpus_versions(self):
        for item in self.inputs.questions.questions:
            with self.subTest(question=item.question_id):
                for padding in ('fictional', 'prototype', 'exercise', 'v2 guide', "i haven't said",
                                'according to', 'what safe checks does the guide allow'):
                    self.assertNotIn(padding, item.query.lower())
        self.assertEqual(self.inputs.questions.questions[8].query, "My email isn't working. Can you help?")
        self.assertNotIn('sign-in', self.inputs.questions.questions[9].query)
        vpn = self.inputs.labels.labels[0]
        self.assertTrue(any('server address' in point for point in vpn.unacceptable_claims))
        self.assertFalse(any('fictional' in point for point in vpn.required_qualifications))
        printing = self.inputs.labels.labels[1]
        self.assertTrue(any('Do not assume the stuck job is a test job' in point
                            for point in printing.acceptable_answer_points))

    def test_live_without_approval_cannot_construct_model_or_create_output(self):
        with patch.object(model_settings, 'build_chat_model') as factory:
            with self.assertRaisesRegex(ValueError, 'human-approved'):
                asyncio.run(evaluation.run_live(self.inputs, self.config, VALUES, self.root / 'denied'))
        factory.assert_not_called()
        self.assertFalse((self.root / 'denied').exists())

    def test_bm25_only_schedule_executes_without_other_conditions(self):
        run_manifest = evaluation.manifest(
            self.inputs, self.config, VALUES, execution='offline_test_doubles', conditions=('bm25',))
        output = evaluation.prepare_output(self.root / 'bm25', run_manifest, self.inputs)
        model = self.model()
        summary = self.execute(output, model=model)
        records = self.records(output)
        self.assertEqual(summary['state'], 'completed')
        self.assertEqual(len(records), 12)
        self.assertEqual(model.ainvoke.await_count, 12)
        self.assertEqual({record['condition'] for record in records}, {'bm25'})
        self.assertTrue(all(record['evidence'] and record['result'] for record in records))
        self.assertEqual(self.retriever.call_count, 12)
        self.assertEqual({call.args[2] for call in self.retriever.call_args_list}, {'bm25'})
        self.assertEqual(evaluation.manifest(
            self.inputs, self.config, VALUES, execution='offline_test_doubles')['conditions'],
            ['no_rag', 'dense', 'hybrid'])

    def test_invalid_conditions_or_changed_schedule_cannot_generate(self):
        for conditions in ((), ('bm25', 'bm25'), ('unknown',)):
            with self.subTest(conditions=conditions), self.assertRaises(ValueError):
                evaluation.manifest(self.inputs, self.config, VALUES,
                                    execution='offline_test_doubles', conditions=conditions)
        output = self.reserve()
        path = output / 'manifest.json'
        run_manifest = json.loads(path.read_text(encoding='utf-8'))
        run_manifest['schedule'] = run_manifest['schedule'][:1]
        evaluation._write(path, run_manifest)
        model = self.model()
        with self.assertRaisesRegex(ValueError, 'reservation changed'):
            self.execute(output, model=model)
        model.ainvoke.assert_not_called()

    def test_development_path_gate_rejects_outside_inputs_before_reading(self):
        outside = self.root / 'not-development.json'
        outside.write_text('{"split":"test"}', encoding='utf-8')
        with patch.object(Path, 'read_bytes', side_effect=AssertionError('Must not read outside inputs')):
            with self.assertRaisesRegex(ValueError, 'development inputs'):
                evaluation._read_dev_json(outside)

    def test_strict_schema_rejects_test_split_wrong_count_duplicate_and_unknown_fields(self):
        original = self.inputs.questions.model_dump()
        invalid = [dict(original, split='test'), dict(original, questions=original['questions'][:11]),
                   dict(original, questions=[original['questions'][0]] * 12),
                   dict(original, gold_answers='must not enter generation inputs')]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(ValueError):
                evaluation.QuestionSet.model_validate(value)

    def test_exact_hash_approval_is_required_and_changes_invalidate_it(self):
        development = self.root / 'dev'
        development.mkdir()
        questions, labels, approval_path = [development / name for name in ('questions.json', 'labels.json', 'approval.json')]
        questions.write_bytes(QUESTIONS.read_bytes())
        labels.write_text(self.inputs.labels.model_copy(update={'human_approval': True}).model_dump_json(),
                          encoding='utf-8')
        approval = evaluation.Approval(
            schema_version=1, set_id=self.inputs.questions.set_id,
            question_set_sha256=evaluation.digest(questions.read_bytes()),
            label_set_sha256=evaluation.digest(labels.read_bytes()),
            bundle_manifest_hash=self.inputs.bundle.manifest_hash,
            approved_by='Fictional test reviewer only', approved_at_utc=store.now())
        approval_path.write_text(approval.model_dump_json(), encoding='utf-8')
        with patch.object(evaluation, 'DEV_ROOT', development):
            approved = evaluation.load_inputs(questions, labels, approval_path=approval_path, require_approval=True)
            self.assertIsNotNone(approved.approval)
            questions.write_bytes(questions.read_bytes() + b'\n')
            with self.assertRaisesRegex(ValueError, 'exact questions'):
                evaluation.load_inputs(questions, labels, approval_path=approval_path, require_approval=True)

    def test_dry_run_never_retrieves_or_constructs_a_model_and_cannot_execute(self):
        with patch.object(evaluation, 'retrieve') as retrieve, patch.object(model_settings, 'build_chat_model') as model:
            run = evaluation.dry_run(self.inputs, self.config, VALUES, self.root / 'dry')
        retrieve.assert_not_called()
        model.assert_not_called()
        self.assertIsNone(run['human_approval'])
        self.assertEqual(len(run['schedule']), 36)
        with self.assertRaisesRegex(ValueError, 'reservation'):
            self.execute(self.root / 'dry')
        self.assertFalse((self.root / 'dry' / 'attempts.jsonl').exists())

    def test_complete_fixture_run_has_36_exact_records_fair_messages_and_no_gold_or_keys(self):
        output = self.reserve()
        model = self.model()
        summary = self.execute(output, model)
        self.assertEqual(summary, {'state': 'completed', 'attempted': 36, 'completed': 36,
                                   'runtime_errors': 0, 'model_invocations': 36, 'expected_attempts': 36})
        records = self.records(output)
        self.assertEqual(len(records), 36)
        self.assertEqual((output / 'questions.json').read_bytes(), self.inputs.question_bytes)
        self.assertEqual((output / 'labels.json').read_bytes(), self.inputs.label_bytes)
        self.assertEqual(self.retriever.call_count, 24)
        self.assertEqual(model.ainvoke.await_count, 36)
        for index in range(0, 36, 3):
            baseline, dense, hybrid = records[index:index + 3]
            self.assertEqual([item['condition'] for item in (baseline, dense, hybrid)], list(evaluation.CONDITIONS))
            self.assertEqual(baseline['messages'][0]['content'], evaluation.BASELINE_PROMPT)
            self.assertEqual(set(json.loads(baseline['messages'][1]['content'])), {'question'})
            self.assertEqual(baseline['retrieved'], [])
            self.assertIsNone(baseline['reference_validity'])
            self.assertIsNone(baseline['retrieval_hit_at_3'])
            self.assertEqual(dense['messages'], hybrid['messages'])
            self.assertEqual(dense['messages'][0]['content'], contract.PROMPT)
            for item in (baseline, dense, hybrid):
                self.assertEqual(item['execution'], 'offline_test_doubles')
                self.assertIsNone(item['human_correctness_score'])
                self.assertIsNone(item['human_citation_support'])
                self.assertIsNone(item['retrieval_hit_at_3'])  # Unapproved draft labels are never scored.
                self.assertGreaterEqual(item['timings_ms']['end_to_end'], 0)
                self.assertEqual(item['model'], VALUES['chat_model'])
                self.assertNotIn('acceptable_answer_points', json.dumps(item['messages']))
                self.assertNotIn('unacceptable_claims', json.dumps(item['messages']))
        model.bind_tools.assert_not_called()
        self.assertNotIn(VALUES['chat_api_key'], ''.join(path.read_text(encoding='utf-8')
                                                       for path in output.iterdir()))
        with self.assertRaises(FileExistsError):
            self.reserve()
        with self.assertRaises(ValueError):
            self.execute(output)

    def test_repeated_fixture_runs_preserve_schedule_prompts_and_output_shapes(self):
        first, second = self.reserve('first'), self.reserve('second')
        self.execute(first)
        self.execute(second)
        strip = lambda path: [(item['question_id'], item['condition'], item['messages'], item['result'])
                              for item in self.records(path)]
        self.assertEqual(strip(first), strip(second))

    def test_truncation_is_identical_for_dense_and_hybrid_and_preserves_originals(self):
        config = evaluation.RunConfig(max_context_chars=30)
        output = self.reserve(config=config)
        self.execute(output, config=config)
        dense, hybrid = self.records(output)[1:3]
        self.assertEqual(dense['context_ledger'], hybrid['context_ledger'])
        self.assertEqual(sum(item['sent_chars'] for item in dense['context_ledger']), 30)
        self.assertTrue(all(item['truncated'] for item in dense['context_ledger']))
        self.assertEqual(dense['retrieved'], self.rows)
        self.assertTrue(all(len(item['text']) == 6 for item in dense['evidence']))

    def test_native_json_was_already_enabled_and_new_manifest_records_it(self):
        run = evaluation.manifest(self.inputs, self.config, VALUES, execution='offline_test_doubles')
        self.assertEqual(run['chat']['response_format'], {'type': 'json_object'})
        self.assertEqual(run['top_k'], 5)
        self.assertEqual(run['harness_version'], 't12-development-11')
        self.assertEqual(run['orchestration'], 'enhanced_langgraph_v1')

    def test_sources_only_config_manifest_messages_and_validation_are_consistent(self):
        with patch.dict(os.environ, {'ENHANCED_CITATION_STYLE': 'sources_only'}):
            config = evaluation.RunConfig()
        self.assertEqual(config.citation_style, 'sources_only')
        output = self.reserve(config=config)
        run = json.loads((output / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(run['prompts']['contract_version'], 'answer_json_v5_sources_only_refusal')
        self.assertEqual(run['configuration']['citation_style'], 'sources_only')
        self.assertEqual(run['prompts']['rag'], contract.prompt_for('sources_only'))
        self.assertEqual(run['prompts']['rag_sha256'],
                         evaluation.digest(run['prompts']['rag'].encode('utf-8')))
        model = self.model()
        def response(messages, **_kwargs):
            passages = json.loads(messages[1]['content']).get('passages', [])
            return AIMessage(content=json.dumps({'status': 'answer', 'answer': 'Offline fixture.',
                                                 'evidence_ids': ['E1'] if passages else []}))
        model.ainvoke.side_effect = response
        summary = self.execute(output, model=model, config=config)
        self.assertEqual(summary['runtime_errors'], 0)
        records = self.records(output)
        self.assertEqual(len(records), 36)
        for row in records:
            self.assertEqual(row['citation_style'], 'sources_only')
            self.assertEqual(row['contract_version'], 'answer_json_v5_sources_only_refusal')
            self.assertEqual(row['messages'][0]['content'],
                             run['prompts']['no_rag' if row['condition'] == 'no_rag' else 'rag'])
            self.assertIsNone(row['human_citation_support'])
        self.assertEqual(records[1]['result']['evidence_ids'], ['E1'])

    def test_failed_json_retains_only_allowlisted_finish_reason_and_usage(self):
        model = self.model()
        model.ainvoke.side_effect = None
        model.ainvoke.return_value = AIMessage(
            content='{"status":"answer"}',
            response_metadata={'finish_reason': 'length', 'secret': VALUES['chat_api_key'],
                               'token_usage': {'prompt_tokens': 200, 'completion_tokens': 1024,
                                               'total_tokens': 1224}})
        output = self.reserve()
        summary = self.execute(output, model)
        self.assertEqual(summary['runtime_errors'], 36)
        for row in self.records(output):
            self.assertEqual(row['error_code'], 'invalid_fields')
            self.assertEqual(row['raw_output'], '{"status":"answer"}')
            self.assertEqual(row['generation_metadata'], {
                'finish_reason': 'length', 'input_tokens': 200, 'output_tokens': 1024, 'total_tokens': 1224})
        self.assertNotIn(VALUES['chat_api_key'], (output / 'attempts.jsonl').read_text())

    def test_top3_and_top5_coverage_are_not_conflated(self):
        inputs = self.approved_inputs()
        labels = list(inputs.labels.labels)
        labels[0] = labels[0].model_copy(update={
            'acceptable_evidence_groups': [[self.rows[0]['chunk_id']], [self.rows[4]['chunk_id']]]})
        label_set = inputs.labels.model_copy(update={'labels': labels})
        label_bytes = label_set.model_dump_json().encode()
        label_hash = evaluation.digest(label_bytes)
        inputs = replace(inputs, labels=label_set, label_bytes=label_bytes, label_hash=label_hash,
                         approval=inputs.approval.model_copy(update={'label_set_sha256': label_hash}))
        output = self.reserve(inputs=inputs)
        self.execute(output, inputs=inputs)
        for row in self.records(output)[1:3]:
            self.assertFalse(row['all_evidence_groups_retrieved_at_3'])
            self.assertTrue(row['all_evidence_groups_retrieved'])
            self.assertTrue(row['retrieval_hit_at_5'])

    def test_provider_timeout_stops_without_retry_and_preserves_failed_attempt(self):
        model = self.model()
        model.ainvoke.side_effect = TimeoutError('No real provider call')
        output = self.reserve()
        summary = self.execute(output, model)
        self.assertEqual(summary['state'], 'stopped_on_failure')
        self.assertEqual(summary['model_invocations'], 1)
        self.assertEqual(summary['runtime_errors'], 1)
        self.assertEqual(self.records(output)[0]['error_code'], 'generation_failed')
        model.ainvoke.assert_awaited_once()
        self.retriever.assert_not_called()

    def test_sdk_length_error_stops_and_records_raw_usage_without_retry(self):
        completion = ChatCompletion.model_validate({
            'id': 'offline', 'created': 0, 'object': 'chat.completion', 'model': 'deepseek-flash',
            'choices': [{'index': 0, 'finish_reason': 'length',
                         'message': {'role': 'assistant', 'content': '{"status":'}}],
            'usage': {'prompt_tokens': 100, 'completion_tokens': 1024, 'total_tokens': 1124}})
        model = self.model()
        model.ainvoke.side_effect = LengthFinishReasonError(completion=completion)
        output = self.reserve()
        summary = self.execute(output, model)
        self.assertEqual(summary['state'], 'stopped_on_failure')
        self.assertEqual(summary['model_invocations'], 1)
        row = self.records(output)[0]
        self.assertEqual(row['error_code'], 'output_token_limit')
        self.assertEqual(row['raw_output'], '{"status":')
        self.assertEqual(row['generation_metadata']['finish_reason'], 'length')
        self.assertEqual(row['generation_metadata']['output_tokens'], 1024)
        self.retriever.assert_not_called()

    def test_retrieval_failure_is_not_empty_evidence_or_success(self):
        self.retriever.side_effect = RuntimeError('No embedding call made')
        output = self.reserve()
        summary = self.execute(output)
        records = self.records(output)
        self.assertEqual(summary['state'], 'stopped_on_failure')
        self.assertEqual(summary['model_invocations'], 1)
        self.assertEqual(len(records), 2)
        self.assertEqual(records[1]['error_code'], 'retrieval_failed')
        self.assertEqual(records[1]['messages'], [])

    def test_malformed_json_is_retained_and_never_repaired(self):
        model = self.model()
        model.ainvoke.return_value = AIMessage(content='not json')
        model.ainvoke.side_effect = None
        output = self.reserve()
        summary = self.execute(output, model)
        self.assertEqual(summary['state'], 'completed_with_errors')
        self.assertEqual(summary['runtime_errors'], 36)
        self.assertEqual(model.ainvoke.await_count, 36)
        self.assertTrue(all(item['raw_output'] == 'not json' and item['error_code'] == 'invalid_json'
                            for item in self.records(output)))

    def test_wrong_snapshot_stops_before_generation_for_that_condition(self):
        self.retriever.return_value = (dict(self.inputs.snapshot, corpus_hash='changed'), self.rows)
        output = self.reserve()
        summary = self.execute(output)
        self.assertEqual(summary['model_invocations'], 1)
        self.assertEqual(self.records(output)[1]['error_code'], 'retrieval_failed')

    def test_reference_validity_is_not_semantic_scoring_and_no_rag_cannot_cite(self):
        model = self.model()
        model.ainvoke.side_effect = None
        model.ainvoke.return_value = AIMessage(content='{"status":"answer","answer":"Claim [E99].","evidence_ids":["E99"]}')
        output = self.reserve()
        self.execute(output, model)
        records = self.records(output)
        self.assertIsNone(records[0]['reference_validity'])
        self.assertFalse(records[1]['reference_validity'])
        self.assertIsNone(records[1]['human_correctness_score'])
        self.assertEqual(records[1]['error_code'], 'unknown_reference')

    def test_live_factory_same_generation_settings_no_tools_client_closed_without_network(self):
        inputs = self.approved_inputs()
        model = self.model()
        with patch.object(model_settings, 'build_chat_model', return_value=model) as factory, \
                patch.object(evaluation, 'execute', AsyncMock(return_value={'state': 'fixture_only'})) as execute:
            summary = asyncio.run(evaluation.run_live(inputs, self.config, VALUES, self.root / 'factory'))
        self.assertEqual(summary['state'], 'fixture_only')
        self.assertEqual(factory.call_args.kwargs['max_retries'], 0)
        self.assertTrue(factory.call_args.kwargs['http_async_client'].is_closed)
        model.bind.assert_called_once_with(response_format={'type': 'json_object'}, max_tokens=1024, temperature=0, seed=0)
        model.bind_tools.assert_not_called()
        execute.assert_awaited_once()

    def test_model_setup_failure_is_persisted_and_does_not_invoke(self):
        with patch.object(model_settings, 'build_chat_model', side_effect=RuntimeError('fixture setup failure')):
            with self.assertRaises(RuntimeError):
                asyncio.run(evaluation.run_live(self.approved_inputs(), self.config, VALUES, self.root / 'setup'))
        state = json.loads((self.root / 'setup' / 'state.json').read_text(encoding='utf-8'))
        self.assertEqual(state['state'], 'setup_failed')
        self.assertEqual(state['model_invocations'], 0)

    def test_retrieval_hit_and_all_groups_have_answerable_only_denominators(self):
        inputs = self.approved_inputs()
        labels = list(inputs.labels.labels)
        outside = next(key for key in inputs.snapshot['chunks'] if key not in {row['chunk_id'] for row in self.rows})
        labels[0] = labels[0].model_copy(update={
            'acceptable_evidence_groups': [[self.rows[0]['chunk_id']], [outside]]})
        label_set = inputs.labels.model_copy(update={'labels': labels})
        label_bytes = label_set.model_dump_json().encode('utf-8')
        label_hash = evaluation.digest(label_bytes)
        inputs = replace(inputs, labels=label_set, label_bytes=label_bytes, label_hash=label_hash,
                         approval=inputs.approval.model_copy(update={'label_set_sha256': label_hash}))
        output = self.reserve(inputs=inputs)
        self.execute(output, inputs=inputs)
        records = self.records(output)
        self.assertTrue(records[1]['retrieval_hit_at_3'])
        self.assertFalse(records[1]['all_evidence_groups_retrieved'])
        for item in records:
            if item['condition'] == 'no_rag' or item['category'] in ('ambiguous', 'unsupported'):
                self.assertIsNone(item['retrieval_hit_at_3'])
                self.assertIsNone(item['all_evidence_groups_retrieved'])

    def test_local_factory_is_configurable_without_changing_shared_generation_budgets(self):
        model = self.model()
        values = dict(VALUES, chat_provider='ollama', chat_model='fictional-local-model:tag',
                      chat_base_url='http://127.0.0.1:11434', chat_api_key='')
        with patch.object(model_settings, 'build_chat_model', return_value=model), \
                patch.object(evaluation, 'execute', AsyncMock(return_value={'state': 'fixture_only'})):
            asyncio.run(evaluation.run_live(self.approved_inputs(), self.config, values, self.root / 'local'))
        model.bind.assert_called_once_with(
            format=contract.OUTPUT_SCHEMA, options={'num_predict': 1024, 'num_ctx': 16384, 'temperature': 0, 'seed': 0})
        model.bind_tools.assert_not_called()

    def test_actual_local_sdk_payload_has_budget_seed_and_temperature_in_options(self):
        values = dict(VALUES, chat_provider='ollama', chat_model='fictional-local-model:tag',
                      chat_base_url='http://127.0.0.1:11434', chat_api_key='')
        with patch.object(evaluation, 'execute', AsyncMock(return_value={'state': 'payload_check_only'})) as execute:
            asyncio.run(evaluation.run_live(self.approved_inputs(), self.config, values, self.root / 'local-payload'))
        bound = execute.call_args.args[2]
        payload = bound.bound._chat_params([HumanMessage(content='Offline request assembly only')], **bound.kwargs)
        self.assertEqual(payload['options']['num_predict'], 1024)
        self.assertEqual(payload['options']['temperature'], 0)
        self.assertEqual(payload['options']['seed'], 0)
        self.assertEqual(payload['options']['num_ctx'], 16384)
        self.assertNotIn('num_predict', payload)
        self.assertNotIn('seed', payload)
        self.assertEqual(payload['format'], contract.OUTPUT_SCHEMA)

    def test_actual_api_sdk_payload_requests_budget_seed_and_temperature_without_sending(self):
        with patch.object(evaluation, 'execute', AsyncMock(return_value={'state': 'payload_check_only'})) as execute:
            asyncio.run(evaluation.run_live(self.approved_inputs(), self.config, VALUES, self.root / 'api-payload'))
        bound = execute.call_args.args[2]
        payload = bound.bound._get_request_payload(
            [HumanMessage(content='Offline request assembly only')], **bound.kwargs)
        self.assertEqual(payload.get('max_completion_tokens', payload.get('max_tokens')), 1024)
        self.assertEqual(payload['temperature'], 0)
        self.assertEqual(payload['seed'], 0)
        self.assertEqual(payload['response_format'], {'type': 'json_object'})
        self.assertNotIn('tools', payload)

    def test_deepseek_native_budget_is_present_on_actual_mock_http_wire(self):
        requests = []

        def respond(request):
            requests.append(json.loads(request.content))
            return Response(200, json={
                'id': 'offline-only', 'object': 'chat.completion', 'created': 0,
                'model': 'deepseek-flash',
                'choices': [{'index': 0, 'finish_reason': 'stop',
                             'message': {'role': 'assistant', 'content': '{"fixture":true}'}}],
                'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15}})

        async def execute(inputs, config, model, output):
            await model.ainvoke([HumanMessage(content='Offline request assembly; no external request')])
            return {'state': 'mock_http_only'}

        values = dict(VALUES, chat_base_url='https://api.deepseek.com/v1', chat_model='deepseek-flash')
        clients = []

        class OfflineClient(AsyncClient):
            def __init__(self, **kwargs):
                super().__init__(transport=MockTransport(respond), **kwargs)
                clients.append(self)

        with patch('httpx.AsyncClient', OfflineClient), \
                patch.object(evaluation, 'execute', side_effect=execute):
            asyncio.run(evaluation.run_live(self.approved_inputs(), self.config, values, self.root / 'native-wire'))
        self.assertTrue(all(client.is_closed for client in clients))
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0]['max_tokens'], 1024)
        self.assertNotIn('max_completion_tokens', requests[0])
        self.assertEqual(requests[0]['response_format'], {'type': 'json_object'})
        self.assertEqual(requests[0]['thinking'], {'type': 'disabled'})
        self.assertNotIn('tools', requests[0])

    def test_tool_call_output_is_rejected_not_executed_and_not_repaired(self):
        model = self.model()
        model.ainvoke.side_effect = None
        model.ainvoke.return_value = AIMessage(
            content='', tool_calls=[{'name': 'create_ticket', 'args': {}, 'id': 'offline-fixture'}])
        output = self.reserve()
        summary = self.execute(output, model)
        self.assertEqual(summary['runtime_errors'], 36)
        self.assertTrue(all(item['error_code'] == 'provider_tool_call' for item in self.records(output)))
        self.assertEqual(model.ainvoke.await_count, 36)
        model.bind_tools.assert_not_called()

    def test_interrupt_retains_attempt_denominator_and_refuses_resume(self):
        model = self.model()
        model.ainvoke.side_effect = asyncio.CancelledError
        output = self.reserve()
        with self.assertRaises(asyncio.CancelledError):
            self.execute(output, model)
        state = json.loads((output / 'state.json').read_text(encoding='utf-8'))
        self.assertEqual(state['state'], 'interrupted')
        self.assertEqual(state['attempted'], 1)
        self.assertEqual(state['completed'], 0)
        self.assertEqual(state['model_invocations'], 1)
        with self.assertRaises(ValueError):
            self.execute(output)

    def test_endpoint_with_embedded_secrets_cannot_be_logged(self):
        values = dict(VALUES, chat_base_url='https://user:password@example.test/v1?key=secret')
        with self.assertRaisesRegex(ValueError, 'credentials'):
            evaluation.manifest(self.inputs, self.config, values, execution='dry_run_no_model_or_retrieval')


if __name__ == '__main__':
    unittest.main()
