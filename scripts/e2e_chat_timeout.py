"""Local fault injection using a real Chrome session and a delayed HTTP fixture."""
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from nexusai_gateway import Handler

BROWSER = """
const assert=require('node:assert/strict')
const {chromium}=require('playwright')
;(async()=>{
 const browser=await chromium.launch({channel:'chrome'})
 try {
  const page=await browser.newPage()
  await page.goto(process.argv[1])
  await page.fill('#gateway-token','synthetic')
  await page.fill('#question','Synthetic fare?')
  for (const status of [504,200]){
   const wait=page.waitForResponse(r=>r.url().endsWith('/v1/chat'))
   await page.click('#ask-button')
   const response=await wait
   const body=await response.json()
   assert.equal(response.status(),status)
   await page.waitForFunction(()=>!document.querySelector('#ask-button').disabled)
   assert.equal(await page.locator('#response-state').innerText(),
     status===504?'REQUEST TIMED OUT':'NO VERIFIED SOURCE')
   assert.equal(await page.locator('#citations-list li').count(),0)
   assert((await page.locator('#response-trace').innerText()).includes(body.trace_id))
   console.log('PASS Chrome',status,'trace, no citations and available retry')
  }
 }finally{await browser.close()}
})().catch(e=>{console.error(e.name);process.exitCode=1})
"""


class DelayedOnce(BaseHTTPRequestHandler):
    def do_POST(self):
        with self.server.lock:
            first = self.server.first
            self.server.first = False
        self.rfile.read(int(self.headers['Content-Length']))
        if first:
            self.server.finished.wait(3)
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"code":0,"data":{"chunks":[]}}')

    def log_message(self, *args):
        pass


def main():
    with tempfile.TemporaryDirectory() as directory, ThreadingHTTPServer(
        ('127.0.0.1', 0), DelayedOnce
    ) as retrieval, ThreadingHTTPServer(('127.0.0.1', 0), Handler) as gateway:
        retrieval.first = True
        retrieval.lock = threading.Lock()
        retrieval.finished = threading.Event()
        gateway.config = dict(
            tenant_tokens={'synthetic':['demo']}, reviewer_tokens={},
            ragflow_url=f'http://127.0.0.1:{retrieval.server_port}',
            ragflow_token='demo', similarity_threshold=0.15, browser_budget_seconds=0.5,
            evaluation_db_path=str(Path(directory)/'demo.db'))
        for server in (retrieval, gateway):
            threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            result = subprocess.run(['node','-e',BROWSER,f'http://127.0.0.1:{gateway.server_port}'],
                                    timeout=45)
            return result.returncode
        finally:
            retrieval.finished.set()
            gateway.shutdown()
            retrieval.shutdown()


if __name__ == '__main__':
    raise SystemExit(main())
