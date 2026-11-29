import asyncio
import json
import os
from threading import Event, get_ident
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, Mock, patch

from langchain_core.messages import AIMessage
from langsmith.run_helpers import get_tracing_context
from requests import HTTPError, Response, Session
from streamlit.testing.v1 import AppTest

from support import enhanced_tracing as tracing, revised_ticket_ui, service_context, store
from support import ticket_core as core, ticket_workflow as workflow, validated_chat
from tests import test_revised_drafting as draft_fixtures, test_validated_chat as chat_fixtures

ENVIRONMENT = {
    'SMARTIT_ENHANCED_TRACING': 'true', 'LANGCHAIN_TRACING': '',
    'LANGSMITH_TRACING': 'true', 'LANGCHAIN_TRACING_V2': 'true',
    'LANGSMITH_API_KEY': 'synthetic-tracing-key', 'LANGSMITH_PROJECT': 'synthetic-tracing-project',
    'LANGSMITH_ENDPOINT': 'https://example.test', 'LANGSMITH_WORKSPACE_ID': '',
}


class Capture:
    def __init__(self):
        self.traces = []

    def enqueue(self, runs):
        self.traces.append(runs)
        return True


class TracingConfigurationTests(TestCase):
    def test_default_is_off_even_with_legacy_provider_and_credentials(self):
        with patch.dict(os.environ, {'OBSERVABILITY_PROVIDER': 'langsmith',
                                     'LANGSMITH_API_KEY': 'synthetic'}, clear=True):
            self.assertEqual(tracing.configuration(), (None, None))
            with patch.object(tracing, '_get_exporter') as factory:
                with tracing.operation('disabled', {'question': 'synthetic'}) as root:
                    self.assertIsNone(root.reference())
                    self.assertFalse(get_tracing_context()['enabled'])
                factory.assert_not_called()

    def test_explicit_false_beats_sdk_flags_and_does_not_start_exporter(self):
        with patch.dict(os.environ, dict(ENVIRONMENT, LANGCHAIN_TRACING='false')), \
                patch.object(tracing, '_get_exporter') as factory:
            with tracing.operation('disabled', {}) as root:
                with tracing.span('child') as child:
                    child.output({'answer': 'synthetic'})
                self.assertIsNone(root.reference())
            factory.assert_not_called()
            self.assertFalse(tracing.status()['enabled'])

    def test_application_switch_and_invalid_configuration_are_explicit(self):
        for flag, expected in (('true', True), ('false', False)):
            with patch.dict(os.environ, dict(ENVIRONMENT, SMARTIT_ENHANCED_TRACING=flag)):
                self.assertEqual(tracing.configuration()[0] is not None, expected)
        with patch.dict(os.environ, {'LANGSMITH_TRACING': 'true', 'LANGSMITH_API_KEY': 'synthetic'}, clear=True):
            self.assertIsNone(tracing.configuration()[0])
        for changes in ({'LANGSMITH_API_KEY': ''}, {'LANGCHAIN_TRACING': 'maybe'},
                        {'LANGSMITH_ENDPOINT': 'https://[broken'},
                        {'LANGSMITH_ENDPOINT': 'https://user:secret@example.test'},
                        {'LANGSMITH_PROJECT': ''}):
            with self.subTest(changes=changes), patch.dict(os.environ, dict(ENVIRONMENT, **changes)):
                settings, warning = tracing.configuration()
                self.assertIsNone(settings)
                self.assertTrue(warning)
                with patch.object(tracing, '_get_exporter') as factory, self.assertLogs(tracing.LOGGER, 'WARNING'):
                    with tracing.operation('misconfigured', {}) as root:
                        self.assertIsNone(root.reference())
                factory.assert_not_called()

    def test_nested_payloads_dates_ids_errors_and_context_restoration(self):
        capture = Capture()
        with patch.dict(os.environ, ENVIRONMENT), patch.object(tracing, '_get_exporter', return_value=capture):
            with tracing.operation('root', {'question': 'synthetic text'}) as root:
                tracing.annotate({'ls_model_name': 'synthetic-model'})
                with tracing.span('retrieval', {'query': 'synthetic'}, run_type='retriever') as child:
                    child.output({'passages': [chat_fixtures.fixture_bundle().passages[0]]})
                with self.assertRaises(ValueError):
                    with tracing.span('bad_tool', {'service_id': 'vpn'}, run_type='tool'):
                        raise ValueError('PRIVATE-EXCEPTION-SENTINEL')
                root.output({'answer': 'synthetic'})
            self.assertIsNone(tracing._current.get())
        runs = capture.traces[0]
        self.assertEqual(len(runs), 3)
        self.assertEqual(runs[1]['parent_run_id'], runs[0]['id'])
        self.assertEqual(runs[2]['trace_id'], runs[0]['id'])
        self.assertTrue(runs[1]['dotted_order'].startswith(runs[0]['dotted_order'] + '.'))
        self.assertEqual(runs[1]['extra']['metadata']['ls_model_name'], 'synthetic-model')
        self.assertEqual(runs[2]['error'], 'ValueError')
        self.assertNotIn('PRIVATE-EXCEPTION-SENTINEL', str(runs))
        self.assertNotIn('synthetic-tracing-key', str(runs))
        self.assertTrue(all(run['end_time'] >= run['start_time'] for run in runs))

    def test_cancellation_is_recorded_and_reraised(self):
        capture = Capture()
        with patch.dict(os.environ, ENVIRONMENT), patch.object(tracing, '_get_exporter', return_value=capture):
            with self.assertRaises(asyncio.CancelledError):
                with tracing.operation('cancelled', {}):
                    raise asyncio.CancelledError
        self.assertEqual(capture.traces[0][0]['error'], 'CancelledError')
        self.assertIsNone(tracing._current.get())

    def test_serialization_and_exporter_setup_failures_do_not_replace_operation(self):
        with patch.dict(os.environ, ENVIRONMENT), self.assertLogs(tracing.LOGGER, 'WARNING'):
            with tracing.operation('bad-input', {'unsupported': object()}) as root:
                self.assertIsNone(root.reference())
            with patch.object(tracing, '_get_exporter', side_effect=RuntimeError('PRIVATE')):
                with tracing.operation('exporter-setup', {}) as root:
                    root.output({'result': 'still succeeded'})
            self.assertIn('exporter unavailable', tracing.status()['warning'])
            self.assertNotIn('PRIVATE', tracing.status()['warning'])

    def test_enhanced_switch_does_not_enable_legacy_poc_tracing(self):
        from support import observability

        with patch.dict(os.environ, dict(ENVIRONMENT, OBSERVABILITY_PROVIDER='none')), \
                patch.object(tracing, '_get_exporter') as factory:
            with observability.tracing('emp-alex') as config:
                self.assertFalse(get_tracing_context()['enabled'])
                self.assertEqual(config['run_name'], 'contoso-employee-support')
        factory.assert_not_called()


class ExporterTests(TestCase):
    def settings(self):
        return tracing.Settings('synthetic', 'test', 'https://example.test', None)

    def test_wrapped_http_rejection_has_actionable_safe_warning(self):
        from langsmith.utils import LangSmithError

        response = Response()
        response.status_code = 403
        response._content = b'PRIVATE server body api_key=sentinel'
        cause = HTTPError('PRIVATE request headers', response=response)
        wrapped = LangSmithError('PRIVATE wrapper key=sentinel')
        wrapped.__cause__ = cause
        client = Mock()
        client.create_run.side_effect = wrapped
        exporter = tracing.Exporter(self.settings(), client_factory=lambda **kwargs: client)
        with self.assertLogs(tracing.LOGGER, 'WARNING') as logs:
            exporter.enqueue([{'id': 'one'}])
            self.finish(exporter)
        result = exporter.snapshot()
        self.assertEqual(result['sent'], 0)
        self.assertEqual(result['dropped'], 1)
        self.assertIn('HTTP 403', result['warning'])
        self.assertIn('API-key permissions', result['warning'])
        self.assertNotIn('PRIVATE', str(logs.output) + result['warning'])
        self.assertNotIn('sentinel', str(logs.output) + result['warning'])
        client.read_run.assert_not_called()
        client.create_run.assert_called_once()

    def test_http_guidance_and_cyclic_exception_chains_are_bounded(self):
        for code, expected in ((400, 'schema'), (401, 'Authentication'), (403, 'Access denied'),
                               (404, 'not found'), (413, 'too large'), (429, 'quota'), (503, 'service')):
            response = Response()
            response.status_code = code
            error = HTTPError('PRIVATE', response=response)
            with self.subTest(code=code):
                self.assertIn(f'HTTP {code}', tracing.failure_reason(error))
                self.assertIn(expected, tracing.failure_reason(error))
                self.assertNotIn('PRIVATE', tracing.failure_reason(error))
        error = RuntimeError('PRIVATE')
        error.__cause__ = error
        self.assertEqual(tracing.failure_reason(error), 'RuntimeError')

    def finish(self, exporter):
        exporter.close()
        exporter._worker.join(timeout=3)
        self.assertFalse(exporter._worker.is_alive())

    def test_network_work_and_link_resolution_run_only_on_worker(self):
        calls = []
        client = Mock()
        client.create_run.side_effect = lambda **kwargs: calls.append((get_ident(), kwargs))
        client.get_run_url.return_value = 'https://smith.langchain.com/synthetic-trace'
        factory = Mock(return_value=client)
        exporter = tracing.Exporter(self.settings(), client_factory=factory)
        root_id = 'synthetic-id'
        exporter.enqueue([{'id': root_id, 'name': 'root'}])
        self.finish(exporter)
        self.assertEqual(len(calls), 1)
        self.assertNotEqual(calls[0][0], get_ident())
        self.assertFalse(factory.call_args.kwargs['auto_batch_tracing'])
        self.assertEqual(factory.call_args.kwargs['timeout_ms'], (1000, 1000))
        self.assertEqual(factory.call_args.kwargs['retry_config'].total, 0)
        self.assertTrue(factory.call_args.kwargs['omit_traced_runtime_info'])
        self.assertFalse(factory.call_args.kwargs['otel_enabled'])
        self.assertEqual(exporter.snapshot()['sent'], 1)
        self.assertEqual(exporter.snapshot()['urls'][root_id], client.get_run_url.return_value)
        client.close.assert_called_once()

    def test_blocked_network_never_blocks_request_and_queue_is_bounded(self):
        entered, release = Event(), Event()
        client = Mock()
        client.get_run_url.return_value = 'https://smith.langchain.com/synthetic-trace'

        def blocked(**kwargs):
            entered.set()
            if not release.wait(3):
                raise TimeoutError('Test exporter not released')

        client.create_run.side_effect = blocked
        exporter = tracing.Exporter(self.settings(), client_factory=lambda **kwargs: client, capacity=1)
        self.addCleanup(release.set)
        exporter.enqueue([{'id': 'one'}])
        self.assertTrue(entered.wait(1))
        self.assertTrue(exporter.enqueue([{'id': 'two'}]))
        with self.assertLogs(tracing.LOGGER, 'WARNING'):
            self.assertFalse(exporter.enqueue([{'id': 'three'}]))
        # Exporting is still blocked, but another complete app operation returns.
        with patch.dict(os.environ, ENVIRONMENT), patch.object(tracing, '_get_exporter', return_value=exporter):
            with self.assertLogs(tracing.LOGGER, 'WARNING'):
                with tracing.operation('nonblocking', {}) as root:
                    root.output({'result': 'completed while network is blocked'})
        self.assertTrue(entered.is_set())
        self.assertFalse(release.is_set())
        release.set()
        self.finish(exporter)
        self.assertEqual(exporter.snapshot()['sent'], 2)
        self.assertEqual(exporter.snapshot()['dropped'], 2)

    def test_outage_is_visible_and_no_client_retries_or_raw_exception_text(self):
        factory = Mock(side_effect=ConnectionError('PRIVATE key=sentinel'))
        exporter = tracing.Exporter(self.settings(), client_factory=factory)
        with self.assertLogs(tracing.LOGGER, 'WARNING'):
            exporter.enqueue([{'id': 'one'}])
            exporter.enqueue([{'id': 'two'}])
            self.finish(exporter)
        factory.assert_called_once()
        result = exporter.snapshot()
        self.assertEqual(result['sent'], 0)
        self.assertEqual(result['dropped'], 2)
        self.assertTrue(result['warning'])
        self.assertNotIn('PRIVATE', result['warning'])
        self.assertEqual(result['pending'], 0)

    def test_url_failure_does_not_claim_trace_delivery_failed(self):
        client = Mock()
        client.read_run.side_effect = PermissionError('PRIVATE')
        exporter = tracing.Exporter(self.settings(), client_factory=lambda **kwargs: client)
        with self.assertLogs(tracing.LOGGER, 'WARNING'):
            exporter.enqueue([{'id': 'one'}])
            self.finish(exporter)
        self.assertEqual(exporter.snapshot()['sent'], 1)
        self.assertIn('link', exporter.snapshot()['warning'])

    def test_read_after_write_404_retries_only_lookup_on_worker(self):
        response = Response()
        response.status_code = 404
        missing = HTTPError('PRIVATE', response=response)
        client = Mock()
        root = Mock()
        client.read_run.side_effect = [missing, missing, root]
        client.get_run_url.return_value = 'https://smith.langchain.com/synthetic'
        sleeps = []
        with patch.object(tracing, 'sleep', side_effect=lambda delay: sleeps.append((get_ident(), delay))):
            exporter = tracing.Exporter(self.settings(), client_factory=lambda **kwargs: client)
            exporter.enqueue([{'id': 'one'}])
            self.finish(exporter)
        self.assertEqual([delay for _, delay in sleeps], [1, 2])
        self.assertTrue(all(thread != get_ident() for thread, _ in sleeps))
        client.create_run.assert_called_once()
        self.assertEqual(client.read_run.call_count, 3)
        client.get_run_url.assert_called_once_with(run=root)
        result = exporter.snapshot()
        self.assertEqual(result['sent'], 1)
        self.assertEqual(result['dropped'], 0)
        self.assertIsNone(result['warning'])
        self.assertEqual(result['urls']['one'], client.get_run_url.return_value)

    def test_persistent_read_404_is_bounded_and_visible_without_resubmission(self):
        response = Response()
        response.status_code = 404
        client = Mock()
        client.read_run.side_effect = HTTPError('PRIVATE', response=response)
        with patch.object(tracing, 'sleep') as wait, self.assertLogs(tracing.LOGGER, 'WARNING'):
            exporter = tracing.Exporter(self.settings(), client_factory=lambda **kwargs: client)
            exporter.enqueue([{'id': 'one'}])
            self.finish(exporter)
        self.assertEqual([call.args[0] for call in wait.call_args_list], [1, 2, 4])
        self.assertEqual(client.read_run.call_count, 4)
        client.create_run.assert_called_once()
        client.get_run_url.assert_not_called()
        result = exporter.snapshot()
        self.assertEqual(result['sent'], 1)
        self.assertEqual(result['dropped'], 0)
        self.assertEqual(result['urls'], {})
        self.assertIn('HTTP 404', result['warning'])
        self.assertIn('bounded lookup', result['warning'])
        self.assertNotIn('deployment endpoint', result['warning'])
        self.assertNotIn('PRIVATE', result['warning'])

    def test_read_access_rejection_is_not_retried(self):
        response = Response()
        response.status_code = 403
        client = Mock()
        client.read_run.side_effect = HTTPError('PRIVATE', response=response)
        with patch.object(tracing, 'sleep') as wait, self.assertLogs(tracing.LOGGER, 'WARNING'):
            exporter = tracing.Exporter(self.settings(), client_factory=lambda **kwargs: client)
            exporter.enqueue([{'id': 'one'}])
            self.finish(exporter)
        wait.assert_not_called()
        client.read_run.assert_called_once_with('one')
        self.assertIn('HTTP 403', exporter.snapshot()['warning'])

    def test_real_sdk_serializes_completed_tree_without_environment_or_credentials(self):
        posts = []

        class OfflineSession(Session):
            def request(self, method, url, **kwargs):
                if method != 'POST' or url != 'https://example.test/runs':
                    raise AssertionError('Unexpected SDK request; external network is disabled.')
                posts.append(json.loads(kwargs['data']))
                response = Response()
                response.status_code = 200
                response._content = b'{}'
                return response

        capture = Capture()
        with patch.dict(os.environ, dict(ENVIRONMENT, LANGCHAIN_PRIVATE_METADATA='private-sentinel')), \
                patch.object(tracing, '_get_exporter', return_value=capture):
            with tracing.operation('sdk-root', {'question': 'synthetic'}):
                with tracing.span('sdk-child', {'service_id': 'vpn'}, run_type='tool') as child:
                    child.output({'result': {'id': 'vpn'}})
        with patch.object(tracing.Client, 'read_run', return_value=Mock()), \
                patch.object(tracing.Client, 'get_run_url', return_value='https://smith.langchain.com/synthetic'):
            exporter = tracing.Exporter(self.settings(), client_factory=lambda **kwargs: tracing.Client(
                **kwargs, session=OfflineSession()))
            exporter.enqueue(capture.traces[0])
            self.finish(exporter)
        self.assertEqual(exporter.snapshot()['sent'], 1)
        self.assertEqual(len(posts), 2)
        self.assertEqual(posts[1]['parent_run_id'], posts[0]['id'])
        self.assertEqual(posts[0]['session_name'], ENVIRONMENT['LANGSMITH_PROJECT'])
        self.assertIn('end_time', posts[0])
        self.assertEqual(posts[1]['outputs']['result']['id'], 'vpn')
        self.assertNotIn('private-sentinel', json.dumps(posts))
        self.assertNotIn('synthetic-tracing-key', json.dumps(posts))
        self.assertNotIn('runtime', posts[0]['extra'])


class ChatTracingTests(IsolatedAsyncioTestCase):
    setUp = chat_fixtures.ValidatedChatTests.setUp

    async def traced_turn(self, query='My VPN fails', *, model=None, service_reader=None):
        capture = Capture()
        model = model or chat_fixtures.fixture_model()
        with patch.dict(os.environ, ENVIRONMENT), patch.object(tracing, '_get_exporter', return_value=capture), \
                patch.object(validated_chat, 'retrieve', return_value=chat_fixtures.fixture_bundle()), \
                patch.object(chat_fixtures.model_settings, 'build_chat_model', return_value=model):
            if service_reader:
                with patch.object(service_context, 'read', service_reader):
                    result = await validated_chat._turn(query, 'hybrid', lambda phase: None,
                                                        employee_id='emp-alex', trace_demo=True)
            else:
                result = await validated_chat._turn(query, 'hybrid', lambda phase: None, trace_demo=True)
        return result, capture, model

    async def test_prompt_chunks_raw_output_metadata_and_graph_spans(self):
        model = chat_fixtures.fixture_model()
        model.ainvoke.return_value = AIMessage(
            content=model.ainvoke.return_value.content,
            usage_metadata={'input_tokens': 100, 'output_tokens': 20, 'total_tokens': 120})
        result, capture, model = await self.traced_turn(model=model)
        runs = capture.traces[0]
        self.assertEqual([run['name'] for run in runs],
                         ['enhanced_support_turn', 'retrieve', 'generate', 'answer_model', 'validate'])
        llm = runs[3]
        self.assertEqual(llm['inputs']['messages'], model.ainvoke.call_args.args[0])
        self.assertEqual(llm['outputs']['content'], result['raw_output'])
        self.assertEqual(llm['outputs']['llm_output']['token_usage']['total_tokens'], 120)
        self.assertEqual(llm['extra']['metadata']['ls_model_name'], self.values['chat_model'])
        self.assertEqual(runs[1]['outputs']['bundle']['passages'][0]['text'], result['sources'][0]['text'])
        self.assertEqual(result['langsmith_trace']['run_id'], str(runs[0]['id']))
        self.assertNotIn(self.values['chat_api_key'], str(runs))
        self.assertNotIn('base_url', str(runs))
        model.ainvoke.assert_awaited_once()

    async def test_validation_failure_and_transport_failure_are_distinct(self):
        result, capture, model = await self.traced_turn(model=chat_fixtures.fixture_model('not-json'))
        self.assertEqual(result['error_code'], 'invalid_json')
        self.assertEqual(capture.traces[0][-1]['error'], 'invalid_json')
        self.assertEqual(capture.traces[0][0]['error'], 'invalid_json')
        model = chat_fixtures.fixture_model()
        model.ainvoke.side_effect = TimeoutError('PRIVATE')
        result, capture, model = await self.traced_turn(model=model)
        self.assertEqual(result['error_code'], 'generation_failed')
        self.assertNotIn('validate', [run['name'] for run in capture.traces[0]])
        self.assertEqual(next(run for run in capture.traces[0] if run['name'] == 'answer_model')['error'], 'TimeoutError')
        self.assertNotIn('PRIVATE', str(capture.traces))

    async def test_local_provider_sources_only_records_identity_without_inline_citations(self):
        self.values.update(chat_provider='ollama', chat_model='synthetic-local',
                           chat_base_url='http://127.0.0.1:11434')
        model = chat_fixtures.fixture_model(json.dumps({
            'status': 'answer', 'answer': 'Confirm the synthetic network.', 'evidence_ids': ['E1']}))
        with patch.dict(os.environ, {'ENHANCED_CITATION_STYLE': 'sources_only'}):
            result, capture, model = await self.traced_turn(model=model)
        self.assertEqual(result['status'], 'answer')
        llm = next(run for run in capture.traces[0] if run['name'] == 'answer_model')
        self.assertEqual(llm['extra']['metadata']['ls_provider'], 'ollama')
        self.assertEqual(llm['extra']['metadata']['citation_style'], 'sources_only')
        self.assertNotIn('[E1]', llm['outputs']['content'])
        model.ainvoke.assert_awaited_once()

    async def test_real_mcp_service_reads_have_exact_arguments_results_and_order(self):
        capture = Capture()
        with patch.dict(os.environ, ENVIRONMENT), patch.object(tracing, '_get_exporter', return_value=capture):
            with tracing.operation('real-service-check', {}):
                snapshot = await service_context.read('emp-alex', 'My VPN and Wi-Fi fail.')
        tools = capture.traces[0][1:]
        self.assertEqual([run['name'] for run in tools],
                         ['get_service_status', 'get_service_status', 'find_existing_ticket', 'find_existing_ticket'])
        self.assertEqual([run['inputs'] for run in tools],
                         [{'service_id': 'vpn'}, {'service_id': 'wifi'}, {'service_id': 'vpn'}, {'service_id': 'wifi'}])
        self.assertEqual(tools[0]['outputs']['result']['id'], 'vpn')
        self.assertEqual(len(snapshot['trace']), 4)
        self.assertEqual(workflow.list_drafts('emp-alex'), [])
        self.assertEqual(workflow.list_tickets('emp-alex'), [])

    async def test_service_failure_halts_graph_without_model_or_retrieval(self):
        result, capture, model = await self.traced_turn(
            service_reader=AsyncMock(side_effect=TimeoutError('PRIVATE')))
        self.assertEqual(result['error_code'], 'service_checks_failed')
        self.assertEqual([run['name'] for run in capture.traces[0]], ['enhanced_support_turn', 'check_services'])
        model.ainvoke.assert_not_called()
        self.assertEqual(capture.traces[0][1]['error'], 'TimeoutError')

    async def test_direct_evaluation_entry_does_not_export_despite_enabled_environment(self):
        model = chat_fixtures.fixture_model()
        original_output = model.ainvoke.return_value

        async def invoke(*args, **kwargs):
            self.assertFalse(get_tracing_context()['enabled'])
            return original_output

        model.ainvoke.side_effect = invoke
        with patch.dict(os.environ, ENVIRONMENT), patch.object(tracing, '_get_exporter') as factory, \
                patch.object(validated_chat, 'retrieve', return_value=chat_fixtures.fixture_bundle()), \
                patch.object(chat_fixtures.model_settings, 'build_chat_model', return_value=model):
            result = await validated_chat._turn('synthetic evaluation', 'dense', lambda phase: None)
        self.assertEqual(result['status'], 'answer')
        self.assertNotIn('langsmith_trace', result)
        factory.assert_not_called()

    async def test_streamlit_entry_enables_root_but_disabled_mode_keeps_same_result(self):
        model = chat_fixtures.fixture_model()
        capture, holder = Capture(), {}
        with patch.dict(os.environ, ENVIRONMENT), patch.object(tracing, '_get_exporter', return_value=capture), \
                patch.object(validated_chat, 'retrieve', return_value=chat_fixtures.fixture_bundle()), \
                patch.object(chat_fixtures.model_settings, 'build_chat_model', return_value=model):
            output = [text async for text in validated_chat.stream_reply('synthetic', 'dense', holder, lambda phase: None)]
        self.assertEqual(output, [holder['result']['answer']])
        self.assertEqual(len(capture.traces), 1)
        with patch.dict(os.environ, dict(ENVIRONMENT, LANGCHAIN_TRACING='false')), \
                patch.object(tracing, '_get_exporter') as factory, \
                patch.object(validated_chat, 'retrieve', return_value=chat_fixtures.fixture_bundle()), \
                patch.object(chat_fixtures.model_settings, 'build_chat_model', return_value=model):
            disabled = [text async for text in validated_chat.stream_reply('synthetic', 'dense', holder, lambda phase: None)]
        self.assertEqual(disabled, output)
        factory.assert_not_called()


class TicketTracingTests(TestCase):
    setUp = draft_fixtures.WorkflowTests.setUp

    def test_prepare_draft_model_and_edit_cancel_are_explicit_separate_roots(self):
        workflow.transition('emp-alex', self.draft_id, 'CANCELLED')
        model = Mock()
        model.bind.return_value = model
        model.ainvoke = AsyncMock(return_value=AIMessage(content=draft_fixtures.fields().model_dump_json()))
        capture = Capture()
        values = {'chat_provider': 'openai', 'chat_model': 'synthetic-draft',
                  'chat_base_url': 'https://example.test', 'chat_api_key': 'private-config-sentinel'}
        with patch.dict(os.environ, ENVIRONMENT), patch.object(tracing, '_get_exporter', return_value=capture), \
                patch.object(chat_fixtures.model_settings, 'get', return_value=values), \
                patch.object(chat_fixtures.model_settings, 'build_chat_model', return_value=model):
            draft_id = revised_ticket_ui._action(
                'enhanced_prepare_draft', {'question': draft_fixtures.QUESTION},
                workflow.prepare, 'emp-alex', draft_fixtures.QUESTION, draft_fixtures.RESPONSE)
            revised_ticket_ui._action('enhanced_save_review', {}, workflow.save_review,
                                      'emp-alex', draft_id, draft_fixtures.fields())
            revised_ticket_ui._action('enhanced_edit_draft', {'target': 'DRAFT'}, workflow.transition,
                                      'emp-alex', draft_id, 'DRAFT')
            revised_ticket_ui._action('enhanced_cancel_draft', {'target': 'CANCELLED'}, workflow.transition,
                                      'emp-alex', draft_id, 'CANCELLED')
        self.assertEqual([run['name'] for run in capture.traces[0]],
                         ['enhanced_prepare_draft', 'prepare_saved_draft', 'draft_generation', 'draft_model'])
        llm = capture.traces[0][-1]
        self.assertEqual(llm['inputs']['messages'], model.ainvoke.call_args.args[0])
        self.assertEqual(llm['outputs']['content'], draft_fixtures.fields().model_dump_json())
        self.assertEqual(workflow.get('emp-alex', draft_id)['state'], 'CANCELLED')
        self.assertEqual(workflow.list_tickets('emp-alex'), [])
        self.assertNotIn('private-config-sentinel', str(capture.traces))

    def test_manual_fallback_is_marked_failure_without_ticket_write(self):
        workflow.transition('emp-alex', self.draft_id, 'CANCELLED')
        capture = Capture()
        with patch.dict(os.environ, ENVIRONMENT), patch.object(tracing, '_get_exporter', return_value=capture), \
                patch.object(draft_fixtures.drafting, 'draft', return_value=draft_fixtures.result('ValueError')):
            draft_id = revised_ticket_ui._action(
                'enhanced_prepare_draft', {}, workflow.prepare, 'emp-alex',
                draft_fixtures.QUESTION, draft_fixtures.RESPONSE)
        generation = next(run for run in capture.traces[0] if run['name'] == 'draft_generation')
        self.assertEqual(generation['error'], 'ValueError')
        self.assertEqual(generation['outputs']['draft']['error_type'], 'ValueError')
        self.assertEqual(workflow.get('emp-alex', draft_id)['state'], 'DRAFT')
        self.assertEqual(workflow.list_tickets('emp-alex'), [])

    def test_direct_drafting_runner_has_no_root_or_automatic_cloud_export(self):
        model = Mock()

        async def invoke(*_args, **_kwargs):
            self.assertFalse(get_tracing_context()['enabled'])
            return AIMessage(content=draft_fixtures.fields().model_dump_json())

        model.ainvoke = AsyncMock(side_effect=invoke)
        with patch.dict(os.environ, ENVIRONMENT), patch.object(tracing, '_get_exporter') as factory:
            result = asyncio.run(draft_fixtures.drafting.generate(
                model, draft_fixtures.QUESTION, draft_fixtures.drafting.pinned_sources(draft_fixtures.RESPONSE),
                draft_fixtures.IDENTITY))
        self.assertIsNone(result.error_type)
        factory.assert_not_called()

    def test_saved_review_confirm_and_exact_replay_preserve_ticket_semantics(self):
        capture = Capture()
        with patch.dict(os.environ, ENVIRONMENT), patch.object(tracing, '_get_exporter', return_value=capture):
            revised_ticket_ui._action('enhanced_save_review', {}, workflow.save_review,
                                      'emp-alex', self.draft_id, draft_fixtures.fields())
            draft = workflow.get('emp-alex', self.draft_id)
            snapshot = core.canonical_payload(core.TicketPayload.model_validate(draft['review']))
            receipt = revised_ticket_ui._action('enhanced_confirm_ticket', {'snapshot': draft['review']},
                                                workflow.confirm, 'emp-alex', self.draft_id, snapshot)
            self.assertEqual(workflow.get('emp-alex', self.draft_id)['state'], 'CREATED')
            with store.connection() as db:
                db.execute("UPDATE mcp_drafts SET state='SUBMITTING' WHERE id=?", (self.draft_id,))
            replay = revised_ticket_ui._action('enhanced_recover_submission', {'snapshot': draft['review']},
                                               workflow.recover_submission, 'emp-alex', self.draft_id, snapshot)
        self.assertEqual(receipt['ticket_id'], replay['ticket_id'])
        self.assertTrue(replay['replayed'])
        self.assertEqual(len(workflow.list_tickets('emp-alex')), 1)
        tool = next(run for run in capture.traces[1] if run['name'] == 'create_ticket')
        self.assertEqual(tool['inputs'], draft['review'])
        self.assertEqual(tool['outputs']['receipt'], receipt)
        confirmation = next(run for run in capture.traces[1] if run['name'] == 'confirm_exact_snapshot')
        self.assertEqual([event['kwargs']['state'] for event in confirmation['events']], ['SUBMITTING', 'CREATED'])
        review = next(run for run in capture.traces[0] if run['name'] == 'save_review')
        self.assertEqual(review['outputs']['reviewed_payload'], draft['review'])
        self.assertEqual(review['events'][0]['kwargs']['state'], 'REVIEW_READY')
        self.assertNotIn('SUPPORT_APPROVED_TICKET', str(capture.traces))
        self.assertNotIn(core.approval_digest('emp-alex', core.TicketPayload.model_validate(draft['review'])),
                         str(capture.traces))

    def test_tampered_review_has_error_span_and_never_calls_mcp(self):
        workflow.save_review('emp-alex', self.draft_id, draft_fixtures.fields())
        capture = Capture()
        with patch.dict(os.environ, ENVIRONMENT), patch.object(tracing, '_get_exporter', return_value=capture), \
                patch.object(workflow, '_submit') as submit:
            with self.assertRaises(ValueError):
                revised_ticket_ui._action('enhanced_confirm_ticket', {}, workflow.confirm,
                                          'emp-alex', self.draft_id, '{}')
        submit.assert_not_called()
        self.assertEqual(capture.traces[0][0]['error'], 'ValueError')
        self.assertEqual(workflow.list_tickets('emp-alex'), [])

    def test_telemetry_outage_does_not_repeat_or_fail_submission(self):
        workflow.save_review('emp-alex', self.draft_id, draft_fixtures.fields())
        draft = workflow.get('emp-alex', self.draft_id)
        snapshot = core.canonical_payload(core.TicketPayload.model_validate(draft['review']))
        with patch.dict(os.environ, ENVIRONMENT), \
                patch.object(tracing, '_get_exporter', side_effect=ConnectionError('PRIVATE')), \
                self.assertLogs(tracing.LOGGER, 'WARNING'):
            receipt = revised_ticket_ui._action('enhanced_confirm_ticket', {}, workflow.confirm,
                                                'emp-alex', self.draft_id, snapshot)
        self.assertEqual(len(workflow.list_tickets('emp-alex')), 1)
        self.assertEqual(workflow.get('emp-alex', self.draft_id)['ticket_id'], receipt['ticket_id'])
        self.assertEqual(workflow.get('emp-alex', self.draft_id)['state'], 'CREATED')


class TracingUITests(TestCase):
    def setUp(self):
        environment = patch.dict(os.environ, {'SMARTIT_UI_MODE': 'development', 'PYTHON_DOTENV_DISABLED': '1'})
        environment.start()
        self.addCleanup(environment.stop)

    def test_demo_hides_all_panels_without_disabling_background_tracing(self):
        capture = Capture()
        source = (
            "from support import enhanced_tracing_ui, enhanced_tracing\n"
            "enhanced_tracing_ui.render(key='employee_support')\n"
            "enhanced_tracing_ui.render({'run_id':'synthetic','project':'synthetic'}, key='response')\n"
            "enhanced_tracing_ui.render(key='saved_requests')\n"
            "enhanced_tracing_ui.render(key='developer_console')\n"
            "enhanced_tracing_ui.render(key='knowledge_versions')\n"
            "with enhanced_tracing.operation('synthetic-demo-turn', {}):\n"
            "    pass\n")
        with patch.dict(os.environ, dict(ENVIRONMENT, SMARTIT_UI_MODE='demo')), \
                patch.object(tracing, '_get_exporter', return_value=capture), \
                patch.object(tracing, 'status') as status:
            app = AppTest.from_string(source).run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.expander), 0)
        self.assertEqual(len(app.button), 0)
        self.assertEqual(len(app.warning), 0)
        status.assert_not_called()
        self.assertEqual(len(capture.traces), 1)

    def test_multiple_development_panels_have_unique_refresh_keys(self):
        snapshot = {'enabled': True, 'project': 'synthetic', 'warning': None,
                    'sent': 0, 'pending': 0, 'dropped': 0, 'urls': {}}
        source = (
            "from support import enhanced_tracing_ui\n"
            "enhanced_tracing_ui.render(key='employee_support')\n"
            "enhanced_tracing_ui.render(key='saved_requests')\n"
            "enhanced_tracing_ui.render(key='developer_console')\n"
            "enhanced_tracing_ui.render(key='knowledge_versions')\n"
            "enhanced_tracing_ui.render({'run_id':'one','project':'synthetic'}, key='response')\n"
            "enhanced_tracing_ui.render({'run_id':'two','project':'synthetic'}, key='response')\n")
        with patch.object(tracing, 'status', return_value=snapshot):
            app = AppTest.from_string(source).run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.button), 6)
            self.assertEqual(len({button.key for button in app.button}), 6)
            app.button[0].click().run()
            self.assertFalse(app.exception)

    def test_session_presentation_overrides_environment_both_directions(self):
        snapshot = {'enabled': True, 'project': 'synthetic', 'warning': None,
                    'sent': 0, 'pending': 0, 'dropped': 0, 'urls': {}}
        for environment_mode, session_mode, expected in (
            ('demo', 'development', 1), ('development', 'demo', 0),
        ):
            with self.subTest(session_mode=session_mode), \
                    patch.dict(os.environ, {'SMARTIT_UI_MODE': environment_mode}), \
                    patch.object(tracing, 'status', return_value=snapshot):
                app = AppTest.from_string(
                    "import streamlit as st\n"
                    f"st.session_state['presentation_mode'] = '{session_mode}'\n"
                    "from support import enhanced_tracing_ui\n"
                    "enhanced_tracing_ui.render()").run()
                self.assertFalse(app.exception)
                self.assertEqual(len(app.expander), expected)

    def test_disabled_is_hidden_and_missing_key_has_explicit_warning(self):
        source = "from support import enhanced_tracing_ui\nenhanced_tracing_ui.render()"
        with patch.dict(os.environ, dict(ENVIRONMENT, LANGCHAIN_TRACING='false')):
            app = AppTest.from_string(source).run()
            self.assertFalse(app.exception)
            self.assertEqual(len(app.expander), 0)
        with patch.dict(os.environ, dict(ENVIRONMENT, LANGSMITH_API_KEY='')):
            app = AppTest.from_string(source).run()
            self.assertFalse(app.exception)
            self.assertTrue(any('API_KEY' in item.value for item in app.warning))

    def test_dashboard_shows_delivery_counts_warning_and_resolved_link_without_network(self):
        status = {'enabled': True, 'project': 'synthetic', 'warning': 'Export unavailable',
                  'sent': 2, 'pending': 1, 'dropped': 1,
                  'urls': {'synthetic-id': 'https://smith.langchain.com/synthetic-trace'}}
        with patch.object(tracing, 'status', return_value=status), patch.object(tracing, '_get_exporter') as factory:
            app = AppTest.from_string(
                "from support import enhanced_tracing_ui\n"
                "enhanced_tracing_ui.render({'run_id':'synthetic-id','project':'synthetic'})").run()
        self.assertFalse(app.exception)
        self.assertTrue(any('Full-content' in item.value for item in app.warning))
        self.assertTrue(any('Export unavailable' in item.value for item in app.warning))
        self.assertTrue(any('Sent traces: 2' in item.value for item in app.caption))
        self.assertTrue(any('Recorded trace project: synthetic' in item.value for item in app.caption))
        self.assertEqual(app.get('link_button')[0].proto.url, 'https://smith.langchain.com/synthetic-trace')
        factory.assert_not_called()

    def test_knowledge_activation_is_explicit_and_does_not_build_or_generate(self):
        from support import developer, versioned_kb

        capture = Capture()
        bundle = Mock(version='synthetic-v2')
        source = "from support import developer\ndeveloper.versions_panel()"
        with patch.dict(os.environ, ENVIRONMENT), patch.object(tracing, '_get_exporter', return_value=capture), \
                patch.object(validated_chat, 'available', return_value=True), \
                patch.object(versioned_kb, 'resolve_active', return_value=bundle), \
                patch.object(developer, 'enhanced_bundle_summary'), \
                patch.object(versioned_kb, 'activate', return_value=bundle) as activate, \
                patch.object(versioned_kb, 'build') as build, patch.object(store, 'record_event'):
            app = AppTest.from_string(source).run()
            self.assertFalse(app.exception)
            self.assertEqual(len(capture.traces), 0)
            next(item for item in app.button if item.label == 'Activate complete bundle').click().run()
        self.assertFalse(app.exception)
        activate.assert_called_once_with('v1')
        build.assert_not_called()
        self.assertEqual(capture.traces[0][0]['name'], 'enhanced_activate_knowledge')
        self.assertEqual(capture.traces[0][0]['inputs'], {'version': 'v1'})
        self.assertEqual(capture.traces[0][0]['outputs']['active_version'], 'synthetic-v2')

    def test_knowledge_build_inspect_and_failure_have_correct_separate_roots(self):
        from support import developer, versioned_kb

        source = "from support import developer\ndeveloper.versions_panel()"
        for operation, button in (
            ('enhanced_build_knowledge', 'Build complete bundle'),
            ('enhanced_inspect_knowledge', 'Inspect active bundle'),
            ('enhanced_activate_knowledge', 'Activate complete bundle'),
        ):
            capture = Capture()
            bundle = Mock(version='synthetic-v2')
            with self.subTest(operation=operation), patch.dict(os.environ, ENVIRONMENT), \
                    patch.object(tracing, '_get_exporter', return_value=capture), \
                    patch.object(validated_chat, 'available', return_value=True), \
                    patch.object(versioned_kb, 'resolve_active', return_value=bundle), \
                    patch.object(developer, 'enhanced_bundle_summary'), \
                    patch.object(versioned_kb, 'build', return_value=bundle) as build, \
                    patch.object(versioned_kb, 'activate', side_effect=ValueError('PRIVATE')) as activate, \
                    patch.object(versioned_kb, 'search', return_value=({'corpus_hash': 'synthetic'}, [
                        {'chunk_id': 'synthetic:0000', 'title': 'Synthetic article', 'text': 'Synthetic passage'}])) as search, \
                    patch.object(chat_fixtures.model_settings, 'build_chat_model') as model, \
                    patch.object(store, 'record_event'):
                app = AppTest.from_string(source).run()
                self.assertFalse(app.exception)
                next(item for item in app.button if item.label == button).click().run()
                self.assertFalse(app.exception)
                root = capture.traces[0][0]
                self.assertEqual(root['name'], operation)
                model.assert_not_called()
                if operation == 'enhanced_build_knowledge':
                    build.assert_called_once()
                    activate.assert_not_called()
                    self.assertFalse(root['outputs']['activated'])
                elif operation == 'enhanced_inspect_knowledge':
                    search.assert_called_once()
                    self.assertEqual(root['outputs']['rows'][0]['text'], 'Synthetic passage')
                    build.assert_not_called()
                    activate.assert_not_called()
                else:
                    self.assertEqual(root['error'], 'ValueError')
                    self.assertNotIn('PRIVATE', str(root))
                    self.assertTrue(any('previous pointer retained' in item.value for item in app.error))
                    build.assert_not_called()
