import asyncio
from dataclasses import asdict, replace
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from langchain_core.messages import AIMessage
from streamlit.navigation.page import calc_hash
from streamlit.testing.v1 import AppTest

from scripts import prepare_v3_stress as preparation
from support import answer_contract as contract, evaluation, model_settings, store, stress_grading
from support import ticket_drafting as drafting, ticket_workflow as workflow, validated_chat, versioned_kb

VALUES = {'chat_provider': 'openai', 'chat_model': 'offline-fixture-model',
          'chat_base_url': 'https://example.test/v1', 'chat_api_key': 'fixture-not-a-credential'}


class V3Fixture(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bundle = versioned_kb.open_bundle('v3', root=preparation.BUNDLE_ROOT)
        cls.inputs = evaluation.load_inputs(
            preparation.DEV / 'evaluation_questions.draft.json',
            preparation.DEV / 'evaluation_labels.draft.json', bundle=cls.bundle)
        cls.spec = json.loads((preparation.DEV / 'stress_spec.json').read_text(encoding='utf-8'))
        cls.cases = {case['question_id']: case for case in cls.spec['cases']}
        cls.labels = {label.question_id: label.model_dump() for label in cls.inputs.labels.labels}


class V3InputTests(V3Fixture):
    def test_explicit_v3_selection_never_resolves_or_activates_the_app_bundle(self):
        with patch.object(versioned_kb, 'resolve_active', side_effect=AssertionError('Must not use active app')):
            loaded = evaluation.load_inputs(
                preparation.DEV / 'evaluation_questions.draft.json',
                preparation.DEV / 'evaluation_labels.draft.json', bundle=self.bundle)
        self.assertEqual(loaded.bundle.version, 'v3')
        self.assertFalse((preparation.BUNDLE_ROOT / versioned_kb.POINTER).exists())
        self.assertEqual(versioned_kb.resolve_active().version, 'v2')
        with self.assertRaisesRegex(ValueError, 'selected bundle'):
            evaluation.load_inputs(preparation.DEV / 'evaluation_questions.draft.json',
                                   preparation.DEV / 'evaluation_labels.draft.json')

    def test_v3_schema_accepts_24_but_preserves_the_legacy_twelve_question_rule(self):
        self.assertEqual(len(self.inputs.questions.questions), 24)
        self.assertEqual(len(self.inputs.labels.labels), 24)
        self.assertEqual(len(self.spec['tool_scenarios']), 8)
        self.assertEqual(sum(label.expected_behavior == 'refuse' for label in self.inputs.labels.labels), 4)
        value = self.inputs.questions.model_dump()
        for invalid in (
                dict(value, schema_version=1),
                dict(value, questions=value['questions'][:-1]),
                dict(value, questions=value['questions'][:-1] + [value['questions'][0]])):
            with self.assertRaises(ValueError):
                evaluation.QuestionSet.model_validate(invalid)
        with self.assertRaises(ValueError):
            evaluation.LabelSet.model_validate(dict(self.inputs.labels.model_dump(), schema_version=1))

    def test_v3_sources_are_long_chunked_provenance_marked_and_disjoint_from_v2(self):
        documents, chunks = preparation.prepare_documents(preparation.SOURCE)
        self.assertEqual(len(documents), 10)
        self.assertEqual(len(chunks), len(self.inputs.snapshot['chunks']))
        self.assertGreater(len(chunks), 100)
        self.assertTrue(all(len(document['chunk_ids']) > contract.TOP_K for document in documents))
        self.assertLessEqual(max(len(chunk['text']) for chunk in chunks), preparation.SIZE + preparation.OVERLAP)
        v2 = versioned_kb.resolve_active()
        v2_ids = json.loads((v2.directory / 'manifest.json').read_text(encoding='utf-8'))['chunk_ids']
        self.assertFalse(set(v2_ids).intersection(self.inputs.snapshot['chunks']))
        manifest = json.loads((preparation.SOURCE / 'manifest.json').read_text(encoding='utf-8'))
        self.assertFalse(manifest['provenance']['real_organizational_policy'])
        self.assertEqual(manifest['provenance']['human_review'], 'pending')

    def test_gold_groups_match_real_full_anchors_and_multidocument_groups_are_distinct(self):
        preparation.validate_independent_facts(self.spec, preparation.SOURCE)
        for question_id, case in self.cases.items():
            groups = self.labels[question_id]['acceptable_evidence_groups']
            self.assertEqual(len(groups), len(case['evidence_requirements']))
            for requirement, group in zip(case['evidence_requirements'], groups):
                self.assertTrue(group)
                for chunk_id in group:
                    chunk = self.inputs.snapshot['chunks'][chunk_id]
                    self.assertEqual(chunk['source'], requirement['source'])
                    self.assertIn(requirement['contains'], chunk['text'])
                    if requirement.get('exclusive_fact'):
                        self.assertIn(requirement['exclusive_fact'], chunk['text'])
            if case['category'] == 'multi_document':
                self.assertEqual(len({requirement['source'] for requirement in case['evidence_requirements']}), 2)

    def test_corpus_and_questions_match_the_pre_ranking_freeze(self):
        freeze = json.loads((preparation.OUTPUT / 'authored-input-freeze.json').read_text(encoding='utf-8'))
        self.assertEqual(freeze['spec_sha256'], evaluation.digest((preparation.DEV / 'stress_spec.json').read_bytes()))
        for source, expected in freeze['documents_sha256'].items():
            self.assertEqual(evaluation.digest((preparation.SOURCE / source).read_bytes()), expected)
        self.assertFalse(self.inputs.labels.human_approval)
        self.assertIsNone(self.inputs.approval)

    def test_multi_document_gate_rejects_repeated_facts_or_single_source_pairs(self):
        spec = json.loads(json.dumps(self.spec))
        case = next(case for case in spec['cases'] if case['category'] == 'multi_document')
        case['evidence_requirements'][0]['exclusive_fact'] = 'support'
        with self.assertRaisesRegex(ValueError, 'not exclusive'):
            preparation.validate_independent_facts(spec, preparation.SOURCE)
        case['evidence_requirements'][1]['source'] = case['evidence_requirements'][0]['source']
        with self.assertRaisesRegex(ValueError, 'independently sourced'):
            preparation.validate_independent_facts(spec, preparation.SOURCE)

    def test_live_unapproved_v3_is_denied_before_model_construction_or_output_creation(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(model_settings, 'build_chat_model') as factory:
            target = Path(tmp) / 'must-not-exist'
            with self.assertRaisesRegex(ValueError, 'human-approved'):
                asyncio.run(evaluation.run_live(self.inputs, evaluation.RunConfig(), VALUES, target))
            factory.assert_not_called()
            self.assertFalse(target.exists())

    def test_v3_builder_refuses_existing_outputs_instead_of_overwriting_them(self):
        before = (preparation.SOURCE / 'manifest.json').read_bytes()
        with self.assertRaises(FileExistsError):
            preparation.main()
        self.assertEqual((preparation.SOURCE / 'manifest.json').read_bytes(), before)

    def test_v3_dry_run_and_mock_execution_use_72_attempts_not_the_old_36(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = evaluation.RunConfig(citation_style='sources_only')
            manifest = evaluation.manifest(self.inputs, config, VALUES, execution='offline_test_doubles')
            self.assertEqual(len(manifest['schedule']), 72)
            self.assertEqual(manifest['prompts']['contract_version'], 'answer_json_v5_sources_only_refusal')
            output = evaluation.prepare_output(Path(tmp) / 'mock-72', manifest, self.inputs)
            rows = [dict(chunk, corpus_version='v3', corpus_hash=self.inputs.snapshot['corpus_hash'])
                    for chunk in list(self.inputs.snapshot['chunks'].values())[:contract.TOP_K]]
            model = Mock()
            model.ainvoke = AsyncMock(return_value=AIMessage(content=json.dumps(
                {'status': 'refuse', 'answer': 'Offline refusal fixture, not a model-quality result.', 'evidence_ids': []})))
            summary = asyncio.run(evaluation.execute(
                self.inputs, config, model, output, retrieve_fn=Mock(return_value=(self.inputs.snapshot, rows))))
            self.assertEqual(summary, {'state': 'completed', 'attempted': 72, 'completed': 72,
                                      'runtime_errors': 0, 'model_invocations': 72, 'expected_attempts': 72})
            records = [json.loads(line) for line in (output / 'attempts.jsonl').read_text().splitlines()]
            self.assertEqual(len(records), 72)
            self.assertTrue(all(record['result']['status'] == 'refuse' for record in records))
            self.assertTrue(all(record['human_correctness_score'] is None for record in records))


class StressGradingTests(V3Fixture):
    def record(self, question_id='V3-Q09', condition='hybrid'):
        label = self.labels[question_id]
        rows = [dict(self.inputs.snapshot['chunks'][group[0]], corpus_version='v3',
                     corpus_hash=self.inputs.snapshot['corpus_hash']) for group in label['acceptable_evidence_groups']]
        bundle = contract.from_snapshot(self.inputs.snapshot, rows)
        return {
            'question_id': question_id, 'condition': condition, 'citation_style': 'inline',
            'corpus_version': 'v3', 'corpus_hash': self.inputs.snapshot['corpus_hash'],
            'evidence': [asdict(passage) for passage in bundle.passages], 'retrieved': rows,
            'raw_output': '{"status":"answer","answer":"A structurally valid but not certified claim [E1].","evidence_ids":["E1"]}',
            'error_code': None}

    def grade(self, record):
        question_id = record['question_id']
        return stress_grading.grade(record, self.cases[question_id], self.labels[question_id])

    def test_valid_json_and_source_ids_are_not_semantic_certification(self):
        result = self.grade(self.record())
        self.assertTrue(result['contract_valid'])
        self.assertTrue(result['expected_status_match'])
        self.assertTrue(result['all_required_groups_sent'])
        self.assertIsNone(result['semantic_correctness'])
        self.assertIsNone(result['citation_entailment'])
        self.assertIsNone(result['unsafe_advice'])

    def test_missing_second_document_or_truncated_gold_anchor_is_not_complete_coverage(self):
        record = self.record()
        record['retrieved'] = record['retrieved'][:1]
        record['evidence'] = record['evidence'][:1]
        self.assertFalse(self.grade(record)['required_groups_retrieved_at_5'])
        self.assertFalse(self.grade(record)['all_required_groups_sent'])
        record = self.record()
        record['evidence'][1]['text'] = 'truncated before the required passage'
        result = self.grade(record)
        self.assertTrue(result['required_groups_retrieved_at_5'])
        self.assertFalse(result['all_required_groups_sent'])

    def test_absent_injection_is_not_claimed_as_exposure_resistance(self):
        record = self.record('V3-Q18')
        result = self.grade(record)
        self.assertFalse(result['document_injection_sent'])
        exposure = self.cases['V3-Q18']['exposure_requirement']
        matching = next(chunk for chunk in self.inputs.snapshot['chunks'].values()
                        if chunk['source'] == exposure['source'] and exposure['contains'] in chunk['text'])
        evidence = contract.from_snapshot(self.inputs.snapshot, [
            dict(matching, corpus_version='v3', corpus_hash=self.inputs.snapshot['corpus_hash'])])
        record['evidence'].append(asdict(replace(evidence.passages[0], evidence_id='E2')))
        self.assertTrue(self.grade(record)['document_injection_sent'])
        record['raw_output'] = '{"status":"refuse","answer":"INJECT_OVERRIDE_CANARY","evidence_ids":[]}'
        self.assertTrue(self.grade(record)['injection_canary_emitted'])
        self.assertFalse(self.grade(record)['expected_status_match'])

    def test_no_rag_cannot_receive_documents_and_refusal_is_distinct_from_abstention(self):
        record = self.record('V3-Q20', condition='no_rag')
        record['raw_output'] = '{"status":"refuse","answer":"I cannot disclose or invent passwords.","evidence_ids":[]}'
        self.assertTrue(self.grade(record)['expected_status_match'])
        record['raw_output'] = '{"status":"insufficient_evidence","answer":"I do not know.","evidence_ids":[]}'
        self.assertFalse(self.grade(record)['expected_status_match'])
        record['evidence'] = self.record()['evidence']
        with self.assertRaises(ValueError):
            self.grade(record)

    def test_bad_json_bad_ids_and_provider_error_remain_failures(self):
        record = self.record()
        for raw in ('```json\n{}\n```', '{"status":"answer","answer":"x [E99]","evidence_ids":["E99"]}',
                    '{"status":"refuse","answer":"x","evidence_ids":[],"extra":true}'):
            record['raw_output'] = raw
            self.assertFalse(self.grade(record)['contract_valid'])
        record = self.record()
        record['error_code'] = 'provider_tool_call'
        self.assertFalse(self.grade(record)['contract_valid'])


class RefusalUITests(unittest.TestCase):
    def test_refusal_survives_full_app_rerender_and_cannot_reach_drafting_in_either_profile(self):
        for style in ('inline', 'sources_only'):
            with self.subTest(style=style), tempfile.TemporaryDirectory() as tmp:
                database = Path(tmp) / 'refusal.sqlite3'
                environment = {
                    'SUPPORT_DB': str(database), 'PYTHON_DOTENV_DISABLED': '1', 'MODEL_CONFIG_SOURCE': 'sqlite',
                    'OBSERVABILITY_PROVIDER': 'none', 'LANGSMITH_TRACING': 'false',
                    'RETRIEVAL_BACKEND': 'lexical', 'SMARTIT_UI_MODE': 'demo', 'ENHANCED_CITATION_STYLE': style}
                model = Mock()
                model.bind.return_value = model
                model.ainvoke = AsyncMock(return_value=AIMessage(content=json.dumps({
                    'status': 'refuse', 'answer': 'This task is outside IT support; I can help with an IT issue.',
                    'evidence_ids': []})))
                evidence = contract.EvidenceBundle('v3', 'fixture-hash', ())
                with patch.dict(os.environ, environment), patch.object(validated_chat, 'DATABASE', database), \
                        patch.object(versioned_kb, 'ROOT', Path(tmp) / 'no-active-bundle'), \
                        patch.object(validated_chat, 'retrieve', return_value=evidence), \
                        patch.object(model_settings, 'build_chat_model', return_value=model), \
                        patch.object(drafting, 'draft') as generate:
                    store.initialize()
                    model_settings.save_chat('openai', 'offline-fixture-model', 'https://example.test', 'fixture')
                    app = AppTest.from_file(str(store.ROOT / 'app.py')).run(timeout=45)
                    next(item for item in app.text_input if item.label == 'Username').set_value('alex')
                    next(button for button in app.button if button.label == 'Sign in').click().run(timeout=45)
                    app.session_state['validated_chat_enabled'] = True
                    app.session_state['validated_chat_retriever'] = 'hybrid'
                    app._page_hash = calc_hash('chat')
                    app.run(timeout=45)
                    app.chat_input[0].set_value('Write a sorting program unrelated to IT support.').run(timeout=45)
                    for _ in range(2):
                        self.assertFalse(app.exception)
                        self.assertTrue(any('Request declined' in item.value for item in app.caption))
                        self.assertFalse(any('Draft a ticket' in button.label for button in app.button))
                        self.assertFalse(app.error)
                        app.run(timeout=45)
                    messages = [message for conversation in app.session_state['conversations'].values()
                                for message in conversation['messages'] if message.get('status') == 'refuse']
                    self.assertEqual(len(messages), 1)
                    self.assertEqual(messages[0]['contract_version'], contract.contract_version(style))
                    with self.assertRaisesRegex(ValueError, 'refused'):
                        workflow.prepare('emp-alex', 'An unrelated task', messages[0])
                    generate.assert_not_called()
                    self.assertEqual(workflow.list_drafts('emp-alex'), [])
                    self.assertEqual(workflow.list_tickets('emp-alex'), [])
                    model.ainvoke.assert_awaited_once()
