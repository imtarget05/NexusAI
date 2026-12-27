# AI-14 local ClamAV gateway scan, 26 Dec 2026

## Fresh HTTP rerun, 27 Dec 2026

At `2026-12-27T12:38:01Z`, commit `9581aa1` reran
`python3 -m scripts.e2e_clamav_upload` against the healthy loopback
`infrastructure-clamav-1` container. The command exited 0 with
`PASS loopback HTTP upload and live clamd: clean queued, EICAR/outage denied
before persistence`. The running image ID was
`sha256:d2546c46f93c51358ebe0ccc4d2cbd64d6e46d14cc347710ff0a08bcaa2ef233`;
`clamd --version` reported `ClamAV 1.5.5/28222/Sat Dec 26 06:27:06 2026`.
This is a fresh local HTTP result using the checked-in script and the same
synthetic fixtures. It does not resolve multi-host scanner availability or
validate the RAGFlow worker after a scanned upload.

At `2026-12-26T07:02:06Z`, the existing `infrastructure-clamav-1` container was running and healthy on the loopback `127.0.0.1:13310` port. Its image ID was `sha256:d2546c46f93c51358ebe0ccc4d2cbd64d6e46d14cc347710ff0a08bcaa2ef233`, and `clamd --version` reported `ClamAV 1.5.5/28219/Tue Dec 22 06:27:30 2026`. A direct clamd `zPING` returned `PONG`.

Using `nexusai_gateway._scan_document_with_clamd` with scanning required, a synthetic clean policy byte string was accepted and the standard EICAR antivirus test string raised `MalwareDetectedError`. Pointing the same gateway scan function to an unused loopback port raised `MalwareScannerUnavailableError`; the document was not accepted. All three probes ran in the current Python interpreter against the existing local scanner. They did not modify the running scanner or upload to RAGFlow.

This proves the local gateway scanner protocol and fail-closed behavior for those fixtures at that time. It does not prove that every API upload traverses the scanner, that the signature database catches unknown malware, multi-host availability, current image vulnerability remediation, or production readiness. AI-14 and G06 remain partial.

## Upload API integration follow-up, 27 Dec 2026

Ran `python3 -m scripts.e2e_clamav_upload` against the healthy local
`infrastructure-clamav-1` socket at `127.0.0.1:13310` (ClamAV
`1.5.5/28222`; same image ID above). The FastAPI TestClient exercised the
real `/v1/documents` multipart handler with its scanner call; no scanner
method was mocked. A clean synthetic text file returned 202 and was the one
queued SQLite row. The standard EICAR test string returned 422, and a closed
loopback scanner port returned 503; neither added a row. The queue database
was temporary and removed. `python3 -m unittest tests.test_async_jobs
tests.test_nexus_clamd_protocol -q` passed 13 tests; `py_compile` passed.

This proves the ASGI upload path scans before queue persistence for these
fixtures. It did not start the RAGFlow worker or send a real network HTTP
request, and it does not establish scanner availability across hosts or
production malware protection. AI-14 remains partial on those conditions.

## Loopback HTTP follow-up, 27 Dec 2026

The same probe now starts the FastAPI upload app with Uvicorn on a disposable
loopback socket and sends real multipart HTTP requests using `httpx`.
`python3 -m scripts.e2e_clamav_upload` passed: clean upload 202 and one queued
row; EICAR 422 and unavailable scanner 503 without additional rows. The
server and temporary SQLite queue were stopped and removed. The 13 focused
scanner/job tests and `py_compile` passed again. This closes the network HTTP
path check on one host; RAGFlow worker completion, multi-host durability and
production scanner availability remain unproven.

Hosted [run 52105915582](https://github.com/imtarget05/NexusAI/actions/runs/52105915582)
for commit `30cad8c` passed Python, browser and edge D1 jobs. A separate
public URL API smoke on 27 Dec 2026 passed scoped retrieval, citation,
abstention, Workers AI model selection and history. That public edge test is
separate from the private ClamAV upload service.
