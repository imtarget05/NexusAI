# NexusAI isolated SQLite restore rehearsal

Status: **PARTIAL**. This rehearsal verifies the local gateway SQLite backup path against an isolated synthetic database. It is not a full-stack restore or production RTO/RPO measurement.

## Latest self-contained fixture run

- Fresh rerun at 2026-12-21 16:59 UTC: [`evidence/nexusai-restore-self-contained-20261221T170000Z.json`](evidence/nexusai-restore-self-contained-20261221T170000Z.json), SHA-256 `cb183fca4f91fb45ed5d34eb531ef107cbc7221103b927d2906628e3ec489da6`. Result PASS; synthetic evaluation, usage and ACL rows restored, tenant isolation and ACL denial passed, source fingerprint remained equal, SQLite integrity checks passed, and the temporary source was removed. Snapshot 1.0 ms, restore/verify 7.3 ms, total 12.4 ms. No network, model, persistent DB or shared service was called. `python3.12 -m unittest -v tests.test_nexus_restore` passed 7/7.

- Latest populated-source run: [`evidence/nexusai-restore-populated-source-20261221T160817Z.json`](evidence/nexusai-restore-populated-source-20261221T160817Z.json), SHA-256 `b4f0009c3e2c7f52a40dd36a2f48ec91562e9ee06713965c1392513f84598568`. Result PASS with one synthetic evaluation, one model-usage row and one ACL/audit fixture present before backup. Source matches staged by logical fingerprint; restored matches staged; all three SQLite integrity checks pass. Tenant read succeeds, another tenant is hidden, ACL allow/deny checks pass, the source fingerprint is unchanged, and the temporary source is removed. Snapshot 1.2 ms, restore/verify 8.3 ms, total 13.9 ms. No network, model, shared service or persistent DB was used.

## Current fixture rerun (2026-12-21 18:34 UTC)

`python3.12 scripts/e2e_nexus_restore_fixture.py` passed against a fresh synthetic temporary SQLite source. Backup and restored logical fingerprints matched; SQLite integrity checks passed for source/staged/backup/restored files; tenant evaluation and usage were visible to the owner; another tenant was hidden; ACL-authorized and ungranted principals behaved as expected; the unchanged source and temporary-source cleanup were verified. The fixture includes one row each in evaluations, usage, and ACL/audit tables; other schema tables are empty. Evidence: [`evidence/nexusai-restore-self-contained-20261221T1834Z.json`](evidence/nexusai-restore-self-contained-20261221T1834Z.json). This is only a small isolated SQLite fixture; it does not verify recovery of populated production data, RAGFlow indexes/files, ClamAV, or the full stack, and its timing is not a production RTO/RPO measurement. No network, model, persistent database, or shared service was called.

## Breaker-state fixture rerun (2026-12-22 04:38 UTC)

The isolated restore fixture now seeds one synthetic open model-circuit-breaker row with a future expiry and verifies the restored copy through the gateway's `_model_circuit_open` helper. `python3.12 -m unittest -v tests.test_nexus_restore` passes 7/7; log [`evidence/nexusai-restore-tests-py312-20261222T043916Z.log`](evidence/nexusai-restore-tests-py312-20261222T043916Z.log), SHA-256 `1edd30879cc96487af36be94da6c34fb2c1c8161279efdf5a424bc042210eadf`; `py_compile` and `git diff --check` pass. Fresh `python3.12 scripts/e2e_nexus_restore_fixture.py` result is PASS: the breaker row is present and open after restore, logical fingerprints match, SQLite integrity and tenant/ACL checks pass, source remains unchanged, and the temporary source is removed. Artifact: [`evidence/nexusai-restore-breaker-fixture-20261222T043806Z.json`](evidence/nexusai-restore-breaker-fixture-20261222T043806Z.json), SHA-256 `45071ea0ffac57ceeee7efae2f47c6becf0a6c18e319409253384cd852d2abae`. This proves only local SQLite fixture preservation; it does not establish multi-host breaker durability, scanner availability, full-stack restore, or production RTO/RPO. No live DB, model, network, or shared service was used.

## Repeated isolated fixture timing

Ten sequential runs of `python3.12 scripts/e2e_nexus_restore_fixture.py` each created a fresh temporary SQLite source, restored and verified the synthetic evaluation/usage/ACL rows, passed SQLite integrity and source-preservation checks, and removed the temporary source. Total fixture times: min 11.3 ms, nearest-rank p50 12.1 ms, nearest-rank p95 12.7 ms, max 12.7 ms. Evidence: [`evidence/nexusai-restore-fixture-10runs-20261221T172306Z.json`](evidence/nexusai-restore-fixture-10runs-20261221T172306Z.json), SHA-256 `389e670e61ba0b50ac7710bce15e00e5111f0740901a678ff062332853a32f0e`. This measures only the small synthetic SQLite fixture. Acceptance NFR-13 asks for observed recovery time/data loss but does not set a numeric RTO/RPO target; these timings do not prove production RTO/RPO or full-stack recovery.

- Command: `python3 scripts/e2e_nexus_restore_fixture.py`
- Raw evidence: [`evidence/nexusai-restore-self-contained-20261221T150246Z.json`](evidence/nexusai-restore-self-contained-20261221T150246Z.json)
- SHA-256: `0f610766df351e3779778e015ad2b255bb800c8a361c30ed1c9af01ee17e5bb1`
- The wrapper initializes a synthetic gateway schema inside a `TemporaryDirectory` and passes that explicit path to the restore child. No network, model, shared service, or persistent database was used.
- Result: PASS. SQLite integrity checks passed; restored table counts matched the staged snapshot; tenant evaluation and model usage were readable; cross-tenant evaluation stayed hidden; synthetic ACL allow/deny checks passed; the source logical fingerprint was unchanged; the temp source was removed.
- Measured local times: snapshot 2.4 ms, restore plus verification 5.0 ms, total 11.7 ms. These are fixture timings only.
- `scripts/e2e_nexus_restore.py` now requires an explicit `--source-db` path; missing and nonexistent paths fail before any database read. Focused restore tests cover both refusals.
- Focused restore tests: `python3 -m unittest -v tests.test_nexus_restore` — 7/7 pass, including populated-source restore, explicit-source unchanged verification, missing/nonexistent source refusal, fingerprint mutation detection and quoted schema identifiers. Current isolated allowlist is 66/66 under Python 3.12.13 (the CI interpreter); evidence is recorded in `evidence/nexusai-isolated-regression-py312-20261221T161624Z.log`.

## Limits and remaining evidence

The latest source is populated only with synthetic records in a temporary SQLite file. This strengthens the local ledger path test but does not verify a populated live ledger, RAGFlow files or indexes, ClamAV state, or complete-stack recovery. No approved RTO/RPO target was evaluated; multi-host durability and disaster recovery remain unverified. G03/G11 therefore remain open.

## Async upload queue restore, 27 Dec 2026

The separate [`scripts/e2e_async_queue_restore.py`](../scripts/e2e_async_queue_restore.py)
rehearsal passed against a synthetic queued upload with an active lease. It
restored queued bytes and lease state, enforced 0600 file permissions,
returned 404 to another tenant, and allowed a new process to reclaim after
lease expiry while rejecting the old lease. Snapshot time was 0.7 ms in the
local run; this is a small fixture measurement, not application recovery
time. The gateway ledger and RAGFlow state were not part of the same snapshot.
G03/G11 remain partial.
