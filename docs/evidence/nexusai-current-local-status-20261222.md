# NexusAI current local status — 2026-12-22

This note records current repository-local evidence and its limits. It does not close any release gate.

## Security and supply chain (G06)

- The fresh dependency audit in [`nexusai-security-release-20261222T092533Z.md`](nexusai-security-release-20261222T092533Z.md) reports no known vulnerabilities for the resolved 29-package Python set. Its resolver snapshot builds a CycloneDX SBOM with 29 components, 49 dependency edges, and license metadata for all 29 components. This is package metadata, not legal review.
- The same report records a fresh local Trivy scan of the existing ClamAV image: 1 critical and 71 high findings; none of the 72 has a fixed version in that database. No image was rebuilt and the scanner service was not restarted. G06 remains PARTIAL pending remediation or an approved disposition and an independent security review.
- Local source/workflow changes have passing unit, syntax, workflow-lint, and diff checks described below. Those checks do not substitute for security review or hosted CI.

## Gateway fault hardening

`nexusai_gateway.py` now distinguishes an actual dataset-scope denial from `PermissionError` raised by filesystem/storage operations during document ingestion. Agent-run and evaluation handlers map `OSError` to generic unavailable responses; ACL writes map SQLite and OS errors to a generic 503. Tests inject synthetic failures directly into handlers and assert no exception details are returned.

Evidence log: [`nexusai-gateway-fault-hardening-20261222T095946Z.log`](nexusai-gateway-fault-hardening-20261222T095946Z.log), SHA-256 `a7a036633faa5d3cba76d84be2bdacdd4d2ec25f865e182416ac88647b5d1655`.

- `python3 -m unittest discover -s tests -v`: 128/128 passed.
- `python3 -m py_compile nexusai_gateway.py tests/test_nexus_gateway.py`: passed.
- `actionlint .github/workflows/ci.yml`: passed locally; no remote workflow was triggered.
- `git diff --check`: passed.

## Browser client request timeout

The same-origin chat client aborts a request after 30 seconds, reports timeout separately from a network failure, and re-enables submission. Runtime tests use Node's built-in VM and synthetic DOM/fetch objects; they verify an aborted request and a synthetic HTTP 200 abstention response. Python static-route tests verify the shipped JavaScript and CSP contract.

- `python3 -m unittest discover -s tests -v`: 129/129 passed; log [`nexusai-ui-unit-20261222T100254Z.log`](nexusai-ui-unit-20261222T100254Z.log), SHA-256 `cbe30b07a4506996d690e0018bf606ac49c7326dd19bd382496406f4b9359b6d`.
- `node --test tests/test_nexus_web_ui_runtime.cjs`: 2/2 passed; log [`nexusai-ui-node-20261222T100254Z.log`](nexusai-ui-node-20261222T100254Z.log), SHA-256 `bf32e0d22c6837433169394265cb9fc77de8a3795b959b87a6ba0401745c4288`.
- `actionlint .github/workflows/ci.yml`, `python3 -m py_compile nexusai_gateway.py tests/test_nexus_web_ui.py`, and `git diff --check`: passed locally.

This remains in-process client behavior evidence, not browser E2E against a running gateway or model.

Follow-up contract hardening: the client now requires all four documented chat response fields (`answer`, `citations`, `abstained`, and `trace_id`) before presenting a response. HTTP 200 with missing fields or contradictory abstention/citation state is reported as invalid.

- `python3 -m unittest discover -s tests -v`: 129/129 passed; log [`nexusai-ui-contract-unit-20261222T100600Z.log`](nexusai-ui-contract-unit-20261222T100600Z.log), SHA-256 `757cf6f74051f73a6aa598dd886d16d230e9bfa407a83caa5d8662a47461b642`.
- `node --test tests/test_nexus_web_ui_runtime.cjs`: 4/4 passed (timeout, valid abstention response, missing contract fields, and contradictory fields); log [`nexusai-ui-contract-node-20261222T100600Z.log`](nexusai-ui-contract-node-20261222T100600Z.log), SHA-256 `3d5d4dabbfe2a27ecd97f80ff102b5ef2e7b9c7e64c83e7ada3c858d0bad4bdf`.
- Workflow lint, Python syntax, and diff checks passed locally. The UI runtime tests used synthetic fetch and no browser, external network, model, database, or shared service.

## ClamAV configuration recheck

At 2026-12-22 10:07:40 UTC, `docker compose -f infrastructure/clamav.compose.yml config --quiet` passed. Rendered config confirms the scanner is bound to `127.0.0.1:13310`; it has no explicit user, read-only root filesystem, capability drops, `no-new-privileges`, or memory limit. No container was started, restarted, or changed. Fresh cached-policy `trivy config --skip-check-update --skip-version-check --quiet --format json infrastructure` detected only `clamav.Dockerfile`, with high finding DS-0002 (no non-root USER); Compose was not included in Trivy's detected config files. Report [`nexusai-clamav-config-rerun-20261222T100740Z.json`](nexusai-clamav-config-rerun-20261222T100740Z.json), SHA-256 `e6def2748ddf10511c31dc659671ddf9ae719366873bfa5fd973827e454d4033`.

This confirms a local hardening gap but does not establish a safe non-root/read-only configuration for the pinned upstream image. G06 remains open; changing Compose or the image without runtime compatibility verification could break scanner health and was not attempted.

## Evaluation result storage decoding

Fault injection showed that malformed or non-object stored evaluation JSON escaped `GET /v1/evaluations/{id}`. The handler now maps `ValueError`/`TypeError` from persisted-result decoding to its generic `502 evaluation_unavailable` response. The test verifies JSON decode and type failures and checks that exception details are absent.

- `python3 -m unittest discover -s tests -v`: 130/130 passed; log [`nexusai-storage-shape-unit-20261222T100941Z.log`](nexusai-storage-shape-unit-20261222T100941Z.log), SHA-256 `ecdf3e4f29f425b56900079a3cbdff7e0c1d14328a12e95bed55b14d96b01cb6`.
- `node --test tests/test_nexus_web_ui_runtime.cjs`: 4/4 passed; log [`nexusai-storage-shape-node-20261222T100941Z.log`](nexusai-storage-shape-node-20261222T100941Z.log), SHA-256 `5e372beaff68217b31ab4c17a188ed896087ad40f328b67fb62dfa362488abd5`.
- `py_compile`, `actionlint`, and `git diff --check`: passed locally.

This is mocked, in-process coverage of the route's storage-decoding boundary, not a live database corruption or recovery test.

The same fault review covered approval reads. `GET /v1/approvals/{id}` now also maps malformed stored-record `ValueError`/`TypeError`, alongside SQLite/OS errors, to generic `503 approval_unavailable`. Mocked in-process tests inject both value/type errors and assert details are absent.

- `python3 -m unittest discover -s tests -v`: 130/130 passed; log [`nexusai-read-corrupt-unit-20261222T101110Z.log`](nexusai-read-corrupt-unit-20261222T101110Z.log), SHA-256 `a6bc73153e2ce0db000d25fc1cf2554768e10e0063d2986fa1aeca8ca59d5608`.
- `node --test tests/test_nexus_web_ui_runtime.cjs`: 4/4 passed; log [`nexusai-read-corrupt-node-20261222T101110Z.log`](nexusai-read-corrupt-node-20261222T101110Z.log), SHA-256 `824d9277c2953fa2888cbc2fc8307845b0eb4ad294a0c56331e746253e48a6c7`.
- `py_compile`, `actionlint`, and `git diff --check`: passed.

## Concurrent approval execution replay

Two threads execute the same approved synthetic refund against a temporary SQLite DB. Both receive the identical persisted `sandbox_refund_recorded` result and the durable execution count remains 1. This demonstrates local two-thread serialization/replay only.

- `python3 -m unittest discover -s tests -v`: 140/140 passed; log [`nexusai-approval-execution-concurrency-unit-20261222T102916Z.log`](nexusai-approval-execution-concurrency-unit-20261222T102916Z.log), SHA-256 `7b1cfe8dd6bc0c7a3bb9af857789c3439a0f63ffd66be2edc7ab3ca9617248dc`.
- `node --test tests/test_nexus_web_ui_runtime.cjs`: 4/4 passed; log [`nexusai-approval-execution-concurrency-node-20261222T102916Z.log`](nexusai-approval-execution-concurrency-node-20261222T102916Z.log), SHA-256 `44a4b4c83c2580951760173e16ed2af13773715501596921f88a7586372f4390`.
- `py_compile`, `actionlint`, and `git diff --check`: passed.

This remains unit/fault-injection evidence; no live DB corruption or full-stack recovery was attempted.

## Durable workflow replay integrity

Review of stored replay paths found agent-run replay JSON errors were being classified as request `422` (including parser detail), and approval execution replay could return a non-object JSON payload as HTTP 200. Agent replay now maps stored decode/type failures to generic `502 agent_workflow_unavailable`. Approval replay maps JSON/type failures and non-object stored results to generic `503 approval_storage_unavailable`. A temporary SQLite test writes a synthetic executed approval with `[]` as its result and verifies the generic failure; the DB is removed with the temporary directory.

- `python3 -m unittest discover -s tests -v`: 133/133 passed; log [`nexusai-replay-integrity-unit-20261222T101424Z.log`](nexusai-replay-integrity-unit-20261222T101424Z.log), SHA-256 `22213d7f0e952cd86090b4f40f3401d6c94ea7af3847ec3e264c23434fbfcb87`.
- `node --test tests/test_nexus_web_ui_runtime.cjs`: 4/4 passed; log [`nexusai-replay-integrity-node-20261222T101424Z.log`](nexusai-replay-integrity-node-20261222T101424Z.log), SHA-256 `d4d0ef32b86f8d778b61e703e06be59ed04c3ac3d1ed16b93895f946e58994d6`.
- `py_compile`, `actionlint`, and `git diff --check`: passed.

This tests synthetic local ledger corruption and replay handling only. It is not a production ledger recovery or multi-host durability test.

Approval state invariant follow-up: an approval marked `executed` with null or empty `result_json` previously fell through to the ordinary `approval_not_executable` conflict. It now returns generic storage unavailable. A temporary SQLite test covers valid JSON with the wrong shape (`[]`), null, and empty string; all three fail closed and the fixture DB is removed.

- `python3 -m unittest discover -s tests -v`: 133/133 passed; log [`nexusai-approval-invariant-unit-20261222T101547Z.log`](nexusai-approval-invariant-unit-20261222T101547Z.log), SHA-256 `90cfeae1ed4166ea843af53186b4867e01248f97c3db1b82b31fab2eeff195c3`.
- `node --test tests/test_nexus_web_ui_runtime.cjs`: 4/4 passed; log [`nexusai-approval-invariant-node-20261222T101547Z.log`](nexusai-approval-invariant-node-20261222T101547Z.log), SHA-256 `064941ee8ae66a43c23f465adef83c31edcaf8af59cde7a75ba9283f3f2eacab`.
- `py_compile`, `actionlint`, and `git diff --check`: passed.

This covers the synthetic approval ledger invariant only; it does not establish recovery of a populated production ledger.

Approval hash binding was also rechecked: execution now validates the stored argument schema and recomputes its canonical hash against the approved `args_hash`; replay validates the stored result identity, amount, currency, policy revision and sandbox-only marker against that bound record. Tests tamper with approved arguments and executed result amount in a temporary SQLite DB; both return generic storage unavailable.

- `python3 -m unittest discover -s tests -v`: 135/135 passed; log [`nexusai-approval-binding-unit-20261222T101843Z.log`](nexusai-approval-binding-unit-20261222T101843Z.log), SHA-256 `3b2b2a3240e296ebf8d40fee515715c2dd818d4234f786c6e6a633d4ae0b0a50`.
- `node --test tests/test_nexus_web_ui_runtime.cjs`: 4/4 passed; log [`nexusai-approval-binding-node-20261222T101843Z.log`](nexusai-approval-binding-node-20261222T101843Z.log), SHA-256 `987d0292798638cc97036225632c6312ac3ad2e9687ef40687e9a857da227ff9`.
- `py_compile`, `actionlint`, and `git diff --check`: passed.

These tests cover local synthetic integrity checks, not external refund execution or production security.

## Bionic local model endpoint

At 2026-12-22 10:20:09 UTC, a read-only `GET http://127.0.0.1:1234/v1/models` returned HTTP 200 and listed `google/gemma-4-e2b`; `lsof` identified Bionic as the loopback listener. This proves only catalog visibility, not that the model is loaded. `vm_stat` showed 9,864 free 16-KiB pages (~154 MiB); swap had ~1.04 GiB free of 6 GiB. No inference was attempted because this did not provide adequate headroom for the 4.37-GB MLX model without competing with other local work. Evidence: [`nexusai-bionic-model-api-status-20261222T102009Z.json`](nexusai-bionic-model-api-status-20261222T102009Z.json).

After approval integrity checks, `python3 -m unittest discover -s tests -v` passed 135/135 and `node --test tests/test_nexus_web_ui_runtime.cjs` passed 4/4. Logs: [`nexusai-integrity-model-unit-20261222T102044Z.log`](nexusai-integrity-model-unit-20261222T102044Z.log), SHA-256 `5cf8ac08bd383f77a046f7910d08238b10d836657a41315d44971a9c6b4e49dc`; [`nexusai-integrity-model-node-20261222T102044Z.log`](nexusai-integrity-model-node-20261222T102044Z.log), SHA-256 `77b46aa31e6c846796d3773d7453e0cd787bdf3348d8748b0a9087694cb622c4`. `py_compile`, `actionlint`, and `git diff --check` passed.

The suite uses fixtures and mocks for these paths. It is not browser E2E, a live model test, production database test, full-stack recovery test, or independent security review. Other open gates and acceptance limits remain as recorded in the portfolio traceability source.

Approval state/count consistency is enforced during execution/replay: `approved` records must have execution count 0 and no result; `executed` records must have count 1 and a validated result. Tests corrupt approved count to 1 and executed count to 2 in temporary SQLite DBs; both return generic 503. Normal one-time replay remains covered and passes.

- `python3 -m unittest discover -s tests -v`: 136/136 passed; log [`nexusai-approval-state-unit-20261222T102309Z.log`](nexusai-approval-state-unit-20261222T102309Z.log), SHA-256 `017f12d2aafe680785f1a1f38510ea99536a9fed88ddc1c65fe9ed98edc7d609`.
- `node --test tests/test_nexus_web_ui_runtime.cjs`: 4/4 passed; log [`nexusai-approval-state-node-20261222T102309Z.log`](nexusai-approval-state-node-20261222T102309Z.log), SHA-256 `7a4f46d33a0a243f65f97d95081d4ff86730c5eafc8227a42bfd0cc6496375e3`.
- `py_compile`, `actionlint`, and `git diff --check`: passed.

No live refund provider or production ledger is used by these tests.

Reviewer decisions now validate pending-state counters/result absence and the stored argument schema/hash before recording approve or reject. A temporary SQLite test changes the approved amount before review; it previously produced HTTP 200, and now returns generic storage unavailable. A valid reviewer decision and execution path still pass.

- `python3 -m unittest discover -s tests -v`: 137/137 passed; log [`nexusai-reviewer-binding-unit-20261222T102505Z.log`](nexusai-reviewer-binding-unit-20261222T102505Z.log), SHA-256 `ff7bcedfde9fa32718816e8c9d3de0d547bab1244aefd552d7a9e98c5f874ef4`.
- `node --test tests/test_nexus_web_ui_runtime.cjs`: 4/4 passed; log [`nexusai-reviewer-binding-node-20261222T102505Z.log`](nexusai-reviewer-binding-node-20261222T102505Z.log), SHA-256 `360d8b1bb37a5401cb05899a70adbc94af462727a478f0c43e054ee51c366e5e`.
- `py_compile`, `actionlint`, and `git diff --check`: passed.

This remains synthetic local approval integrity evidence; no external provider or shared service was called.

Final reviewer/ledger pass also validates expiry conversion. An out-of-range synthetic `expires_epoch` previously raised `OverflowError` from `datetime.fromtimestamp`; GET and reviewer decision now fail with generic unavailable. The decision test confirms transaction rollback leaves the record `pending`. Reviewer integrity and policy-correct normal flow remain covered.

- `python3 -m unittest discover -s tests -v`: 138/138 passed; log [`nexusai-approval-reviewer-integrity-unit-20261222T102648Z.log`](nexusai-approval-reviewer-integrity-unit-20261222T102648Z.log), SHA-256 `3361071ab0887aafcdce71dff051633d8d5b67e3223428c69ebbf0c93917504d`.
- `node --test tests/test_nexus_web_ui_runtime.cjs`: 4/4 passed; log [`nexusai-approval-reviewer-integrity-node-20261222T102648Z.log`](nexusai-approval-reviewer-integrity-node-20261222T102648Z.log), SHA-256 `8d3b6bba306529f3b114a31c5ab2ba5a90678d373fe956b7fcaece9e2b7028a7`.
- `py_compile`, `actionlint`, and `git diff --check`: passed.

This is temporary local data corruption coverage, not evidence for production restore or external refund execution.

Concurrent reviewer decision test: two threads race on one temporary SQLite approval with `expected_revision=0`; exactly one approve/reject transition succeeds, the other receives `stale_or_final_approval`, and persisted revision is 1. This verifies the local `BEGIN IMMEDIATE` state transition under this two-thread fixture only; it is not multi-host durability evidence.

- `python3 -m unittest discover -s tests -v`: 139/139 passed; log [`nexusai-approval-concurrency-unit-20261222T102808Z.log`](nexusai-approval-concurrency-unit-20261222T102808Z.log), SHA-256 `c9bab98ac527ecd8dcacce1c4bac14e4fc8afff3bf93144e9d58f335bab08351`.
- `node --test tests/test_nexus_web_ui_runtime.cjs`: 4/4 passed; log [`nexusai-approval-concurrency-node-20261222T102808Z.log`](nexusai-approval-concurrency-node-20261222T102808Z.log), SHA-256 `ae5ecc66de1ade6f134436424a8ad739e86adac0cccfe8b0e300052e31c6fdb4`.
- `py_compile`, `actionlint`, and `git diff --check`: passed.

## Bionic model API recheck (2026-12-22T10:38:57Z)

A read-only GET to `http://127.0.0.1:1234/v1/models` returned HTTP 200 and listed `google/gemma-4-e2b`. NexusAI constructs OpenAI-compatible requests at `/v1/chat/completions`, so the base URL and model identifier can be configured without code changes; actual provider compatibility and model load state remain unverified because no inference was sent. The system reported 72% free memory pressure and about 1,637 MiB free swap, but no resource reservation was available across active workspace sessions, so inference was skipped. Evidence: [`nexusai-bionic-model-api-status-20261222T103857Z.json`](nexusai-bionic-model-api-status-20261222T103857Z.json).

## Isolated local regression rerun (2026-12-22 10:40 UTC)

- `env -i PATH="$PATH" PYTHONNOUSERSITE=1 PYTHONIOENCODING=utf-8 python3.12 -m unittest discover -s tests -v`: **140/140 passed**. The environment inherited no NexusAI tokens, endpoints, or persistent DB overrides. Full log: [`nexusai-python-unit-20261222T1040Z.log`](nexusai-python-unit-20261222T1040Z.log), SHA-256 `11b1fbdd8dcab984ec4333aec4bc62dd696a143c9d5c3b4d2f43744cb245397f`.
- `node --test tests/test_nexus_web_ui_runtime.cjs`: **4/4 passed**. `python3.12 -m py_compile nexusai_gateway.py nexusai_mcp.py scripts/*.py`, `actionlint .github/workflows/ci.yml`, and `git diff --check`: passed. These local checks do not close browser E2E, G02/G06, full-stack restore/RTO/RPO, or the external evidence gates.

## Synthetic RAG expansion v2 fixture contract (2026-12-22 10:51 UTC)

Added `eval/nexusai-rag-expansion-v2.json` as a new frozen version; expansion-v1 remains unchanged. V2 has 18 grounded cases (9 English, 9 Vietnamese), 8 abstention cases (4 per language), and covers 12 source fixtures. Added grounded schedule/change/luggage coverage in both languages and in-domain unsupported refund-timing/luggage-insurance questions. `python3.12 -m unittest -v tests.test_nexus_eval_corpus` passes 3/3; isolated log [`nexusai-expansion-v2-fixture-contract-20261222T1050Z.log`](nexusai-expansion-v2-fixture-contract-20261222T1050Z.log), SHA-256 `de5b29db1ea1fd6a87ba7aa5c9800fff60e300ce9e7a9cbf13698c926db3c55f`. Full isolated Python suite passes 141/141; log [`nexusai-python-unit-20261222T1051Z.log`](nexusai-python-unit-20261222T1051Z.log), SHA-256 `232238a472fce4a4eb3394099fc9e14bbc29963b6f40757dc95f8a552bf888ad`. UI runtime remains 4/4; `py_compile` and `git diff --check` pass. These checks only validate fixture structure and local code. V2 was not added to the live retrieval comparison, no model/RAGFlow/DB was called, and no inference quality, human review, or AI-12 gate pass is claimed.

## Expansion v2 added to threshold harness (2026-12-22 10:53 UTC)

The threshold comparison now includes all 26 expansion-v2 cases at baseline 0.30 and candidate 0.15, preserving eight expected abstentions and reporting `abstain_accuracy`. A fake retrieval harness test confirms two v2 variants, all-case count 26 and balanced EN/VI groups of 13; no RAGFlow or DB call occurs in this unit test. Targeted run: 4/4, [`nexusai-expansion-v2-harness-20261222T1052Z.log`](nexusai-expansion-v2-harness-20261222T1052Z.log), SHA-256 `cf87a4f4711d6d49841892b3263cda6e0ef61b17df69bf25f36a9882c2f0fbb0`. Full isolated Python suite: 142/142, [`nexusai-python-unit-20261222T1053Z.log`](nexusai-python-unit-20261222T1053Z.log), SHA-256 `d4a72f9ac26e882f81529f909cbb27ef0b9d7835c235d8634cc7091154ac49da`. UI runtime 4/4; `py_compile`, `actionlint`, and `git diff --check` pass. The live comparison was not run; no v2 retrieval/abstention result or AI-12 completion is claimed.

## Expansion-v2 bootstrap source coverage (2026-12-22 10:56 UTC)

Exposed the ingestion E2E's source-term map as `REQUIRED_CONTENT_MARKERS` and added a fixture contract test: every v2 expected document is covered and the map matches all 13 synthetic fixture files. The test imports definitions only; it does not call the ingestion `main`, RAGFlow, a model, network, or DB. Targeted corpus/comparison suite: 5/5, [`nexusai-expansion-v2-bootstrap-contract-20261222T1055Z.log`](nexusai-expansion-v2-bootstrap-contract-20261222T1055Z.log), SHA-256 `efbdd166797f0c3f56f842162c9277dd36773e10d94c9fae3b9900b9253c1b13`. Full isolated Python suite: 143/143, [`nexusai-python-unit-20261222T1056Z.log`](nexusai-python-unit-20261222T1056Z.log), SHA-256 `5041a761484e910a343b779ae808d27691aeafb73233bb181f7754f401549484`. `py_compile`, `actionlint`, UI runtime 4/4 and `git diff --check` pass. No live dataset bootstrap or retrieval was run.

## Expansion-v2 offline lexical diagnostic (2026-12-22 11:05 UTC)

The local lexical baseline ran over all v2 cases and 13 fixtures: 18/26 passed, Recall@1 0.8333, Recall@3 1.0, citation accuracy 1.0, and abstain accuracy 0.0 (0/8 expected abstentions). EN and VI each have 9 grounded and 4 abstention cases. Every failed case is one of the eight expected abstentions, which share vocabulary with related source documents. Raw report [`nexusai-lexical-expansion-v2-offline-20261222T1102Z.json`](nexusai-lexical-expansion-v2-offline-20261222T1102Z.json), SHA-256 `87fd1c6c7551688e888843f87d9ab899eac758bff366a16c0f6c920f6386784c`. This is in-process fixture ranking only; it says nothing about configured RAGFlow retrieval or model-generated answers.

`python3.12 -m unittest -v tests.test_nexus_lexical_baseline`: 2/2; [`nexusai-lexical-expansion-v2-tests-20261222T1104Z.log`](nexusai-lexical-expansion-v2-tests-20261222T1104Z.log), SHA-256 `262c107ba37b1f81cde1bb9408fbe1890abe9ae3efee4aba8acc552353d804e3`. Full isolated Python suite: 144/144; [`nexusai-python-unit-20261222T1105Z.log`](nexusai-python-unit-20261222T1105Z.log), SHA-256 `33a04208188e8922e45fbef975692159e6409eb170ba5fcd98f9552335c55276`. UI runtime 4/4; `py_compile`, `actionlint`, and `git diff --check` pass. No network, model, RAGFlow or database was called.

## Optional static analysis scope (2026-12-22 11:04 UTC)

Installed Ruff 0.17.4 and Pyright 1.1.413 both pass when limited to the corpus, ingestion, lexical diagnostic, and threshold-harness files changed in this work. A broader local Ruff scan over gateway, MCP, connector, scripts and tests reports 66 diagnostics across unmodified files; broader Pyright over `nexusai_gateway.py`, `nexusai_mcp.py`, and `nexusai_connectors.py` reports 31 errors. These optional tools are not configured as current CI gates. Their broader results are not folded into the touched-file pass claim, and they are not evidence of an independent security review.

## ClamAV and upstream redirect guard hardening (2026-12-22 11:09 UTC)

The gateway upstream URL validator now narrows the parsed hostname explicitly before use, and its redirect handler uses the stdlib override parameter names. The CRM same-origin redirect override is aligned likewise. The ClamAV response loop uses `bytes.endswith` with equivalent terminal suffix tuple. New tests cover missing-host initial and redirected URLs; existing cross-origin, file-scheme, malformed-port, fragmented scanner response and fail-closed cases remain green.

- Isolated clamd/upstream/CRM redirect regression command: 22/22 passed; [`nexusai-security-url-clamd-targeted-20261222T1109Z.log`](nexusai-security-url-clamd-targeted-20261222T1109Z.log), SHA-256 `38478a70219c91a632281b2082b7201e2991eccac3d2b6db9d14e731e80f7647`.
- Full isolated Python suite: 146/146 passed; [`nexusai-python-unit-20261222T1108Z.log`](nexusai-python-unit-20261222T1108Z.log), SHA-256 `010b2981fd48412eca451e379e680c612b015cf7bb1d09df5b43fc777456fe31`. UI runtime 4/4, `py_compile`, `actionlint` and `git diff --check` pass.
- Ruff passes on the redirect tests/connector and the ClamAV terminal-suffix rule. Pyright no longer reports hostname narrowing or HTTP redirect override mismatch for these paths, but still reports 27 errors across the gateway/MCP/connector modules. Broad Ruff still reports 65 diagnostics. These scans are optional local checks, not CI gates or an independent review.

No external network, model, persistent database, or shared service was used; unit tests use temporary fixtures and local test doubles. This does not close G06 or establish production scanner availability.
