"""Request lifecycle, model configuration, request detail page, and streaming."""
import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from support import model_settings, rag, store
from support.assistant import stream_respond


def _temp_env(case, name):
    root = store.ROOT / 'artifacts' / 'test-runs'
    root.mkdir(parents=True, exist_ok=True)
    handle = tempfile.TemporaryDirectory(dir=root)
    case.addCleanup(handle.cleanup)
    env = patch.dict(os.environ, {'SUPPORT_DB': str(Path(handle.name) / name),
                                  'RETRIEVAL_BACKEND': 'lexical', 'OBSERVABILITY_PROVIDER': 'none',
                                  'LANGSMITH_TRACING': 'false'})
    env.start()
    case.addCleanup(env.stop)
    store.initialize()
    return handle.name


class TicketActivityTests(unittest.TestCase):
    def setUp(self):
        _temp_env(self, 'requests.db')

    def test_urgency_activity_and_ownership(self):
        draft = store.prepare_draft('emp-alex', 'vpn', 'VPN issue', 'Error 809 after MFA', urgency='1 - High')
        self.assertEqual(draft['urgency'], '1 - High')
        result = store.create_support_ticket('emp-alex', draft['id'], draft['id'])
        ticket = result['ticket']
        self.assertEqual(ticket['urgency'], '1 - High')
        self.assertEqual(ticket['assignee'], 'IT Service Desk')
        events = store.ticket_updates(ticket['id'])
        self.assertEqual([event['kind'] for event in events], ['created'])

        store.update_ticket(ticket['id'], 'in_progress')
        store.add_ticket_note(ticket['id'], 'Alex Chen', 'Still failing after reconnecting.')
        events = store.ticket_updates(ticket['id'])
        self.assertEqual(len(events), 3)
        self.assertEqual(events[0]['message'], 'Still failing after reconnecting.')
        self.assertTrue(any(event['kind'] == 'status' for event in events))

        self.assertIsNone(store.get_ticket(ticket['id'], 'emp-jamie'))
        self.assertEqual(store.get_ticket(ticket['id'], 'emp-alex')['status'], 'in_progress')

        store.update_ticket(ticket['id'], 'resolved', actor='Alex Chen', note='Fixed it.')
        self.assertEqual(store.get_ticket(ticket['id'])['status'], 'resolved')
        with self.assertRaises(ValueError):
            store.prepare_draft('emp-alex', 'vpn', 'Bad urgency', 'Details', urgency='9 - Urgent')
        with self.assertRaises(ValueError):
            store.add_ticket_note(ticket['id'], 'Alex Chen', '   ')

    def test_revise_draft_updates_urgency(self):
        draft = store.prepare_draft('emp-alex', 'email', 'Mail not sending', 'Outbox stuck')
        revised = store.revise_draft('emp-alex', draft['id'], 'email', 'Mail not sending', 'Outbox stuck', '2 - Medium')
        self.assertEqual(revised['urgency'], '2 - Medium')
        submitted = store.create_support_ticket('emp-alex', draft['id'], draft['id'])
        self.assertEqual(submitted['ticket']['urgency'], '2 - Medium')


class ModelSettingsTests(unittest.TestCase):
    def setUp(self):
        _temp_env(self, 'models.db')

    def test_save_mask_and_validate(self):
        saved = model_settings.save_chat('openai', 'gpt-4o-mini', 'https://api.example.com/v1', 'secret-key')
        self.assertEqual(saved['chat_provider'], 'openai')
        self.assertEqual(saved['chat_model'], 'gpt-4o-mini')
        self.assertEqual(saved['chat_api_key'], 'secret-key')
        masked = model_settings.masked(saved)
        self.assertNotIn('secret-key', str(masked))
        self.assertEqual(masked['chat_api_key'], '••••••••')
        for arguments in [('bogus', 'model', 'https://api.example.com/v1', None),
                          ('openai', '', 'https://api.example.com/v1', None),
                          ('openai', 'model', 'not-a-url', None)]:
            with self.assertRaises(ValueError):
                model_settings.save_chat(*arguments)
        kept = model_settings.save_chat('openai', 'gpt-4o-mini', 'https://api.example.com/v1', None)
        self.assertEqual(kept['chat_api_key'], 'secret-key')
        cleared = model_settings.save_chat('openai', 'gpt-4o-mini', 'https://api.example.com/v1', '')
        self.assertEqual(cleared['chat_api_key'], '')

    def test_embedding_model_flows_into_rag_settings(self):
        model_settings.save_embedding('ollama', 'mxbai-embed-large', 'http://127.0.0.1:11434', None)
        settings = rag.get_settings()
        self.assertEqual(settings['embedding_model'], 'mxbai-embed-large')
        self.assertEqual(settings['embedding_provider'], 'ollama')
        # Switching provider changes the collection fingerprint.
        article = {'source': 'vpn.md', 'body': 'text'}
        first = rag.collection_name('internal', settings, [article])
        settings['embedding_provider'] = 'openai'
        self.assertNotEqual(first, rag.collection_name('internal', settings, [article]))


class StreamingTests(unittest.TestCase):
    def test_stream_respond_passes_tokens_and_result(self):
        async def fake_events(employee_id, query, history, images=None, stream=False):
            yield 'token', 'Hel'
            yield 'token', 'lo'
            yield 'result', {'answer': 'Hello', 'trace': [], 'sources': [], 'draft': None, 'service': None}

        holder = {}

        async def consume():
            return [chunk async for chunk in stream_respond('emp-alex', 'hi', holder=holder)]

        with patch('support.assistant._turn_events', fake_events):
            chunks = asyncio.run(consume())
        self.assertEqual(chunks, ['Hel', 'lo'])
        self.assertEqual(holder['result']['answer'], 'Hello')

    def test_stream_respond_guided_mode_returns_single_chunk(self):
        holder = {}
        with patch('support.assistant.respond', return_value={'answer': 'Guided answer', 'trace': [], 'sources': [],
                                                             'draft': None, 'service': 'vpn'}):
            async def consume():
                return [chunk async for chunk in stream_respond('emp-alex', 'hi', mode='Guided support', holder=holder)]
            chunks = asyncio.run(consume())
        self.assertEqual(chunks, ['Guided answer'])
        self.assertEqual(holder['result']['answer'], 'Guided answer')


class RequestPageTests(unittest.TestCase):
    def setUp(self):
        _temp_env(self, 'request_page.db')

    def test_request_detail_shows_activity_and_resolves(self):
        from streamlit.testing.v1 import AppTest
        from streamlit.navigation.page import calc_hash

        draft = store.prepare_draft('emp-alex', 'printing', 'Printer offline', 'Floor 3 printer is offline.', '2 - Medium')
        ticket = store.create_support_ticket('emp-alex', draft['id'], draft['id'])['ticket']
        app = AppTest.from_file(str(store.ROOT / 'app.py')).run(timeout=60)
        app.text_input[0].set_value('alex')
        next(button for button in app.button if button.label == 'Sign in').click().run(timeout=60)
        app.query_params = {'id': ticket['id']}
        app._page_hash = calc_hash('request')
        app.run(timeout=60)
        self.assertEqual(len(app.exception), 0)
        self.assertTrue(any('Printer offline' in title.value for title in app.title))
        self.assertTrue(any('Floor 3 printer is offline.' in markdown.value for markdown in app.markdown))
        next(button for button in app.button if button.label == 'Mark as resolved').click().run(timeout=60)
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(store.get_ticket(ticket['id'])['status'], 'resolved')


class HomeActiveItemsTests(unittest.TestCase):
    def setUp(self):
        _temp_env(self, 'home_rows.db')

    def test_active_item_row_opens_filtered_requests(self):
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file(str(store.ROOT / 'app.py')).run(timeout=60)
        next(field for field in app.text_input if field.label == 'Username').set_value('alex')
        next(button for button in app.button if button.label == 'Sign in').click().run(timeout=60)
        self.assertEqual(len(app.exception), 0)
        labels = [button.label for button in app.button]
        for label in ('Open requests', 'In progress', 'Resolved'):
            self.assertIn(label, labels)
        next(button for button in app.button if button.label == 'Open requests').click().run(timeout=60)
        self.assertEqual(len(app.exception), 0)
        self.assertEqual(app.title[0].value, 'My requests')
        self.assertEqual(app.button_group[0].value, 'Open')


if __name__ == '__main__':
    unittest.main()
