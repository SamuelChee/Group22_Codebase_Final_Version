import os
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from support import store
from support.assistant import draft_ticket, submit_ticket_form


class TicketFlowTests(unittest.TestCase):
    def setUp(self):
        root = store.ROOT / 'artifacts' / 'test-runs'
        root.mkdir(parents=True, exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=root)
        self.env = patch.dict(os.environ, {'SUPPORT_DB': str(Path(self.tmp.name) / 'forms.db'), 'OBSERVABILITY_PROVIDER': 'none', 'RETRIEVAL_BACKEND': 'lexical'})
        self.env.start()
        store.initialize()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_reviewed_form_values_are_submitted_and_retry_is_idempotent(self):
        draft = draft_ticket('emp-alex', 'email', 'Initial title', 'Known symptoms')
        self.assertEqual(store.list_tickets(), [])
        incident = store.publish_status('vpn', 'degraded', 'investigating', 'VPN degradation', 'Investigating')
        result, events = submit_ticket_form('emp-alex', draft['id'], 'vpn', 'Employee edited title', 'Employee edited details\n\nStarted: 09:00')
        self.assertTrue(result['created'])
        ticket = result['ticket']
        self.assertEqual(ticket['title'], 'Employee edited title')
        self.assertEqual(ticket['service_id'], 'vpn')
        self.assertEqual(ticket['incident_id'], incident)
        self.assertIn('Started: 09:00', ticket['description'])
        self.assertEqual([e['tool'] for e in events], ['update_support_ticket_draft', 'create_support_ticket'])
        store.update_ticket(ticket['id'], 'resolved')
        retried, _ = submit_ticket_form('emp-alex', draft['id'], 'email', 'Different title on retry', 'Different text')
        self.assertFalse(retried['created'])
        self.assertEqual(retried['ticket']['id'], ticket['id'])
        self.assertEqual(retried['ticket']['title'], 'Employee edited title')
        self.assertEqual(len(store.list_tickets()), 1)

    def test_form_ownership_and_existing_ticket_guard(self):
        draft = draft_ticket('emp-alex', 'email', 'Email failure', 'Cannot send mail.')
        with self.assertRaises(PermissionError):
            store.revise_draft('emp-jamie', draft['id'], 'email', 'Hijack', 'Other employee')
        with self.assertRaises(ValueError):
            store.revise_draft('emp-alex', draft['id'], 'email', '', 'Missing title')
        self.assertEqual(store.list_tickets(), [])
        created, _ = submit_ticket_form('emp-alex', draft['id'], 'email', 'Email failure', 'Still failing')
        offered = draft_ticket('emp-alex', 'email', 'Duplicate', 'Still failing')
        self.assertNotIn('id', offered)
        self.assertEqual(offered['existing_ticket']['id'], created['ticket']['id'])

    def test_tool_free_model_can_draft_a_form_before_all_fields_are_known(self):
        from unittest.mock import AsyncMock, Mock
        from langchain_core.messages import AIMessage
        from support.assistant import agent_turn

        query = 'Email still fails after restarting Outlook and trying webmail.'
        model = Mock()
        model.ainvoke = AsyncMock(side_effect=[
            AIMessage(content='{"service":"email","escalate":true}'),
            AIMessage(content='IT follow-up may be needed.'),
            AIMessage(content='{"title":"Email still fails","description":"Email still fails after restarting Outlook and trying webmail."}'),
        ])
        with patch('support.model_settings.build_chat_model', return_value=model):
            result = asyncio.run(agent_turn('emp-alex', query, []))
        model.bind_tools.assert_not_called()
        self.assertIsNotNone(result['draft'])
        self.assertEqual(result['draft']['description'], query)
        self.assertTrue(result['answer'].strip())
        self.assertEqual(store.list_tickets(), [])
