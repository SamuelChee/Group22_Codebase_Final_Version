# T11: confirmation and idempotency

## Status and scope

Implemented and verified against revised plan sections 13.7-13.9; awaiting human
review before T12. The user approved T11 after T10 and explicitly required
legacy code to remain unchanged. No provider calls, held-out data, evaluation
harness, corpus rebuild, or default/retriever changes were needed.

Readiness found two concrete T10 gaps: no separately persisted reviewed-payload
hash, and no explicit recovery for an interrupted `SUBMITTING` request. Three
new tests reproduced those gaps before implementation. T09 already supplied
the atomic unique-action MCP core; it was reused rather than replaced.

## Implementation

- [store.py](../support/store.py) adds `mcp_drafts.review_hash` using the existing
  additive migration mechanism. Existing non-null review JSON is fingerprinted
  byte-for-byte; state/action/review are not rewritten and no ticket or approval
  is created by migration. A saved reviewed hash is not an authentication token.
- [ticket_core.py](../support/ticket_core.py) shares the SHA-256 canonical
  payload hash helper with the workflow. Transactional replay checks employee,
  hash, and stored canonical payload; mismatched content is rejected.
- [ticket_workflow.py](../support/ticket_workflow.py) saves the exact review and
  hash together. Confirmation checks current owner/state, exact displayed JSON,
  canonical serialization, action ID, and hash before setting `SUBMITTING`.
  Editing/cancellation clears review and hash via an atomic conditional update,
  preventing a stale state check from reopening an already-submitting request.
- Approval remains a process-supplied digest bound to employee and every payload
  field, not a model argument. No model is called or allowed to authorize tools.
  Returned receipts require the exact fields, matching action, nonblank string
  identifiers/status/time, and a real boolean replay flag. Invalid receipts are
  failures, not displayed successes.
- Errors preserve the same snapshot/hash/action in `RETRYABLE`; no automatic
  repair/retry occurs. A normal repeated confirm is denied once another call
  starts, including double-clicks. The MCP core separately deduplicates replay
  and concurrent calls preserving the action ID.
- [revised_ticket_ui.py](../support/revised_ticket_ui.py) now displays a saved
  `SUBMITTING` snapshot read-only with **Recover exact snapshot**. The user must
  explicitly click it; loading/rerendering does not retry. Recovery can run even
  if a previous request is still in flight: both use the same action and content,
  so the unique-action transaction creates at most one ticket. Uncertain actions
  cannot be edited/cancelled into replacement content.
- Browser/controller restarts retain the employee-scoped draft in **My
  requests**, as approved in T10. Returning with the same demo username can
  recover it without original widget/chat state. This is not authenticated
  identity or isolation between browsers using the same username.

The existing warmer button text, separate editable/review/confirmation steps,
legacy ticket forms, service-linked counts, and provider identity behavior are
preserved. The reported legacy search timeout remains intentionally unfixed.

## Actual verification

### Tests and diagnostics

| Run | Actual outcome |
|---|---|
| Initial missing-behavior tests | 3 errors in 1.030 s: absent hash column/field and recovery function |
| First corrected workflow group | 16 passed in 17.230 s |
| Real MCP/lifecycle/core/drafting group | 29 passed in 58.360 s |
| Final related regression group | **110 passed in 154.786 s** |

The final group includes lifecycle, T10 drafting, answer contract, ticket core,
legacy tool boundaries/flows, UI/requests, validated chat, and versioned
knowledge. It is not a claim that every repository test ran.

Additional tests cover exact hash persistence/edit invalidation, hash tampering,
old-review migration, changed platform/evidence/content/version, forbidden edits
to uncertain/submitted actions, double-click contention, malformed receipts,
and read-only explicit recovery UI. The UI test injects a timeout, checks the
visible saved-state error, and confirms that rerender exposes the same-action
retry rather than silently submitting.

Pylance returned no diagnostics for workflow, core, store, revised UI, and the
proof runner. The lifecycle test file had only four unused variadic-parameter
hints in its fake-client methods; no error diagnostics.

### Persistent real MCP proof

[check_ticket_lifecycle.py](../scripts/check_ticket_lifecycle.py) runs bounded
fictional fixtures with a real SQLite database and real MCP subprocesses. It
reuses T09's independent raw JSON-RPC driver for discovery, authorization denial,
concurrent calls, and conflict. Child environments exclude provider credentials,
dotenv loading, and tracing. Draft generation alone is stubbed with newly
authored fictional fields; no model, embedding, retrieval, or held-out input is
used.

[T11-lifecycle-proof.json](T11-lifecycle-proof.json) retains actual results,
receipts, process commands/PIDs where captured, controller exits, and independent
database readback. Full raw protocol/controller logs and the SQLite database
remain in `artifacts/t11-lifecycle-proof-001`.

| Property | Actual check |
|---|---|
| Cancellation | Cancel before/after review; confirmation denied, zero tickets |
| Edit/approval | Editing clears review/hash; old displayed snapshot and old process approval denied for changed content |
| Lost response | Real MCP commits one ticket, then injected `TimeoutError`; draft visibly remains RETRYABLE with identical snapshot/action/hash |
| Restart | Fresh controller process and fresh MCP server retry return the original ticket with `replayed=true` |
| Concurrent idempotency | Two separately initialized/discovered stdio servers released by a barrier call the same new action; one insert and one replay, same ticket ID |
| Conflict | Same action with changed content and newly computed approval is still rejected |
| Intentional new action | Identical title/details under a fresh random action create a different ticket |
| Interrupted before call | Controller exits abruptly via `os._exit(73)` after SUBMITTING is persisted but before MCP call; explicit fresh-controller recovery creates one ticket |
| Interrupted after commit | Controller exits abruptly via `os._exit(73)` after actual MCP commit/clean tool-client exit but before workflow receipt persistence; explicit recovery replays the original ticket |
| Independent readback | Five exact canonical core payloads/hashes match the five CREATED drafts and ticket IDs; zero legacy tickets; SQLite quick_check is ok |
| Scope | Other employee sees no drafts/tickets; no authentication claim |
| Shutdown | All four raw-protocol child servers exit 0 without forced shutdown; crash-injection controllers exit the expected 73 and recovery controllers exit 0 |

There are five intentional fictional core tickets across these scenarios, not
five duplicates of one action. No claim is made about deduplication between
unrelated new action IDs. The proof refuses existing output/report paths.
See the [command/outcome record](T11-command-log.txt) for exact invocations,
failures, and preservation checks.

Final independent verification reopened the retained database and all four raw
stdout logs: each log contained three valid MCP JSON-RPC messages, all four
servers exited 0 without forced shutdown, and controller exits matched the two
intentional crash injections. Five CREATED review/payload/hash/receipt matches
and two cancelled drafts were verified, with zero legacy tickets. Active v2
manifest hash, revised-plan hash, tracked corpus, dependency manifests, and
excluded legacy files are unchanged; whitespace was clean. Proof artifacts
remain persistent. No preview server was started for T11.

## Limits and next gate

- Application code is the trusted local execution controller. The MCP server
  validates approval capabilities and deduplicates; it does not independently
  prove a human clicked a button. Username sign-in and developer/demo modes are
  not production authorization.
- Recovery preserves an existing saved action. Losing the database/action ID or
  intentionally drafting a new request is not deduplicated against prior actions.
  Employee-scoped saved drafts follow the explicit T10 approval, not a new
  cross-browser authentication mechanism.
- Crash injection covers two specified controller boundaries and response loss,
  not every instruction boundary, host power loss, filesystem corruption, or
  distributed remote-ticket service semantics.
- Draft truth/relevance still needs human review. This is local simulated
  ticketing, not delivery to a real support organization.
- No evaluation harness/T12, held-out evaluation, fallback-provider rehearsal,
  legacy runtime fix, or latency improvement is claimed.
