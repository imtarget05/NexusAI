# AI-14 local durable ingestion

Use a private Python environment with requirements.txt and requirements-jobs.txt. Set NEXUSAI_TENANT_DATASETS to a JSON object mapping operator bearer tokens to authorized dataset ID lists, and NEXUSAI_RAGFLOW_TOKEN to the upstream API credential. Use only dedicated upload operators. Keep the queue and gateway SQLite files on the same private persistent host for both processes. The default endpoints are local RAGFlow 9388 and clamd 13310. Start separately from the repo root.

```sh
python3 -m uvicorn nexusai_jobs:create_app --factory --host 127.0.0.1 --port 6792
python3 nexusai_jobs.py
```

POST /v1/documents accepts multipart dataset_id and file with Authorization bearer and Idempotency-Key headers. Poll GET /v1/documents/{job_id} or paginate GET /v1/documents?limit=25 with the returned next_cursor. The persistent job ID is separate from the upstream document ID. The worker checks current dataset authorization before scanning through the existing gateway and submitting to RAGFlow. Only jobs with real chunks may become ready. Leases expire after 180 seconds by default. Completion updates require the current lease. Terminal jobs clear queued file bytes. This is not secure erasure. Restrict filesystem access and use a request size limit at the edge.

## Local verification

Run `python3 -m unittest discover -s tests` and `python3 scripts/e2e_async_jobs.py` with RAGFlow, clamd and the existing ignored local test credential. The latter creates and deletes a private synthetic dataset. The first run exposed a missing suffix variable in duplicate matching after extracting shared validation. After correction 147 tests passed and the live drill exited 0.

FastAPI TestClient verified 202, same-key replay, 409 changed payload, 422 unsupported type, 403 foreign dataset, 404 foreign job, empty foreign listing and cursor pagination. A process exited with code 73 immediately after claiming a job with a two-second test lease. A fresh worker recovered two jobs, both reached ready with the same upstream document ID and null queued bytes. Another fresh API process read the persisted ready states.

Scope is single-host SQLite and a synthetic text upload. The API used ASGI in-process transport. No reverse proxy, multi-host durability, credential rotation, simultaneous worker crash during external upload or production load was proven. Parsing that never finishes still needs a deadline and operational alerting.

## Post-upload failure and timeout verification

The extended scripts/e2e_async_jobs.py exits a second child with code 74 immediately after the real RAGFlow upload returns and before saving the upstream ID. The drill advances lease expiry by modifying timestamps only in temporary test databases. A new worker recovered both jobs and a separate upstream list query confirmed one document. This exercises process loss after acceptance, not a network fault during transmission.

NEXUSAI_JOB_TIMEOUT_SECONDS defaults to 1800 seconds from enqueue. Old records acquire a deadline at first claim. Expiry is checked by active workers and again before persistence. It cannot cancel in-flight external work. A terminal failure stores a code, clears queued bytes and emits a warning containing only the opaque job ID and reason. No external notification service was tested.

A fresh Python 3.12.13 environment with pip and both requirements files passed 149 unit tests, including an expired lease and late ready result. The live drill also passed. Uvicorn 0.41.0 resolves the original MCP dependency conflict. Starlette warned that its httpx TestClient integration is deprecated. CI dependency inputs now include requirements-jobs.txt. Hosted execution remains unverified.

## Evidence boundary (2026-12-22)

The prior 149-test and live-drill results are recorded above, but their raw run logs are not present in this repository. This continuation independently ran the two SQLite worker deadline tests with temporary FastAPI/Starlette import shims; see [`../evidence/nexusai-async-worker-logic-shim-20261222T1153Z.md`](../evidence/nexusai-async-worker-logic-shim-20261222T1153Z.md). This does not validate the ASGI routes or a real worker/RAGFlow restart. AI-14-T remains IN_PROGRESS.

## Independent-process SQLite lease test, 26 Dec 2026

`python3 -m unittest tests.test_async_jobs tests.test_async_jobs_process tests.test_nexus_auth_isolation -q` passed 14 tests. The new `test_async_jobs_process.py` uses two fresh spawned processes against one temporary SQLite queue. With one synthetic job, exactly one process obtained a lease. After the test advanced that lease's availability, a third fresh process recovered the same job with a new lease. An update guarded by the stale lease affected zero rows, leaving the recovered lease and `running` state intact. `python3 -m compileall -q nexusai_jobs.py tests/test_async_jobs_process.py` passed.

This is a same-host process race and lease-fencing check with no RAGFlow or ClamAV call. It does not prove durability across hosts, shared-filesystem semantics, upstream upload idempotency after a network fault, or production availability. AI-14 remains partial. Hosted CI on this change is pending.

Hosted [NexusAI CI run 51916448836](https://github.com/imtarget05/NexusAI/actions/runs/51916448836) for commit `697848f` completed successfully, including the new independent-process lease test in the discovered Python suite. This confirms the test on a fresh GitHub runner; it does not change the same-host scope of the evidence.

## Local queue file permissions, 26 Dec 2026

The upload worker now passes `NEXUSAI_CLAMD_HOST` into the gateway scanner configuration, matching the chat gateway setting. A focused configuration test and the full 185-test Python suite passed locally on 2026-12-26. This permits an explicitly configured private scanner endpoint; it does not turn the SQLite queue into a multi-host store or prove scanner availability over a private network.

## Scan before queue persistence, 27 Dec 2026

The async upload API now calls required clamd INSTREAM scanning before it
persists document bytes in its SQLite job queue. The worker retains its scan
before the RAGFlow upload. The API maps a detected signature to 422 and an
unavailable scanner to 503; neither rejection creates a queue file. A focused
FastAPI TestClient regression passed these two denial cases and the clean
enqueue case. A separate probe against the running local ClamAV container
returned 422 for the standard EICAR fixture with no queue file, then 202 for
a clean synthetic text file. The full local Python suite passed **186/186**.

This proves the API pre-persistence boundary in one process with a local
scanner. It does not prove multi-host queue durability, scanner redundancy,
malware detection beyond the test signature or a full RAGFlow upload from
this probe. AI-14 remains partial.

## Leased queue restore, 27 Dec 2026

`python3 scripts/e2e_async_queue_restore.py` now exercises a synthetic
upload queue with a running one-second lease. It takes a SQLite online backup,
sets the restored file to mode 0600 as required by `nexusai_jobs.connect`,
checks integrity and exact logical fingerprint, and verifies owner visibility
and cross-tenant 404 through a fresh FastAPI app. After lease expiry, a fresh
Python process reclaims the same job with a new lease; a stale-lease update
affects zero rows, the queued bytes remain available, and the original queue
is unchanged. The first attempt revealed that the restored file's default
mode was rejected; setting 0600 made the rehearsal pass. The local focused
async tests passed **8/8**. No RAGFlow, model or network service was called.

This verifies recovery of the SQLite job file on one host. It does not prove
recovery of the separate gateway ledger, RAGFlow document/index state,
multi-host queue semantics, host/volume loss, service failover or RTO/RPO.

The job store now rejects an existing SQLite file with any group/other mode
bits and rejects a configured symlink before touching the path. Newly created
files request mode 0600. This protects queued document bytes against common
accidental local file exposure; it does not provide encryption at rest or
multi-host durability. The focused async-job tests passed 5/5 and the full
local unit suite passed 184/184 with loopback sockets enabled. Hosted CI on
this change passed in [run 51941658913](https://github.com/imtarget05/NexusAI/actions/runs/51941658913)
at `fe437da`: 184/184 discovered Python tests, 79/79 isolated release/security
regressions, the browser job, and a Python dependency audit with no known
vulnerabilities. This verifies the queue guard on a fresh runner, but does not
establish multi-host durability or clear the separate ClamAV image findings.
