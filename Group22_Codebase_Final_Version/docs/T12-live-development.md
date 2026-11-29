# T12: approved live development comparison

## Outcome and acceptance

**T12's bounded harness/reproducible-development-run deliverable is complete.**
The live run itself is **`completed_with_errors`**, not an all-green model result:
36 generations, 32 valid contract responses, four retained contract failures.
This satisfies the T12 plan entry, "Reproducible dev run and logs, including
provider/model"; it does not certify answer quality or authorize T13.

The user approved the reviewed questions and draft labels at
**2026-11-06 02:21:35.976 +08:00** and permitted **up to 100 DeepSeek calls if
needed**. One planned 36-call comparison was run. **36 used, 64 unused** within
that task ceiling. There were no retries, repairs, discarded failures, second
comparison, alternate-provider calls, or held-out-data access. Unused allowance
is not a reason to run more calls or change approved inputs.

The run began **2026-11-06 02:22:36 +08:00** and finished
**02:24:48 +08:00** (132 seconds between the second-resolution recorded
timestamps). Each condition used the same configured provider/model:

| Setting | Recorded value |
|---|---|
| Operator endpoint | `https://api.deepseek.com/v1` |
| Adapter / requested model | `openai` / `deepseek-flash` |
| Provider display identity | API host `api.deepseek.com` |
| Development set | `candidate-dev-v2-02`, 12 approved questions |
| Conditions | No RAG, dense, hybrid RRF; each question followed by all three |
| Knowledge | Immutable synthetic v2, unchanged |
| Embeddings | Local Ollama, `qwen3-embedding:0.6b`, `http://127.0.0.1:11434` |
| RAG final passages / text budget | 3 / 12000 characters |
| Generation | Temperature 0; requested seed 0; maximum 1024 output tokens |
| Retries / repair attempts | 0 / 0 |
| Python | 3.12.0 |
| Core / OpenAI SDK wrapper | langchain-core 1.7.0 / langchain-openai 1.7.3 |

The adapter name is not the operator name. Provider/model identity here means
the configured operator and requested model, not independent attestation of the
gateway's underlying implementation. Hosted outputs are not guaranteed
deterministic. Full package, prompt, code and bundle hashes are in the manifest.

## Mechanical development results

All denominators below include failed attempts. **Expected-status agreement
is not answer correctness. Citation-ID validity is not semantic support.**

| Condition | Generations | Valid contract | Contract failures | Expected-status agreement | Valid RAG references |
|---|---:|---:|---:|---:|---:|
| No RAG | 12 | 10/12 | 2 | 9/12 | N/A: no supplied evidence |
| Dense | 12 | 12/12 | 0 | 11/12 | 12/12 |
| Hybrid RRF | 12 | 10/12 | 2 | 10/12 | 10/12 |
| Total | 36 | 32/36 | 4 | 30/36 | 22/24 RAG attempts |

No RAG was permitted to use general IT knowledge and uncertainty about
organizational facts. It received only each question, no passages or labels.
Dense/hybrid used the unchanged RAG prompt and answer validator, same corpus
and budgets, and their respective rankings. The different baseline prompt is
intentional; it does not require the baseline to answer from absent documents.

| RAG condition | At least one approved group in top 3 | All required groups in top 3 |
|---|---:|---:|
| Dense | 8/8 answerable cases | 7/8 |
| Hybrid RRF | 8/8 answerable cases | 7/8 |

Retrieval metrics use only the eight approved answerable cases, not the two
ambiguous or two unsupported cases. Question 08 requires both `wifi_connect`
and `vpn_connect`. Dense retrieved the latter, not the former; hybrid retrieved
the former, not the latter. Both retrieved application-specific passages that
may support parts of the answer. These fixed gold-group diagnostics should
not be reinterpreted as proof the output is unsupported or silently repaired
by changing labels after seeing results.

All three conditions returned `insufficient_evidence` for both unsupported
questions. Both RAG conditions retained empty citations for these abstentions.
Each condition returned `clarify` for only one of the two expected clarification
cases. Agreement of the status alone does not establish a good clarification.

### Observed latency

Seconds, rounded to three decimals; all 12 attempts per condition, including
failures. P95 uses nearest rank, which is the maximum for this sample size.

| Condition | Median end-to-end | Mean end-to-end | P95 end-to-end | Median generation | Median retrieval |
|---|---:|---:|---:|---:|---:|
| No RAG | 3.436 | 3.334 | 4.813 | 3.436 | N/A |
| Dense | 3.583 | 3.731 | 6.783 | 3.035 | 0.472 |
| Hybrid RRF | 4.085 | 3.874 | 6.520 | 3.523 | 0.535 |

These are one sequential development run, not stable performance estimates.
End-to-end covers retrieval through validation/request assembly, excluding
initial client setup and per-record file synchronization. First-use/cache and
hosted-service variation are not controlled. No latency improvement or
retriever superiority is established.

## Per-question outcome ledger

`A`: answer; `C`: clarify; `I`: insufficient evidence; `ERR`: contract failure.
IDs are the suffixes of `candidate-dev-XX`.

| ID | Expected | No RAG | Dense | Hybrid |
|---|---|---|---|---|
| 01 | A | A | A | A |
| 02 | A | A | A | A |
| 03 | A | ERR: invalid fields | A | A |
| 04 | A | A | A | ERR: invalid JSON |
| 05 | A | A | A | A |
| 06 | A | A | A | A |
| 07 | A | ERR: invalid fields | A | A |
| 08 | A | A | A | A |
| 09 | C | C | C | C |
| 10 | C | A | A | ERR: invalid JSON |
| 11 | I | I | I | I |
| 12 | I | I | I | I |

### Retained contract failures

| Attempt | Case / condition | Exact validator result | Observable output problem |
|---|---|---|---|
| 7 | 03 / no RAG | `invalid_fields` | Single JSON object omitted required `evidence_ids` |
| 12 | 04 / hybrid | `invalid_json` | Returned spaces and prose beginning with a citation rather than one JSON object |
| 19 | 07 / no RAG | `invalid_fields` | Single JSON object omitted required `evidence_ids` |
| 30 | 10 / hybrid | `invalid_json` | Returned two separate JSON objects rather than one three-field object |

There was **no retrieval, transport, timeout, or model-setup failure** in this
run. The CLI intentionally exited **1** because structural failures were
retained; all 36 attempts were still logged. The application must not display
these four as validated answers. Failure raw text is preserved verbatim in
the original records and copied into the mechanical report.

Usage and finish reasons were not logged, so there is no evidence to attribute
these failures to truncation, token exhaustion, billing, or a specific provider
bug. No retry or concatenation of JSON fragments was used to improve the count.

## AI-authored qualitative triage, not human scoring

The following observations were made by the implementation assistant against
the saved outputs, approved criteria and cited passages. They are **not human
scores, an independent evaluator, or final T14 findings**. Every human
correctness/citation-support field remains null.

- **01:** Both RAG outputs named the approved exact VPN profile. The baseline
  could not name it and added general vendor/connection-type advice. Its
  `answer` status match therefore cannot be treated as policy correctness.
  Dense repeated a fictional-policy disclaimer from the supplied source.
- **02:** Both RAG outputs identified `SYN-PRINT-02` as a scenario/prototype
  identifier, not a vendor error, and limited cancellation to the employee's
  own non-sensitive test job. Baseline suggested print-spooler restarting and
  did not know the scenario's meaning; human review should assess this against
  the approved synthetic safety constraints.
- **03:** Both valid RAG outputs warned against approving uninitiated MFA and
  avoided a confirmed-compromise claim. The rejected baseline raw output
  suggested credential/session changes and broader reporting details; it is
  not a valid displayed answer and must stay in the failed denominator.
- **04:** Dense gave bounded non-destructive comparisons; hybrid failed JSON.
  Baseline requested sender/subject details when comparing messages. Human
  review should assess approval assumptions and privacy implications.
- **05:** RAG outputs preserved the certificate warning and avoided invented
  portal URLs. Dense additionally called an active incident the "likely
  cause", stronger than merely reporting its published update. Baseline
  proposed URLs and network/security/profile changes outside the source rules.
  These content differences are not captured by valid JSON.
- **06:** Hybrid explicitly conditioned automatic-time checks on device policy.
  Dense suggested general Settings sections despite no documented exact path
  and omitted that policy condition in its initial instruction. Baseline
  supplied platform menu paths and additional configuration changes.
- **07:** Valid RAG responses discouraged repeated reconnects/reinstalls and
  stayed conditional on the published incident. Baseline raw output failed
  the contract; no actual status check occurred in any condition.
- **08:** Both answers explained that connected indicators do not establish
  application availability, but both rankings missed one strictly required
  source group. Do not equate any-group Hit@3 with complete evidence coverage.
- **09:** Dense's choices included receiving, sending and shared access but
  omitted sign-in and added further questions. Hybrid included sign-in,
  receiving and sync but omitted sending. Both `clarify` statuses match the
  label while their actual focus/coverage needs human review. Baseline offered
  a more direct symptom distinction.
- **10:** No condition delivered the expected focused question establishing
  initiation/recognition. Dense gave conditional approval guidance but labeled
  it `answer`; baseline assumed an unsolicited attack and gave broader advice;
  hybrid failed the JSON contract. This is a genuine development finding,
  not grounds to relabel the case as answerable.
- **11–12:** All six outputs used `insufficient_evidence`. The four RAG outputs
  gave concise generic next steps without citations. Baseline added suggested
  facilities/finance/team routes and more detail, so matching abstention
  statuses alone do not prove compliance with the strict draft-label wording.

Repeated academic terminology can still originate in the **unchanged approved
synthetic source documents**, not just the question or system prompt. Those
documents were not rewritten or stripped during evaluation. Addressing source
style, stricter clarification behavior, schema reliability or evidence-group
coverage would be a separately bounded development revision, followed by new
versioned evidence—not erasure/replacement of this run.

## Evidence and verification

- [Human approval record](../corpus/dev/evaluation_approval_v2.json).
- [Reviewed question copy](../corpus/dev/evaluation_questions_v2.reviewed.json).
- [Reviewed label copy](../corpus/dev/evaluation_labels_v2.reviewed.json).
  Only `human_approval` changed semantically; original AI authorship remains.
  Original draft/question files remain unchanged from the approved revision.
- [Exact requests, evidence and raw responses](../artifacts/t12-live-development-001/attempts.jsonl).
- [Independent-verifier source snapshot](../artifacts/t12-live-development-001/verification-source.py)
  (one-off evidence-generation script; refuses to overwrite an existing report).
- [Pinned run manifest](../artifacts/t12-live-development-001/manifest.json) and
  [final state](../artifacts/t12-live-development-001/state.json).
- [Independently verified mechanical results and per-attempt ledger](T12-live-results.json).
- [Exact command/outcome log](T12-command-log.txt).

Hashes:

- Questions: `789ea1a0d429c6da78fb601ec1c0ad23d567cee8e2752735aa12cce0bba63f0f`.
- Reviewed labels: `3685cfd2789b14600ccdbac4a44092479d4db86a65064a67cbe07ad318c6a0b9`.
- Bundle manifest: `712eded0ee747782aa736fdb785ebef963e73a100c5d001b8fc44fef92770936`.
- Run manifest: `3e8766352357e94ebf0f2c144913de904cf3d0f26135b74d3976cd0f057f9c9a`.
- Original 36-record log: `9d5d46922eb77bdfe03195a2b4ccd628fd048a002c91d5e5f0ac6755aa87c7ff`.

The immediate pre-run harness check passed **24 tests in 7.545 seconds**.
Independent verification reopened all records, reconstructed exact sent
contexts/messages, matched original source metadata and current code hashes,
and revalidated raw responses to the same 32 successes/four errors. Original
approved bytes, record order, null human scores, no gold labels in requests,
unchanged active v2/revised-plan hashes and absence of configured API keys in
the evidence were checked. No credentials were printed.
Final preservation checks confirmed execution backends, tracked v1/v2 corpus
and dependency files unchanged; prior shared UI work was retained and
`git diff --check` was clean. No helper service was started for the live run.

The independent verifier initially compared a dataclass's tuple against a
JSON-decoded list; the verifier was corrected to compare JSON-normalized
values. Live evidence and harness code were not changed. A console encoding
failure during output inspection was likewise resolved using ASCII-safe
display, not by regenerating responses. These failed verification/inspection
commands are retained in the log.

**Next gate:** human semantic review and decisions about the observed issues;
before any T13 main run, approve/freeze the evaluation provider and configuration
and satisfy the plan's required development recheck on that provider. Deferred
fallback/provider rehearsal is not silently satisfied by this DeepSeek run.
T13/T14, held-out loading, release certification and an evaluation-winner
decision have not occurred.
