import hashlib
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import ingest_synthetic_corpus as corpus
from scripts import inspect_hybrid_v1
from support import bm25_v1, dense_v1, hybrid_v1, retrieval, store


class FakeEmbeddings:
    @staticmethod
    def vector(text):
        digest = hashlib.sha256(text.encode('utf-8')).digest()
        return [float(value + 1) for value in digest[:8]]

    def embed_documents(self, texts):
        return [self.vector(text) for text in texts]

    def embed_query(self, text):
        return self.vector(text)


class HybridTokenizerTests(unittest.TestCase):
    def test_generic_identifier_tokenization_preserves_exact_and_component_forms(self):
        tokens = bm25_v1.tokenize(
            r'SYN-PRINT-02 0x0000011b C:\Synthetic\Logs\client.log --client-version=1.2.3 Windows 11')
        for expected in ('syn-print-02', 'syn', 'print', '02', '0x0000011b',
                         r'c:\synthetic\logs\client.log', 'client.log',
                         '--client-version=1.2.3', 'client-version', '1.2.3', 'windows', '11'):
            self.assertIn(expected, tokens)

    def test_rrf_formula_ranks_and_duplicate_guard(self):
        dense = [{'chunk_id': 'a'}, {'chunk_id': 'b'}, {'chunk_id': 'c'}]
        sparse = [{'chunk_id': 'b'}, {'chunk_id': 'd'}]
        ranked = retrieval._rank_fusion(dense, sparse, lambda item: item['chunk_id'])
        self.assertEqual([item['key'] for item in ranked], ['b', 'a', 'd', 'c'])
        self.assertAlmostEqual(ranked[0]['score'], 1 / 62 + 1 / 61)
        self.assertEqual(ranked[0]['dense_rank'], 2)
        self.assertEqual(ranked[0]['bm25_rank'], 1)
        self.assertIsNone(ranked[1]['bm25_rank'])
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            retrieval._rank_fusion([{'chunk_id': 'a'}, {'chunk_id': 'a'}], [], lambda item: item['chunk_id'])

    def test_legacy_fusion_keeps_existing_result_shape(self):
        dense = [{'source': 'a.md', 'chunk_index': 0}, {'source': 'b.md', 'chunk_index': 0}]
        sparse = [{'source': 'b.md', 'chunk_index': 0}]
        result = retrieval._fuse(dense, sparse, 2)
        self.assertEqual([item['source'] for item in result], ['b.md', 'a.md'])
        self.assertTrue(all(item['retrieval'] == 'hybrid' for item in result))
        self.assertEqual(result[0]['score'], round(1 / 62 + 1 / 61, 4))


class HybridV1Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.corpus_dir = self.root / 'corpus'
        self.source = self.corpus_dir / 'documents'
        shutil.copytree(store.ROOT / 'corpus' / 'v1' / 'documents', self.source)
        self.database = self.root / 'isolated.db'
        self.dense_index = self.root / 'dense-index'
        self.bm25_index = self.root / 'bm25-index'
        environment = patch.dict(os.environ, {
            'PYTHON_DOTENV_DISABLED': '1', 'MODEL_CONFIG_SOURCE': 'sqlite',
            'ANONYMIZED_TELEMETRY': 'False', 'OBSERVABILITY_PROVIDER': 'none',
            'LANGSMITH_TRACING': 'false',
        })
        environment.start()
        self.addCleanup(environment.stop)
        with patch.object(corpus, '_verify_embedding_model'), patch.object(corpus, '_token_count', return_value=400):
            corpus.ingest(self.source, self.database, self.corpus_dir / 'manifest.json',
                          self.corpus_dir / 'chunks.jsonl')
        factory = patch.object(dense_v1, 'LocalOllamaEmbeddings', return_value=FakeEmbeddings())
        factory.start()
        self.addCleanup(factory.stop)
        digest = patch.object(dense_v1, '_verify_embedding_digest')
        digest.start()
        self.addCleanup(digest.stop)

    def bm25(self, query, k=20):
        return bm25_v1.search(query, corpus_dir=self.corpus_dir, database=self.database,
                              index_dir=self.bm25_index, top_k=k)

    def hybrid(self, query, k=3):
        return hybrid_v1.search(query, corpus_dir=self.corpus_dir, database=self.database,
                                dense_index_dir=self.dense_index, bm25_index_dir=self.bm25_index,
                                top_k=k)

    def test_exact_synthetic_code_is_retrievable_without_special_cases(self):
        result = self.bm25('SYN-PRINT-02')
        self.assertTrue(result)
        self.assertEqual(result[0]['source'], 'printing_queue.md')
        self.assertEqual(result[0]['chunk_id'], result[0]['doc_id'] + ':0000')
        self.assertEqual(result[0]['bm25_rank'], 1)
        self.assertTrue((self.bm25_index / 'index.json').is_file())

    def test_hybrid_uses_shared_ids_twenty_candidates_and_exact_rrf(self):
        response = self.hybrid('VPN authentication prompt')
        self.assertEqual(response['candidate_limit'], 20)
        self.assertEqual(response['rrf_constant'], 60)
        self.assertEqual(len(response['dense']), 20)
        self.assertLessEqual(len(response['bm25']), 20)
        self.assertEqual(len(response['fused']), 3)
        self.assertEqual([item['fused_rank'] for item in response['fused']], [1, 2, 3])
        known = {item['chunk_id'] for item in json.loads(
            (self.corpus_dir / 'manifest.json').read_text(encoding='utf-8'))['chunks']}
        self.assertTrue(all(item['chunk_id'] in known for group in ('dense', 'bm25', 'fused')
                            for item in response[group]))
        for item in response['fused']:
            expected = sum(1 / (60 + rank) for rank in (item['dense_rank'], item['bm25_rank']) if rank is not None)
            self.assertAlmostEqual(item['rrf_score'], expected, places=12)

    def test_no_lexical_match_does_not_invent_a_bm25_rank(self):
        response = self.hybrid('zzzxxyyq')
        self.assertEqual(response['bm25'], [])
        self.assertTrue(all(item['bm25_rank'] is None for item in response['fused']))

    def test_corrupted_bm25_index_is_not_silently_rebuilt(self):
        self.bm25('synthetic query')
        path = self.bm25_index / 'index.json'
        path.write_text('{invalid', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'index'):
            self.bm25('synthetic query')
        self.assertEqual(path.read_text(encoding='utf-8'), '{invalid')

    def test_persistent_bm25_reuses_identical_statistics_and_ranking(self):
        first = self.bm25('SYN-PRINT-02')
        saved = (self.bm25_index / 'index.json').read_bytes()
        self.assertEqual(self.bm25('SYN-PRINT-02'), first)
        self.assertEqual((self.bm25_index / 'index.json').read_bytes(), saved)

    def test_changed_bm25_statistics_are_rejected_without_overwrite(self):
        self.bm25('VPN')
        path = self.bm25_index / 'index.json'
        saved = json.loads(path.read_text(encoding='utf-8'))
        saved['core']['average_length'] += 1
        path.write_text(json.dumps(saved), encoding='utf-8')
        modified = path.read_bytes()
        with self.assertRaisesRegex(ValueError, 'snapshot'):
            self.bm25('VPN')
        self.assertEqual(path.read_bytes(), modified)

    def test_inspection_runner_records_rankings_and_refuses_overwrite(self):
        queries = self.root / 'queries.json'
        queries.write_text(json.dumps({'purpose': 'Synthetic development only',
                                      'queries': [{'id': 'dev-1', 'query': 'VPN'}]}), encoding='utf-8')
        output = self.root / 'inspection.json'
        evidence = inspect_hybrid_v1.inspect(queries, output, self.corpus_dir, self.database,
                                             self.dense_index, self.bm25_index)
        self.assertEqual(json.loads(output.read_text(encoding='utf-8')), evidence)
        self.assertEqual(len(evidence['queries'][0]['fused']), 3)
        self.assertEqual(evidence['queries'][0]['index_state'], {'dense': 'created', 'bm25': 'created'})
        before = output.read_bytes()
        with self.assertRaises(FileExistsError):
            inspect_hybrid_v1.inspect(queries, output, self.corpus_dir, self.database,
                                      self.dense_index, self.bm25_index)
        self.assertEqual(output.read_bytes(), before)

    def test_inspection_runner_rejects_invalid_inputs_before_indexing(self):
        queries = self.root / 'queries.json'
        for payload in ([], {'queries': []}, {'queries': [None]},
                        {'queries': [{'id': 'same', 'query': 'VPN'}, {'id': 'same', 'query': 'email'}]}):
            with self.subTest(payload=payload):
                queries.write_text(json.dumps(payload), encoding='utf-8')
                with self.assertRaises(ValueError):
                    inspect_hybrid_v1.inspect(queries, self.root / 'unused.json', self.corpus_dir,
                                              self.database, self.dense_index, self.bm25_index)
                self.assertFalse(self.dense_index.exists())
                self.assertFalse(self.bm25_index.exists())

    def test_unowned_bm25_directory_is_not_modified(self):
        self.bm25_index.mkdir()
        sentinel = self.bm25_index / 'existing.txt'
        sentinel.write_text('preserve', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'index'):
            self.bm25('synthetic query')
        self.assertEqual(sentinel.read_text(encoding='utf-8'), 'preserve')

    def test_mixed_dense_snapshot_is_rejected(self):
        fake = [{'chunk_id': 'not-in-snapshot', 'corpus_hash': 'wrong'}]
        with patch.object(dense_v1, 'search', return_value=fake):
            with self.assertRaisesRegex(ValueError, 'snapshot'):
                self.hybrid('synthetic query')

    def test_wrong_candidate_version_is_rejected_even_with_matching_content(self):
        snapshot = dense_v1._load_snapshot(self.corpus_dir, self.database)
        item = dict(next(iter(snapshot['chunks'].values())))
        item.update({'dense_rank': 1, 'corpus_hash': snapshot['corpus_hash'], 'corpus_version': 'wrong'})
        with self.assertRaisesRegex(ValueError, 'snapshot'):
            hybrid_v1._validate_candidates([item], snapshot, 'dense_rank')

    def test_inspection_failure_does_not_write_success_evidence(self):
        queries = self.root / 'queries.json'
        queries.write_text(json.dumps({'queries': [{'id': 'dev-1', 'query': 'VPN'}]}), encoding='utf-8')
        output = self.root / 'failed.json'
        with patch.object(hybrid_v1, 'search', side_effect=RuntimeError('synthetic failure')):
            with self.assertRaisesRegex(RuntimeError, 'synthetic failure'):
                inspect_hybrid_v1.inspect(queries, output, self.corpus_dir, self.database,
                                          self.dense_index, self.bm25_index)
        self.assertFalse(output.exists())

    def test_invalid_queries_and_shared_destinations_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'query'):
            self.hybrid(' ')
        with self.assertRaisesRegex(ValueError, 'shared'):
            bm25_v1.search('synthetic', corpus_dir=self.corpus_dir, database=self.database,
                           index_dir=store.ROOT / 'data' / 'chroma', top_k=3)


if __name__ == '__main__':
    unittest.main()
