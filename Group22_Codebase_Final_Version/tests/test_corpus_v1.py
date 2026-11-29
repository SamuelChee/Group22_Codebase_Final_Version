import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import ingest_synthetic_corpus as corpus
from support import content, rag, retrieval, store

VERIFY_MODEL = corpus._verify_embedding_model


class SyntheticCorpusTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = store.ROOT / 'corpus' / 'v1' / 'documents'
        environment = patch.dict(os.environ, {
            'PYTHON_DOTENV_DISABLED': '1',
            'MODEL_CONFIG_SOURCE': 'sqlite',
            'OBSERVABILITY_PROVIDER': 'none',
            'LANGSMITH_TRACING': 'false',
        })
        environment.start()
        self.addCleanup(environment.stop)
        model = patch.object(corpus, '_verify_embedding_model')
        model.start()
        self.addCleanup(model.stop)
        tokens = patch.object(corpus, '_token_count', return_value=400)
        tokens.start()
        self.addCleanup(tokens.stop)

    def destinations(self, name):
        root = self.root / name
        return root / 'corpus.db', root / 'manifest.json', root / 'chunks.jsonl'

    def test_isolated_ingestion_matches_application_chunks_after_restart(self):
        database, manifest_path, chunks_path = self.destinations('first')
        manifest = corpus.ingest(self.source, database, manifest_path, chunks_path)
        self.assertEqual(manifest['document_count'], 30)
        self.assertEqual(manifest['chunk_count'], 30)
        self.assertEqual(manifest['indexes'], {'dense': 'not built', 'lexical': 'not built'})
        self.assertTrue(all(item['effective_date'] is None for item in manifest['documents']))
        self.assertTrue(all((self.source.parent / item['source_uri']).is_file()
                            for item in manifest['documents']))
        chunks = [json.loads(line) for line in chunks_path.read_text(encoding='utf-8').splitlines()]
        with patch.dict(os.environ, {'SUPPORT_DB': str(database), 'MODEL_CONFIG_SOURCE': 'sqlite'}):
            store.initialize()
            articles = content.list_articles()
            settings = rag.get_settings()
            actual = retrieval._chunks(articles, settings)
            self.assertEqual(len(content.list_articles(include_unpublished=True)), 35)
        self.assertEqual(len(articles), 30)
        self.assertEqual(settings['chunk_size'], 4000)
        self.assertEqual(settings['chunk_overlap'], 300)
        self.assertEqual(settings['embedding_model'], corpus.EMBEDDING_MODEL)
        self.assertEqual([(item['doc_id'], item['chunk_index'], item['text']) for item in actual],
                         [(item['doc_id'], item['chunk_index'], item['text']) for item in chunks])
        self.assertEqual(json.loads(manifest_path.read_text(encoding='utf-8'))['corpus_hash'],
                         manifest['corpus_hash'])

    def test_manifest_and_chunk_ids_are_reproducible(self):
        first = self.destinations('one')
        second = self.destinations('two')
        result1 = corpus.ingest(self.source, *first)
        result2 = corpus.ingest(self.source, *second)
        self.assertEqual(result1['corpus_hash'], result2['corpus_hash'])
        self.assertEqual(result1['documents'], result2['documents'])
        self.assertEqual(first[2].read_bytes(), second[2].read_bytes())

    def test_existing_destination_and_default_database_are_never_overwritten(self):
        database, manifest, chunks = self.destinations('existing')
        database.parent.mkdir(parents=True)
        database.write_bytes(b'preserve this file')
        with self.assertRaises(FileExistsError):
            corpus.ingest(self.source, database, manifest, chunks)
        self.assertEqual(database.read_bytes(), b'preserve this file')
        self.assertFalse(manifest.exists())
        with self.assertRaisesRegex(ValueError, 'default application database'):
            corpus.ingest(self.source, store.ROOT / 'data' / 'support.db', manifest, chunks)

    def test_invalid_token_count_fails_before_creating_destinations(self):
        database, manifest, chunks = self.destinations('invalid')
        with patch.object(corpus, '_token_count', return_value=349):
            with self.assertRaisesRegex(ValueError, 'outside 350'):
                corpus.ingest(self.source, database, manifest, chunks)
        self.assertFalse(database.exists())
        self.assertFalse(manifest.exists())
        self.assertFalse(chunks.exists())

    def test_symlinked_source_is_rejected(self):
        with patch.object(Path, 'is_symlink', return_value=True):
            with self.assertRaisesRegex(ValueError, 'non-symlink'):
                corpus.prepare(self.source)

    def test_embedding_digest_mismatch_is_explicit(self):
        with patch.object(corpus, '_verify_embedding_model', wraps=VERIFY_MODEL):
            with patch.object(corpus, '_json_request', return_value={
                'models': [{'name': corpus.EMBEDDING_MODEL, 'digest': 'wrong'}],
            }):
                with self.assertRaisesRegex(ValueError, 'digest'):
                    corpus.prepare(self.source)


if __name__ == '__main__':
    unittest.main()
