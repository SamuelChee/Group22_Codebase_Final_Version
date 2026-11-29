# T09: real MCP transport and revised simulated-ticket core

## Status and scope decision

Implemented and verified within the user-approved T09 boundary. This report
records the T09 completion state, before T10 started. The user subsequently
approved [T10 UI integration](T10-ticket-drafting-review.md); its separate
evidence supersedes the historical "not yet connected" statement below.
T02A/default-fallback rehearsal remains deferred and is not certified by this
provider-free local transport proof.

Readiness inspection found a mismatch: revised plan section 13.3 requires
`create_ticket(action_id, title, description, platform, evidence_refs,
corpus_version)`, whereas the existing portal exposes
`create_support_ticket(draft_id)`. The user explicitly approved aligning the
revised core contract in T09, preserving existing UI/approval guards, and leaving
new drafting/review UI and full workflow certification to T10/T11.

No `.env` credentials were inspected or changed; no provider call, approved
corpus transmission, or held-out-data access was needed.

## Implementation

- [mcp_server.py](../support/mcp_server.py) remains a separate local Python
  process using stdio. Its new `create_ticket` tool accepts exactly the six
  planned fields and returns a structured `ticket_id`, `status`, `created_at`,
  `action_id`, and `replayed` result. Existing tools remain available.
- [ticket_core.py](../support/ticket_core.py) validates explicit values without
  inventing platform/version/service/contact facts. Unknown platform/version
  are `null`; absent evidence is an explicit empty list. Each durable evidence
  reference contains `corpus_version`, `doc_id`, and `chunk_id`, and its version
  must match the ticket. Duplicate references, transient E-labels, extra fields,
  blank fields, invalid types, and overlength title/description are rejected.
- [store.py](../support/store.py) adds `mcp_tickets` idempotently. It stores a
  unique action ID, simulated ticket ID, employee scope, canonical complete
  reviewed payload JSON, payload SHA-256, status, and actual creation timestamp.
  Atomic lookup/insert uses `BEGIN IMMEDIATE`; a same-action/same-payload replay
  returns the existing result, while changed payload/employee conflicts fail.
- Creation requires the trusted local launcher to bind approval to the exact
  employee, action ID, and entire payload. `SUPPORT_APPROVED_TICKET` is a
  process-supplied snapshot digest, never an exposed tool argument. Missing,
  changed, or cross-employee approvals are denied. Existing legacy client
  launches now also remove inherited revised-tool approval, alongside their
  existing legacy approval scrubbing. No model is given native tool definitions.
- The new table is intentionally **separate from legacy portal tickets**.
  The revised payload has no legacy `service_id` or `draft_id`; manufacturing
  those or bypassing the existing confirmation guard would be incorrect.
  Existing portal forms/readers/creation guards remain unchanged. The new
  revised core is not yet connected to the employee UI. T10 must integrate
  drafting/review and clearly surface the appropriate resulting records;
  T11 must certify the complete workflow and persistent approval/retry state.
- `fastmcp==3.4.11` and `mcp==1.30.0` pin the actual installed implementation
  and SDK; these already match the repository lock file. Pydantic is declared
  directly for the new validated contract; installed 2.14.1 satisfies it.
  No dependency installation or environment upgrade was performed.

This is application-controlled, explicitly approved local simulation, **not**
autonomous model tool selection, production identity/RBAC, or a real help desk.
The digest is local application state, not a production authentication design.
Durable-reference structural checks do not prove source existence or relevance.

## Actual persisted transport proof

[smoke_mcp_transport.py](../scripts/smoke_mcp_transport.py) uses a small independent
JSON-RPC client over real child stdin/stdout, not in-memory transport or direct
Python tool calls. Each process runs the actual server with the pinned SDK.
Every stdout line is validated as an MCP JSON-RPC message and preserved;
stderr diagnostics are kept in a different file. Requests have a 45-second
response timeout. Shutdown closes stdin, waits for exit, and records the result;
a required forced kill or nonzero exit fails the proof.

The [actual report](T09-mcp-proof.json) records:

- Negotiated protocol **2025-11-25**.
- `initialize` and `notifications/initialized`, then real `tools/list`
  discovery of **seven tools**, including the exact revised six-field input
  schema with no approval argument.
- An unapproved `tools/call` returns an explicit tool error and leaves zero
  core tickets.
- A separately approved fictional snapshot creates exactly one simulated ticket:
  **`SIM-4296b4686012439f8b513615a1bd7317`**.
- Repeating that exact action returns the same ID with `replayed=true`.
  Changing the title under the original approval is denied.
- Closing the server and opening a fresh one still replays the same ticket.
- Independent SQLite readback matches the complete canonical approved payload
  and its hash. There is exactly **one `mcp_tickets` row and zero legacy
  `tickets` rows** in this isolated proof database.
- Child PIDs **4920**, **36992**, and **6164** all exit with code **0**, without
  forced shutdown. The driver awaits each actual child process rather than
  treating a disconnected UI or a PID print as proof of exit.

The retained local proof directory is `artifacts\t09-mcp-proof-001`; its
`transport.sqlite3`, three stdout JSONL files, and three stderr files remain
available. They are ignored runtime artifacts, not application defaults or
active knowledge bundles. The checked-in report retains discovery, input,
results, database row, commands/PIDs/exit status, and log locations.

All ticket content and reference IDs are **newly authored fictional fixtures**.
They are not represented as actual corpus documents, real employee incidents,
or retrieval correctness evidence. The driver forwards only an OS environment
allowlist plus explicit isolated configuration, not `.env` credentials, model
keys, tracing configuration, or inherited approval. It refuses to overwrite a
completed or partial proof; use new paths for an authorized reproduction.

## Tests and verification

- Initial focused run: **8 tests, one cleanup error** in 9.624 seconds.
  The proof driver used SQLite transaction context managers without explicit
  connection closure; Windows retained a temporary-database handle. Both
  readback connections now use `contextlib.closing`. The error was not hidden
  or worked around with ignored cleanup failures.
- Corrected focused/legacy group: **27 tests passed in 57.651 seconds**.
- Final related group: **68 tests passed in 125.063 seconds**, covering the new
  contract/real transport plus legacy MCP, ticket forms, tool boundary, UI,
  requests, validated chat, and versioned knowledge.
- Core tests cover exact persisted payload/returned shape, explicit unknown
  information, approval binding to every field and employee, rejection without
  approval, identical replay/basic conflict, durable references, input errors,
  and inherited approval scrubbing. The real transport test repeats the
  discovery/invocation/readback/shutdown proof in an isolated temporary database.
- Pylance reported empty diagnostics for ticket core, server, store, and
  assistant. The proof driver has only two unused context-manager parameter
  hints, no errors.

No external-model success, latency claim, fallback certification, source
entailment, or full T11 workflow certification follows from these checks.
Basic action replay and one fresh-server check are necessary T09 core
invariants, not a substitute for T11's edit/cancel/timeout/concurrency/crash
matrix or persistent reviewed-snapshot UI state.

See the [command/outcome record](T09-command-log.txt) for the initial console
encoding failure, all actual shell commands/results, exact temporary cleanup,
whitespace check, and preservation of the active v2 bundle and revised plan.

Final independent verification reopened all three retained protocol logs
(3/4/2 valid JSON-RPC messages), ran SQLite `quick_check`, and matched the
single persisted row to the report. The active v2 manifest hash, revised-plan
hash, tracked corpora, and lock file were unchanged; whitespace was clean.
Only the inspected leftover files from the first failed test were deleted,
then their empty directories. The actual proof database and logs remain.
