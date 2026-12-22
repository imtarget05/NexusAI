"""Exercise the official MCP transport against a local read-only CRM contract stub."""
import asyncio
import json
import socket
import sqlite3
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from tempfile import TemporaryDirectory
from pathlib import Path
import sys

import httpx
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nexusai_mcp import create_mcp_app


class CRMStub(BaseHTTPRequestHandler):
    methods = []
    scopes = []

    def do_GET(self):
        type(self).methods.append('GET')
        type(self).scopes.append(self.headers.get('X-NexusAI-Tenant-Scope'))
        customer_id = self.path.rsplit('/', 1)[-1]
        if customer_id == 'unauthorized':
            self.send_response(401)
            self.end_headers()
            return
        payload = {'api_version': 'wrong-version' if customer_id == 'bad-contract' else '2025-01',
                   'data': {'id': customer_id, 'display_name': 'Synthetic CRM Customer', 'status': 'active'}}
        raw = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        type(self).methods.append('POST')
        self.send_response(405)
        self.end_headers()

    def log_message(self, *_args):
        pass


async def call_tool(url: str, token: str, customer_id: str):
    async with httpx.AsyncClient(headers={'Authorization': f'Bearer {token}'}) as client:
        async with streamable_http_client(url, http_client=client) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await session.call_tool('lookup_crm_customer', {'customer_id': customer_id})


def main() -> int:
    CRMStub.methods.clear()
    CRMStub.scopes.clear()
    crm_server = ThreadingHTTPServer(('127.0.0.1', 0), CRMStub)
    crm_thread = threading.Thread(target=crm_server.serve_forever, daemon=True)
    crm_thread.start()
    with TemporaryDirectory(prefix='nexus-crm-e2e-') as directory:
        db_path = str(Path(directory) / 'audit.sqlite3')
        config = {'tenant_tokens': {'tenant-a-token': ['dataset-a'], 'tenant-b-token': ['dataset-b'],
                                    'tenant-c-token': ['dataset-c']},
                  'reviewer_tokens': {}, 'ragflow_token': 'synthetic-ragflow-token',
                  'ragflow_url': 'http://127.0.0.1:9', 'similarity_threshold': 0.35,
                  'evaluation_db_path': db_path, 'policy_revision': 'sandbox-refund-v1',
                  'crm_url': f'http://127.0.0.1:{crm_server.server_port}', 'crm_token': 'synthetic-crm-token',
                  'crm_dataset_scopes': {'dataset-a': 'crm-tenant-a', 'dataset-b': 'crm-tenant-b'}}
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(create_mcp_app(config), log_level='critical'))
        thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                threading.Event().wait(0.01)
            if not server.started:
                raise RuntimeError('MCP server did not start')
            url = f'http://127.0.0.1:{port}/mcp/'
            success = asyncio.run(call_tool(url, 'tenant-a-token', 'customer-123'))
            unauthorized = asyncio.run(call_tool(url, 'tenant-a-token', 'unauthorized'))
            mismatch = asyncio.run(call_tool(url, 'tenant-b-token', 'bad-contract'))
            unconfigured_scope = asyncio.run(call_tool(url, 'tenant-c-token', 'customer-123'))
            with sqlite3.connect(db_path) as db:
                audit = db.execute('SELECT outcome,status_code FROM connector_audit ORDER BY rowid').fetchall()
            good = (not success.isError and 'Synthetic CRM Customer' in success.content[0].text
                    and unauthorized.isError and 'crm_unauthorized' in unauthorized.content[0].text
                    and mismatch.isError and 'crm_contract_mismatch' in mismatch.content[0].text
                    and unconfigured_scope.isError and 'crm_scope_not_configured' in unconfigured_scope.content[0].text
                    and CRMStub.methods == ['GET', 'GET', 'GET']
                    and CRMStub.scopes == ['["crm-tenant-a"]', '["crm-tenant-a"]', '["crm-tenant-b"]']
                    and audit == [('success', 200), ('crm_unauthorized', 401),
                                  ('crm_contract_mismatch', 502), ('crm_scope_not_configured', 403)])
            output = {'result': 'PASS' if good else 'FAIL', 'read_only_methods': CRMStub.methods,
                      'server_scoped_tenant_headers': CRMStub.scopes, 'audit_outcomes': audit,
                      'unauthorized_fails_closed': unauthorized.isError,
                      'contract_mismatch_fails_closed': mismatch.isError,
                      'unconfigured_tenant_scope_denied_without_upstream_call': unconfigured_scope.isError}
            print(json.dumps(output, sort_keys=True))
            return 0 if good else 1
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            listener.close()
            crm_server.shutdown()
            crm_server.server_close()
            crm_thread.join(timeout=2)


if __name__ == '__main__':
    raise SystemExit(main())
