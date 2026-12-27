# Upstream baseline and source attribution

NexusAI uses the RAGFlow container tagged `v1.1.0` for document parsing, indexing and retrieval. The official source tag resolves to `43ee1ef65c11b15f6979c7a487fed7cc47a3da98` at [`infiniflow/ragflow`](https://github.com/infiniflow/ragflow). The gateway, policy, queue, evaluation and MCP code in this repository is a separate application around RAGFlow; the RAGFlow runtime is not vendored into this source tree.

[`scripts/compare_ragflow_source.py`](scripts/compare_ragflow_source.py) compares a NexusAI source snapshot with that RAGFlow tag by tracked path and Git blob. Run `python3 scripts/compare_ragflow_source.py --ragflow-checkout /path/to/ragflow --project-commit c4e25346790e737bb4222411d98fc3b2722d61e0` against the exact tag checkout to reproduce the [historical manifest](docs/provenance/ragflow-v1.1.0-file-matches.json). Among 160 NexusAI tracked files and 6,937 RAGFlow tracked files, four paths overlap (`.gitignore`, `AGENTS.md`, `README.md`, `web/index.html`); all four differ. No tracked nonempty file has an identical Git blob in both snapshots.

A fresh checkout of the same RAGFlow commit was compared with NexusAI
`c397cae` on 2026-12-27. The [current manifest](docs/provenance/ragflow-v1.1.0-current-file-matches.json)
has 176 project paths; the same four paths overlap and differ, and there are
still zero exact nonempty blob matches. The script defaults to `HEAD` and
records the resolved project commit. This is a file-level comparison only.

This byte comparison does not prove authorship, exclude copied fragments or cover other RAGFlow revisions, generated content or third-party dependencies. It also does not prove the pinned container image corresponds byte-for-byte to this source tag. Container digest, license notices, dependency vulnerabilities and live runtime compatibility require separate evidence.
