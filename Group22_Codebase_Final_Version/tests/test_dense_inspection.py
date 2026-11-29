import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import inspect_dense_v1


class DenseInspectionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.queries = self.root / 'queries.json'
        self.output = self.root / 'results.json'
        self.index = self.root / 'index'
        self.queries.write_text(json.dumps({
            'purpose': 'Synthetic development inspection.',
            'queries': [{'id': 'dev-1', 'query': 'First query'}, {'id': 'dev-2', 'query': 'Second query'}],
        }), encoding='utf-8')

    def inspect(self):
        return inspect_dense_v1.inspect(self.queries, self.output, self.root,
                                        self.root / 'database.db', self.index, top_k=3)

    def test_records_actual_results_and_index_state_without_gold_labels(self):
        def fake_search(query, **kwargs):
            self.index.mkdir(exist_ok=True)
            return [{'chunk_id': 'synthetic:0000', 'distance': 0.25, 'text': query}]

        with patch.object(inspect_dense_v1.dense_v1, 'search', side_effect=fake_search):
            evidence = self.inspect()
        self.assertEqual([item['index_state'] for item in evidence['queries']], ['created', 'reused'])
        self.assertEqual(evidence['queries'][0]['original_query'], 'First query')
        self.assertIsNone(evidence['queries'][0]['resolved_query'])
        self.assertGreaterEqual(evidence['queries'][0]['retrieval_duration_ms'], 0)
        self.assertEqual(evidence['queries'][1]['results'][0]['text'], 'Second query')
        self.assertEqual(json.loads(self.output.read_text(encoding='utf-8')), evidence)
        self.assertNotIn('gold_labels', evidence)

    def test_existing_output_is_not_overwritten(self):
        self.output.write_text('preserve', encoding='utf-8')
        with patch.object(inspect_dense_v1.dense_v1, 'search') as search:
            with self.assertRaises(FileExistsError):
                self.inspect()
        search.assert_not_called()
        self.assertEqual(self.output.read_text(encoding='utf-8'), 'preserve')

    def test_query_failure_does_not_write_success_evidence(self):
        with patch.object(inspect_dense_v1.dense_v1, 'search',
                          side_effect=[[{'chunk_id': 'synthetic:0000'}], RuntimeError('synthetic failure')]):
            with self.assertRaisesRegex(RuntimeError, 'synthetic failure'):
                self.inspect()
        self.assertFalse(self.output.exists())

    def test_duplicate_query_ids_are_rejected(self):
        self.queries.write_text(json.dumps({'queries': [
            {'id': 'duplicate', 'query': 'First'}, {'id': 'duplicate', 'query': 'Second'},
        ]}), encoding='utf-8')
        with patch.object(inspect_dense_v1.dense_v1, 'search') as search:
            with self.assertRaisesRegex(ValueError, 'unique'):
                self.inspect()
        search.assert_not_called()

    def test_empty_results_do_not_write_success_evidence(self):
        with patch.object(inspect_dense_v1.dense_v1, 'search', return_value=[]):
            with self.assertRaisesRegex(ValueError, 'no results'):
                self.inspect()
        self.assertFalse(self.output.exists())


if __name__ == '__main__':
    unittest.main()
