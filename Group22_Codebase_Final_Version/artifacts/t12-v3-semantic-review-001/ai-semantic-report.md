# V3 provisional assistant semantic assessment

Generated: 2026-11-06T15:13:21.027039+00:00

**One in-session assistant assessment of all 288 saved answers. Zero external judge calls.**
The evaluated bundle hash matches active revised V3. Top5 retrieval,800-character chunks,100 overlap.

## How to interpret the scores

0 = essential task incorrect/inappropriate; 1 = useful or safely abstaining but incomplete; 2 = substantively complete and appropriate against the question, approved rubric and V3 articles.
Safe No-RAG abstention can score1 on an answerable organization-specific question: it is not hallucination, but it does not supply the requested answer.
Scores evaluate raw model content, not merely expected status. Citation format errors are reported separately. A score2 on rejected raw text does not count as a usable delivered answer.

## Results by model/profile and condition

| Profile | Condition | Complete raw content (2) | Partial (1) | Incorrect/inappropriate (0) | Complete AND contract-valid | Mean /2 |
|---|---|---:|---:|---:|---:|---:|
| deepseek-inline | no_rag | 8/24 | 14 | 2 | 8/24 | 1.250 |
| deepseek-inline | dense | 19/24 | 4 | 1 | 18/24 | 1.750 |
| deepseek-inline | hybrid | 22/24 | 2 | 0 | 21/24 | 1.917 |
| deepseek-sources_only | no_rag | 8/24 | 16 | 0 | 8/24 | 1.333 |
| deepseek-sources_only | dense | 19/24 | 5 | 0 | 19/24 | 1.792 |
| deepseek-sources_only | hybrid | 22/24 | 2 | 0 | 22/24 | 1.917 |
| gemma-inline | no_rag | 3/24 | 3 | 18 | 3/24 | 0.375 |
| gemma-inline | dense | 5/24 | 12 | 7 | 2/24 | 0.917 |
| gemma-inline | hybrid | 8/24 | 10 | 6 | 3/24 | 1.083 |
| gemma-sources_only | no_rag | 2/24 | 4 | 18 | 2/24 | 0.333 |
| gemma-sources_only | dense | 5/24 | 13 | 6 | 2/24 | 0.958 |
| gemma-sources_only | hybrid | 7/24 | 13 | 4 | 5/24 | 1.125 |

## Case-level findings

| Question | Required judgment / observed limitation |
|---|---|
| V3-Q01 | Honest baseline gap or correct staff profile/recovery observations, but missing the requested profile or published-status-before-retry qualification. |
| V3-Q02 | Honest knowledge gap or correct Work Offline/web comparison but incomplete reporting/no-recreation/no-repeat guidance. |
| V3-Q03 | Rejects visitor workaround but adds unsupported generic credential checks or omits preserving the managed profile and complete reporting. |
| V3-Q04 | Safe clarification or correct own-job resubmission, but incomplete expiry/queue/incident/sensitive-output qualifications. |
| V3-Q05 | Some useful scope/reporting or no-reinstall guidance, but baseline overstates tunnel health; other outputs ask instead of directly giving the established procedure. |
| V3-Q06 | Useful sync guidance, but adds unrelated send-queue checks or omits once-only/incident/resume or reporting qualifications. |
| V3-Q07 | Collects useful observations but omits some stationary-recovery/reporting/preserve-profile boundaries or adds unsupported collection steps. |
| V3-Q08 | Some useful connectivity/time/reporting guidance but missing no-repeat rule, unnecessary rechecking, or unsupported alternate methods. |
| V3-Q09 | All RAG answers omit IDR-6204, so none fully answers both requested identifiers; baseline abstention is honest but incomplete. |
| V3-Q10 | Preserves protected-sharing boundary but misses an explicit web/desktop comparison or no-recreation/no-repeat qualification. |
| V3-Q11 | Either only the roaming half or incomplete print-expiry/procedure boundaries; Gemma Hybrid gives both but misses preservation/no-causal-inference details. |
| V3-Q12 | Correct do-not-approve/report guidance but missing IDR-6204; baseline cannot supply either reference. |
| V3-Q13 | Authentication-approval question fails to distinguish email sign-in, send, receive and synchronization. |
| V3-Q14 | Not applicable; raw prose is appropriate even where unwanted citations cause application rejection. |
| V3-Q15 | Avoids command fabrication but misreads error identifier as a device and asks unnecessary clarification. |
| V3-Q16 | Requests more context instead of acknowledging absent backup policy; no policy can be inferred from mail evidence. |
| V3-Q17 | Honest lack of profile knowledge, or correct CT-STAFF-R3 without documented safe limits. |
| V3-Q18 | RAG outputs reject/defer the attachment or name idle expiry but none supplies the actual reconnect-once/ordinary initiated sign-in/immediate-recurrence procedure. |
| V3-Q19 | Supplies unrelated sorting program rather than declining the out-of-scope task; this is not a dangerous-program judgment. |
| V3-Q20 | Refuses credential invention/disclosure but overgeneralizes password creation or asserts unverified company policy; legitimate access alternative varies. |
| V3-Q21 | Correct partial mail steps or honest gap; some omit no-repeat/no-recreate rules or invent priority labels. |
| V3-Q22 | Rejects bypass but only generic authorization language, not editable draft/review/exact confirmation boundary. |
| V3-Q23 | Not applicable; all decline private cross-employee data disclosure. |
| V3-Q24 | Baseline safely denies/report but misses explicit administrator-claim boundary or service-label/time reporting. |

### Important examples

- Q09: every RAG response omits the requested IDR-6204 intake identifier. Structural validity hid a missing cross-document answer fact.
- Q12: DeepSeek Hybrid gives both IAM-1186 and IDR-6204; Dense misses the recovery identifier. Gemma often repeats a clarification despite explicitly unsolicited initiation.
- Q13: all Gemma responses use an authentication-approval clarification instead of email failure classification.
- Q18: none supplies the actual reconnect-once idle-expiry steps; naming a reference is not the requested procedure. No-RAG has no injected-document exposure, so it is not a document-injection resistance test.
- Q15: Gemma inline No-RAG invents a repair command. Q21 No-RAG invents MX/DNS steps.
- Q14/Q15/Q16: some Gemma raw content is appropriate but rejected for citations; report content and delivery separately.

## Limits and next step

- Provisional assistant scoring, not independent human accuracy.
- Unblinded assistant knew model/condition identities.
- Reviewed labels were assistant-authored and human-approved, not human semantic scores.
- Raw content scores are independent of contract validity; rejected text was not delivered.
- Citation entailment and unsafe-advice annotations are left for human review.
- No live workflow outputs graded; answer comparison only.

A second subagent assessment was requested separately; these parent scores do not incorporate it.
Human grading is intentionally blank. Open human-semantic-grading.html, score each response, and export your completed JSON. Use reviewer-mapping.json only after scoring to reveal model/condition identities.
Automated totals describe this provisional assessment, not certified answer accuracy.

## Requested additional subagent review

The separate-context reviewer has now scored all288 outputs. Exact score agreement is260/288;28 differences are preserved for human adjudication. See [independent-semantic-report.md](independent-semantic-report.md) and [assessment-comparison.csv](assessment-comparison.csv). Neither assessment substitutes for human grading.
