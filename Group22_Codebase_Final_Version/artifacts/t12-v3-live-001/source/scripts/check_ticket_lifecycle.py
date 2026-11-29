"""Bounded T11 proof using fictional drafts, real stdio MCP, and isolated SQLite."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from threading import Barrier
from unittest.mock import patch

from scripts.smoke_mcp_transport import ProtocolProcess, _environment, _success
from support import store, ticket_core as core, ticket_drafting as drafting, ticket_workflow as workflow


def _snapshot(draft_id):
    return core.canonical_payload(core.TicketPayload.model_validate(
        workflow.get('emp-alex', draft_id)['review']))


def _controller(draft_id, crash_point):
    original = workflow._submit

    async def interrupted(employee, payload):
        if crash_point == 'before-call':
            os._exit(73)
        receipt = await original(employee, payload)
        if crash_point == 'after-commit':
            os._exit(73)
        return receipt

    saved = workflow.get('emp-alex', draft_id)
    with patch.object(workflow, '_submit', interrupted):
        if saved['state'] == 'SUBMITTING':
            receipt = workflow.recover_submission('emp-alex', draft_id, _snapshot(draft_id))
        else:
            receipt = workflow.confirm('emp-alex', draft_id, _snapshot(draft_id))
    print(json.dumps(receipt), flush=True)


def run_proof(output_dir: Path, report_path: Path) -> dict:
    directory, report_path = output_dir.resolve(), report_path.resolve()
    if directory.exists() or report_path.exists():
        raise FileExistsError('Refusing to overwrite complete or partial lifecycle proof.')
    directory.mkdir(parents=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    database = directory / 'lifecycle.sqlite3'
    environment = _environment(database)
    report = {'state': 'running', 'database': str(database), 'checks': {},
              'processes': [], 'controllers': [], 'receipts': {}, 'provider_calls': 0}
    checks = report['checks']

    def controller(label, draft_id, crash_point='none'):
        command = [sys.executable, '-m', 'scripts.check_ticket_lifecycle',
                   '--controller-draft', draft_id, '--crash-point', crash_point]
        completed = subprocess.run(command, cwd=store.ROOT, env=environment,
                                   capture_output=True, text=True, encoding='utf-8', timeout=60)
        (directory / (label + '-stdout.txt')).write_text(completed.stdout, encoding='utf-8')
        (directory / (label + '-stderr.txt')).write_text(completed.stderr, encoding='utf-8')
        report['controllers'].append({'label': label, 'command': command, 'returncode': completed.returncode,
                                      'stdout': completed.stdout, 'stderr': completed.stderr})
        expected = 0 if crash_point == 'none' else 73
        if completed.returncode != expected:
            raise RuntimeError('Unexpected controller exit: ' + label)
        return json.loads(completed.stdout) if expected == 0 else None

    def raw_call(label, payload, approval_payload=None, barrier=None):
        evidence = {'label': label}
        report['processes'].append(evidence)
        env = dict(environment, SUPPORT_APPROVED_TICKET=core.approval_digest(
            'emp-alex', approval_payload or payload))
        with ProtocolProcess(directory, label, env, evidence) as process:
            process.initialize()
            tools = process.request('tools/list', {})
            if not any(tool['name'] == 'create_ticket' for tool in tools['tools']):
                raise AssertionError('Revised tool not discovered.')
            if barrier:
                barrier.wait(timeout=30)
            return process.request('tools/call', {'name': 'create_ticket',
                                                 'arguments': payload.model_dump(mode='json')})

    def count():
        with closing(sqlite3.connect(database)) as db:
            return db.execute('SELECT COUNT(*) FROM mcp_tickets').fetchone()[0]

    def denied(operation):
        try:
            operation()
        except ValueError:
            return
        raise AssertionError('Expected operation to be denied.')

    try:
        with patch.dict(os.environ, environment, clear=True):
            store.initialize()
            fields = drafting.DraftFields(
                title='Fictional T11 paused printer job', description='My fictional test print job is paused.',
                platform=None, steps_attempted=[], missing_information=['Exact non-secret error'],
                evidence_ids=[])
            response = {'contract_version': 'answer_json_v2', 'status': 'insufficient_evidence',
                        'error_code': None, 'sources': [], 'evidence_ids': [], 'corpus_version': None}
            generated = drafting.DraftResult(fields, None, None, 'ollama', 'Fictional test fixture', 'not-invoked')

            def prepare():
                # Independent scenarios retain prior receipts but close their fictional tickets.
                with store.connection() as db:
                    db.execute("UPDATE mcp_tickets SET status='resolved' WHERE employee_id=? AND status='open'",
                               ('emp-alex',))
                with patch.object(drafting, 'draft', return_value=generated):
                    return workflow.prepare('emp-alex', 'My fictional test print job is paused.', response)

            for reviewed in (False, True):
                cancelled = prepare()
                if reviewed:
                    workflow.save_review('emp-alex', cancelled, fields)
                workflow.transition('emp-alex', cancelled, 'CANCELLED')
                denied(lambda: workflow.confirm('emp-alex', cancelled, '{}'))
            assert count() == 0
            checks['cancel_before_and_after_review_zero_tickets'] = True

            draft_id = prepare()
            workflow.save_review('emp-alex', draft_id, fields)
            old_snapshot = _snapshot(draft_id)
            old_payload = core.TicketPayload.model_validate_json(old_snapshot)
            workflow.transition('emp-alex', draft_id, 'DRAFT')
            assert workflow.get('emp-alex', draft_id)['review_hash'] is None
            denied(lambda: workflow.confirm('emp-alex', draft_id, old_snapshot))
            edited = fields.model_copy(update={'description': 'My edited fictional test job remains paused.'})
            workflow.save_review('emp-alex', draft_id, edited)
            snapshot = _snapshot(draft_id)
            payload = core.TicketPayload.model_validate_json(snapshot)
            denied(lambda: workflow.confirm('emp-alex', draft_id, old_snapshot))
            rejected = raw_call('stale-approval', payload, old_payload)
            assert rejected.get('isError') and count() == 0
            checks['edit_requires_new_review_and_exact_approval'] = True

            original = workflow._submit

            async def lost_response(employee, reviewed):
                receipt = await original(employee, reviewed)
                report['receipts']['before_lost_response'] = receipt
                raise TimeoutError('Fictional lost response AFTER real MCP commit')

            with patch.object(workflow, '_submit', lost_response):
                try:
                    workflow.confirm('emp-alex', draft_id, snapshot)
                except TimeoutError:
                    pass
                else:
                    raise AssertionError('Injected lost response was not surfaced.')
            assert count() == 1
            saved = workflow.get('emp-alex', draft_id)
            assert saved['state'] == 'RETRYABLE' and _snapshot(draft_id) == snapshot
            checks['lost_response_visibly_failed_and_retained_action_hash_snapshot'] = True
            restarted = controller('restart-retry', draft_id)
            assert restarted['replayed'] and restarted['ticket_id'] == report['receipts']['before_lost_response']['ticket_id']
            assert count() == 1
            report['receipts']['restart_retry'] = restarted
            checks['fresh_controller_and_mcp_retry_returns_same_ticket'] = True

            # Race two independently initialized MCP processes on a new action.
            concurrent_id = prepare()
            workflow.save_review('emp-alex', concurrent_id, fields)
            concurrent_payload = core.TicketPayload.model_validate_json(_snapshot(concurrent_id))
            barrier = Barrier(2)
            with ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(raw_call, 'concurrent-' + str(index), concurrent_payload, None, barrier)
                           for index in range(2)]
                concurrent = [_success(future.result(timeout=60)) for future in futures]
            assert len({item['ticket_id'] for item in concurrent}) == 1
            assert sorted(item['replayed'] for item in concurrent) == [False, True]
            assert count() == 2
            report['receipts']['concurrent'] = concurrent
            checks['concurrent_same_action_one_insert_one_replay'] = True
            reconciled = workflow.confirm('emp-alex', concurrent_id, _snapshot(concurrent_id))
            assert reconciled['replayed'] and reconciled['ticket_id'] == concurrent[0]['ticket_id']
            changed = concurrent_payload.model_copy(update={'description': 'Different fictional content'})
            conflict = raw_call('conflict', changed)
            assert conflict.get('isError') and count() == 2
            checks['same_action_changed_payload_even_reapproved_conflicts'] = True

            # A resolved issue may recur under a new explicitly approved action.
            intentional_id = prepare()
            workflow.save_review('emp-alex', intentional_id, fields)
            intentional = workflow.confirm('emp-alex', intentional_id, _snapshot(intentional_id))
            assert not intentional['replayed'] and intentional['ticket_id'] != concurrent[0]['ticket_id']
            assert count() == 3
            checks['new_intentional_identical_action_is_not_deduplicated'] = True
            report['receipts']['intentional_new_action'] = intentional

            for crash_point, expected_count in (('before-call', 3), ('after-commit', 5)):
                interrupted_id = prepare()
                workflow.save_review('emp-alex', interrupted_id, fields)
                before = workflow.get('emp-alex', interrupted_id)
                controller('crash-' + crash_point, interrupted_id, crash_point)
                assert count() == expected_count
                interrupted = workflow.get('emp-alex', interrupted_id)
                assert interrupted['state'] == 'SUBMITTING' and interrupted['review_hash'] == before['review_hash']
                assert interrupted['review'] == before['review']
                recovered = controller('recover-' + crash_point, interrupted_id)
                assert recovered['replayed'] == (crash_point == 'after-commit')
                assert count() == (4 if crash_point == 'before-call' else 5)
                assert workflow.get('emp-alex', interrupted_id)['state'] == 'CREATED'
                report['receipts']['recover_' + crash_point] = recovered
                checks['abrupt_controller_exit_' + crash_point + '_explicit_recovery'] = True

            with closing(sqlite3.connect(database)) as db:
                db.row_factory = sqlite3.Row
                report['persisted_tickets'] = [dict(row) for row in db.execute('SELECT * FROM mcp_tickets')]
                report['persisted_drafts'] = [dict(row) for row in db.execute('SELECT * FROM mcp_drafts')]
                assert db.execute('PRAGMA quick_check').fetchone()[0] == 'ok'
                assert db.execute('SELECT COUNT(*) FROM tickets').fetchone()[0] == 0
            for ticket in report['persisted_tickets']:
                payload = core.TicketPayload.model_validate_json(ticket['payload_json'])
                assert core.payload_hash(payload) == ticket['payload_hash']
                draft = next(row for row in report['persisted_drafts'] if row['id'] == payload.action_id)
                assert draft['review_json'] == ticket['payload_json'] and draft['review_hash'] == ticket['payload_hash']
                assert draft['state'] == 'CREATED' and draft['ticket_id'] == ticket['ticket_id']
            assert workflow.list_drafts('emp-jamie') == [] and workflow.list_tickets('emp-jamie') == []
            checks['independent_readback_five_core_tickets_zero_legacy_integrity_ok'] = True
            assert all(item['exited'] and item['returncode'] == 0 and not item['forced_shutdown']
                       for item in report['processes'])
            checks['all_raw_stdio_children_cleanly_exited'] = True
            report['state'] = 'passed'
    except Exception as exc:
        report['state'] = 'failed'
        report['error'] = type(exc).__name__ + ': ' + str(exc)
        raise
    finally:
        with report_path.open('x', encoding='utf-8') as handle:
            json.dump(report, handle, indent=2)
            handle.write('\n')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', type=Path)
    parser.add_argument('--report', type=Path)
    parser.add_argument('--authorize-fictional-tickets', action='store_true')
    parser.add_argument('--controller-draft')
    parser.add_argument('--crash-point', choices=('none', 'before-call', 'after-commit'), default='none')
    args = parser.parse_args()
    if args.controller_draft:
        _controller(args.controller_draft, args.crash_point)
    elif not args.authorize_fictional_tickets or args.output_dir is None or args.report is None:
        parser.error('Explicit fictional-ticket authorization and new output/report paths are required.')
    else:
        report = run_proof(args.output_dir, args.report)
        print(json.dumps({'state': report['state'], 'checks': report['checks'],
                          'tickets': len(report['persisted_tickets'])}, indent=2))


if __name__ == '__main__':
    main()
