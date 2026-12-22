"""Verify revisioned document grants and revocation before RAGFlow retrieval."""
from __future__ import annotations

import json
import sys
import sqlite3
import threading
from pathlib import Path
from http.server import ThreadingHTTPServer
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nexusai_gateway import Handler


def request(base: str, path: str, method: str, payload: dict | None = None, token: str | None = None):
    headers = {'Content-Type': 'application/json'}
    if token:
        headers['Authorization'] = f'Bearer {token}'
    data = json.dumps(payload).encode() if payload is not None else None
    try:
        response = urlopen(Request(base + path, data=data, headers=headers, method=method), timeout=30)
        return response.status, json.loads(response.read())
    except HTTPError as error:
        return error.code, json.loads(error.read())


def main() -> int:
    with TemporaryDirectory() as directory:
        config = {
            'tenant_tokens': {'tenant-a-secret': ['dataset-shared'], 'tenant-b-secret': ['dataset-shared']},
            'reviewer_tokens': {},
            'principal_tokens': {'tenant-a': 'tenant-a-secret', 'tenant-b': 'tenant-b-secret'},
            'acl_admin_tokens': {'acl-admin-secret': ['kb:admin']},
            'ragflow_token': 'ragflow-test-secret', 'ragflow_url': 'http://ragflow.invalid',
            'ollama_url': 'http://ollama.invalid', 'ollama_model': 'synthetic',
            'similarity_threshold': 0.35, 'evaluation_db_path': f'{directory}/acl.sqlite3',
        }
        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        server.config = config
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f'http://127.0.0.1:{server.server_address[1]}'
        seen_document_filters: list[list[str]] = []

        def upstream(url: str, payload: dict, token: str | None = None, timeout: int = 120):
            if url.endswith('/api/v1/retrieval'):
                document_ids = payload.get('document_ids') or []
                seen_document_filters.append(document_ids)
                chunks = ([{'id': 'chunk-1', 'document_id': 'doc-1', 'document_keyword': 'restricted.md',
                            'dataset_id': 'dataset-shared', 'content': 'Fare is 5,000 VND.', 'similarity': 0.9}]
                          if 'doc-1' in document_ids else [])
                return {'code': 0, 'data': {'chunks': chunks}}
            if payload.get('messages', [{}])[0].get('content', '').startswith('Check whether every factual claim'):
                return {'choices': [{'message': {'content': 'SUPPORTED'}}]}
            return {'choices': [{'message': {'content': 'The fare is 5,000 VND [1].'}}]}

        try:
            with patch('nexusai_gateway._get_json', return_value={'code': 0, 'data': {'docs': [{'id': 'doc-1'}]}}), \
                 patch('nexusai_gateway._post_json', side_effect=upstream):
                unauth = request(base, '/v1/documents/doc-1/acl', 'PUT',
                                 {'dataset_id': 'dataset-shared', 'principals': ['tenant-a'], 'expected_revision': 0})[0]
                first_status, first = request(base, '/v1/documents/doc-1/acl', 'PUT',
                                              {'dataset_id': 'dataset-shared', 'principals': ['tenant-a'], 'expected_revision': 0}, 'acl-admin-secret')
                stale_status, _ = request(base, '/v1/documents/doc-1/acl', 'PUT',
                                          {'dataset_id': 'dataset-shared', 'principals': ['tenant-b'], 'expected_revision': 0}, 'acl-admin-secret')
                guessed_status, _ = request(base, '/v1/documents/doc-guessed/acl', 'PUT',
                                            {'dataset_id': 'dataset-shared', 'principals': ['tenant-a'], 'expected_revision': 0}, 'acl-admin-secret')
                tenant_a_status, tenant_a = request(base, '/v1/chat', 'POST', {'question': 'fare'}, 'tenant-a-secret')
                tenant_b_status, tenant_b = request(base, '/v1/chat', 'POST', {'question': 'fare'}, 'tenant-b-secret')
                revoke_status, revoked = request(base, '/v1/documents/doc-1/acl', 'PUT',
                    {'dataset_id': 'dataset-shared', 'principals': [], 'expected_revision': 1}, 'acl-admin-secret')
                revoked_status, revoked_answer = request(base, '/v1/chat', 'POST', {'question': 'fare'}, 'tenant-a-secret')
            db = sqlite3.connect(config['evaluation_db_path'])
            try:
                audit_count = db.execute('SELECT count(*) FROM document_acl_audit').fetchone()[0]
                stored = db.execute('SELECT principal_hashes_json,updated_by_hash FROM document_acls WHERE document_id=?', ('doc-1',)).fetchone()
            finally:
                db.close()
            result = {
                'result': 'PASS', 'unauthenticated_admin_status': unauth, 'grant_status': first_status,
                'grant_revision': first.get('revision'), 'stale_revision_status': stale_status,
                'guessed_document_status': guessed_status,
                'tenant_a_status': tenant_a_status, 'tenant_a_citation_count': len(tenant_a.get('citations', [])),
                'tenant_b_status': tenant_b_status, 'tenant_b_citation_count': len(tenant_b.get('citations', [])),
                'document_filter_before_revoke': seen_document_filters[0] if seen_document_filters else None,
                'revoke_status': revoke_status, 'revoke_revision': revoked.get('revision'),
                'revoked_tenant_citation_count': len(revoked_answer.get('citations', [])),
                'audit_rows': audit_count,
                'raw_tokens_absent_from_acl_db': all(secret not in json.dumps(stored) for secret in ('tenant-a-secret', 'tenant-b-secret', 'acl-admin-secret')),
            }
            if not (unauth == 403 and first_status == 200 and first.get('revision') == 1 and stale_status == 409 and guessed_status == 422 and
                    tenant_a_status == 200 and len(tenant_a.get('citations', [])) == 1 and tenant_b_status == 200 and
                    not tenant_b.get('citations') and seen_document_filters == [['doc-1']] and revoke_status == 200 and
                    revoked.get('revision') == 2 and not revoked_answer.get('citations') and audit_count == 2 and
                    result['raw_tokens_absent_from_acl_db']):
                result['result'] = 'FAIL'
                print(json.dumps(result))
                return 1
            print(json.dumps(result))
            return 0
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)


if __name__ == '__main__':
    raise SystemExit(main())
