# AI-11 `GET /v1/usage` authorization contract discrepancy

Status: **OPEN — API authorization contract conflicts with the implemented tenant scope**.

## Evidence

- `../specifications/Enterprise_Portfolio_Spec/04_API_CONTRACTS.md` lists `GET /v1/usage` with scope `admin:usage`.
- `../specifications/Enterprise_Portfolio_Spec/03_USE_CASES.md` describes the implemented endpoint as tenant-scoped and records tenant-scoping tests as partial evidence.
- `README.md` also describes tenant-scoped provider-reported usage.
- `nexusai_gateway.py` authorizes `GET /v1/usage` using `tenant_tokens` and aggregates rows for the presented token. There is no `admin:usage` token map or principal/role claim to evaluate.
- `tests/test_nexus_gateway.py::test_usage_http_endpoint_is_authenticated_and_tenant_scoped` verifies invalid-token denial and tenant isolation; it does not verify admin authorization.

## Why this remains open

The current route prevents one configured tenant token from reading another tenant's usage. It does not satisfy the route-table's explicit `admin:usage` scope. Treating tenant membership as admin permission would silently broaden the documented scope; mapping the ACL-admin token to usage admin would conflate separate privileges. Adding a new token map or identity role would define authorization behavior without an agreed source of truth.

## Evidence needed to resolve

The API owner must choose and document whether usage is tenant-self-service or admin-only. If admin-only, define how the existing authenticated principal receives and loses `admin:usage`, and whether the response is tenant-filtered or cross-tenant. Then update the route and add in-process tests for missing/invalid auth, tenant isolation, and insufficient/sufficient scope. This note does not alter shared traceability or claim AI-11 complete.

## Current safe regression evidence

`python3.12 scripts/run_nexus_isolated_regressions.py` passed 66/66 on the current worktree. Its documented allowlist uses in-process handlers, synthetic tokens, mocks, and temporary SQLite; no external service is contacted. The result verifies the current tenant-scoped behavior only, not the unresolved `admin:usage` contract.
