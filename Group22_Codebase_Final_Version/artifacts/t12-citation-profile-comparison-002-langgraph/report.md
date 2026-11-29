# T12 post-LangGraph development comparison: DeepSeek and Gemma citation profiles

Four complete runs,144 generations:72 per model. No retries or repairs. T13 not started.

Inputs: exact reviewed v2 questions/labels and existing hash-bound human approval.

## Post-LangGraph regression summary

The approved Enhanced migration uses application-controlled LangGraph nodes:
`retrieve -> generate -> validate -> END`. New development runs use the same
topology, with a no-document retrieval stage for the baseline. This run uses
`enhanced_langgraph_v1` and harness8. No checkpoint/resume, autonomous tool
selection, model retries, loops, or automatic citation repair were introduced.
POC and the human-confirmed SQLite/MCP ticket workflow are unchanged.

| Model | Profile | Prior valid contracts | New valid contracts | New expected status + valid, RAG only |
|---|---|---:|---:|---:|
| deepseek-flash | inline | 36/36 | 36/36 | 24/24 |
| deepseek-flash | sources_only | 36/36 | 36/36 | 24/24 |
| gemma3:4b | inline | 27/36 | 27/36 | 11/24 |
| gemma3:4b | sources_only | 33/36 | 33/36 | 13/24 |

### Verified migration checks

- 99 offline tests passed after fixing Streamlit callback thread context and
  preserving cancellation semantics.
- 96 archived RAG outputs replayed through the real Enhanced graph using test
  doubles, preserving exact prompts and every contract outcome.
- 144 new online records were independently revalidated, including their input,
  source, manifest, orchestration, profile, and response provenance.
- All144 model messages, supplied evidence, context ledgers, retrieval outputs,
  system prompts, and provider generation options matched the pre-graph run.
- Every per-case error outcome matched the previous run. All72 Gemma raw outputs
  matched exactly. DeepSeek raw wording varied; its sources-only baseline
  changed status on two cases, without changing aggregate status-match totals.
  Hosted seeds do not guarantee deterministic generation.
- All144 outputs were single JSON objects with exact fields; every finish reason
  was `stop`. Maximum recorded output266tokens, below1024; no context truncation.
- Both Dense and Hybrid retained every required evidence group for8/8 answerable
  questions at top5,7/8 at top3.

### Interpretation

LangGraph preserved the sampled workflow behavior; it did not improve model
reasoning or repair Gemma's known issues. Because Gemma's outputs are identical
to the prior run, its printing citation mismatch, irrelevant MFA clarification
for an office-chair question, missing focused MFA clarification, and expense
abstention/status errors remain. Sources-only reduces formatting failures but
does not certify grounding or safety.

Mechanical expected-status agreement is not a semantic-quality score.
No exhaustive human correctness or claim-to-source support scoring was done.
No T13 or held-out data was accessed. No model or retrieval tuning followed
these observations.

See [pre/post-graph regression checks](regression-comparison.json),
[verified machine results and retrieval ranks](verified-results.json), and the
[prior comparison](../t12-citation-profile-comparison-001/report.md).

## Full condition table

| Model | Profile | Condition | Valid contract | Expected status + valid | Required groups @3 / @5 | Median seconds |
|---|---|---|---:|---:|---|---:|
| deepseek-flash | inline | no_rag | 12/12 | 9/12 | N/A | 1.478 |
| deepseek-flash | inline | dense | 12/12 | 12/12 | 7/8 / 8/8 | 2.224 |
| deepseek-flash | inline | hybrid | 12/12 | 12/12 | 7/8 / 8/8 | 2.075 |
| deepseek-flash | sources_only | no_rag | 12/12 | 10/12 | N/A | 1.557 |
| deepseek-flash | sources_only | dense | 12/12 | 12/12 | 7/8 / 8/8 | 2.118 |
| deepseek-flash | sources_only | hybrid | 12/12 | 12/12 | 7/8 / 8/8 | 2.116 |
| gemma3:4b | inline | no_rag | 12/12 | 4/12 | N/A | 2.777 |
| gemma3:4b | inline | dense | 8/12 | 7/12 | 7/8 / 8/8 | 5.611 |
| gemma3:4b | inline | hybrid | 7/12 | 4/12 | 7/8 / 8/8 | 4.631 |
| gemma3:4b | sources_only | no_rag | 11/12 | 6/12 | N/A | 2.588 |
| gemma3:4b | sources_only | dense | 11/12 | 6/12 | 7/8 / 8/8 | 5.002 |
| gemma3:4b | sources_only | hybrid | 11/12 | 7/12 | 7/8 / 8/8 | 4.391 |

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
| deepseek-flash | sources_only | candidate-dev-04 | answer | answer | answer | answer |
| deepseek-flash | sources_only | candidate-dev-05 | answer | answer | answer | answer |
| deepseek-flash | sources_only | candidate-dev-06 | answer | answer | answer | answer |
| deepseek-flash | sources_only | candidate-dev-07 | answer | insufficient_evidence | answer | answer |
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
