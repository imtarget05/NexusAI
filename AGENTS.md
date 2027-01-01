# Codex instructions — NexusAI

NexusAI is the portfolio AI application project extending RAGFlow. This standalone public repo does not include the historical shared `specifications/` workspace. Read this repo's `README.md`, [candidate walkthrough](docs/G12_WALKTHROUGH.md), and relevant `docs/` evidence before implementation. Reconcile any separately supplied original spec with current code and CI before treating its traceability or backlog as current.

## Scope and architecture
- Preserve actual RAGFlow as the parsing, indexing, retrieval, UI, and model platform where supported by the pinned version. Keep `.upstream/ragflow` separate; do not rebuild or rename the upstream.
- Keep NexusAI independently deployable. Use the existing supported local Linux/ARM64 Docker profile and loopback bindings; do not imply native macOS support or production HA.
- Enforce identity, tenant, and document ACL server-side before retrieved text reaches an LLM. MCP tools must be least-privilege; mutations require scoped authorization, approval where specified, replay protection, and audit.
- Use synthetic or licensed documents only. Keep credentials in ignored local env files; never print or commit secrets. Preserve existing workspace changes.

## Required engineering behavior
- Prioritize acceptance gaps in AI-01..AI-13 and applicable G01..G12 gates. Follow the contracts and tests in the shared spec; do not broaden claims beyond the recorded corpus, workload, provider, and environment.
- For RAG changes, cover tenant/ACL denial, citations and abstention, injection, replay, provider faults, and frozen evaluation where relevant. Report model/provider and dataset hashes for measured results.
- Ingestion names are derived from both the request fingerprint and authenticated tenant hash. Retries must query the persisted `document_name` from that tenant's idempotency record; do not rebuild a recovery lookup from request input alone. Keep dataset scope and ACL checks as the retrieval boundary.
- For tools/connectors, distinguish mock-contract evidence from a real external sandbox. Do not claim live CRM compatibility without provider evidence.
- Add or update tests when changing behavior; run narrow relevant checks and record exact commands/results in workspace evidence docs. Keep PARTIAL while traceability conditions remain open.
- Commit locally only when the workspace task calls for it; never publish or deploy paid resources without explicit authorization.

## Interview readiness
Separate original policy, gateway, MCP, and evaluation work from upstream RAGFlow capabilities. Keep source/test paths and limitations available for a candidate-led demo and debugging walkthrough.

## Local AWS API evaluation
If NexusAI code actually calls AWS APIs, inventory operations and run local contract tests using pinned AWS Emulator/evaluation-suite fidelity, synthetic documents, loopback endpoints, dummy credentials, ephemeral state, and telemetry off. If NexusAI has no AWS API calls, record `NOT_APPLICABLE`; do not add an AWS integration for this test. Emulator results are not AWS production, security/IAM, durability, or load evidence. Never use real AWS credentials/endpoints.

## Public CV demo deployment
Follow the [no-cost hosting decision](docs/NO_COST_HOSTING_DECISION.md). Assess RAGFlow/Ollama resource and persistence needs before selecting Render service plans. Keep RAGFlow admin and internal dependencies private; publish only the authenticated NexusAI gateway/demo UI. Describe the public edge demo as a synthetic slice; do not call the full RAGFlow stack live until its deployed RAG flow and tenant-denial checks pass.
