(() => {
  const REQUEST_TIMEOUT_MS = 30000;
  const form = document.querySelector('#chat-form');
  const tokenField = document.querySelector('#gateway-token');
  const kbIdsField = document.querySelector('#kb-ids');
  const questionField = document.querySelector('#question');
  const askButton = document.querySelector('#ask-button');
  const panel = document.querySelector('#response-panel');
  const state = document.querySelector('#response-state');
  const message = document.querySelector('#response-message');
  const trace = document.querySelector('#response-trace');
  const citationsWrap = document.querySelector('#citations-wrap');
  const citationsList = document.querySelector('#citations-list');

  function showState(value, label) {
    state.dataset.state = value;
    state.textContent = label;
  }

  function citationLabel(citation) {
    if (!citation || typeof citation !== 'object' || Array.isArray(citation)) return 'Citation reference returned';
    return [
      citation.document,
      citation.document_keyword,
      citation.document_id,
      citation.dataset_id ? `Dataset ${citation.dataset_id}` : '',
      citation.chunk_id ? `Chunk ${citation.chunk_id}` : '',
      Number.isInteger(citation.index) ? `Reference ${citation.index}` : '',
    ].filter((part) => typeof part === 'string' && part.trim()).join(' · ') || 'Citation reference returned';
  }

  function renderCitations(items) {
    citationsList.replaceChildren();
    if (!Array.isArray(items) || items.length === 0) {
      citationsWrap.hidden = true;
      return;
    }
    for (const citation of items) {
      const item = document.createElement('li');
      item.textContent = citationLabel(citation);
      citationsList.append(item);
    }
    citationsWrap.hidden = false;
  }

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const token = tokenField.value.trim();
    const question = questionField.value.trim();
    if (!token || !question) return;
    const payload = { question };
    const kbIds = kbIdsField.value.split(',').map((value) => value.trim()).filter(Boolean);
    if (kbIds.length) payload.kb_ids = kbIds;

    panel.hidden = false;
    message.textContent = 'Waiting for the gateway response…';
    trace.textContent = '';
    trace.hidden = true;
    renderCitations([]);
    showState('WAITING', 'WAITING');
    askButton.disabled = true;

    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
    try {
      const response = await fetch('/v1/chat', {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${token}`,
          'X-Nexus-Client': 'web',
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(payload),
        cache: 'no-store',
        credentials: 'same-origin',
        redirect: 'error',
        signal: controller.signal,
      });
      let responseBody;
      try {
        responseBody = await response.json();
      } catch (_error) {
        responseBody = null;
      }
      if (!response.ok) {
        if (response.status === 504 && responseBody?.error === 'chat_deadline_exceeded') {
          showState('ERROR', 'REQUEST TIMED OUT');
          message.textContent = 'The gateway reached its time limit. Please retry when the model is ready.';
          if (typeof responseBody.trace_id === 'string') {
            trace.textContent = 'Trace ID · ' + responseBody.trace_id.slice(0, 128);
            trace.hidden = false;
          }
          return;
        }
        showState('ERROR', `HTTP ${response.status}`);
        message.textContent = responseBody && typeof responseBody.error === 'string'
          ? `Gateway rejected the request: ${responseBody.error}`
          : `Gateway returned HTTP ${response.status}.`;
        return;
      }
      if (!responseBody || typeof responseBody.answer !== 'string'
          || !Array.isArray(responseBody.citations)
          || typeof responseBody.abstained !== 'boolean'
          || typeof responseBody.trace_id !== 'string' || !responseBody.trace_id.trim()) {
        showState('ERROR', 'INVALID RESPONSE');
        message.textContent = 'Gateway returned HTTP 200 without the complete documented chat response.';
        return;
      }
      const hasCitations = responseBody.citations.length > 0;
      if (responseBody.abstained === hasCitations) {
        showState('ERROR', 'INVALID RESPONSE');
        message.textContent = 'Gateway returned inconsistent abstention and citation fields.';
        return;
      }
      showState(responseBody.abstained ? 'ABSTAINED' : 'ANSWERED',
        responseBody.abstained ? 'NO VERIFIED SOURCE' : 'GROUNDED ANSWER');
      message.textContent = responseBody.answer;
      trace.textContent = `Trace ID · ${responseBody.trace_id.slice(0, 128)}`;
      trace.hidden = false;
      renderCitations(responseBody.citations);
    } catch (_error) {
      if (controller.signal.aborted) {
        showState('ERROR', 'REQUEST TIMED OUT');
        message.textContent = 'The gateway did not respond within 30 seconds. Check the local gateway and try again.';
      } else {
        showState('ERROR', 'NO RESPONSE');
        message.textContent = 'No HTTP response was received from this origin. Check that the local gateway is running.';
      }
    } finally {
      clearTimeout(timeout);
      askButton.disabled = false;
    }
  });
})();
