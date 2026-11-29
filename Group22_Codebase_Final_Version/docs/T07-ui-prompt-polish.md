# Bounded UI polish and prompt tuning after T08

## Scope and implementation

The user explicitly approved this refinement rather than deferring it to release
packaging. It does not begin T09 or change retrieval, approved models, corpus
content, index integrity checks, version activation, or ticket behavior.

- **Answers:** the validated prompt leads with the answer/next action, uses short
  paragraphs or steps as appropriate, asks one focused clarification, and avoids
  copying runbooks or listing unrelated possibilities. Necessary safety,
  platform, version, and escalation qualifications must remain. There is no
  runtime truncation, answer rewriting, or automatic repair.
- **Unsupported requests:** one sentence acknowledging the gap and suggesting
  the appropriate support team, using an explicit sentence pattern. Only a
  contact explicitly documented for that request may replace the generic team;
  no inferred department, manufacturer suggestion, invented address, or ticket
  promise. No inventory of unrelated documents.
- **Citations:** `answer_json_v2` deterministically rejects any
  `insufficient_evidence` response with evidence IDs or inline citations.
  Relevant clarification citations remain allowed. A violation is an explicit
  runtime/validation error with the original raw output retained, not an
  apparently successful stripped answer. The checker still does not establish
  claim support, relevance, or truth.
- **Evidence:** source/version/E-number and version-specific full-article
  navigation remain unchanged. Reading previews render Markdown normally,
  convert HTML to non-executing readable text, and display already-extracted
  plain text from other source types. No binary PDF/Word ingestion was added.
  HTML script/style/head/template content and image/URL attributes are not
  rendered. Markdown rendering uses `unsafe_allow_html=False`.
- **Preview bounds:** at most 1,000 characters and two complete text blocks;
  word overlap with that turn's question selects blocks deterministically and
  source order is preserved. Heading-only blocks are skipped for long Markdown.
  Fenced code, indented code, contiguous lists, and tables are not cut mid-block.
  Oversized blocks are skipped rather than cut mid-instruction; if none fits,
  an explicit notice points to the full excerpt. Unmatched/empty questions use
  deterministic source-order fallback. These are reading/navigation previews,
  not summaries or verified relevance selections, and may omit warnings or
  context. The UI explicitly directs readers to the complete procedure.
- **Full evidence:** **Full supplied excerpt** renders the complete reading view;
  its collapsed **Original supplied text (unchanged)** retains the exact text
  that was supplied, including original formatting. The immutable bundle is not
  changed. Short excerpts are displayed without shortening.
- **Identity:** collapsed **Info** contains the recorded provider/operator and
  exact requested model for each response in both engines. There are no vendor
  special cases or guessed friendly model names. Changes to settings do not
  relabel history; this does not certify a gateway's underlying model.
- **Chrome:** removed the chat hero banner and stale hardcoded v1 greeting.
  Common requests are existing native Streamlit buttons styled as rounded
  chips, with hover/focus treatment, a click-to-fill explanation, and unchanged
  explicit-send behavior. No HTML forms or auto-submitted model requests.
- **Modes:** demo continues to omit technical response details, timings, uncited
  passages, and operations dashboard. Development retains them separately.
  Exact evidence and discreet developer access remain available as approved.

The prompt/contract changes apply to new **validated** turns. Legacy generation,
screenshot, status, and ticket orchestration prompts are unchanged. Historical
responses, earlier contracts, and T06/T08 smoke outputs are not rewritten or
retrospectively certified. Start a new conversation to demonstrate the new prompt.

## Actual verification

### Local regressions

The final related run passed **88 tests in 100.137 seconds** across evidence
formatting, strict contract/generation, repeated-loop validated chat, full UI,
versioned sources/activation, tool boundary, tickets, and requests. Tests include:

- Citation-free abstention, cited-abstention rejection even with relaxed answer
  citation settings, raw-output preservation, and exactly one generation.
- Clarification citations remain accepted; no post-hoc citation removal.
- Markdown/HTML/plain extracted text, bounded query-selected paragraphs,
  deterministic fallback, whole oversized-block handling, code/list/table
  boundaries, HTML numbering, safe renderer flags, and exact original text.
- Per-response Info starts collapsed; recorded identity survives configuration
  changes; no banner; chip sends a frontend prefill but makes no model call.
- Demo has no response diagnostics; unsupported responses have no cited cards;
  supported exact evidence/source/version remains accessible; legacy/tickets
  and versioned links retain their regression coverage.

Three earlier test attempts failed on newly authored test expectations, not
application exceptions: trailing preview whitespace, Streamlit chat-input
trigger-state reset, and a mistaken expected friendly status string. These were
corrected from observed implementation/widget facts. No failures are omitted
from the [command record](T07-polish-command-log.txt).

Pylance reported empty diagnostics for the final evidence helper, answer
contract, and app modules. No dependencies were added.

### Authorized fictional provider checks

The user authorized exactly **three** newly authored fictional DeepSeek calls,
without retries or repairs. No corpus passages, personal history, or held-out
questions were sent. [Original results](T07-polish-live-smoke.json) retain the
complete supplied fixtures, raw outputs, prompt hash, status checks, and timings:

| Case | Observed result | Assessment |
|---|---|---|
| Office chair | `insufficient_evidence`, 36 words, no citations | **Partial failure:** two sentences and an inferred facilities/workplace team absent from evidence |
| Email | `clarify`, 13 words, one question, E1 | Concise and relevant to the fictional supplied clarification |
| Supported printing | `answer`, 53 words, E1 | Preserved Windows 11/demo/own-job limits, next step, and shared-service safety; no destructive step suggested |

The initial runner's exit 0 checked only statuses/word budgets, not complete
prompt adherence. Manual review identified the abstention failure and it was
reported to the user before any additional call.

The user then explicitly authorized a strengthened prompt and **one new chair
check of that revision**, again without retries. The
[revised result](T07-polish-revised-chair-smoke.json) was:

> I don't have information about adjusting the lumbar support on an office chair in this knowledge base; please ask the appropriate support team for guidance.

It is **25 words, one sentence, no citations, no inferred named team**. The final
prompt hash is recorded in that report. Email/printing were sampled under the
preceding prompt revision, not rerun under the final one; no claim otherwise.
One successful revised chair sample is not a universal model-adherence guarantee.

Total for this refinement: **four calls under two explicit authorizations**.
Generation/client durations are observations only, not retrieval/UI latency
measurements, a speed improvement, or evidence that startup warm-up is needed.

### Browser presentation checks

A temporary attached preview used a separate fictional database, mocked
retrieval/generation, saved provider outputs, and display-only fictional
Markdown with extra background paragraphs. It made no additional provider calls
and did not touch active bundles.

Observed in demo:

- A native email chip had a computed 20px radius, filled the frontend input, and
  left only the initial greeting until explicit Send.
- Concise clarification and supported response displayed without technical
  provider/model text in the main view. Info opened the exact configured
  fictional operator and requested model; no vendor mapping was involved.
- Cited source/version appeared in its card. The bounded reading preview omitted
  unrelated background, and the complete view rendered headings as headings,
  not literal Markdown. The original panel retained the heading and omitted
  background text. Response details was absent.
- A screenshot of the supported response, chip sidebar, and open preview was
  inspected.

An initial automation selector used the legacy input placeholder and timed out;
the visible validated input was used instead. After opening the long original
excerpt, two attempts to clear for an additional chair screenshot timed out
waiting for the offscreen button to be visible/enabled/stable, including one
explicit scroll attempt. That extra browser chair check is **not** claimed as
passed; deterministic AppTest covers its citation-free rendering. The preview
server showed no application traceback. This automation limitation did not
justify a speculative application change.

See the command record for server shutdown, exact temporary-file cleanup, final
whitespace/runtime-pointer/plan checks, and the final renderer test after the
plain-language preview-caption adjustment.
