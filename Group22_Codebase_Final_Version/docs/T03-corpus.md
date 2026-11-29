# T03 synthetic corpus v1

## Scope and status

The user approved five support topics—VPN, email, MFA, Wi-Fi, and printing—and an isolated ingestion target. The earlier request for exactly five documents was withdrawn; the user subsequently selected 30 documents and an update to the existing, unfrozen v1. The resulting corpus has 30 short synthetic documents, six per topic, within the plan's suggested 15–30-document starting scope.

All documents explicitly state that the organizational policy is synthetic. Example error identifiers are fictional, not vendor error codes. No real organizational policy, effective date, product version, or licence attribution is claimed. Platform-specific examples are described in the text, but platform applicability is not verified in the metadata.

T03 ingestion and inspection are recorded for human review; the corpus is not represented as a frozen evaluation release. The existing default application database was not targeted. No held-out evaluation data or gold labels were accessed.

## Artifacts

- [Synthetic documents](../corpus/v1/documents)
- [Corpus manifest](../corpus/v1/manifest.json)
- [Chunk export](../corpus/v1/chunks.jsonl)
- [Ingestion script](../scripts/ingest_synthetic_corpus.py)
- [Guarded update script](../scripts/update_synthetic_corpus.py)
- Isolated database: `data\t03-corpus-v1.sqlite3` (Git-ignored).
- [Command record](T03-command-log.txt)

The manifest records stable document and chunk IDs, source and chunk hashes, synthetic provenance, unknown metadata as `null`, the actual build timestamp, and the independently selected Ollama embedding model and digest. Its corpus hash is `115c0ac18eca299877e13af9f7330cbb78a9e6bedb3804aab9d7370ed00f09bc`.

The isolated database contains 30 published synthetic records. The five original seed records remain present but unpublished there so that an application restart does not republish them. The update added new records without resetting existing records, tickets, or profiles. Previous 15-document manifest and chunk snapshots are retained in the session workspace. This database is separate from the existing default database.

## Chunking and inspection

The current application chunker was used with a 4,000-character size and 300-character overlap setting. Each document is one chunk, so no overlap is applied. Every chunk retains its document heading. The local `qwen3-embedding:0.6b` service measured 352–411 input tokens per chunk; these are Qwen measurements, not DeepSeek token counts.

Ten generated chunks were manually inspected: five from the original corpus and five from the expansion.

| Chunk | Inspection |
|---|---|
| `SYN-email_sending:0000` | Fictional label, sending-versus-delivery distinction, ordered checks, and escalation preserved. |
| `SYN-mfa_unexpected:0000` | Fictional label, unexpected-prompt warning, secret-handling boundary, and fictional identifier preserved. |
| `SYN-printing_queue:0000` | Exact fictional `SYN-PRINT-02` identifier is retained and explicitly distinguished from a real vendor error. |
| `SYN-vpn_connect:0000` | Longest measured procedure in the corpus: heading, six ordered checks, platform/version limits, and escalation preserved. |
| `SYN-wifi_connect:0000` | Fictional label, platform examples, safe checks, and escalation preserved. |
| `SYN-email_attachment:0000` | Fictional attachment warning and identifier, safe checks, and escalation preserved. |
| `SYN-mfa_accessibility:0000` | Fictional scope, privacy safeguards, and support boundaries preserved. |
| `SYN-printing_multiple_users:0000` | Fictional exact identifier and restrictions on shared queues preserved. |
| `SYN-vpn_service_incident:0000` | Published-status limits, six ordered checks, and follow-up boundaries preserved. |
| `SYN-wifi_portal:0000` | Fictional portal scenario, warning handling, and escalation preserved. |

These are inspection observations, not a scored retrieval benchmark. No specific real product version is asserted; the corpus includes version-sensitive cautions rather than validated version-specific vendor instructions.

## Verification

- SQLite `PRAGMA quick_check`: `ok`; after application initialization, 30 synthetic records remained published and five original seed records remained unpublished. Ticket and draft counts remained zero.
- All source hashes matched the manifest, and the 30 application-generated chunks matched the exported document IDs, chunk indexes, and text as a set.
- Local subprocess MCP searches for the fictional identifiers `SYN-PRINT-02` and `SYN-MFA-06` returned the matching passages. These are development smoke checks, not a retrieval evaluation or completion of the later MCP gate.
- A second isolated build using the real local embedding service produced the same corpus hash and identical chunk-file SHA-256. Its three temporary files were removed.
- Twenty-one focused corpus, guarded-update, and existing RAG tests passed. Tests include preservation, stale-input, and rollback checks.

## Open boundaries

- The manifest is a **corpus and chunk snapshot**, not a completed versioned index manifest. No dense or persistent lexical index was built during T03. T04 subsequently built a separate [development-only dense index](T04-dense-retrieval.md); T05 and versioned activation remain separate work.
- The model digest is checked during ingestion, but runtime use does not yet enforce that a mutable model tag still resolves to that digest.
- Legacy MCP retrieval currently returns a document ID and chunk index rather than the manifest's explicit `chunk_id` field. The isolated T04 inspector exposes the stable chunk ID; propagation through legacy retrieval and citations remains later work.
- Runtime chunk order differs from export order because existing record ordering was preserved; their IDs and content match as a set. Later index work must use a consistent ordering where required.
- The current assistant's service-intent choices are VPN, email, Wi-Fi, and printing; standalone MFA chat routing is not established by this task, although MFA documents are in the isolated corpus.
- The app can edit isolated knowledge records after ingestion. The manifest does not enforce immutability or detect later edits at runtime; versioning and activation remain future work.
- If an ingestion fails after creating a destination, it may leave a partial new file. The script refuses to overwrite it on a later run; inspect the exact destination before deciding how to clean up or retry.
- The guarded update restores artifacts for tested ordinary failures, but it is not the plan's crash-safe atomic bundle activation. An interrupted update can require inspecting the retained snapshots and database before recovery; T08 remains separate work.
- The user should inspect and approve corpus content and any later dataset labels before a freeze. Synthetic identifiers and documents do not establish real-world vendor coverage.
