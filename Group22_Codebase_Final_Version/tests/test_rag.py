import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from support import rag, store, vision
from support.citations import references
from support.retrieval import search


class _Upload:
    def __init__(self, name, mime, data):
        self.name, self.type, self._data = name, mime, data

    def getvalue(self):
        return self._data


class RagSettingsAndRetrievalTests(unittest.TestCase):
    def setUp(self):
        root = store.ROOT / 'artifacts' / 'test-runs'
        root.mkdir(parents=True, exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=root)
        self.env = patch.dict(os.environ, {'SUPPORT_DB': str(Path(self.temp.name) / 'rag.db'),
                                           'RETRIEVAL_BACKEND': 'lexical', 'LANGSMITH_TRACING': 'false'})
        self.env.start()
        store.initialize()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def test_chunking_is_deterministic_and_bounded(self):
        text = ('Contoso runbook paragraph. ' * 30).strip() + '\n\n' + ('Second section detail. ' * 30).strip()
        first = rag.split_text(text, 400, 80)
        self.assertEqual(first, rag.split_text(text, 400, 80))
        self.assertGreater(len(first), 1)
        self.assertTrue(all(chunk.strip() for chunk in first))
        self.assertTrue(all(len(chunk) <= 480 for chunk in first))
        self.assertEqual(rag.split_text('', 400, 80), [])

    def test_settings_roundtrip_and_validation(self):
        saved = rag.save_settings('chroma', 5, 700, 120, 'nomic-embed-text')
        self.assertEqual(saved['retrieval_mode'], 'chroma')
        self.assertEqual(saved['top_k'], 5)
        self.assertEqual(saved['chunk_size'], 700)
        self.assertTrue(saved['saved'])
        for arguments in [('chroma', 0, 700, 120, 'nomic-embed-text'),
                          ('chroma', 5, 300, 400, 'nomic-embed-text'),
                          ('unknown', 5, 700, 120, 'nomic-embed-text'),
                          ('lexical', 5, 700, 120, 'bad model; rm -rf')]:
            with self.assertRaises(ValueError):
                rag.save_settings(*arguments)
        rag.reset_settings()
        restored = rag.get_settings()
        self.assertEqual(restored['retrieval_mode'], 'lexical')
        self.assertFalse(restored['saved'])

    def test_sparse_top_n_scores_and_citation_links(self):
        results = search('VPN authentication error', backend='lexical', k=2)
        self.assertTrue(results)
        self.assertLessEqual(len(results), 2)
        self.assertEqual(results[0]['source'], 'vpn.md')
        self.assertEqual(results[0]['retrieval'], 'lexical')
        self.assertGreater(results[0]['score'], 0)
        self.assertTrue(results[0]['citation_url'].startswith('/knowledge?article='))
        self.assertIn('chunk_count', results[0])
        self.assertEqual(len(search('VPN', backend='lexical', k=1)), 1)
        self.assertEqual(search('zzzxxyyq', backend='lexical'), [])

    def test_hybrid_falls_back_to_sparse_without_embedding_model(self):
        unavailable = {'available': False, 'model': 'nomic-embed-text', 'installed': [], 'detail': 'not installed'}
        with patch('support.rag.embedding_status', return_value=unavailable):
            results = search('printer queue', backend='hybrid', k=2)
        self.assertTrue(results)
        self.assertTrue(all('fallback' in item for item in results))
        self.assertEqual(results[0]['retrieval'], 'lexical')

    def test_references_deduplicate_and_use_citation_url(self):
        results = search('VPN', backend='lexical', k=3)
        refs = references(results + results)
        self.assertEqual(len(refs), len({item['source'] for item in results}))
        self.assertTrue(all(ref['href'].startswith('/knowledge?article=') for ref in refs))
        self.assertTrue(all(ref['title'] for ref in refs))
        self.assertEqual(references([]), [])
        cited = references(results, answer='According to the vpn.md runbook, reconnect once.')
        self.assertEqual([ref['source'] for ref in cited], ['vpn.md'])
        by_title = references(results, answer='The \u201cConnect to the Contoso VPN\u201d article covers this.')
        self.assertEqual([ref['source'] for ref in by_title], ['vpn.md'])
        self.assertEqual(len(references(results, answer='No document is named here.')), len(refs))

    def test_image_payload_accepts_screenshots_and_rejects_bad_files(self):
        good, errors = vision.image_payload([_Upload('error.png', 'image/png', b'\x89PNG\r\n\x1a\n')])
        self.assertEqual(errors, [])
        self.assertEqual(len(good), 1)
        self.assertTrue(good[0]['data_url'].startswith('data:image/png;base64,'))
        self.assertEqual(vision.model_images(good), [good[0]['data_url']])
        _, errors = vision.image_payload([_Upload('notes.txt', 'text/plain', b'hello')])
        self.assertTrue(errors)
        _, errors = vision.image_payload([_Upload('big.jpg', 'image/jpeg', b'x' * 5_000_001)])
        self.assertTrue(errors)


if __name__ == '__main__':
    unittest.main()
