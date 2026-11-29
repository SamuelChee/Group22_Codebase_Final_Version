"""Add a small set of fictional Contoso requests once, without resetting records."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from support import store


def seed():
    store.initialize()
    samples = [
        ('emp-alex', 'printing', 'Floor 3 printer is offline', 'The west-wing printer shows offline. Office Wi-Fi works and reconnecting the printer queue did not resolve the issue.', 'in_progress'),
        ('emp-jamie', 'email', 'Email sending issue', 'Messages remained in the outbox. IT helped reconnect the desktop mail application; sending is now working.', 'resolved'),
    ]
    for employee, service, title, description, status in samples:
        if any(t['title'] == title for t in store.find_existing_ticket(employee)):
            continue
        draft = store.prepare_draft(employee, service, title, description)
        result = store.create_support_ticket(employee, draft['id'], draft['id'])
        if result['created']:
            store.update_ticket(result['ticket']['id'], status)


if __name__ == '__main__':
    seed()
    print('Contoso sample requests are ready.')
