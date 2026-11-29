"""Saved draft -> read-only review -> explicit local simulated submission."""
import asyncio
import hmac
import json
import os
from pathlib import Path
import sys
import uuid

from fastmcp import Client
from fastmcp.client.transports import StdioTransport

from support import enhanced_tracing, service_context, store, ticket_core as core, ticket_drafting as drafting


def get(employee_id: str, draft_id: str) -> dict:
    store.validate_employee(employee_id)
    with store.connection() as db:
        row = db.execute('SELECT * FROM mcp_drafts WHERE id=? AND employee_id=?',
                         (draft_id, employee_id)).fetchone()
    if row is None:
        raise PermissionError('Draft not found for this employee.')
    result = dict(row)
    result['data'] = json.loads(result.pop('data_json'))
    result['review'] = json.loads(result.pop('review_json') or 'null')
    return result


def list_drafts(employee_id: str) -> list[dict]:
    store.validate_employee(employee_id)
    with store.connection() as db:
        ids = [row['id'] for row in db.execute(
            'SELECT id FROM mcp_drafts WHERE employee_id=? ORDER BY created_at DESC', (employee_id,))]
    return [get(employee_id, draft_id) for draft_id in ids]


def list_tickets(employee_id: str) -> list[dict]:
    store.validate_employee(employee_id)
    with store.connection() as db:
        rows = [dict(row) for row in db.execute(
            'SELECT * FROM mcp_tickets WHERE employee_id=? ORDER BY created_at DESC', (employee_id,))]
    for row in rows:
        row['payload'] = json.loads(row.pop('payload_json'))
    return rows


@enhanced_tracing.traced('prepare_saved_draft')
def prepare(employee_id: str, question: str, response: dict) -> str:
    store.validate_employee(employee_id)
    sources = drafting.pinned_sources(response)
    with store.connection() as db:
        duplicates = service_context.existing_requests(db, employee_id, question)
    if duplicates:
        raise service_context.ExistingRequestError(duplicates)
    with enhanced_tracing.span('draft_generation', {'question': question, 'sources': sources}) as current:
        generated = drafting.draft(question, sources)
        current.output({'draft': generated})
        if generated.error_type:
            current.fail(generated.error_type)
    draft_id, stamp = uuid.uuid4().hex, store.now()
    data = {'question': question, 'sources': sources,
            'generation': {'raw_output': generated.raw_output, 'error_type': generated.error_type,
                           'provider': generated.provider, 'provider_label': generated.provider_label,
                           'model': generated.model},
            'fields': generated.fields.model_dump(mode='json'), 'corpus_version': response.get('corpus_version')}
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        duplicates = service_context.existing_requests(db, employee_id, question)
        if duplicates:
            raise service_context.ExistingRequestError(duplicates)
        db.execute('INSERT INTO mcp_drafts '
                   '(id,employee_id,state,data_json,created_at,updated_at) VALUES (?,?,?,?,?,?)',
                   (draft_id, employee_id, 'DRAFT', json.dumps(data), stamp, stamp))
    enhanced_tracing.event('saved_state', {'state': 'DRAFT', 'action_id': draft_id})
    return draft_id


@enhanced_tracing.traced('save_review')
def save_review(employee_id: str, draft_id: str, fields: drafting.DraftFields) -> None:
    draft = get(employee_id, draft_id)
    sources = {source['evidence_id']: source for source in draft['data']['sources']}
    if not set(fields.evidence_ids) <= set(sources):
        raise ValueError('Select evidence from this saved response only.')
    description = fields.description
    if fields.steps_attempted:
        description += '\n\nUser-reported steps attempted:\n' + '\n'.join('- ' + item for item in fields.steps_attempted)
    if fields.missing_information:
        description += '\n\nMissing information:\n' + '\n'.join('- ' + item for item in fields.missing_information)
    payload = core.TicketPayload(
        action_id=draft_id, title=fields.title, description=description, platform=fields.platform,
        evidence_refs=[core.EvidenceReference.model_validate(sources[key]['reference']) for key in fields.evidence_ids],
        corpus_version=draft['data']['corpus_version'])
    data = draft['data']
    data['fields'] = fields.model_dump(mode='json')
    with store.connection() as db:
        cursor = db.execute("UPDATE mcp_drafts SET state='REVIEW_READY',data_json=?,review_json=?,review_hash=?,updated_at=? "
                            "WHERE id=? AND employee_id=? AND state='DRAFT'",
                            (json.dumps(data), core.canonical_payload(payload), core.payload_hash(payload),
                             store.now(), draft_id, employee_id))
        if cursor.rowcount != 1:
            raise ValueError('This draft is no longer editable; reload its current state.')
    enhanced_tracing.record_output({'reviewed_payload': payload.model_dump(mode='json')})
    enhanced_tracing.event('saved_state', {'state': 'REVIEW_READY', 'action_id': draft_id})


@enhanced_tracing.traced('transition_draft')
def transition(employee_id: str, draft_id: str, target: str) -> None:
    allowed = {'DRAFT': ('REVIEW_READY',), 'CANCELLED': ('DRAFT', 'REVIEW_READY')}
    if target not in allowed:
        raise ValueError('Invalid draft transition.')
    store.validate_employee(employee_id)
    with store.connection() as db:
        placeholders = ','.join('?' for _ in allowed[target])
        cursor = db.execute(
            'UPDATE mcp_drafts SET state=?,review_json=NULL,review_hash=NULL,updated_at=? '
            'WHERE id=? AND employee_id=? AND state IN (' + placeholders + ')',
            (target, store.now(), draft_id, employee_id, *allowed[target]))
        if cursor.rowcount != 1:
            raise ValueError('Draft state changed; this action is no longer available.')
    enhanced_tracing.event('saved_state', {'state': target, 'action_id': draft_id})


async def _submit(employee_id: str, payload: core.TicketPayload) -> dict:
    env = dict(os.environ)
    env.pop('SUPPORT_APPROVED_DRAFT', None)
    env.update(SUPPORT_EMPLOYEE=employee_id,
               SUPPORT_APPROVED_TICKET=core.approval_digest(employee_id, payload))
    transport = StdioTransport(command=sys.executable,
                               args=[str(Path(__file__).with_name('mcp_server.py'))],
                               env=env, cwd=str(store.ROOT), keep_alive=False)
    async with Client(transport, timeout=45) as client:
        with enhanced_tracing.span('create_ticket', payload.model_dump(mode='json'), run_type='tool') as current:
            result = await client.call_tool('create_ticket', payload.model_dump(mode='json'))
            current.output({'receipt': result.data})
        data = result.data
        if (not isinstance(data, dict)
                or set(data) != {'ticket_id', 'status', 'created_at', 'action_id', 'replayed'}
                or data['action_id'] != payload.action_id
                or any(not isinstance(data[key], str) or not data[key].strip()
                       for key in ('ticket_id', 'status', 'created_at', 'action_id'))
                or type(data['replayed']) is not bool):
            raise ValueError('MCP returned an invalid ticket receipt.')
        return data


@enhanced_tracing.traced('confirm_exact_snapshot')
def confirm(employee_id: str, draft_id: str, displayed_snapshot: str) -> dict:
    return _confirm(employee_id, draft_id, displayed_snapshot, recovering=False)


@enhanced_tracing.traced('recover_exact_snapshot')
def recover_submission(employee_id: str, draft_id: str, displayed_snapshot: str) -> dict:
    """Explicitly retry an interrupted action, never invent a replacement action."""
    return _confirm(employee_id, draft_id, displayed_snapshot, recovering=True)


def _confirm(employee_id: str, draft_id: str, displayed_snapshot: str, *, recovering: bool) -> dict:
    store.validate_employee(employee_id)
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM mcp_drafts WHERE id=? AND employee_id=?',
                         (draft_id, employee_id)).fetchone()
        allowed = ('SUBMITTING',) if recovering else ('REVIEW_READY', 'RETRYABLE')
        if (row is None or row['state'] not in allowed
                or row['review_json'] != displayed_snapshot):
            raise ValueError('Confirmation requires the exact currently reviewed snapshot.')
        payload = core.TicketPayload.model_validate(json.loads(displayed_snapshot))
        if payload.action_id != draft_id:
            raise ValueError('Reviewed action ID does not match this draft.')
        if (core.canonical_payload(payload) != displayed_snapshot or not row['review_hash']
                or not hmac.compare_digest(core.payload_hash(payload), row['review_hash'])):
            raise ValueError('Reviewed payload hash does not match the saved snapshot; submission denied.')
        own_ticket = db.execute('SELECT ticket_id FROM mcp_tickets WHERE action_id=? AND employee_id=?',
                                (draft_id, employee_id)).fetchone()
        data = json.loads(row['data_json'])
        if own_ticket is None:
            duplicates = service_context.existing_requests(
                db, employee_id, data['question'], exclude_action=draft_id)
            if duplicates:
                raise service_context.ExistingRequestError(duplicates)
        db.execute("UPDATE mcp_drafts SET state='SUBMITTING',updated_at=? WHERE id=?",
                   (store.now(), draft_id))
    enhanced_tracing.event('saved_state', {'state': 'SUBMITTING', 'action_id': draft_id})
    try:
        receipt = asyncio.run(_submit(employee_id, payload))
    except Exception as exc:
        with store.connection() as db:
            db.execute("UPDATE mcp_drafts SET state='RETRYABLE',updated_at=? WHERE id=? AND employee_id=? "
                       "AND state='SUBMITTING'", (store.now(), draft_id, employee_id))
        store.record_event('Tickets', 'revised_submit', 'error', detail=type(exc).__name__)
        enhanced_tracing.event('saved_state', {'state': 'RETRYABLE', 'action_id': draft_id})
        raise
    with store.connection() as db:
        db.execute("UPDATE mcp_drafts SET state='CREATED',ticket_id=?,updated_at=? WHERE id=? AND employee_id=?",
                   (receipt['ticket_id'], store.now(), draft_id, employee_id))
    enhanced_tracing.event('saved_state', {'state': 'CREATED', 'action_id': draft_id})
    return receipt
