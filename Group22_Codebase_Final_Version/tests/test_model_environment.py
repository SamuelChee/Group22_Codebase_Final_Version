import io
import os
import unittest
from unittest.mock import patch

from support import model_settings, rag


class EnvironmentModelSettingsTests(unittest.TestCase):
    def setUp(self):
        self.environment = patch.dict(os.environ, {
            'MODEL_CONFIG_SOURCE': 'environment',
            'CHAT_PROVIDER': 'openai',
            'CHAT_MODEL': 'deepseek-flash',
            'CHAT_BASE_URL': 'https://example.test/v1',
            'CHAT_API_KEY': 'test-only-key',
            'EMBEDDING_PROVIDER': 'ollama',
            'EMBEDDING_MODEL': 'qwen3-embedding:0.6b',
            'EMBEDDING_BASE_URL': 'http://127.0.0.1:11434',
        }, clear=True)
        self.environment.start()
        self.addCleanup(self.environment.stop)
        read = patch.object(model_settings, '_read', return_value={})
        read.start()
        self.addCleanup(read.stop)
        events = patch.object(model_settings.store, 'record_event')
        events.start()
        self.addCleanup(events.stop)

    def test_environment_is_authoritative_over_saved_settings(self):
        with patch.object(model_settings, '_read', return_value={'chat_model': 'saved-model'}) as read:
            values = model_settings.get()
        read.assert_not_called()
        self.assertEqual(values['chat_provider'], 'openai')
        self.assertEqual(values['chat_model'], 'deepseek-flash')
        self.assertEqual(values['embedding_model'], 'qwen3-embedding:0.6b')
        self.assertEqual(values['embedding_base_url'], 'http://127.0.0.1:11434')
        self.assertNotIn('test-only-key', str(model_settings.masked(values)))
        with self.assertRaisesRegex(ValueError, 'environment'):
            model_settings.save_chat('ollama', 'other-model', 'http://127.0.0.1:11434')

    def test_configured_provider_name_and_model_are_independent(self):
        with patch.dict(os.environ, {'CHAT_PROVIDER_LABEL': 'Fictional Vendor', 'CHAT_MODEL': 'any-model-id'}):
            settings = model_settings.chat()
            self.assertEqual(settings['provider_label'], 'Fictional Vendor')
            self.assertEqual(settings['model'], 'any-model-id')
        self.assertEqual(model_settings.chat()['provider_label'], 'API · example.test')

    def test_generation_provider_changes_do_not_change_embedding_identity(self):
        settings = {'embedding_provider': 'ollama', 'embedding_model': 'qwen3-embedding:0.6b',
                    'chunk_size': 1000, 'chunk_overlap': 150}
        articles = [{'source': 'example.md', 'body': 'synthetic text'}]
        original = rag.collection_name('internal', settings, articles)
        with patch.dict(os.environ, {'CHAT_PROVIDER': 'ollama', 'CHAT_MODEL': 'local-model',
                                     'CHAT_BASE_URL': 'http://127.0.0.1:11434'}):
            values = model_settings.get()
            self.assertEqual(values['chat_provider'], 'ollama')
            self.assertEqual(values['chat_model'], 'local-model')
            self.assertEqual(values['embedding_model'], settings['embedding_model'])
        self.assertEqual(rag.collection_name('internal', settings, articles), original)

    def test_selected_model_is_built_without_contacting_a_provider(self):
        with patch('langchain_openai.ChatOpenAI') as cloud:
            model_settings.build_chat_model()
        self.assertEqual(cloud.call_args.kwargs['model'], 'deepseek-flash')
        self.assertEqual(cloud.call_args.kwargs['base_url'], 'https://example.test/v1')
        with patch.dict(os.environ, {'CHAT_PROVIDER': 'ollama', 'CHAT_MODEL': 'local-model',
                                     'CHAT_BASE_URL': 'http://127.0.0.1:11434'}):
            with patch('langchain_ollama.ChatOllama') as local:
                model_settings.build_chat_model()
        self.assertEqual(local.call_args.kwargs['model'], 'local-model')
        self.assertEqual(local.call_args.kwargs['base_url'], 'http://127.0.0.1:11434')

    def test_embedding_inventory_uses_embedding_endpoint(self):
        response = io.BytesIO(b'{"models": [{"name": "qwen3-embedding:0.6b"}]}')
        with patch('support.rag.urllib.request.urlopen', return_value=response) as request:
            self.assertEqual(rag.installed_models(), ['qwen3-embedding:0.6b'])
        request.assert_called_once_with('http://127.0.0.1:11434/api/tags', timeout=4)

    def test_missing_api_settings_fail_before_model_construction(self):
        with patch.dict(os.environ, {'CHAT_BASE_URL': '', 'CHAT_API_KEY': ''}):
            with self.assertRaisesRegex(ValueError, 'endpoint'):
                model_settings.build_chat_model()
            result = model_settings.probe('chat')
        self.assertFalse(result['ok'])
        self.assertIn('endpoint', result['detail'].lower())

        with patch.dict(os.environ, {'CHAT_API_KEY': ''}):
            with self.assertRaisesRegex(ValueError, 'API key'):
                model_settings.build_chat_model()

    def test_invalid_configuration_source_is_explicit(self):
        with patch.dict(os.environ, {'MODEL_CONFIG_SOURCE': 'unknown'}):
            with self.assertRaisesRegex(ValueError, 'MODEL_CONFIG_SOURCE'):
                model_settings.get()
        with patch.dict(os.environ, {'EMBEDDING_MODEL': ''}):
            with self.assertRaisesRegex(ValueError, 'EMBEDDING_MODEL'):
                model_settings.get()

    def test_chat_health_requires_nonempty_answer_and_sends_no_tools(self):
        responses = [({'data': [{'id': 'deepseek-flash'}]}, 1.0),
                     ({'choices': [{'message': {'content': ''}}]}, 2.0)]
        with patch.object(model_settings, '_request', side_effect=responses) as request:
            result = model_settings.probe('chat')
        self.assertFalse(result['ok'])
        self.assertIn('no answer', result['detail'].lower())
        payload = request.call_args_list[-1].args[2]
        self.assertNotIn('tools', payload)
        self.assertNotIn('tool_choice', payload)
        self.assertNotIn('test-only-key', str(result))

        responses[-1] = ({'choices': [{'message': {'content': 'pong'}}]}, 2.0)
        with patch.object(model_settings, '_request', side_effect=responses):
            self.assertTrue(model_settings.probe('chat')['ok'])

    def test_legacy_sqlite_settings_remain_supported(self):
        with patch.dict(os.environ, {'MODEL_CONFIG_SOURCE': 'sqlite'}):
            with patch.object(model_settings, '_read', return_value={'chat_model': 'saved-model'}):
                values = model_settings.get()
        self.assertEqual(values['chat_provider'], 'ollama')
        self.assertEqual(values['chat_model'], 'saved-model')


if __name__ == '__main__':
    unittest.main()
