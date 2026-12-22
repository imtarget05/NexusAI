# Approval status storage failure handling

The internal review after the model-attempt fix found that `GET /v1/approvals/{id}` also read SQLite without handling storage errors. Before the fix, in-process fault injection showed both `sqlite3.OperationalError` and `PermissionError` escaping `Handler.do_GET`.

The route now catches `sqlite3.Error` and `OSError` and returns HTTP 503 with generic `approval_unavailable`. Existing authentication and dataset scope checks remain before the storage call.

- Red test: `python3.12 -m unittest -v tests.test_nexus_gateway.TenantScopeTests.test_approval_read_storage_failure_returns_generic_unavailable` failed before the handler fix for both injected failures.
- Focused green tests: both approval and model-attempt storage-failure regressions plus `tests.test_nexus_auth_isolation` passed, 13 tests total. All storage failures were mocks; handlers were called in process.
- Sanitized full suite: 124/124 passed. Log: [`nexusai-full-unit-py312-20261222T095309Z.log`](nexusai-full-unit-py312-20261222T095309Z.log), SHA-256 `7d0036725cf6628388b7e9fdbada49e5a035642a722ca63d9f15145b28ca7c12`.
- `python3.12 -m py_compile nexusai_gateway.py nexusai_connectors.py nexusai_mcp.py scripts/*.py`, `actionlint .github/workflows/ci.yml`, and `git diff --check` passed.

This local fail-closed behavior does not verify real storage outage recovery or production availability, and it does not close the remaining release gates.
