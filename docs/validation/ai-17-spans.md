# AI-17 private graph telemetry

The local worker records graph_spans in NEXUSAI_JOB_DB, keyed by the run ID. Only allowlisted node names, outcome, duration, numeric token total and configuration digest are recorded alongside that ID. No text, filename or bearer is required for the trace. Run cleanup removes its spans. RAG uses the existing daily reservation ledger. Configure NEXUSAI_DAILY_TOKEN_BUDGETS as a JSON object mapping operator credentials to positive integer daily limits. Unconfigured operators have no daily cap. Failed requests can leave a conservative reservation until the UTC day changes.

Python 3.12 python -m unittest discover -s tests passed 159 tests. The telemetry tests verify that a one-token budget prevents model dispatch, two simulated 12-token calls settle 24 tokens, a seeded secret is absent from trace rows and an expired tool deadline prevents execution. python scripts/e2e_graph.py passed 12 local graph requests with RAGFlow and Ollama. The paired prompt experiment is separate from this test.

This is a node-boundary deadline. In-flight HTTP cancellation, a single combined tool and RAG trace, complete log inspection and provider billing remain open. Local Ollama monetary cost is unavailable.

## Evidence boundary (2026-12-22)

The latest rerun of `python3 -m unittest discover -s tests -v` passed 162 tests under Python 3.15.3; see [`../evidence/nexusai-python-full-suite-py315-20261222T1210Z.log`](../evidence/nexusai-python-full-suite-py315-20261222T1210Z.log). The installed LangGraph/checkpointer versions were 0.2.76/2.0.11, not the requirements-jobs pins 1.3.5/3.2.0. The full real RAG/model/tool trace and time/token-cap release oracle remain unverified; the unit tests use temporary SQLite, synthetic tokens and mocked model calls.

## Deadline-bounded gateway HTTP calls

Graph-run deadlines now cap the Ollama answer/verifier and RAGFlow retrieval request timeouts. The cap is recomputed for each call from the remaining deadline. Mock unit tests cover both call paths and expired-deadline refusal. This is not immediate cancellation of in-flight HTTP during a user cancellation, and it does not establish live provider timeout behavior.

## Chat browser deadline

Chrome marks web requests with X-Nexus-Client set to web. The gateway uses up to 27 seconds across retrieval, generation and verification, reserving three seconds before the existing 30-second UI timer. A client cannot provide the budget or extend a tighter configured deadline. Timeout responses contain HTTP 504, a stable error code and the request trace. The client unlocks manual retry. A timeout after budget expiry does not increment the provider breaker. Socket read timeouts do not forcibly interrupt CPU-bound work or a stream continuously sending partial data. The 30-second browser guard remains necessary.

Local commands from this repo using its Python environment, installed Chrome and NODE_PATH pointing at Playwright:

- python -m unittest discover -s tests passed 181 cases. The delayed HTTP fixture initially returned 200 after 1.5 seconds despite its 250 ms budget. The fixed path returns 504 and the next request completes independently.
- node --test tests/test_nexus_web_ui_runtime.cjs passed five cases.
- python -m scripts.e2e_chat_timeout used a 500 ms test budget. Chrome displayed a timeout with trace ID, then a manual retry returned 200 with no verified source. No stale citations remained.
- python -m scripts.e2e_nexus_browser passed against local RAGFlow and Ollama. Invalid credentials returned 401, authorized fare and mixed prompt responses each displayed five citations, the other tenant and an unknown booking each returned zero.

The fault test uses a delayed retrieval service. The live model run does not prove cold startup latency under load.
