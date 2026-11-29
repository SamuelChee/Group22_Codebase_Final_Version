import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest
from streamlit.navigation.page import calc_hash
from support import store
from support.assistant import respond
from support import content


def fake_stream(employee, query, mode='LLM agent', history=None, last_service=None, images=None, holder=None):
    """Stand-in for the streaming assistant: uses the deterministic guided turn."""
    result = respond(employee, query, 'Guided support', history, last_service)
    holder['result'] = result

    async def generator():
        yield result['answer']

    return generator()


class UITests(unittest.TestCase):
    def login(self, app, username='alex'):
        next(x for x in app.text_input if x.label == 'Username').set_value(username)
        next(b for b in app.button if b.label == 'Sign in').click().run(timeout=45)
        self.assertEqual(len(app.exception), 0)
        return app

    def test_environment_model_settings_are_read_only(self):
        root = store.ROOT / 'artifacts' / 'test-runs'
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            settings = {'SUPPORT_DB': str(Path(tmp) / 'environment-ui.db'),
                        'MODEL_CONFIG_SOURCE': 'environment', 'CHAT_PROVIDER': 'openai',
                        'CHAT_MODEL': 'deepseek-flash', 'CHAT_BASE_URL': 'https://example.test/v1',
                        'CHAT_API_KEY': 'test-only-key', 'EMBEDDING_PROVIDER': 'ollama',
                        'EMBEDDING_MODEL': 'qwen3-embedding:0.6b',
                        'EMBEDDING_BASE_URL': 'http://127.0.0.1:11434',
                        'RETRIEVAL_BACKEND': 'lexical', 'OBSERVABILITY_PROVIDER': 'none'}
            with patch.dict(os.environ, settings):
                app = AppTest.from_file(str(store.ROOT / 'app.py')).run(timeout=45)
                self.login(app)
                app._page_hash = calc_hash('developer')
                app.run(timeout=45)
                app.button_group[0].set_value('Models').run(timeout=45)
                self.assertEqual(len(app.exception), 0)
                self.assertTrue(any('controlled by the environment' in item.value for item in app.info))
                self.assertTrue(next(item for item in app.selectbox if item.label == 'Chat provider').disabled)
                self.assertTrue(next(item for item in app.button if item.label == 'Save chat model').disabled)
                self.assertTrue(next(item for item in app.button if item.label == 'Save embedding model').disabled)

    def test_isolated_dense_inspector_guard_and_results(self):
        from support import developer

        root = store.ROOT / 'artifacts' / 'test-runs'
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            database = Path(tmp) / 'inspector.db'
            settings = {'SUPPORT_DB': str(database), 'PYTHON_DOTENV_DISABLED': '1',
                        'MODEL_CONFIG_SOURCE': 'sqlite', 'RETRIEVAL_BACKEND': 'lexical',
                        'OBSERVABILITY_PROVIDER': 'none', 'LANGSMITH_TRACING': 'false'}
            result = {'title': 'Synthetic title', 'source': 'synthetic.md', 'visibility': 'internal',
                      'retrieval': 'dense_snapshot', 'chunk_index': 0, 'chunk_count': 1,
                      'citation_url': '/knowledge?article=synthetic.md', 'chunk_id': 'SYN-test:0000',
                      'corpus_version': 'v1', 'dense_rank': 1, 'distance': 0.25,
                      'score': 0.8, 'text': 'Synthetic evidence passage.', 'origin_url': ''}
            with patch.dict(os.environ, settings):
                with patch('support.dense_v1.search', return_value=[result]) as search:
                    with patch.object(developer, 'T04_DATABASE', Path(tmp) / 'different.db'):
                        app = AppTest.from_file(str(store.ROOT / 'app.py')).run(timeout=45)
                        self.login(app)
                        app._page_hash = calc_hash('developer')
                        app.run(timeout=45)
                        app.button_group[0].set_value('RAG inspection').run(timeout=45)
                        next(item for item in app.selectbox if item.label == 'Retrieval mode').set_value(developer.SNAPSHOT_MODE)
                        next(item for item in app.text_input if item.label == 'Test query').set_value('Synthetic query')
                        next(button for button in app.button if button.label == 'Inspect retrieval').click().run(timeout=45)
                        self.assertTrue(any('isolated corpus database' in item.value for item in app.error))
                        search.assert_not_called()
                    with patch.object(developer, 'T04_DATABASE', database):
                        next(button for button in app.button if button.label == 'Inspect retrieval').click().run(timeout=45)
                        self.assertEqual(len(app.exception), 0)
                        self.assertTrue(any('SYN-test:0000' in item.value for item in app.caption))
                        self.assertTrue(any('squared L2' in item.value for item in app.caption))
                        self.assertTrue(any('Synthetic evidence passage.' in item.value for item in app.text))
                        search.assert_called_once()

    def test_isolated_bm25_and_hybrid_inspector_guards_and_ranks(self):
        from support import developer

        root = store.ROOT / 'artifacts' / 'test-runs'
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            database = Path(tmp) / 'inspector.db'
            settings = {'SUPPORT_DB': str(database), 'PYTHON_DOTENV_DISABLED': '1',
                        'MODEL_CONFIG_SOURCE': 'sqlite', 'RETRIEVAL_BACKEND': 'lexical',
                        'OBSERVABILITY_PROVIDER': 'none', 'LANGSMITH_TRACING': 'false'}
            result = {'title': 'Synthetic title', 'source': 'synthetic.md', 'visibility': 'internal',
                      'retrieval': 'hybrid_snapshot', 'chunk_index': 0, 'chunk_count': 1,
                      'citation_url': '/knowledge?article=synthetic.md', 'chunk_id': 'SYN-test:0000',
                      'corpus_version': 'v1', 'corpus_hash': 'synthetic-hash', 'dense_rank': 2,
                      'bm25_rank': 1, 'fused_rank': 1, 'score': 1 / 61 + 1 / 62,
                      'text': 'Synthetic evidence passage.', 'origin_url': ''}
            comparison = {'fused': [result], 'dense': [result], 'bm25': [result],
                          'corpus_version': 'v1', 'corpus_hash': 'synthetic-hash',
                          'candidate_limit': 20, 'rrf_constant': 60}
            with patch.dict(os.environ, settings), \
                    patch('support.bm25_v1.search', return_value=[result]) as bm25, \
                    patch('support.hybrid_v1.search', return_value=comparison) as hybrid:
                app = AppTest.from_file(str(store.ROOT / 'app.py')).run(timeout=45)
                self.login(app)
                app._page_hash = calc_hash('developer')
                app.run(timeout=45)
                app.button_group[0].set_value('RAG inspection').run(timeout=45)
                for mode, search in ((developer.BM25_SNAPSHOT_MODE, bm25),
                                     (developer.HYBRID_SNAPSHOT_MODE, hybrid)):
                    next(item for item in app.selectbox if item.label == 'Retrieval mode').set_value(mode)
                    next(item for item in app.text_input if item.label == 'Test query').set_value('Synthetic query')
                    with patch.object(developer, 'T04_DATABASE', Path(tmp) / 'different.db'):
                        next(b for b in app.button if b.label == 'Inspect retrieval').click().run(timeout=45)
                        self.assertTrue(any('isolated corpus database' in item.value for item in app.error))
                        search.assert_not_called()
                    with patch.object(developer, 'T04_DATABASE', database):
                        next(item for item in app.radio if item.label == 'Retrieval audience').set_value('public')
                        next(b for b in app.button if b.label == 'Inspect retrieval').click().run(timeout=45)
                        self.assertTrue(any('internal audience' in item.value for item in app.error))
                        search.assert_not_called()
                        next(item for item in app.radio if item.label == 'Retrieval audience').set_value('internal')
                        next(b for b in app.button if b.label == 'Inspect retrieval').click().run(timeout=45)
                        self.assertEqual(len(app.exception), 0)
                        self.assertTrue(any('BM25 rank 1' in item.value for item in app.caption))
                        self.assertTrue(any('not calibrated confidence' in item.value for item in app.caption))
                        self.assertTrue(any('Resolved query: not applied' in item.value for item in app.caption))
                        search.assert_called_once()
                self.assertTrue(any('RRF constant 60' in item.value for item in app.caption))
                self.assertEqual(len(app.dataframe), 2)

    def test_tool_free_model_draft_and_confirm_in_chat(self):
        from unittest.mock import AsyncMock, Mock
        from langchain_core.messages import AIMessage, AIMessageChunk

        model = Mock()
        model.ainvoke = AsyncMock(side_effect=[
            AIMessage(content='{"service":"email","escalate":true}'),
            AIMessage(content='{"title":"Email issue","description":"Email fails after restart."}'),
        ])

        async def chunks():
            yield AIMessageChunk(content='IT follow-up may be needed.')

        model.astream.return_value = chunks()
        root = store.ROOT / 'artifacts' / 'test-runs'
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            settings = {'SUPPORT_DB': str(Path(tmp) / 'tool-free-ui.db'),
                        'MODEL_CONFIG_SOURCE': 'sqlite', 'PYTHON_DOTENV_DISABLED': '1',
                        'CHAT_API_KEY': 'synthetic-only', 'CHAT_BASE_URL': 'http://127.0.0.1:1',
                        'RETRIEVAL_BACKEND': 'lexical', 'OBSERVABILITY_PROVIDER': 'none',
                        'LANGSMITH_TRACING': 'false'}
            with patch.dict(os.environ, settings):
                with patch('support.model_settings.build_chat_model', return_value=model):
                    app = AppTest.from_file(str(store.ROOT / 'app.py')).run(timeout=45)
                    self.login(app)
                    app._page_hash = calc_hash('chat')
                    app.run(timeout=45)
                    app.chat_input[0].set_value('Email fails after restart. Please contact IT.').run(timeout=45)
                    self.assertEqual(len(app.exception), 0)
                    self.assertEqual(store.list_tickets(), [])
                    self.assertEqual(next(item for item in app.text_input if item.label == 'Issue title').value, 'Email issue')
                    next(button for button in app.button if button.label == 'Submit support ticket').click().run(timeout=45)
                    self.assertEqual(len(app.exception), 0)
                    self.assertEqual(len(store.list_tickets()), 1)
                    self.assertEqual(store.list_tickets()[0]['title'], 'Email issue')
        model.bind_tools.assert_not_called()
        self.assertNotIn('tools', model.astream.call_args.kwargs)

    def test_developer_publishing_and_retrieval(self):
        root = store.ROOT / 'artifacts' / 'test-runs'
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            with patch.dict(os.environ, {'SUPPORT_DB': str(Path(tmp) / 'admin.db'), 'RETRIEVAL_BACKEND': 'lexical', 'OBSERVABILITY_PROVIDER': 'none'}):
                app = AppTest.from_file(str(store.ROOT / 'app.py')).run(timeout=45)
                self.login(app)
                app._page_hash = calc_hash('developer')
                app.run(timeout=45)
                self.assertEqual(len(app.exception), 0)
                app.button_group[0].set_value('Announcements').run(timeout=45)
                next(x for x in app.text_input if x.label == 'Announcement title').set_value('Office access update')
                next(x for x in app.text_area if x.label == 'Announcement body').set_value('IT support is available through the portal.')
                next(b for b in app.button if b.label == 'Save announcement').click().run(timeout=45)
                self.assertEqual(len(app.exception), 0)
                self.assertTrue(any(r['title'] == 'Office access update' for r in content.list_announcements()))
                app.button_group[0].set_value('Knowledge').run(timeout=45)
                next(x for x in app.text_input if x.label == 'Article title').set_value('Public dock setup')
                next(x for x in app.text_area if x.label.startswith('Knowledge text')).set_value('zxuiconfig: use the approved docking station.')
                next(x for x in app.selectbox if x.label == 'Visibility').set_value('public')
                next(x for x in app.checkbox if x.label == 'Recommended on Home').check()
                next(b for b in app.button if b.label == 'Save knowledge article').click().run(timeout=45)
                self.assertEqual(len(app.exception), 0)
                self.assertEqual(content.promoted_articles('recommended')[0]['title'], 'Public dock setup')
                app.button_group[0].set_value('RAG inspection').run(timeout=45)
                next(x for x in app.text_input if x.label == 'Test query').set_value('zxuiconfig')
                next(x for x in app.radio if x.label == 'Retrieval audience').set_value('public')
                next(b for b in app.button if b.label == 'Inspect retrieval').click().run(timeout=45)
                self.assertEqual(len(app.exception), 0)
                self.assertTrue(any('zxuiconfig' in t.value for t in app.text))
                app._page_hash = calc_hash('')
                app.run(timeout=45)
                self.assertTrue(any(x.label == 'Office access update' for x in app.expander))
                self.assertTrue(any('Public dock setup' in m.value for m in app.markdown))

    def test_chat_draft_and_confirmation(self):
        root = store.ROOT / 'artifacts' / 'test-runs'
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            with patch.dict(os.environ, {'SUPPORT_DB': str(Path(tmp) / 'ui.db'), 'RETRIEVAL_BACKEND': 'lexical', 'LANGSMITH_TRACING': 'false'}):
                # Test the UI and actual MCP independently of model inference speed.
                stream_patch = patch('support.assistant.stream_respond', side_effect=fake_stream)
                stream_patch.start()
                self.addCleanup(stream_patch.stop)
                app = AppTest.from_file(str(store.ROOT / 'app.py')).run(timeout=45)
                self.login(app)
                self.assertEqual(len(app.exception), 0)
                self.assertTrue(any('Contoso Ltd' in x.value for x in app.markdown))
                self.assertFalse(any('scripted demo' in x.value.lower() or 'demo employee' in x.value.lower() for x in app.markdown))
                self.assertTrue(any('Announcements' in x.value for x in app.markdown))
                # Selecting a suggestion and pressing Search opens that knowledge article.
                option = next(item for item in app.selectbox[0].options if 'Connect to the Contoso VPN' in item)
                app.selectbox[0].set_value(option).run(timeout=45)
                next(b for b in app.button if b.label == 'Search').click().run(timeout=45)
                self.assertEqual(len(app.exception), 0)
                self.assertTrue(any('VPN connection troubleshooting' in x.value for x in app.markdown))
                # Callable st.Page routes are selected by URL-path hash in AppTest.
                app._page_hash = calc_hash('chat')
                app.run(timeout=45)
                self.assertEqual(app.title[0].value, 'Get support')
                app.chat_input[0].set_value('My VPN cannot connect').run(timeout=45)
                self.assertEqual(len(app.exception), 0)
                self.assertTrue(any('operational' in x.value for x in app.markdown))
                self.assertFalse(any(x.label == 'Draft a support ticket' for x in app.expander))
                self.assertFalse(any(b.label == 'Submit support ticket' for b in app.button))
                app.chat_input[0].set_value('VPN still fails after reconnecting. Please open a ticket.').run(timeout=45)
                self.assertEqual(len(app.exception), 0)
                self.assertEqual(store.list_tickets(), [])
                next(b for b in app.button if b.label == 'Cancel').click().run(timeout=45)
                self.assertEqual(store.list_tickets(), [])
                self.assertFalse(any(b.label == 'Submit support ticket' for b in app.button))
                app.chat_input[0].set_value('VPN still fails even after reconnecting and using the approved client.').run(timeout=45)
                next(x for x in app.text_input if x.label == 'Issue title').set_value('VPN cannot connect')
                next(x for x in app.text_area if x.label == 'What is happening?').set_value('Error 809 after MFA; reconnect attempted.')
                next(b for b in app.button if b.label == 'Submit support ticket').click().run(timeout=45)
                self.assertEqual(len(app.exception), 0)
                self.assertEqual(len(store.list_tickets()), 1)
                self.assertEqual(store.list_tickets()[0]['title'], 'VPN cannot connect')
                self.assertTrue(any('created' in x.value for x in app.markdown))
                self.assertFalse(any(b.label == 'Submit support ticket' for b in app.button))
                app.chat_input[0].set_value('Please open another VPN ticket for this issue.').run(timeout=45)
                self.assertFalse(any(b.label == 'Submit support ticket' for b in app.button))
                self.assertEqual(len(store.list_tickets()), 1)


    def test_returning_username_restores_profile_and_requests(self):
        from support.identity import get_profile
        root = store.ROOT / 'artifacts' / 'test-runs'
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=root) as tmp:
            with patch.dict(os.environ, {'SUPPORT_DB': str(Path(tmp) / 'identity.db'), 'RETRIEVAL_BACKEND': 'lexical', 'OBSERVABILITY_PROVIDER': 'none'}):
                stream_patch = patch('support.assistant.stream_respond', side_effect=fake_stream)
                stream_patch.start()
                self.addCleanup(stream_patch.stop)
                app = AppTest.from_file(str(store.ROOT / 'app.py')).run(timeout=45)
                self.assertEqual(app.title[0].value, 'Welcome back')
                self.login(app, 'kelvin.choi')
                first_id = app.session_state['signed_in_employee']
                first_profile = get_profile(first_id)
                self.assertFalse(any(x.label == 'Employee' for x in app.selectbox))
                app._page_hash = calc_hash('chat')
                app.run(timeout=45)
                app.chat_input[0].set_value('The printer is still not working after reconnecting. I need IT to investigate.').run(timeout=45)
                next(x for x in app.text_input if x.label == 'Issue title').set_value('Printer connection issue')
                next(x for x in app.text_area if x.label == 'What is happening?').set_value('The printer is offline after reconnecting.')
                next(b for b in app.button if b.label == 'Submit support ticket').click().run(timeout=45)
                self.assertEqual(len(app.exception), 0)
                ticket = store.find_existing_ticket(first_id)[0]
                next(b for b in app.button if b.label == 'Sign out').click().run(timeout=45)
                self.assertEqual(app.title[0].value, 'Welcome back')
                self.login(app, '  KELVIN.CHOI  ')
                self.assertEqual(app.session_state['signed_in_employee'], first_id)
                restored = get_profile(first_id)
                self.assertEqual(restored['department'], first_profile['department'])
                self.assertEqual(restored['job_title'], first_profile['job_title'])
                app._page_hash = calc_hash('requests')
                app.run(timeout=45)
                self.assertTrue(any(ticket['id'] in x.value for x in app.caption))
                next(b for b in app.button if b.label == 'Sign out').click().run(timeout=45)
                self.login(app, 'another.employee')
                self.assertNotEqual(app.session_state['signed_in_employee'], first_id)
                app._page_hash = calc_hash('requests')
                app.run(timeout=45)
                self.assertFalse(any(ticket['id'] in x.value for x in app.caption))


if __name__ == '__main__':
    unittest.main()
