"""Persistent editorial content shared by the portal and retrieval tools."""
import uuid
from datetime import datetime, timezone
from urllib.parse import urlparse

from support import store

SEED_ARTICLES = [
    ('vpn.md', 'Connect to the Contoso VPN', 'Stay connected when working away from the office. Find checks for connection and MFA issues.', 'Remote access'),
    ('email.md', 'Get your email moving again', 'Troubleshoot sending, receiving, and sign-in issues in your company email.', 'Email & access'),
    ('mfa.md', 'Keep your account secure with MFA', 'Know what to check when a prompt does not arrive or you have changed phones.', 'Account security'),
    ('wifi.md', 'Connect to office Wi-Fi', 'Get connected to the office network and narrow down connectivity problems.', 'Connectivity'),
    ('printing.md', 'Troubleshoot an office printer', 'Check the printer, network connection, and queue before requesting IT assistance.', 'Workplace technology'),
]


def seed_content():
    """Import bundled records once. Subsequent starts never overwrite editorial changes."""
    stamp = store.now()
    with store.connection() as db:
        for i, (source, title, summary, topic) in enumerate(SEED_ARTICLES):
            path = store.ROOT / 'knowledge' / source
            if path.is_file():
                db.execute('INSERT OR IGNORE INTO knowledge VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                           ('KB-' + source.removesuffix('.md'), source, title, summary, path.read_text(encoding='utf-8'), topic,
                            'internal', '', 1, int(i < 3), int(i >= 2), i, stamp, stamp))
        notices = [
            ('wifi-maintenance', 'Scheduled Wi-Fi maintenance · Sunday, 1 November', 'Office Wi-Fi maintenance is planned for 01:00–05:00 HKT on 1 November. Brief interruptions may occur. Remote VPN access is unaffected.'),
            ('mfa-security', 'Protect your account: recognise suspicious MFA prompts', 'Approve sign-in requests only when you are signing in. If an unexpected prompt appears, deny it and contact IT. Never share a password or verification code.'),
            ('portal-welcome', 'Your IT support portal is here', 'Search the knowledge base, speak with the IT assistant, and track your requests from one place.'),
        ]
        for aid, title, body in notices:
            db.execute('INSERT OR IGNORE INTO announcements VALUES (?,?,?,?,?,?)', (aid, title, body, 1, stamp, stamp))


def list_announcements(include_unpublished=False):
    with store.connection() as db:
        return [dict(r) for r in db.execute('SELECT * FROM announcements WHERE (? OR published=1) ORDER BY updated_at DESC,rowid DESC', (include_unpublished,))]


def save_announcement(title, body, published=True, announcement_id=None):
    title, body = title.strip(), body.strip()
    if not title or len(title) > 180 or not body or len(body) > 12000:
        raise ValueError('Provide a title (1–180 characters) and announcement (1–12,000 characters).')
    aid, stamp = announcement_id or 'ANN-' + uuid.uuid4().hex[:10], datetime.now(timezone.utc).isoformat(timespec='microseconds')
    with store.connection() as db:
        if announcement_id:
            cur = db.execute('UPDATE announcements SET title=?,body=?,published=?,updated_at=? WHERE id=?', (title, body, int(published), stamp, aid))
            if not cur.rowcount:
                raise ValueError('Announcement not found.')
        else:
            db.execute('INSERT INTO announcements VALUES (?,?,?,?,?,?)', (aid, title, body, int(published), stamp, stamp))
    store.record_event('Content', 'save_announcement', detail=f'{aid} · {"published" if published else "draft"}')
    return aid


def list_articles(audience='internal', include_unpublished=False):
    if audience not in ('public', 'internal'):
        raise ValueError('Audience must be public or internal.')
    with store.connection() as db:
        return [dict(r) for r in db.execute('SELECT * FROM knowledge WHERE (? OR published=1) AND (?=\'internal\' OR visibility=\'public\') ORDER BY sort_order,source', (include_unpublished, audience))]


def save_article(title, summary, body, topic='IT support', visibility='internal', origin_url='',
                 published=True, recommended=False, featured=False, article_id=None):
    title, summary, body, topic, origin_url = (v.strip() for v in (title, summary, body, topic, origin_url))
    if not title or len(title) > 180 or not body or len(body) > 150000:
        raise ValueError('Provide a title (1–180 characters) and knowledge text (1–150,000 characters).')
    if len(summary) > 500 or not topic or len(topic) > 100:
        raise ValueError('Provide a topic (1–100 characters) and summary of up to 500 characters.')
    if visibility not in ('public', 'internal'):
        raise ValueError('Visibility must be public or internal.')
    if origin_url and (urlparse(origin_url).scheme not in ('http', 'https') or not urlparse(origin_url).netloc):
        raise ValueError('Source URL must be an HTTP(S) URL. It is recorded for attribution, not fetched.')
    kid, stamp = article_id or 'KB-' + uuid.uuid4().hex[:10], datetime.now(timezone.utc).isoformat(timespec='microseconds')
    with store.connection() as db:
        if article_id:
            cur = db.execute('UPDATE knowledge SET title=?,summary=?,body=?,topic=?,visibility=?,origin_url=?,published=?,recommended=?,featured=?,updated_at=? WHERE id=?',
                             (title, summary, body, topic, visibility, origin_url, int(published), int(recommended), int(featured), stamp, kid))
            if not cur.rowcount:
                raise ValueError('Article not found.')
        else:
            db.execute('INSERT INTO knowledge VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                       (kid, kid + '.md', title, summary, body, topic, visibility, origin_url, int(published), int(recommended), int(featured), 100, stamp, stamp))
    store.record_event('Knowledge', 'save_article', detail=f'{kid} · {visibility} · {"published" if published else "draft"}')
    return kid


def promoted_articles(flag):
    if flag not in ('recommended', 'featured'):
        raise ValueError('Unknown promotion.')
    return sorted([a for a in list_articles() if a[flag]], key=lambda a: (a['updated_at'], -a['sort_order']), reverse=True)
