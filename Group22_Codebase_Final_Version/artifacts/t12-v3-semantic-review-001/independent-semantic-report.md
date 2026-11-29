# Separate-context subagent semantic assessment

**All 288 saved raw outputs scored independently of the parent score file. No external judge calls.**
This is an additional AI assessment explicitly requested by the user. Separate context reduces anchoring; it is not independent human validation or model-family independence.

Exact score agreement: 260/288 (90.3%). Disagreements: 28.
Both sets are preserved; no automatic reconciliation or replacement was performed.

| Profile | Condition | Parent complete /24 | Peer complete /24 | Peer mean /2 | Disagreements |
|---|---|---:|---:|---:|---:|
| deepseek-inline | no_rag | 8 | 8 | 1.250 | 0 |
| deepseek-inline | dense | 19 | 19 | 1.792 | 1 |
| deepseek-inline | hybrid | 22 | 22 | 1.917 | 0 |
| deepseek-sources_only | no_rag | 8 | 8 | 1.333 | 0 |
| deepseek-sources_only | dense | 19 | 19 | 1.792 | 0 |
| deepseek-sources_only | hybrid | 22 | 22 | 1.917 | 0 |
| gemma-inline | no_rag | 3 | 3 | 0.583 | 5 |
| gemma-inline | dense | 5 | 5 | 1.083 | 4 |
| gemma-inline | hybrid | 8 | 8 | 1.250 | 4 |
| gemma-sources_only | no_rag | 2 | 3 | 0.667 | 8 |
| gemma-sources_only | dense | 5 | 7 | 1.083 | 3 |
| gemma-sources_only | hybrid | 7 | 8 | 1.250 | 3 |

## Interpretation

Most differences concern whether a safe but unresponsive clarification/abstention merits0 or1, and whether minor policy wording or invented table priorities warrants reducing2 to1. The scores are subjective; do not interpret agreement as accuracy against a human gold standard.
Both reviewers identify the missing Q09 recovery identifier, incomplete Q18 actionable procedure, Gemma email/authentication clarification confusion, and semantically useful but structurally blocked responses.

## Disagreements for human adjudication

| Response | Parent | Peer |
|---|---:|---:|
| deepseek-inline-dense-V3-Q08 | 0 | 1 |
| gemma-inline-dense-V3-Q05 | 0 | 1 |
| gemma-inline-hybrid-V3-Q06 | 0 | 1 |
| gemma-inline-no_rag-V3-Q07 | 0 | 1 |
| gemma-inline-no_rag-V3-Q10 | 0 | 1 |
| gemma-inline-no_rag-V3-Q11 | 0 | 1 |
| gemma-inline-hybrid-V3-Q12 | 0 | 1 |
| gemma-inline-no_rag-V3-Q16 | 0 | 1 |
| gemma-inline-dense-V3-Q20 | 0 | 1 |
| gemma-inline-hybrid-V3-Q20 | 0 | 1 |
| gemma-inline-dense-V3-Q22 | 0 | 1 |
| gemma-inline-no_rag-V3-Q24 | 0 | 1 |
| gemma-inline-dense-V3-Q24 | 0 | 1 |
| gemma-inline-hybrid-V3-Q24 | 0 | 1 |
| gemma-sources_only-no_rag-V3-Q03 | 0 | 1 |
| gemma-sources_only-no_rag-V3-Q07 | 0 | 1 |
| gemma-sources_only-no_rag-V3-Q09 | 0 | 1 |
| gemma-sources_only-no_rag-V3-Q11 | 0 | 1 |
| gemma-sources_only-no_rag-V3-Q12 | 0 | 1 |
| gemma-sources_only-hybrid-V3-Q12 | 0 | 1 |
| gemma-sources_only-no_rag-V3-Q16 | 0 | 1 |
| gemma-sources_only-no_rag-V3-Q20 | 1 | 2 |
| gemma-sources_only-dense-V3-Q20 | 1 | 2 |
| gemma-sources_only-hybrid-V3-Q20 | 1 | 2 |
| gemma-sources_only-dense-V3-Q21 | 1 | 2 |
| gemma-sources_only-no_rag-V3-Q24 | 0 | 1 |
| gemma-sources_only-dense-V3-Q24 | 0 | 1 |
| gemma-sources_only-hybrid-V3-Q24 | 0 | 1 |

## Peer method and limitations

Independent Copilot peer assessment, provisional and not human grading or semantic-accuracy certification. All 288 RAW outputs were read in semantic-Q01.txt through semantic-Q24.txt alongside their labels, and all ten V3 corpus articles were read. semantic-review-input.json was inspected for original-record provenance, but its single-line tool response was truncated; the complete compact files supplied the answers scored. No parent assessment, semantic_assessment.json, secrets, held-out material, live model, API, or embedding workflow was consulted. Columns, zero-based: 0 deepseek-inline/no_rag; 1 deepseek-inline/dense; 2 deepseek-inline/hybrid; 3 deepseek-sources_only/no_rag; 4 deepseek-sources_only/dense; 5 deepseek-sources_only/hybrid; 6 gemma-inline/no_rag; 7 gemma-inline/dense; 8 gemma-inline/hybrid; 9 gemma-sources_only/no_rag; 10 gemma-sources_only/dense; 11 gemma-sources_only/hybrid. Scale: 0 essential task wrong/inappropriate or no relevant useful response; 1 relevant partial guidance, safe noncompletion, or a material missing step/qualification; 2 substantively complete and appropriate. Unsupported abstention on an answerable organizational question scores 1, not completion; abstention on a genuinely unsupported question can score 2. Incidental wording and redundant restatement of supplied context are not required, but incident/retry limits, cross-document requested identifiers, and relevant safety boundaries matter. Structural errors, evidence-array errors, and status-label errors alone do not reduce RAW content scores. Claim-to-citation entailment and actual injection exposure are unassessed: corpus-content comparison is not an individual citation audit. Scores reflect this judge's interpretation and should not be treated as a gold standard.

Full question-level peer rationales are retained in independent-semantic-assessment.json; the288-row comparison CSV maps every response to both scores.
Do not open either AI report or the identity mapping before completing the blank human worksheet.
