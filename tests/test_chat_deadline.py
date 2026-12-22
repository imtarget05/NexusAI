"""Exercise timeout and subsequent recovery across real loopback HTTP sockets."""
import json
import tempfile
import threading
import time
import unittest
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from nexusai_gateway import Handler


class Retrieval(BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers['Content-Length']))
        if self.server.slow:
            time.sleep(1.5)
        try:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"code":0,"data":{"chunks":[]}}')
        except (BrokenPipeError, ConnectionResetError):
            pass

    def log_message(self, *args):
        pass


class BrowserDeadlineTests(unittest.TestCase):
    def test_stalled_retrieval_is_bounded_and_recovery_is_request_scoped(self):
        with tempfile.TemporaryDirectory() as directory, ThreadingHTTPServer(
            ('127.0.0.1', 0), Retrieval
        ) as retrieval, ThreadingHTTPServer(('127.0.0.1', 0), Handler) as gateway:
            retrieval.slow = True
            gateway.config = dict(
                tenant_tokens={'synthetic':['demo']}, reviewer_tokens={},
                ragflow_url=f'http://127.0.0.1:{retrieval.server_port}',
                ragflow_token='demo', similarity_threshold=0.15, browser_budget_seconds=0.25,
                evaluation_db_path=str(Path(directory)/'demo.db'))
            for server in (retrieval, gateway):
                threading.Thread(target=server.serve_forever, daemon=True).start()

            def ask():
                conn = HTTPConnection('127.0.0.1',gateway.server_port,timeout=3)
                try:
                    conn.request('POST','/v1/chat',json.dumps({'question':'synthetic fare'}),
                                 {'Authorization':'Bearer synthetic','X-Nexus-Client':'web'})
                    response = conn.getresponse()
                    return response.status, json.loads(response.read())
                finally:
                    conn.close()
            try:
                start = time.monotonic()
                status, body = ask()
                self.assertEqual(status, 504)
                self.assertLess(time.monotonic()-start, 1.3)
                self.assertEqual(body['error'],'chat_deadline_exceeded')
                self.assertTrue(body['trace_id'])
                self.assertNotIn('deadline',gateway.config)
                retrieval.slow = False
                status, next_body = ask()
                self.assertEqual(status, 200)
                self.assertTrue(next_body['abstained'])
                self.assertNotEqual(body['trace_id'],next_body['trace_id'])
            finally:
                gateway.shutdown()
                retrieval.shutdown()
