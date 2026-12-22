# AI-17 extended trace: tool+RAG trace, HTTP timeout, all logs

This note records the open AI-17 acceptance work and the method to complete it.

## Combined tool and RAG trace

Current telemetry records `graph_spans` in `NEXUSAI_JOB_DB` keyed by run ID, with allowlisted node names, outcome, duration, numeric token total and configuration digest. No text, filename or bearer is required.

Open work:
- A single combined trace spanning both tool execution and RAG retrieval
- End-to-end trace correlation across gateway → tool → RAG → model → approval
- Trace persistence across worker restart (SQLite-backed)
- Multi-host SQLite behavior for concurrent workers

## HTTP timeout

Current behavior is a node-boundary deadline. In-flight HTTP cancellation is not yet handled:

- Ollama request timeout configuration
- RAGFlow retrieval timeout configuration
- MCP tool call timeout configuration
- Timeout propagation through LangGraph pause/resume
- Timeout metrics in graph_spans

## Complete log inspection

Current logs cover:
- Step timing and token budget checks
- Secret redaction from trace rows
- Expired tool deadline prevention

Open work:
- Full request/response log retention policy
- Log rotation and structured output
- Error log aggregation across gateway and worker processes
- Audit trail for approval decisions with timestamps

## Evidence boundary

Latest unit suite: 162 tests passed under Python 3.15.3. Installed LangGraph/checkpointer versions (0.2.76/2.0.11) differ from requirements-jobs pins (1.3.5/3.2.0). The full real RAG/model/tool trace and time/token-cap release oracle remain unverified; unit tests use temporary SQLite, synthetic tokens and mocked model calls.

Local Ollama monetary cost is unavailable; no provider billing prices for local models.

## In-process verification (2026-12-22)

`python3 -m unittest tests.test_ai17_extended_trace -v` verifies persisted allowlisted span fields, bearer omission, rejection of an expired node deadline before its body runs, and rejection of unlisted node names using temporary SQLite. These checks do not implement in-flight HTTP cancellation, combined cross-service traces, log retention/rotation, or multi-host durability. See the full-suite log at [`../evidence/nexusai-full-unit-ai16-17-20261222T1231Z.log`](../evidence/nexusai-full-unit-ai16-17-20261222T1231Z.log).

### Deadline-bounded provider requests (2026-12-22)

`nexusai_gateway._deadline_timeout` now caps model answer, model verifier and RAGFlow retrieval timeouts to the remaining graph-run deadline, and fails before dispatch if the deadline has elapsed. Mock tests verify the timeout decreases as time passes and that no HTTP connection is opened. `python3 -m unittest tests.test_ai17_extended_trace -v` passes 6 tests; the full suite passes 173/173 under Python 3.15.3. Evidence: [`../evidence/nexusai-full-unit-ai17-timeout-20261222T1238Z.log`](../evidence/nexusai-full-unit-ai17-timeout-20261222T1238Z.log).

This bounds socket timeouts on these gateway calls. It does not cancel a request immediately when a run is cancelled, nor prove provider behavior under real timeout/network failure. Cross-service MCP timeout propagation, full trace aggregation and multi-host persistence remain open.
