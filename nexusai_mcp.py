"""Official MCP Python SDK server for NexusAI tools over Streamable HTTP."""
from __future__ import annotations

import contextvars
import hashlib
import json
import math
import os
import time
from contextlib import asynccontextmanager
from typing import Any

import uvicorn
from mcp.server.fastmcp import Context, FastMCP
from starlette.applications import Starlette
from starlette.responses import JSONResponse
from starlette.routing import Mount

from nexusai_connectors import (
    ConnectorError,
    ConnectorSettings,
    CRMAdapter,
    record_connector_audit,
)
from nexusai_gateway import (
    MAX_QUESTION,
    create_approval,
    execute_approval,
    parse_similarity_threshold,
    resolve_dataset_scope,
    search_knowledge,
)

_presented_token: contextvars.ContextVar[str] = contextvars.ContextVar('nexusai_mcp_token', default='')


class BearerScopeMiddleware:
    """Require a configured token before the SDK handles any HTTP request."""

    def __init__(self, app: Any, config: dict):
        self.app = app
        self.config = config

    async def __call__(self, scope: dict, receive: Any, send: Any) -> None:
        if scope['type'] != 'http':
            await self.app(scope, receive, send)
            return
        headers = {key.lower(): value for key, value in scope.get('headers', [])}
        authorization = headers.get(b'authorization', b'').decode('latin-1')
        tenant_scope = resolve_dataset_scope(authorization, self.config['tenant_tokens'])
        reviewer_scope = resolve_dataset_scope(authorization, self.config.get('reviewer_tokens', {}))
        if not tenant_scope and not reviewer_scope:
            response = JSONResponse({'error': 'unauthorized'}, status_code=401,
                                    headers={'WWW-Authenticate': 'Bearer', 'Cache-Control': 'no-store'})
            await response(scope, receive, send)
            return
        token = authorization[len('Bearer '):]
        context_token = _presented_token.set(token)
        try:
            await self.app(scope, receive, send)
        finally:
            _presented_token.reset(context_token)


def create_mcp_app(config: dict) -> Starlette:
    server = FastMCP('NexusAI Knowledge Tools', stateless_http=True, json_response=True,
                     instructions='Tenant-scoped knowledge search and reviewer-gated sandbox refund requests.')
    crm = CRMAdapter(ConnectorSettings(
        base_url=config.get('crm_url', ''), bearer_token=config.get('crm_token', ''),
        api_version=config.get('crm_api_version', '2025-01'),
        timeout_seconds=float(config.get('crm_timeout_seconds', 3)),
        requests_per_minute=int(config.get('crm_requests_per_minute', 30)),
        failure_threshold=int(config.get('crm_failure_threshold', 3)),
        cooldown_seconds=float(config.get('crm_cooldown_seconds', 20)),
    ))

    @server.tool(name='search_knowledge')
    def search_knowledge_tool(query: str, ctx: Context) -> dict:
        """Search only the knowledge datasets assigned to the authenticated tenant."""
        if not query.strip() or len(query) > MAX_QUESTION:
            raise ValueError('query_must_be_1_to_2000_characters')
        token = _presented_token.get()
        dataset_ids = resolve_dataset_scope(f'Bearer {token}', config['tenant_tokens'])
        if not dataset_ids:
            raise PermissionError('tenant_scope_required')
        scoped = {**config, 'dataset_ids': dataset_ids}
        chunks = search_knowledge(query, scoped)
        return {'results': [{'document': item.get('document_keyword'), 'dataset_id': item.get('dataset_id'),
                            'chunk_id': item.get('id'), 'content': item.get('content', '')[:6000],
                            'similarity': item.get('similarity')} for item in chunks[:10] if isinstance(item, dict)]}

    @server.tool()
    def request_refund(order_id: str, amount_minor: int, reason: str, ctx: Context) -> dict:
        """Create a durable human approval request for a sandbox refund; never move money."""
        token = _presented_token.get()
        dataset_ids = resolve_dataset_scope(f'Bearer {token}', config['tenant_tokens'])
        if not dataset_ids:
            raise PermissionError('tenant_scope_required')
        approval = create_approval({'order_id': order_id, 'amount_minor': amount_minor, 'reason': reason},
                                   config, dataset_ids, token)
        return approval

    @server.tool()
    def execute_refund(approval_id: str, ctx: Context) -> dict:
        """Execute an approved sandbox refund once and replay its durable result."""
        token = _presented_token.get()
        dataset_ids = resolve_dataset_scope(f'Bearer {token}', config['tenant_tokens'])
        if not dataset_ids:
            raise PermissionError('tenant_scope_required')
        result = execute_approval(approval_id, config, dataset_ids, token)
        if result is None:
            raise ValueError('approval_not_found')
        return result

    @server.tool()
    def lookup_crm_customer(customer_id: str, ctx: Context) -> dict:
        """Read a customer profile from the configured versioned CRM sandbox; no mutations."""
        token = _presented_token.get()
        dataset_ids = resolve_dataset_scope(f'Bearer {token}', config['tenant_tokens'])
        if not dataset_ids:
            raise PermissionError('tenant_scope_required')
        started = time.perf_counter()
        try:
            crm_scope_map = config.get('crm_dataset_scopes', {})
            crm_scopes = [crm_scope_map[dataset_id] for dataset_id in dataset_ids if dataset_id in crm_scope_map]
            if not crm_scopes:
                raise ConnectorError('crm_scope_not_configured', 403)
            result = crm.lookup_customer(customer_id, hashlib.sha256(token.encode()).hexdigest(), crm_scopes)
            elapsed = round((time.perf_counter() - started) * 1000, 3)
            request_id = record_connector_audit(config, token, 'success', 200, elapsed)
            return {'request_id': request_id, **result}
        except ConnectorError as error:
            elapsed = round((time.perf_counter() - started) * 1000, 3)
            record_connector_audit(config, token, error.code, error.status_code, elapsed)
            raise ValueError(error.code) from None

    server.settings.streamable_http_path = '/'
    @asynccontextmanager
    async def lifespan(_app: Starlette):
        async with server.session_manager.run():
            yield

    mounted = Starlette(routes=[Mount('/mcp', app=server.streamable_http_app())], lifespan=lifespan)
    return BearerScopeMiddleware(mounted, config)


def main() -> None:
    tokens = json.loads(os.environ.get('NEXUSAI_TENANT_DATASETS', '{}'))
    reviewers = json.loads(os.environ.get('NEXUSAI_REVIEWER_TOKENS', '{}'))
    crm_scopes = json.loads(os.environ.get('NEXUSAI_CRM_DATASET_SCOPES', '{}'))
    if not isinstance(tokens, dict) or not tokens:
        raise SystemExit('NEXUSAI_TENANT_DATASETS must map bearer tokens to dataset ID lists')
    if not isinstance(reviewers, dict):
        raise SystemExit('NEXUSAI_REVIEWER_TOKENS must map reviewer tokens to dataset ID lists')
    if not isinstance(crm_scopes, dict) or any(not isinstance(key, str) or not isinstance(value, str) or not value
                                               for key, value in crm_scopes.items()):
        raise SystemExit('NEXUSAI_CRM_DATASET_SCOPES must map dataset IDs to CRM scope IDs')
    if not os.environ.get('NEXUSAI_RAGFLOW_TOKEN'):
        raise SystemExit('NEXUSAI_RAGFLOW_TOKEN is required')
    try:
        similarity_threshold = parse_similarity_threshold(os.getenv('NEXUSAI_SIMILARITY_THRESHOLD', '0.15'))
    except ValueError as error:
        raise SystemExit('NEXUSAI_SIMILARITY_THRESHOLD must be a finite number from 0 to 1') from error
    try:
        crm_timeout_seconds = float(os.getenv('NEXUSAI_CRM_TIMEOUT_SECONDS', '3'))
        crm_requests_per_minute = int(os.getenv('NEXUSAI_CRM_REQUESTS_PER_MINUTE', '30'))
    except ValueError as error:
        raise SystemExit('CRM timeout and request limit must be finite positive values') from error
    if (not math.isfinite(crm_timeout_seconds) or crm_timeout_seconds <= 0
            or crm_requests_per_minute <= 0):
        raise SystemExit('CRM timeout and request limit must be finite positive values')
    config = {
        'tenant_tokens': tokens,
        'reviewer_tokens': reviewers,
        'ragflow_token': os.environ['NEXUSAI_RAGFLOW_TOKEN'],
        'ragflow_url': os.getenv('NEXUSAI_RAGFLOW_URL', 'http://127.0.0.1:9388'),
        'similarity_threshold': similarity_threshold,
        'evaluation_db_path': os.getenv('NEXUSAI_EVALUATION_DB', '.codex-local/nexusai-evaluations.sqlite3'),
        'policy_revision': os.getenv('NEXUSAI_APPROVAL_POLICY_REVISION', 'sandbox-refund-v1'),
        'crm_url': os.getenv('NEXUSAI_CRM_URL', ''),
        'crm_token': os.getenv('NEXUSAI_CRM_TOKEN', ''),
        'crm_api_version': os.getenv('NEXUSAI_CRM_API_VERSION', '2025-01'),
        'crm_dataset_scopes': crm_scopes,
        'crm_timeout_seconds': crm_timeout_seconds,
        'crm_requests_per_minute': crm_requests_per_minute,
    }
    app = create_mcp_app(config)
    uvicorn.run(app, host=os.getenv('NEXUSAI_BIND_HOST', '127.0.0.1'),
                port=int(os.getenv('NEXUSAI_MCP_PORT', '6792')), log_level='info')


if __name__ == '__main__':
    main()
