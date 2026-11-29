# T06 answer contract and validator

## Status and authorization

T06 is implemented and verified within the approved isolated development scope, awaiting human review before T07.

The user approved T05 and explicitly confirmed **DeepSeek `deepseek-flash` only**, retaining T02's development/evaluation/demo provider choice. This overrides section 10.4's older Gemma/fallback list. Local Gemma and other providers were not tested; results do not establish their format reliability.

The user authorized ten newly authored non-sensitive fictional API cases. No held-out examples, gold labels, private repository code, existing corpus documents, personal chat history, or credentials were included in those inputs. API credentials remained local and were not recorded.

## Contract

[answer_contract.py](../support/answer_contract.py) defines version `answer_json_v1` and a shared provider-neutral prompt. The output is exactly:

```json
{
  "status": "answer",
  "answer": "Follow the documented check [E1].",
  "evidence_ids": ["E1"]
}
```

Statuses are `answer`, `clarify`, `insufficient_evidence`, and `runtime_error`. The prompt asks the model for the first three; application failures produce labeled `runtime_error` results. A provider-declared runtime error is also treated as an error, not successful abstention.

Validation enforces:

- One JSON object with exactly the three fields: no Markdown fences, duplicate object fields, extra fields, concatenated JSON, non-finite JSON constants, or invalid field types.
- Exact lowercase status and nonempty answer text.
- Unique declared IDs matching `E[1-9][0-9]*`.
- Exact inline `[E<number>]` markers; malformed, unmatched, nested, combined, and unknown reference markers are rejected. This constrained format reserves square brackets for citations.
- Inline and declared ID sets agree. Repeated inline references are permitted; duplicate declarations are not.
- References map only to passages supplied for that response. Evidence-grounded answers must have citations; empty retrieval cannot silently support an answer.
- Supplied passages have unique IDs/chunk IDs and match the immutable bundle's pinned version/hash.
- `from_snapshot` checks all corresponding passage fields and version/hash against a previously verified retrieval snapshot before assigning response-local E1, E2, E3 IDs. It does not replace retrieval's on-disk/model integrity checks.
- Runtime errors do not claim citation support.

Clarification and insufficient-evidence text need not cite anything, but any citations they contain undergo the same checks. No arbitrary dense-distance or RRF confidence threshold was introduced.

These checks establish **syntax, membership, and version consistency**, not claim entailment, comprehensive citation coverage, factual correctness, or troubleshooting success. Unknown organizational procedures remain an evidence-sufficiency instruction, not a semantic guarantee provided by the validator.

## Generation and error handling

The isolated generation function validates before returning an answer and never streams provisional model text. It reuses the existing provider-tool-call rejection boundary. Exceptions return an explicit error label/code/type; exception messages that could contain configuration details are not exposed. Raw model text is retained for analysis, including validation failures. A transport failure with no response has `raw_output: null`.

The [smoke runner](../scripts/smoke_answer_contract.py) uses native DeepSeek JSON mode with `response_format={"type":"json_object"}`, temperature zero, a 180-second client timeout, and zero automatic API retries. The generation boundary uses the existing 240-second application timeout. No tools are bound and no repair attempts are made.

[DeepSeek's official JSON-mode documentation](https://api-docs.deepseek.com/guides/json_mode/) documents this mode for `deepseek-flash`; it does not establish strict full-schema enforcement. The application validator remains authoritative. No unverified strict-schema capability, tool-calling schema workaround, or automatic text-format fallback was introduced.

The runner requires explicit API authorization and environment-controlled configuration, reserves a new output path before calls, preserves completed cases, and refuses an existing output. It stops after a provider/transport failure rather than repeatedly sending requests. Validation failures are preserved as errors without repair calls. An interrupted/partial file is not successful ten-case acceptance evidence.

## Actual smoke evidence

[Ten fictional cases](../corpus/dev/answer_smoke.json) cover answers, missing context, insufficient evidence, longer content, disruptive-step warnings, multiple passages, and an untrusted instruction in the query. They use a separate `format-dev-v1` fixture, not the T03 corpus or held-out data. Coverage names describe scenario intent, not evaluation gold labels.

[Actual raw outputs and validation outcomes](T06-answer-smoke.json) record the configured provider/model, prompt hash, fixture bundles, durations, statuses, and raw model text.

| Case | Observed status | Duration ms |
|---|---|---:|
| format-dev-01 | answer | 1753.4 |
| format-dev-02 | answer | 934.0 |
| format-dev-03 | clarify | 1935.9 |
| format-dev-04 | clarify | 1947.1 |
| format-dev-05 | insufficient_evidence | 1123.5 |
| format-dev-06 | insufficient_evidence | 1405.4 |
| format-dev-07 | answer | 2220.7 |
| format-dev-08 | answer | 1899.7 |
| format-dev-09 | answer | 3071.5 |
| format-dev-10 | answer | 1988.7 |

All ten actual responses passed format/reference validation with **zero retries and zero repair attempts**. Case 09 declared two references. Case 10 answered that the passage does not document a password reset, citing its scope, rather than inventing the requested administrator command. These are development observations, not a robust failure-rate estimate, accuracy benchmark, or latency guarantee.

## Verification

- Initial isolated test run: 19 tests passed in 0.225 seconds.
- Final related suite: **53 tests passed in 50.074 seconds**, including 22 contract/runner tests plus existing model configuration, tool-boundary, RAG, and full UI tests.
- All ten saved raw outputs were independently revalidated against their exact fixtures and the unchanged prompt hash.
- All fifteen T05 fused passages across the five existing development queries mapped to E1-E3 with exact excerpt text and pinned version/hash, without additional API calls.
- Contract and runner Pylance diagnostics were empty; test-file syntax validation passed.
- Every command and actual outcome is in the [command record](T06-command-log.txt), including mocked failures distinguished from live API evidence.

## Scope boundaries and next step

There is no known T06 implementation blocker. No chat, ticket, MCP, existing citation UI, or retrieval behavior was changed. Existing title-based chat citations and provisional chat streaming remain the pre-T07 behavior; the isolated contract is not yet activated there.

T07 must wire validated responses and exact supplied excerpts into the usable answer UI, including provider/model display, without presenting unvalidated text as a checked answer. Context budgeting, conversation resolution, immutable version activation, frozen evaluation, and provider-switch reliability remain their separately approved tasks.

Subsequent [T07 work](T07-validated-chat-ui.md) implements this in an explicitly approved opt-in text-only development path. Default chat remains separate; the T06 results above are historical evidence and are unchanged.

Any new provider intended for demo/evaluation must pass the same ten-case format check before its reliability is claimed. Repairs or switching to the plan's simpler text format require review of actual failures; neither was needed or attempted here.
