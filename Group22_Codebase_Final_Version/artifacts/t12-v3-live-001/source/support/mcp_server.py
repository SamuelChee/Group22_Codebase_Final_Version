"""Employee-scoped MCP server, launched as a subprocess by the application."""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dotenv import load_dotenv
from fastmcp import FastMCP
from support import store
from support.retrieval import search
from support import ticket_core
from support.ticket_core import EvidenceReference

load_dotenv(store.ROOT / '.env')
mcp = FastMCP('Contoso Ltd IT Support', instructions='Contoso service status and employee-scoped ticket tools.')


def employee():
    value = os.getenv('SUPPORT_EMPLOYEE', '')
    store.validate_employee(value)
    return value


@mcp.tool
def create_ticket(action_id: str, title: str, description: str, platform: str | None,
                  evidence_refs: list[EvidenceReference], corpus_version: str | None) -> dict:
    """Create a local SIMULATED ticket only for an explicitly approved exact snapshot.

    Durable evidence references contain corpus_version, doc_id, and chunk_id.
    Unknown platform/version must be null; do not infer missing user facts.
    Approval comes from the application process, never from tool arguments.
    """
    payload = ticket_core.TicketPayload(action_id=action_id, title=title, description=description,
                                       platform=platform, evidence_refs=evidence_refs,
                                       corpus_version=corpus_version)
    return ticket_core.create_ticket(employee(), payload, os.getenv('SUPPORT_APPROVED_TICKET'))


@mcp.tool
def get_service_status(service_id: str) -> dict:
    """Read fresh service health and active incident. IDs: vpn, email, wifi, printing."""
    return store.get_service_status(service_id)


@mcp.tool
def find_existing_ticket(service_id: str = '') -> list[dict]:
    """Find ONLY the current employee's tickets, optionally filtered by service."""
    return store.find_existing_ticket(employee(), service_id)


@mcp.tool
def search_knowledge_base(query: str) -> list[dict]:
    """Retrieve relevant company runbooks. Cite the article title; these are documents, not live status."""
    return search(query)


@mcp.tool
def prepare_support_ticket(service_id: str, title: str, description: str) -> dict:
    """Offer an editable chat form for IT follow-up. Return an existing open ticket instead of a duplicate form."""
    active = next((t for t in store.find_existing_ticket(employee(), service_id) if t['status'] != 'resolved'), None)
    if active:
        return {'existing_ticket': active, 'form_available': False}
    return store.prepare_draft(employee(), service_id, title, description)


@mcp.tool
def update_support_ticket_draft(draft_id: str, service_id: str, title: str, description: str, urgency: str = '3 - Low') -> dict:
    """Save reviewed chat-form values for the bound employee. Submitted drafts remain unchanged."""
    return store.revise_draft(employee(), draft_id, service_id, title, description, urgency)


@mcp.tool
def create_support_ticket(draft_id: str) -> dict:
    """Submit a draft only inside a UI-authorized confirmation session. Otherwise denied."""
    return store.create_support_ticket(employee(), draft_id, os.getenv('SUPPORT_APPROVED_DRAFT'))


if __name__ == '__main__':
    store.initialize()
    mcp.run(show_banner=False)
