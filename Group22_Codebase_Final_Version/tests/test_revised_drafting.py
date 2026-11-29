import json
import os
from pathlib import Path
import tempfile
import unittest
import httpx
from unittest.mock import AsyncMock, Mock, patch

from langchain_core.messages import AIMessage
from streamlit.testing.v1 import AppTest
from streamlit.navigation.page import calc_hash

from support import store, ticket_core as core, ticket_drafting as drafting, ticket_workflow as workflow


QUESTION = 'My Demo Mail fails on Windows 11. I restarted Demo Mail but sending still fails.'
SOURCE = {'evidence_id': 'E1', 'doc_id': 'fictional-email', 'chunk_id': 'fictional-email:0000',
          'source': 'fictional-email.md', 'title': 'Fictional mail guide', 'corpus_version': 'fictional-v1',
          'corpus_hash': 'fictional-hash', 'text': 'In this fictional demo, ask which application is affected.'}
RESPONSE = {'contract_version': 'answer_json_v2', 'status': 'answer', 'error_code': None,
            'sources': [SOURCE], 'evidence_ids': ['E1'], 'corpus_version': 'fictional-v1'}
IDENTITY = {'provider': 'openai', 'provider_label': 'Fictional operator', 'model': 'fictional-model'}


def fields():
    return drafting.DraftFields(title='Demo Mail sending failure', description='Sending still fails.',
                                platform='Windows 11', steps_attempted=['I restarted Demo Mail'],
                                missing_information=['Exact non-secret error message'], evidence_ids=['E1'])


def result(error=None):
    return drafting.DraftResult(fields(), '{"fictional":"raw"}', error, **IDENTITY)


class DraftGenerationTests(unittest.IsolatedAsyncioTestCase):
    async def test_configured_factory_pins_identity_and_disables_retries_without_tools(self):
        from support import model_settings
        values = {'chat_provider': 'openai', 'chat_provider_label': 'Configured operator',
                  'chat_model': 'configured-model', 'chat_base_url': 'https://example.test',
                  'chat_api_key': 'fictional'}
        model = Mock()
        model.bind.return_value = model
        model.ainvoke = AsyncMock(return_value=AIMessage(content=fields().model_dump_json()))
        with patch.object(model_settings, 'get', return_value=values) as settings, \
                patch.object(model_settings, 'build_chat_model', return_value=model) as factory:
            generated = await drafting._configured(QUESTION, drafting.pinned_sources(RESPONSE))
        settings.assert_called_once()
        self.assertEqual(factory.call_args.args, (values,))
        self.assertEqual(factory.call_args.kwargs['max_retries'], 0)
        self.assertTrue(factory.call_args.kwargs['http_async_client'].is_closed)
        self.assertEqual(generated.provider_label, 'Configured operator')
        self.assertEqual(generated.model, 'configured-model')
        model.bind_tools.assert_not_called()
        model.bind.assert_called_once_with(response_format={'type': 'json_object'},
                                           temperature=0, seed=0, max_tokens=1024)
        self.assertIsNone(factory.call_args.kwargs['ollama_async_client_kwargs'])

    async def test_default_ollama_draft_dispatches_v3_budget_and_draft_schema(self):
        from support import model_settings
        from support.evaluation_context import NoTruncationTransport
        values = {'chat_provider': 'ollama', 'chat_provider_label': 'Local Ollama',
                  'chat_model': 'gemma3:4b', 'chat_base_url': 'http://127.0.0.1:11434',
                  'chat_api_key': ''}
        requests = []

        def handler(request):
            requests.append(json.loads(request.content))
            return httpx.Response(200, headers={'content-type': 'application/x-ndjson'},
                                  content=json.dumps({
                                      'model': 'gemma3:4b', 'message': {'role': 'assistant',
                                          'content': fields().model_dump_json()},
                                      'done': True, 'done_reason': 'stop'}) + '\n')

        transport = NoTruncationTransport(context_tokens=16384, output_tokens=1024,
                                         inner=httpx.MockTransport(handler))
        with patch.object(model_settings, 'get', return_value=values), \
                patch.object(drafting, 'NoTruncationTransport', return_value=transport):
            generated = await drafting._configured(QUESTION, drafting.pinned_sources(RESPONSE))
        self.assertIsNone(generated.error_type)
        self.assertEqual(len(requests), 1)
        self.assertIs(requests[0]['truncate'], False)
        self.assertEqual(requests[0]['options']['num_ctx'], 16384)
        self.assertEqual(requests[0]['options']['num_predict'], 1024)
        self.assertEqual(requests[0]['format'], drafting.DraftFields.model_json_schema())
        self.assertFalse(requests[0].get('tools'))

    async def test_tool_free_current_question_and_pinned_evidence_only(self):
        model = Mock()
        model.ainvoke = AsyncMock(return_value=AIMessage(content=fields().model_dump_json()))
        generated = await drafting.generate(model, QUESTION, drafting.pinned_sources(RESPONSE), IDENTITY)
        self.assertIsNone(generated.error_type)
        self.assertEqual(generated.fields, fields())
        model.ainvoke.assert_awaited_once()
        model.bind_tools.assert_not_called()
        sent = model.ainvoke.call_args.args[0]
        self.assertEqual(sent[0]['content'], drafting.PROMPT)
        data = json.loads(sent[1]['content'])
        self.assertEqual(set(data), {'user_request', 'passages'})
        self.assertEqual(data['user_request'], QUESTION)
        self.assertEqual(data['passages'][0]['reference']['doc_id'], SOURCE['doc_id'])
        self.assertNotIn('tools', model.ainvoke.call_args.kwargs)

    async def test_bad_output_invented_quotes_unknown_citations_and_transport_failure_are_manual(self):
        base = fields().model_dump()
        outputs = ['not-json', '```json\n' + json.dumps(base) + '\n```',
                   json.dumps(dict(base, platform='macOS')),
                   json.dumps(dict(base, steps_attempted=['I reset the router'])),
                   json.dumps(dict(base, evidence_ids=['E9'])),
                   json.dumps(dict(base, urgency='High')),
                   '{"title":"a","title":"b"}',
                   TimeoutError('fictional timeout'),
                   AIMessage(content='', tool_calls=[{'name': 'create_ticket', 'args': {}, 'id': 'tool-1'}])]
        for output in outputs:
            model = Mock()
            model.ainvoke = AsyncMock()
            if isinstance(output, Exception):
                model.ainvoke.side_effect = output
            else:
                model.ainvoke.return_value = output if isinstance(output, AIMessage) else AIMessage(content=output)
            with self.subTest(output=output), patch.object(store, 'record_event') as event:
                generated = await drafting.generate(model, QUESTION, drafting.pinned_sources(RESPONSE), IDENTITY)
                self.assertIsNotNone(generated.error_type)
                self.assertEqual(generated.fields.description, QUESTION)
                self.assertIsNone(generated.fields.platform)
                self.assertEqual(generated.fields.steps_attempted, [])
                self.assertEqual(generated.fields.evidence_ids, [])
                event.assert_called_once()
                model.ainvoke.assert_awaited_once()
                model.bind_tools.assert_not_called()


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = Path(self.temp.name) / 'drafts.sqlite3'
        env = patch.dict(os.environ, {'SUPPORT_DB': str(self.database), 'PYTHON_DOTENV_DISABLED': '1',
                                     'MODEL_CONFIG_SOURCE': 'sqlite', 'OBSERVABILITY_PROVIDER': 'none',
                                     'LANGSMITH_TRACING': 'false', 'RETRIEVAL_BACKEND': 'lexical'})
        env.start()
        self.addCleanup(env.stop)
        store.initialize()
        with patch.object(drafting, 'draft', return_value=result()):
            self.draft_id = workflow.prepare('emp-alex', QUESTION, RESPONSE)

    def assert_no_tickets(self):
        self.assertEqual(workflow.list_tickets('emp-alex'), [])
        self.assertEqual(store.list_tickets(), [])

    def test_prepare_and_save_review_are_not_submission_and_preserve_durable_fields(self):
        draft = workflow.get('emp-alex', self.draft_id)
        self.assertEqual(draft['state'], 'DRAFT')
        self.assertEqual(draft['data']['generation']['provider_label'], 'Fictional operator')
        self.assertEqual(draft['data']['generation']['raw_output'], '{"fictional":"raw"}')
        self.assert_no_tickets()
        with patch.object(workflow, '_submit') as submit:
            workflow.save_review('emp-alex', self.draft_id, fields())
            submit.assert_not_called()
        review = workflow.get('emp-alex', self.draft_id)
        self.assertEqual(review['state'], 'REVIEW_READY')
        self.assertEqual(review['review']['platform'], 'Windows 11')
        self.assertEqual(review['review']['evidence_refs'], [draft['data']['sources'][0]['reference']])
        self.assertIn('User-reported steps attempted:\n- I restarted Demo Mail', review['review']['description'])
        self.assertIn('Missing information:\n- Exact non-secret error message', review['review']['description'])
        self.assert_no_tickets()

    def test_sources_only_response_preserves_selected_durable_sources_and_confirmation_gate(self):
        workflow.transition('emp-alex', self.draft_id, 'CANCELLED')
        response = dict(RESPONSE, contract_version='answer_json_v3_sources_only',
                        citation_style='sources_only', answer='Ask which application is affected.',
                        sources=[SOURCE, dict(SOURCE, evidence_id='E2')])
        selected = drafting.pinned_sources(response)
        self.assertEqual([source['evidence_id'] for source in selected], ['E1'])
        with patch.object(drafting, 'draft', return_value=result()) as generate, \
                patch.object(workflow, '_submit') as submit:
            draft_id = workflow.prepare('emp-alex', QUESTION, response)
            generate.assert_called_once_with(QUESTION, selected)
            workflow.save_review('emp-alex', draft_id, fields())
            submit.assert_not_called()
        reviewed = workflow.get('emp-alex', draft_id)
        self.assertEqual(reviewed['state'], 'REVIEW_READY')
        self.assertEqual(reviewed['review']['evidence_refs'], [{
            'corpus_version': SOURCE['corpus_version'], 'doc_id': SOURCE['doc_id'], 'chunk_id': SOURCE['chunk_id']}])
        self.assert_no_tickets()

    def test_pinned_sources_do_not_infer_doc_ids_or_use_uncited_or_changed_versions(self):
        self.assertEqual(len(drafting.pinned_sources(dict(RESPONSE, sources=[SOURCE, dict(SOURCE, evidence_id='E2')]))), 1)
        invalid = [dict(RESPONSE, sources=[{k: v for k, v in SOURCE.items() if k != 'doc_id'}]),
                   dict(RESPONSE, corpus_version='different-version'),
                   dict(RESPONSE, sources=[]), dict(RESPONSE, status='runtime_error')]
        for response in invalid:
            with self.subTest(response=response), self.assertRaises(ValueError):
                drafting.pinned_sources(response)
        self.assertEqual(drafting.pinned_sources(dict(RESPONSE, status='insufficient_evidence', evidence_ids=[])), [])

    def test_confirmation_requires_read_only_review_and_exact_snapshot(self):
        with patch.object(workflow, '_submit') as submit:
            with self.assertRaises(ValueError):
                workflow.confirm('emp-alex', self.draft_id, '{}')
            workflow.save_review('emp-alex', self.draft_id, fields())
            with self.assertRaises(ValueError):
                workflow.confirm('emp-alex', self.draft_id, '{}')
            workflow.transition('emp-alex', self.draft_id, 'DRAFT')
            self.assertIsNone(workflow.get('emp-alex', self.draft_id)['review'])
            with self.assertRaises(ValueError):
                workflow.confirm('emp-alex', self.draft_id, '{}')
            submit.assert_not_called()
        self.assert_no_tickets()

    def test_basic_cancel_and_ownership_guard(self):
        workflow.transition('emp-alex', self.draft_id, 'CANCELLED')
        with self.assertRaises(ValueError):
            workflow.save_review('emp-alex', self.draft_id, fields())
        with self.assertRaises(PermissionError):
            workflow.get('emp-jamie', self.draft_id)
        self.assertEqual(workflow.list_drafts('emp-jamie'), [])
        self.assert_no_tickets()

    def test_no_unknown_evidence_or_overlong_combined_payload_saved(self):
        with self.assertRaises(ValueError):
            workflow.save_review('emp-alex', self.draft_id, fields().model_copy(update={'evidence_ids': ['E9']}))
        large = fields().model_copy(update={'description': 'x' * 4500, 'steps_attempted': ['y' * 600] * 4})
        with self.assertRaises(ValueError):
            workflow.save_review('emp-alex', self.draft_id, large)
        self.assertEqual(workflow.get('emp-alex', self.draft_id)['state'], 'DRAFT')
        self.assert_no_tickets()

    def test_manual_fallback_is_saved_with_explicit_reason_and_not_submitted(self):
        workflow.transition('emp-alex', self.draft_id, 'CANCELLED')
        with patch.object(drafting, 'draft', return_value=result('ValueError')):
            other = workflow.prepare('emp-alex', QUESTION, RESPONSE)
        self.assertEqual(workflow.get('emp-alex', other)['data']['generation']['error_type'], 'ValueError')
        self.assert_no_tickets()
        app = AppTest.from_string(
            "from support import revised_ticket_ui\nrevised_ticket_ui.render_drafts('emp-alex')").run()
        self.assertFalse(app.exception)
        self.assertTrue(any('assistant could not complete the draft' in item.value for item in app.warning))
        self.assertFalse(any(button.label == 'Submit to IT' for button in app.button))

    def test_confirm_invokes_real_guarded_mcp_and_shows_persisted_employee_record(self):
        workflow.save_review('emp-alex', self.draft_id, fields())
        draft = workflow.get('emp-alex', self.draft_id)
        payload = core.TicketPayload.model_validate(draft['review'])
        receipt = workflow.confirm('emp-alex', self.draft_id, core.canonical_payload(payload))
        self.assertFalse(receipt['replayed'])
        self.assertEqual(workflow.get('emp-alex', self.draft_id)['state'], 'CREATED')
        self.assertEqual(workflow.list_tickets('emp-alex')[0]['ticket_id'], receipt['ticket_id'])
        self.assertEqual(workflow.list_tickets('emp-jamie'), [])
        self.assertEqual(store.list_tickets(), [])

    def test_submit_error_retains_exact_snapshot_and_action_for_explicit_retry(self):
        workflow.save_review('emp-alex', self.draft_id, fields())
        before = workflow.get('emp-alex', self.draft_id)
        with patch.object(workflow, '_submit', AsyncMock(side_effect=TimeoutError('fictional timeout'))):
            with self.assertRaises(TimeoutError):
                workflow.confirm('emp-alex', self.draft_id, json.dumps(before['review'], sort_keys=True,
                                 separators=(',', ':'), ensure_ascii=True))
        after = workflow.get('emp-alex', self.draft_id)
        self.assertEqual(after['state'], 'RETRYABLE')
        self.assertEqual(after['review'], before['review'])
        self.assert_no_tickets()

    def test_editor_then_readonly_review_then_separate_confirmation_ui(self):
        script = ("from support import revised_ticket_ui\n"
                  "revised_ticket_ui.render_drafts('emp-alex')\n"
                  "revised_ticket_ui.render_tickets('emp-alex')\n")
        app = AppTest.from_string(script).run()
        self.assertFalse(app.exception)
        self.assertFalse(any(button.label == 'Submit to IT' for button in app.button))
        next(x for x in app.text_input if x.label == 'Request title').set_value('Edited fictional title')
        next(x for x in app.button if x.label == 'Save for review').click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(app.text_input), 0)
        self.assertTrue(any('Review your request' in item.value for item in app.markdown))
        self.assertTrue(any('Edited fictional title' in item.value for item in app.markdown))
        self.assertTrue(any(button.label == 'Submit to IT' for button in app.button))
        submission = next(item for item in app.expander if item.label == 'Submission details')
        self.assertFalse(submission.proto.expanded)
        self.assertEqual(json.loads(app.json[0].value), workflow.get('emp-alex', self.draft_id)['review'])
        self.assert_no_tickets()
        next(x for x in app.button if x.label == 'Edit draft').click().run()
        self.assertTrue(any(x.value == 'Edited fictional title' for x in app.text_input))
        self.assertFalse(any(button.label == 'Submit to IT' for button in app.button))
        next(x for x in app.button if x.label == 'Save for review').click().run()
        next(x for x in app.button if x.label == 'Submit to IT').click().run(timeout=45)
        self.assertFalse(app.exception)
        self.assertEqual(len(workflow.list_tickets('emp-alex')), 1)
        self.assertTrue(any('Tickets submitted through the assistant' in item.value for item in app.subheader))
        self.assertTrue(any('Support ticket created:' in item.value for item in app.success))
        self.assertFalse(any(item.value == 'Drafts' for item in app.subheader))


class FullAppDraftTests(unittest.TestCase):
    def test_explicit_chat_action_review_and_my_requests_keep_pinned_sources(self):
        from support import answer_contract as contract, model_settings, validated_chat, versioned_kb
        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / 'app.sqlite3'
            env = {'SUPPORT_DB': str(database), 'PYTHON_DOTENV_DISABLED': '1',
                   'MODEL_CONFIG_SOURCE': 'sqlite', 'OBSERVABILITY_PROVIDER': 'none',
                   'LANGSMITH_TRACING': 'false', 'RETRIEVAL_BACKEND': 'lexical', 'SMARTIT_UI_MODE': 'demo'}
            bundle = contract.EvidenceBundle('fictional-v1', 'fictional-hash', (contract.Passage(**SOURCE),))
            model = Mock()
            model.bind.return_value = model
            model.ainvoke = AsyncMock(return_value=AIMessage(content=json.dumps(
                {'status': 'answer', 'answer': 'Follow the documented mail check [E1].', 'evidence_ids': ['E1']})))
            with patch.dict(os.environ, env), patch.object(validated_chat, 'DATABASE', database), \
                    patch.object(versioned_kb, 'ROOT', Path(tmp) / 'bundles'), \
                    patch.object(validated_chat, 'retrieve', return_value=bundle), \
                    patch.object(model_settings, 'build_chat_model', return_value=model), \
                    patch.object(drafting, 'draft', return_value=result()) as draft_call:
                store.initialize()
                model_settings.save_chat('openai', 'deepseek-flash', 'https://example.test', 'fictional',
                                         provider_display_name='Fictional operator')
                app = AppTest.from_file(str(store.ROOT / 'app.py')).run(timeout=45)
                next(item for item in app.text_input if item.label == 'Username').set_value('alex')
                next(button for button in app.button if button.label == 'Sign in').click().run(timeout=45)
                app.session_state['validated_chat_enabled'] = True
                app.session_state['validated_chat_retriever'] = 'hybrid'
                app._page_hash = calc_hash('chat')
                app.run(timeout=45)
                app.chat_input[0].set_value(QUESTION).run(timeout=45)
                self.assertFalse(app.exception)
                draft_call.assert_not_called()
                self.assertEqual(workflow.list_drafts('emp-alex'), [])
                next(button for button in app.button
                     if button.label == 'Draft a ticket for IT').click().run(timeout=45)
                self.assertFalse(app.exception)
                draft_call.assert_called_once()
                self.assertEqual(draft_call.call_args.args[0], QUESTION)
                self.assertEqual(draft_call.call_args.args[1][0]['reference']['doc_id'], 'fictional-email')
                self.assertEqual(workflow.list_tickets('emp-alex'), [])
                next(button for button in app.button if button.label == 'Save for review').click().run(timeout=45)
                self.assertFalse(app.exception)
                self.assertTrue(any(button.label == 'Submit to IT' for button in app.button))
                self.assertEqual(workflow.list_tickets('emp-alex'), [])
                app._page_hash = calc_hash('requests')
                app.run(timeout=45)
                self.assertFalse(app.exception)
                self.assertTrue(any(button.label == 'Submit to IT' for button in app.button))
                next(button for button in app.button if button.label == 'Submit to IT').click().run(timeout=45)
                self.assertFalse(app.exception)
                self.assertEqual(len(workflow.list_tickets('emp-alex')), 1)
                self.assertTrue(any('Tickets submitted through the assistant' in item.value for item in app.subheader))
                self.assertTrue(any('0 service desk tickets' in item.value for item in app.caption))
                self.assertFalse(any(item.value == '0 request(s) in this view' for item in app.caption))
                self.assertEqual(model.ainvoke.await_count, 1)
                self.assertEqual(store.list_tickets(), [])
                app._page_hash = calc_hash('chat')
                app.run(timeout=45)
                self.assertTrue(any(button.label == 'Draft a ticket for IT'
                                    for button in app.button))
                next(button for button in app.button
                     if button.label == 'Draft a ticket for IT').click().run(timeout=45)
                self.assertFalse(app.exception)
                self.assertEqual(app.title[0].value, 'My requests')
                self.assertTrue(next(item for item in app.expander if item.label.endswith(' · Open')).proto.expanded)
                self.assertEqual(len(workflow.list_drafts('emp-alex')), 1)
                self.assertEqual(len(workflow.list_tickets('emp-alex')), 1)
                draft_call.assert_called_once()
                self.assertEqual(model.ainvoke.await_count, 1)


if __name__ == '__main__':
    unittest.main()
