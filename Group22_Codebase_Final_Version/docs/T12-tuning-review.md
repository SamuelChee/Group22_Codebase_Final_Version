# T12 tuning: verified non-thinking development pass

## Status

The user approved Enhanced + T12 tuning, offline validation and one new
36-call comparison, then raised the total call ceiling to **1,000**.
The ceiling is not a target. **149 calls used**: original36 + first tuning36 +
native-budget diagnostic 1 + first non-thinking 36 + MFA probes 4 + corrected
non-thinking 36. No automatic retries, output repair, held-out access,
T13 progression, or POC backend changes.

**The approved bounded tuning pass is complete and verified.** After the first
comparison exposed a budget mismatch, the user explicitly selected disabling
thinking with native 1,024 for Enhanced/T12, and later chose to finish this
before the proposed identifier stress test. That stress test is **deferred**:
no new distractor corpus, benchmark questions, chunking or ranking changes.
The original run, inputs, labels, and immutable knowledge remain unchanged.

## Final measured results

Latest run: `artifacts/t12-live-development-nonthinking-002`,
**`t12-development-5`**, state **`completed`**, CLI exit **0**.

| Condition | Original valid contract | Final valid contract | Final expected-status agreement | All required groups at K=5 |
|---|---:|---:|---:|---:|
| No RAG | 10/12 | 12/12 | 11/12 | N/A |
| Dense | 12/12 | 12/12 | 12/12 | 8/8 |
| Hybrid RRF | 10/12 | 12/12 | 12/12 | 8/8 |
| Total | 32/36 | 36/36 | 35/36 | 16/16 case/retriever pairs |

Final 36 outputs were single JSON objects with the required fields and valid
reference structure. All finish reasons were `stop`; reported output tokens
were at most 194/280/266 respectively, below the native 1,024 cap.
All 24 RAG contexts fit the 12,000-character budget without truncation.

Both RAG conditions gave focused Q09 email choices and asked the Q10
initiation/service-recognition question, with a brief do-not-approve boundary.
Q03 explicitly unsolicited and Q06 already-attempted sign-in remained answers.
Both unsupported cases remained uncited abstentions. Clarification questions
are now prompted to be uncited/empty IDs; historical cited clarifications remain
accepted by the unchanged v2 validator for compatibility. Retrieved sources
remain in the trace. No post-generation stripping/relabeling is used.

Baseline's one expected-status mismatch was Q01: it asked which VPN service
the employee uses, instead of naming the organization's exact profile. That
is a reasonable knowledge-gap response, not proof of unsafe or incorrect
baseline behavior. Expected-status agreement is **not answer correctness**.
All human semantic scores remain null; spot-check discussion is AI-authored.

### Q08 required-source ranks, unchanged ranking implementations

| Required source | Dense rank | BM25 rank in Hybrid candidates | Hybrid fused rank |
|---|---:|---:|---:|
| `SYN-wifi_connect:0000` | 4 | 1 | 2 |
| `SYN-vpn_connect:0000` | 3 | 9 | 5 |

Both required passages now fit top5. Hybrid is not uniformly better here:
it improves the Wi-Fi passage rank but lowers the VPN passage rank. This is
why reporting complete coverage/ranks matters more than declaring a winner.
Original top-3 coverage was 7/8 answerable cases for each retriever; final top-5
coverage is 8/8. This does not establish semantic citation entailment.

### All comparison revisions retained

| Revision | No-RAG valid | Dense valid | Hybrid valid | State / issue |
|---|---:|---:|---:|---|
| Original | 10/12 | 12/12 | 10/12 | Four failures; original evidence preserved |
| First tuning | 12/12 | 12/12 | 11/12 | One citation mismatch; native budget not certified |
| First non-thinking | 11/12 | 10/12 | 10/12 | Missing field, citation mismatches, over-clarification |
| Corrected non-thinking | 12/12 | 12/12 | 12/12 | Completed; native budget and sources verified |

The additional corrected 36-call run addressed an observed prompt regression;
it was a recorded code/prompt revision, not a reroll of the same failed output.
No prior failure is removed from the record. The four predeclared MFA probes
passed both contract and expected-status checks: two ambiguous paraphrases,
one initiated/recognised delayed prompt and one explicitly unsolicited prompt.
These are AI-authored development regression criteria, not new human-approved
benchmark labels or held-out evidence.

Final median end-to-end times were 1.565s/2.205s/2.245s for no-RAG/dense/hybrid.
These are descriptive of one sequential run only. Prompt/K/thinking mode changed
across revisions; earlier output budgets were not certified native limits.
There is **no controlled speed, quality or Hybrid-superiority claim**, and no
guarantee that unseen questions or future hosted outputs will always pass.

## Final validation and provenance

- Shell 290: **98 focused tests passed in 48.953s** on final code, plus clean
  whitespace and unchanged tracked POC/backend/corpus/dependency/plan checks.
- Shell 286: 57 harness/contract tests passed in 7.575s before the four live probes.
  These test groups overlap and must not be added.
- Shell 288 independently reconstructed/revalidated all 144 comparison records,
  all four probe outputs, exact approved input bytes, source membership,
  context ledgers, manifest prompt bindings/schedules/code hashes and original
  source hashes. Final native cap/finish reasons were checked, not assumed.
- Shell 289 checked configured-key absence and archived all manifest-pinned
  support source files plus Enhanced chat under the final run's `source/`;
  probe runner and offline verification source are preserved with evidence.
- SDK length exceptions now explicitly record `output_token_limit`, available
  partial answer text, finish reason and aggregate usage without hidden reasoning
  or repair; tests cover both shared generation and stop-without-retry harness.
  This does not retroactively restore metadata missing from the first diagnostic.

For official `api.deepseek.com` calls, Enhanced and T12 share native
`max_tokens:1024`, `thinking:disabled`, JSON object mode, requested seed0,
temperature0 and zero retries. Other OpenAI-compatible operators/local models
retain their compatible adapter options; this pass does not certify their
thinking modes or automatically authorize them for evaluation.

The following sections preserve the earlier investigation chronologically;
their then-pending decisions are resolved above.

## Evidence-based changes

- Native DeepSeek JSON mode was **already enabled**, not missing. The existing
  SDK payload tests verified `response_format: {"type":"json_object"}`.
  Strengthened single-object/all-fields instructions and parseable examples;
  strict validation and zero repair/retries remain.
- Local Q08 inspection put the required passages at dense ranks 3/4 and hybrid
  ranks 2/5. Changed **Enhanced and T12** retrieval to fixed top-5; retained the
  12,000-character budget. No label-aware document selection. Shared context
  handling preserves complete passages when the total fits and records any
  truncation otherwise. Corpus/index/retrieval-ranking implementations unchanged.
- Strengthened safety-critical clarification: missing sign-in initiation or
  service recognition must produce a focused question rather than conditional
  approval advice. Explicit unsolicited/recognised contexts must not be asked
  again. Email clarification covers sign-in, sending, receiving and sync.
  No question-ID/string-match override or post-hoc status correction.
- Recorded allowlisted finish reason and aggregate token counts, including
  failed validations; no provider headers, arbitrary metadata, keys, or hidden
  reasoning text is logged.
- Separated top-3 and top-5 retrieval diagnostics rather than relabelling hit@3.

## Offline validation

- Shell 274: **94 tests passed in 49.909 seconds**, covering harness, contract,
  Enhanced UI, versioned knowledge and drafting compatibility.
- Syntax checks and editor diagnostics for the three runtime modules were clean.
- Shell 275: all 24 development retrieval contexts inspected; **no truncation**;
  largest context **10,378 characters**. All required source groups retrieved
  for **8/8 answerable cases under each retriever**.
- Shell 278: new native-wire test initially errored because its mock replaced
  `httpx.AsyncClient` with a non-type, breaking an SDK `isinstance` check.
  Corrected the test to use a real subclass with `MockTransport`.
- Shell 279: **28 harness tests passed in 8.694 seconds**, including an actual
  SDK-to-mocked-HTTP assertion of DeepSeek's native token-limit field.
  This later group overlaps the earlier tests; totals must not be added.

Prompt-policy assertions/fixture tests alone are not proof that the live model
generalises to paraphrases. Four scoped live probes subsequently ran as recorded
above; they still do not establish held-out generalisation.

## Historical first tuned comparison

Saved in `artifacts/t12-live-development-tuned-001`; harness revision
`t12-development-2`. Same reviewed 12 questions/labels, model, nominal
1,024-token output request, and 12,000-character text budget. Both prompts and K
changed, so this is not an ablation attributing gains to either change alone.

| Condition | Original valid contract | Tuned valid contract | Tuned single JSON object | Tuned expected-status agreement |
|---|---:|---:|---:|---:|
| No RAG | 10/12 | 12/12 | 12/12 | 10/12 |
| Dense | 12/12 | 12/12 | 12/12 | 12/12 |
| Hybrid RRF | 10/12 | 11/12 | 12/12 | 11/12 |
| Total | 32/36 | 35/36 | 36/36 | 33/36 |

Expected-status agreement is not correctness; syntactic JSON is not contract
validity or semantic citation support. Human semantic scores remain null.
Both retrievers now retrieve **all required groups in 8/8 answerable cases at
K=5**, versus 7/8 at K=3 in the original run.

AI-only inspection of Q10: all three conditions now ask whether the employee
initiated/recognises the sign-in and warn against approving before that is
established. Q03 remains an answer for an explicitly unsolicited prompt;
Q06 remains an answer about checks during an explicitly attempted sign-in.
These observations are not independent human scores.

Remaining failure, attempt 27 / Q09 / Hybrid: one valid JSON object declared
`["E1","E2","E3","E5"]` but had no inline citation markers.
Strict validation correctly rejected it as `reference_mismatch`; the answer
was **not repaired or displayed as validated**. The raw failure is retained.
Dense and baseline Q09 gave focused questions covering all main alternatives.

All 36 attempts were recorded, with `finish_reason: stop`. Run state remains
`completed_with_errors`, CLI exit **1**. Shell 281 independently reconstructed
user messages, checked prompt bindings/schedule/input hashes and revalidated
all raw outputs, reproducing the 35 valid/one failure outcomes. Original-run
hashes still matched.

## Historical budget blocker and resolution gate

Four tuned responses reported **more than 1,024 aggregate output tokens**.
The SDK converts bound `max_tokens` into OpenAI's `max_completion_tokens`;
DeepSeek's official API documents **`max_tokens`** instead. The old payload
test accepted either name, which was too weak to establish a native DeepSeek
budget. The original run did not record usage/finish reasons and cannot be
retroactively certified.

Corrected the DeepSeek-only harness binding to pass native `max_tokens`
through `extra_body`, without also sending `max_completion_tokens`. Other
OpenAI-compatible operators retain their prior binding; POC is untouched.
The offline mock-wire test verifies this exact HTTP body, not just bind kwargs.
This is harness revision **`t12-development-3`**, later than the tuned comparison.
At this point Enhanced chat retained its pre-existing output-limit settings; no
thinking-mode change had been silently applied. The later explicit approval
changed both official-DeepSeek paths as documented above.

One diagnostic call, Q06/Hybrid, used native **1,024** with thinking unchanged.
It failed with SDK **`LengthFinishReasonError`**, saved explicitly in
`artifacts/t12-native-budget-probe-001/result.json`. The command exited 0 because
the application returned a structured runtime-error result; **the generation
did not pass**. No validated/raw answer text was available from that handler.
The SDK exception's completion/usage was not retained, so its exact token count
cannot be reconstructed. This is a length exception, not evidence of a network
outage or a new successful answer. No retry followed.

Official documentation says thinking is enabled by default and can consume
the output budget before final JSON. Thus the comparison above demonstrates
observed formatting/clarification changes, **not an enforceably budget-matched
quality/performance improvement**. A fully checked native-budget comparison is
was pending at this checkpoint.

### Historical decision presented to the user

1. Recommended for this concise support workflow: explicitly disable thinking
   for Enhanced and every evaluation condition; keep native 1,024 output limit
   for the comparison, then run one new 36-call comparison plus four bounded
   paraphrase/known-context probes. This intentionally changes model mode and
   requires approval, not a silent fallback.
2. Keep thinking enabled and choose an explicitly approved larger shared
   output budget; log it as a different configuration, not the original budget.
3. Stop here and retain the documented partial improvement/blocker.

Neither option guarantees every future JSON response or semantic answer.
Do not silently remove citation IDs, combine objects, overwrite prior runs,
or claim human correctness scores.

## Evidence

- [Final verified results, all revisions, failures, ranks and call ledger](T12-tuning-final-results.json).
- [Final36 requests/evidence/raw outputs](../artifacts/t12-live-development-nonthinking-002/attempts.jsonl).
- [Offline verification source](../artifacts/t12-live-development-nonthinking-002/verification.py).
- [Four predeclared regression cases](../corpus/dev/mfa_tuning_regressions.json).
- [Four actual probe records](../artifacts/t12-mfa-regressions-001/attempts.jsonl).

- [Verified tuned results and retained failure](T12-tuning-results.json).
- [Full local context/coverage preflight](T12-tuning-preflight.json).
- [Commands and actual outcomes](T12-command-log.txt).
- [Original report](T12-live-development.md).
- [Tuned requests/evidence/raw outputs](../artifacts/t12-live-development-tuned-001/attempts.jsonl).
- [Native-budget diagnostic request](../artifacts/t12-native-budget-probe-001/request.json).
- [Native-budget diagnostic failure](../artifacts/t12-native-budget-probe-001/result.json).
- [DeepSeek JSON guide](https://api-docs.deepseek.com/guides/json_mode/).
- [DeepSeek request schema](https://api-docs.deepseek.com/api/create-chat-completion/).
- [DeepSeek thinking mode](https://api-docs.deepseek.com/guides/thinking_mode/).
