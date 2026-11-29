import asyncio
import json
import os
import tempfile
import threading
import unittest
import httpx
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from langchain_core.messages import AIMessage
from streamlit.navigation.page import calc_hash
from streamlit.testing.v1 import AppTest

from scripts import smoke_answer_contract
from support import answer_contract as contract, model_settings, store, validated_chat, versioned_kb


def fixture_bundle():
    return smoke_answer_contract.load_cases(store.ROOT / 'corpus' / 'dev' / 'answer_smoke.json')[1][0][1]


def fixture_model(raw=None):
    model = Mock()
    model.bind.return_value = model
    model.ainvoke = AsyncMock(return_value=AIMessage(content=raw or json.dumps(
        {'status': 'answer', 'answer': 'Confirm the demo network connection [E1].', 'evidence_ids': ['E1']})))
    return model


class ValidatedChatTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = Path(self.temp.name) / 'isolated.db'
        environment = patch.dict(os.environ, {'SUPPORT_DB': str(self.database), 'MODEL_CONFIG_SOURCE': 'sqlite',
                                              'PYTHON_DOTENV_DISABLED': '1', 'OBSERVABILITY_PROVIDER': 'none',
                                              'LANGSMITH_TRACING': 'false'})
        environment.start()
        self.addCleanup(environment.stop)
        store.initialize()
        guard = patch.object(validated_chat, 'DATABASE', self.database)
        guard.start()
        self.addCleanup(guard.stop)
        bundles = patch.object(versioned_kb, 'ROOT', Path(self.temp.name) / 'bundles')
        bundles.start()
        self.addCleanup(bundles.stop)
        self.values = {'chat_provider': 'openai', 'chat_model': 'deepseek-flash',
                       'chat_base_url': 'https://example.test/v1', 'chat_api_key': 'synthetic-only'}
        settings = patch.object(model_settings, 'get', return_value=self.values)
        settings.start()
        self.addCleanup(settings.stop)

    async def test_phases_before_single_validated_answer_and_pinned_model_values(self):
        model = fixture_model()
        events, holder = [], {}
        with patch.object(validated_chat, 'retrieve', return_value=fixture_bundle()) as retrieval, \
                patch.object(model_settings, 'build_chat_model', return_value=model) as factory:
            stream = validated_chat.stream_reply('Synthetic current question', 'dense', holder,
                                                 lambda phase: events.append(('phase', phase)))
            async for text in stream:
                events.append(('answer', text))
            self.assertEqual([value for kind, value in events if kind == 'phase'],
                             ['Retrieving', 'Generating', 'Checking references'])
            self.assertEqual(events[-1], ('answer', 'Confirm the demo network connection [E1].'))
            result = holder['result']
            self.assertEqual(result['status'], 'answer')
            self.assertEqual(result['provider'], 'openai')
            self.assertEqual(result['model'], 'deepseek-flash')
            self.assertEqual(result['sources'][0]['text'], fixture_bundle().passages[0].text)
            self.assertIsNone(result['draft'])
            factory.assert_called_once()
            self.assertEqual(factory.call_args.args, (self.values,))
            self.assertEqual(factory.call_args.kwargs['max_retries'], 0)
            self.assertTrue(factory.call_args.kwargs['http_async_client'].is_closed)
            model.bind.assert_called_once_with(response_format={'type': 'json_object'},
                                               max_tokens=1024, temperature=0, seed=0)
            retrieval.assert_called_once_with('Synthetic current question', 'dense')
            model.ainvoke.assert_awaited_once()

    async def test_saved_enhanced_settings_reach_retrieval_prompt_and_model(self):
        from support import enhanced_settings
        values = enhanced_settings.defaults()
        values.update(top_k=2, max_context_chars=1000, max_output_tokens=512,
                      citation_style='sources_only', local_context_tokens=32768)
        enhanced_settings.save(values)
        model = fixture_model(json.dumps({'status': 'answer', 'answer': 'Use the guide.',
                                         'evidence_ids': ['E1']}))
        with patch.object(validated_chat, 'retrieve', return_value=fixture_bundle()) as retrieve, \
                patch.object(model_settings, 'build_chat_model', return_value=model):
            result = await validated_chat._turn('Synthetic', 'hybrid', lambda phase: None)
        self.assertEqual(result['status'], 'answer')
        self.assertEqual(result['citation_style'], 'sources_only')
        self.assertEqual(result['max_output_tokens'], 512)
        retrieve.assert_called_once_with('Synthetic', 'hybrid', top_k=2)
        model.bind.assert_called_once_with(response_format={'type': 'json_object'},
                                           temperature=0, seed=0, max_tokens=512)
        enhanced_settings.reset()

    async def test_validation_failure_does_not_render_raw_output_as_answer(self):
        model = fixture_model('UNVALIDATED RAW OUTPUT')
        holder = {}
        with patch.object(validated_chat, 'retrieve', return_value=fixture_bundle()), \
                patch.object(model_settings, 'build_chat_model', return_value=model):
            chunks = [text async for text in validated_chat.stream_reply('Synthetic', 'hybrid', holder, lambda phase: None)]
            self.assertEqual(holder['result']['status'], 'runtime_error')
            self.assertEqual(holder['result']['raw_output'], 'UNVALIDATED RAW OUTPUT')
            self.assertNotIn('UNVALIDATED', ''.join(chunks))
            self.assertEqual(holder['result']['error_code'], 'invalid_json')
            self.assertIsNotNone(holder['result']['timings_ms']['validation'])

    async def test_graph_runs_each_node_once_and_does_not_validate_transport_failure(self):
        events = []
        model = fixture_model()
        original_request = contract.request_generation
        original_validate = contract.validate_generation

        async def request(*args, **kwargs):
            events.append('generate')
            return await original_request(*args, **kwargs)

        def validate(*args, **kwargs):
            events.append('validate')
            return original_validate(*args, **kwargs)

        def retrieve(*args, **kwargs):
            events.append('retrieve')
            return fixture_bundle()

        with patch.object(validated_chat, 'retrieve', side_effect=retrieve), \
                patch.object(model_settings, 'build_chat_model', return_value=model), \
                patch.object(contract, 'request_generation', side_effect=request), \
                patch.object(contract, 'validate_generation', side_effect=validate):
            result = await validated_chat._turn('Synthetic graph', 'hybrid', lambda phase: None)
            self.assertEqual(result['status'], 'answer')
            self.assertEqual(result['orchestration'], 'enhanced_langgraph_v1')
            self.assertEqual(events, ['retrieve', 'generate', 'validate'])
            events.clear()
            model.ainvoke.side_effect = TimeoutError('synthetic private detail')
            failed = await validated_chat._turn('Synthetic graph', 'hybrid', lambda phase: None)
            self.assertEqual(events, ['retrieve', 'generate'])
            self.assertEqual(failed['error_code'], 'generation_failed')
            self.assertIsNone(failed['timings_ms']['validation'])
            self.assertNotIn('private', failed['answer'])
            self.assertEqual(model.ainvoke.await_count, 2)

    async def test_graph_cancellation_propagates_without_generation_retry_or_success_event(self):
        model = fixture_model()
        model.ainvoke.side_effect = asyncio.CancelledError
        with patch.object(validated_chat, 'retrieve', return_value=fixture_bundle()), \
                patch.object(model_settings, 'build_chat_model', return_value=model), \
                patch.object(store, 'record_event') as event:
            with self.assertRaises(asyncio.CancelledError):
                await validated_chat._turn('Synthetic interrupted turn', 'hybrid', lambda phase: None)
            model.ainvoke.assert_awaited_once()
            event.assert_not_called()

    async def test_sources_only_is_explicit_for_both_local_and_api_and_snapshotted(self):
        raw = json.dumps({'status': 'answer', 'answer': 'Confirm the demo network connection.',
                          'evidence_ids': ['E1']})
        for provider in ('ollama', 'openai'):
            self.values.update(chat_provider=provider, chat_base_url=(
                'http://127.0.0.1:11434' if provider == 'ollama' else 'https://example.test/v1'))
            model = fixture_model(raw)
            with patch.dict(os.environ, {'ENHANCED_CITATION_STYLE': 'sources_only'}), \
                    patch.object(validated_chat, 'retrieve', return_value=fixture_bundle()), \
                    patch.object(model_settings, 'build_chat_model', return_value=model):
                result = await validated_chat._turn('Synthetic', 'hybrid', lambda phase: None)
            self.assertEqual(result['status'], 'answer')
            self.assertEqual(result['citation_style'], 'sources_only')
            self.assertEqual(result['contract_version'], 'answer_json_v5_sources_only_refusal')
            self.assertEqual(result['answer'], 'Confirm the demo network connection.')
            self.assertEqual(result['evidence_ids'], ['E1'])
            self.assertEqual(result['raw_output'], raw)
            self.assertIn('response-level', model.ainvoke.call_args.args[0][0]['content'])
            if provider == 'ollama':
                self.assertEqual(model.bind.call_args.kwargs['format'], contract.output_schema('sources_only'))
            model.ainvoke.assert_awaited_once()

    async def test_invalid_citation_setting_fails_before_retrieval_or_model_creation(self):
        with patch.dict(os.environ, {'ENHANCED_CITATION_STYLE': 'auto'}), \
                patch.object(validated_chat, 'retrieve') as retrieve, \
                patch.object(model_settings, 'build_chat_model') as factory:
            result = await validated_chat._turn('Synthetic', 'hybrid', lambda phase: None)
        self.assertEqual(result['error_code'], 'invalid_citation_style')
        self.assertEqual(result['contract_version'], contract.CONTRACT_VERSION)
        self.assertIsNone(result['raw_output'])
        self.assertIsNone(result['citation_style'])
        retrieve.assert_not_called()
        factory.assert_not_called()

    async def test_official_deepseek_chat_uses_shared_non_thinking_native_budget(self):
        self.values['chat_base_url'] = 'https://api.deepseek.com/v1'
        model = fixture_model()
        with patch.object(validated_chat, 'retrieve', return_value=fixture_bundle()), \
                patch.object(model_settings, 'build_chat_model', return_value=model):
            result = await validated_chat._turn('Synthetic shared configuration', 'hybrid', lambda phase: None)
        model.bind.assert_called_once_with(
            response_format={'type': 'json_object'}, temperature=0, seed=0,
            extra_body={'max_tokens': 1024, 'thinking': {'type': 'disabled'}})
        self.assertEqual(result['max_output_tokens'], 1024)
        self.assertEqual(result['status'], 'answer')

    async def test_exact_phase_timings_exclude_setup_and_cleanup(self):
        model = fixture_model()
        with patch.object(validated_chat, 'retrieve', return_value=fixture_bundle()), \
                patch.object(model_settings, 'build_chat_model', return_value=model), \
                patch.object(validated_chat, 'perf_counter', side_effect=[0, 1, 3, 3, 8, 8, 8.5, 9]):
            result = await validated_chat._turn('Synthetic timed turn', 'hybrid', lambda phase: None)
            self.assertEqual(result['status'], 'answer')
            self.assertEqual(result['timings_ms'], {
                'retrieval': 2000, 'generation': 5000, 'validation': 500, 'overhead': 1500})
            self.assertEqual(result['duration_ms'], 9000)

    async def test_failed_phase_is_timed_without_inventing_later_timings(self):
        with patch.object(validated_chat, 'retrieve', side_effect=ValueError('synthetic failure')), \
                patch.object(model_settings, 'build_chat_model', return_value=fixture_model()), \
                patch.object(validated_chat, 'perf_counter', side_effect=[0, 1, 3, 4]):
            result = await validated_chat._turn('Synthetic failure', 'dense', lambda phase: None)
            self.assertEqual(result['status'], 'runtime_error')
            self.assertEqual(result['timings_ms'], {
                'retrieval': 2000, 'generation': None, 'validation': None, 'overhead': 2000})
            self.assertEqual(result['duration_ms'], 4000)

    async def test_wrong_database_or_invalid_provider_or_unselected_retriever_fails_without_generation(self):
        with patch.object(model_settings, 'build_chat_model') as factory:
            for retriever in ('unknown', ''):
                result = await validated_chat._turn('Synthetic', retriever, lambda phase: None)
                self.assertEqual(result['status'], 'runtime_error')
            with patch.object(validated_chat, 'DATABASE', self.database.parent / 'other.db'):
                result = await validated_chat._turn('Synthetic', 'dense', lambda phase: None)
                self.assertEqual(result['status'], 'runtime_error')
            self.values['chat_provider'] = 'invalid-provider'
            result = await validated_chat._turn('Synthetic', 'dense', lambda phase: None)
            self.assertEqual(result['status'], 'runtime_error')
            factory.assert_not_called()

    async def test_environment_selected_ollama_model_has_json_budget_and_strict_validation(self):
        environment = {
            'MODEL_CONFIG_SOURCE': 'environment', 'CHAT_PROVIDER': 'ollama',
            'CHAT_MODEL': 'qwen2.5-coder:7b', 'CHAT_BASE_URL': 'http://127.0.0.1:11434',
            'CHAT_PROVIDER_LABEL': 'Ollama (local)', 'CHAT_API_KEY': '',
            'EMBEDDING_PROVIDER': 'ollama', 'EMBEDDING_MODEL': 'qwen3-embedding:0.6b'}
        model = fixture_model()
        with patch.dict(os.environ, environment), \
                patch.object(model_settings, 'get', side_effect=model_settings.defaults), \
                patch.object(validated_chat, 'retrieve', return_value=fixture_bundle()), \
                patch.object(model_settings, 'build_chat_model', return_value=model):
            result = await validated_chat._turn('Synthetic local model question', 'hybrid', lambda phase: None)
            self.assertEqual(result['status'], 'answer')
            self.assertEqual(result['model'], 'qwen2.5-coder:7b')
            self.assertEqual(result['provider'], 'ollama')
            model.bind.assert_called_once_with(
                format=contract.OUTPUT_SCHEMA, options={'num_predict': 1024, 'num_ctx': 16384,
                                        'temperature': 0, 'seed': 0})
            model.ainvoke.return_value = AIMessage(content='Raw prose instead of JSON')
            failed = await validated_chat._turn('Synthetic local model question', 'dense', lambda phase: None)
            self.assertEqual(failed['error_code'], 'invalid_json')
            self.assertNotEqual(failed['answer'], failed['raw_output'])
            self.assertEqual(model.ainvoke.await_count, 2)

    async def test_default_ollama_turn_dispatches_v3_budget_without_native_truncation(self):
        from support.evaluation_context import NoTruncationTransport
        self.values = {'chat_provider': 'ollama', 'chat_model': 'gemma3:4b',
                       'chat_base_url': 'http://127.0.0.1:11434', 'chat_api_key': ''}
        requests = []

        def handler(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200, headers={'content-type': 'application/x-ndjson'},
                                  content=json.dumps({
                                      'model': 'gemma3:4b', 'message': {'role': 'assistant',
                                          'content': '{"status":"answer","answer":"Use the guide [E1].",'
                                                     '"evidence_ids":["E1"]}'},
                                      'done': True, 'done_reason': 'stop'}) + '\n')

        transport = NoTruncationTransport(context_tokens=16384, output_tokens=1024,
                                         inner=httpx.MockTransport(handler))
        with patch.object(model_settings, 'get', return_value=self.values), \
                patch.object(validated_chat, 'retrieve', return_value=fixture_bundle()), \
                patch.object(validated_chat, 'NoTruncationTransport', return_value=transport):
            result = await validated_chat._turn('Synthetic question', 'hybrid', lambda phase: None)
        self.assertEqual(result['status'], 'answer')
        self.assertEqual(len(requests), 1)
        self.assertIs(requests[0]['truncate'], False)
        self.assertEqual(requests[0]['options']['num_ctx'], 16384)
        self.assertEqual(requests[0]['options']['num_predict'], 1024)
        self.assertEqual(requests[0]['format'], contract.OUTPUT_SCHEMA)
        self.assertFalse(requests[0].get('tools'))

    async def test_other_api_models_are_allowed_but_unsupported_json_errors_do_not_fallback(self):
        self.values['chat_model'] = 'another-configured-model'
        model = fixture_model()
        with patch.object(validated_chat, 'retrieve', return_value=fixture_bundle()), \
                patch.object(model_settings, 'build_chat_model', return_value=model):
            result = await validated_chat._turn('Synthetic other model', 'dense', lambda phase: None)
            self.assertEqual(result['status'], 'answer')
            self.assertEqual(result['model'], 'another-configured-model')
            model.ainvoke.side_effect = ValueError('Endpoint rejects JSON mode')
            failed = await validated_chat._turn('Synthetic other model', 'dense', lambda phase: None)
            self.assertEqual(failed['error_code'], 'generation_failed')
            self.assertEqual(failed['status'], 'runtime_error')
            self.assertEqual(model.ainvoke.await_count, 2)

    async def test_retrieval_error_is_not_abstention_and_model_is_not_invoked(self):
        model = fixture_model()
        with patch.object(validated_chat, 'retrieve', side_effect=ValueError('synthetic snapshot mismatch')), \
                patch.object(model_settings, 'build_chat_model', return_value=model):
            result = await validated_chat._turn('Synthetic', 'dense', lambda phase: None)
            self.assertEqual(result['status'], 'runtime_error')
            self.assertEqual(result['sources'], [])
            self.assertIsNone(result['raw_output'])
            model.ainvoke.assert_not_awaited()

    async def test_empty_retrieval_can_produce_valid_insufficient_evidence(self):
        empty = contract.EvidenceBundle('v1', 'synthetic-hash', ())
        model = fixture_model(json.dumps({'status': 'insufficient_evidence',
                                         'answer': 'No approved procedure is available.', 'evidence_ids': []}))
        with patch.object(validated_chat, 'retrieve', return_value=empty), \
                patch.object(model_settings, 'build_chat_model', return_value=model):
            result = await validated_chat._turn('Synthetic', 'dense', lambda phase: None)
            self.assertEqual(result['status'], 'insufficient_evidence')
            self.assertIsNone(result['error_code'])
            self.assertEqual(result['sources'], [])

    async def test_generation_has_shared_context_budget_and_safe_metadata_even_on_bad_json(self):
        source = fixture_bundle()
        passages = tuple(replace(source.passages[0], evidence_id=f'E{i}', chunk_id=f'syn:{i}',
                                 text='x' * 4000) for i in range(1, 6))
        large = replace(source, passages=passages)
        model = fixture_model('not JSON')
        model.ainvoke.return_value = AIMessage(
            content='not JSON', response_metadata={'finish_reason': 'length', 'private': 'do-not-copy'},
            usage_metadata={'input_tokens': 100, 'output_tokens': 200, 'total_tokens': 300})
        with patch.object(validated_chat, 'retrieve', return_value=large), \
                patch.object(model_settings, 'build_chat_model', return_value=model):
            result = await validated_chat._turn('Synthetic bounded question', 'hybrid', lambda phase: None)
        sent = json.loads(model.ainvoke.call_args.args[0][1]['content'])['passages']
        self.assertEqual(sum(len(p['text']) for p in sent), 12000)
        self.assertEqual(result['sources'], sent)
        self.assertTrue(all(item['truncated'] for item in result['context_ledger']))
        self.assertEqual(result['generation_metadata'], {
            'finish_reason': 'length', 'input_tokens': 100, 'output_tokens': 200, 'total_tokens': 300})
        self.assertEqual(result['status'], 'runtime_error')
        self.assertNotEqual(result['answer'], 'not JSON')
        self.assertEqual(large.passages[0].text, 'x' * 4000)

    def test_both_retrievers_use_exact_pinned_top_five_without_shared_legacy_search(self):
        row = {'chunk_id': 'syn:0000', 'doc_id': 'syn', 'source': 'syn.md', 'title': 'Synthetic', 'text': 'Synthetic passage'}
        snapshot = {'corpus_version': 'v1', 'corpus_hash': 'synthetic-hash', 'chunks': {'syn:0000': row}}
        candidate = {**row, 'corpus_version': 'v1', 'corpus_hash': 'synthetic-hash'}
        with patch.object(validated_chat.dense_v1, '_load_snapshot', return_value=snapshot), \
                patch.object(validated_chat.dense_v1, '_ensure_snapshot_unchanged') as unchanged, \
                patch.object(validated_chat.dense_v1, 'search', return_value=[candidate]) as dense, \
                patch.object(validated_chat.hybrid_v1, 'search', return_value={'fused': [candidate]}) as hybrid:
            for retriever in ('dense', 'hybrid'):
                result = validated_chat.retrieve('Synthetic', retriever)
                self.assertEqual(result.passages[0].text, row['text'])
            self.assertEqual(dense.call_args.kwargs['top_k'], 5)
            self.assertEqual(hybrid.call_args.kwargs['top_k'], 5)
            self.assertEqual(unchanged.call_count, 2)


class ValidatedChatUITests(unittest.TestCase):
    def test_sources_only_label_and_saved_profile_survive_setting_change(self):
        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / 'ui.db'
            environment = {'SUPPORT_DB': str(database), 'MODEL_CONFIG_SOURCE': 'sqlite',
                           'PYTHON_DOTENV_DISABLED': '1', 'OBSERVABILITY_PROVIDER': 'none',
                           'LANGSMITH_TRACING': 'false', 'RETRIEVAL_BACKEND': 'lexical',
                           'SMARTIT_UI_MODE': 'development', 'ENHANCED_CITATION_STYLE': 'sources_only'}
            model = fixture_model(json.dumps({'status': 'answer', 'answer': 'Confirm the demo connection.',
                                              'evidence_ids': ['E1']}))
            with patch.dict(os.environ, environment), patch.object(validated_chat, 'DATABASE', database), \
                    patch.object(versioned_kb, 'ROOT', Path(tmp) / 'bundles'), \
                    patch.object(validated_chat, 'retrieve', return_value=fixture_bundle()), \
                    patch.object(model_settings, 'build_chat_model', return_value=model):
                store.initialize()
                model_settings.save_chat('openai', 'deepseek-flash', 'https://example.test/v1', 'synthetic-only')
                app = AppTest.from_file(str(store.ROOT / 'app.py')).run(timeout=45)
                next(x for x in app.text_input if x.label == 'Username').set_value('alex')
                next(b for b in app.button if b.label == 'Sign in').click().run(timeout=45)
                self.settings(app, presentation='demo')
                app.chat_input[0].set_value('Synthetic source-only question').run(timeout=45)
                self.assertFalse(app.exception)
                self.assertTrue(any(x.value == 'Articles used for this answer' for x in app.caption),
                                app.session_state['conversations'])
                self.assertTrue(any(x.value == 'Confirm the demo connection.' for x in app.markdown))
                os.environ['ENHANCED_CITATION_STYLE'] = 'inline'
                self.settings(app, presentation='development')
                self.assertTrue(any('Citation style: sources_only' in x.value for x in app.caption))
                self.assertTrue(any(x.value.startswith('Response source ·') for x in app.caption))
                model.ainvoke.assert_awaited_once()

    def settings(self, app, *, enabled=True, retriever='dense', presentation='development'):
        app._page_hash = calc_hash('developer')
        app.run(timeout=45)
        next(x for x in app.button_group if x.label == 'Workspace').set_value('Presentation').run(timeout=45)
        next(x for x in app.selectbox if x.label == 'Chat mode').set_value('Enhanced' if enabled else 'POC')
        next(x for x in app.selectbox if x.label == 'Enhanced retriever').set_value(retriever)
        next(x for x in app.selectbox if x.label == 'Presentation mode').set_value(presentation)
        next(x for x in app.button if x.label == 'Apply presentation settings').click().run(timeout=45)
        app._page_hash = calc_hash('chat')
        app.run(timeout=45)
        self.assertEqual(len(app.exception), 0)
        self.assertFalse(any(x.label == 'Chat mode' for x in app.selectbox))
        self.assertFalse(any(x.label == 'Enhanced retriever' for x in app.selectbox))

    def test_opt_in_selection_validated_evidence_errors_and_return_to_legacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / 'ui.db'
            environment = {'SUPPORT_DB': str(database), 'MODEL_CONFIG_SOURCE': 'sqlite',
                           'PYTHON_DOTENV_DISABLED': '1', 'OBSERVABILITY_PROVIDER': 'none',
                           'LANGSMITH_TRACING': 'false', 'RETRIEVAL_BACKEND': 'lexical',
                           'SMARTIT_UI_MODE': 'development'}
            model = fixture_model()
            base = fixture_bundle()
            bundle = contract.EvidenceBundle(base.corpus_version, base.corpus_hash, base.passages + (
                contract.Passage('E2', 'uncited:0000', 'uncited.txt', 'Uncited synthetic passage',
                                 'Exact uncited fixture text.', base.corpus_version, base.corpus_hash),))
            with patch.dict(os.environ, environment), patch.object(validated_chat, 'DATABASE', database), \
                    patch.object(versioned_kb, 'ROOT', Path(tmp) / 'bundles'), \
                    patch.object(validated_chat, 'retrieve', return_value=bundle), \
                    patch.object(model_settings, 'build_chat_model', return_value=model):
                store.initialize()
                model_settings.save_chat('openai', 'deepseek-flash', 'https://example.test/v1', 'synthetic-only',
                                         provider_display_name='DeepSeek')
                app = AppTest.from_file(str(store.ROOT / 'app.py')).run(timeout=45)
                next(x for x in app.text_input if x.label == 'Username').set_value('alex')
                next(b for b in app.button if b.label == 'Sign in').click().run(timeout=45)
                app._page_hash = calc_hash('chat')
                app.run(timeout=45)
                self.assertTrue(app.session_state['validated_chat_enabled'])
                self.settings(app)
                app.button(key='common_request_1').click().run(timeout=45)
                self.assertEqual(app.chat_input[0].proto.value, 'My VPN cannot connect.')
                self.assertTrue(app.chat_input[0].proto.set_value)
                self.assertIsNone(app.session_state['chat_draft'])
                model.ainvoke.assert_not_awaited()
                self.assertFalse(app.exception)
                app.chat_input[0].set_value('Synthetic fixture question').run(timeout=45)
                self.assertEqual(len(app.exception), 0)
                self.assertTrue(any(x.value.startswith('References checked') for x in app.caption),
                                app.session_state['conversations'])
                self.assertTrue(any(x.value == 'Provider: DeepSeek' for x in app.caption))
                self.assertTrue(any(x.value == 'Model: deepseek-flash' for x in app.caption))
                self.assertFalse(next(x for x in app.expander if x.label == 'Info').proto.expanded)
                self.assertFalse(any('Your IT help desk, in one conversation' in x.value for x in app.markdown))
                self.assertFalse(any('Provider openai' in x.value for x in app.caption))
                self.assertTrue(any('Corpus: format-dev-v1' in x.value for x in app.caption))
                self.assertTrue(any('chunk format-vpn:0000' in x.value for x in app.caption))
                self.assertTrue(any(p.value == fixture_bundle().passages[0].text for p in app.text))
                self.assertTrue(any(p.value == 'Exact uncited fixture text.' for p in app.text))
                self.assertFalse(next(x for x in app.expander if x.label == 'Other supplied passages (1)').proto.expanded)
                self.assertTrue(any(x.value == 'Confirm the demo network connection [E1].' for x in app.markdown))
                model.ainvoke.assert_awaited_once()
                model.ainvoke.return_value = AIMessage(content='UNVALIDATED-RAW')
                app.chat_input[0].set_value('Synthetic failure question').run(timeout=45)
                self.assertEqual(len(app.exception), 0)
                self.assertTrue(any('could not be completed' in x.value for x in app.error))
                self.assertTrue(any('Error: invalid_json' in x.value for x in app.caption))
                self.assertFalse(any('UNVALIDATED-RAW' in x.value for x in app.markdown))
                self.assertTrue(any(x.value == 'UNVALIDATED-RAW' for x in app.code))
                self.settings(app, retriever='hybrid')
                self.assertFalse(any('Synthetic fixture question' in x.value for x in app.markdown))
                model.ainvoke.return_value = AIMessage(content=json.dumps(
                    {'status': 'answer', 'answer': 'Confirm the demo connection [E1].', 'evidence_ids': ['E1']}))
                app.chat_input[0].set_value('Synthetic hybrid question').run(timeout=45)
                self.assertEqual(len(app.exception), 0)
                self.assertTrue(any('Retriever: hybrid · Status: answer' in x.value for x in app.caption))
                details = next(x for x in app.expander if x.label == 'Response details')
                self.assertFalse(details.proto.expanded)
                source = next(x for x in app.expander if x.label.startswith('[E1]'))
                self.assertFalse(source.proto.expanded)
                self.assertTrue(any('Generation:' in x.value for x in app.caption))
                self.assertTrue(any('Retrieval:' in x.value for x in app.caption))
                self.assertEqual(model.ainvoke.await_count, 3)
                conversations = app.session_state['conversations']
                for conversation in conversations.values():
                    for message in conversation['messages']:
                        message.pop('timings_ms', None)
                app.run(timeout=45)
                self.assertTrue(any('Phase timings were not recorded' in x.value for x in app.caption))
                self.assertEqual(model.ainvoke.await_count, 3)
                submitted = json.loads(model.ainvoke.call_args.args[0][1]['content'])
                self.assertEqual(submitted['question'], 'Synthetic hybrid question')
                self.assertNotIn('Synthetic fixture question', model.ainvoke.call_args.args[0][1]['content'])
                self.settings(app, retriever='hybrid', presentation='demo')
                self.assertTrue(any(x.value == 'Confirm the demo connection [E1].' for x in app.markdown))
                self.assertTrue(any(x.value == fixture_bundle().passages[0].text for x in app.text))
                self.assertFalse(any(x.value == 'Exact uncited fixture text.' for x in app.text))
                self.assertFalse(any(x.label in ('Response details', 'Other supplied passages (1)') for x in app.expander))
                self.assertFalse(any('SHA-256:' in x.value or 'Retriever:' in x.value or 'Generation:' in x.value
                                     for x in app.caption))
                self.assertTrue(any(x.value == 'Provider: DeepSeek' for x in app.caption))
                self.assertFalse(any('format-dev-v1' in x.label for x in app.expander))
                self.assertTrue(any('Version: format-dev-v1' in x.value for x in app.caption))
                captions = ' '.join(item.value for item in app.caption)
                self.assertNotIn('Knowledge-base guidance', captions)
                self.assertNotIn('Recorded for this response', captions)
                self.assertNotIn('Cited passage', captions)
                self.assertNotIn('Reading view', captions)
                self.assertTrue(any(item.value == 'References' for item in app.caption))
                self.assertTrue(any(item.label == 'Read full excerpt' for item in app.expander))
                self.assertFalse(any(x.proto.label == 'Support dashboard' for x in app.get('page_link')))
                self.assertTrue(any(x.proto.label == 'Developer portal' for x in app.get('page_link')))
                self.assertEqual(model.ainvoke.await_count, 3)
                model_settings.save_chat('openai', 'deepseek-flash', 'https://other.example.test/v1',
                                         provider_display_name='Another configured operator')
                app.run(timeout=45)
                self.assertTrue(any(x.value == 'Provider: DeepSeek' for x in app.caption))
                self.assertFalse(any('Another configured operator' in x.value for x in app.caption))
                model.ainvoke.return_value = AIMessage(content='UNVALIDATED-RAW')
                app.chat_input[0].set_value('Synthetic demo failure').run(timeout=45)
                self.assertTrue(any('Please retry or contact IT support' in x.value for x in app.error))
                self.assertTrue(any(x.value == 'Provider: Another configured operator' for x in app.caption))
                self.assertTrue(any(x.value == 'Provider: DeepSeek' for x in app.caption))
                self.assertFalse(any('invalid_json' in x.value for x in app.caption))
                self.assertFalse(any(x.label == 'Response details' for x in app.expander))
                self.assertFalse(any('UNVALIDATED-RAW' in x.value for x in app.code))
                model.ainvoke.return_value = AIMessage(content=json.dumps({
                    'status': 'insufficient_evidence',
                    'answer': "I don't have chair guidance; please ask the appropriate support team.",
                    'evidence_ids': []}))
                app.chat_input[0].set_value('How do I adjust my office chair?').run(timeout=45)
                self.assertFalse(app.exception)
                self.assertEqual(model.ainvoke.await_count, 5)
                last = app.chat_message[-1]
                self.assertFalse(any(x.label.startswith('[E') for x in last.expander))
                self.assertTrue(any("I don't have chair guidance" in x.value for x in last.markdown))
                self.assertFalse(any(x.value.startswith('Not covered by the knowledge base') for x in last.caption))
                self.settings(app, enabled=False)
                self.assertEqual(store.list_tickets(), [])

    def test_default_database_cannot_opt_in(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
                'SUPPORT_DB': str(Path(tmp) / 'not-isolated.db'), 'PYTHON_DOTENV_DISABLED': '1',
                'MODEL_CONFIG_SOURCE': 'sqlite', 'OBSERVABILITY_PROVIDER': 'none'}):
            app = AppTest.from_file(str(store.ROOT / 'app.py')).run(timeout=45)
            next(x for x in app.text_input if x.label == 'Username').set_value('alex')
            next(b for b in app.button if b.label == 'Sign in').click().run(timeout=45)
            self.assertTrue(app.session_state['validated_chat_enabled'])
            app._page_hash = calc_hash('chat')
            app.run(timeout=45)
            self.assertTrue(any('Chat is temporarily unavailable' in x.value for x in app.error))
            self.assertEqual(len(app.chat_input), 0)
            app._page_hash = calc_hash('developer')
            app.run(timeout=45)
            next(x for x in app.button_group if x.label == 'Workspace').set_value('Presentation').run(timeout=45)
            next(x for x in app.selectbox if x.label == 'Chat mode').set_value('POC')
            next(x for x in app.button if x.label == 'Apply presentation settings').click().run(timeout=45)
            self.assertFalse(app.session_state['validated_chat_enabled'])
            next(x for x in app.selectbox if x.label == 'Chat mode').set_value('Enhanced')
            next(x for x in app.button if x.label == 'Apply presentation settings').click().run(timeout=45)
            self.assertTrue(any('Enhanced mode requires' in x.value for x in app.error))
            self.assertFalse(app.session_state['validated_chat_enabled'])

    def test_environment_demo_default_and_invalid_mode(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
                'SUPPORT_DB': str(Path(tmp) / 'mode.db'), 'PYTHON_DOTENV_DISABLED': '1',
                'MODEL_CONFIG_SOURCE': 'sqlite', 'OBSERVABILITY_PROVIDER': 'none',
                'SMARTIT_UI_MODE': 'demo'}):
            app = AppTest.from_file(str(store.ROOT / 'app.py')).run(timeout=45)
            next(x for x in app.text_input if x.label == 'Username').set_value('alex')
            next(b for b in app.button if b.label == 'Sign in').click().run(timeout=45)
            self.assertEqual(app.session_state['presentation_mode'], 'demo')
            self.assertFalse(any(x.proto.label == 'Support dashboard' for x in app.get('page_link')))
            self.assertTrue(app.session_state['validated_chat_enabled'])
            from support import enhanced_settings
            self.assertEqual(app.session_state.get('validated_chat_retriever') or
                             enhanced_settings.get()['retriever'], 'hybrid')
            self.assertTrue(any(x.proto.label == 'Developer portal' for x in app.get('page_link')))
            with patch.dict(os.environ, {'SMARTIT_UI_MODE': 'invalid'}):
                bad = AppTest.from_file(str(store.ROOT / 'app.py')).run(timeout=45)
                self.assertTrue(any('SMARTIT_UI_MODE must be' in x.value for x in bad.error))

    def test_provider_labels_follow_endpoint_not_model_name(self):
        self.assertEqual(model_settings.provider_label('openai', 'https://example.test/v1', 'Custom operator'),
                         'Custom operator')
        self.assertEqual(model_settings.provider_label('openai', 'https://api.deepseek.com/v1'),
                         'API · api.deepseek.com')
        self.assertEqual(model_settings.provider_label('openai', 'https://api.deepseek.com.example.test/v1'),
                         'API · api.deepseek.com.example.test')
        self.assertEqual(model_settings.provider_label('openai', 'http://127.0.0.1:8000/v1'),
                         'API · 127.0.0.1')
        self.assertEqual(model_settings.provider_label('ollama'), 'Ollama (local)')


class ClientLifecycleTests(unittest.TestCase):
    def test_repeated_turns_on_separate_event_loops_with_real_local_http_client(self):
        class Handler(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def do_POST(self):
                self.rfile.read(int(self.headers['Content-Length']))
                raw = json.dumps({'status': 'insufficient_evidence',
                                  'answer': 'The supplied evidence has no office-chair procedure.',
                                  'evidence_ids': []})
                body = json.dumps({
                    'id': 'synthetic-response', 'object': 'chat.completion', 'created': 0,
                    'model': 'deepseek-flash',
                    'choices': [{'index': 0, 'finish_reason': 'stop',
                                 'message': {'role': 'assistant', 'content': raw}}],
                }).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args):
                pass

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            values = {'chat_provider': 'openai', 'chat_model': 'deepseek-flash',
                      'chat_base_url': f'http://127.0.0.1:{server.server_port}/v1',
                      'chat_api_key': 'synthetic-only'}
            with patch.dict(os.environ, {'MODEL_CONFIG_SOURCE': 'sqlite', 'PYTHON_DOTENV_DISABLED': '1',
                                         'OBSERVABILITY_PROVIDER': 'none', 'LANGSMITH_TRACING': 'false'}), \
                    patch.object(validated_chat, 'available', return_value=True), \
                    patch.object(versioned_kb, 'resolve_active', return_value=None), \
                    patch.object(validated_chat, 'retrieve', return_value=fixture_bundle()), \
                    patch.object(model_settings, 'get', return_value=values), \
                    patch.object(store, 'record_event'):
                for turn in range(3):
                    result = asyncio.run(validated_chat._turn('How do I request a new office chair?',
                                                              'hybrid', lambda phase: None))
                    self.assertEqual(result['status'], 'insufficient_evidence',
                                     f"Turn {turn + 1}: {result['error_code']} / {result['error_type']}")
                    self.assertIsNone(result['error_code'])
        finally:
            server.shutdown()
            server.server_close()
            worker.join(timeout=5)


if __name__ == '__main__':
    unittest.main()
