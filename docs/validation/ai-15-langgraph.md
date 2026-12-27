# AI-15 local LangGraph evidence

Use Python 3.12 with requirements.txt and requirements-jobs.txt. Use the AI-14 private SQLite paths and RAGFlow settings. Run the graph service separately with NEXUSAI_TENANT_DATASETS restricted to accounts permitted to use chat. The worker and API must share the same configuration and local files. Restrict the directory to the service user. Requests, results and checkpoints are private.

```sh
python -m uvicorn nexusai_graph:create_app --factory --host 127.0.0.1 --port 6793
python nexusai_graph.py
```

POST /v1/agent-runs accepts a bearer, Idempotency-Key, conversation_id, mode, question and kb_ids. Modes are rag (gateway retrieval and verified answer), data (own upload counts) and read_tool (own upload job status, document_id is the upload job ID). The server assigns a separate thread per run. GET the status URL or append /events with optional Last-Event-ID for a bounded SSE replay. A cursor beyond the latest sequence yields 409. POST /cancel with expected_revision suppresses further result publication. In-flight requests cannot be recalled.

Run python scripts/e2e_graph.py from the repository with the local ignored demo and user fixtures, live RAGFlow and Ollama qwen2.5:1.5b-instruct. Two local runs passed four requests per mode. The first had two cited RAG responses and two abstentions. The second had three cited responses and one abstention. These are routing tests, not answer accuracy scores. The harness starts a separate process to checkpoint after routing and reloads its saved route before resuming. Same-dataset nonowners received 404. The second run also verified cancellation at a checkpoint, stale revision rejection and 403 on status and event reads after ACL enforcement changed. Python unit suite passed 149 tests.

Limits include one worker, caller-selected modes, local data and tool reads, a node-boundary 120-second deadline and finite SSE replay rather than a continuously open connection. The API drill uses ASGI TestClient. External tool integration, checkpoint retention, separate chat scope enforcement, active worker failover and long-lived HTTP stream testing remain open.

## HTTP streaming and retention follow-up

Both processes now require NEXUSAI_CHAT_TOKENS, a JSON list of operator bearer tokens drawn from NEXUSAI_TENANT_DATASETS. An omitted list grants no chat access. Restart both processes after changing these environment grants. Document ACL changes are checked from SQLite on each stream poll. Each connection streams for up to 30 seconds and clients can reconnect with Last-Event-ID. Stop reconnecting after done.

The worker checks once a minute for up to 100 terminal runs older than their original deadline plus NEXUSAI_RUN_RETENTION_SECONDS (default 86400, range 60–2592000). It deletes the checkpoint thread, events and application row. Idempotency keys expire with this deletion. Logical deletion does not erase SQLite free pages or backups.

Run python scripts/e2e_graph_http.py on a POSIX host. Local Uvicorn over a loopback socket returned 403 for a dataset-only account and 404 for another chat user. The drill consumed QUEUED before starting the worker, disconnected, resumed from event 1, saw events 2–4 with one done and verified no further output after cursor 4. Advancing the cleanup clock removed the completed checkpoint, events and status while retaining a queued run. The HTTP drill is now in CI, hosted result pending. The separate 12-route suite passed again with three cited RAG responses and one abstention. Unit tests passed 149/149. Multi-worker coordination, external tools and proxy behavior remain unverified.

## Evidence boundary (2026-12-22)

The prior local E2E outcomes above are notes without raw logs in the repository; this continuation did not rerun the server/RAGFlow/model drills. It did run the current 157-test unit suite with Python 3.15; see [`../evidence/nexusai-python-full-suite-py315-20261222T1203Z.log`](../evidence/nexusai-python-full-suite-py315-20261222T1203Z.log). That environment had LangGraph 0.2.76, while `requirements-jobs.txt` pins 1.3.5. The compatibility path was exercised on 0.2.76; the exact pinned dependency set and AI-15-T live oracle remain unverified. AI-15-T stays IN_PROGRESS.

## Current pinned local worker coordination recheck

Using Python 3.12 with LangGraph 1.3.5, SQLite checkpointer 3.2.0, FastAPI
0.162.2 and Uvicorn 0.41.0, `scripts/e2e_graph_http.py` passed the loopback
HTTP/SSE, replay cursor, owner/ACL and checkpoint cleanup drill. The discovered
Python suite passed 188 tests after adding `tests/test_graph_worker_lock.py`.

Graph `advance` now holds a private POSIX `flock` file for the duration of a
run. In the test, a second spawned process could not execute the queued thread
while the lock was held. A spawned lock holder then exited with code 73;
another process acquired the released OS lock, finished the run and persisted
one terminal `done` event. The worker loop backs off instead of busy-spinning
when a peer owns the lock. This prevents duplicate graph execution by two
local processes sharing the same queue path and permits process-crash recovery
after the OS releases the lock. The test used a synthetic data-mode run, not
RAGFlow retrieval, an external model call or a payment tool. Network file
systems, separate hosts, distributed lease fencing, proxy SSE behavior and
real corpus quality remain unverified. AI-15 remains partial.

An additional forced-crash drill now exits a spawned worker with code 73
immediately after LangGraph's synchronous checkpoint write and before the API
result commit. The parent observes `RUNNING`, no terminal event and a stored
checkpoint result. A new spawned process then acquires the OS lock, resumes
from that checkpoint and persists `SUCCEEDED` with exactly one `done` event.
`python -m unittest tests.test_graph_worker_lock -v` passed both the contention
and checkpoint-crash cases on the pinned Python 3.12 dependency set. This
verifies one synthetic data route on a shared local filesystem; it does not
prove that external model/tool calls are exactly once after a crash.
