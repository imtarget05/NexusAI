# AI-17 deadline-bounded HTTP timeout check

`nexusai_gateway._deadline_timeout` caps the HTTP timeout to the remaining graph deadline for RAGFlow retrieval, model completion and grounded-answer verification. An already-expired deadline raises `TimeoutError` before the HTTP call is dispatched.

Tests: `python3 -m unittest tests.test_ai17_extended_trace -v` passed 6/6; `python3 -m unittest discover -s tests -v` passed **173/173** in 2.682 seconds on Python 3.15.3. Full log: [`nexusai-full-unit-ai17-timeout-20261222T1238Z.log`](nexusai-full-unit-ai17-timeout-20261222T1238Z.log), SHA-256 `3a336ee93d3da076ac008d31488ee5662b8c544066b4076cecbc857d758bb863`.

`py_compile` on the gateway and both AI-16/AI-17 test modules, `actionlint .github/workflows/ci.yml`, and `git diff --check` passed. Tests use mocks and temporary SQLite; no HTTP request, model, RAGFlow, DB service or shared service was contacted.

Remaining limitations: timeout is a per-request socket bound, not immediate cancellation of an in-flight request on graph cancellation. Multi-host trace durability, cross-service MCP timeout propagation, human-reviewed retrieval quality, pinned Python 3.12 dependency environment and release gates remain unverified.
