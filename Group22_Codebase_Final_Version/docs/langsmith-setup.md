# LangSmith: Enhanced synthetic-demo tracing

## Scope and implementation choice

Enhanced tracing is optional, off by default, and intended only for approved
synthetic presentation inputs. It uses explicit application spans rather than
automatic LangChain callbacks: application-controlled retrieval, MCP reads and
human ticket actions need to be visible even though the model cannot invoke tools.

The installed SDK is LangSmith 0.14.12, matching the lock file. The minimum in
the dependency manifest now matches the SDK features used here.

**Full-content traces leave the machine.** They contain employee-entered questions,
exact model prompts, supplied passages, raw model content, published-service and
scoped request results, drafted fields, and human-reviewed ticket payloads.
Never use real employee records, credentials, passwords, MFA codes or confidential
documents in this mode. Synthetic corpus provenance does not make arbitrary
future user input safe. No filtering can guarantee that full-content input is
non-sensitive.

No model configuration dictionaries, API keys, approval digests, environment
dumps, filesystem attachments or raw exception messages are explicitly exported.
Application and model failure codes/types are recorded instead of exception text.
Existing local tool traces and persisted ticket state are not replaced.

## 1. Configure privately

Create a LangSmith workspace and API key at <https://smith.langchain.com>.
Do not paste the key into chat or commit it. Use a separate presentation project.

Add these settings privately to the existing `.env`; do not overwrite unrelated
model, database or knowledge-version settings:

```dotenv
SMARTIT_ENHANCED_TRACING=true
OBSERVABILITY_PROVIDER=none
LANGSMITH_API_KEY=
LANGSMITH_PROJECT=smartit-enhanced-demo
LANGSMITH_ENDPOINT=https://api.smith.langchain.com
LANGSMITH_WORKSPACE_ID=
```

Fill in the key locally. The workspace ID is optional unless the key requires it.
Use `https://eu.api.smith.langchain.com` for EU cloud, or the HTTPS endpoint of
your deployment. Endpoints containing embedded credentials, query parameters or
fragments are rejected.

### Switch rules

- `SMARTIT_ENHANCED_TRACING=true` (or `1`) enables Enhanced export.
- False, zero, empty or absent means disabled.
- **`LANGCHAIN_TRACING=false` overrides everything and disables Enhanced export.**
- Leave `LANGCHAIN_TRACING` unset when enabling. `LANGCHAIN_TRACING=true` selects
  the removed SDK V1 tracer and raises in current LangChain.
- `LANGSMITH_TRACING` / `LANGCHAIN_TRACING_V2` do not enable Enhanced export.
  Enhanced explicitly suppresses automatic SDK tracing and exports only its own spans.
- Keep `OBSERVABILITY_PROVIDER=none` for Enhanced-only tracing. The pre-existing
  legacy POC integration uses that independent setting; it is not upgraded here.
- No per-request environment rewriting is used.

Restart the app after changing `.env`:

```powershell
.\run.ps1
```

## 2. What appears in the dashboard

One completed support turn produces a tree like:

```text
enhanced_support_turn
  check_services                 only when an employee is bound
    get_service_status           actual MCP arguments and result
    find_existing_ticket         actual MCP arguments and result
  retrieve                       version-pinned, bounded supplied passages
  generate
    answer_model                 exact messages, raw content, token counts
  validate                       contract status and validation failure code
```

Multiple services produce multiple real read spans, in application order.
Unrecognized service/request keywords can produce a checked-services node with
no MCP calls. Read failure prevents subsequent retrieval/generation. Generation
failure prevents validation, matching the bounded graph.

The root records model/retriever/profile/version identity, context ledger,
phase timings, validated answer and local service snapshot. The retrieval node
shows passages **after the context budget**, not a claim that every corpus chunk
was sent. LLM token counts are included only when the provider supplies them;
there is no invented token count, cost estimate or semantic correctness score.

Human actions produce separate roots across Streamlit reruns:

| Root | Visible operation |
| --- | --- |
| `enhanced_prepare_draft` | Saved-draft preparation, pinned sources, draft-model messages and draft result |
| `enhanced_save_review` | User-edited fields saved for read-only review; no ticket creation |
| `enhanced_edit_draft` | Review invalidated and editable draft restored |
| `enhanced_cancel_draft` | Cancellation without submission |
| `enhanced_confirm_ticket` | Exact reviewed snapshot, actual `create_ticket` arguments and receipt |
| `enhanced_recover_submission` | Explicit same-action replay/recovery and actual MCP receipt |

Ticket workflow spans also include events for successfully persisted states
(`DRAFT`, `REVIEW_READY`, `SUBMITTING`, `RETRYABLE`, `CREATED`, cancellation/edit).
Saving review records the constructed exact payload, not an approval digest.
Developer Knowledge versions actions have separate `enhanced_build_knowledge`,
`enhanced_activate_knowledge` (including rollback), and `enhanced_inspect_knowledge`
roots. Builds still do not activate, and activation still does not generate an answer.

Preparing a draft includes the originating saved response, including its chat
trace reference when available. Subsequent actions carry the saved action ID or
snapshot. They are not represented as autonomous LLM tool calls or as one
continuous agent run across human think time. Invalid/refused drafting is still
blocked by the application.

## 3. Presentation walkthrough

1. Use Enhanced mode and approved synthetic inputs only.
2. In **Development** presentation, open the **LangSmith tracing** expander in Get support. It shows a full-content
   warning, configured project and export counts. This is not a remote health probe.
3. Submit a document-grounded request naming a supported service.
4. After the answer completes, refresh tracing status. Follow **Open this trace
   in LangSmith** from the response, or open the named project in LangSmith.
5. Inspect tool arguments/results, supplied passages, exact model messages,
   raw output, and the separate validated result.
6. Explicitly draft a ticket, then edit/save review and confirm the exact payload.
   Inspect the separate action roots and `create_ticket` receipt.
7. Optionally demonstrate a refusal or deliberately malformed output using an
   approved test fixture. The trace must show failure, not a substituted success.
8. Disable tracing afterward and restart.

The latest delivered link/status also appears in My requests and the Developer
console in Development presentation. **Demo hides every LangSmith panel**, including
warnings, refresh controls and response trace links. This is presentation-only:
configured background export continues, and the external LangSmith dashboard
remains usable. Switch to Development to inspect local export warnings/status.
Each panel has a distinct refresh key so multiple panels can coexist.
Link resolution happens on the exporter thread; page rendering and
refresh never make a LangSmith request. Counts/status are process-local and shared
across sessions, not employee-private audit history.

## 4. Failure and shutdown behavior

- Completed traces enter a queue of at most 16 operations.
- All SDK client construction, HTTP export and trace-link resolution occur on a
  daemon worker, never on the chat/ticket/UI request thread.
- Each HTTP connection/read timeout is one second; transport retries are disabled.
- After accepted writes, run lookup retries only HTTP 404 up to three times,
  waiting one, two and four seconds on the worker (four reads total).
  This allows for query-indexing delay without resubmitting any trace, model
  request or ticket action. Other lookup failures are not retried.
- After failure, the exporter drops queued traces during a ten-second cooldown.
  A later operation can attempt delivery again; it never re-executes chat or tickets.
- Queue overflow, missing configuration, SDK setup failure, export failure and
  link-resolution failure produce warnings. Export errors omit raw exception text.
- A partially exported tree may be incomplete. There is no cloud-delivery guarantee.
- There is no foreground flush, readiness gate or wait on shutdown. Pending traces
  can be lost on process exit. The dashboard appears after completed operations,
  not during token generation.
- Ticket idempotency, approvals, recovery and local persistence remain authoritative.
  A tracing failure must never cause a ticket retry or change its saved state.

## 5. Verification and troubleshooting

Developer component checks inspect configuration/local exporter status only.
They do not send a cloud test trace.

| Symptom | Check |
| --- | --- |
| No tracing UI | Demo hides it intentionally; otherwise check the Enhanced switch and `LANGCHAIN_TRACING=false` override |
| Missing-key warning | Configure `LANGSMITH_API_KEY` privately, then restart |
| Removed V1 tracer error | Unset `LANGCHAIN_TRACING`; enable the Enhanced switch instead |
| Export warning / dropped count | Key, endpoint, workspace, network or queue failure; chat/tickets remain usable |
| HTTP 401 | API key rejected; verify the key and its regional endpoint |
| HTTP 403 | Access denied; check API-key permissions, workspace access and regional endpoint. A longer timeout will not fix this |
| HTTP 400 / 413 | Rejected trace schema/configuration or oversized payload |
| HTTP 429 | Rate limit or quota; check LangSmith usage limits |
| Wrong project | Compare `LANGSMITH_PROJECT` with the project being viewed |
| Sent count but no link | Trace submission was accepted; lookup may still be waiting for indexing. After bounded retries fail, inspect the project manually |
| Incomplete / missing final traces | Partial delivery, cooldown, queue overflow or process exit |
| No evaluation traces | Intentional: development runners do not start Enhanced presentation roots |

Local tests cover opt-in/off-switch behavior, exact payloads and tree structure,
native automatic-trace suppression, failures/cancellation, real stdio service
reads and simulated ticket confirmation/replay, UI status, and blocked-network
isolation. No actual LangSmith upload or live model generation was performed
during implementation. Workspace delivery and exact dashboard rendering still
require a privately configured, bounded synthetic cloud smoke test.

Implementation validation: a broader 122-test run passed, followed by a final
93-test tracing/Enhanced/UI regression run with a clean whitespace check. These
suites overlap; the counts are not unique-case totals. The command log retains
the initial V1-switch failure, corrected SDK fixture expectation and intermediate
whitespace failure rather than hiding them.

Subsequent user-authorized connectivity diagnosis received HTTP 403 for both
minimal synthetic trace creation and project-list access. No trace was accepted
and no prompts, documents, employee records or ticket data were sent by those
checks. Safe export warnings now expose HTTP status and fixed guidance without
server response bodies, exception messages or credentials. Workspace delivery
was unverified at that point.

A subsequent authorized minimal synthetic check verified workspace access,
accepted trace submission, run retrieval and dashboard-link resolution.
The first two run reads returned HTTP 404; the third succeeded at 4.938 seconds
and link resolution completed at 5.108 seconds. This reproduces a read-after-write
indexing delay, not a wrong endpoint. The exporter now tolerates that delay with
bounded background-only reads; a persistent failure still produces an explicit
warning. No support content or live model calls were used in this check.

The patched application exporter was also verified with one minimal synthetic
trace: submission and dashboard link both succeeded in 4.461 seconds, with no
warning or dropped trace. All 37 tracing tests passed, including transient and
persistent 404, worker-only waits and non-404 failures without retry.
