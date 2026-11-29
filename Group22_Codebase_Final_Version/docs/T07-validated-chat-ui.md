# T07 opt-in validated answer UI

## Status and approved scope

Implemented and reviewed for T08 progression; T08 is documented separately.
The historical implementation/verification below precedes the subsequently
approved [UI/prompt polish](T07-ui-prompt-polish.md), which supersedes the
earlier prompt-unchanged statement and literal-text evidence presentation.

The user approved T06 and chose:

- **Opt-in validated v1 chat** on the isolated corpus database, preserving existing chat by default.
- An **explicit dense/hybrid development selector**, with no automatic winning retriever or default-selection claim.
- A text-only validated path with progress, checked answers, exact evidence, provider/model metadata, and explicit errors.
- Preservation of the existing screenshot, service-check, and ticket workflow outside that path.
- One actual DeepSeek UI generation using only the existing T06 fictional fixture; no T03 corpus transmission during agent validation.

## Implemented behavior

[validated_chat.py](../support/validated_chat.py) connects the pinned T04 dense or T05 hybrid top-three passages to T06's response-local E1-E3 contract. Retrieval verifies the snapshot and exact source fields before generation. The immutable evidence bundle and model settings are pinned for the turn; settings are not reread after retrieval.

[app.py](../app.py) exposes **Use validated v1 development chat** through **Tools → Developer portal → Presentation**, unchecked by default and disabled unless `SUPPORT_DB` resolves to the isolated `data\t03-corpus-v1.sqlite3`. Selecting it requires an explicit **Validated development retriever** choice. Dense and hybrid conversations are separated from each other and from existing chat. The approved refinement below supersedes the earlier employee-page control placement.

This development path:

- Displays **Retrieving**, **Generating**, then **Checking references** progress.
- Yields only the completed validated answer, never provisional JSON/model text. The existing default chat retains its prior streaming behavior.
- Shows configured provider/model, status, cited exact supplied text, source, corpus version, and E-number. Development presentation additionally shows retriever, timings, hashes, chunk IDs, and uncited supplied passages.
- Labels each supplied passage as cited or supplied-but-not-cited, retaining the exact excerpt even if the underlying article is subsequently edited.
- Offers article navigation separately from the immutable excerpt; an article link is not represented as an exact-passage citation.
- Gives an explicit runtime-error notification for retrieval, generation, or validation failures. Raw output remains in session result metadata for analysis and is not rendered as a checked answer.
- Uses the tested DeepSeek `deepseek-flash` configuration and native JSON mode, with automatic API retries disabled. Untested chat models fail explicitly.
- Sends only the current question and supplied evidence, not prior personal conversation history. It does not pretend to resolve ambiguous follow-ups.
- Is text-only and does not invoke service-status/ticket tools or draft tickets. Switching the option off returns to the existing workflow, including screenshots and human-reviewed ticket forms.

The UI explicitly warns that submitted questions and retrieved synthetic passages go to the configured DeepSeek API and that personal/sensitive information must not be entered.

T06's prompt/format did not change; only an optional phase callback was added before validation. The model factory gained an optional retry override; existing callers retain their previous settings.

## Approved presentation separation and dynamic identity refinement

The user approved this additional bounded T07 refinement, rather than waiting for T15 release packaging:

- **Employee chat:** answers, readable errors, pinned provider/model, cited source cards, and a concise synthetic-data/scope disclosure. The engine checkbox and retrieval selector are no longer rendered here in either presentation mode.
- **Developer page:** a separate route reached from an upper **Tools** popover, not a main navigation tab. Its **Presentation** workspace contains development/demo mode, opt-in validated chat, and explicit dense/hybrid selection. Changes are applied together and retained for the session, not written as global retrieval defaults.
- **Demo presentation:** response details, uncited candidate inspection, traces, and timing diagnostics are not rendered. The operations dashboard is not registered as a route or shown in navigation. Source-card headings contain only E-number/title; opening a card shows its real corpus version, source, and unchanged exact excerpt.
- **Development presentation:** retains collapsed response diagnostics and uncited supplied evidence. No content has been rewritten to make a source appear production-authored.
- `SMARTIT_UI_MODE=development|demo` sets the startup default; invalid values display a configuration error and stop. A fresh session, sign-out, or restart resets overrides. The existing chat remains the default in both modes; validated chat still requires the isolated database and an explicitly chosen retriever.
- By explicit user choice the Tools/developer link remains reachable in both modes. Hiding operations/diagnostics is presentation separation, not authorization or production hardening.

Provider labels no longer contain DeepSeek-specific model/endpoint detection. `CHAT_PROVIDER_LABEL`, or SQLite **Models → Provider display name**, names the actual configured vendor/operator. If blank, the API hostname or local Ollama label is shown without guessing a vendor from the model name. Both legacy model turns and validated turns capture provider ID, display label, and requested model from the same configuration used to construct the model. That metadata is saved with each response and never recomputed from later configuration. These labels identify the configured operator and requested model, not independent proof of a gateway's underlying model. Older messages lacking recorded identity are not retroactively assigned a vendor.

Validation:

- An initial 76-test run had two test-harness errors from using an unsupported AppTest session-state attribute; corrected with supported membership checks. No application exception caused those failures.
- The corrected focused run passed **13 tests in 10.575 seconds**.
- The related final regression group passed **78 tests in 86.449 seconds**, including validated contract/lifecycle, mode settings/navigation, dynamic provider/model identity, history-label retention after settings changes, legacy chat, tool boundary, requests, tickets, and model configuration.
- After moving the actual corpus version from card headings into source-card contents, **17 focused source-card/developer tests passed in 21.009 seconds**.
- Browser verification used only a temporary isolated database, fictional T06 passage, mocked retrieval, and mocked generation. The actual configured test label **Fictional demo operator · deepseek-flash** rendered; demo had zero checkboxes, no Response details, and no operations dashboard link. Exact source text remained inspectable, and Tools opened the developer link in demo. The final source-heading/version placement was checked by AppTest after this browser check.
- Browser testing exposed a new masthead overlay intercepting Tools clicks. Header layout/CSS was corrected and normal clicking succeeded. Full-bleed header/navigation overflow was clipped to avoid a horizontal page scrollbar. A mistaken browser button selector for a radio control, and a reload requiring sign-in again, were corrected; neither is reported as an application failure.
- Pylance reported no diagnostics for app, developer, model settings, assistant, or validated-chat modules. The eight resolved `save_chat` call sites were signature-compatible; test callbacks retained unused-parameter hints only.

No external model API call, held-out data access, prompt/schema change, integrity-check removal, latency optimization, retriever winner, model approval expansion, or T08 work. Preview helper/database were deleted and its port verified closed. Command-by-command outcomes remain in [the command record](T07-command-log.txt).

## Verification evidence

- Initial focused integration: **8 tests passed in 9.200 seconds**.
- Related regressions: **69 tests passed in 62.064 seconds**, covering new dense/hybrid UI turns, explicit selection, errors, evidence, current-question-only behavior, model settings, contract validation, and existing chat/ticket/request/tool-boundary behavior.
- Tests assert all three phases precede the one answer chunk, raw invalid output is never displayed as an answer, wrong database/provider/retriever prevents generation, and empty/retrieval-failed cases remain distinct.
- Real local dense and hybrid retrieval each reproduced their recorded T05 top-three IDs and exact text, with pinned version/hash, yielding six verified passages. No chat API calls or corpus transmission occurred in that check.
- **One authorized actual DeepSeek UI generation** used T06 case `format-dev-01` and its fictional passage. It passed validation, rendered the checked answer, showed exact evidence and provider/model, and completed in **3336.9 ms** with no UI errors or tickets. No retries or repairs were attempted.
- The [live UI observation file](T07-live-ui-check.json) preserves actual raw output, result metadata, displayed captions/passages, and phase sequence.
- The live API check explicitly substituted only the retrieval bundle with the authorized T06 fixture; it is not an unmocked T03-corpus-to-API test. Local pinned retrieval was verified independently.
- Pylance found no diagnostics in the updated app, new chat module, answer contract, or model settings. Signature checks found all six model-factory and eight contract-generation call sites compatible.
- [Command outcomes](T07-command-log.txt) distinguish mocked tests, local retrieval, and the one actual API call.

These are functional/development observations, not a latency guarantee, accuracy evaluation, or proof that cited text entails every claim.

### Follow-up: repeated-turn runtime error fix

After the initial checks, the user reported `generation_failed` on an unsupported question after a successful turn. Read-only activity inspection confirmed the failure type was `RuntimeError`. A new local keep-alive HTTP reproduction returned valid insufficient-evidence JSON, but the second turn on a separate event loop failed with **`RuntimeError: Event loop is closed`**.

The installed model adapter caches its default async HTTP client. Reusing that client's live connections across successive Streamlit turn event loops caused the reproduced failure; the unsupported question was not the cause. Validated chat now owns and closes a separate async HTTP client within each turn. The model factory accepts that optional explicit client while preserving defaults for existing callers.

The reproduction now completes three successive separate-loop turns successfully as `insufficient_evidence`. **46 focused regression tests passed in 30.590 seconds**, covering the real local HTTP lifecycle, answer contract, model configuration, and full UI module. Pylance reported no new-chat diagnostics and all six factory call sites remained compatible. No external API request was made for this diagnosis or fix; the earlier live API evidence remains historical, not a post-fix live-provider result.

Restart the Streamlit application after applying the change so its loaded modules use the fixed client lifecycle. Technical failures remain labeled errors; they are not converted into unsupported-answer abstentions.

### Approved refinement: compact presentation and phase timings

The user approved this bounded follow-up after the initial UI proved too diagnostic-heavy:

- The normal caption identifies **DeepSeek · deepseek-flash**, a readable outcome, and elapsed seconds. `openai` remains the internal compatible-API adapter ID, shown only in collapsed diagnostics, not misrepresented as the model vendor.
- Each cited source is a compact collapsed card headed by its E-number, title, and corpus version. Opening it reveals the unchanged exact supplied excerpt and an article link. Uncited supplied text is separated into **Other supplied passages** instead of appearing as supporting citations.
- **Response details** starts collapsed and retains raw status/adapter identifiers, source/chunk IDs, the full corpus hash, technical error code/type, and the limitations of reference checking. It does not expose raw invalid model output as an answer.
- Errors use a readable failure notification, with technical details available on demand. The answer text itself is rendered unchanged; no regex paragraph rewriting, second model call, or prompt/schema change was added.
- The opt-in greeting and input placeholder no longer advertise screenshot input in a text-only mode. Existing default chat copy and attachments are unchanged.

New turns persist `timings_ms`: retrieval (including integrity checks and local embedding), generation (request preparation, API wait, and response handling until checking begins), validation (application-side format/reference checks), and setup/cleanup overhead. Each stage is measured using a monotonic clock. Unreached stages remain `null`, not zero or fabricated timings. Total pipeline time includes those stages and setup/cleanup, but excludes subsequent diagnostic-event persistence and Streamlit rendering/rerun. Rounding can cause a small difference between displayed component sums and total.

Older session responses retain their original total time and show that phase timings were not recorded. No breakdown was retrospectively invented for the user's 9472.5 ms observation. These measurements do not by themselves make generation faster or establish its bottleneck; inspect the next actual response's timings before optimizing. Integrity checks and the per-turn HTTP-client lifecycle remain intact.

Verification: **48 related tests passed in 34.483 seconds**, including exact controlled-clock values, timing of failed phases, old-message compatibility, collapsed cited/uncited evidence, unchanged answer text, and the previously fixed repeated-event-loop lifecycle. The final app diagnostics were empty; the test module had only unused callback-parameter hints, not type/syntax errors.

The integrated-browser check used saved fictional T06 output and mocked model/retrieval, with an isolated preview database. A screenshot confirmed two compact source cards and collapsed diagnostics; opening diagnostics showed all four measured timing components. No new API calls, held-out data, latency optimization, or live-provider speed claim. The temporary server/helper/database were stopped and removed. Exact command outcomes are appended to the existing command record.

## Try the opt-in path

Start the app with the existing isolated database, as described in [T04](T04-dense-retrieval.md). Keep local Ollama available and the tested DeepSeek environment settings configured.

Open **Get support**, enable **Use validated v1 development chat**, then explicitly choose dense or hybrid. Submit a non-sensitive fictional text question. Open a cited E-number source card for its exact excerpt, or **Response details** for timings and technical metadata.

Turning the checkbox off restores the original support workflow and its separate conversation. Neither the shared database nor generic retrieval defaults are changed.

## Remaining boundaries

No known T07 implementation blocker remains. No T08 atomic bundle activation, retriever-default selection, context-budget tuning, held-out evaluation, provider comparison, query rewriting, screenshot validation, or new ticket feature was implemented.

The normal support workflow remains legacy behavior by explicit approval; validation is not claimed for it. The new path is development-only and not a general production authorization boundary. Existing username-only sign-in and developer access remain the repository's previously documented limitations.

T08 requires separate approval and acceptance evidence for versioned rebuild/activation. New providers require the same format checks before format reliability is claimed.
