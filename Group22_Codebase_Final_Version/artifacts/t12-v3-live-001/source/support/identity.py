"""Username-only identity for the local portal, with persistent assigned profiles."""
import re
import secrets
import unicodedata
import uuid

from support import store

DEPARTMENTS = {
    'Finance': ['Financial Analyst', 'Accounts Specialist', 'Finance Manager'],
    'People & Culture': ['People Operations Specialist', 'HR Coordinator', 'Learning Advisor'],
    'Sales': ['Account Executive', 'Sales Operations Analyst', 'Customer Success Manager'],
    'Marketing': ['Marketing Specialist', 'Content Strategist', 'Campaign Manager'],
    'Operations': ['Operations Analyst', 'Project Coordinator', 'Business Operations Manager'],
    'Technology': ['Software Engineer', 'Business Systems Analyst', 'IT Support Specialist'],
}
OFFICES = ['Hong Kong', 'Singapore', 'London']


def normalize_username(username):
    value = ' '.join(unicodedata.normalize('NFKC', username).split())
    if not value or len(value) > 64 or not re.fullmatch(r'[\w .@+\-]+', value):
        raise ValueError('Enter a username of 1–64 letters, numbers, spaces, dots, underscores, @, +, or hyphens.')
    return value, value.casefold()


def _assigned_profile(username, key, employee_id=None, display_name=None):
    employee_id = employee_id or 'emp-' + uuid.uuid4().hex
    department = secrets.choice(list(DEPARTMENTS))
    local = re.sub(r'[^a-z0-9._-]+', '.', key).strip('.') or employee_id
    stamp = store.now()
    return {'id': employee_id, 'username': username, 'username_key': key,
            'display_name': display_name or re.sub(r'[._-]+', ' ', username).title(),
            'department': department, 'job_title': secrets.choice(DEPARTMENTS[department]),
            'office': secrets.choice(OFFICES), 'staff_id': 'CT-' + uuid.uuid4().hex[:10].upper(),
            'email': local + '@contoso.example', 'created_at': stamp, 'last_login_at': stamp}


def _insert(db, profile):
    db.execute('''INSERT INTO employee_profiles
      (id,username,username_key,display_name,department,job_title,office,staff_id,email,created_at,last_login_at)
      VALUES (:id,:username,:username_key,:display_name,:department,:job_title,:office,:staff_id,:email,:created_at,:last_login_at)''', profile)


def seed_profiles():
    """Keep the original sample employees and ticket owners addressable as alex/jamie."""
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        for employee_id, name in store.EMPLOYEES.items():
            username = employee_id.removeprefix('emp-')
            if not db.execute('SELECT 1 FROM employee_profiles WHERE id=?', (employee_id,)).fetchone():
                _insert(db, _assigned_profile(username, username, employee_id, name))


def sign_in(username):
    value, key = normalize_username(username)
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT * FROM employee_profiles WHERE username_key=?', (key,)).fetchone()
        created = row is None
        if created:
            profile = _assigned_profile(value, key)
            _insert(db, profile)
        else:
            profile = dict(row)
            profile['last_login_at'] = store.now()
            db.execute('UPDATE employee_profiles SET last_login_at=? WHERE id=?', (profile['last_login_at'], profile['id']))
    store.record_event('Identity', 'sign_in', detail='New profile created' if created else 'Stored profile restored')
    return profile


def get_profile(employee_id):
    with store.connection() as db:
        row = db.execute('SELECT * FROM employee_profiles WHERE id=?', (employee_id,)).fetchone()
    if not row:
        raise ValueError('Unknown employee.')
    return dict(row)


def employee_name(employee_id):
    return get_profile(employee_id)['display_name']
