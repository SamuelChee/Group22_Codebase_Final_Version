import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from langchain_core.messages import AIMessage, AIMessageChunk

from support import store
from support.assistant import agent_turn, stream_respond, submit_ticket_form


class ToolBoundaryTests(unittest.TestCase):
    def setUp(self):
        root = store.ROOT / 'artifacts' / 'test-runs'
        root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(self.temp.cleanup)
        environment = patch.dict(os.environ, {
            'SUPPORT_DB': str(Path(self.temp.name) / 'boundary.db'),
            'MODEL_CONFIG_SOURCE': 'sqlite',
            'CHAT_API_KEY': 'synthetic-only',
            'CHAT_BASE_URL': 'http://127.0.0.1:1',
            'PYTHON_DOTENV_DISABLED': '1',
            'RETRIEVAL_BACKEND': 'lexical',
            'OBSERVABILITY_PROVIDER': 'none',
            'LANGSMITH_TRACING': 'false',
        })
        environment.start()
        self.addCleanup(environment.stop)
        store.initialize()

    def provider(self, responses):
        model = Mock()
        model.ainvoke = AsyncMock(side_effect=responses)
        return model

    def test_application_routes_without_binding_provider_tools(self):
        model = self.provider([
            AIMessage(content='{"service":"vpn","escalate":false}'),
            AIMessage(content='VPN status checked against current service information.'),
        ])
        with patch('support.model_settings.build_chat_model', return_value=model):
            result = asyncio.run(agent_turn('emp-alex', 'Check my VPN', []))
        model.bind_tools.assert_not_called()
        self.assertEqual(model.ainvoke.await_count, 2)
        self.assertTrue(all('tools' not in call.kwargs for call in model.ainvoke.await_args_list))
        self.assertIn('get_service_status', [event['tool'] for event in result['trace']])
        self.assertIsNone(result['draft'])
        self.assertEqual(store.list_tickets(), [])

    def test_invalid_intent_never_opens_mcp(self):
        model = self.provider([AIMessage(content='{"service":"unknown","escalate":true}')])
        with patch('support.model_settings.build_chat_model', return_value=model):
            with patch('support.assistant.client_for') as client:
                with self.assertRaisesRegex(ValueError, 'intent'):
                    asyncio.run(agent_turn('emp-alex', 'Help', []))
        client.assert_not_called()
        model.bind_tools.assert_not_called()
        self.assertEqual(store.list_tickets(), [])

    def test_provider_model_identity_is_pinned_before_generation(self):
        from support import model_settings

        model = self.provider([AIMessage(content='{"service":null,"escalate":false}')])
        first = {'chat_provider': 'openai', 'chat_provider_label': 'Fictional Vendor A',
                 'chat_model': 'model-a', 'chat_base_url': 'https://a.example.test/v1', 'chat_api_key': 'synthetic'}
        second = {'chat_provider': 'ollama', 'chat_provider_label': 'Local Runtime B',
                  'chat_model': 'model-b:latest', 'chat_base_url': 'http://127.0.0.1:11434', 'chat_api_key': ''}
        results = []
        for values in (first, second):
            model.ainvoke.side_effect = [AIMessage(content='{"service":null,"escalate":false}')]
            with patch.object(model_settings, 'get', return_value=values) as settings, \
                    patch.object(model_settings, 'build_chat_model', return_value=model) as factory:
                results.append(asyncio.run(agent_turn('emp-alex', 'Help', [])))
            settings.assert_called_once_with()
            factory.assert_called_once_with(values)
        self.assertEqual(results[0]['provider_label'], 'Fictional Vendor A')
        self.assertEqual(results[0]['provider'], 'openai')
        self.assertEqual(results[0]['model'], 'model-a')
        self.assertEqual(results[1]['provider_label'], 'Local Runtime B')
        self.assertEqual(results[1]['provider'], 'ollama')
        self.assertEqual(results[1]['model'], 'model-b:latest')
        self.assertEqual(results[0]['model'], 'model-a')

    def test_unclear_service_asks_for_clarification_without_mcp(self):
        model = self.provider([AIMessage(content='{"service":null,"escalate":true}')])
        with patch('support.model_settings.build_chat_model', return_value=model):
            with patch('support.assistant.client_for') as client:
                result = asyncio.run(agent_turn('emp-alex', 'I need help', []))
        client.assert_not_called()
        self.assertIn('Which service', result['answer'])
        self.assertIsNone(result['draft'])

    def test_provider_tool_call_is_rejected(self):
        model = self.provider([AIMessage(content='', tool_calls=[
            {'name': 'create_support_ticket', 'args': {'draft_id': 'fake'}, 'id': 'tool-1'},
        ])])
        with patch('support.model_settings.build_chat_model', return_value=model):
            with patch('support.assistant.client_for') as client:
                with self.assertRaisesRegex(ValueError, 'tool'):
                    asyncio.run(agent_turn('emp-alex', 'Help', []))
        client.assert_not_called()
        self.assertEqual(store.list_tickets(), [])

    def test_drafting_failure_is_labeled_and_never_submits(self):
        model = self.provider([
            AIMessage(content='{"service":"email","escalate":true}'),
            AIMessage(content='The issue may need IT follow-up.'),
            RuntimeError('synthetic provider failure'),
        ])
        with patch('support.model_settings.build_chat_model', return_value=model):
            result = asyncio.run(agent_turn('emp-alex', 'Email still fails after restart', []))
        model.bind_tools.assert_not_called()
        self.assertIsNotNone(result['draft'])
        self.assertIn('manual', result['draft']['reason'].lower())
        self.assertEqual(store.list_tickets(), [])

    def test_model_draft_is_submitted_only_after_user_confirmation(self):
        model = self.provider([
            AIMessage(content='{"service":"email","escalate":true}'),
            AIMessage(content='The issue may need IT follow-up.'),
            AIMessage(content='{"title":"Email problem","description":"Email fails after restart."}'),
        ])
        with patch('support.model_settings.build_chat_model', return_value=model):
            result = asyncio.run(agent_turn('emp-alex', 'Email fails after restart.', []))
        draft = result['draft']
        self.assertEqual(draft['title'], 'Email problem')
        self.assertEqual(draft['description'], 'Email fails after restart.')
        self.assertEqual(store.list_tickets(), [])
        self.assertTrue(all('tools' not in call.kwargs for call in model.ainvoke.await_args_list))
        submitted, _ = submit_ticket_form('emp-alex', draft['id'], 'email', draft['title'], draft['description'])
        self.assertTrue(submitted['created'])
        self.assertEqual(len(store.list_tickets()), 1)

    def test_existing_ticket_prevents_a_new_draft(self):
        draft = store.prepare_draft('emp-alex', 'email', 'Email issue', 'Email fails.')
        existing = store.create_support_ticket('emp-alex', draft['id'], draft['id'])['ticket']
        model = self.provider([
            AIMessage(content='{"service":"email","escalate":true}'),
            AIMessage(content='An open request is available.'),
        ])
        with patch('support.model_settings.build_chat_model', return_value=model):
            result = asyncio.run(agent_turn('emp-alex', 'Email still fails', []))
        self.assertIsNone(result['draft'])
        self.assertIn(existing['id'], result['answer'])
        self.assertNotIn('prepare_support_ticket', [event['tool'] for event in result['trace']])
        self.assertEqual(len(store.list_tickets()), 1)

    def test_tool_call_in_draft_falls_back_to_manual_form(self):
        model = self.provider([
            AIMessage(content='{"service":"email","escalate":true}'),
            AIMessage(content='IT follow-up may be needed.'),
            AIMessage(content='', tool_calls=[
                {'name': 'create_support_ticket', 'args': {'draft_id': 'fake'}, 'id': 'tool-1'},
            ]),
        ])
        with patch('support.model_settings.build_chat_model', return_value=model):
            result = asyncio.run(agent_turn('emp-alex', 'Email still fails', []))
        self.assertIn('manual', result['draft']['reason'].lower())
        self.assertEqual(store.list_tickets(), [])

    def test_streamed_answer_does_not_bind_tools(self):
        model = self.provider([AIMessage(content='{"service":"vpn","escalate":false}')])

        async def chunks():
            yield AIMessageChunk(content='VPN status checked.')

        model.astream.return_value = chunks()
        holder = {}

        async def collect():
            return [chunk async for chunk in stream_respond('emp-alex', 'Check VPN', holder=holder)]

        with patch('support.model_settings.build_chat_model', return_value=model):
            output = asyncio.run(collect())
        self.assertEqual(output, ['VPN status checked.'])
        self.assertEqual(holder['result']['answer'], 'VPN status checked.')
        model.bind_tools.assert_not_called()
        self.assertNotIn('tools', model.astream.call_args.kwargs)

    def test_streamed_provider_tool_call_is_rejected(self):
        model = self.provider([AIMessage(content='{"service":"vpn","escalate":false}')])

        async def chunks():
            yield AIMessageChunk(content='', tool_call_chunks=[
                {'name': 'create_support_ticket', 'args': '{}', 'id': 'tool-1', 'index': 0},
            ])

        model.astream.return_value = chunks()

        async def collect():
            return [chunk async for chunk in stream_respond('emp-alex', 'Check VPN')]

        with patch('support.model_settings.build_chat_model', return_value=model):
            with self.assertRaisesRegex(ValueError, 'tool'):
                asyncio.run(collect())
        self.assertEqual(store.list_tickets(), [])


if __name__ == '__main__':
    unittest.main()
