# NexusAI AI-17/AI-18 local verification

Ran `python3 -m unittest discover -s tests -v` on Python 3.15.3. Result: 162 tests passed in 2.373 seconds. Full output: [`nexusai-python-full-suite-py315-20261222T-final.log`](nexusai-python-full-suite-py315-20261222T-final.log), SHA-256 `9824a0010e72cb2188f8939c8625d8fead91f3c4ec22c22031d97683c04676c6`.

Ran targeted `python3 -m unittest tests.test_intent -v`: 3 tests passed. Ran `python3 -m py_compile` on the changed gateway, graph, policy, intent, telemetry, scripts and test modules; `actionlint .github/workflows/ci.yml`; and `git diff --check`: all passed.

The test suite uses synthetic fixtures, local temporary SQLite and mocks. It does not call model inference, RAGFlow, a database service, or network services. Python environment has LangGraph 0.2.76 and langgraph-checkpoint-sqlite 2.0.11, which differ from the repo's jobs pins 1.3.5 and 3.2.0. ResourceWarnings about unclosed SQLite connections were emitted during tests; they did not fail the suite and remain a cleanup issue.

This is unit and static evidence only. It does not close release gates or establish real inference quality, model cost, independent review or production behavior.
