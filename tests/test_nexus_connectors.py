import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from nexusai_connectors import CRMAdapter, ConnectorError, ConnectorSettings, record_connector_audit


class CRMContractHandler(BaseHTTPRequestHandler):
    requests = []

    def do_GET(self):
        type(self).requests.append((self.path, dict(self.headers)))
        if self.path.endswith('/unauthorized'):
            self.send_response(401)
            self.end_headers()
            return
        if self.path.endswith('/unavailable'):
            self.send_response(503)
            self.end_headers()
            return
        version = 'wrong-version' if self.path.endswith('/bad-contract') else '2025-01'
        customer_id = self.path.rsplit('/', 1)[-1]
        payload = {'api_version': version, 'data': {'id': customer_id,
                   'display_name': 'Synthetic Customer', 'status': 'active'}}
        raw = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        self.send_response(405)
        self.end_headers()

    def log_message(self, *_args):
        pass


class CRMAdapterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(('127.0.0.1', 0), CRMContractHandler)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=2)

    def adapter(self, **settings):
        return CRMAdapter(ConnectorSettings(
            base_url=f'http://127.0.0.1:{self.server.server_port}', bearer_token='synthetic-secret', **settings))

    def test_versioned_lookup_forwards_server_owned_tenant_scope(self):
        CRMContractHandler.requests.clear()
        result = self.adapter().lookup_customer('customer-123', 'tenant-hash', ['dataset-a'])
        self.assertEqual(result['api_version'], '2025-01')
        self.assertEqual(result['customer']['id'], 'customer-123')
        path, headers = CRMContractHandler.requests[-1]
        headers = {key.lower(): value for key, value in headers.items()}
        self.assertEqual(path, '/v1/customers/customer-123')
        self.assertEqual(headers['x-api-version'], '2025-01')
        self.assertEqual(headers['x-nexusai-tenant-scope'], '["dataset-a"]')
        self.assertEqual(headers['authorization'], 'Bearer synthetic-secret')

    def test_unauthorized_is_not_retried_and_contract_mismatch_fails_closed(self):
        CRMContractHandler.requests.clear()
        adapter = self.adapter()
        with self.assertRaises(ConnectorError) as unauthorized:
            adapter.lookup_customer('unauthorized', 'tenant-hash', ['dataset-a'])
        self.assertEqual(unauthorized.exception.code, 'crm_unauthorized')
        self.assertEqual(len(CRMContractHandler.requests), 1)
        with self.assertRaises(ConnectorError) as mismatch:
            adapter.lookup_customer('bad-contract', 'tenant-hash', ['dataset-a'])
        self.assertEqual(mismatch.exception.code, 'crm_contract_mismatch')

    def test_repeated_upstream_errors_open_breaker_and_rate_limit_is_per_tenant(self):
        adapter = self.adapter(failure_threshold=2, requests_per_minute=10)
        for _ in range(2):
            with self.assertRaises(ConnectorError):
                adapter.lookup_customer('unavailable', 'tenant-hash', ['dataset-a'])
        with self.assertRaises(ConnectorError) as opened:
            adapter.lookup_customer('customer-123', 'tenant-hash', ['dataset-a'])
        self.assertEqual(opened.exception.code, 'connector_circuit_open')
        limited = self.adapter(requests_per_minute=1)
        limited.lookup_customer('customer-123', 'tenant-hash', ['dataset-a'])
        with self.assertRaises(ConnectorError) as rate:
            limited.lookup_customer('customer-456', 'tenant-hash', ['dataset-a'])
        self.assertEqual(rate.exception.code, 'connector_rate_limited')

    def test_audit_contains_metadata_without_customer_identifier_or_secret(self):
        with TemporaryDirectory() as directory:
            path = f'{directory}/audit.sqlite'
            request_id = record_connector_audit({'evaluation_db_path': path}, 'tenant-token', 'success', 200, 12.3)
            import sqlite3
            with sqlite3.connect(path) as db:
                row = db.execute('SELECT * FROM connector_audit WHERE id=?', (request_id,)).fetchone()
            self.assertEqual(row[2:6], ('crm', 'lookup_customer', 'success', 200))
            self.assertEqual(row[6], 12.3)
            self.assertNotIn('tenant-token', repr(row))


if __name__ == '__main__':
    unittest.main()
