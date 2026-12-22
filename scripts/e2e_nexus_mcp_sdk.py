"""Exercise the official MCP Python SDK client against the Streamable HTTP server."""
from __future__ import annotations

import asyncio
import json
import socket
import sys
import threading
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import uvicorn
import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nexusai_gateway import decide_approval
from nexusai_mcp import create_mcp_app


async def _call(url: str, token: str, query: str):
    async with httpx.AsyncClient(headers={'Authorization': f'Bearer {token}'}) as client:
        async with streamable_http_client(url, http_client=client) as (read, write, _):
            async with ClientSession(read, write) as session:
                initialized = await session.initialize()
                tools = await session.list_tools()
                search = await session.call_tool('search_knowledge', {'query': query})
                request = await session.call_tool('request_refund', {
                    'order_id': 'order-mcp-sdk-e2e', 'amount_minor': 3210, 'reason': 'SDK transport test'})
                approval = json.loads(request.content[0].text)
                return initialized, tools, search, approval


def main() -> int:
    with TemporaryDirectory() as directory:
        config = {
            'tenant_tokens': {'tenant-a-token': ['dataset-a'], 'tenant-b-token': ['dataset-b']},
            'reviewer_tokens': {},
            'ragflow_token': 'synthetic-upstream-token',
            'ragflow_url': 'http://127.0.0.1:9',
            'similarity_threshold': 0.35,
            'evaluation_db_path': f'{directory}/mcp-sdk.sqlite3',
            'policy_revision': 'sandbox-refund-v1',
        }
        application = create_mcp_app(config)
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(application, log_level='critical'))
        thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                threading.Event().wait(0.01)
            if not server.started:
                raise RuntimeError('MCP SDK server did not start')
            with patch('nexusai_mcp.search_knowledge', return_value=[{
                'document_keyword': 'policy-demo.md', 'dataset_id': 'dataset-a',
                'id': 'chunk-1', 'content': 'Refunds require approval.', 'similarity': 0.91,
            }]) as search_knowledge:
                url = f'http://127.0.0.1:{port}/mcp/'
                async def unauthenticated_request():
                    async with httpx.AsyncClient() as client:
                        return await client.post(url, json={'jsonrpc': '2.0', 'id': 1, 'method': 'initialize',
                                                             'params': {'protocolVersion': '2025-03-26', 'capabilities': {}, 'clientInfo': {'name': 'e2e', 'version': '1'}}})
                unauthorized = asyncio.run(unauthenticated_request())
                initialized, tools, search, approval = asyncio.run(_call(url, 'tenant-a-token', 'refund policy'))
                _, _, tenant_b_search, _ = asyncio.run(_call(url, 'tenant-b-token', 'refund policy'))
            scoped_datasets = [call.args[1]['dataset_ids'] for call in search_knowledge.call_args_list]
            names = {item.name for item in tools.tools}
            approved = decide_approval(approval['id'], 'approve', 0, config, ['dataset-a'], 'reviewer-token')
            async def execute():
                async with httpx.AsyncClient(headers={'Authorization': 'Bearer tenant-a-token'}) as client:
                    async with streamable_http_client(url, http_client=client) as (read, write, _):
                        async with ClientSession(read, write) as session:
                            result = await session.call_tool('execute_refund', {'approval_id': approval['id']})
                            replay = await session.call_tool('execute_refund', {'approval_id': approval['id']})
                            return json.loads(result.content[0].text), json.loads(replay.content[0].text)
            executed, replayed = asyncio.run(execute())
            outcome = {
                'result': 'PASS', 'sdk_protocol_version': initialized.protocolVersion,
                'tool_names': sorted(names), 'search_has_source': 'policy-demo.md' in search.content[0].text,
                'unauthenticated_status': unauthorized.status_code,
                'scope_enforced': scoped_datasets == [['dataset-a'], ['dataset-b']],
                'approval_created': approval['status'] == 'pending',
                'review_status': approved['status'], 'sandbox_execution': executed['status'],
                'replay_same_result': executed == replayed, 'external_provider_called': executed['external_provider_called'],
            }
            if not ({'search_knowledge', 'request_refund', 'execute_refund'} <= names and unauthorized.status_code == 401 and
                    outcome['search_has_source'] and outcome['scope_enforced'] and
                    outcome['approval_created'] and outcome['review_status'] == 'approved' and
                    outcome['sandbox_execution'] == 'sandbox_refund_recorded' and
                    outcome['replay_same_result'] and not outcome['external_provider_called']):
                outcome['result'] = 'FAIL'
                print(json.dumps(outcome))
                return 1
            print(json.dumps(outcome))
            return 0
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            listener.close()


if __name__ == '__main__':
    raise SystemExit(main())
