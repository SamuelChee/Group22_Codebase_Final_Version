# T01 repository and requirements audit

## Scope and evidence

T01 is the repository and requirements audit in section 19.3 of the [technical plan](smartit-technical-plan.txt). The user authorized T01, the initial task board, saving the plan, and a local virtual environment; T02 requires separate human approval. This report is an audit, not a feature implementation or a claim that the G0 requirements gate has passed.

Sources: the supplied plan; the instructor's three-page `DSAI5205_Final_Project_Guidance.pdf` outside this checkout; the newer announcement and presentation information supplied by the user; and the project files and test results identified below. The [command record](T01-command-log.txt) records commands and actual outcomes.

No held-out evaluation data or gold labels were accessed. No application smoke start, live model inference, main evaluation, or full test suite was run.

## Requirements

- The instructor guidance requires a working, interactive LLM-based application using at least one modern LLM technique. It encourages an external knowledge source when appropriate; a large comparative experiment is not required.
- The presentation is 18 minutes: 14 minutes for the talk and demonstration, followed by 4 minutes for questions. All group members must speak and be ready to answer questions. The report is at most 10 pages, excluding references. The PDF specifies the required slide and report contents and submission filenames.
- The original PDF lists presentation and demonstration at 45%, report at 35%, and slides at 20%. The newer announcement supplied by the user separates live assessment from final-content assessment, but does not state revised numeric weights. Confirm the applicable weighting rather than assuming it.
- The newer announcement requires complete initial slides and report by 11:59 PM on the Sunday before the presentation, and a unified final submission by the end of Week 13. The user confirmed the relative initial deadline for the November 9 presentation and stated the final report deadline is November 29, 2026 at 11:59 PM. The initial deadline's calendar date was not explicitly supplied. The original PDF contains a confusing example describing November 9 as a Sunday.
- The PDF encourages proper GenAI assistance and states that students remain responsible for every statement, analysis, and result. The user reported that no additional AI-use policy is available; this does not establish that no further requirements exist.
- The technical plan sets more ambitious project goals than the minimum PDF: RAG with inspectable evidence, three generation conditions, a bounded human-confirmed MCP ticket workflow, a frozen evaluation, and traceable presentation and final releases. These are plan targets, not verified existing results.

## Repository and environment findings

1. **Baseline.** At initial inspection Git reported branch `feat/enchancements`, HEAD `1bb28c67caf8b66a94dc245de7522711b44d727b`, and no short-status changes. Python reported version 3.12.0. This identifies the inspected state, not a release.
2. **Environment.** The project virtual environment was initially absent. It was created using Python 3.12, then the documented locked dependencies were installed after a missing-`streamlit` import failure. The subsequent import check succeeded, and `pip check` reported no broken requirements. This does not establish that a local model is installed or working.
3. **RAG.** [retrieval.py](../support/retrieval.py) implements sparse BM25-style search, Chroma dense search, and reciprocal-rank fusion over shared chunks. Dense and hybrid chat searches may fall back to sparse results, with a fallback note on results. Fair comparisons must distinguish fallback from the requested condition. Retrieval quality was not measured.
4. **Citations.** [retrieval.py](../support/retrieval.py) links to an article, and [citations.py](../support/citations.py) de-duplicates references by source. [README.md](../README.md) states that there is no automatic check that a cited runbook answers the question. Exact-passage navigation and citation support, both relevant to the plan, were not established here.
5. **MCP and ticket flow.** [assistant.py](../support/assistant.py) uses a FastMCP stdio client; [mcp_server.py](../support/mcp_server.py) exposes ticket tools; [ticket_ui.py](../support/ticket_ui.py) provides an editable submission form. The focused baseline exercised existing subprocess MCP and ticket tests using isolated test databases. This does not by itself establish the plan's distinct payload-hash confirmation binding and persisted action-ID invariants, or substitute for the planned integration gate.
6. **Access limitations.** [README.md](../README.md) and [demo-deployment.md](demo-deployment.md) describe username-only sign-in and no production authentication or authorization. The audit did not inspect databases, credentials, or real user records. Public deployment safety is not established.
7. **Evaluation.** No held-out set, gold labels, or evaluation results were inspected. The existence or correctness of approved labels, frozen datasets, fair no-RAG comparisons, and scored outputs is not established.

## Validation

- Dependency imports: succeeded after installing the lock file.
- `pip check`: succeeded; no broken requirements found.
- Focused existing baseline: 14 tests across `test_rag`, `test_poc`, and `test_ticket_flow` passed in 27.434 seconds. An unauthorized-ticket test deliberately triggered and caught a server-side `PermissionError`; its traceback appeared in the output.
- No live model inference, application smoke start, full suite, citation-quality evaluation, or held-out evaluation was performed.

## Decision register

| ID | Open decision | Evidence and consequence | Owner |
|---|---|---|---|
| D01 | Confirm any revised numeric grading weights and any separate GenAI disclosure rules when authoritative information is available. | The user confirmed the initial deadline in relative terms but reported no updated weighting or additional AI-use policy available. The announcement does not specify revised weights; the original PDF has a confusing date example. | Human, using Canvas or instructor clarification. |
| D02 | Review T01 and approve or reject a bounded T02 task card. | T02 is not authorized by T01. | Human. |
| D03 | Decide and verify the model, embedding model, and reproducible smoke-start configuration. | Imports and dependency consistency passed; model availability and inference were not tested. | Human approves T02 scope. |
| D04 | Approve corpus scope and provenance. | The plan identifies this as a human decision; corpus suitability was not assessed here. | Human. |
| D05 | Approve a bounded assessment of exact-passage citations and controlled retrieval fallback. | Current article links and documented validation limitations do not establish the plan's evidence requirements. | Human. |
| D06 | Approve a bounded assessment of MCP confirmation binding, idempotency, and failure handling. | Focused existing tests passed, but they do not prove every plan invariant. | Human. |
| D07 | Define evaluation access and approval boundaries before any evaluation work. | No held-out data or labels were accessed. | Human. |

## Status

The bounded T01 audit and decision register are recorded for human review. Open requirements decisions remain; G0 is not claimed complete. No application implementation changes were made. Stop before T02 until the human explicitly approves it.
