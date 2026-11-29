"""Integration checks use isolated databases and real subprocess MCP, no provider key."""
import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from support import store
from support.retrieval import search


class StoreTests(unittest.TestCase):
    def setUp(self):
        temp_root = store.ROOT / 'artifacts' / 'test-runs'
        temp_root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=temp_root)
        self.env = patch.dict(os.environ, {'SUPPORT_DB': str(Path(self.temp.name) / 'test.db'), 'RETRIEVAL_BACKEND': 'lexical', 'LANGSMITH_TRACING': 'false'})
        self.env.start()
        store.initialize()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def test_incident_lifecycle(self):
        iid = store.publish_status('vpn', 'major_outage', 'investigating', 'VPN outage', 'Authentication failures')
        self.assertEqual(store.get_service_status('vpn')['incident']['id'], iid)
        store.publish_status('vpn', 'degraded', 'monitoring', 'VPN outage', 'Recovery underway')
        store.publish_status('vpn', 'operational', 'resolved', 'VPN outage', 'Recovered')
        self.assertIsNone(store.get_service_status('vpn')['incident'])
        self.assertEqual(len(store.incident_history()[0]['updates']), 3)
        with self.assertRaises(ValueError):
            store.publish_status('email', 'operational', 'investigating', 'Invalid', 'Invalid')

    def test_ticket_approval_isolation_and_duplicates(self):
        draft = store.prepare_draft('emp-alex', 'vpn', 'VPN failed', 'MFA completed, error 809')
        with self.assertRaises(PermissionError):
            store.create_support_ticket('emp-alex', draft['id'])
        with self.assertRaises(PermissionError):
            store.create_support_ticket('emp-jamie', draft['id'], draft['id'])
        incident = store.publish_status('vpn', 'major_outage', 'investigating', 'VPN outage', 'Investigating')
        first = store.create_support_ticket('emp-alex', draft['id'], draft['id'])
        self.assertTrue(first['created'])
        self.assertEqual(first['ticket']['incident_id'], incident)
        second = store.create_support_ticket('emp-alex', draft['id'], draft['id'])
        self.assertFalse(second['created'])
        self.assertEqual(first['ticket']['id'], second['ticket']['id'])
        other = store.prepare_draft('emp-alex', 'vpn', 'VPN follow-up', 'Same issue')
        duplicate = store.create_support_ticket('emp-alex', other['id'], other['id'])
        self.assertEqual(first['ticket']['id'], duplicate['ticket']['id'])
        self.assertEqual(store.find_existing_ticket('emp-jamie'), [])
        store.update_ticket(first['ticket']['id'], 'resolved')
        # A repeated confirmation of the SAME draft must remain idempotent after resolution.
        third = store.create_support_ticket('emp-alex', draft['id'], draft['id'])
        self.assertEqual(first['ticket']['id'], third['ticket']['id'])
        replay = store.create_support_ticket('emp-alex', other['id'], other['id'])
        self.assertEqual(first['ticket']['id'], replay['ticket']['id'])

    def test_retrieval(self):
        result = search('VPN connection error MFA')
        self.assertEqual(result[0]['source'], 'vpn.md')
        self.assertEqual(search('zzzxxyyq'), [])

    def test_real_mcp_fresh_status_and_ticket_flow(self):
        from support.assistant import respond, draft_ticket, confirm_ticket, client_for
        healthy = respond('emp-alex', 'My VPN cannot connect', 'Guided support')
        self.assertIn('operational', healthy['answer'])
        self.assertEqual(healthy['sources'][0]['source'], 'vpn.md')
        # Employees see the article title, never the internal .md file name.
        self.assertIn('Connect to the Contoso VPN', healthy['answer'])
        self.assertNotIn('.md', healthy['answer'])
        incident = store.publish_status('vpn', 'major_outage', 'investigating', 'VPN outage', 'Company authentication outage')
        failed = respond('emp-alex', 'Is VPN working now?', 'Guided support')
        self.assertIn(incident, failed['answer'])
        self.assertEqual(failed['sources'], [])
        draft = draft_ticket('emp-alex', 'vpn', 'Unable to connect', 'Error 809 after MFA')
        created, trace = confirm_ticket('emp-alex', draft['id'])
        self.assertTrue(created['created'])
        self.assertEqual(trace[0]['tool'], 'create_support_ticket')
        async def checks():
            async with client_for('emp-jamie') as client:
                catalog = await client.list_tools()
                self.assertIn('get_service_status', [t.name for t in catalog])
                rows = await client.call_tool('find_existing_ticket', {})
                self.assertEqual(rows.data, [])
                with self.assertRaises(Exception):
                    await client.call_tool('create_support_ticket', {'draft_id': draft['id']})
        asyncio.run(checks())
        store.publish_status('vpn', 'operational', 'resolved', 'VPN outage', 'Recovered')
        recovered = respond('emp-alex', 'VPN status?', 'Guided support')
        self.assertIn('operational', recovered['answer'])
        self.assertIn(created['ticket']['id'], recovered['answer'])

    def test_application_routes_with_tool_free_fake_model(self):
        from unittest.mock import AsyncMock, Mock
        from langchain_core.messages import AIMessage
        from support.assistant import agent_turn

        model = Mock()
        model.ainvoke = AsyncMock(side_effect=[
            AIMessage(content='{"service":"vpn","escalate":false}'),
            AIMessage(content='Service status verified through MCP.'),
        ])
        with patch('support.model_settings.build_chat_model', return_value=model):
            result = asyncio.run(agent_turn('emp-alex', 'Check VPN', []))
        model.bind_tools.assert_not_called()
        self.assertEqual(result['trace'][0]['tool'], 'get_service_status')
        self.assertIn('verified', result['answer'])


if __name__ == '__main__':
    unittest.main()
