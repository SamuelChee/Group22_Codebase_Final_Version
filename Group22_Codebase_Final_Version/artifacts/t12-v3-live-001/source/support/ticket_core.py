"""Revised simulated-ticket contract; legacy portal tickets remain separate."""
import hashlib
import hmac
import json
import re
import uuid

from pydantic import BaseModel, ConfigDict, Field, model_validator

from support import store


class EvidenceReference(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True, strict=True)

    corpus_version: str = Field(min_length=1)
    doc_id: str = Field(min_length=1)
    chunk_id: str = Field(min_length=1)

    @model_validator(mode='after')
    def nonblank(self):
        if any(not value.strip() for value in (self.corpus_version, self.doc_id, self.chunk_id)):
            raise ValueError('Evidence references require nonblank version, document, and chunk IDs.')
        if any(re.fullmatch(r'\[?E[0-9]+\]?', value) for value in (self.doc_id, self.chunk_id)):
            raise ValueError('Persist durable source IDs, not response-local evidence labels.')
        return self


class TicketPayload(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True, strict=True)

    action_id: str = Field(min_length=1, max_length=128)
    title: str = Field(min_length=1, max_length=150)
    description: str = Field(min_length=1, max_length=6000)
    platform: str | None
    evidence_refs: list[EvidenceReference]
    corpus_version: str | None

    @model_validator(mode='after')
    def consistent(self):
        for value in (self.action_id, self.title, self.description, self.platform, self.corpus_version):
            if value is not None and not value.strip():
                raise ValueError('Ticket fields must be nonblank or explicitly unknown (null).')
        refs = [(ref.corpus_version, ref.doc_id, ref.chunk_id) for ref in self.evidence_refs]
        if len(set(refs)) != len(refs):
            raise ValueError('Duplicate evidence references are not allowed.')
        if any(ref.corpus_version != self.corpus_version for ref in self.evidence_refs):
            raise ValueError('All durable evidence references must match the ticket corpus version.')
        return self


def canonical_payload(payload: TicketPayload) -> str:
    return json.dumps(payload.model_dump(mode='json'), sort_keys=True, separators=(',', ':'), ensure_ascii=True)


def payload_hash(payload: TicketPayload) -> str:
    return hashlib.sha256(canonical_payload(payload).encode('utf-8')).hexdigest()


def approval_digest(employee_id: str, payload: TicketPayload) -> str:
    """Bind the trusted local approval to both the employee and exact action/payload."""
    snapshot = json.dumps({'employee_id': employee_id, 'payload': json.loads(canonical_payload(payload))},
                          sort_keys=True, separators=(',', ':'), ensure_ascii=True)
    return hashlib.sha256(snapshot.encode('utf-8')).hexdigest()


def create_ticket(employee_id: str, payload: TicketPayload, approved_snapshot: str | None = None) -> dict:
    store.validate_employee(employee_id)
    expected = approval_digest(employee_id, payload)
    if (not approved_snapshot or not re.fullmatch(r'[0-9a-f]{64}', approved_snapshot)
            or not hmac.compare_digest(expected, approved_snapshot)):
        raise PermissionError('Ticket creation requires explicit approval of this employee/action/payload snapshot.')
    serialized = canonical_payload(payload)
    digest = payload_hash(payload)
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM mcp_tickets WHERE action_id=?', (payload.action_id,)).fetchone()
        replayed = row is not None
        if row:
            if (row['employee_id'] != employee_id or row['payload_hash'] != digest
                    or row['payload_json'] != serialized):
                raise ValueError('Action ID conflicts with an existing ticket payload or employee.')
        else:
            draft = db.execute('SELECT data_json FROM mcp_drafts WHERE id=? AND employee_id=?',
                               (payload.action_id, employee_id)).fetchone()
            if draft:
                from support import service_context

                duplicates = service_context.existing_requests(
                    db, employee_id, json.loads(draft['data_json'])['question'], exclude_action=payload.action_id)
                if duplicates:
                    raise service_context.ExistingRequestError(duplicates)
            db.execute('INSERT INTO mcp_tickets '
                       '(ticket_id,action_id,employee_id,payload_json,payload_hash,status,created_at) '
                       'VALUES (?,?,?,?,?,?,?)',
                       ('SIM-' + uuid.uuid4().hex, payload.action_id, employee_id, serialized,
                        digest, 'open', store.now()))
            row = db.execute('SELECT * FROM mcp_tickets WHERE action_id=?', (payload.action_id,)).fetchone()
        if row is None:
            raise RuntimeError('Ticket persistence did not return the inserted record.')
        return {key: row[key] for key in ('ticket_id', 'status', 'created_at', 'action_id')} | {'replayed': replayed}
