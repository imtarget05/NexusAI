# AI-13 — CRM sandbox requirement

## Status
Open / documented limitation.

## Summary
NexusAI exposes a read-only MCP tool `lookup_crm_customer(customer_id)` that reads a customer profile from a **configured versioned CRM sandbox**. Verification of the real CRM contract requires live CRM sandbox credentials (`NEXUSAI_CRM_URL`, `NEXUSAI_CRM_TOKEN`, `NEXUSAI_CRM_DATASET_SCOPES`). **Without a real CRM sandbox credential, the real CRM contract cannot be verified.**

## Code evidence

### `nexusai_mcp.py` — CRM tool setup (nexusai_mcp.py:25, 61-67)
Imports `CRMAdapter` from `nexusai_connectors` and constructs it from config:
- `crm_url` → `NEXUSAI_CRM_URL` (default `''`)
- `bearer_token` → `NEXUSAI_CRM_TOKEN` (default `''`)
- `crm_api_version` → `NEXUSAI_CRM_API_VERSION` (default `2025-01`)
- `crm_dataset_scopes` → `NEXUSAI_CRM_DATASET_SCOPES` (required mapping of dataset IDs to CRM scope IDs; exits if invalid)

### `nexusai_mcp.py` — `lookup_crm_customer` (nexusai_mcp.py:109)
- Read-only customer profile lookup; **no mutations**.
- Requires dataset scopes to be configured for the given dataset IDs, otherwise raises `crm_scope_not_configured` (403).
- Delegates to `crm.lookup_customer(customer_id, token_hash, crm_scopes)`.

### `nexusai_connectors.py` — `CRMAdapter`
Implements the CRM read path with circuit-breaker semantics (failure threshold / cooldown) and audit recording via `record_connector_audit`.

### `scripts/e2e_nexus_connector.py`
Exercises the official MCP transport against a **local read-only CRM stub** (`CRMStub`), not a real CRM. Validates success, 401 unauthorized, `crm_contract_mismatch` (502), `crm_scope_not_configured` (403), GET-only methods, scoped tenant headers, and audit outcomes. This is a synthetic local contract stub, not a real CRM sandbox.

## Honest limitation
- The `lookup_crm_customer` tool is implemented and unit-tested against a local stub.
- A **real CRM sandbox credential** (`NEXUSAI_CRM_URL` + `NEXUSAI_CRM_TOKEN` + dataset scope mapping) is required to verify the live contract, auth, scoping, and audit behavior against a real provider.
- Until such credentials are provisioned, AI-13 remains **PARTIAL**: the adapter and MCP tool exist, but real CRM sandbox verification is outstanding.
