"""Derived 90-day service history for the status page.

The portal does not run infrastructure monitoring. The bars and uptime figures
are derived from published incident history, so they reflect what support staff
communicated rather than raw telemetry.
"""
from datetime import datetime, timedelta, timezone

from support import store

STATE_LABELS = {'operational': 'Operational', 'degraded': 'Degraded performance',
                'major_outage': 'Major outage'}
STATE_RANK = {'operational': 0, 'degraded': 1, 'major_outage': 2}


def format_time(value):
    try:
        return datetime.fromisoformat(value).strftime('%d %b %Y · %H:%M UTC')
    except (TypeError, ValueError):
        return value or ''


def _date(value):
    return datetime.fromisoformat(value).astimezone(timezone.utc).date()


def _state(stage):
    if stage in ('investigating', 'identified'):
        return 'major_outage'
    if stage == 'monitoring':
        return 'degraded'
    return 'operational'


def _incident_state_on(updates, day):
    same_day = [update for update in updates if _date(update['created_at']) == day]
    if same_day:
        worst = max(same_day, key=lambda update: STATE_RANK.get(_state(update['stage']), 0))
        return _state(worst['stage'])
    prior = [update for update in updates if _date(update['created_at']) < day]
    return _state(prior[-1]['stage']) if prior else 'operational'


def daily_history(days=90):
    """Return per-service daily states, uptime, and incident counts."""
    today = datetime.now(timezone.utc).date()
    start = today - timedelta(days=days - 1)
    grouped = {}
    for incident in store.incident_history():
        updates = sorted(incident['updates'], key=lambda update: update['created_at'])
        if updates and _date(updates[0]['created_at']) >= start:
            grouped.setdefault(incident['service_id'], []).append((incident, updates))
        elif not updates and _date(incident['created_at']) >= start:
            grouped.setdefault(incident['service_id'], []).append((incident, updates))
    services = {service['id']: service for service in store.list_services()}
    result = {}
    for sid, name in store.SERVICES.items():
        rows = []
        for offset in range(days):
            day = start + timedelta(days=offset)
            state = 'operational'
            for _incident, updates in grouped.get(sid, []):
                candidate = _incident_state_on(updates, day)
                if STATE_RANK[candidate] > STATE_RANK[state]:
                    state = candidate
            rows.append({'date': day, 'state': state})
        operational = sum(1 for row in rows if row['state'] == 'operational')
        result[sid] = {'id': sid, 'name': name, 'days': rows,
                       'uptime': round(100.0 * operational / days, 2),
                       'incidents': len(grouped.get(sid, [])),
                       'health': services[sid]['health'],
                       'updated_at': services[sid]['updated_at']}
    return result


def overall():
    """Current aggregate state for the banner."""
    services = store.list_services()
    affected = [service for service in services if service['health'] != 'operational']
    level = 'operational'
    if any(service['health'] == 'major_outage' for service in affected):
        level = 'major_outage'
    elif affected:
        level = 'degraded'
    latest = ''
    if affected:
        incident = affected[0].get('incident')
        latest = (incident or {}).get('latest_update', '')
    return {'level': level, 'affected': affected, 'latest': latest, 'services': services}
