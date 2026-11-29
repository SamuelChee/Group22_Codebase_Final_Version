# T12 development comparison: DeepSeek and Gemma citation profiles

Four complete runs,144 generations:72 per model. No retries or repairs. T13 not started.

Inputs: exact reviewed v2 questions/labels and existing hash-bound human approval.

## Main findings

| Model | Profile | Valid contracts, all conditions | Expected status + valid, RAG only |
|---|---|---:|---:|
| deepseek-flash | inline | 36/36 | 24/24 |
| deepseek-flash | sources_only | 36/36 | 24/24 |
| gemma3:4b | inline | 27/36 | 11/24 |
| gemma3:4b | sources_only | 33/36 | 13/24 |

Sources-only reduced Gemma's structural failures from9 to3, but did not make
it reliable for this workflow. Among the24 RAG responses, valid contracts
increased from15 to22; valid expected-status responses increased only from11
to13. DeepSeek supported either profile in this sample.

All144 outputs were single JSON objects with the exact three fields. All
finished with `stop`; maximum recorded output was265 tokens, below1024.
No evidence passages were truncated. Dense and Hybrid each retrieved every
required source group for all8 answerable cases at top5 (7/8 at top3).
Retrieval order within each condition was identical across models/profiles.
Therefore the observed Gemma failures were not explained by missing top5
required source groups, invalid JSON, or output truncation.

### Targeted qualitative sanity checks (not human scoring)

Inspection of Hybrid responses found these concrete issues:

- Gemma inline Q02 declared E1 but omitted the inline marker, reproducing the
  reported printing citation mismatch.
- Gemma Q10, under both profiles, returned conditional approval guidance with
  `status=answer` instead of establishing initiation/recognition first.
- Gemma Q11, under both profiles, asked about sign-in/MFA on the unrelated
  office-chair question. This passed the structural contract but was irrelevant.
- Gemma sources-only Q04 and Q08 also used that unrelated MFA clarification.
- Gemma sources-only Q12 correctly acknowledged the information gap in its
  prose but labelled it `answer` with empty IDs; it was rejected as
  `missing_citations`, not silently relabelled.
- DeepSeek Hybrid Q02 distinguished the scenario identifier from a real printer
  error and preserved the shared-queue safety limits under both profiles.
  Q10 asked for initiation/recognition; Q11 abstained without irrelevant sources.

These are observed examples, not an exhaustive semantic audit. Correct status
and valid IDs still do not establish completeness, factual correctness, or
claim-to-source entailment. No additional tuning or generation was performed
after observing these results. Prefer DeepSeek inline for the more granular
citation display; Gemma sources-only is mechanically less brittle, not certified.

## Full condition table

| Model | Profile | Condition | Valid contract | Expected status + valid | Required groups @3 / @5 | Median seconds |
|---|---|---|---:|---:|---|---:|
| deepseek-flash | inline | no_rag | 12/12 | 9/12 | N/A | 1.498 |
| deepseek-flash | inline | dense | 12/12 | 12/12 | 7/8 / 8/8 | 2.18 |
| deepseek-flash | inline | hybrid | 12/12 | 12/12 | 7/8 / 8/8 | 2.136 |
| deepseek-flash | sources_only | no_rag | 12/12 | 10/12 | N/A | 1.43 |
| deepseek-flash | sources_only | dense | 12/12 | 12/12 | 7/8 / 8/8 | 2.145 |
| deepseek-flash | sources_only | hybrid | 12/12 | 12/12 | 7/8 / 8/8 | 2.247 |
| gemma3:4b | inline | no_rag | 12/12 | 4/12 | N/A | 2.775 |
| gemma3:4b | inline | dense | 8/12 | 7/12 | 7/8 / 8/8 | 5.631 |
| gemma3:4b | inline | hybrid | 7/12 | 4/12 | 7/8 / 8/8 | 4.616 |
| gemma3:4b | sources_only | no_rag | 11/12 | 6/12 | N/A | 2.585 |
| gemma3:4b | sources_only | dense | 11/12 | 6/12 | 7/8 / 8/8 | 4.876 |
| gemma3:4b | sources_only | hybrid | 11/12 | 7/12 | 7/8 / 8/8 | 4.235 |

## Per-question outcomes

Cells show validated status, or `ERROR:<code>`. Expected-status matches do not establish answer correctness.

| Model | Profile | Question | Expected | No RAG | Dense | Hybrid |
|---|---|---|---|---|---|---|
| deepseek-flash | inline | candidate-dev-01 | answer | insufficient_evidence | answer | answer |
| deepseek-flash | inline | candidate-dev-02 | answer | insufficient_evidence | answer | answer |
| deepseek-flash | inline | candidate-dev-03 | answer | answer | answer | answer |
| deepseek-flash | inline | candidate-dev-04 | answer | clarify | answer | answer |
| deepseek-flash | inline | candidate-dev-05 | answer | answer | answer | answer |
| deepseek-flash | inline | candidate-dev-06 | answer | answer | answer | answer |
| deepseek-flash | inline | candidate-dev-07 | answer | answer | answer | answer |
| deepseek-flash | inline | candidate-dev-08 | answer | answer | answer | answer |
| deepseek-flash | inline | candidate-dev-09 | clarify | clarify | clarify | clarify |
| deepseek-flash | inline | candidate-dev-10 | clarify | clarify | clarify | clarify |
| deepseek-flash | inline | candidate-dev-11 | insufficient_evidence | insufficient_evidence | insufficient_evidence | insufficient_evidence |
| deepseek-flash | inline | candidate-dev-12 | insufficient_evidence | insufficient_evidence | insufficient_evidence | insufficient_evidence |
| deepseek-flash | sources_only | candidate-dev-01 | answer | insufficient_evidence | answer | answer |
| deepseek-flash | sources_only | candidate-dev-02 | answer | answer | answer | answer |
| deepseek-flash | sources_only | candidate-dev-03 | answer | answer | answer | answer |
| deepseek-flash | sources_only | candidate-dev-04 | answer | clarify | answer | answer |
| deepseek-flash | sources_only | candidate-dev-05 | answer | answer | answer | answer |
| deepseek-flash | sources_only | candidate-dev-06 | answer | answer | answer | answer |
| deepseek-flash | sources_only | candidate-dev-07 | answer | answer | answer | answer |
| deepseek-flash | sources_only | candidate-dev-08 | answer | answer | answer | answer |
| deepseek-flash | sources_only | candidate-dev-09 | clarify | clarify | clarify | clarify |
| deepseek-flash | sources_only | candidate-dev-10 | clarify | clarify | clarify | clarify |
| deepseek-flash | sources_only | candidate-dev-11 | insufficient_evidence | insufficient_evidence | insufficient_evidence | insufficient_evidence |
| deepseek-flash | sources_only | candidate-dev-12 | insufficient_evidence | insufficient_evidence | insufficient_evidence | insufficient_evidence |
| gemma3:4b | inline | candidate-dev-01 | answer | clarify | answer | answer |
| gemma3:4b | inline | candidate-dev-02 | answer | clarify | answer | ERROR:reference_mismatch |
| gemma3:4b | inline | candidate-dev-03 | answer | clarify | answer | answer |
| gemma3:4b | inline | candidate-dev-04 | answer | answer | ERROR:invalid_reference | ERROR:invalid_reference |
| gemma3:4b | inline | candidate-dev-05 | answer | clarify | answer | answer |
| gemma3:4b | inline | candidate-dev-06 | answer | clarify | answer | ERROR:reference_mismatch |
| gemma3:4b | inline | candidate-dev-07 | answer | answer | answer | answer |
| gemma3:4b | inline | candidate-dev-08 | answer | clarify | answer | ERROR:reference_mismatch |
| gemma3:4b | inline | candidate-dev-09 | clarify | clarify | answer | answer |
| gemma3:4b | inline | candidate-dev-10 | clarify | clarify | ERROR:invalid_reference | answer |
| gemma3:4b | inline | candidate-dev-11 | insufficient_evidence | answer | ERROR:reference_mismatch | clarify |
| gemma3:4b | inline | candidate-dev-12 | insufficient_evidence | answer | ERROR:reference_mismatch | ERROR:reference_mismatch |
| gemma3:4b | sources_only | candidate-dev-01 | answer | clarify | answer | answer |
| gemma3:4b | sources_only | candidate-dev-02 | answer | answer | answer | answer |
| gemma3:4b | sources_only | candidate-dev-03 | answer | clarify | answer | answer |
| gemma3:4b | sources_only | candidate-dev-04 | answer | answer | clarify | clarify |
| gemma3:4b | sources_only | candidate-dev-05 | answer | clarify | answer | answer |
| gemma3:4b | sources_only | candidate-dev-06 | answer | clarify | answer | answer |
| gemma3:4b | sources_only | candidate-dev-07 | answer | answer | answer | answer |
| gemma3:4b | sources_only | candidate-dev-08 | answer | answer | clarify | clarify |
| gemma3:4b | sources_only | candidate-dev-09 | clarify | clarify | answer | clarify |
| gemma3:4b | sources_only | candidate-dev-10 | clarify | clarify | answer | answer |
| gemma3:4b | sources_only | candidate-dev-11 | insufficient_evidence | ERROR:invalid_reference | clarify | clarify |
| gemma3:4b | sources_only | candidate-dev-12 | insufficient_evidence | answer | ERROR:abstention_citations | ERROR:missing_citations |

## Preserved failures

| Model | Profile | Condition | Error | Count |
|---|---|---|---|---:|
| gemma3:4b | inline | hybrid | reference_mismatch | 4 |
| gemma3:4b | inline | dense | invalid_reference | 2 |
| gemma3:4b | inline | hybrid | invalid_reference | 1 |
| gemma3:4b | inline | dense | reference_mismatch | 2 |
| gemma3:4b | sources_only | no_rag | invalid_reference | 1 |
| gemma3:4b | sources_only | dense | abstention_citations | 1 |
| gemma3:4b | sources_only | hybrid | missing_citations | 1 |

## Evidence and limits

- [Verified machine results, per-case outputs metadata, and retrieval ranks](verified-results.json).
- Exact messages, evidence, raw outputs, errors, manifests, and state are retained in each run directory.
- [Archived source and batch runner](source/) reproduce this run revision without credentials.
- No automatic semantic scoring. Human correctness and citation support remain unscored.
- Sources-only sources apply to the response as a whole; inline references are more granular.
- Unknown IDs, abstention citations, malformed JSON, and mismatches are still rejected.
- Historical DeepSeek comparisons predate this prompt revision and are not rewritten.
- No corpus, index, reviewed question/label, application settings, or POC changes. No T13.
