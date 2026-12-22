# NexusAI browser timeout and retry fixture E2E

Observed at 2026-12-22 13:05:54 UTC.

Command: `NODE_PATH=/home/developer/.npm/_npx/e41f203b7505f1fb/node_modules python3 -m scripts.e2e_chat_timeout`

Result: exit 0 using the installed Google Chrome app and Playwright already present in the local npm cache. The E2E started temporary loopback gateway and retrieval fixture servers with a temporary SQLite file. Chrome observed:

- First synthetic request: retrieval stalled past a 500 ms request budget, returned HTTP 504 with trace ID, displayed `REQUEST TIMED OUT`, showed no citations, and enabled retry.
- Second request: fixture returned empty retrieval, gateway returned HTTP 200 abstention, no citations, and the UI remained available.

No dependency was installed; no RAGFlow, model, external network, shared database, or long-running service was called or started. The isolated fixture and in-process SQLite file were cleaned by the test context managers.

This is a real browser E2E for the gateway timeout/retry behavior against synthetic fixtures. It is not a browser E2E of authenticated, citation-grounded RAG against RAGFlow and an inference provider, and it does not establish independent deployment or close G02/G11.
