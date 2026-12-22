"""Versioned, read-only ERP/CRM sandbox adapter with bounded failure handling."""
from __future__ import annotations

import hashlib
import json
import math
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class ConnectorError(RuntimeError):
    def __init__(self, code: str, status_code: int | None = None):
        super().__init__(code)
        self.code = code
        self.status_code = status_code


class _SameOriginRedirectHandler(HTTPRedirectHandler):
    """Keep credential-bearing CRM requests on their configured origin."""

    @staticmethod
    def _origin(url: str) -> tuple[str, str, int]:
        try:
            parsed = urlsplit(url)
            port = parsed.port or (443 if parsed.scheme.lower() == 'https' else 80)
        except (TypeError, ValueError) as error:
            raise URLError('crm_upstream_url_invalid') from error
        if (parsed.scheme.lower() not in {'http', 'https'} or not parsed.hostname
                or parsed.username is not None or parsed.password is not None
                or not 1 <= port <= 65535):
            raise URLError('crm_upstream_url_invalid')
        return parsed.scheme.lower(), parsed.hostname.lower(), port

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if self._origin(req.full_url) != self._origin(newurl):
            raise URLError('crm_redirect_origin_changed')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _open_crm_request(request: Request, timeout: float):
    _SameOriginRedirectHandler._origin(request.full_url)
    return build_opener(_SameOriginRedirectHandler).open(request, timeout=timeout)


@dataclass
class ConnectorSettings:
    base_url: str
    bearer_token: str
    api_version: str = '2025-01'
    timeout_seconds: float = 3.0
    requests_per_minute: int = 30
    failure_threshold: int = 3
    cooldown_seconds: float = 20.0


class CRMAdapter:
    """GET-only CRM contract adapter; secrets and customer data never enter logs."""

    def __init__(self, settings: ConnectorSettings):
        if (not math.isfinite(settings.timeout_seconds) or settings.timeout_seconds <= 0
                or type(settings.requests_per_minute) is not int or settings.requests_per_minute <= 0
                or type(settings.failure_threshold) is not int or settings.failure_threshold <= 0
                or not math.isfinite(settings.cooldown_seconds) or settings.cooldown_seconds <= 0):
            raise ValueError('crm_limits_must_be_finite_and_positive')
        self.settings = settings
        self._lock = threading.Lock()
        self._requests: dict[str, deque[float]] = {}
        self._failures = 0
        self._opened_at: float | None = None

    def _check_limits(self, tenant_hash: str) -> None:
        now = time.monotonic()
        with self._lock:
            if self._opened_at is not None:
                if now - self._opened_at < self.settings.cooldown_seconds:
                    raise ConnectorError('connector_circuit_open', 503)
                self._opened_at = None
                self._failures = 0
            requests = self._requests.setdefault(tenant_hash, deque())
            while requests and now - requests[0] >= 60:
                requests.popleft()
            if len(requests) >= self.settings.requests_per_minute:
                raise ConnectorError('connector_rate_limited', 429)
            requests.append(now)

    def _failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._failures >= self.settings.failure_threshold:
                self._opened_at = time.monotonic()

    def _success(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_at = None

    def lookup_customer(self, customer_id: str, tenant_hash: str, tenant_scope: list[str]) -> dict:
        if not self.settings.base_url or not self.settings.bearer_token:
            raise ConnectorError('crm_connector_not_configured', 503)
        if not isinstance(customer_id, str) or not customer_id.strip() or len(customer_id) > 120:
            raise ConnectorError('invalid_customer_id', 422)
        self._check_limits(tenant_hash)
        url = f"{self.settings.base_url.rstrip('/')}/v1/customers/{quote(customer_id, safe='')}"
        request = Request(url, headers={
            'Accept': 'application/json',
            'Authorization': f'Bearer {self.settings.bearer_token}',
            'X-API-Version': self.settings.api_version,
            'X-NexusAI-Tenant-Scope': json.dumps(tenant_scope, separators=(',', ':')),
        })
        try:
            with _open_crm_request(request, timeout=self.settings.timeout_seconds) as response:
                status = response.status
                payload = json.loads(response.read(64 * 1024))
        except HTTPError as error:
            if error.code == 401:
                raise ConnectorError('crm_unauthorized', 401) from None
            self._failure()
            raise ConnectorError('crm_upstream_rejected', error.code) from None
        except (URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError):
            self._failure()
            raise ConnectorError('crm_upstream_unavailable', 502) from None
        if status != 200 or not self._valid_customer(payload, customer_id, self.settings.api_version):
            self._failure()
            raise ConnectorError('crm_contract_mismatch', 502)
        self._success()
        customer = payload['data']
        return {'connector': 'crm', 'api_version': self.settings.api_version,
                'customer': {'id': customer['id'], 'display_name': customer['display_name'],
                             'status': customer['status']}}

    @staticmethod
    def _valid_customer(payload: object, requested_id: str, expected_version: str) -> bool:
        if not isinstance(payload, dict) or set(payload) != {'data', 'api_version'}:
            return False
        if payload.get('api_version') != expected_version or not isinstance(payload.get('data'), dict):
            return False
        data = payload['data']
        return (set(data) == {'id', 'display_name', 'status'} and data.get('id') == requested_id
                and isinstance(data.get('display_name'), str) and 1 <= len(data['display_name']) <= 200
                and data.get('status') in {'active', 'inactive', 'review'})


def record_connector_audit(config: dict, tenant_token: str, outcome: str, status_code: int | None,
                           latency_ms: float | None = None) -> str:
    """Persist metadata-only audit; never store customer ID, credentials, or response payload."""
    from nexusai_gateway import _evaluation_database
    request_id = str(uuid.uuid4())
    tenant_hash = hashlib.sha256(tenant_token.encode()).hexdigest()
    with _evaluation_database(config) as db:
        db.execute('''CREATE TABLE IF NOT EXISTS connector_audit (
            id TEXT PRIMARY KEY, tenant_hash TEXT NOT NULL, connector TEXT NOT NULL,
            operation TEXT NOT NULL, outcome TEXT NOT NULL, status_code INTEGER,
            latency_ms REAL, created_at TEXT NOT NULL
        )''')
        columns = {row[1] for row in db.execute('PRAGMA table_info(connector_audit)').fetchall()}
        if 'latency_ms' not in columns:
            db.execute('ALTER TABLE connector_audit ADD COLUMN latency_ms REAL')
        db.execute('''INSERT INTO connector_audit
                   (id,tenant_hash,connector,operation,outcome,status_code,latency_ms,created_at)
                   VALUES(?,?,?,?,?,?,?,?)''',
                   (request_id, tenant_hash, 'crm', 'lookup_customer', outcome, status_code, latency_ms,
                    time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())))
    return request_id
