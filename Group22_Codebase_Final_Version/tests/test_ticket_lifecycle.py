import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import tempfile
from threading import Event
import unittest
from unittest.mock import AsyncMock, patch

from streamlit.testing.v1 import AppTest

from scripts.check_ticket_lifecycle import run_proof
from support import store, ticket_core as core, ticket_workflow as workflow
from tests import test_revised_drafting as fixtures


class LifecycleTests(unittest.TestCase):
    setUp = fixtures.WorkflowTests.setUp
    assert_no_tickets = fixtures.WorkflowTests.assert_no_tickets

    def review(self):
        workflow.save_review('emp-alex', self.draft_id, fixtures.fields())
        draft = workflow.get('emp-alex', self.draft_id)
        return core.canonical_payload(core.TicketPayload.model_validate(draft['review']))

    def test_review_hash_is_persisted_and_edit_clears_it(self):
        snapshot = self.review()
        draft = workflow.get('emp-alex', self.draft_id)
        self.assertEqual(draft['review_hash'], hashlib.sha256(snapshot.encode()).hexdigest())
        workflow.transition('emp-alex', self.draft_id, 'DRAFT')
        edited = workflow.get('emp-alex', self.draft_id)
        self.assertIsNone(edited['review'])
        self.assertIsNone(edited['review_hash'])

    def test_tampered_saved_hash_blocks_submission(self):
        snapshot = self.review()
        with store.connection() as db:
            db.execute('UPDATE mcp_drafts SET review_hash=? WHERE id=?', ('0' * 64, self.draft_id))
        with patch.object(workflow, '_submit') as submit, self.assertRaisesRegex(ValueError, 'hash'):
            workflow.confirm('emp-alex', self.draft_id, snapshot)
        submit.assert_not_called()
        self.assert_no_tickets()

    def test_interrupted_submission_requires_explicit_same_snapshot_recovery(self):
        snapshot = self.review()
        with store.connection() as db:
            db.execute("UPDATE mcp_drafts SET state='SUBMITTING' WHERE id=?", (self.draft_id,))
        with self.assertRaises(ValueError):
            workflow.confirm('emp-alex', self.draft_id, snapshot)
        with patch.object(workflow, '_submit', AsyncMock(side_effect=TimeoutError('fictional'))) as submit:
            with self.assertRaises(TimeoutError):
                workflow.recover_submission('emp-alex', self.draft_id, snapshot)
        submit.assert_awaited_once()
        self.assertEqual(workflow.get('emp-alex', self.draft_id)['state'], 'RETRYABLE')
        self.assertEqual(self.review_snapshot(), snapshot)

    def review_snapshot(self):
        return core.canonical_payload(core.TicketPayload.model_validate(
            workflow.get('emp-alex', self.draft_id)['review']))

    def test_existing_t10_review_migration_preserves_exact_snapshot_not_approval(self):
        snapshot = self.review()
        with store.connection() as db:
            db.execute('ALTER TABLE mcp_drafts DROP COLUMN review_hash')
        store.initialize()
        migrated = workflow.get('emp-alex', self.draft_id)
        self.assertEqual(self.review_snapshot(), snapshot)
        self.assertEqual(migrated['review_hash'], hashlib.sha256(snapshot.encode()).hexdigest())
        self.assertEqual(migrated['state'], 'REVIEW_READY')
        self.assert_no_tickets()

    def test_recovery_ui_is_readonly_explicit_and_never_automatically_retries(self):
        snapshot = self.review()
        with store.connection() as db:
            db.execute("UPDATE mcp_drafts SET state='SUBMITTING' WHERE id=?", (self.draft_id,))
        with patch.object(workflow, '_submit', AsyncMock(side_effect=TimeoutError('fictional'))) as submit:
            app = AppTest.from_string(
                "from support import revised_ticket_ui\nrevised_ticket_ui.render_drafts('emp-alex')").run()
            self.assertFalse(app.exception)
            submit.assert_not_called()
            self.assertEqual(len(app.text_input), 0)
            self.assertFalse(any(item.label in ('Edit draft', 'Cancel request') for item in app.button))
            next(item for item in app.button if item.label == 'Retry submission').click().run()
            submit.assert_awaited_once()
            self.assertTrue(any('Your request is saved' in item.value for item in app.error))
            self.assertEqual(self.review_snapshot(), snapshot)
        app.run()
        self.assertTrue(any(item.label == 'Retry submission' for item in app.button))

    def test_changed_evidence_platform_or_content_reject_old_confirmation(self):
        snapshot = self.review()
        for field, value in (('platform', 'Different fictional platform'),
                             ('evidence_refs', []), ('description', 'Edited fictional text'),
                             ('corpus_version', 'different-version')):
            changed = json.loads(snapshot)
            changed[field] = value
            with self.subTest(field=field), patch.object(workflow, '_submit') as submit:
                with self.assertRaises(ValueError):
                    workflow.confirm('emp-alex', self.draft_id,
                                     json.dumps(changed, sort_keys=True, separators=(',', ':')))
                submit.assert_not_called()
        self.assert_no_tickets()

    def test_submitting_and_retryable_cannot_be_edited_or_cancelled(self):
        self.review()
        for state in ('SUBMITTING', 'RETRYABLE', 'CREATED'):
            with store.connection() as db:
                db.execute('UPDATE mcp_drafts SET state=? WHERE id=?', (state, self.draft_id))
            for target in ('DRAFT', 'CANCELLED'):
                with self.subTest(state=state, target=target), self.assertRaises(ValueError):
                    workflow.transition('emp-alex', self.draft_id, target)

    def test_double_click_cannot_start_second_normal_confirmation(self):
        snapshot = self.review()
        entered, release = Event(), Event()
        original = workflow._submit

        async def paused(employee, payload):
            entered.set()
            if not await asyncio.to_thread(release.wait, 15):
                raise TimeoutError('Test confirmation was not released.')
            return await original(employee, payload)

        with patch.object(workflow, '_submit', paused), ThreadPoolExecutor(max_workers=1) as pool:
            first = pool.submit(workflow.confirm, 'emp-alex', self.draft_id, snapshot)
            try:
                self.assertTrue(entered.wait(15))
                with self.assertRaises(ValueError):
                    workflow.confirm('emp-alex', self.draft_id, snapshot)
                self.assert_no_tickets()
            finally:
                release.set()
            receipt = first.result(timeout=45)
        self.assertFalse(receipt['replayed'])
        self.assertEqual(len(workflow.list_tickets('emp-alex')), 1)
        with self.assertRaises(ValueError):
            workflow.confirm('emp-alex', self.draft_id, snapshot)

    def test_invalid_receipt_is_not_displayed_as_created(self):
        snapshot = self.review()
        valid = {'ticket_id': 'SIM-fictional', 'status': 'open', 'created_at': store.now(),
                 'action_id': self.draft_id, 'replayed': False}

        class FakeClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def call_tool(self, *args):
                return type('Reply', (), {'data': response})()

        for field, value in (('ticket_id', ''), ('status', None), ('created_at', 5),
                             ('action_id', 'different-action'), ('replayed', 'false')):
            response = dict(valid, **{field: value})
            with self.subTest(field=field), patch.object(workflow, 'Client', FakeClient):
                with self.assertRaisesRegex(ValueError, 'receipt'):
                    workflow.confirm('emp-alex', self.draft_id, snapshot)
                self.assertEqual(workflow.get('emp-alex', self.draft_id)['state'], 'RETRYABLE')
        self.assert_no_tickets()


class RealMCPLifecycleTests(unittest.TestCase):
    def test_real_stdio_edit_cancel_race_conflict_lost_response_and_abrupt_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            report = run_proof(directory / 'proof', directory / 'report.json')
            self.assertEqual(report['state'], 'passed')
            self.assertTrue(all(report['checks'].values()))
            self.assertEqual(len(report['persisted_tickets']), 5)
            self.assertEqual(report['provider_calls'], 0)


if __name__ == '__main__':
    unittest.main()
