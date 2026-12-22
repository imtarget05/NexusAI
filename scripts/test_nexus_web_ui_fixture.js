// Execute the browser client in-process against a synthetic DOM and fetch response.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('web/nexus-chat.js', 'utf8');

async function submit(responseBody) {
  const elements = new Map();
  for (const selector of [
    '#chat-form', '#gateway-token', '#kb-ids', '#question', '#ask-button',
    '#response-panel', '#response-state', '#response-message', '#response-trace',
    '#citations-wrap', '#citations-list',
  ]) {
    elements.set(selector, {
      value: '', hidden: false, disabled: false, textContent: '', dataset: {},
      addEventListener(_name, callback) { this.listener = callback; },
      replaceChildren() { this.children = []; },
      append(item) { this.children.push(item); },
    });
  }
  elements.get('#gateway-token').value = 'synthetic-token';
  elements.get('#question').value = 'Synthetic question';
  let request;
  const context = {
    document: {
      querySelector: selector => elements.get(selector),
      createElement: () => ({textContent: ''}),
    },
    fetch: async (...args) => {
      request = args;
      return {ok: true, status: 200, json: async () => responseBody};
    },
    JSON,
  };
  vm.runInNewContext(source, context);
  await elements.get('#chat-form').listener({preventDefault() {}});
  return {elements, request};
}

async function main() {
  let result = await submit({
    answer: 'Grounded answer [1]', citations: [{index: 1, document: 'fixture.txt'}],
    abstained: false, trace_id: 'fixture-grounded',
  });
  assert.equal(result.elements.get('#response-state').dataset.state, 'ANSWERED');
  assert.equal(result.elements.get('#response-trace').textContent, 'Trace ID · fixture-grounded');
  assert.equal(result.elements.get('#response-trace').hidden, false);
  assert.match(result.request[1].body, /Synthetic question/);

  result = await submit({
    answer: 'No verified source.', citations: [], abstained: true, trace_id: 'fixture-abstained',
  });
  assert.equal(result.elements.get('#response-state').dataset.state, 'ABSTAINED');
  assert.equal(result.elements.get('#response-state').textContent, 'NO VERIFIED SOURCE');
  assert.equal(result.elements.get('#citations-wrap').hidden, true);

  result = await submit({answer: 'Unverified shape.', citations: [], abstained: false});
  assert.equal(result.elements.get('#response-state').dataset.state, 'ERROR');
  assert.match(result.elements.get('#response-message').textContent, /inconsistent abstention and citation fields/);

  result = await submit({answer: 'Contradictory shape.', citations: [{index: 1}], abstained: true});
  assert.equal(result.elements.get('#response-state').dataset.state, 'ERROR');
  assert.match(result.elements.get('#response-message').textContent, /inconsistent abstention and citation fields/);
  console.log('synthetic UI response cases: 4/4 passed');
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
