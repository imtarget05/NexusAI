# NexusAI Engineering Handoff

- Repository: https://github.com/imtarget05/NexusAI
- Base SHA: `8d1acd1044618ddd54c97e72f21013f794beea80`
- Branch: `copilot/tenant-isolated-document-names`
- Commits:
  - `a026d3ac017103dc4c0c0ed0dd41b834b45b6246` — RED regression test.
  - `d9045317ffc92f926ee86e436892a140005dfe1f` — GREEN tenant-scoped upload naming fix.
- Current files changed: `nexusai_gateway.py`, `tests/test_nexus_gateway.py`, `README.md`, `AGENTS.md`, `docs/CASE_STUDY.md`, `docs/INTERVIEW.md`, `docs/HANDOFF.md`.
- Open PRs/issues at start: none for NexusAI.
- Remote checkpoint: topic branch `copilot/tenant-isolated-document-names`
  was pushed at `f1f88aa92597e3a1bf5b0eda2ccb81de6dcee0af` and verified by
  `git ls-remote` at that exact SHA. No pull request was created or merged.
- Working tree: documentation is included in this handoff commit.

## Commands and results

| Command | Result |
|---|---|
| `python3 -m unittest discover -s tests -v` on base | PASS, 189 tests |
| `python3 -m unittest discover -s tests -p 'test_nexus_gateway.py' -v` after adding regression, before source fix | Expected RED, 63 tests, 1 failure (both tenant IDs were `doc-1`) |
| Same focused command after source fix | PASS, 63 tests |
| `python3 -m unittest discover -s tests -v` after source fix | PASS, 190 tests |

All tests use local/synthetic behavior. Live RAGFlow, model quality, latency, and cloud hosting were not tested.

### Product slice smoke

At exact source HEAD `267d7370542548cd01cf28e68ec304e355be33e7`, the real
`ThreadingHTTPServer` and static UI routes were exercised with synthetic
retrieval/model responses:

- `/` and both static UI assets returned 200.
- tenant A with `dataset-a` returned 200 with a grounded citation and synthetic
  answer.
- tenant A requesting `dataset-b` returned 403
  `dataset_scope_denied`.
- `python3 -m unittest tests.test_nexus_api_ui_smoke -v` passed 1 test.
- Raw source/test/dependency output is
  [here](evidence/session2-nexus-api-ui-smoke-267d737.txt).

The host dependency audit is not clean: `python3 -m pip check` reported
conflicting globally installed OpenTelemetry, virtualenv/packaging, LangChain,
LangSmith, and NumPy packages. NexusAI's repository manifest only declares
`mcp==1.30.0`; the smoke itself uses standard-library HTTP and local mocks.
These global conflicts are not evidence that the repository's declared MCP
dependency is broken, and they should be resolved by a repo-local isolated
environment before release.

### Session 2 revalidation

On 2027-01-01, reran `python3 -m unittest discover -s tests -v` on the existing feature branch and HEAD `24fb1e51068fa5155230f927c83612b6fde026db`. Raw result: `Ran 190 tests in 90.322s` / `OK`. No source changes were needed for this revalidation.

At exact checkout HEAD `369626ffb510a30db909bcdaa05c4a12d5c8c21c`, re-ran the same command from the repository root on Python 3.15.3: `Ran 190 tests in 17.086s` / `OK` (exit 0). Raw output, including the HEAD, is [here](evidence/session2-full-suite-04856691.txt). The code is the same as source HEAD `04856691bee0537667e5e99c0854cdd111e7ba28`; the intervening commit records QA evidence. This remains local/mock coverage, not live RAGFlow or model-quality evidence.

### Current exact-HEAD synthetic smoke recovery

At HEAD `d397a9079277acf00f90954390ebd31b52c0d7e5`, reran only
`python3 -m unittest -v tests.test_nexus_api_ui_smoke`: 1 test passed in
0.593s. The in-process HTTP server and static UI assets exercised synthetic
allowed dataset-a retrieval/generation and denied tenant-A access to
dataset-b. The sanitized local output is
[here](evidence/session2-nexus-api-ui-smoke-d397a90.txt). The private raw
output remains outside the repository at
`/tmp/nexus-s2-api-ui-smoke-20270102.log`.

This evidence does not establish live RAGFlow/model accuracy, hosted
availability, latency, or production isolation. The repository's historical
`docs/evidence/local-link-inventory-20261227.json` still records 123 missing
relative evidence links; it is not evidence that current synthetic gates
failed. Missing historical artifacts must be restored or explicitly retired
before release rather than represented as present.

## Scope and next action

The fix makes new upstream document names tenant-specific and retries query the persisted name from the tenant's existing idempotency record. Dataset authorization and ACL still govern retrieval. No dependency, model, or dataset changed; the repository README records RAGFlow v1.1.0 as Apache-2.0. There is no tracked root `LICENSE` in the checked-out base.

Next: run the existing upload/restart regression against the pinned loopback RAGFlow environment, including process termination after upstream upload and before ledger completion. Use only synthetic fixtures, do not expose service ports, and do not claim production durability.

## Portfolio note

**Crash-safe tenant-scoped RAG ingestion:** add tenant identity to deterministic upstream document identity without breaking same-tenant idempotent replay. AI-assisted implementation and documentation; evidence is a 190-test local suite plus one explicit synthetic regression, not live deployment proof.
