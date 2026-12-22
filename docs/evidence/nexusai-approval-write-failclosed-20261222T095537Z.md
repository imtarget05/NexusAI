# Approval create/decision/execute storage failure handling

The internal review found the three approval write routes used SQLite without catching database/filesystem exceptions. Fault-injection tests reproduced escaping `sqlite3.OperationalError` and `PermissionError` from approval creation, reviewer decision, and execution before the route changes.

All three routes now catch `sqlite3.Error` and `OSError`, returning HTTP 503 with generic `approval_storage_unavailable`. Input validation, reviewer authorization, tenant scope and revision checks remain in their existing order. The execution path is the local sandbox record only and still reports that no external provider is called.

- Focused tests: `python3.12 -m unittest -v tests.test_nexus_gateway.TenantScopeTests.test_approval_write_storage_failures_return_generic_unavailable tests.test_nexus_gateway.TenantScopeTests.test_approval_reviewer_gate_and_execution_are_durable_and_one_time tests.test_nexus_auth_isolation`: 13/13 passed. The storage faults are mocks and handlers run in process.
- Sanitized full suite: 125/125 passed. Log: [`nexusai-full-unit-py312-20261222T095537Z.log`](nexusai-full-unit-py312-20261222T095537Z.log), SHA-256 `2d9efbe921e1ad881a779487500017f159fc99c6215b2421ce816433af945ffd`.
- `python3.12 -m py_compile nexusai_gateway.py nexusai_connectors.py nexusai_mcp.py scripts/*.py`, `actionlint .github/workflows/ci.yml`, and `git diff --check` passed.

These tests verify generic local failure handling, not real database recovery, external execution or production availability. Release gates remain open.
