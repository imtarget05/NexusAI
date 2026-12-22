# NexusAI browser E2E prerequisite check

A newly present untracked `scripts/e2e_nexus_browser.py` was inspected without running. `python3 -m py_compile scripts/e2e_nexus_browser.py` passed. Script SHA-256: `405148d4a5f675b68d9e52a38da4cba83eb6d3716e83fbaf88ff1cd32072d2a7`.

The script starts a loopback gateway and sends requests to local RAGFlow and Ollama using credentials from ignored `.codex-local` files. It requires Node Playwright and Chrome. `node -e "require.resolve('playwright')"` reported `playwright-not-resolvable`; no browser E2E was run. Installing Playwright is disallowed by the current no-install constraint, and starting the server/calling shared model services is disallowed by the test-isolation constraint. The script remains untracked and unmodified. G02 browser E2E is not passed.
