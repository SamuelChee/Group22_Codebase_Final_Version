# T10: explicit ticket drafting and review

## Status and approved boundary

Implemented and verified at T10 completion; the user subsequently approved
[T11 confirmation/idempotency](T11-confirmation-idempotency.md). The T10
verification and deferred-work statements below record that earlier stage,
not the current status of the separately completed T11 checks. The revised plan
sections 13.4-13.6 require tool-free model drafting, durable evidence, editable
details, explicit manual fallback, and a saved read-only review. Readiness
inspection identified that validated chat previously promised no drafting and
that legacy forms did not implement the revised contract. Work paused for
clarification rather than treating those forms as sufficient.

The user explicitly approved:

- An explicit drafting action on a completed validated response, using the original
  question and pinned evidence.
- Editable draft, saved read-only review, and a **separate** exact-snapshot
  confirmation through the T09 core.
- Basic safety checks now; full edit/retry/conflict/restart lifecycle
  certification remains T11.
- Preserve legacy chat/forms; exactly **two** external drafting calls using
  newly authored fictional facts/evidence, with no retries or repairs.

No held-out questions, additional features, or alternate-provider rehearsal
were authorized or used.

Post-review wording refinement: the user requested real-service-desk language
for this simulated application. The existing button now reads **Still need
help? Draft a ticket for our support team** (originally **Draft support
request**). Its tooltip and separate review/confirmation behavior are unchanged;
this is not a real help-desk integration.

## Implementation

- [ticket_drafting.py](../support/ticket_drafting.py) reuses the configurable
  client and existing reply/tool-call rejection helper, without binding tools.
  Settings and provider/model identity are pinned once; its owned asynchronous
  HTTP client is closed after each run and model retries are disabled.
- Strict fields are title, description, platform, attempted steps, missing
  information, and selected evidence IDs. Unknown platform is explicit `null`.
  Model-proposed platform and attempted steps must quote the original question;
  selected evidence must belong to the supplied cited-source pool.
- Input is the original question and that answer's **saved cited excerpts**,
  not history, employee profile, or uncited retrieval candidates. Citation-free
  abstention can produce a draft with no evidence. Error responses cannot draft.
- [answer_contract.py](../support/answer_contract.py) now copies actual `doc_id`
  from verified snapshots alongside version/chunk IDs. Missing or inconsistent
  new metadata fails explicitly. Historical responses remain readable, but
  drafting refuses cited records lacking durable document IDs; IDs are never
  guessed by splitting chunk labels. Answer output contract remains
  `answer_json_v2`; existing answers are not relabeled.
- Generation/setup/parsing/validation failures are logged and surfaced as an
  editable **manual fallback** containing the original question, not a
  success-shaped generated result. Unknown facts stay unknown. Raw model output
  and recorded generation identity are retained when available. No automatic
  repair, retry, escalation, or ticket creation follows.
- [ticket_workflow.py](../support/ticket_workflow.py) persists employee-scoped
  drafts in the additive `mcp_drafts` table. Saving validates human edits,
  converts selected evidence to durable version/document/chunk references,
  includes explicitly labeled attempted steps and missing information, and
  stores the canonical T09 payload as `REVIEW_READY`. Drafting and review create
  **zero tickets**.
- [revised_ticket_ui.py](../support/revised_ticket_ui.py) presents editable
  fields, then read-only exact title/description/platform/version/references.
  Separate **Confirm exact snapshot** supplies approval for that employee,
  action, and complete payload to a real local MCP child. Editing clears the
  review. The model never chooses or authorizes submission.
- Confirmation saves `SUBMITTING` before invoking MCP, then `CREATED` with the
  receipt or explicitly `RETRYABLE` with the same action/snapshot on failure.
  Uncertain submissions are not edited into new actions. Interrupted
  `SUBMITTING` requires operator inspection; automatic crash recovery is not
  implemented or certified here.
- Saved drafts and canonical simulated tickets are visible in **My requests**,
  separately from service-linked legacy tickets. Legacy filters/counts and
  Home/sidebar captions explicitly identify their service-linked scope.
  Clearing chat does not delete drafts. Existing legacy forms and guards are
  preserved; no service/contact is invented to bridge the two schemas.

## Verification and actual outcomes

### Local tests

The [command record](T10-command-log.txt) preserves failures as well as passes:

| Run | Actual outcome |
|---|---|
| Initial related group | 48 tests, 2 errors in 20.996 s: old synthetic snapshot fixtures lacked `doc_id` |
| Corrected related group | 48 passed in 19.439 s |
| Broader integration group | 99 passed in 116.964 s |
| Focused drafting/UI/requests group | 28 passed in 41.566 s |
| Final related regression group after all code corrections | **100 passed in 114.130 s** |

Coverage includes malformed/duplicate JSON, invented quoted platform/steps,
unknown citations, provider timeout/tool-call rejection, explicit fallback,
configured model/retry-zero/client closure, employee isolation, durable-ID
preservation/tampering, draft/review zero tickets, edited exact snapshot,
separate guarded real MCP confirmation, saved request visibility, and unchanged
legacy ticket behavior. The full-app AppTest verifies that an answer alone
does not draft, save does not submit, review has no editor fields, and the
independent confirmation persists the request. This is the related regression
group, not a claim that every repository test ran.

Pylance returned no diagnostics for the new drafting/workflow/UI modules,
answer contract, and app at the checks performed. The portal check reported
only two unused callback-parameter hints (`chat_page`, `request_page`), not
errors; these existing signatures were preserved. No dependencies were added.

### Exactly two authorized live drafting checks

[T10-draft-smoke.json](T10-draft-smoke.json) retains complete fictional inputs,
raw outputs, identity, checks, and prompt hash
`29864eb22a4e84f2f595b64e89e5d6bb74b6e8c56def9635128b0ffa4939758a`.

1. Fictional Demo Mail symptom: preserved the user's exact `Windows 11` and
   `I reopened Demo Mail`, selected supplied E1, and exposed missing information.
2. Fictional unknown-platform/no-attempts case: platform `null`, attempted steps
   empty, evidence empty, with device/error/scope questions rather than invented
   fixes.

Both produced valid model drafts, not fallback. Manual inspection found no
invented completed troubleshooting, diagnosis, contact, urgency, or impact in
these two samples. This small adherence sample does **not** prove general
factuality, relevance, or support for other providers. No further model calls
were made for UI verification.

### Isolated browser and independent SQLite readback

[T10-ui-check.json](T10-ui-check.json) preserves the actual saved draft/review,
receipt, canonical ticket payload, manual draft, and independent readback.
The browser preview replayed the first saved fictional draft and mocked
answer/retrieval; only explicit confirmation invoked real local MCP. It did
not use the active corpus or generate another model response.

Observed:

- Explicit draft action opened editable fields; no confirmation before review.
- Save opened read-only exact details and durable references.
- Separate confirmation created
  `SIM-daf773a66fb54c619bdf9b35ec0a6085`.
- My requests retained the record, including after preview restart/sign-in.
- The final layout showed the simulated record above **0 service-linked
  request(s) in this view**, with no ambiguous overall zero count.
- Simulated timeout visibly produced a manual fallback, blank unknown
  platform/steps, and no pre-review confirmation button.
- Independent SQLite check: one core ticket, two drafts (one created, one
  manual), zero legacy tickets, exact equality between stored review JSON and
  ticket payload JSON, and `quick_check` = `ok`.

Browser corrections are documented rather than hidden: the older page could
not click reliably, so a fresh page was used; waiting for a receipt failed
because the Created expander was collapsed, then opening it exposed the actual
receipt. Restarting the preview loaded the final imported portal layout.
An immediate post-login visibility check ran before the rerun completed;
waiting for the scoped count then passed. A final fallback wording correction
ensures its historical generation warning does not falsely imply that a later
confirmed request was never submitted.

## Remaining boundaries

- T11 is **not started**. Full edit/retry/conflict/restart/crash/concurrency and
  persistent-approval lifecycle certification remains pending. The basic
  restart observation above does not substitute for it.
- Strict schema, quoted fields, and reference membership cannot prove every
  free-text draft claim or evidence relevance. Human review remains mandatory.
- This is a local simulated service and UI separation, not production
  authentication/authorization or a real help-desk integration.
- No alternate-provider/T02A certification, held-out evaluation, model training,
  corpus/index activation changes, or latency improvement is claimed.

Final preservation checks confirmed active v2 manifest hash
`712eded0ee747782aa736fdb785ebef963e73a100c5d001b8fc44fef92770936`,
unchanged revised-plan hash and tracked corpus/lock, and clean whitespace.
The isolated preview was stopped; its exact helper scripts/database were
removed after readback was saved. The OS listener table reported no listener on
port 18527. Implementation, tests, reports, and raw evidence remain persistent.
