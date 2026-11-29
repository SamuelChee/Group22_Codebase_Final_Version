from copy import deepcopy
import hashlib
import io
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import verify_saved_evidence as verification


class SavedEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = verification.verify(verification.ROOT)

    def test_primary_and_later_comparison_counts(self):
        self.assertEqual(self.result['replies'], 336)
        self.assertEqual(self.result['main_agreement'], 260)
        self.assertEqual(self.result['bm25_agreement'], 44)
        self.assertEqual(self.result['coverage'], {'dense': 11, 'hybrid': 14, 'bm25': 16})
        cells = {(row['profile'], row['search']): row for row in self.result['cells']}
        self.assertEqual(len(cells), 14)
        self.assertEqual(cells[('deepseek-inline', 'hybrid')]['usable'], 21)
        self.assertEqual(cells[('deepseek-inline', 'bm25')]['usable'], 17)
        self.assertEqual(cells[('deepseek-sources_only', 'bm25')]['usable'], 22)
        self.assertEqual(cells[('gemma-sources_only', 'hybrid')]['usable'], 6)
        self.assertNotIn(('gemma-inline', 'bm25'), cells)

    def test_coverage_needs_each_group_and_its_actual_anchor(self):
        groups = [['a', 'alternative-a'], ['b']]
        requirements = [{'contains': 'fact A'}, {'contains': 'fact B'}]
        self.assertFalse(verification.evidence_covered(
            [{'chunk_id': 'a', 'text': 'fact A'}], groups, requirements))
        self.assertFalse(verification.evidence_covered(
            [{'chunk_id': 'a', 'text': 'fact A'}, {'chunk_id': 'b', 'text': 'cut text'}],
            groups, requirements))
        self.assertTrue(verification.evidence_covered(
            [{'chunk_id': 'alternative-a', 'text': 'fact A'}, {'chunk_id': 'b', 'text': 'fact B'}],
            groups, requirements))
        with self.assertRaisesRegex(ValueError, 'do not align'):
            verification.evidence_covered([], groups, requirements[:1])

    def test_archived_validator_is_loaded_without_application_imports(self):
        before = set(sys.modules)
        path = (verification.ROOT / 'artifacts' / 't12-v3-live-001' /
                'source' / 'support' / 'answer_contract.py')
        contract = verification.archived_validator(path, '_saved_evidence_test')
        bundle = contract.EvidenceBundle('v', 'hash', ())
        with self.assertRaises(contract.AnswerValidationError) as raised:
            contract.validate('{"status":"answer","answer":"Text"}', bundle)
        self.assertEqual(raised.exception.code, 'invalid_fields')
        self.assertFalse(any(name == 'support' or name.startswith('support.')
                             for name in set(sys.modules) - before))

    def test_checker_reads_neither_credentials_nor_operational_database_and_does_not_write(self):
        original_open = io.open
        root = verification.ROOT

        def guarded_open(file, mode='r', *args, **kwargs):
            if isinstance(file, (str, Path)):
                path = Path(file)
                self.assertNotEqual(path.name, '.env')
                self.assertNotIn(path.suffix, ('.db', '.sqlite3'))
                self.assertFalse(any(flag in mode for flag in 'wax+'), str(path))
            return original_open(file, mode, *args, **kwargs)

        watched = root / 'artifacts' / 't12-v3-live-001' / 'deepseek-inline' / 'attempts.jsonl'
        before = hashlib.sha256(watched.read_bytes()).hexdigest()
        with patch('io.open', side_effect=guarded_open), \
                patch.object(socket.socket, 'connect', side_effect=AssertionError('Network forbidden')):
            result = verification.verify(root)
        self.assertEqual(result['replies'], 336)
        self.assertEqual(hashlib.sha256(watched.read_bytes()).hexdigest(), before)

    def test_changed_hash_and_outside_path_fail_explicitly(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'sample.json'
            path.write_text('{}', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'SHA256 mismatch'):
                verification.verify_hash(path, '0' * 64)
            with self.assertRaisesRegex(ValueError, 'outside project'):
                verification.checked_path(root, '..\\outside.json')

    def test_missing_grade_is_not_counted_as_a_success(self):
        original_read = verification.read_json

        def changed_read(path):
            value = original_read(path)
            if path.name == 'independent-semantic-assessment.json':
                value = deepcopy(value)
                value['questions'].pop()
            return value

        with patch.object(verification, 'read_json', side_effect=changed_read):
            with self.assertRaisesRegex(ValueError, 'do not cover'):
                verification.verify(verification.ROOT)

    def test_cli_runs_without_site_packages_and_reports_missing_inputs(self):
        with tempfile.TemporaryDirectory() as directory:
            completed = subprocess.run(
                [sys.executable, '-S', '-B', str(Path(verification.__file__)), '--root', directory],
                capture_output=True, text=True, timeout=30)
        self.assertEqual(completed.returncode, 1)
        self.assertIn('Verification failed:', completed.stderr)
        self.assertNotIn('Traceback', completed.stderr)


if __name__ == '__main__':
    unittest.main()
