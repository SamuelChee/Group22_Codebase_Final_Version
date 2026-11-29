import copy
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from pydantic import ValidationError

from support import store, ticket_core as core


def fixture():
    return {'action_id': 'fictional-action-001', 'title': 'Fictional printer issue',
            'description': 'My own fictional test job is paused.', 'platform': None,
            'corpus_version': 'fictional-v1',
            'evidence_refs': [{'corpus_version': 'fictional-v1', 'doc_id': 'fictional-doc',
                               'chunk_id': 'fictional-doc:0000'}]}


class TicketCoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        env = patch.dict(os.environ, {'SUPPORT_DB': str(Path(self.temp.name) / 'core.sqlite3'),
                                     'PYTHON_DOTENV_DISABLED': '1'})
        env.start()
        self.addCleanup(env.stop)
        store.initialize()
        self.payload = core.TicketPayload.model_validate(fixture())

    def count(self):
        with store.connection() as db:
            return db.execute('SELECT COUNT(*) FROM mcp_tickets').fetchone()[0]

    def test_exact_authorization_and_independent_durable_readback(self):
        result = core.create_ticket('emp-alex', self.payload, core.approval_digest('emp-alex', self.payload))
        self.assertEqual(set(result), {'ticket_id', 'status', 'created_at', 'action_id', 'replayed'})
        self.assertFalse(result['replayed'])
        self.assertEqual(result['status'], 'open')
        with store.connection() as db:
            row = db.execute('SELECT * FROM mcp_tickets').fetchone()
            self.assertEqual(json.loads(row['payload_json']), fixture())
            self.assertEqual(row['payload_hash'], hashlib.sha256(row['payload_json'].encode()).hexdigest())
        self.assertEqual(store.list_tickets(), [])

    def test_no_approval_no_write_and_no_legacy_capability_reuse(self):
        for token in (None, '', 'not-a-token', '0' * 64):
            with self.subTest(token=token), self.assertRaises(PermissionError):
                core.create_ticket('emp-alex', self.payload, token)
        self.assertEqual(self.count(), 0)

    def test_approval_is_bound_to_all_payload_fields_and_employee(self):
        approval = core.approval_digest('emp-alex', self.payload)
        edits = {'action_id': 'different-action', 'title': 'Different title',
                 'description': 'Different details', 'platform': 'Different platform',
                 'evidence_refs': [], 'corpus_version': 'different-version'}
        for field, value in edits.items():
            changed = copy.deepcopy(fixture())
            changed[field] = value
            if field == 'corpus_version':
                changed['evidence_refs'][0]['corpus_version'] = value
            with self.subTest(field=field), self.assertRaises(PermissionError):
                core.create_ticket('emp-alex', core.TicketPayload.model_validate(changed), approval)
        with self.assertRaises(PermissionError):
            core.create_ticket('emp-jamie', self.payload, approval)
        self.assertEqual(self.count(), 0)

    def test_atomic_same_action_replay_and_conflicting_reapproval(self):
        approval = core.approval_digest('emp-alex', self.payload)
        first = core.create_ticket('emp-alex', self.payload, approval)
        store.initialize()
        replay = core.create_ticket('emp-alex', self.payload, approval)
        self.assertEqual(replay, dict(first, replayed=True))
        changed = core.TicketPayload.model_validate(dict(fixture(), title='Changed after creation'))
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            core.create_ticket('emp-alex', changed, core.approval_digest('emp-alex', changed))
        with self.assertRaisesRegex(ValueError, 'conflicts'):
            core.create_ticket('emp-jamie', self.payload, core.approval_digest('emp-jamie', self.payload))
        self.assertEqual(self.count(), 1)

    def test_unknown_platform_and_absent_evidence_are_explicit_not_inferred(self):
        values = dict(fixture(), platform=None, evidence_refs=[], corpus_version=None)
        payload = core.TicketPayload.model_validate(values)
        core.create_ticket('emp-alex', payload, core.approval_digest('emp-alex', payload))
        with store.connection() as db:
            self.assertEqual(json.loads(db.execute('SELECT payload_json FROM mcp_tickets').fetchone()[0]), values)

    def test_invalid_or_transient_evidence_and_unknown_fields_are_rejected(self):
        invalid = []
        for field in ('action_id', 'title', 'description', 'platform', 'corpus_version'):
            invalid.append(dict(fixture(), **{field: ' '}))
        invalid += [dict(fixture(), title='x' * 151), dict(fixture(), description='x' * 6001),
                    dict(fixture(), surprise='extra'), dict(fixture(), corpus_version='wrong'),
                    dict(fixture(), title=123), dict(fixture(), platform=False),
                    dict(fixture(), evidence_refs=fixture()['evidence_refs'] * 2)]
        for field in ('doc_id', 'chunk_id'):
            changed = fixture()
            changed['evidence_refs'][0][field] = '[E1]'
            invalid.append(changed)
        for values in invalid:
            with self.subTest(values=values), self.assertRaises(ValidationError):
                core.TicketPayload.model_validate(values)
        self.assertEqual(self.count(), 0)

    def test_legacy_client_scrubs_both_approval_capabilities(self):
        from support.assistant import client_for
        with patch.dict(os.environ, {'SUPPORT_APPROVED_TICKET': 'inherited', 'SUPPORT_APPROVED_DRAFT': 'inherited'}):
            client = client_for('emp-alex')
            self.assertNotIn('SUPPORT_APPROVED_TICKET', client.transport.env)
            self.assertNotIn('SUPPORT_APPROVED_DRAFT', client.transport.env)


class MCPTransportTests(unittest.TestCase):
    def test_real_discovery_invocation_readback_and_shutdown(self):
        from scripts.smoke_mcp_transport import run_proof
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            report = run_proof(root / 'proof', root / 'report.json')
            self.assertEqual(report['state'], 'passed')
            self.assertEqual(len(report['persisted_rows']), 1)
            self.assertEqual(len(report['processes']), 3)
            self.assertTrue(all(p['exited'] and not p['forced_shutdown'] and p['returncode'] == 0
                                for p in report['processes']))
            self.assertTrue(report['unapproved_result']['isError'])
            self.assertEqual(json.loads((root / 'report.json').read_text()), report)
            with self.assertRaises(FileExistsError):
                run_proof(root / 'proof', root / 'report.json')
