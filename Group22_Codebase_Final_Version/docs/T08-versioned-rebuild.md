# T08: complete versioned knowledge bundles

## Status and approved boundary

Implemented and verified within the user-approved T08 scope. **v2 is active for opt-in validated chat and the active-bundle developer inspector.** Legacy chat, shared retrieval defaults, and explicit dense/hybrid selection are unchanged. T09 has not started.

The user explicitly approved:

- One clearly labeled fictional VPN profile update in a separate v2 corpus, with every other document's content preserved.
- Activation only for validated chat and developer inspection.
- Two actual DeepSeek `deepseek-flash` calls using only the affected synthetic policy evidence, plus local embedding/retrieval tests.
- Deferral of the plan's default/fallback-provider rehearsal. This report does not certify a fallback or complete T02A.

## Synthetic change

The original [v1 VPN guide](../corpus/v1/documents/vpn_connect.md) does not specify a connection profile name. The copied [v2 guide](../corpus/v2/documents/vpn_connect.md) replaces only the sentence asking the employee to select the intended connection with an explicit instruction to select **Contoso-Demo-VPN-v2**. It calls that name fictional and not real vendor guidance.

Both corpora contain 30 documents and 30 deterministic chunks with stable document/chunk IDs. Independent byte comparison confirmed the other **29 documents are identical**. The changed document's revision is 2; unchanged documents retain revision 1. Corpus versions are v1/v2, and unknown effective dates, platforms, and product versions were not invented. Local token-count validation retained the approved 350–500 input-token checks.

| Corpus | SHA-256 |
|---|---|
| v1 | `115c0ac18eca299877e13af9f7330cbb78a9e6bedb3804aab9d7370ed00f09bc` |
| v2 | `8caca8c4f657e21bd91a3b0ff3851efd5288e8cd1122e36d5f64deef09a439d1` |

Original v1 documents/manifest/chunks and the T04/T05 indexes were not overwritten.

## Bundle implementation

[versioned_kb.py](../support/versioned_kb.py) owns the isolated runtime root `data\t08-indexes`:

```text
data\t08-indexes\
  active_version.json
  v1\
    manifest.json
    corpus.sqlite3
    corpus\
      manifest.json
      chunks.jsonl
      documents\
    dense_index\
    bm25_index\
  v2\
    ...same complete layout...
```

Each build:

1. Validates the input corpus manifest, source bytes, database, chunk IDs, embedding identity, and chunking settings using existing checks.
2. Copies only the manifest/chunks and approved source documents, plus a consistent SQLite backup, into a new private staging directory. It does not mutate the source application database.
3. Fully rebuilds dense and BM25 indexes from the same verified chunks. It does not copy or incrementally update the old indexes.
4. Verifies dense count/IDs/text/metadata/embedding normalization and BM25's exact statistics/checksum.
5. Runs targeted dense, BM25, and hybrid smoke queries; each must return the expected chunk in its top three.
6. Writes the completed bundle manifest and independently revalidates the staged bundle before publishing its directory. Builds never activate automatically and refuse to overwrite an existing version.

The completed manifest records corpus/manifest/chunk hashes, sorted chunk IDs/count, embedding model/digest, chunker, tokenizer, BM25/RRF/metric settings, actual UTC build timestamp, configuration version, and retrieval-smoke evidence. The preserved *input ingestion manifest* still records its historical unbuilt-index state; the separate **bundle manifest** and validated index markers describe the completed rebuild.

Activation verifies a complete bundle, writes and flushes a temporary pointer in the same root, then uses `os.replace` for atomic local pointer replacement. A single exclusive writer lock prevents simultaneous build/activation writers. Readers do not wait for a build or mix two pointer reads.

A failed embedding/build/smoke/final-validation/activation operation leaves the previous pointer unchanged. Failed staging directories are retained for explicit inspection, not automatically deleted. After an interrupted process, an existing `.writer.lock` blocks writes rather than guessing that it is stale; verify the recorded PID/operator state before manual cleanup.

Rollback is the same guarded activation operation targeting a retained older version. No deletion or garbage-collection operation was added.

## Request and UI consistency

[validated_chat.py](../support/validated_chat.py) resolves and pins the active bundle once, before retrieval/generation. Both retrievers receive paths from that same pinned object, and the answer contract checks returned content against its snapshot. Activating v2 while a v1 request is running does not redirect that request's second retrieval branch. Its response remains labeled v1.

Before any pointer exists, the pre-existing validated v1 path remains available. A malformed/corrupt existing pointer is an explicit runtime error, **not** a silent fallback to v1.

There is no answer-result cache in this path. Each new turn retrieves and generates again; Chroma clients/indexes are keyed by separate version directories. Prior chat messages retain their immutable evidence and recorded provider/model/version; they are not reused as answers or sent as validated-chat history.

The answer UI shows **Knowledge version: v1/v2**, including when there are no cited passages. Exact cited source cards retain their source/version. Full-article links include the response's version and read its retained bundle, not the mutable application knowledge table or whatever version is currently active.

**Tools → Developer portal → Knowledge versions** provides:

- Explicit complete-bundle build, with a required targeted query and expected chunk.
- Separate activation/rollback of an already complete version.
- A version-pinned active-bundle dense/hybrid/BM25 inspector.

These controls require the same isolated application database as validated chat. The earlier explicitly labeled T04/T05 v1 inspectors remain available as historical development tools; they do not follow the active pointer. Demo presentation remains free of response diagnostics. No authentication or production-hardening claim is made.

## Actual verification

### Automated checks

- Initial class setup correctly failed its smoke assertion because the fake hash encoder distinguished a trailing file newline from stripped chunk text. No tests ran in that attempt; only the fake encoder was corrected.
- Corrected initial versioning checks: **10 tests passed in 19.076 seconds**.
- Related regression group: **100 tests passed in 76.169 seconds**.
- Final group after adding pre-publication bundle verification and its failure test: **101 tests passed in 86.990 seconds**.

The final group covers corpus ingestion/update compatibility, dense/BM25/RRF, contract validation, the per-turn HTTP-client lifecycle, UI/developer integration, failed-build/smoke/final-validation preservation, failed atomic replacement, writer contention, corrupt/incomplete bundles, invalid pointers, mixed-version branches, in-flight activation, rollback, repeated new turns without cached answers, original-version overwrite refusal, and version-specific article rendering.

Pylance found no diagnostics in the new bundle/CLI/smoke/preparation modules or changed app/developer/ingestion/chat modules; tests retained only unused callback-parameter hints. Resolved changed-signature call sites were compatible. These are focused related tests, not a claim that every repository test was run.

### Real local indexes and retrieval

Both versions were fully rebuilt using local Ollama `qwen3-embedding:0.6b`, with the existing pinned digest, squared-L2 metric, unit normalization, and truncation safeguards retained. Independent reopening and six retrieval checks verified three passages per result, expected VPN chunk first, and consistent corpus version/hash across dense, BM25, and hybrid.

[Local evidence](T08-local-bundle-check.json) records the exact result IDs and hashes.

| Bundle | Completed-manifest SHA-256 |
|---|---|
| v1 | `bd7e6a0ae5b53d9880c24d0281d5276163f8fb2accf454a04d18ad12911eab3c` |
| v2 | `712eded0ee747782aa736fdb785ebef963e73a100c5d001b8fc44fef92770936` |

### Exactly two authorized DeepSeek calls

[Raw evidence](T08-live-policy-smoke.json) preserves the same synthetic query, exact supplied passages, raw JSON, citations, versions/hashes, and actual outcomes:

| Active version | Observed answer | Duration |
|---|---|---|
| v1 | Says no exact profile name is documented; cites E1. | 3348.4 ms |
| v2 | Names Contoso-Demo-VPN-v2 and explicitly identifies it as fictional; cites E1. | 1838.2 ms |

These durations include generation/client setup and cleanup, **not retrieval or browser rendering**. No speed improvement is inferred.

To honor the narrow API authorization, only `SYN-vpn_connect:0000`, selected from actual active-bundle hybrid results, was supplied to each call. The other two retrieved passages were not transmitted. This verifies retrieval plus the generation contract with one approved passage; it is **not** a live three-passage browser-chat API test.

Both outputs used contract status `answer`. The v1 text correctly reports the absence of an exact profile name, but this smoke does not establish that its status selection is the desired abstention behavior. No prompt repair or accuracy score was added. Structural citation checks are not entailment/correctness proof.

There were **two calls, zero retries, zero repairs**. Rollback to v1 and reactivation to v2 were verified afterward. v2 remains active.

### Browser verification

A temporary isolated application database and copies of both bundles used real local retrieval and **recorded-response replay**, not additional external calls. Browser checks observed v1's no-name response/version, explicit developer activation, v2's new profile/version, the exact v2 excerpt, and a version=v2 article URL. Demo had no Response details. A screenshot of the v2 response/source was inspected.

The stale shared browser tab did not submit its form; a fresh integrated browser page worked. Automation also initially navigated before activation completed and assumed a developer workspace persisted across navigation; corrected by selecting the workspace and awaiting confirmation. Rapid clear/input timing was not used as proof of history behavior; deterministic tests supply that evidence.

The temporary process was stopped, helper/subtree removed, and port closure verified. No server was left running.

## Operation and limits

After restarting the app, use the existing isolated T07 launch configuration, enable validated chat, and choose dense or hybrid explicitly under **Presentation**. Check **Knowledge versions** to inspect or roll back the active bundle. Legacy chat remains the default.

For CLI use:

```powershell
.\.venv\Scripts\python.exe scripts\manage_kb_versions.py status
.\.venv\Scripts\python.exe scripts\manage_kb_versions.py activate v1
.\.venv\Scripts\python.exe scripts\manage_kb_versions.py activate v2
```

[manage_kb_versions.py](../scripts/manage_kb_versions.py) also supports `build --corpus ... --database ... --smoke-query ... --expected-chunk ...` and `inspect --query ... --retriever dense|hybrid|bm25`. Build inputs must already be a verified separately ingested snapshot; missing resources fail explicitly. Do not edit completed bundles. To change approved knowledge, prepare a new version and rebuild. Local databases/indexes remain ignored runtime data; do not commit them or any stored credentials.

[prepare_v2_policy_demo.py](../scripts/prepare_v2_policy_demo.py) is the bounded one-time preparation command used here; it refuses existing v2 destinations. [smoke_versioned_update.py](../scripts/smoke_versioned_update.py) requires explicit two-call authorization and refuses to overwrite saved generation evidence; **do not rerun paid/API checks without new approval**.

Remaining limitation: default/fallback-provider rehearsal is explicitly deferred. No held-out evaluation data, model retraining, integrity-check removal, shared-retriever activation, new default retriever, T09 work, or technical-plan edit occurred.

The [command record](T08-command-log.txt) includes every shell command and its actual outcome, including unsuccessful attempts.
