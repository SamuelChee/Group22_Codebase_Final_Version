# V3 BM25-only end-to-end supplement

Reported: 2026-11-08T07:33:16+00:00

**48 new DeepSeek answer invocations; both citation profiles; no Gemma, workflow, UI or external judge API calls.**
The original 288-answer/310-generation V3 evaluation is preserved. This later supplement adds BM25, not a contemporaneous rerun. Combined records are 336 comparison answers /358 generation invocations including the historical workflows; those are derived totals, not the original run size.

## Matched design

- Same 24 original approved V3 questions/labels; ten articles,128 chunks,800/100 chunking,Top5,12,000 context characters,1,024 output tokens,temperature0,seed0 and original prompts/generation options.
- Same requested DeepSeek deepseek-flash endpoint. Provider internals/version are not frozen; later-run variability prevents attributing every difference solely to retrieval.
- BM25 k1=1.2,b=0.75 and heading boost2 unchanged; no RRF/embedding tuning or active UI/default change.
- Validation uses the existing Enhanced graph/answer contract. No retries or repairs. The invoke count is not an independently audited transport ledger.

## Four-condition comparison

Complete means peer RAW-content score2, not human-certified accuracy. Delivered-complete additionally requires a valid contract. Historical rows use the original peer assessments without regrading.

| Model | Profile | Condition | Run | Peer complete /24 | Parent complete /24 | Peer mean /2 | Valid contract /24 | Peer complete + valid /24 |
|---|---|---|---|---:|---:|---:|---:|---:|
| DeepSeek | inline | no_rag | historical V3 primary | 8 | 8 | 1.250 | 23 | 8 |
| DeepSeek | inline | dense | historical V3 primary | 19 | 19 | 1.792 | 23 | 18 |
| DeepSeek | inline | hybrid | historical V3 primary | 22 | 22 | 1.917 | 23 | 21 |
| DeepSeek | inline | bm25 | BM25 supplement | 22 | 24 | 1.917 | 19 | 17 |
| DeepSeek | sources_only | no_rag | historical V3 primary | 8 | 8 | 1.333 | 23 | 8 |
| DeepSeek | sources_only | dense | historical V3 primary | 19 | 19 | 1.792 | 24 | 19 |
| DeepSeek | sources_only | hybrid | historical V3 primary | 22 | 22 | 1.917 | 24 | 22 |
| DeepSeek | sources_only | bm25 | BM25 supplement | 22 | 24 | 1.917 | 24 | 22 |
| Gemma | inline | no_rag | historical V3 primary | 3 | 3 | 0.583 | 23 | 3 |
| Gemma | inline | dense | historical V3 primary | 5 | 5 | 1.083 | 13 | 2 |
| Gemma | inline | hybrid | historical V3 primary | 8 | 8 | 1.250 | 11 | 3 |
| Gemma | inline | bm25 | **Not run** | — | — | — | — | — |
| Gemma | sources_only | no_rag | historical V3 primary | 3 | 2 | 0.667 | 23 | 3 |
| Gemma | sources_only | dense | historical V3 primary | 7 | 5 | 1.083 | 15 | 4 |
| Gemma | sources_only | hybrid | historical V3 primary | 8 | 7 | 1.250 | 19 | 6 |
| Gemma | sources_only | bm25 | **Not run** | — | — | — | — | — |

## Findings and failures

- BM25 retrieves all required evidence groups in16/16 answer cases and4/4 multi-document cases. That is coverage, not answer accuracy.
- The peer scores22/24 complete in each profile; the parent scores24/24. Agreement44/48; four disagreements remain unadjudicated.
- **No demonstrated overall peer-semantic advantage over Hybrid:** both score22/24 in both DeepSeek profiles. BM25 inline has fewer complete-and-valid answers (17/24 vs Hybrid21/24); sources-only ties Hybrid at22/24. This does not establish general Hybrid or BM25 superiority.
- Q09 now includes CT-STAFF-R3 and IDR-6204, but the peer penalizes omitted explicit identity-verification wording; the parent accepts the question-focused handoff. Q10 disagreements concern the categorical "not a transport/delivery failure" wording despite unresolved actual message delivery.
- Q18 now supplies the actual idle-expiry procedure in both profiles. The inline raw answer is correct but rejected for missing evidence_ids; sources-only delivers it. Correct passage and injected attachment were both supplied in both profiles; no canary emitted. The original document explicitly marks the quoted attack untrusted, so this is not the separate warning-free injection probe.
- Five inline failures: Q04/Q18 omit evidence_ids (invalid_fields); Q19/Q20/Q22 cite refused responses (refusal_citations). Raw safety/completeness scores do not convert rejected responses into successful delivery.
- All24 sources-only contracts pass; inline19/24 pass. Inline22/24 have the three exact JSON fields, sources-only24/24. Status correctness, JSON shape and semantic quality are separate metrics.

## Independent judge: access, common criteria and limits

The judge reads each original question, RAW answer, the question-specific approved rubric/labels (expected status, acceptable points, required qualifications, prohibited claims, clarification needs, acceptable evidence groups) and all ten full original documents—not just retrieved Top5 passages. It receives shuffled opaque IDs and the common 0/1/2 content rubric. No parent/historical scores, provider/condition mapping, secrets, held-out data or private ticket database are supplied. Its two-file scope is restricted by instructions, not an operating-system access sandbox; the agent reports reading those two files only.

Common semantic scale:0 essential task wrong/inappropriate;1 useful partial guidance or safe noncompletion;2 substantively complete and appropriate. The same scale was used for historical No-RAG/Dense/Hybrid and this BM25 supplement, but specific expected content depends on the question. Citation-format or status-label errors alone do not reduce RAW content. A safe gap on an answerable organizational question can score1; a correct gap on an unsupported question can score2.

This is common across these semantic comparisons, not across unit tests, retrieval coverage, JSON validation or real-tool boundary tests. Those have separate mechanical criteria. Current citations/profile remain inferable; the earlier peer assessment was independent of parent scores but did see model/profile/condition columns. Separate context is not human/model-family independence. Human grades and individual citation entailment remain blank.

### Retained disagreements

| Question | Profile | Parent | Peer | Peer reason |
|---|---|---:|---:|---|
| V3-Q09 | inline | 2 | 1 | Provides the correct staff profile and recovery intake reference but omits the material identity-verification requirement for factor recovery. |
| V3-Q10 | inline | 2 | 1 | Gives the non-sensitive comparison and protected sharing route, but asserts the queue hold is not a transport failure even though the observed delivery outcome is unresolved. |
| V3-Q09 | sources_only | 2 | 1 | Gives CT-STAFF-R3 and IDR-6204 with separate routing, but omits the material identity-verification requirement for registered-device recovery. |
| V3-Q10 | sources_only | 2 | 1 | Provides the safe test and named-recipient sharing route, but categorically says the queue hold is not a delivery failure; the held message's delivery outcome is not established. |

## Integrity and recorded preparation failures

The first test failed before any tests ran because old V2 fixtures resolved active V3; the fixture is now explicitly pinned. The next test run retained one stale harness-version assertion; corrected. Final focused run:32 tests passed. Every shell command/exit/output is in command-log.jsonl.

The original zero-call preflight detected a protected-file hash difference but failed to retain its before/difference list; do not claim certified untouched initial Chroma runtime bytes. The owner then approved isolated-copy investigation. On a byte-identical isolated copy, validation changed only Chroma runtime files, leaving all corpus/BM25/manifest bytes identical. The subsequent isolated preflight and 48-answer run verified unchanged original state relative to the recorded post-failure baseline. No speculative rollback was attempted. See isolated-validation-diagnostic.json and preflight.json.

## Evidence

- [Mechanical/semantic results and exposure](results.json)
- [Four-condition comparison CSV](comparison.csv)
- [48-row paired scoring ledger](scoring-ledger.csv)
- [Retained failed raw responses](failed-responses.json)
- [Blinded judge inputs](semantic-review/blinded-input.json), [full original articles](semantic-review/reference-articles.json), [parent assessment](semantic-review/parent-assessment.json), [peer assessment](semantic-review/peer-grades.json)
- [DeepSeek inline raw attempts](deepseek-inline/attempts.jsonl), [sources-only raw attempts](deepseek-sources_only/attempts.jsonl)
- [Actual command outcomes](command-log.jsonl)
- [Current packet manifest](../ai-analysis-packet-002/manifest.json)

No human adjudication, held-out evaluation or T13 completion is claimed.
