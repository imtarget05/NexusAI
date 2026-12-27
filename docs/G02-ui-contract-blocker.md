# G02 NexusAI browser UI contract blocker

Status: **PARTIAL**. A local browser desk calls the implemented gateway chat
route. A [Chrome fixture run](validation/browser-gateway-fixture.md) now exercises
that route with synthetic retrieval and model responses. The historical
workspace API contract still describes extensions that do not match the actual
route; the fixture does not establish full RAGFlow deployment.

## Evidence checked

- Historical workspace API contract `04_API_CONTRACTS.md` (not included in this standalone repo)
  defines `POST /v1/chat` request fields `kb_ids`, `question`, `stream`, and
  `conversation_id`, and response fields `answer`, `citations`, `abstained`,
  `trace_id`, and `model_version`. It also specifies SSE events when streaming
  is enabled.
- Current gateway [`nexusai_gateway.py`](../nexusai_gateway.py) authenticates a
  tenant and derives dataset scope from server configuration. Chat now accepts
  optional `kb_ids` only as a unique, non-empty subset of that bearer token's
  configured dataset scope; a cross-scope ID returns 403 before retrieval.
  `stream:false` is accepted for the implemented synchronous response.
  `stream:true` and `conversation_id` return explicit 422 errors because SSE
  cancellation/heartbeat semantics and conversation state semantics are not
  defined/implemented. Unknown request keys and malformed KB selections also
  return 422 before retrieval.
- Gateway chat responses currently expose fields such as `answer`, `citations`,
  `model`, `grounding_status`, `usage`, and `request_id`. Citation items use
  `index`, `document`, `chunk_id`, and `dataset_id`; the contract example uses
  `document_id`, `version_id`, `chunk_id`, and `page`.
- Gateway responses now include `abstained`, derived from whether the verified
  response has citations, and `trace_id`, mapped to the validated/generated
  request ID. `model_version` remains absent because the selected model name is
  not backed by an immutable model version/digest in current configuration.
  Citation items still use the current RAGFlow chunk fields; `version_id` and
  `page` are not available from the verified retrieval response shape.
- [`web/index.html`](../web/index.html), [`web/nexus-chat.js`](../web/nexus-chat.js),
  and [`web/nexus-chat.css`](../web/nexus-chat.css) provide a same-origin local
  chat desk for the implemented gateway contract: bearer token, question and
  optional comma-separated KB IDs. The UI displays actual HTTP status, grounded
  versus abstained state, trace ID, answer and returned citations. The token is
  not persisted in browser storage. A DOM TDZ bug that shadowed the request
  payload with the response variable is fixed; a synthetic JavaScript runtime
  fixture now executes the real client with fake fetch/DOM for grounded and
  abstained responses.
- Browser availability check on 2026-12-21 16:56 UTC returned no browser
  instances and local browser access unavailable for this chat. No browser tab
  was opened and no request was sent to the already-running gateway. A real
  browser smoke remains unverified for this environment.
- Rechecked through the local computer-use inventory on 2026-12-21 17:18 UTC:
  no browser surfaces were available and the tool explicitly returned
  `Local browser access is unavailable for this chat`; Chrome was not running.
  No browser was opened and no gateway request was sent. G02 browser smoke
  remains unverified.

- Current targeted checks: `python3.12 -m unittest -v tests.test_nexus_web_ui tests.test_nexus_chat_contract` passes 12/12; latest log: [`evidence/nexusai-chat-ui-targeted-py312-20261221T165809Z.log`](evidence/nexusai-chat-ui-targeted-py312-20261221T165809Z.log), SHA-256 `b045d257d3199e32728ff59e5c15d5ca6da86dc549b3b8c5458687e52450e18d`. `node scripts/test_nexus_web_ui_fixture.js` passes 4/4 synthetic UI response cases, including both contradictory abstention/citation combinations; latest log: [`evidence/nexusai-web-ui-fixture-node-20261221T165809Z.log`](evidence/nexusai-web-ui-fixture-node-20261221T165809Z.log), SHA-256 `48027ea1b016fe33d6dc712362f89aaa19af99e659330d4d6690176456ce7153`. The grounded route test mocks usage recording; read-only SQLite inspection after the runs reports zero `synthetic-model` usage rows. Three exact rows from earlier test iterations were removed by ID and no other row was changed. `node --check`, Python compilation and `git diff --check` pass. Latest full isolated run passes 67/67: [`evidence/nexusai-isolated-regression-py312-20261221T165809Z.log`](evidence/nexusai-isolated-regression-py312-20261221T165809Z.log), SHA-256 `94133a909b6c5d1ecf4051f9c66182e3ee5028798b92fca997823f81882e25b9`.

## Browser availability recheck (2026-12-22 UTC)

- The computer-use inventory exposed only ChatGPT in-app browser; Chrome desktop was not running. A single attempt to open the checked-in static UI by local `file://` URL was rejected by browser policy because only HTTP(S) is permitted. The policy explicitly prohibits workarounds through another browser surface, raw CDP, or browser commands. No gateway/server was started and no request was made. Therefore a real browser render/smoke was not obtained; existing in-process and Node fixture checks remain the available evidence.

## What blocks the UI

The remaining contract gaps are the SSE `stream:true` lifecycle and
`conversation_id` semantics, `model_version` provenance, and citation
`version_id`/`page` identifiers. The browser desk sends only implemented fields
and displays the real gateway response; it does not claim streaming or
conversation support.

G02 still requires a real browser smoke and independent provisioning. This UI
and its in-process checks do not close G02.
