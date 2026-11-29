import json
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
from threading import Barrier
import unittest
from unittest.mock import AsyncMock, Mock, patch

from langchain_core.messages import AIMessage
from streamlit.navigation.page import calc_hash
from streamlit.testing.v1 import AppTest

from support import answer_contract as contract, model_settings, service_context, store
from support import ticket_core as core, ticket_drafting as drafting, ticket_workflow as workflow
from support import validated_chat, versioned_kb
from tests.test_revised_drafting import RESPONSE, SOURCE, fields, result
from tests.test_ticket_core import fixture


def legacy_ticket(employee='emp-alex', service='vpn'):
    draft = store.prepare_draft(employee, service, 'Existing service issue', 'Private ticket body')
    return store.create_support_ticket(employee, draft['id'], draft['id'])['ticket']


class ServiceRoutingTests(unittest.TestCase):
    def test_explicit_multiservice_routing_and_no_substring_guesses(self):
        self.assertEqual(service_context.services_for('Wi-Fi is connected and VPN fails.'), ['vpn', 'wifi'])
        self.assertEqual(service_context.services_for('Outlook and my printer'), ['email', 'printing'])
        for question in ('My office chair broke', 'My footprint changed', 'The MFA prompt appeared', 'It still fails'):
            self.assertEqual(service_context.services_for(question), [])


class ServiceReadTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = Path(self.temp.name) / 'services.sqlite3'
        environment = patch.dict(os.environ, {
            'SUPPORT_DB': str(self.database), 'PYTHON_DOTENV_DISABLED': '1',
            'MODEL_CONFIG_SOURCE': 'sqlite', 'OBSERVABILITY_PROVIDER': 'none',
            'LANGSMITH_TRACING': 'false', 'ENHANCED_CITATION_STYLE': 'inline'})
        environment.start()
        self.addCleanup(environment.stop)
        store.initialize()

    async def test_real_stdio_reads_incident_and_employee_only_tickets_without_writes(self):
        incident_id = store.publish_status('vpn', 'degraded', 'investigating', 'VPN test incident',
                                           'Published synthetic update')
        alex = legacy_ticket()
        jamie = legacy_ticket('emp-jamie')
        snapshot = await service_context.read('emp-alex', 'My VPN and Wi-Fi are not working.')
        self.assertTrue(snapshot['checked'])
        self.assertEqual(snapshot['service_ids'], ['vpn', 'wifi'])
        self.assertEqual(snapshot['services'][0]['incident']['id'], incident_id)
        self.assertEqual(snapshot['services'][0]['incident']['latest_update'], 'Published synthetic update')
        self.assertIsNone(snapshot['services'][1]['incident'])
        self.assertEqual([ticket['id'] for ticket in snapshot['tickets']], [alex['id']])
        self.assertNotIn(jamie['id'], json.dumps(snapshot))
        self.assertNotIn('Private ticket body', json.dumps(snapshot['tickets']))
        self.assertEqual([event['tool'] for event in snapshot['trace']],
                         ['get_service_status', 'get_service_status', 'find_existing_ticket', 'find_existing_ticket'])
        self.assertTrue(all(event['transport'] == 'MCP / stdio' for event in snapshot['trace']))
        self.assertEqual(len(store.list_tickets()), 2)
        self.assertEqual(workflow.list_drafts('emp-alex'), [])

    async def test_unsupported_topic_has_no_calls_but_ticket_query_checks_all_owned_tickets(self):
        with patch.object(service_context.assistant, 'client_for') as client:
            snapshot = await service_context.read('emp-alex', 'How do I replace an office chair?')
            self.assertFalse(snapshot['checked'])
            client.assert_not_called()
        ticket = legacy_ticket()
        snapshot = await service_context.read('emp-alex', 'What tickets do I have?')
        self.assertEqual(snapshot['services'], [])
        self.assertEqual(snapshot['tickets'][0]['id'], ticket['id'])
        self.assertEqual([event['tool'] for event in snapshot['trace']], ['find_existing_ticket'])

    async def test_cross_employee_or_malformed_ticket_response_is_rejected(self):
        client = Mock()
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=False)
        client.close = AsyncMock()
        other = legacy_ticket('emp-jamie')
        with patch.object(service_context.assistant, 'client_for', return_value=client):
            for value in ([other], {'result': []}, [{'id': 'missing-fields'}]):
                with patch.object(service_context.assistant, 'call', new=AsyncMock(return_value=value)):
                    with self.assertRaises(ValueError):
                        await service_context.read('emp-alex', 'Show my tickets')

    async def test_generic_ticket_query_includes_unclassified_core_tickets_and_resolved_own_requests(self):
        payload = core.TicketPayload(**fixture())
        own = core.create_ticket('emp-alex', payload, core.approval_digest('emp-alex', payload))
        other_payload = payload.model_copy(update={'action_id': 'other-employee-action'})
        other = core.create_ticket('emp-jamie', other_payload, core.approval_digest('emp-jamie', other_payload))
        with patch.object(drafting, 'draft', return_value=result()):
            draft_id = workflow.prepare('emp-alex', 'Email fails', dict(RESPONSE, service_snapshot={}))
        workflow.save_review('emp-alex', draft_id, fields())
        reviewed = core.TicketPayload(**workflow.get('emp-alex', draft_id)['review'])
        linked = core.create_ticket('emp-alex', reviewed, core.approval_digest('emp-alex', reviewed))
        with store.connection() as db:
            db.execute("UPDATE mcp_tickets SET status='resolved' WHERE ticket_id=?", (linked['ticket_id'],))
        snapshot = await service_context.read('emp-alex', 'Show my requests')
        self.assertEqual({item['id'] for item in snapshot['enhanced_requests']},
                         {own['ticket_id'], linked['ticket_id']})
        self.assertNotIn(other['ticket_id'], json.dumps(snapshot))

    async def test_inconsistent_published_service_results_fail_and_close_client(self):
        client = Mock()
        client.__aenter__ = AsyncMock(return_value=client)
        client.__aexit__ = AsyncMock(return_value=False)
        client.close = AsyncMock()
        status = {'id': 'vpn', 'name': 'VPN', 'health': 'operational',
                  'checked_at': 'fictional-check-time', 'incident': None}
        incident = {'id': 'fixture-incident', 'service_id': 'vpn', 'title': 'Published test',
                    'stage': 'investigating', 'latest_update': 'Published text'}
        invalid = [dict(status, id='email'), dict(status, health='unknown'),
                   dict(status, health='degraded'), dict(status, incident=incident),
                   dict(status, health='degraded', incident=dict(incident, service_id='email')),
                   dict(status, health='degraded', incident=dict(incident, stage='resolved'))]
        with patch.object(service_context.assistant, 'client_for', return_value=client):
            for value in invalid:
                with patch.object(service_context.assistant, 'call', new=AsyncMock(return_value=value)) as call:
                    with self.assertRaises(ValueError):
                        await service_context.read('emp-alex', 'VPN fails')
                    self.assertEqual(call.await_count, 1)
        self.assertEqual(client.close.await_count, len(invalid))

    async def test_enhanced_turn_checks_before_retrieval_and_keeps_ticket_data_out_of_model(self):
        ticket = legacy_ticket()
        model = Mock()
        model.bind.return_value = model
        model.ainvoke = AsyncMock(return_value=AIMessage(content=json.dumps({
            'status': 'answer', 'answer': 'Follow documented checks [E1].', 'evidence_ids': ['E1']})))
        bundle = contract.EvidenceBundle('fictional-v1', 'fictional-hash', (contract.Passage(**SOURCE),))
        values = {'chat_provider': 'openai', 'chat_model': 'fixture-model',
                  'chat_base_url': 'https://example.test/v1', 'chat_api_key': 'fixture'}
        phases = []
        with patch.object(validated_chat, 'DATABASE', self.database), \
                patch.object(versioned_kb, 'resolve_active', return_value=None), \
                patch.object(validated_chat, 'retrieve', return_value=bundle), \
                patch.object(model_settings, 'get', return_value=values), \
                patch.object(model_settings, 'build_chat_model', return_value=model):
            response = await validated_chat._turn('My VPN fails', 'hybrid', phases.append, employee_id='emp-alex')
        self.assertEqual(phases, ['Checking service and tickets', 'Retrieving', 'Generating', 'Checking references'])
        self.assertEqual(response['status'], 'answer')
        self.assertEqual(response['orchestration'], 'enhanced_langgraph_services_v1')
        self.assertEqual(response['service'], 'vpn')
        self.assertEqual(response['service_snapshot']['tickets'][0]['id'], ticket['id'])
        sent = model.ainvoke.call_args.args[0]
        self.assertIn('published_services', json.loads(sent[1]['content']))
        self.assertNotIn(ticket['id'], json.dumps(sent))
        self.assertNotIn('Private ticket body', json.dumps(sent))
        self.assertIn('not repeat status', sent[0]['content'])
        model.ainvoke.assert_awaited_once()

    async def test_mcp_failure_stops_before_retrieval_or_generation_and_is_not_no_incident(self):
        values = {'chat_provider': 'openai', 'chat_model': 'fixture-model',
                  'chat_base_url': 'https://example.test/v1', 'chat_api_key': 'fixture'}
        model = Mock()
        with patch.object(validated_chat, 'DATABASE', self.database), \
                patch.object(versioned_kb, 'resolve_active', return_value=None), \
                patch.object(model_settings, 'get', return_value=values), \
                patch.object(model_settings, 'build_chat_model', return_value=model), \
                patch.object(validated_chat, 'retrieve') as retrieve, \
                patch.object(service_context, 'read', new=AsyncMock(side_effect=TimeoutError)):
            response = await validated_chat._turn('VPN fails', 'hybrid', lambda phase: None, employee_id='emp-alex')
        self.assertEqual(response['status'], 'runtime_error')
        self.assertEqual(response['error_code'], 'service_checks_failed')
        self.assertIsNone(response['service_snapshot'])
        self.assertIsNone(response['raw_output'])
        retrieve.assert_not_called()
        model.ainvoke.assert_not_called()


class DuplicateGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = Path(self.temp.name) / 'drafts.sqlite3'
        environment = patch.dict(os.environ, {'SUPPORT_DB': str(self.database), 'PYTHON_DOTENV_DISABLED': '1',
                                              'OBSERVABILITY_PROVIDER': 'none'})
        environment.start()
        self.addCleanup(environment.stop)
        store.initialize()
        self.response = dict(RESPONSE, service_snapshot={'checked': True})
        self.generator = patch.object(drafting, 'draft', return_value=result())
        self.generator.start()
        self.addCleanup(self.generator.stop)

    def test_open_legacy_ticket_blocks_before_drafting_but_other_employee_does_not(self):
        other = legacy_ticket('emp-jamie', 'email')
        first = workflow.prepare('emp-alex', 'My email fails', self.response)
        workflow.transition('emp-alex', first, 'CANCELLED')
        own = legacy_ticket('emp-alex', 'email')
        with patch.object(drafting, 'draft') as generate:
            with self.assertRaises(service_context.ExistingRequestError) as error:
                workflow.prepare('emp-alex', 'Outlook still fails', self.response)
            generate.assert_not_called()
        self.assertEqual([request['id'] for request in error.exception.requests], [own['id']])
        self.assertNotIn(other['id'], str(error.exception.requests))

    def test_active_enhanced_draft_blocks_reworded_service_and_cancel_releases_it(self):
        first = workflow.prepare('emp-alex', 'Email fails', self.response)
        with self.assertRaises(service_context.ExistingRequestError):
            workflow.prepare('emp-alex', 'Outlook cannot send', self.response)
        workflow.transition('emp-alex', first, 'CANCELLED')
        second = workflow.prepare('emp-alex', 'Outlook cannot send', self.response)
        self.assertNotEqual(first, second)
        with self.assertRaises(service_context.ExistingRequestError):
            workflow.prepare('emp-alex', 'Wi-Fi and email both fail', self.response)

    def test_ticket_arriving_while_model_drafts_is_detected_before_saving(self):
        def generate(*_args):
            legacy_ticket('emp-alex', 'email')
            return result()
        with patch.object(drafting, 'draft', side_effect=generate):
            with self.assertRaises(service_context.ExistingRequestError):
                workflow.prepare('emp-alex', 'My email fails', self.response)
        self.assertEqual(workflow.list_drafts('emp-alex'), [])

    def test_ticket_arriving_after_review_blocks_submission_without_changing_review(self):
        draft_id = workflow.prepare('emp-alex', 'My email fails', self.response)
        workflow.save_review('emp-alex', draft_id, fields())
        saved = workflow.get('emp-alex', draft_id)
        legacy_ticket('emp-alex', 'email')
        with patch.object(workflow, '_submit') as submit:
            with self.assertRaises(service_context.ExistingRequestError):
                workflow.confirm('emp-alex', draft_id, core.canonical_payload(core.TicketPayload(**saved['review'])))
            submit.assert_not_called()
        self.assertEqual(workflow.get('emp-alex', draft_id)['state'], 'REVIEW_READY')
        self.assertEqual(workflow.get('emp-alex', draft_id)['review'], saved['review'])

    def test_server_guard_and_own_action_replay_preserve_exact_snapshot_idempotency(self):
        draft_id = workflow.prepare('emp-alex', 'My email fails', self.response)
        workflow.save_review('emp-alex', draft_id, fields())
        saved = workflow.get('emp-alex', draft_id)
        payload = core.TicketPayload(**saved['review'])
        own = core.create_ticket('emp-alex', payload, core.approval_digest('emp-alex', payload))
        self.assertFalse(own['replayed'])
        legacy_ticket('emp-alex', 'email')
        replay = core.create_ticket('emp-alex', payload, core.approval_digest('emp-alex', payload))
        self.assertTrue(replay['replayed'])
        self.assertEqual(replay['ticket_id'], own['ticket_id'])
        with self.assertRaises(service_context.ExistingRequestError):
            workflow.prepare('emp-alex', 'Email still fails', self.response)

    def test_server_catches_late_legacy_ticket_before_insert(self):
        draft_id = workflow.prepare('emp-alex', 'My email fails', self.response)
        workflow.save_review('emp-alex', draft_id, fields())
        payload = core.TicketPayload(**workflow.get('emp-alex', draft_id)['review'])
        legacy_ticket('emp-alex', 'email')
        with self.assertRaises(service_context.ExistingRequestError):
            core.create_ticket('emp-alex', payload, core.approval_digest('emp-alex', payload))
        self.assertEqual(workflow.list_tickets('emp-alex'), [])

    def test_simultaneous_drafts_insert_once_without_silent_duplicate_success(self):
        barrier = Barrier(2)
        def generate(*_args):
            barrier.wait(timeout=10)
            return result()
        with patch.object(drafting, 'draft', side_effect=generate), ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(workflow.prepare, 'emp-alex', 'My email fails', self.response) for _ in range(2)]
            created, denied = [], 0
            for future in futures:
                try:
                    created.append(future.result(timeout=15))
                except service_context.ExistingRequestError:
                    denied += 1
        self.assertEqual(len(created), 1)
        self.assertEqual(denied, 1)
        self.assertEqual([draft['id'] for draft in workflow.list_drafts('emp-alex')], created)


class ServiceUITests(unittest.TestCase):
    def test_published_incident_ticket_snapshot_and_duplicate_notice_in_employee_view(self):
        with tempfile.TemporaryDirectory() as tmp:
            database = Path(tmp) / 'ui.sqlite3'
            env = {'SUPPORT_DB': str(database), 'PYTHON_DOTENV_DISABLED': '1', 'MODEL_CONFIG_SOURCE': 'sqlite',
                   'OBSERVABILITY_PROVIDER': 'none', 'LANGSMITH_TRACING': 'false',
                   'RETRIEVAL_BACKEND': 'lexical', 'SMARTIT_UI_MODE': 'demo', 'ENHANCED_CITATION_STYLE': 'inline'}
            bundle = contract.EvidenceBundle('fictional-v1', 'fictional-hash', (contract.Passage(**SOURCE),))
            model = Mock()
            model.bind.return_value = model
            model.ainvoke = AsyncMock(return_value=AIMessage(content=json.dumps(
                {'status': 'answer', 'answer': 'Observe the documented result [E1].', 'evidence_ids': ['E1']})))
            with patch.dict(os.environ, env), patch.object(validated_chat, 'DATABASE', database), \
                    patch.object(versioned_kb, 'resolve_active', return_value=None), \
                    patch.object(validated_chat, 'retrieve', return_value=bundle), \
                    patch.object(model_settings, 'build_chat_model', return_value=model), \
                    patch.object(drafting, 'draft') as draft:
                store.initialize()
                ticket = legacy_ticket()
                store.publish_status('vpn', 'degraded', 'investigating', 'VPN incident', 'Published VPN update')
                model_settings.save_chat('openai', 'fixture-model', 'https://example.test', 'fixture')
                app = AppTest.from_file(str(store.ROOT / 'app.py')).run(timeout=45)
                next(item for item in app.text_input if item.label == 'Username').set_value('alex')
                next(button for button in app.button if button.label == 'Sign in').click().run(timeout=45)
                app.session_state['validated_chat_enabled'] = True
                app.session_state['validated_chat_retriever'] = 'hybrid'
                app._page_hash = calc_hash('chat')
                app.run(timeout=45)
                app.chat_input[0].set_value('My VPN fails').run(timeout=45)
                self.assertFalse(app.exception)
                self.assertTrue(any(item.value == 'Published VPN update' for item in app.text))
                self.assertTrue(any(ticket['id'] in item.value for item in app.text))
                self.assertTrue(any(item.value.startswith('Checked ') and 'UTC' in item.value for item in app.caption))
                self.assertFalse(any('not direct infrastructure monitoring' in item.value for item in app.caption))
                self.assertTrue(any('IT is working on this incident' in item.value for item in app.warning))
                snapshot = next(message['service_snapshot']
                                for conversation in app.session_state['conversations'].values()
                                for message in conversation['messages'] if message.get('service_snapshot'))
                store.publish_status('vpn', 'operational', 'resolved', 'VPN incident', 'New resolved update')
                app.run(timeout=45)
                self.assertTrue(any(item.value == 'Published VPN update' for item in app.text))
                self.assertEqual(snapshot['services'][0]['health'], 'degraded')
                next(button for button in app.button
                     if button.label == 'Draft a ticket for IT').click().run(timeout=45)
                self.assertFalse(app.exception)
                self.assertTrue(any('already have a related ticket or draft' in item.value for item in app.warning))
                draft.assert_not_called()
                self.assertEqual(workflow.list_drafts('emp-alex'), [])
                model.ainvoke.assert_awaited_once()
