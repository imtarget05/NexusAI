# NexusAI source misconfiguration and secret scan

Observed 2026-12-22 19:14 UTC. Command:

```sh
trivy fs --skip-version-check --skip-db-update --skip-java-db-update --skip-check-update --offline-scan --scanners misconfig,secret --format json --output docs/evidence/nexusai-trivy-source-offline-20261222T1214Z.json .
```

Trivy 0.74.0 scanned the current NexusAI source with locally cached checks and no database/check update. Result: zero secrets and one HIGH Dockerfile misconfiguration, DS-0002, in `infrastructure/clamav.Dockerfile`: no `USER` instruction. JSON SHA-256: `8a74b9b9a06d399ca63e7eab6d8df11088268ac18f6347bc58a47a481c3680c2`.

Read-only inspection of the existing `infrastructure-clamav-1` container showed PID 1 (`/init`) at UID 0 and the `clamd` process at UID 1000. Adding a Dockerfile `USER` without understanding the inherited init's privilege and file-permission requirements could break startup. No image edit, build, restart, or scan-service mutation was made. The finding remains open pending upstream entrypoint review and a disposable image validation. This source scan does not replace the newer cached vulnerability image scan or an independent security review.
