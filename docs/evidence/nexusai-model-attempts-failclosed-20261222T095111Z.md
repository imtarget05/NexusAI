# Model-attempt telemetry storage failure handling

During an internal gateway review, `GET /v1/model-attempts` was found to call its SQLite-backed reader without handling storage errors, unlike `GET /v1/usage`. Before the fix, the focused in-process test raised the injected `sqlite3.OperationalError` and `PermissionError` out of `Handler.do_GET`, so the route had no controlled response on those failures.

The route now catches `sqlite3.Error` and `OSError`, returns HTTP 503 with the generic code `model_attempts_unavailable`, and returns no storage details. The authorization check remains before the storage call.

- `python3.12 -m unittest -v tests.test_nexus_gateway.TenantScopeTests.test_model_attempt_storage_failure_returns_generic_unavailable tests.test_nexus_gateway.TenantScopeTests.test_model_attempt_http_endpoint_is_authenticated_and_tenant_scoped tests.test_nexus_auth_isolation`: passed before Ruff ran; these use mocked failures, synthetic tokens and direct handlers.
- Sanitized full suite: 123/123 passed. Log: [`nexusai-full-unit-py312-20261222T095111Z.log`](nexusai-full-unit-py312-20261222T095111Z.log), SHA-256 `40d8ed888a59ef1c7764de37ff316ef4e48ae817482c8adefe423165ab9153f2`.
- `python3.12 -m py_compile nexusai_gateway.py nexusai_connectors.py nexusai_mcp.py scripts/*.py`, `actionlint .github/workflows/ci.yml`, and `git diff --check` passed.

Ruff reports 29 diagnostics in `nexusai_gateway.py` and 7 in `tests/test_nexus_gateway.py`; none are in the changed code/test regions. This focused fix does not change the still-open `/v1/usage` authorization contract or any production release gate.
