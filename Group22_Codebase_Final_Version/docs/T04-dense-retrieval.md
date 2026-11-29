# T04 isolated dense retrieval

## Scope and status

The user approved the T03 corpus for T04 development, authorized synthetic development queries derived only from that corpus, and selected a separate index location. This does not freeze the corpus or authorize held-out evaluation.

T04 implements a pinned **development inspector** for the isolated v1 snapshot. It did not activate that index for chat or hybrid retrieval. Subsequent [T05 development work](T05-bm25-rrf.md) adds a separate pinned BM25/hybrid inspector over the same chunks; the existing generic application retrieval paths remain separate.

## Index and safeguards

- Corpus: 30 synthetic documents and 30 chunks from [v1](../corpus/v1/manifest.json), corpus SHA-256 `115c0ac18eca299877e13af9f7330cbb78a9e6bedb3804aab9d7370ed00f09bc`.
- Database: the existing isolated `data\t03-corpus-v1.sqlite3`, read-only for snapshot verification.
- Persistent index: `data\t04-corpus-v1-chroma`, separate from the shared `data\chroma` directory and Git-ignored.
- Embedding: local Ollama `qwen3-embedding:0.6b`, digest `ac6da0dfba84a81fdbfbaf330198c33cd77c4cdfc53e8bc50eb581914a15621d`. Model digest is checked around embedding calls.
- Encoding: the final implementation uses the same local `/api/embed` path for documents and queries with `truncate: false`. It explicitly normalizes vectors to unit L2 norm and rejects invalid vectors.
- Metric: Chroma HNSW squared L2. A synthetic-vector check observed distances 0 and 25 for vectors at Euclidean distances 0 and 5, and the persisted collection reports `l2`. Distances and the derived score in the JSON are not calibrated confidence.
- The snapshot checks source hashes, database records, chunk IDs and texts, chunking settings, model digest, index metadata, and the stored vector set. An incomplete or mismatched index fails explicitly; it is not silently rebuilt or replaced.

The first index was built with the prior LangChain Ollama adapter. After changing to explicit no-truncation requests, all 30 stored document vectors were re-encoded locally and compared; the largest absolute difference was `6.672736557744585e-09`. The final query run used `truncate: false`. No external model request was made by the implementation agent.

## Development inspection

The [development queries](../corpus/dev/dense_inspection.json) are synthetic, were written before observing results, and have no gold labels. The [final result file](T04-dense-inspection-final.json) contains the actual query text, three returned passages per query, document and chunk IDs, ranks, distances, source mappings, and measured durations. No query rewriting was applied.

| Query ID | First returned chunk | Squared L2 distance |
|---|---|---:|
| `dense-dev-01` | `SYN-mfa_clock_connectivity:0000` | 0.632248 |
| `dense-dev-02` | `SYN-vpn_service_incident:0000` | 0.624111 |
| `dense-dev-03` | `SYN-email_sync:0000` | 0.417810 |
| `dense-dev-04` | `SYN-wifi_portal:0000` | 0.360411 |
| `dense-dev-05` | `SYN-printing_queue:0000` | 0.465819 |

These are observed results, not accuracy or relevance scores. The initial creation-and-query run took 44,103.3 ms for its first query, including index construction. The final five queries reused the index and took 6,286.8–6,441.7 ms each, including snapshot checks and client reopening. These timings are a small local observation, not a latency benchmark.

After the user-approved IPv4 loopback change, three repeated development searches took 219.4, 161.1, and 172.2 ms with the integrity checks enabled; their top-three IDs and distances matched the prior recorded results within `0.00001`. A subsequent live inspector UI check reported 818.6 ms and the same top-three IDs and distances. These are small local observations, not latency guarantees. The earlier timings and result files remain unchanged as historical evidence; see the [loopback command record](T04-loopback-command-log.txt).

## Verification

- The approved corpus source hashes, isolated database records, and exported chunk identities matched before indexing.
- A new process reopened the persistent index and reproduced the first preliminary query's top-three IDs and distances. The actual Streamlit inspector subsequently displayed the final run's first top chunk and squared-L2 metric without UI errors.
- Final result validation checked five queries, 15 result rows, query mapping, source text, stable IDs, rank order, distances, and display-score calculation.
- The final focused regression suite passed 32 tests; compilation and Pylance syntax checks succeeded. Tests cover isolation, stale sources, partial indexes, metric mismatches, no-truncation request payloads, and inspector behavior.
- No held-out evaluation data or gold labels were accessed. Exact commands and outcomes are in the [command record](T04-command-log.txt).

## How to inspect locally

From the project directory, select the isolated database for the app process, then start the application:

```powershell
$env:SUPPORT_DB = Join-Path (Get-Location) 'data\t03-corpus-v1.sqlite3'
.\run.ps1
```

After signing in, open **Developer portal → RAG inspection**, choose **Dense (isolated pinned v1 snapshot)** and the **internal** audience, and enter a development query. The option refuses to run against the default database. It displays the retrieved passage directly; its article link is not yet an exact-passage citation.

## Remaining boundaries

- This T04 snapshot inspector does not change chat retrieval. T05 now provides a separate development hybrid comparison; T07 chat integration remains future work.
- T03's corpus manifest still records the state at T03 completion, when indexes had not been built. The T04 index has its own persistent metadata; it is not the plan's versioned bundle or atomic activation mechanism.
- Legacy MCP retrieval does not yet expose the manifest's explicit `chunk_id`; the isolated dense inspector does. Exact-passage citation behavior remains future work.
- The corpus is synthetic, the examples are unlabelled and small, and standalone MFA chat routing remains unverified. Results do not establish real-world generalization.
- A partially created isolated index is rejected rather than automatically deleted. If an index build is interrupted, inspect the exact isolated directory before deciding how to recover.
