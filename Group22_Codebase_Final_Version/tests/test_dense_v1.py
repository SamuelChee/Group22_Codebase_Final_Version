import hashlib
import io
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

import chromadb
from chromadb.config import Settings

from scripts import ingest_synthetic_corpus as corpus
from support import dense_v1, store

REAL_ENCODER = dense_v1.LocalOllamaEmbeddings


class FakeEmbeddings:
    def __init__(self):
        self.document_calls = 0
        self.query_calls = 0

    @staticmethod
    def vector(text):
        digest = hashlib.sha256(text.encode('utf-8')).digest()
        return [float(value + 1) for value in digest[:8]]

    def embed_documents(self, texts):
        self.document_calls += 1
        return [self.vector(text) for text in texts]

    def embed_query(self, text):
        self.query_calls += 1
        return self.vector(text)


class DenseV1Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.corpus_dir = self.root / 'corpus'
        self.source = self.corpus_dir / 'documents'
        shutil.copytree(store.ROOT / 'corpus' / 'v1' / 'documents', self.source)
        self.database = self.root / 'isolated.db'
        self.index = self.root / 'dense-index'
        self.manifest = self.corpus_dir / 'manifest.json'
        self.chunks = self.corpus_dir / 'chunks.jsonl'
        environment = patch.dict(os.environ, {
            'PYTHON_DOTENV_DISABLED': '1',
            'MODEL_CONFIG_SOURCE': 'sqlite',
            'ANONYMIZED_TELEMETRY': 'False',
            'OBSERVABILITY_PROVIDER': 'none',
            'LANGSMITH_TRACING': 'false',
        })
        environment.start()
        self.addCleanup(environment.stop)
        with patch.object(corpus, '_verify_embedding_model'), patch.object(corpus, '_token_count', return_value=400):
            corpus.ingest(self.source, self.database, self.manifest, self.chunks)
        self.fake = FakeEmbeddings()
        factory = patch.object(dense_v1, 'LocalOllamaEmbeddings', return_value=self.fake)
        factory.start()
        self.addCleanup(factory.stop)
        digest = patch.object(dense_v1, '_verify_embedding_digest')
        digest.start()
        self.addCleanup(digest.stop)

    def search(self, query, k=3):
        return dense_v1.search(query, corpus_dir=self.corpus_dir,
                               database=self.database, index_dir=self.index, top_k=k)

    def test_build_reopen_and_return_stable_source_ids(self):
        chunks = [json.loads(line) for line in self.chunks.read_text(encoding='utf-8').splitlines()]
        query = chunks[0]['text']
        first = self.search(query)
        self.assertEqual(len(first), 3)
        self.assertEqual(first[0]['chunk_id'], chunks[0]['chunk_id'])
        self.assertEqual(first[0]['doc_id'], chunks[0]['doc_id'])
        self.assertEqual(first[0]['source'], chunks[0]['source'])
        self.assertEqual(first[0]['text'], chunks[0]['text'])
        self.assertEqual(first[0]['metric'], 'squared_l2')
        self.assertAlmostEqual(first[0]['distance'], 0.0, places=5)
        calls = self.fake.document_calls
        second = self.search(query)
        self.assertEqual(second[0]['chunk_id'], chunks[0]['chunk_id'])
        self.assertEqual(self.fake.document_calls, calls)
        self.assertEqual(self.fake.query_calls, 2)

    def test_changed_database_rejected_before_index_creation(self):
        with closing(sqlite3.connect(self.database)) as db:
            doc_id = db.execute('SELECT id FROM knowledge WHERE published=1 LIMIT 1').fetchone()[0]
            db.execute('UPDATE knowledge SET body=? WHERE id=?', ('changed source', doc_id))
            db.commit()
        with self.assertRaisesRegex(ValueError, 'database'):
            self.search('synthetic test')
        self.assertFalse(self.index.exists())

    def test_changed_source_rejected_before_index_creation(self):
        document = next(self.source.glob('*.md'))
        document.write_text('changed source', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'source'):
            self.search('synthetic test')
        self.assertFalse(self.index.exists())

    def test_model_digest_failure_does_not_create_index(self):
        with patch.object(dense_v1, '_verify_embedding_digest', side_effect=ValueError('digest mismatch')):
            with self.assertRaisesRegex(ValueError, 'digest'):
                self.search('synthetic test')
        self.assertFalse(self.index.exists())

    def test_unowned_existing_index_directory_is_not_modified(self):
        self.index.mkdir()
        sentinel = self.index / 'existing.txt'
        sentinel.write_text('preserve', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'index'):
            self.search('synthetic test')
        self.assertEqual(sentinel.read_text(encoding='utf-8'), 'preserve')

    def test_default_database_and_shared_index_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'default'):
            dense_v1.search('synthetic', corpus_dir=self.corpus_dir,
                            database=store.ROOT / 'data' / 'support.db', index_dir=self.index)
        with self.assertRaisesRegex(ValueError, 'shared'):
            dense_v1.search('synthetic', corpus_dir=self.corpus_dir,
                            database=self.database, index_dir=store.ROOT / 'data' / 'chroma')
        with self.assertRaisesRegex(ValueError, 'shared'):
            dense_v1.search('synthetic', corpus_dir=self.corpus_dir,
                            database=self.database, index_dir=store.ROOT / 'data')

    def test_invalid_embedding_is_rejected_before_index_creation(self):
        with patch.object(self.fake, 'embed_documents', return_value=[[0.0] * 8] * 4):
            with self.assertRaisesRegex(ValueError, 'embedding'):
                self.search('synthetic test')
        self.assertFalse(self.index.exists())

    def test_local_encoder_disables_truncation_for_queries_and_documents(self):
        responses = [
            io.BytesIO(json.dumps({'model': dense_v1.MODEL, 'embeddings': [[1.0, 2.0]]}).encode('utf-8')),
            io.BytesIO(json.dumps({'model': dense_v1.MODEL, 'embeddings': [[1.0, 2.0], [3.0, 4.0]]}).encode('utf-8')),
        ]
        with patch.object(dense_v1.urllib.request, 'urlopen', side_effect=responses) as request:
            model = REAL_ENCODER(dense_v1.MODEL, dense_v1.ENDPOINT)
            self.assertEqual(model.embed_query('synthetic input'), [1.0, 2.0])
            self.assertEqual(model.embed_documents(['first', 'second']), [[1.0, 2.0], [3.0, 4.0]])
        payloads = [json.loads(call.args[0].data) for call in request.call_args_list]
        self.assertEqual(payloads[0]['input'], ['synthetic input'])
        self.assertEqual(payloads[1]['input'], ['first', 'second'])
        self.assertTrue(all(payload['truncate'] is False for payload in payloads))

    def test_partial_index_is_rejected_instead_of_silently_reused(self):
        first = self.search('synthetic test')
        marker = json.loads((self.index / dense_v1.MARKER).read_text(encoding='utf-8'))
        with chromadb.PersistentClient(
                path=str(self.index / 'chroma'),
                settings=Settings(anonymized_telemetry=False, chroma_otel_collection_endpoint='')) as client:
            client.get_collection(marker['collection']).delete(ids=[first[0]['chunk_id']])
        with self.assertRaisesRegex(ValueError, 'incomplete'):
            self.search('synthetic test')

    def test_collection_metric_mismatch_is_rejected(self):
        collection = Mock()
        collection.metadata = {'expected': 'metadata'}
        collection.configuration_json = {'hnsw': {'space': 'cosine'}}
        with self.assertRaisesRegex(ValueError, 'metric'):
            dense_v1._validate_collection(collection, {}, {'expected': 'metadata'})

    def test_source_change_during_embedding_prevents_index_creation(self):
        document = next(self.source.glob('*.md'))
        original = self.fake.embed_documents
        changed = False

        def mutate_after_embedding(texts):
            nonlocal changed
            vectors = original(texts)
            if not changed:
                document.write_text('source changed during embedding', encoding='utf-8')
                changed = True
            return vectors

        with patch.object(self.fake, 'embed_documents', side_effect=mutate_after_embedding):
            with self.assertRaisesRegex(ValueError, 'source'):
                self.search('synthetic test')
        self.assertFalse(self.index.exists())


if __name__ == '__main__':
    unittest.main()
