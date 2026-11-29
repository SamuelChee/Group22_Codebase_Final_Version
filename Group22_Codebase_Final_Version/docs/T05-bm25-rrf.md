# T05 isolated BM25 and reciprocal-rank fusion

## Status and scope

Implementation and development verification are complete, awaiting human review. T04 and the synthetic corpus were approved for T05 development only. No held-out evaluation data, gold labels, generation experiments, corpus freeze, default-retriever selection, or later-stage implementation were performed.

The pinned inspectors remain opt-in development tools. Chat, MCP retrieval, and generic retrieval settings are unchanged.

## Implementation

- [BM25](../support/bm25_v1.py) uses the exact verified 30 v1 chunks and stable chunk IDs used by T04. It persists document term counts, lengths, document frequencies, heading terms, tokenizer/scoring settings, snapshot hashes, a checksum, and the actual build timestamp in the isolated `data\t05-corpus-v1-bm25\index.json`.
- The generic tokenizer preserves exact hexadecimal codes, dotted versions, hyphenated identifiers, absolute paths, and command flags, adding component forms without hard-coded corpus identifiers. It case-folds text and reuses existing stopwords.
- Scoring reuses the repository's existing positive-IDF BM25 implementation: `k1=1.2`, `b=0.75`, plus its existing title/source heading boost of `2.0` per matching term. This is **BM25 with heading boost**, not a claim of pure unmodified BM25. Token expansion affects term lengths/frequencies; these settings are recorded, not tuned on evaluation data.
- [Hybrid retrieval](../support/hybrid_v1.py) requests up to 20 candidates each from dense and BM25, uses equal contributions `1/(60 + one-based rank)`, deduplicates by chunk ID, and returns three fused chunks by default. A missing branch contributes zero and its rank is `null`, never an invented rank. Ties use ascending stable chunk ID.
- The persistent dense index is reused. Corpus hashes, source text, database records, model digest, and candidate identities/ranks/version are verified. Invalid, stale, incomplete, unowned, shared, or overlapping destinations fail explicitly instead of being silently rebuilt.
- The isolated BM25 path makes no embedding request. Hybrid uses local Qwen embeddings at `http://127.0.0.1:11434` with T04's existing normalization, no-truncation encoding, digest checks, and squared-L2 distance.
- The [developer inspector](../support/developer.py) now offers pinned BM25 and hybrid options, requiring the isolated database and internal audience. It shows original query, no applied rewrite, corpus version, passages/titles/chunk IDs, branch/fused ranks, duration, and candidate comparison tables. Scores are explicitly not calibrated confidence.
- The [development runner](../scripts/inspect_hybrid_v1.py) writes actual dense/BM25/fused outputs and refuses to overwrite existing evidence. The CLI fixes final top-k at three. The UI retains its existing diagnostic top-N control; this does not implement the later generator's context-budget contract.

## Actual development observations

The five existing [approved unlabelled synthetic queries](../corpus/dev/dense_inspection.json) produced the [persisted rankings and passages](T05-hybrid-inspection.json). Each returned 20 dense candidates, 20 BM25 candidates, and three fused results from corpus hash `115c0ac18eca299877e13af9f7330cbb78a9e6bedb3804aab9d7370ed00f09bc`.

| Query | Dense first | BM25 first | Fused first | Duration ms |
|---|---|---|---|---:|
| dense-dev-01 | SYN-mfa_clock_connectivity:0000 | SYN-mfa_prompt:0000 | SYN-mfa_clock_connectivity:0000 | 3604.5 |
| dense-dev-02 | SYN-vpn_service_incident:0000 | SYN-vpn_service_incident:0000 | SYN-vpn_service_incident:0000 | 286.2 |
| dense-dev-03 | SYN-email_sync:0000 | SYN-email_receiving:0000 | SYN-email_receiving:0000 | 245.8 |
| dense-dev-04 | SYN-wifi_portal:0000 | SYN-wifi_portal:0000 | SYN-wifi_portal:0000 | 260.7 |
| dense-dev-05 | SYN-printing_queue:0000 | SYN-printing_queue:0000 | SYN-printing_queue:0000 | 245.9 |

The first call created BM25 statistics; subsequent calls reused them. No component breakdown was measured for that first call. These are local observations, not an accuracy study, latency guarantee, or evidence that hybrid is better. In particular, the changed email first result is not automatically a correctness improvement.

## Verification

- **45 related tests passed in 40.376 seconds**, including dense snapshot safety, inspection runners, BM25/RRF, legacy retrieval/settings, and the full UI test module.
- The separate initial ten-test run and the later 16-test integration run passed; the deliberately failing pre-implementation import baseline is also recorded.
- All **215 persisted result rows** matched every corresponding verified snapshot field. Candidate limits, deduplication, one-based ranks, exact RRF values and full top-three ordering were independently recomputed.
- All five dense top-three IDs and distances matched T04's historical output within `0.00001`.
- A new process reopened both live indexes, reproduced the first query's full rankings, and confirmed unchanged BM25 index bytes.
- The live synthetic identifier `SYN-PRINT-02` returned `SYN-printing_queue:0000` first in the BM25 diagnostic.
- Real Streamlit AppTest runs matched the persisted top-three passages and ranks without UI exceptions/errors: hybrid 330.6 ms, BM25 62.2 ms. Mocked full-application tests also verify wrong-database/public-audience rejection and the existing dense inspector.
- Pylance found no diagnostics in the new modules or updated inspector/runner; syntax checks passed for the dense module and hybrid tests. The shared retrieval module retains an unrelated existing unused-import hint.
- Exact commands, failures, outcomes, and tool-validation observations are in the [command record](T05-command-log.txt).

## Reproduce locally

Use the same isolated database and the internal audience as the [T04 inspector](T04-dense-retrieval.md). Under **Developer portal -> RAG inspection**, select **BM25 (isolated pinned v1 diagnostic)** or **Hybrid RRF (isolated pinned v1 snapshot)**.

For a new evidence destination, with local Ollama available and from the project directory:

```powershell
.\.venv\Scripts\python.exe scripts\inspect_hybrid_v1.py `
  --queries corpus\dev\dense_inspection.json `
  --output docs\T05-hybrid-inspection-repeat.json `
  --corpus-dir corpus\v1 --database data\t03-corpus-v1.sqlite3 `
  --dense-index-dir data\t04-corpus-v1-chroma `
  --bm25-index-dir data\t05-corpus-v1-bm25
```

That example was not executed; the actual recorded run used the original evidence destination.

## Remaining boundaries

There is no known T05 implementation blocker. Human review is required before T06. The current corpus manifest retains its historical T03 state; index metadata is separate and is not T08 atomic bundle activation. Integrity checks remain enabled. T06 answer validation, T07 chat integration, version activation, frozen evaluation, and retriever-default selection are not completed by this task.
