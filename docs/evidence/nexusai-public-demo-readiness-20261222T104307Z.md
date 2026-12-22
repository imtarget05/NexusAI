# NexusAI public demo readiness assessment

Checked at: 2026-12-22 10:43 UTC  
Scope: NexusAI repository and read-only local runtime inspection. No cloud account, remote registry, server, container, model, database, or shared service was changed or started.

## Result

**D0 local deployment preparation: NOT READY.** A Render Blueprint or gateway container recipe would be premature because the required service topology, persistence, and public authentication path are not implemented or verified in this repository. No public deployment or live-demo claim is supported.

## Observed repository and runtime

- Tracked container deployment files are limited to `infrastructure/clamav.compose.yml` and `infrastructure/clamav.Dockerfile`. There is no tracked gateway Dockerfile, general application Compose profile, or `render.yaml`.
- The gateway is started with Python and binds to `127.0.0.1:6791` by default. Its default SQLite ledger is `.codex-local/nexusai-evaluations.sqlite3`.
- Runtime dependencies are separately configured: RAGFlow defaults to `http://127.0.0.1:9388`, the OpenAI-compatible model API defaults to `http://127.0.0.1:11434`, and ClamAV defaults to `127.0.0.1:13310`.
- Bionic's `http://127.0.0.1:1234/v1` belongs to the developer's host. A Render service cannot reach that loopback endpoint. `/v1/models` listed Gemma, but model load and actual completion compatibility are unverified.
- A read-only Docker stats snapshot showed the existing NexusAI ClamAV, RAGFlow, Elasticsearch, MySQL, Kvrocks, NATS, MinIO and TEI containers, plus active DataForge containers. No additional container or model inference was started because workspace workloads were active.

## Missing evidence before a Blueprint or public service

1. A deployable gateway image with a production bind/port contract, a tested health/readiness route, and a supported process/secret configuration.
2. A private, persistent deployment design for RAGFlow and its backing services; the current laptop loopback dependencies cannot serve as remote Render dependencies.
3. A durable and backed-up ledger plan. The default local SQLite path is not evidence of durable hosted storage or multi-replica behavior.
4. A reviewed public identity/authentication flow. Current tenant access is configured through bearer-token-to-dataset environment mappings; no deployed identity provider or browser login flow is evidenced.
5. A synthetic seed/reset procedure and deployed primary-flow plus tenant-denial browser E2E.
6. A reviewed service/region/plan, current cost and persistence assessment, owned hostname decision, secret-store configuration, and rollback evidence.

These gaps prevent accurate mapping of all dependencies to Render service types and mean the D0 instruction to add a Blueprint is not yet satisfied. No Render service or paid resource was created. Existing local UI tests and the model catalog check do not substitute for a deployed browser flow.

## Next actionable work

Keep the project local until an independent deployment target and its service topology are selected and sized. Before changing product code for deployment, specify the gateway image and health route, decide how RAGFlow/model/scanner dependencies are hosted privately, and define durable ledger behavior. Then test the complete synthetic flow and negative access cases in an isolated environment before any public exposure.
