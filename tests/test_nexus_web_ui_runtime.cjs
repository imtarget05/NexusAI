const assert = require('node:assert/strict');
const fs = require('node:fs');
const test = require('node:test');
const vm = require('node:vm');

const script = fs.readFileSync(`${__dirname}/../web/nexus-chat.js`, 'utf8');

function createHarness(fetchImpl) {
  const elements = new Map();
  for (const id of ['chat-form', 'gateway-token', 'kb-ids', 'question', 'ask-button', 'response-panel',
    'response-state', 'response-message', 'response-trace', 'citations-wrap', 'citations-list']) {
    elements.set(id, {
      value: '', hidden: true, dataset: {}, textContent: '', disabled: false,
      addEventListener(_event, callback) { this.callback = callback; },
      replaceChildren() {}, append() {},
    });
  }
  const timers = new Map();
  let nextTimerId = 0;
  const context = {
    document: {
      querySelector(selector) { return elements.get(selector.slice(1)); },
      createElement() { return { textContent: '' }; },
    },
    fetch: fetchImpl,
    AbortController,
    JSON,
    setTimeout(callback, delay) {
      const id = ++nextTimerId;
      timers.set(id, { callback, delay });
      return id;
    },
    clearTimeout(id) { timers.delete(id); },
  };
  vm.runInNewContext(script, context);
  elements.get('gateway-token').value = 'synthetic-token';
  elements.get('question').value = 'synthetic question';
  return {
    elements,
    async submit() {
      await elements.get('chat-form').callback({ preventDefault() {} });
    },
    fireTimer(delay) {
      const timer = [...timers.values()].find((entry) => entry.delay === delay);
      assert.ok(timer, `expected a ${delay}ms timer`);
      timer.callback();
    },
  };
}

test('chat UI aborts a request after 30 seconds and unlocks submit', async () => {
  const harness = createHarness((_url, options) => new Promise((_resolve, reject) => {
    options.signal.addEventListener('abort', () => reject(new Error('aborted')));
  }));
  const pending = harness.submit();
  harness.fireTimer(30000);
  await pending;
  assert.equal(harness.elements.get('response-state').textContent, 'REQUEST TIMED OUT');
  assert.equal(harness.elements.get('ask-button').disabled, false);
});

test('chat UI renders a real HTTP response and clears its timeout', async () => {
  const harness = createHarness(async () => ({
    ok: true,
    status: 200,
    async json() { return { answer: 'synthetic answer', abstained: true, citations: [], trace_id: 'synthetic-trace' }; },
  }));
  await harness.submit();
  assert.equal(harness.elements.get('response-state').textContent, 'NO VERIFIED SOURCE');
  assert.equal(harness.elements.get('response-message').textContent, 'synthetic answer');
  assert.equal(harness.elements.get('response-trace').hidden, false);
  assert.equal(harness.elements.get('ask-button').disabled, false);
});

test('chat UI rejects HTTP 200 responses missing required contract fields', async () => {
  const harness = createHarness(async () => ({
    ok: true,
    status: 200,
    async json() { return { answer: 'incomplete synthetic answer' }; },
  }));
  await harness.submit();
  assert.equal(harness.elements.get('response-state').textContent, 'INVALID RESPONSE');
  assert.match(harness.elements.get('response-message').textContent, /complete documented chat response/);
  assert.equal(harness.elements.get('ask-button').disabled, false);
});

test('chat UI rejects contradictory abstention and citation fields', async () => {
  const harness = createHarness(async () => ({
    ok: true,
    status: 200,
    async json() {
      return { answer: 'contradictory synthetic answer', citations: [{ document_id: 'doc-1' }],
        abstained: true, trace_id: 'synthetic-trace' };
    },
  }));
  await harness.submit();
  assert.equal(harness.elements.get('response-state').textContent, 'INVALID RESPONSE');
  assert.match(harness.elements.get('response-message').textContent, /inconsistent abstention/);
});

test('gateway deadline returns a trace and unlocks manual retry', async () => {
  const harness = createHarness(async (_url, options) => {
    assert.equal(options.headers['X-Nexus-Client'], 'web');
    return {ok:false, status:504, async json() {
      return {error:'chat_deadline_exceeded', trace_id:'timeout-test'};
    }};
  });
  await harness.submit();
  assert.equal(harness.elements.get('response-state').textContent, 'REQUEST TIMED OUT');
  assert.equal(harness.elements.get('response-trace').textContent, 'Trace ID · timeout-test');
  assert.equal(harness.elements.get('ask-button').disabled, false);
});
