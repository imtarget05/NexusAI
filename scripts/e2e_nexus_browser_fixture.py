"""Real Chrome and gateway HTTP with synthetic loopback retrieval/model doubles."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import threading
from http.server import ThreadingHTTPServer

from nexusai_gateway import Handler
from scripts.e2e_nexus_fault_matrix import UpstreamHandler


BROWSER = r"""
const assert = require('node:assert/strict')
const fs = require('node:fs')
const {chromium} = require('playwright')
const fixture = JSON.parse(fs.readFileSync(0, 'utf8'))

;(async () => {
  const browser = await chromium.launch({channel: 'chrome', headless: true})
  try {
    const page = await browser.newPage()
    await page.goto(fixture.url)
    assert.match(await page.title(), /NexusAI/)
    async function ask(token, question, expectedStatus, expectedState, kbIds = '') {
      await page.fill('#gateway-token', token)
      await page.fill('#kb-ids', kbIds)
      await page.fill('#question', question)
      const response = page.waitForResponse(r => r.url() === fixture.url + '/v1/chat')
      await page.click('#ask-button')
      const result = await response
      await page.waitForFunction(() => !document.querySelector('#ask-button').disabled)
      assert.equal(result.status(), expectedStatus)
      assert.equal(await page.getAttribute('#response-state', 'data-state'), expectedState)
      assert.equal((await page.locator('body').innerText()).includes(token), false)
      return result
    }

    const question = 'What is the fare for TR-9001?'
    await ask('wrong-synthetic-token', question, 401, 'ERROR')
    const answered = await ask(fixture.token, question, 200, 'ANSWERED')
    const answer = await answered.json()
    assert.match(answer.answer, /10 USD/)
    assert.equal(answer.citations.length > 0, true)
    assert(answer.citations.every(c => c.dataset_id === fixture.dataset))
    assert.equal(await page.locator('#citations-list li').count(), answer.citations.length)
    assert.equal(await page.locator('#response-trace').isVisible(), true)
    await ask(fixture.token, question, 403, 'ERROR', 'foreign-dataset')
    await ask(fixture.token, 'What is the fare for ZX-404?', 200, 'ABSTAINED')
    assert.equal(await page.locator('#citations-wrap').isVisible(), false)
    await page.reload()
    assert.equal(await page.inputValue('#gateway-token'), '')
    assert.equal(await page.evaluate(() => localStorage.length + sessionStorage.length), 0)
    console.log('PASS Chrome gateway UI: auth denial, citation, scope denial, abstention, token non-persistence')
  } finally {
    await browser.close()
  }
})().catch(error => { console.error(error); process.exitCode = 1 })
"""


def main():
    root = Path(__file__).resolve().parents[1]
    module_dir = root / 'scripts' / 'browser-fixture' / 'node_modules'
    if not (module_dir / 'playwright').exists():
        raise RuntimeError('run npm ci --prefix scripts/browser-fixture first')
    upstream = ThreadingHTTPServer(('127.0.0.1', 0), UpstreamHandler)
    upstream_thread = threading.Thread(target=upstream.serve_forever, daemon=True)
    upstream_thread.start()
    try:
        with tempfile.TemporaryDirectory() as directory:
            gateway = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
            token = 'synthetic-browser-operator'
            dataset = 'fault-matrix-dataset'
            upstream_url = f'http://127.0.0.1:{upstream.server_port}'
            gateway.config = dict(
                tenant_tokens={token: [dataset]}, reviewer_tokens={},
                ragflow_token='synthetic-unused-upstream-token',
                ragflow_url=upstream_url, ollama_url=upstream_url,
                ollama_model='fixture-model', similarity_threshold=0.15,
                evaluation_db_path=str(Path(directory) / 'browser.sqlite3'),
                policy_revision='sandbox-refund-v1',
            )
            gateway_thread = threading.Thread(target=gateway.serve_forever, daemon=True)
            gateway_thread.start()
            try:
                fixture = {'url': f'http://127.0.0.1:{gateway.server_port}',
                           'token': token, 'dataset': dataset}
                env = os.environ | {'NODE_PATH': str(module_dir)}
                result = subprocess.run(['node', '-e', BROWSER], input=json.dumps(fixture),
                                        text=True, cwd=root, env=env, timeout=90, check=False)
                return result.returncode
            finally:
                gateway.shutdown()
                gateway.server_close()
                gateway_thread.join(timeout=3)
    finally:
        upstream.shutdown()
        upstream.server_close()
        upstream_thread.join(timeout=3)


if __name__ == '__main__':
    raise SystemExit(main())
