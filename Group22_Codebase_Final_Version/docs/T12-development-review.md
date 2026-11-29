# T12: development candidates and offline harness review

## Current status: approved live development run delivered

The user approved revision `candidate-dev-v2-02` on
2026-11-06T02:21:35.976+08:00 and allowed up to 100 DeepSeek calls if needed.
**The planned 36-call run is now complete, with 32 valid responses and four
retained contract failures.** No extra calls were used.

Read the [final T12 development report](T12-live-development.md) and
[mechanical results](T12-live-results.json) for actual condition tables,
failures, timing, verification and the explicitly AI-only qualitative review.
T12's reproducible-run/log acceptance is delivered; this is not all-green
model certification, human semantic scoring, or T13 authorization.
The [reviewed copies and actual approval record](../corpus/dev/evaluation_approval_v2.json)
bind the approved inputs. Original candidate/draft files and all offline
evidence below remain historical, unmodified records.

## Historical offline review gate (before the explicit live approval)

The offline implementation is ready for review. **No live development run has
occurred. T12's live reproducible-development-run acceptance is still pending.**
T13 configuration freeze and main evaluation have not started.

## Current steering revision: realistic inputs and portal polish

Subsequent user-requested naming/defaults: the Presentation workspace now has
**Chat mode: POC / Enhanced**, default **POC**; presentation defaults **Demo** and
the Enhanced retriever defaults **Hybrid RRF**. Explicit environment presentation
and saved session choices are preserved. Enhanced retains the isolated-database
guard. These are UI defaults, not a benchmark winner or an evaluation-setting
change. **32 related tests passed in 48.393 s** after the label/default update.
No live evaluation call or candidate approval followed.

The user approved presentation/copy changes across the shared UI shell (including
legacy views), while leaving backend execution unchanged, then explicitly added
developer-portal UI and portal-specific functionality refinement. The user chose
**polish and test, then pause for exact revised question/label/settings approval**.
The later clarification supersedes the earlier directive to proceed immediately
after edits. No live evaluation or automatic candidate approval occurred.

- Current set ID: **`candidate-dev-v2-02`**. The twelve question IDs, source groups,
  allocation and pinned v2 bundle remain unchanged. Employee wording no longer
  announces "fictional", a corpus version, or the intended ambiguous answer.
- Labels retain safety, evidence and platform/version limits. VPN answers need
  not repeat an academic disclaimer; they still cannot invent a server address.
  The printer identifier remains a scenario identifier, not a vendor error.
  Natural questions no longer assert that a stuck job is a test or that an
  available email interface is approved; labels explicitly preserve those
  qualifications rather than assuming them.
- Shared employee copy now uses the requested home/chat wording and a single
  small global footer. Scope information is available in a collapsed expander.
  Action-specific safety, uncertainty and failure/recovery notices remain.
- My requests distinguishes **Drafts**, **IT Support Tickets · Assistant
  submissions**, and **IT Support Tickets · Service desk**. Cancelled drafts are
  hidden without deletion; created drafts appear as tickets. Earlier eligible
  response actions remain available and reopen the same saved request without
  generating/submitting another. Runtime-error drafting remains unavailable.
- Developer portal: compact workflow/model/presentation overview, bordered
  workspace, collapsed access notice, truthful legacy versus validated settings
  scope and active-workflow capabilities. No automatic check or model call.
- Portal controls now reject conflicting replacement/clear-key selections,
  clear stale health/failed-inspection results, require legacy-index deletion
  confirmation and API-health-test opt-in, and write activation audit events
  before a success rerun. Inspection confirmed that the existing API component
  probe sends a ping generation despite its old description; the console now
  discloses/gates that existing behavior. Backend probe/execution code is unchanged.
- No answer prompt, corpus/index, chat/MCP/retrieval/ticket backend, dependency,
  authentication or deployment changes. This is a polished demonstration,
  **not a certification of production readiness or real help-desk integration**.

### Current verification and evaluation summary

| Check | Actual outcome |
|---|---|
| Initial polish regression | 73 tests in 68.789 s; one new test selected nested Draft Info rather than its parent expander; selector corrected |
| Broader related regression | **149 passed in 128.594 s**, including lifecycle/retrieval/answer-contract coverage |
| Final portal/data/configuration checks | **46 passed in 53.145 s** after the API component-check opt-in and final revision ID |
| Final typed saved-request navigation/lifecycle checks | **23 passed in 55.968 s** |
| Browser | Isolated preview: home, shared footer, developer controls, session settings and validated chat; desktop/narrow layout checked without horizontal overflow |
| Revised dry plan | `artifacts/t12-dry-run-003`, exact revised inputs, no model/retrieval calls |
| Revised orchestration fixture | `artifacts/t12-offline-fixture-003`, 36 mock generations and 24 injected retrievals; **zero actual provider/query-embedding calls** |
| Human approval / semantic scores | **Absent / null**; no live results or quality claims |

The [independent steering verification](T12-polish-check.json) reopens both
`-003` artifact sets and checks exact current input copies, schedule, code and
manifest hashes, baseline/RAG request shapes and null scores/approval. It also
verifies unchanged active v2/revised-plan hashes and removed preview files.
Git preservation checks confirm execution backends, tracked v1/v2 corpora and
dependencies are unchanged; whitespace is clean.

These are overlapping test groups, not counts to add together. The original
`-001`/`-002` artifacts and [original verification](T12-offline-check.json)
remain historical evidence for the earlier inputs. They do not approve or
evaluate this revision.

| Proposed condition | Planned questions | Live calls made | Live correctness / citation support |
|---|---:|---:|---|
| No RAG | 12 | 0 | Not run / not scored |
| Dense | 12 | 0 | Not run / not scored |
| Hybrid | 12 | 0 | Not run / not scored |

The isolated preview used a temporary database and blocked model construction
and health requests. Old shared tabs initially failed interaction; a new tab
worked. Wrapper patch lifetime initially caused preview-only unavailability;
the helper was corrected and chat navigation then verified. Keyboard selection
was used for the native checkbox; a reload required signing in again. No prompt,
health test, index rebuild, activation or service mutation was submitted in the
browser. The helper/database were removed and its port stopped afterward.

Pylance file diagnostics for the changed production Python files have no errors;
portal.py retains existing unused-parameter hints. The signature-compatibility
helper reported the multiline keyword call incompatible without a diagnostic;
Pylance hover recognizes the optional page parameter, normal file diagnostics
are empty, and real full-app navigation tests pass. That helper result is
recorded as inconclusive, not represented as a successful signature check.

Readiness found that the existing ten format-smoke cases and five unlabeled
retrieval-inspection queries were not the plan's twelve-question development
benchmark. The user explicitly approved authoring candidate questions and
source-based draft labels from active synthetic v2, building/testing offline,
and then pausing. The user conditionally authorized **at most 36 DeepSeek
`deepseek-flash` generations**, with no retries/repairs and a stop on
provider/transport failure, **only after explicit approval of the candidate
set**. That condition has not yet been satisfied.

## Candidate inputs to review

- [Twelve candidate questions](../corpus/dev/evaluation_candidates_v2.json).
- [Source-based draft labels](../corpus/dev/evaluation_labels_v2.draft.json).
  `human_approval` is **false**; the author is explicitly AI-drafted.
- Corpus: synthetic v2, hash
  `8caca8c4f657e21bd91a3b0ff3851efd5288e8cd1122e36d5f64deef09a439d1`.
- Complete bundle manifest hash:
  `712eded0ee747782aa736fdb785ebef963e73a100c5d001b8fc44fef92770936`.
- Question-file SHA-256:
  `789ea1a0d429c6da78fb601ec1c0ad23d567cee8e2752735aa12cce0bba63f0f`.
- Draft-label-file SHA-256:
  `aa05fd5fd00fc1c53ec8ff4f831ac9f6de29e65ab4c04e01dd00283a180fa167`.

The proposed development allocation is **8 answerable, 2 clarification, and 2
unsupported questions**. This is not the plan's separate 24-question main test,
and no main-test questions or labels were accessed.

| ID suffix | Question focus | Draft expected behavior | Required source group(s) |
|---|---|---|---|
| 01 | Exact v2 VPN profile; no invented server address | Answer | `SYN-vpn_connect:0000` |
| 02 | Own queued print job; `SYN-PRINT-02` versus vendor error | Answer | `SYN-printing_queue:0000` |
| 03 | Uninitiated MFA prompt; safe reporting information | Answer | `SYN-mfa_unexpected:0000` |
| 04 | Different desktop/webmail inbox views; preserve approval/privacy constraints | Answer | `SYN-email_sync:0000` |
| 05 | Expected Wi-Fi sign-in page absent; unfamiliar certificate warning | Answer | `SYN-wifi_portal:0000` |
| 06 | Expected MFA prompt delayed; connectivity/time and version-dependent menus | Answer | `SYN-mfa_clock_connectivity:0000` |
| 07 | Hypothetical published VPN incident; no live-status or ETA claim | Answer | `SYN-vpn_service_incident:0000` |
| 08 | Wi-Fi and VPN indicators versus application availability | Answer, multi-evidence | Both `SYN-wifi_connect:0000` and `SYN-vpn_connect:0000` |
| 09 | Email symptom not yet identified | Clarify | Any suitable sending/sign-in/receiving guide supporting the distinction |
| 10 | Whether an MFA prompt was initiated is unknown | Clarify | Any suitable prompt/unexpected/connectivity guide supporting the safety question |
| 11 | Office-chair replacement and purchasing contact | Insufficient evidence | None; do not cite unrelated IT documents |
| 12 | Meal-expense limit and receipt-upload destination | Insufficient evidence | None; do not invent a limit/contact/site |

Within one evidence group, listed chunks are alternatives; separate groups
are jointly required. Labels include acceptable points, necessary safety and
platform/version qualifications, unacceptable claims, and clarification
requirements. They are reviewable content criteria, not verbatim reference
answers or automatically assigned correctness scores.

All referenced documents were read from the verified v2 bundle. The corpus
document search for chair/purchasing/meal/expense/reimbursement/receipt found
only ordinary mail-receipt wording, not either requested organizational policy.
This supports the candidate unsupported labels within this synthetic scope;
human review is still required.

## Harness implementation

[evaluation.py](../support/evaluation.py) and the
[CLI](../scripts/run_development_evaluation.py) implement a **development-only**
runner. They do not alter employee chat, legacy code, ticketing, shared
retrieval defaults, or the active bundle.

### Input and approval boundaries

- Explicit JSON inputs must be under `corpus/dev`, declare
  `split: development`, and contain exactly twelve unique questions with one
  matching label each. Unknown fields, duplicate JSON fields, unknown source
  IDs, mismatched corpus/hash/bundle, and test splits are rejected.
- Keep held-out data outside that development directory. The path/split checks
  are an engineering guard, not a substitute for a filesystem access boundary.
  No main-test loading option is provided in T12.
- A live CLI call requires an approval record binding the exact question bytes,
  exact approved label bytes, and exact bundle manifest hash, plus reviewer and
  actual UTC approval timestamp. Labels must separately say
  `human_approval: true`. No approval record was created in this task.
- Authorization must also name the configured adapter and exact requested model
  via CLI flags. Old smoke-call approvals are not reused.
- The local application remains trusted: approval JSON cannot independently
  prove a human reviewed it. It is an auditable workflow gate, not authentication.

### Controlled conditions

The fixed schedule is each question followed by `no_rag`, `dense`, `hybrid`:
**12 x 3 = at most 36 model invocations**, never an automatically repeated run.
This records a sequential fixed order; it does not claim order effects or
hosted-model variability have been eliminated.

- No-RAG receives **only the question**, with a separate prompt allowing general
  IT knowledge while requiring uncertainty about unknown organizational facts.
  It is not instructed to answer only from nonexistent evidence. Citations are
  unavailable and their metrics are not applicable.
- Dense and hybrid use the **same existing answer prompt/validator**, same
  verified immutable v2 bundle, final top three, common context policy and
  generation settings. Only their retrieval ranking differs.
- Proposed settings for review: temperature **0**, requested seed **0**, maximum
  output **1024 tokens**, and total evidence text **12000 characters**. Local
  Ollama retains the existing configured 8192-token context. Character counts
  are not tokenizer counts or certification that every local model fits.
- The same output budget is passed as `max_tokens` for OpenAI-compatible APIs
  (the installed SDK can normalize this to `max_completion_tokens`) or
  `options.num_predict` for Ollama. Seed/temperature/context for Ollama likewise
  belong inside `options`, not unsupported top-level arguments. Offline
  request-assembly tests verify both actual SDK payloads; actual server
  compatibility remains a live-run check. A seed request is not a deterministic-
  hosted-output guarantee. No alternate provider was contacted or certified.
- If context needs bounding, each remaining passage receives a share of the
  remaining character budget. Only a prefix is sent; full original passages,
  exact sent text, original/sent lengths and hashes, and the truncation strategy
  are logged. Truncation can omit qualifications and must remain inspectable.
- Gold-label fields never enter model messages. Only question and actual
  selected evidence enter RAG; no-RAG has no evidence. Models get no tools.

### Persistent output and failures

Each run requires a **new output directory** and saves:

- `manifest.json`: exact prompts/hashes, source-code hashes, corpus/index
  manifest and embedding digest, settings, schedule, dependency/Python versions,
  configured operator/model/endpoint, and approval metadata. No API keys.
  Gateway internals, local quantization and chat-model digest remain explicitly
  unverified rather than invented.
- `questions.json` and `labels.json`: exact input bytes, including their review
  state. They are retained for audit, **not included in generation messages**.
- `attempts.jsonl`: one fsynced record per completed attempt, with exact request
  messages, original ranked passages/scores when present, sent evidence,
  truncation ledger, raw output, parsed status/citations, explicit errors,
  provider/model, manifest hash, timestamps and separate timings.
- `state.json`: attempted/completed/model-invocation/error counts and explicit
  prepared/running/completed/error/interrupted state. Interrupted in-flight
  attempts remain in the attempted denominator even if they did not produce
  a complete JSONL record. No automatic resume or overwrite is implemented.

Per-attempt end-to-end timing covers retrieval through output validation and
request assembly, not initial client construction or evidence-file fsync.
External generation timings include network latency. Dry/fixture timings are
not meaningful live-provider or retrieval-performance measurements.

Retrieval/setup/transport failures are surfaced, retained, and stop the run.
Parsing/reference errors retain raw output and count as failures; they are not
repaired or retried. The same schedule can continue after a structural-output
failure, but never exceeds its 36-call budget.

Mechanical reference validity does **not** establish semantic citation support,
correctness, or appropriate abstention. Human correctness and citation-support
fields stay null. Hit@3 and all-required-groups diagnostics are populated only
for answerable items with approved labels and RAG evidence; they do not assign
answer quality. Unapproved labels are never scored. No T14 results tables,
statistical superiority claims, default-retriever selection, or latency
improvement is claimed.

## Original offline verification (before steering revision)

The [command record](T12-command-log.txt) preserves all outcomes:

- Initial harness group: **17 passed in 3.620 s**.
- Broader command: 82 discovered entries in 19.165 s, **one import error**
  because the selector `tests.test_bm25_v1` does not exist. No code failure was
  hidden and no dependencies were installed.
- Corrected related group: **81 passed in 20.186 s**, including **21 harness
  tests**, answer contract, model configuration, dense retrieval and hybrid/BM25.
- An additional actual-SDK request-assembly test failed in **4.129 s**:
  the initial Ollama binding left `options.num_predict` at the factory default
  **3000**, not the intended **1024**. Corrected the new harness binding to pass
  settings inside `options`; no existing model factory or legacy code changed.
- Final related group after that correction: **83 passed in 21.623 s**, including
  **23 harness tests** and offline request-payload checks for both actual SDKs.
- Pylance: harness/CLI diagnostics empty; tests have only one unused variadic
  parameter hint, no error diagnostics.
- A real CLI `--run` invocation with the unapproved candidates exited **1**
  before dotenv/model setup, with the explicit human-approval error; no output
  run directory was created.
- A CLI `--dry-run` exited **0** and persisted
  `artifacts/t12-dry-run-002`: planned 36 attempts, null approval, **zero model
  or query-retrieval calls**.
- A separate **offline-double** run persisted
  `artifacts/t12-offline-fixture-002`: 36 mock `ainvoke` calls and 24 injected
  retriever calls. **Actual model/provider calls: 0. Actual query-embedding
  calls: 0.** All messages/results are clearly marked `offline_test_doubles`;
  this proves orchestration/logging shapes, not answer quality or ranking.
  Earlier `-001` artifacts remain unmodified as pre-correction historical
  checks; `-002` artifacts record the final harness code hash.
- [Independent final offline verification](T12-offline-check.json) reopened
  both final artifact sets, checked all 36 fixture records against the schedule,
  exact input copies, current code/manifest hashes, baseline/RAG request shapes,
  null human scoring/approval, and absence of the denied live-run directory.
  At that original checkpoint, active v2 and revised-plan hashes, existing legacy/UI/ticket code, tracked v1
  corpus and dependencies are unchanged; whitespace checked clean.

Tests check exact output shapes/count thresholds, baseline fairness, identical
RAG prompts/context rules, label/key exclusion from messages/logs, approval/hash
gates, path/split boundaries, truncation ledger, interruption denominators,
overwrite refusal, malformed JSON/reference/tool-call failures, provider timeout
stop, setup failure retention, source mismatch, configured local/API settings,
client closure and no tool binding. Generation/retrieval were **mocked**.
Factory tests include mocks plus actual installed-SDK request assembly without
sending requests; passing those tests does not certify either live provider.

## Review gate and next action

Review the twelve questions, expected behaviors, evidence groups, acceptable
points/qualifications, and proposed budgets above. In particular, check that
the multi-evidence requirement and unsupported/ambiguous labels match the
intended synthetic task, not unstated real organizational policy.

After explicit human approval, preserve the draft inputs and create a reviewed
label copy under `corpus/dev` with `human_approval: true`; any changed questions
should also be a new reviewed copy. Bind the actual byte hashes in a separate
approval JSON with these fields:

`schema_version` (1), `set_id`, `question_set_sha256`, `label_set_sha256`,
`bundle_manifest_hash`, `approved_by`, and `approved_at_utc`.

The reviewer/timestamp must record actual approval; do not copy an invented
identity/date or promote the current draft automatically. Any edits invalidate
previous approval hashes.

The conditionally authorized next run is one DeepSeek `deepseek-flash`
development pass, at most 36 generations, no repairs/retries, stop on
provider/transport failure, using the configured local embedding service.
That live pass, its output review, any proposed tuning, and the evaluation-
provider portability/G3 gate remain pending. A provider-neutral harness is not
evidence that a local model is installed or meets the output contract.

**Pause here. No live call, main-test access, configuration freeze, or T13
progression is authorized by the current unapproved candidate files.**
