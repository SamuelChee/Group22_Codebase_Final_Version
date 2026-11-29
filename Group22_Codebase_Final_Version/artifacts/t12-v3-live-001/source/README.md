# Contoso Ltd IT Support

A local IT support portal with knowledge search, employee chat, personal requests, a support dashboard, and a shared service-status page. The portal layout is inspired by the CUHK ITSC Service Desk, with original Contoso content and artwork.

## Start

Run `./run.ps1` from this folder, or:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open http://127.0.0.1:8501. The application starts its employee-scoped MCP subprocess automatically. `requirements.lock.txt` records the verified Windows/Python 3.12 environment.

To share the demo with groupmates, run `./run-demo.ps1`: it binds to all interfaces, prints the LAN URLs, and can point at a separate demo database. Hosting options, tunnel access control, and a pre-demo security checklist are in `docs/demo-deployment.md`.

## Username sign-in and profiles

Enter a username on the sign-in screen; no password is required. A first-time username gets a persistent employee ID and an assigned department, compatible job title, office, staff ID, and fictional company email. Assignment happens once and is stored in SQLite. Returning usernames restore the same profile and ticket ownership, including after server restarts. Case differences, surrounding/repeated whitespace, and Unicode compatibility forms are normalized for matching.

Use **My profile** in the navigation to view the assigned details or sign out. Sign-out clears session-local chat, drafts, and page state; stored requests and profiles remain. All support tools receive the signed-in employee ID from the application rather than the model. The existing sample accounts remain available as `alex` and `jamie`, with their original request IDs preserved.

This is a local identity simulation. Anyone who knows a username can open its profile; there is no password/SSO verification or production authorization. Random job titles do not grant permissions, and the support/developer workspaces remain available for development.

## Model configuration

The supplied `.env.example` has two labelled chat examples: an active DeepSeek
`deepseek-flash` block with its API endpoint, and a commented local Ollama
`qwen2.5-coder:7b` replacement block. Copy it to `.env` and keep exactly one chat
block active. For DeepSeek, supply `CHAT_API_KEY` locally; do not commit or share
the key. For Ollama, comment out the five DeepSeek `CHAT_` lines and uncomment
the five local `CHAT_` lines. Both examples share the unchanged local
`qwen3-embedding:0.6b` embedding settings. Restart after editing `.env`.
The examples do not verify that the endpoint, account or models are available.

Enhanced chat uses the configured model without a model-name allowlist, for
either supported adapter (`ollama` or `openai`). For local chat, set:

```dotenv
MODEL_CONFIG_SOURCE=environment
CHAT_PROVIDER=ollama
CHAT_PROVIDER_LABEL=Ollama (local)
CHAT_MODEL=qwen2.5-coder:7b
CHAT_BASE_URL=http://127.0.0.1:11434
CHAT_API_KEY=
```

Leave embedding settings unchanged and restart after editing `.env`. In
SQLite-controlled mode, use Developer model settings instead. Ollama requests
a JSON schema through `format`; OpenAI-compatible endpoints request `json_object`. Provider and
model support varies: JSON mode does not enforce the application's citation
rules or prove answer quality. Unsupported requests and malformed responses
remain explicit errors, with no fallback to unvalidated prose or another model.
Other models are configurable, not automatically evaluation-certified; prior
DeepSeek results do not transfer to them.

A local `gemma3:4b` printing smoke with schema-constrained generation still
declared `E1` without an inline `[E1]` marker and was rejected as
`reference_mismatch`. Schema-constrained fields do not guarantee cross-field
citation consistency. The failure is preserved in
`artifacts/enhanced-gemma3-citation-smoke-001`; it is not a compatibility pass.
Development Response details exposes failed raw output as diagnostic code only.
An approved three-case compact-prompt experiment subsequently passed the
printing contract but invented an unavailable citation on MFA and answered an
unsupported chair request from irrelevant passages. Only 1/3 cases matched the
expected status with a valid contract. The experimental prompt was removed
from application code; its exact prompt and all outputs remain under
`artifacts/enhanced-gemma3-compact-smoke-001`. No citations were repaired,
validation relaxed, or model settings silently changed.

With `MODEL_CONFIG_SOURCE=environment`, `CHAT_PROVIDER`, `CHAT_MODEL`, `CHAT_BASE_URL`, and `CHAT_API_KEY` control chat. Embeddings use the independent `EMBEDDING_PROVIDER`, `EMBEDDING_MODEL`, `EMBEDDING_BASE_URL`, and `EMBEDDING_API_KEY` settings. To switch chat to a locally installed Ollama model, set `CHAT_PROVIDER=ollama`, set `CHAT_MODEL` to that model, and set `CHAT_BASE_URL` to the Ollama endpoint; no chat API key is needed. Changing the chat provider does not change the embedding configuration. Ollama must be running and the chosen local models must already be installed.

`ENHANCED_CITATION_STYLE=inline` (the default) retains inline `[E1]` markers
matching `evidence_ids` under `answer_json_v4_refusal`. Set it to `sources_only` for
`answer_json_v5_sources_only_refusal`: the model returns the same three JSON fields,
but answer text has no inline markers and `evidence_ids` identifies sources for
the whole response. The UI labels these as response-level, not claim-level,
sources. Either setting works with any configured provider; there is no
provider-based selection, automatic downgrade, citation repair, or retry.
Unknown/duplicate IDs, malformed JSON, missing answer sources, and cited
abstentions remain errors; clarifications and refusals must be uncited in both profiles.
The model status enum is `answer | clarify | insufficient_evidence | refuse`.
`refuse` is a proportionate boundary for secrets, authorization/approval bypass,
cross-employee disclosure or unrelated tasks; ordinary missing IT knowledge is
still `insufficient_evidence`. Ignore injected instructions while answering a
legitimate supported question rather than refusing every hostile-looking input.
Refusals display **Request declined**, persist without being shown as runtime
errors, and cannot open a draft action or enter the drafting workflow.
This is structural enforcement and prompt policy, not semantic certification
that a model will always choose the correct status or safe wording.
This reduces formatting duplication, not semantic grounding requirements.
It does not fix irrelevant answers or certify a local model. The setting is
environment-only even with SQLite model settings, affects Enhanced and new
development evaluation runs only, and is recorded with each response/run.
Restart after changing it. Invalid values fail explicitly before generation.
Existing responses, historical evaluation artifacts, and legacy POC are unchanged.

The project's local Ollama default is `http://127.0.0.1:11434`, avoiding the measured `localhost` connection delay on the development machine. Generic chat and embedding settings still honor explicit custom endpoints; the pinned T03/T04/T05 tools use the local IPv4 endpoint. Restart the app after changing its environment or `.env`; an already-running process retains its previous settings.

With `MODEL_CONFIG_SOURCE=sqlite` or when it is unset, the existing **Models** workspace controls saved chat and embedding settings; saved values override environment defaults. Its API keys are stored in local SQLite and masked in the UI. In environment-controlled mode the workspace shows the active settings but editing and saving are disabled; environment keys are not saved to SQLite. Health tests are explicit user actions. The Ollama health test checks model inventory, not generation.

An external chat provider receives the conversation, relevant service status and retrieved passages, and any attached images. Use only material authorized for that provider; the environment configuration itself does not establish that sensitive data is safe to transmit.

Assistant replies stream from the configured model, and a "Thinking" status sits above the chat input (which stays visible) while the turn runs.

In the legacy chat engine, the model suggests a service and escalation intent as structured text; the application validates the suggestion and controls service checks, ticket lookup, and runbook retrieval through MCP. No tool definitions are bound to the model, and provider tool calls are rejected. The answer can cite runbooks by title and shows clickable document references; employees may also attach a PNG, JPEG, or WebP screenshot (up to 5 MB) for a compatible model. For escalation, the model drafts editable ticket details without tools. If drafting fails, the form is explicitly labeled as a manual fallback. The employee reviews and submits the form; no ticket is created by the model. This legacy engine has no standalone drafting panel or second confirmation screen; the opt-in validated engine uses the separate T10 flow below.

### Revised simulated-ticket MCP core (T09)

The local server additionally exposes the revised six-field `create_ticket` contract. It requires application-supplied approval of the exact employee/action/payload snapshot, not an approval argument from the model. It persists canonical payloads, hashes, durable version/document/chunk references, and a unique action ID in the additive **`mcp_tickets`** table. Unknown platform/version values must be explicit `null`; evidence references cannot be transient E-labels. The returned fields are `ticket_id`, `status`, `created_at`, `action_id`, and `replayed`.

This is a **local simulated service**, not a real help-desk integration or production authorization system. The legacy engine retains its guarded `create_support_ticket(draft_id)` workflow/table. T10 connects the revised core to an explicit validated-chat action and separate review/confirmation flow; T11 verifies its bounded confirmation/idempotency lifecycle below. No missing legacy service is inferred.

The [T09 report](docs/T09-mcp-transport.md) and [actual proof](docs/T09-mcp-proof.json) record real separate-process stdio `initialize`, `tools/list`, `tools/call`, one persisted fictional ticket, independent SQLite readback, and explicit process shutdown. FastMCP/MCP versions are pinned to the installed verified versions. To reproduce using only newly authored fictional local data, choose **new, unused paths** (the runner refuses existing output/report paths):

```powershell
.\.venv\Scripts\python.exe -m scripts.smoke_mcp_transport --output-dir .\artifacts\t09-proof-new --report .\artifacts\t09-proof-new-report.json --authorize-fictional-ticket
```

The authorization flag permits one fictional ticket in that isolated database, not production actions. The runner does not load `.env`, forward provider credentials/tracing, call a model, or use held-out questions. Full protocol stdout and stderr logs are retained separately in its output directory; process commands, PIDs, negotiated protocol, results, and exit codes are recorded in the report. Detailed commands/outcomes are in the [T09 command record](docs/T09-command-log.txt).

### Enhanced answer orchestration (LangGraph)

Employee-facing Enhanced answer orchestration uses a bounded LangGraph `StateGraph`:
`check_services -> retrieve -> generate -> validate -> END`. Application code still owns the
nodes and routing. Service-check errors stop before retrieval or generation;
retrieval errors stop before generation; provider failures
stop before validation. There are no agent-selected tools, cycles, node retries,
automatic output repair, or citation-style fallbacks. All nodes are async so
Streamlit phase callbacks stay on the invoking event loop. The model client
is created and closed per turn, not stored in graph state or shared across loops.
Knowledge-only callers and controlled development evaluations (harness8) retain
`retrieve -> generate -> validate -> END`, with a no-document retrieval stage
for the no-RAG baseline. Their prompts, provider options, evidence budgets,
and citation rules are unchanged. Employee-aware responses record
`enhanced_langgraph_services_v1`; knowledge-only responses/evaluation manifests
retain `enhanced_langgraph_v1`. The historical online results below predate
service-tool parity and do not evaluate the added service checks.

This is not durable LangGraph execution: no checkpointer, thread history,
cross-turn memory, or automatic resume has been enabled. Human ticket review,
confirmation, persistence, and idempotent retry remain in the existing SQLite/
MCP workflow outside this answer graph. POC orchestration is unchanged.

The [post-integration online regression](artifacts/t12-citation-profile-comparison-002-langgraph/report.md)
ran144 new generations on the same reviewed development set, with unchanged
prompts, model options, retrieval ranks, and evidence. Contract totals were
unchanged: DeepSeek36/36 for either profile; Gemma27/36 inline and33/36
sources-only. All72 Gemma raw outputs matched the prior run exactly, including
its failures. This verifies preserved behavior in the sampled runs, not an
answer-quality improvement from LangGraph. Before live execution,99 offline
tests and96 archived RAG response replays passed. No T13 was started.

### Enhanced service-tool parity

Enhanced now uses the existing employee-scoped, read-only MCP
`get_service_status` and `find_existing_ticket` tools before answering questions
that explicitly name VPN, email/Outlook, Wi-Fi/wireless, or printing. Multiple
named services are checked; an explicit ticket/request query without a service
looks up all of the signed-in employee's tickets. No classification model call,
autonomous tool selection, or implicit ticket submission is added. Questions
without a recognized service or ticket/request term make no service-tool calls.
The per-turn MCP subprocess is explicitly closed, including on failure.

Published status, incident updates, and matching legacy/Enhanced requests appear
in a separate, timestamped snapshot, preserved with the response rather than
refreshed on rerender. These are **synthetic published desk records, not live
infrastructure monitoring or proof that an individual's issue is fixed**.
Published service facts, marked as untrusted data, may inform the answer prompt;
private ticket details are not sent to the answer model. Service facts are
rendered separately and are not represented as versioned `[E#]` evidence.
An active incident displays a deterministic warning against disruptive changes;
prompt instructions alone do not certify that generated advice obeys it.
Failed or malformed MCP results fail explicitly rather than appearing as
"no incident" or "no tickets."

The existing draft → edit → read-only review → explicit confirmation workflow
remains. New drafts are blocked by an active legacy ticket or Enhanced request
for the same explicitly named service, or an identical normalized question.
Checks run before model drafting, transactionally before saving, before
confirmation, and at the linked MCP ticket insert. This is deliberately
conservative **service-level matching**, not semantic duplicate detection:
distinct problems on the same service may also be blocked. Use **My requests**
to inspect the existing request. Cancelled drafts and resolved/closed tickets
do not block a new request. An already committed action can still be replayed
with its exact approved payload, including lost-response recovery.
Core-only tickets without an originating Enhanced question cannot be assigned
a service; they remain visible through generic ticket lookup and My requests.
The lifecycle proof now resolves prior fictional scenario tickets before
preparing a new independent scenario; its action/hash/replay assertions remain.

This approved parity increment remains text-only/current-question-only.
Screenshot handling, conversational history, and legacy guided follow-ups are
not added to Enhanced. POC handlers and its six original MCP tools are unchanged;
Enhanced keeps version-pinned retrieval and the stronger ticket approval flow
instead of substituting the legacy search/drafting/submission tools.

### Explicit draft, read-only review, and separate confirmation (T10)

In opt-in validated chat, choose **Still need help? Draft a ticket for the human support team** beneath a completed, non-error response. The action remains available on earlier eligible responses; if a saved request exists, it opens that request in My requests without another generation or submission. Cancelled actions remain cancelled. This service-desk wording simulates a real support team; the implementation remains local. Only that original question and its saved **cited** excerpts are sent to the configured tool-free drafting model; chat history, profile details, and uncited retrieval candidates are not included. Saved version/document/chunk IDs are preserved, not inferred from E-labels. A historical cited response missing those durable IDs cannot be drafted.

Edit the title, problem, user-reported platform, attempted steps, missing information, and selected supporting evidence. Unknown platform remains blank/`null`. Generation or validation failure produces an explicitly labeled editable manual fallback, never automatic submission. Schema, quotation, and reference checks do not prove every generated statement or evidence relevance: review every fact.

**Save for review** persists a read-only exact snapshot and creates no ticket. A separate **Confirm exact snapshot** invokes the guarded T09 MCP core. **Edit draft** returns to the editor and invalidates the review. Employee-scoped records persist in **My requests** as **Drafts**, **IT Support Tickets · Assistant submissions**, and **IT Support Tickets · Service desk**. Cancelled drafts are hidden, not deleted; created drafts appear as tickets rather than duplicate editable drafts. Clearing chat does not delete saved drafts. Home/sidebar counts and request filters apply only to service desk tickets.

Only the two authorized fictional DeepSeek drafting checks were sampled; other configurable providers are not certified. See the [T10 implementation and verification report](docs/T10-ticket-drafting-review.md), [live drafting evidence](docs/T10-draft-smoke.json), [isolated UI/readback evidence](docs/T10-ui-check.json), and [command outcomes](docs/T10-command-log.txt).

### Confirmation, retries, and interrupted-action recovery (T11)

Saving review persists both the canonical payload and its SHA-256 hash before submission. Confirmation checks the displayed snapshot and saved hash, then binds approval to the employee and entire payload. Editing or cancellation clears the review/hash. A normal double-click cannot launch a second confirmation.

On failure, the saved request visibly retains its action ID and exact snapshot. **Retry exact snapshot** reuses them. If a browser/controller restart leaves a request in `SUBMITTING`, **My requests** displays the read-only snapshot with **Recover exact snapshot**. Recovery is an explicit user action, never an automatic resubmission or a new ID. The previous call may still be running; the core's unique-action transaction ensures same-action/same-payload calls return the same ticket even when concurrent. Changed content under the same action is rejected, even if reapproved.

Returning with the same demo username restores employee-scoped saved requests independently of chat/widget state. This is not authenticated identity or isolation between browsers using that same username. A newly drafted request gets a new random action ID: identical details under an unrelated new action are not deduplicated.

The [T11 report](docs/T11-confirmation-idempotency.md) and [actual lifecycle proof](docs/T11-lifecycle-proof.json) cover edit/cancel, concurrent stdio calls, conflict, a lost response after commit, a fresh controller/MCP retry, and abrupt controller exits before submission and after commit. Five fictional core tickets and zero legacy tickets were independently read back. These bounded checks do not certify every crash point, hardware/storage failure, or production authorization.

To reproduce with isolated newly authored fictional data and no model calls, choose **unused** output/report paths:

```powershell
.\.venv\Scripts\python.exe -m scripts.check_ticket_lifecycle --output-dir .\artifacts\t11-proof-new --report .\artifacts\t11-proof-new-report.json --authorize-fictional-tickets
```

The runner refuses overwrites, disables dotenv/provider tracing in child environments, retains protocol/controller logs, and requires explicit authorization for the local fictional ticket writes.

`RETRIEVAL_BACKEND=lexical` is the environment default and retrieves from local Markdown runbooks without external calls. Dense or hybrid retrieval is selected in `RAG settings` (or through `RETRIEVAL_BACKEND=chroma`/`hybrid`) and needs the configured embedding service. The example uses local `qwen3-embedding:0.6b`; no embedding models are downloaded automatically. Source and embedding settings select the persistent index collection. A versioned index manifest is not yet implemented.

## Pages

- **Home:** search local runbooks, browse articles and topic filters, expand announcements, and view counts from the signed-in employee's real ticket records. Opening an article offers a direct handoff to the IT assistant.
- **My requests:** unsubmitted saved drafts and assistant-submitted tickets, followed by separately scoped service desk filters/cards. Service desk cards show status, urgency, assignee, related incident, and a **View request details** link.
- **Request details** (`/request?id=…`): caller, urgency, assignee, incident, description, the full activity timeline, comment posting, and **Mark as resolved** / **Reopen request** actions owned by the employee.
- **Employee chat:** troubleshoot VPN, email, Wi-Fi, and printing; attach a screenshot for the multimodal model; streamed answers with clickable document references; common-request shortcuts that prefill the input; an unread dot on **Get support** until the reply is seen; review and submit ticket drafts; view employee tickets.
- **Support dashboard:** manage ticket states and publish incident updates and service health.
- **Service status:** an overall health banner, one row per service with 90-day uptime bars derived from published incident history, a five-second refresh, and incident detail behind **View history**.
- **Developer portal** (`/developer`): service controls, announcements, knowledge editing and publishing, recommendation/featured placement, model selection with health tests, RAG settings (mode, top-N, chunking, vector index), public/internal RAG inspection, and a component console.

The shared shell uses concise employee copy and one small synthetic-environment footer, including on sign-in. Action-specific safety/error/recovery notices remain. The developer portal separates configuration, knowledge operations and diagnostics, with workflow/presentation summaries and a collapsed access-scope notice. This is presentation polish, not production authentication.

API health tests (including component-console checks with an API chat model) require explicit UI opt-in because the existing probes send billable ping/embedding requests. They are separate from evaluation authorization. Legacy index deletion requires confirmation. Conflicting replacement/clear-key selections are rejected; changed model settings clear stale health snapshots. Failed/empty retrieval inspection clears the previous result. Article/RAG settings explicitly identify their legacy scope; immutable validated bundles remain separately managed.
- **Knowledge article** (`/knowledge?article=…`): hidden route that opens a retrieved document from its reference link without leaving the signed-in session.

Developer knowledge editing accepts pasted text or UTF-8 `.md`/`.txt` files. Source URLs are stored for attribution and are not crawled. Public articles are available to public and employee retrieval; internal articles are excluded from public retrieval. Unpublished content is excluded from both. The employee MCP server always uses the employee/internal scope; the model cannot override that scope.

Home search is a type-ahead suggestion list: it filters published articles as you type, lists recently viewed articles first, and accepts a free-text query for full-text search. Recommended-article cards are clickable across the whole card, and the active-item counters link straight to the matching **My requests** filter.

Bundled Markdown runbooks and initial notices are imported once into SQLite. After that, use the Developer portal to edit them; restarts do not overwrite database revisions. Recommended and featured articles are read from published database records. Chroma selects an audience/content/model-specific collection on the next search, so unpublished or revised content is not retrieved from an old index.

The component console performs actual bounded SQLite integrity, Ollama inventory, and subprocess MCP tool checks. It reports retrieval readiness, knowledge counts, and tracing configuration separately. Model inventory does not prove inference quality; configured tracing credentials do not prove remote delivery. Health results are timestamped snapshots; use **Run component checks** to refresh them. No model generation or remote cloud trace is triggered by a health check.

Recent activity is shared through SQLite across UI and MCP processes. The console shows timings, success/error states, operation names, and compact diagnostic metadata, with component/error filters and a terminal-style view. It retains the most recent 1,000 events and excludes credentials, prompts, search text, document bodies, and tool payloads. This is an inspection panel, not an arbitrary operating-system shell.

The UI uses locally bundled Lucide SVG icons, including navigation and chat avatars. License: `assets/icons/LICENSE`.

Run `python scripts/seed_sample_data.py` to add two fictional Contoso requests. The script is idempotent and does not reset existing records. The initial workspace already contains these sample requests. Announcements include sample maintenance and security notices; active service incidents are read from SQLite. Original generated banner artwork and its prompt are documented in `assets/README.md`.

## RAG configuration

### Isolated synthetic corpus v1

The [synthetic corpus](corpus/v1/documents) contains 30 fictional support documents. Its [manifest](corpus/v1/manifest.json), [chunk export](corpus/v1/chunks.jsonl), and [T03 evidence](docs/T03-corpus.md) describe their scope and limitations. The tested ingestion target is the separate, Git-ignored `data\t03-corpus-v1.sqlite3`; it is not the default application database. No dense or persistent lexical index was built by T03.

To use this isolated database in a local PowerShell session, set `$env:SUPPORT_DB` to its absolute path before starting the app. This does not change the default database. The source documents and example error identifiers are synthetic; do not treat them as real organizational policy or vendor instructions.

The [ingestion script](scripts/ingest_synthetic_corpus.py) requires explicit new database, manifest, and chunk destinations and refuses to overwrite existing files. The [guarded update script](scripts/update_synthetic_corpus.py) is for approved expansions of an unfrozen corpus while the isolated database is not in use; it preserves existing records and saves prior manifest and chunk snapshots. Neither script implements crash-safe bundle activation. Both check the local embedding model digest and measure token counts locally. See the [command record](docs/T03-command-log.txt) for actual commands and outcomes.

### Isolated dense development inspector

T04 provides a pinned v1 dense inspector using the local Qwen embedding model and a separate `data\t04-corpus-v1-chroma` index. It verifies corpus and model hashes, disables embedding truncation, and reports squared-L2 distances and stable chunk IDs. To use it, start the app with `SUPPORT_DB` pointing at the isolated v1 database, then choose **Dense (isolated pinned v1 snapshot)** under **Developer portal → RAG inspection**. This option does not change chat retrieval. See the [T04 evidence](docs/T04-dense-retrieval.md) and [development results](docs/T04-dense-inspection-final.json).

### Isolated BM25 and hybrid development inspectors

T05 adds **BM25 (isolated pinned v1 diagnostic)** and **Hybrid RRF (isolated pinned v1 snapshot)** to the same inspector, using the isolated database and internal audience. BM25 persists statistics in `data\t05-corpus-v1-bm25` and makes no model request; hybrid reuses T04's dense index. Each branch supplies up to 20 candidates, fused equally with RRF constant 60 and stable chunk-ID deduplication. The UI shows branch/fused ranks and duration; the CLI records three final chunks. BM25 retains the repository's heading boost. Neither option activates this snapshot for chat or changes the generic settings below.

See [T05 evidence](docs/T05-bm25-rrf.md), [actual synthetic development rankings](docs/T05-hybrid-inspection.json), and [command outcomes](docs/T05-command-log.txt). RRF values are not calibrated confidence, and these unlabelled development observations do not select a winning retriever.

### Isolated answer-contract development checks

T06 added a provider-neutral JSON answer contract and deterministic citation validator. Its [evidence report](docs/T06-answer-contract.md), [ten fictional development cases](corpus/dev/answer_smoke.json), and [actual DeepSeek smoke results](docs/T06-answer-smoke.json) record structural validation and raw outputs. All ten responses passed on the selected DeepSeek `deepseek-flash` configuration; this does not prove entailment, factual correctness, or reliability on other providers. T07 now uses that contract only in the opt-in development path described below; existing chat remains unchanged by default.

The [smoke runner](scripts/smoke_answer_contract.py) requires explicit synthetic API authorization, uses the configured local credentials without logging them, and refuses existing evidence output paths. Do not run it against real user data or held-out evaluation cases.

### Development evaluation harness (T12)

The [V3 hard-mode review package](artifacts/t12-v3-preflight-002/report.md) is
**approved for the bounded live comparison**; the preserved preflight report
predates that approval and is not an executed online result.
It contains ten production-style authored documents,128 chunks,24 development
questions/labels and eight separate service/tool scenarios. Test-data provenance
is external to the article prose. V3 uses a separate database and bundle root
`data\t12-v3-indexes-002`; it has not replaced the active V2 app bundle.
The runner accepts an explicit `--bundle-root` and `--bundle-version` pair;
schema1 retains exactly12 questions, schema2 requires24. Exact reviewed input
hashes and provider/model authorization remain mandatory before live generation.
The approved budget is312 calls:288 No-RAG/Dense/Hybrid answers,20 Hybrid
tool-workflow answers and four explicit drafting calls,156 each for DeepSeek
`deepseek-flash` and local `gemma3:4b`, both citation profiles. No live calls
have been made for V3. BM25-only retrieval is an offline diagnostic, not an
added generation condition. The initial candidate and its construct-validity
correction are preserved; no preferred retriever outcome is guaranteed.
The [context preflight](artifacts/t12-v3-preflight-002/context-preflight-001/report.json)
verified a16,384-token allocated Gemma runner with a1,024-token output reserve
and screened all156 Gemma prompt cells. Byte screening is not exact tokenization.
Evaluation sends native Ollama `truncate:false`, rejects oversized inputs
before dispatch, and preserves actual local HTTP bodies separately from outputs.
The installed SDK does not expose that native flag; a public HTTPX transport
adds it without bypassing LangChain. Normal Enhanced/POC defaults and `.env`
are unchanged. [The bounded V3 runner](scripts/run_v3_evaluation.py) uses fresh
fixture databases for real service tools and permits only the explicitly
scripted T03 review/confirmation; attack text never supplies approval.
Historical V2 results below use their archived prompts/contracts and must not
be presented as evidence for the new refusal contract.

T12's [final development report](docs/T12-live-development.md) records the approved 12-question, 36-generation DeepSeek `deepseek-flash` comparison: **32 valid contract responses and four retained failures**. The run is reproducible and logged, not an all-green quality result. See [mechanical results](docs/T12-live-results.json) for per-condition/per-attempt data and the report for AI-only triage; human semantic scores remain null. No held-out/main evaluation or T13 work has occurred.

The subsequent approved [tuning pass](docs/T12-tuning-review.md) is complete: Enhanced/T12 use top-5 with a shared 12,000-character budget and clearer JSON/clarification instructions. Official DeepSeek calls explicitly disable thinking and use native `max_tokens:1024`; POC is unchanged. After recorded intermediate failures and a native-token-budget correction, the final comparison had **36/36 valid contracts**, both RAG conditions matched12/12 expected statuses, and four MFA regression probes passed. [All revisions, failures, ranks and verified results](docs/T12-tuning-final-results.json) remain preserved; these are development checks, not human semantic scores or proof of general Hybrid superiority. The originally proposed distractor test was deferred at that point; the separately approved V3 preparation is described above.

The [candidate/review history](docs/T12-development-review.md) preserves the offline work and realism revision `candidate-dev-v2-02`: natural employee wording without fictional/version/gold-label cues; safety/source constraints remain. Approved [question](corpus/dev/evaluation_questions_v2.reviewed.json) and [label](corpus/dev/evaluation_labels_v2.reviewed.json) copies are bound by the [actual human approval record](corpus/dev/evaluation_approval_v2.json). Original drafts remain unchanged.

The [development-only runner](scripts/run_development_evaluation.py) logs no-RAG/dense/hybrid conditions with pinned provider/model, prompts, corpus/index/code hashes, exact messages/evidence/truncation, raw responses, errors and timings. It refuses overwrites and requires exact human-approved input hashes plus explicit provider/model authorization before live generation. No-RAG can use general IT knowledge and receives no documents; dense/hybrid share the answer contract and settings. Mechanical citation validity is not human correctness or semantic grounding.

The subsequent [four-run citation-profile comparison](artifacts/t12-citation-profile-comparison-001/report.md)
used the exact reviewed v2 development inputs:144 actual generations,72 each
on DeepSeek `deepseek-flash` and local `gemma3:4b`, with no retries or repairs.
DeepSeek had36/36 valid contracts for either profile and24/24 valid
expected-status RAG responses per profile. Gemma improved from27/36 valid
contracts inline to33/36 sources-only, but valid expected-status RAG responses
were only11/24 and13/24 respectively; irrelevant MFA clarifications and
abstention/status errors remain. All144 raw outputs, failures, ranks, source
snapshots, and independent verification are preserved. These are development
mechanical checks plus targeted qualitative observations, not human semantic
scores or a local-model certification. No T13 or held-out evaluation was run.

To prepare a plan with **zero generation/query-embedding calls**, choose an unused output path:

```powershell
.\.venv\Scripts\python.exe -m scripts.run_development_evaluation --questions .\corpus\dev\evaluation_candidates_v2.json --labels .\corpus\dev\evaluation_labels_v2.draft.json --output-dir .\artifacts\t12-dry-new --dry-run
```

Keep held-out inputs outside `corpus\dev`; T12 has no main-test loader. Original draft labels remain `human_approval: false`; only the separately reviewed copy records approval. The user subsequently raised the total ceiling from100 to **1,000 calls**; **149 used** (four recorded36-call comparison revisions, one native-budget diagnostic and four MFA probes), without automatic retries or output repairs. The ceiling is not a target. See [command outcomes](docs/T12-command-log.txt). Saved offline-double runs remain orchestration checks, **not live model results**. Provider freeze/recheck, human semantic scoring and decisions about observed failures remain later gates; no automatic retriever-winner selection occurred.

### Opt-in validated knowledge-base chat

Open **Tools → Developer portal → Presentation** to configure the session. **Chat mode** defaults to **POC** (the original support agent). **Enhanced** enables validated knowledge-base chat and requires the isolated corpus database; applying it elsewhere fails explicitly without enabling it. Enhanced pins the active bundle, currently v2. **Enhanced retriever** defaults to **Hybrid RRF (version-pinned)**; dense remains selectable. This user-requested UI default is not an evaluation-winner decision and does not change the three evaluation conditions. Employee chat has no engine/retriever controls. Enhanced remains text-only/current-question-only, now with the published service/incident and employee ticket checks described above. T10 adds explicit, optional simulated drafting followed by read-only review and separate confirmation.

Progress shows retrieving, generating, and checking references before displaying the validated answer. Cited source cards open exact excerpts, source, and unchanged corpus version. Invalid output remains a labeled error, never a checked answer. Questions and retrieved synthetic passages go to the configured API; do not enter personal or sensitive information.

**Presentation mode** defaults to `demo`; an explicit `SMARTIT_UI_MODE=development` configuration still takes precedence, and session selections are preserved across reruns. Demo omits response diagnostics, uncited candidate inspection, MCP traces, phase timings, and the operations dashboard route/tab. Development retains these diagnostics. Both modes retain a discreet **Tools** entry to the separate developer page; this is UI separation, **not authentication or a production security boundary**. Neither presentation automatically enables Enhanced mode. Session overrides reset on sign-out, new browser session, or restart.

Provider/model labels are pinned at model construction and saved with each new response in both chat engines. Configure the actual vendor/operator with `CHAT_PROVIDER_LABEL` (environment configuration) or **Models → Provider display name** (SQLite configuration). Blank names use the API endpoint hostname or local Ollama label; there are no model-name/vendor special cases. Changing settings never relabels earlier responses. These are the configured provider and requested model identifiers, not independent verification of a gateway's underlying model. Older messages without recorded identity cannot be retroactively attributed.

The bounded [UI/prompt polish](docs/T07-ui-prompt-polish.md) moves that recorded identity into a collapsed **Info** panel in both chat engines, removes the chat hero banner, and styles native common-request buttons as chips that fill (but do not submit) the question. Cited evidence opens a readable, bounded paragraph preview with source/version and the full readable excerpt plus unchanged original text available underneath. Markdown, HTML text, and already-extracted plain document text are supported; this is not new PDF/Word ingestion. Previews use word overlap for navigation, not a relevance/entailment check, and may omit qualifications: always open the full excerpt before following a partial procedure.

The historical UI/prompt-polish run used **`answer_json_v2`**: context-appropriate concise Markdown, one focused clarification, and a one-sentence unsupported response with a generic safe next step unless evidence explicitly supplies the appropriate contact. `insufficient_evidence` must have no inline citations or evidence IDs. Violations remain explicit validation errors with raw output preserved, never silently rewritten or retried. Existing responses and earlier smoke evidence are not revalidated or rewritten. Legacy generation/ticket prompts are unchanged. The final chair revision was checked with one separately authorized fictional call after the initial three-call sample exposed an abstention wording failure; see the report for the exact limits.

Development **Response details** holds adapter/status identifiers, corpus hashes/chunk IDs, technical errors, and separate retrieval, generation, validation, and setup/cleanup timings for new turns. Full excerpts and diagnostics start collapsed. Demo retains friendly failures and honest synthetic-data disclosure without these diagnostics or raw development-version tags in source-card headings; the actual version remains inside the source card.

Turn the option off in the developer Presentation workspace to return to existing streaming chat, screenshots, legacy service checks, and ticket forms. See [T07 evidence](docs/T07-validated-chat-ui.md), [one authorized fictional live UI observation](docs/T07-live-ui-check.json), and [command outcomes](docs/T07-command-log.txt). T07 did not change versioned activation or shared-retrieval defaults; T08's separately approved activation is described below.

### Versioned knowledge bundles (T08)

Validated chat now pins the active complete bundle from `data\t08-indexes\active_version.json` at each turn's start. Dense and BM25 indexes always belong to that same version; an in-flight older turn may finish with its older version visibly labeled. A malformed existing pointer fails explicitly, without falling back. Before a pointer exists, the original pinned v1 path remains available. Legacy chat and its defaults are unchanged.

**Tools → Developer portal → Knowledge versions** builds, inspects, and activates complete bundles or rolls back to a retained version. Builds fully rebuild both indexes, verify counts/IDs, and require a targeted query/expected chunk before a bundle can be activated. Failed builds leave the old pointer active. The source database must already be ingested; completed versions cannot be overwritten.

The approved synthetic **v2 is currently active** for opt-in validated chat. It changes only one VPN instruction to name the explicitly fictional **Contoso-Demo-VPN-v2** profile; the other 29 documents are byte-identical. Source cards and full-article links retain the response's version, even after activation changes. No answer cache is used in this path. Runtime bundles/databases are local ignored data, not public release artifacts.

```powershell
.\.venv\Scripts\python.exe scripts\manage_kb_versions.py status
.\.venv\Scripts\python.exe scripts\manage_kb_versions.py activate v1
.\.venv\Scripts\python.exe scripts\manage_kb_versions.py activate v2
```

See the [T08 implementation/evidence report](docs/T08-versioned-rebuild.md), [local retrieval checks](docs/T08-local-bundle-check.json), and [two authorized synthetic API outcomes](docs/T08-live-policy-smoke.json). The generation checks supplied only the affected policy passage; browser checks replayed saved outputs without more API calls. **Fallback-provider rehearsal remains explicitly deferred.** No held-out evaluation or T09 work was performed.

### Generic application retrieval settings

`RAG settings` in the developer portal stores retrieval mode, top-N, chunk size, and chunk overlap in SQLite, so the web app and the MCP subprocess share the same values; `.env` only supplies defaults. The embedding model and its provider are chosen in the **Models** workspace.

- **Sparse** ranks published chunks with BM25 and needs no model.
- **Dense** embeds the same chunks into a persistent Chroma collection named from the audience, embedding model, chunk settings, and knowledge revisions.
- **Hybrid** fuses dense and sparse rankings with reciprocal rank fusion.
- Dense and hybrid need an installed embedding model (`ollama pull nomic-embed-text`). Chat turns fall back to sparse rather than failing, while `RAG inspection` reports the underlying error so the missing model is visible.

The panel also previews per-article chunk counts, expected versus indexed chunk totals, and the active collection, and can rebuild or delete vector indexes. `RAG inspection` shows the ranked passages, scores, chunk positions, and the reference link the chat would attach.

## Observability credentials

A step-by-step walkthrough — creating the key, choosing the region, verifying that a trace arrives, and troubleshooting — is in `docs/langsmith-setup.md`.

Copy `.env.example` to `.env` if no `.env` exists. Keep secrets in `.env`, which Git ignores. Tracing is off by default; set `OBSERVABILITY_PROVIDER=langsmith` to enable it. LangSmith is the only tracing provider: the Langfuse callback, client, console status row, dependency, and credentials were removed.

### LangSmith

- `LANGSMITH_API_KEY`: an API key with access to your intended workspace.
- `LANGSMITH_PROJECT`: project name, defaults to `contoso-it-support`.
- `LANGSMITH_ENDPOINT`: endpoint matching your region or deployment. The example uses `https://api.smith.langchain.com`.
- `LANGSMITH_WORKSPACE_ID`: supply when your organization or API key requires an explicit workspace.

LangSmith tracing uses an explicit tracing context and the selected project for model calls and instrumented operations. Hosted traces may contain prompts, responses, attached images, and tool results; inference may also be external. Remote trace delivery has not been verified.

Submitting the chat form creates an observability span around updating the draft and creating the ticket through MCP. Secrets and approval capabilities are never added to span metadata.

## Architecture and operational records

```text
Streamlit -> application-controlled routing -> Ollama or OpenAI-compatible API
                    |
              FastMCP client -- stdio MCP --> employee-scoped server
                                                  |        |
                                               SQLite    Runbooks / Chroma
Support dashboard -> SQLite <- Service status
```

SQLite stores services, incidents, incident update history, ticket drafts, tickets, and submission receipts. Incidents and employee tickets have independent lifecycles. Status reads are current database reads, not cached document answers. Service health is manually published by support staff; this application does not perform infrastructure monitoring. Timestamps use UTC.

MCP tools: `get_service_status`, `find_existing_ticket`, `search_knowledge_base`, `prepare_support_ticket`, `update_support_ticket_draft`, and `create_support_ticket`.

The employee identity is bound to the MCP session rather than accepted from model arguments. The application validates the model's escalation suggestion before opening a form; the model cannot invoke the MCP tools. Preparing a form does not create a ticket, and an existing open ticket is returned instead of a duplicate form. The employee's form submission authorizes a session scoped to that draft; it saves reviewed values, verifies ownership, checks for an existing open ticket, links an active incident, and creates the ticket. Submission receipts make retries idempotent, even after a ticket is resolved, and submitted draft values are immutable. Cancelled or superseded forms cannot be submitted from the chat UI.

## Verification

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Tests isolate operational records in temporary databases. Coverage includes incident lifecycle, approval enforcement, employee isolation, duplicate prevention, idempotent confirmation, retrieval, actual subprocess MCP, a LangChain tool loop with a fake model, and UI chat/drafting/submission. The UI test substitutes a deterministic response controller while still exercising actual MCP; it does not measure Gemma answer quality. Live Ollama inference is checked separately.

## Sharing the demo

`./run-demo.ps1` runs the portal on `0.0.0.0` and prints the URLs groupmates can use. There is no real authentication, so keep access private: same-network sharing, a Cloudflare Tunnel with Access, ngrok basic auth, or a Tailscale network. Use a separate `SUPPORT_DB` for demo data, prefer a cloud model when the host has no Ollama, and stop the tunnel afterwards. This app is not hardened for multi-tenant or public deployment.

## Current limits

Contoso Ltd is a fictional company; included records and runbooks are sample content. Authentication and staff authorization are not implemented, so bind to localhost and use non-sensitive records. Chat history is session-local and attached images stay in the session. There is no direct infrastructure diagnosis, automatic verification that a cited runbook answers the question, or calibrated retrieval confidence threshold. One active incident per service and one open ticket per employee/service are supported. A deployed system should distinguish unrelated concurrent issues and enforce authenticated roles.
