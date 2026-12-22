# AI-01 `GET /v1/me` contract blocker

Status: **OPEN — contract insufficient for a safe implementation**.

## Evidence

- Workspace spec `../specifications/Enterprise_Portfolio_Spec/04_API_CONTRACTS.md` lists `GET /v1/me`, scope `authenticated`, and response `scoped identity, roles`; it does not define response fields, stable principal ID, tenant ID, role vocabulary, or how those values are derived from the authenticated principal.
- Workspace spec `../specifications/Enterprise_Portfolio_Spec/03_USE_CASES.md` requires two-tenant login, invalid-token denial, cross-tenant denial, and a server-resolved identity/scope. It does not define an upstream identity/session validation adapter or the principal claims returned by it.
- The current gateway config in `nexusai_gateway.py` maps opaque bearer tokens to dataset IDs (`tenant_tokens`), reviewer datasets (`reviewer_tokens`), and an ACL-admin marker (`acl_admin_tokens`). These maps do not provide stable user identity or tenant identity. There is no `GET /v1/me` handler; unsupported paths return 404.
- Workspace spec `../specifications/Enterprise_Portfolio_Spec/10_TRACEABILITY.md` marks AI-01 DONE based on missing-bearer denial on chat/MCP and tenant scope tests. Those checks do not exercise the listed `/v1/me` route.

## Why implementation is blocked

Returning a token hash, dataset IDs, or inferred role names as identity would invent a public response contract and could expose authorization configuration. Adding identity claims, session creation, or token issuance would invent an authentication mechanism. None is authorized by the current API contract.

## Evidence required to unblock

The identity/API owner must define the stable principal and tenant fields, role names and source, scope representation, and the existing authentication adapter's validation/expiry/revocation behavior. Then implement `/v1/me` from that verified principal and add in-process tests for missing/invalid auth, tenant scope, and role scope. Until then, keep AI-01 `/v1/me` unverified; this note does not change shared traceability.
