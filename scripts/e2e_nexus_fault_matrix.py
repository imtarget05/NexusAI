"""Exercise NexusAI provider fallback, breaker persistence, and total outage over HTTP."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


class UpstreamHandler(BaseHTTPRequestHandler):
    primary_failures = 0
    fallback_calls = 0
    force_outage = False
    lock = threading.Lock()

    def log_message(self, *_args):
        pass

    def do_POST(self):
        length = int(self.headers.get('Content-Length', 0))
        payload = json.loads(self.rfile.read(length) or b'{}')
        if self.path == '/api/v1/retrieval':
            body = {'code': 0, 'data': {'chunks': [{
                'id': 'fault-matrix-chunk', 'dataset_id': 'fault-matrix-dataset',
                'document_keyword': 'fare-policy.txt', 'content': 'The fare for booking TR-9001 is 10 USD.',
                'similarity': 0.99,
            }]}}
            self._send(200, body)
            return
        if self.path != '/v1/chat/completions':
            self._send(404, {'error': 'not_found'})
            return
        model = payload.get('model')
        with self.lock:
            if model == 'fault-primary':
                type(self).primary_failures += 1
                fail = True
            else:
                type(self).fallback_calls += 1
                fail = type(self).force_outage
        if fail:
            self._send(503, {'error': 'injected_provider_unavailable'})
            return
        messages = payload.get('messages') or []
        system = str(messages[0].get('content', '')) if messages else ''
        answer = 'SUPPORTED' if system.startswith('Check whether') else 'Fare for TR-9001 is 10 USD [1].'
        self._send(200, {'choices': [{'message': {'content': answer}}],
                    'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15}})

    def _send(self, status: int, body: dict):
        encoded = json.dumps(body).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)


def post(base: str, path: str, payload: dict | None = None):
    body = json.dumps(payload).encode() if payload is not None else None
    request = Request(base + path, data=body, headers={
        'Authorization': 'Bearer fault-matrix-tenant', 'Content-Type': 'application/json'})
    try:
        with urlopen(request, timeout=4) as response:
            return response.status, json.loads(response.read())
    except HTTPError as error:
        return error.code, json.loads(error.read())


def wait_ready(base: str, process: subprocess.Popen) -> bool:
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline and process.poll() is None:
        try:
            status, _ = post(base, '/v1/usage')
            return status == 200
        except Exception:
            time.sleep(0.05)
    return False


def stop(process: subprocess.Popen | None) -> None:
    if process is None or process.poll() is not None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=5)


def main() -> int:
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        gateway_port = probe.getsockname()[1]
    upstream = ThreadingHTTPServer(('127.0.0.1', 0), UpstreamHandler)
    upstream_thread = threading.Thread(target=upstream.serve_forever, daemon=True)
    upstream_thread.start()
    upstream_url = f'http://127.0.0.1:{upstream.server_port}'
    database = ROOT / '.codex-local' / 'fault-matrix-e2e.sqlite3'
    database.parent.mkdir(parents=True, exist_ok=True)
    database.unlink(missing_ok=True)
    base = f'http://127.0.0.1:{gateway_port}'
    env = os.environ | {
        'NEXUSAI_BIND_HOST': '127.0.0.1', 'NEXUSAI_PORT': str(gateway_port),
        'NEXUSAI_EVALUATION_DB': str(database), 'NEXUSAI_RAGFLOW_URL': upstream_url,
        'NEXUSAI_RAGFLOW_TOKEN': 'fault-matrix-unused-token', 'NEXUSAI_OLLAMA_URL': upstream_url,
        'NEXUSAI_OLLAMA_MODEL': 'fault-primary', 'NEXUSAI_MODEL_FALLBACKS': 'fault-primary,fault-fallback',
        'NEXUSAI_TENANT_DATASETS': json.dumps({'fault-matrix-tenant': ['fault-matrix-dataset']}),
        'NEXUSAI_DAILY_TOKEN_BUDGETS': json.dumps({'fault-matrix-tenant': 100000}),
    }
    process = None
    result = {'result': 'FAIL'}
    try:
        process = subprocess.Popen([sys.executable, str(ROOT / 'nexusai_gateway.py')], cwd=ROOT,
                                   env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not wait_ready(base, process):
            raise RuntimeError('gateway_start_failed')
        fallback_statuses = []
        fallback_models = []
        for index in range(3):
            status, body = post(base, '/v1/chat', {'question': 'What is the fare for TR-9001?'})
            fallback_statuses.append(status)
            fallback_models.append(body.get('model'))
        breaker_open_before_restart = UpstreamHandler.primary_failures == 3
        stop(process)
        process = subprocess.Popen([sys.executable, str(ROOT / 'nexusai_gateway.py')], cwd=ROOT,
                                   env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not wait_ready(base, process):
            raise RuntimeError('gateway_restart_failed')
        failures_before = UpstreamHandler.primary_failures
        UpstreamHandler.force_outage = True
        outage_status, outage_body = post(base, '/v1/chat', {'question': 'What is the fare for TR-9001?'})
        breaker_skipped_primary_after_restart = UpstreamHandler.primary_failures == failures_before
        attempts_status, attempts = post(base, '/v1/model-attempts')
        statuses = [item.get('status') for item in attempts.get('attempts', [])]
        result = {
            'result': 'PASS' if all(code == 200 for code in fallback_statuses) and
                      all(model == 'fault-fallback' for model in fallback_models) and breaker_open_before_restart and
                      outage_status == 503 and outage_body.get('error') == 'all_models_unavailable' and
                      breaker_skipped_primary_after_restart and attempts_status == 200 and
                      statuses.count('failed') >= 3 and statuses.count('succeeded') >= 3 and
                      'skipped_open' in statuses else 'FAIL',
            'fallback_http_statuses': fallback_statuses, 'fallback_selected_models': fallback_models,
            'primary_failures_before_restart': failures_before, 'breaker_open_after_restart': breaker_open_before_restart,
            'outage_http_status': outage_status, 'outage_error': outage_body.get('error'),
            'primary_skipped_after_restart': breaker_skipped_primary_after_restart,
            'attempt_status_counts': {status: statuses.count(status) for status in sorted(set(statuses))},
            'fallback_provider_calls': UpstreamHandler.fallback_calls,
        }
    except Exception as error:
        result = {'result': 'FAIL', 'error': type(error).__name__}
    finally:
        stop(process)
        upstream.shutdown()
        upstream.server_close()
        upstream_thread.join(timeout=3)
        database.unlink(missing_ok=True)
    print(json.dumps(result))
    return 0 if result['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
