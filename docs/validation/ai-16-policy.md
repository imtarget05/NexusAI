# AI-16 scoped approval and evidence validation

The graph RAG node validates typed gateway responses before publication. Only verified answers with indexed citations matching the retrieved document, chunk and dataset pass. Missing evidence and selected injection patterns abstain. An unauthorized retrieval fails before model dispatch. The simple bilingual pattern check is not a general injection detector.

The gateway and MCP execution now bind approval access to the original requester hash in addition to dataset scope. A requester cannot review their own proposal. A replay requires the same owner and an independent recorded reviewer. The operation remains a local sandbox record. No external payment provider is invoked.

Python 3.12 local commands from the repo root:

- python -m unittest discover -s tests — 152 passed. tests/test_policy_gate.py covers same-scope peers, self-review, policy change, expiry, duplicate decisions, replay, malformed output, foreign evidence and injection. The expired record had zero executions. Two executions of a separately approved record produced one durable outcome.
- python scripts/e2e_graph.py — 12 routes passed, three cited answers and one abstention in the four RAG requests.
- python scripts/e2e_nexus_mcp_sdk.py — official SDK sandbox approval, execution and replay passed with simulated retrieval.

Open work includes the full frozen evaluation and human review, graph-integrated approval pause/resume and broader adversarial coverage. The gate checks the gateway envelope and citation identity. It cannot establish factual quality on its own.

## Graph-integrated sandbox approval

Run the AI-15 API and worker with identical NEXUSAI_REVIEWER_TOKENS (JSON mapping reviewer credentials to dataset lists) and NEXUSAI_APPROVAL_POLICY_REVISION. POST /v1/agent-runs with mode sandbox_refund requires explicit arguments order_id, amount_minor (positive integer VND) and reason. Free text cannot select a mutation. LangGraph pauses before the sandbox node. A separate reviewer reads GET /v1/approvals/{run_id} and checks the displayed arguments, expiry and policy. POST /v1/approvals on the graph service accepts run_id, expected_revision, binding and decision (approve or reject). This endpoint is distinct from the legacy gateway on a separate port.

The original 120-second run deadline covers the decision and resume. An approved worker rechecks the requester ACL, policy and reviewer grant. The receipt and final state commit together in the local queue DB. No payment service is contacted. Minimal operation receipts survive checkpoint pruning for replay prevention. Rotation of bearer credentials changes local principal identity. A production identity provider and a separate receipt retention policy remain open.

Python 3.12 python -m unittest discover -s tests passed 157 tests. tests/test_graph_approval.py verified restart in another process, one receipt, post-prune replay denial, changed binding, altered fields, stale revision, self-decision, foreign reviewer, rejection, expiry and policy change. python scripts/e2e_graph_http.py and python scripts/e2e_graph.py passed existing SSE and 12-route coverage. The approval tests used ASGI TestClient and a subprocess worker. Full frozen quality evaluation remains open.

## Evidence boundary (2026-12-22)

This continuation reran 157/157 unit tests using the installed Python 3.15 environment; the exact log is [`../evidence/nexusai-python-full-suite-py315-20261222T1203Z.log`](../evidence/nexusai-python-full-suite-py315-20261222T1203Z.log). The installed LangGraph was 0.2.76, not the 1.3.5 repository pin. The two graph E2E scripts were not rerun here, and their raw logs are absent from the repository. Approval/API tests ran through in-process ASGI TestClient; they do not prove the full external acceptance oracle. The six targeted gateway approval tests also passed on Python 3.12. AI-16-T remains IN_PROGRESS.
