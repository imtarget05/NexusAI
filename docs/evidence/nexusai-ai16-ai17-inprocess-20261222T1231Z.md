# NexusAI AI-16/AI-17 in-process regression run

Ran `python3 -m unittest discover -s tests -v` on Python 3.15.3: **170 tests passed** in 2.859 seconds. Full output: [`nexusai-full-unit-ai16-17-20261222T1231Z.log`](nexusai-full-unit-ai16-17-20261222T1231Z.log), SHA-256 `c89f8c0b77ab49394e0ccdf736cbb3d7cb0ac5328b0d499bffe566d5ec67198a`.

The new AI-16 tests use fixture strings and mocked model completions; the AI-17 tests use temporary SQLite. The cross-tenant request is denied in-process before a graph run is persisted. No real model inference, RAGFlow, external network, or shared DB/service was used. `py_compile` on the policy and both test modules and `git diff --check` passed.

The tests do not close the human-review/inference quality acceptance for AI-16 or full tool/RAG/approval tracing and HTTP cancellation acceptance for AI-17.
