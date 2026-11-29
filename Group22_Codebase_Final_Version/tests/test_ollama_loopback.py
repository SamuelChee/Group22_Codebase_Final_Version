import io
import json
import os
import unittest
from unittest.mock import patch

from scripts import ingest_synthetic_corpus as corpus
from support import dense_v1, diagnostics, model_settings, rag, store

IPV4_ENDPOINT = 'http://127.0.0.1:11434'


class OllamaLoopbackTests(unittest.TestCase):
    def test_project_ollama_defaults_use_ipv4(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(model_settings._ollama_base(), IPV4_ENDPOINT)
        self.assertEqual(dense_v1.ENDPOINT, IPV4_ENDPOINT)
        self.assertEqual(corpus.EMBEDDING_ENDPOINT, IPV4_ENDPOINT)

    def test_explicit_custom_ollama_endpoint_is_preserved(self):
        custom = 'https://ollama.example.invalid:9999'
        with patch.dict(os.environ, {'OLLAMA_BASE_URL': custom}, clear=True):
            self.assertEqual(model_settings._ollama_base(), custom)

    def test_example_config_uses_ipv4_for_local_ollama(self):
        example = (store.ROOT / '.env.example').read_text(encoding='utf-8')
        self.assertIn('OLLAMA_BASE_URL=' + IPV4_ENDPOINT, example)
        self.assertIn('EMBEDDING_BASE_URL=' + IPV4_ENDPOINT, example)
        self.assertNotIn('http://localhost:11434', example)

    def test_dense_digest_check_uses_ipv4(self):
        response = io.BytesIO(json.dumps({
            'models': [{'name': dense_v1.MODEL, 'digest': dense_v1.MODEL_DIGEST}],
        }).encode('utf-8'))
        with patch.object(dense_v1.urllib.request, 'urlopen', return_value=response) as request:
            dense_v1._verify_embedding_digest()
        request.assert_called_once_with(IPV4_ENDPOINT + '/api/tags', timeout=10)

    def test_corpus_digest_check_uses_ipv4(self):
        response = io.BytesIO(json.dumps({
            'models': [{'name': corpus.EMBEDDING_MODEL, 'digest': corpus.EMBEDDING_DIGEST}],
        }).encode('utf-8'))
        with patch.object(corpus.urllib.request, 'urlopen', return_value=response) as request:
            corpus._verify_embedding_model()
        self.assertEqual(request.call_args.args[0].full_url, IPV4_ENDPOINT + '/api/tags')

    def test_embedding_inventory_default_uses_ipv4(self):
        response = io.BytesIO(b'{"models": [{"name": "synthetic-model"}]}')
        with patch.object(model_settings, 'embedding', return_value={'base_url': ''}):
            with patch.object(rag.urllib.request, 'urlopen', return_value=response) as request:
                self.assertEqual(rag.installed_models(), ['synthetic-model'])
        request.assert_called_once_with(IPV4_ENDPOINT + '/api/tags', timeout=4)

    def test_chat_inventory_default_uses_ipv4(self):
        response = io.BytesIO(b'{"models": [{"name": "synthetic-model"}]}')
        with patch.object(model_settings, 'chat', return_value={'base_url': ''}):
            with patch.object(diagnostics, 'urlopen', return_value=response) as request:
                self.assertEqual(diagnostics.model_inventory(), [{'name': 'synthetic-model'}])
        request.assert_called_once_with(IPV4_ENDPOINT + '/api/tags', timeout=4)


if __name__ == '__main__':
    unittest.main()
