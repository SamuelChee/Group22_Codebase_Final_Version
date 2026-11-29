"""Shared operational state. Tickets and incidents are deliberately separate."""
import os
import hashlib
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEALTH = ('operational', 'degraded', 'major_outage')
STAGES = ('investigating', 'identified', 'monitoring', 'resolved')
TICKET_STATES = ('open', 'in_progress', 'resolved')
URGENCIES = ('1 - High', '2 - Medium', '3 - Low')
SERVICES = {'vpn': 'Company VPN', 'email': 'Company email', 'wifi': 'Office Wi-Fi', 'printing': 'Office printing'}
EMPLOYEES = {'emp-alex': 'Alex Chen', 'emp-jamie': 'Jamie Wong'}


def now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


@contextmanager
def connection():
    path = Path(os.getenv('SUPPORT_DB', str(ROOT / 'data' / 'support.db')))
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=15)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def initialize():
    with connection() as db:
        db.executescript('''
        CREATE TABLE IF NOT EXISTS employee_profiles (
          id TEXT PRIMARY KEY, username TEXT NOT NULL, username_key TEXT NOT NULL UNIQUE,
          display_name TEXT NOT NULL, department TEXT NOT NULL, job_title TEXT NOT NULL,
          office TEXT NOT NULL, staff_id TEXT NOT NULL UNIQUE, email TEXT NOT NULL,
          created_at TEXT NOT NULL, last_login_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS services (
          id TEXT PRIMARY KEY, name TEXT NOT NULL, health TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS incidents (
          id TEXT PRIMARY KEY, service_id TEXT NOT NULL REFERENCES services(id),
          title TEXT NOT NULL, stage TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS incident_updates (
          id INTEGER PRIMARY KEY, incident_id TEXT NOT NULL REFERENCES incidents(id),
          stage TEXT NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS drafts (
          id TEXT PRIMARY KEY, employee_id TEXT NOT NULL, service_id TEXT NOT NULL REFERENCES services(id),
          title TEXT NOT NULL, description TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS tickets (
          id TEXT PRIMARY KEY, employee_id TEXT NOT NULL, service_id TEXT NOT NULL REFERENCES services(id),
          incident_id TEXT REFERENCES incidents(id), title TEXT NOT NULL, description TEXT NOT NULL,
          status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
          draft_id TEXT UNIQUE REFERENCES drafts(id));
        CREATE TABLE IF NOT EXISTS ticket_submissions (
          draft_id TEXT PRIMARY KEY REFERENCES drafts(id), ticket_id TEXT NOT NULL REFERENCES tickets(id));
        CREATE TABLE IF NOT EXISTS mcp_tickets (
          ticket_id TEXT PRIMARY KEY, action_id TEXT NOT NULL UNIQUE,
          employee_id TEXT NOT NULL REFERENCES employee_profiles(id),
          payload_json TEXT NOT NULL, payload_hash TEXT NOT NULL,
          status TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS mcp_drafts (
          id TEXT PRIMARY KEY, employee_id TEXT NOT NULL REFERENCES employee_profiles(id),
          state TEXT NOT NULL, data_json TEXT NOT NULL, review_json TEXT,
          ticket_id TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS announcements (
          id TEXT PRIMARY KEY, title TEXT NOT NULL, body TEXT NOT NULL, published INTEGER NOT NULL,
          created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS knowledge (
          id TEXT PRIMARY KEY, source TEXT NOT NULL UNIQUE, title TEXT NOT NULL, summary TEXT NOT NULL,
          body TEXT NOT NULL, topic TEXT NOT NULL, visibility TEXT NOT NULL, origin_url TEXT NOT NULL,
          published INTEGER NOT NULL, recommended INTEGER NOT NULL, featured INTEGER NOT NULL,
          sort_order INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS runtime_events (
          id INTEGER PRIMARY KEY, created_at TEXT NOT NULL, component TEXT NOT NULL,
          operation TEXT NOT NULL, state TEXT NOT NULL, duration_ms REAL, detail TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS rag_settings (
          key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS model_settings (
          key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS enhanced_settings (
          key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS ticket_updates (
          id INTEGER PRIMARY KEY, ticket_id TEXT NOT NULL REFERENCES tickets(id), actor TEXT NOT NULL,
          kind TEXT NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL);
        ''')
        _ensure_column(db, 'drafts', 'urgency', "TEXT NOT NULL DEFAULT '3 - Low'")
        _ensure_column(db, 'tickets', 'urgency', "TEXT NOT NULL DEFAULT '3 - Low'")
        _ensure_column(db, 'tickets', 'assignee', "TEXT NOT NULL DEFAULT 'IT Service Desk'")
        _ensure_column(db, 'mcp_drafts', 'review_hash', 'TEXT')
        for row in db.execute('SELECT id,review_json FROM mcp_drafts '
                              'WHERE review_json IS NOT NULL AND review_hash IS NULL').fetchall():
            db.execute('UPDATE mcp_drafts SET review_hash=? WHERE id=?',
                       (hashlib.sha256(row['review_json'].encode('utf-8')).hexdigest(), row['id']))
        for sid, name in SERVICES.items():
            db.execute('INSERT OR IGNORE INTO services VALUES (?,?,?,?)', (sid, name, 'operational', now()))
    from support.content import seed_content
    from support.identity import seed_profiles
    seed_profiles()
    seed_content()


def _ensure_column(db, table, column, definition):
    """Additive migration for databases created before a column existed."""
    columns = {row['name'] for row in db.execute('PRAGMA table_info(' + table + ')')}
    if column not in columns:
        db.execute('ALTER TABLE ' + table + ' ADD COLUMN ' + column + ' ' + definition)


def record_event(component, operation, state='ok', duration_ms=None, detail=''):
    """Diagnostic metadata only; never store credentials, prompts, or tool payloads."""
    try:
        with connection() as db:
            db.execute('INSERT INTO runtime_events (created_at,component,operation,state,duration_ms,detail) VALUES (?,?,?,?,?,?)',
                       (now(), component, operation, state, duration_ms, detail[:500]))
            db.execute('DELETE FROM runtime_events WHERE id NOT IN (SELECT id FROM runtime_events ORDER BY id DESC LIMIT 1000)')
    except sqlite3.Error:
        pass  # Diagnostics must not replace the original operation's result.


def recent_events(limit=100):
    with connection() as db:
        return [dict(r) for r in db.execute('SELECT * FROM runtime_events ORDER BY id DESC LIMIT ?', (min(max(limit, 1), 500),))]


def validate_employee(employee_id):
    from support.identity import get_profile
    get_profile(employee_id)


def validate_service(service_id):
    if service_id not in SERVICES:
        raise ValueError('Unknown service. Choose vpn, email, wifi, or printing.')


def validate_urgency(urgency):
    if urgency not in URGENCIES:
        raise ValueError('Urgency must be 1 - High, 2 - Medium, or 3 - Low.')


def get_service_status(service_id):
    validate_service(service_id)
    with connection() as db:
        service = dict(db.execute('SELECT * FROM services WHERE id=?', (service_id,)).fetchone())
        incident = db.execute("SELECT * FROM incidents WHERE service_id=? AND stage!='resolved' ORDER BY created_at DESC LIMIT 1", (service_id,)).fetchone()
        service['incident'] = dict(incident) if incident else None
        if incident:
            update = db.execute('SELECT message FROM incident_updates WHERE incident_id=? ORDER BY id DESC LIMIT 1', (incident['id'],)).fetchone()
            service['incident']['latest_update'] = update['message'] if update else ''
        service['checked_at'] = now()
        return service


def list_services():
    return [get_service_status(sid) for sid in SERVICES]


def publish_status(service_id, health, stage, title, message):
    validate_service(service_id)
    if health not in HEALTH or stage not in STAGES:
        raise ValueError('Invalid status.')
    if (health == 'operational') != (stage == 'resolved'):
        raise ValueError('Operational health requires resolved stage; active incidents require degraded or outage health.')
    if not title.strip() or not message.strip():
        raise ValueError('An incident title and update are required.')
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        active = db.execute("SELECT id FROM incidents WHERE service_id=? AND stage!='resolved'", (service_id,)).fetchone()
        if not active and stage == 'resolved':
            raise ValueError('No active incident to resolve.')
        iid = active['id'] if active else 'INC-' + uuid.uuid4().hex[:8].upper()
        stamp = now()
        if active:
            db.execute('UPDATE incidents SET title=?, stage=?, updated_at=? WHERE id=?', (title.strip(), stage, stamp, iid))
        else:
            db.execute('INSERT INTO incidents VALUES (?,?,?,?,?,?)', (iid, service_id, title.strip(), stage, stamp, stamp))
        db.execute('INSERT INTO incident_updates (incident_id,stage,message,created_at) VALUES (?,?,?,?)', (iid, stage, message.strip(), stamp))
        db.execute('UPDATE services SET health=?,updated_at=? WHERE id=?', (health, stamp, service_id))
    record_event('Services', 'publish_status', detail=f'{service_id} · {health} · {iid}')
    return iid


def incident_history():
    with connection() as db:
        rows = [dict(r) for r in db.execute('SELECT * FROM incidents ORDER BY created_at DESC, rowid DESC')]
        for row in rows:
            row['updates'] = [dict(r) for r in db.execute('SELECT * FROM incident_updates WHERE incident_id=? ORDER BY id DESC', (row['id'],))]
        return rows


def find_existing_ticket(employee_id, service_id=''):
    validate_employee(employee_id)
    if service_id:
        validate_service(service_id)
    with connection() as db:
        return [dict(r) for r in db.execute('SELECT * FROM tickets WHERE employee_id=? AND (? = \'\' OR service_id=?) ORDER BY created_at DESC', (employee_id, service_id, service_id))]


def list_tickets():
    with connection() as db:
        return [dict(r) for r in db.execute('SELECT * FROM tickets ORDER BY created_at DESC')]


def prepare_draft(employee_id, service_id, title, description, urgency='3 - Low'):
    validate_employee(employee_id)
    validate_service(service_id)
    validate_urgency(urgency)
    title, description = title.strip(), description.strip()
    if not title or not description or len(title) > 150 or len(description) > 6000:
        raise ValueError('Provide a title (1-150 characters) and description (1-6000 characters).')
    did = uuid.uuid4().hex
    draft = {'id': did, 'employee_id': employee_id, 'service_id': service_id, 'title': title,
             'description': description, 'created_at': now(), 'urgency': urgency}
    with connection() as db:
        db.execute('INSERT INTO drafts (id, employee_id, service_id, title, description, created_at, urgency) '
                   'VALUES (:id,:employee_id,:service_id,:title,:description,:created_at,:urgency)',
                   {**draft, 'urgency': urgency})
    return draft


def create_support_ticket(employee_id, draft_id, approved_draft_id=None):
    """Only the UI can supply the approval capability; it is never an LLM argument."""
    validate_employee(employee_id)
    if not approved_draft_id or approved_draft_id != draft_id:
        raise PermissionError('Ticket submission requires the employee confirmation button.')
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        draft = db.execute('SELECT * FROM drafts WHERE id=? AND employee_id=?', (draft_id, employee_id)).fetchone()
        if not draft:
            raise PermissionError('Draft not found for this employee.')
        submitted = db.execute('SELECT t.* FROM tickets t JOIN ticket_submissions s ON s.ticket_id=t.id WHERE s.draft_id=? AND t.employee_id=?', (draft_id, employee_id)).fetchone()
        if submitted:
            return {'ticket': dict(submitted), 'created': False}
        existing = db.execute("SELECT * FROM tickets WHERE employee_id=? AND service_id=? AND status!='resolved' ORDER BY created_at DESC LIMIT 1", (employee_id, draft['service_id'])).fetchone()
        if existing:
            db.execute('INSERT INTO ticket_submissions VALUES (?,?)', (draft_id, existing['id']))
            return {'ticket': dict(existing), 'created': False}
        incident = db.execute("SELECT id FROM incidents WHERE service_id=? AND stage!='resolved' LIMIT 1", (draft['service_id'],)).fetchone()
        tid, stamp = 'TKT-' + uuid.uuid4().hex[:8].upper(), now()
        db.execute('INSERT INTO tickets (id, employee_id, service_id, incident_id, title, description, status, '
                   'created_at, updated_at, draft_id, urgency, assignee) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                   (tid, employee_id, draft['service_id'], incident['id'] if incident else None, draft['title'],
                    draft['description'], 'open', stamp, stamp, draft_id, draft['urgency'], 'IT Service Desk'))
        db.execute('INSERT INTO ticket_submissions VALUES (?,?)', (draft_id, tid))
        db.execute('INSERT INTO ticket_updates (ticket_id, actor, kind, message, created_at) VALUES (?,?,?,?,?)',
                   (tid, 'Employee', 'created', 'Request submitted through the support portal.', stamp))
        return {'ticket': dict(db.execute('SELECT * FROM tickets WHERE id=?', (tid,)).fetchone()), 'created': True}


def revise_draft(employee_id, draft_id, service_id, title, description, urgency=None):
    """Apply the employee's form values; submitted drafts remain immutable on retry."""
    validate_employee(employee_id)
    validate_service(service_id)
    if urgency is not None:
        validate_urgency(urgency)
    title, description = title.strip(), description.strip()
    if not title or len(title) > 150 or not description or len(description) > 6000:
        raise ValueError('Provide an issue title (1–150 characters) and details (1–6,000 characters).')
    with connection() as db:
        db.execute('BEGIN IMMEDIATE')
        draft = db.execute('SELECT * FROM drafts WHERE id=? AND employee_id=?', (draft_id, employee_id)).fetchone()
        if not draft:
            raise PermissionError('Draft not found for this employee.')
        receipt = db.execute('SELECT ticket_id FROM ticket_submissions WHERE draft_id=?', (draft_id,)).fetchone()
        if not receipt:
            db.execute('UPDATE drafts SET service_id=?,title=?,description=?,urgency=? WHERE id=?',
                       (service_id, title, description, urgency or draft['urgency'], draft_id))
        revised = dict(db.execute('SELECT * FROM drafts WHERE id=?', (draft_id,)).fetchone())
        revised['submitted_ticket_id'] = receipt['ticket_id'] if receipt else None
        return revised


def update_ticket(ticket_id, status, actor='Support', note=''):
    if status not in TICKET_STATES:
        raise ValueError('Invalid ticket state.')
    stamp = now()
    with connection() as db:
        previous = db.execute('SELECT status FROM tickets WHERE id=?', (ticket_id,)).fetchone()
        cur = db.execute('UPDATE tickets SET status=?,updated_at=? WHERE id=?', (status, stamp, ticket_id))
        if not cur.rowcount:
            raise ValueError('Ticket not found.')
        message = (note or '').strip() or f"Status changed from {previous['status'].replace('_', ' ')} to {status.replace('_', ' ')}."
        db.execute('INSERT INTO ticket_updates (ticket_id, actor, kind, message, created_at) VALUES (?,?,?,?,?)',
                   (ticket_id, actor or 'Support', 'status', message[:1000], stamp))
    record_event('Tickets', 'update_ticket', detail=f'{ticket_id} · {status}')


def get_ticket(ticket_id, employee_id=None):
    with connection() as db:
        row = db.execute('SELECT * FROM tickets WHERE id=?', (ticket_id,)).fetchone()
        if not row or (employee_id and row['employee_id'] != employee_id):
            return None
        return dict(row)


def ticket_updates(ticket_id):
    with connection() as db:
        return [dict(row) for row in db.execute('SELECT * FROM ticket_updates WHERE ticket_id=? ORDER BY id DESC', (ticket_id,))]


def add_ticket_note(ticket_id, actor, message, kind='comment'):
    message = (message or '').strip()
    if not message:
        raise ValueError('Write a comment before posting.')
    if len(message) > 2000:
        raise ValueError('Keep comments under 2,000 characters.')
    stamp = now()
    with connection() as db:
        if not db.execute('SELECT 1 FROM tickets WHERE id=?', (ticket_id,)).fetchone():
            raise ValueError('Ticket not found.')
        db.execute('INSERT INTO ticket_updates (ticket_id, actor, kind, message, created_at) VALUES (?,?,?,?,?)',
                   (ticket_id, actor or 'Employee', kind, message, stamp))
        db.execute('UPDATE tickets SET updated_at=? WHERE id=?', (stamp, ticket_id))
