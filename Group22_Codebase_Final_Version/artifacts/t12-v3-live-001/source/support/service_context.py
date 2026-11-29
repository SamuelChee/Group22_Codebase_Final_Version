"""Read-only, employee-scoped service snapshots; never a source of approval."""
import json
import re
import sqlite3
from contextlib import AsyncExitStack

from pydantic import BaseModel, ConfigDict, Field

from support import assistant, store

SERVICE_WORDS = {
    'vpn': r'\bvpn\b',
    'email': r'\b(?:email|e-mail|mail|outlook)\b',
    'wifi': r'\b(?:wi-?fi|wireless)\b',
    'printing': r'\b(?:print|printer|printers|printing)\b'}


def services_for(question: str) -> list[str]:
    return [service for service, pattern in SERVICE_WORDS.items() if re.search(pattern, question, re.I)]


class Incident(BaseModel):
    model_config = ConfigDict(strict=True, extra='ignore')
    id: str = Field(min_length=1)
    service_id: str
    title: str
    stage: str
    latest_update: str


class ServiceStatus(BaseModel):
    model_config = ConfigDict(strict=True, extra='ignore')
    id: str
    name: str
    health: str
    checked_at: str = Field(min_length=1)
    incident: Incident | None


class LegacyTicket(BaseModel):
    model_config = ConfigDict(strict=True, extra='ignore')
    id: str = Field(min_length=1)
    employee_id: str
    service_id: str
    title: str
    status: str
    incident_id: str | None


async def read(employee_id: str, question: str) -> dict:
    store.validate_employee(employee_id)
    service_ids = services_for(question)
    ticket_query = bool(re.search(r'\b(?:tickets?|requests?)\b', question, re.I))
    snapshot = {'checked_at': None, 'service_ids': service_ids, 'services': [],
                'tickets': [], 'enhanced_requests': [], 'trace': [], 'checked': False}
    if not service_ids and not ticket_query:
        return snapshot
    async with AsyncExitStack() as stack:
        client = assistant.client_for(employee_id)
        stack.push_async_callback(client.close)
        await stack.enter_async_context(client)
        for service_id in service_ids:
            data = await assistant.call(client, 'get_service_status', {'service_id': service_id}, snapshot['trace'])
            status = ServiceStatus.model_validate(data)
            if (status.id != service_id or status.health not in store.HEALTH
                    or (status.health == 'operational' and status.incident is not None)
                    or (status.health != 'operational' and status.incident is None)
                    or (status.incident and (status.incident.service_id != service_id
                                            or status.incident.stage not in store.STAGES
                                            or status.incident.stage == 'resolved'))):
                raise ValueError('MCP returned an inconsistent service snapshot.')
            snapshot['services'].append(status.model_dump())
        tickets = {}
        for service_id in service_ids or ['']:
            data = await assistant.call(client, 'find_existing_ticket', {'service_id': service_id}, snapshot['trace'])
            if not isinstance(data, list):
                raise ValueError('MCP ticket lookup must return a list.')
            for value in data:
                ticket = LegacyTicket.model_validate(value)
                if (ticket.employee_id != employee_id or ticket.service_id not in store.SERVICES
                        or ticket.status not in store.TICKET_STATES
                        or (service_id and ticket.service_id != service_id)):
                    raise ValueError('MCP returned a ticket outside the employee/service scope.')
                tickets[ticket.id] = ticket.model_dump(exclude={'employee_id'})
        snapshot['tickets'] = list(tickets.values())
    snapshot.update(checked=True, checked_at=store.now())
    with store.connection() as db:
        snapshot['enhanced_requests'] = [
            item for item in existing_requests(db, employee_id, question, include_all=not service_ids and ticket_query)
            if item['kind'] == 'enhanced']
    return snapshot


def existing_requests(db: sqlite3.Connection, employee_id: str, question: str, *,
                      exclude_action: str | None = None, include_all: bool = False) -> list[dict]:
    """Conservative service-level duplicate checks inside the caller's transaction."""
    store.validate_employee(employee_id)
    services = set(services_for(question))
    found = []
    for row in db.execute("SELECT id,service_id,title,status FROM tickets WHERE employee_id=? AND status!='resolved'",
                          (employee_id,)):
        if include_all or row['service_id'] in services:
            found.append({**dict(row), 'kind': 'service_desk'})
    drafts = db.execute(
        'SELECT d.id,d.state,d.data_json,d.ticket_id,t.status AS ticket_status,'
        't.ticket_id AS committed_ticket_id,t.payload_json AS ticket_payload '
        'FROM mcp_drafts d LEFT JOIN mcp_tickets t ON t.action_id=d.id AND t.employee_id=d.employee_id '
        "WHERE d.employee_id=? AND d.state!='CANCELLED'", (employee_id,))
    for row in drafts:
        if row['id'] == exclude_action:
            continue
        if not include_all and row['ticket_status'] in ('resolved', 'closed'):
            continue
        data = json.loads(row['data_json'])
        other_question = data['question']
        if (include_all or services.intersection(services_for(other_question))
                or question.strip().casefold() == other_question.strip().casefold()):
            title = json.loads(row['ticket_payload'])['title'] if row['ticket_payload'] else data['fields']['title']
            found.append({'id': row['committed_ticket_id'] or row['ticket_id'] or row['id'], 'title': title,
                          'status': row['ticket_status'] or row['state'], 'kind': 'enhanced'})
    if include_all:
        for row in db.execute(
                'SELECT t.ticket_id,t.payload_json,t.status FROM mcp_tickets t '
                'WHERE t.employee_id=? AND NOT EXISTS '
                '(SELECT 1 FROM mcp_drafts d WHERE d.id=t.action_id AND d.employee_id=t.employee_id)',
                (employee_id,)):
            found.append({'id': row['ticket_id'], 'title': json.loads(row['payload_json'])['title'],
                          'status': row['status'], 'kind': 'enhanced'})
    return found


class ExistingRequestError(ValueError):
    def __init__(self, requests: list[dict]):
        super().__init__('An open ticket or saved request already covers this service/question. Open My requests.')
        self.requests = requests
