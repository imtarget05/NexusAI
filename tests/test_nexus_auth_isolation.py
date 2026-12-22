"""In-process authorization tests with synthetic temporary SQLite only."""
import hashlib
import io
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from nexusai_gateway import Handler, _evaluation_database


def request_handler(path, config, authorization='', body=None):
    handler = Handler.__new__(Handler)
    handler.path = path
    handler.headers = {'Authorization': authorization}
    raw_body = json.dumps(body).encode() if body is not None else b''
    handler.headers['Content-Length'] = str(len(raw_body))
    handler.rfile = io.BytesIO(raw_body)
    handler.wfile = io.BytesIO()
    handler.server = SimpleNamespace(config=config)
    handler.send_response = Mock()
    handler.send_header = Mock()
    handler.end_headers = Mock()
    return handler


def response(handler):
    return handler.send_response.call_args.args[0], json.loads(handler.wfile.getvalue())


class GatewayAuthorizationIsolationTests(unittest.TestCase):
    def setUp(self):
        self.config = {
            'tenant_tokens': {
                'tenant-a-token': ['dataset-a'],
                'tenant-b-token': ['dataset-b'],
            },
            'reviewer_tokens': {'reviewer-b-token': ['dataset-b']},
            'acl_admin_tokens': {'acl-admin-token': ['kb:admin']},
        }

    def test_document_read_forwards_only_the_authenticated_tenant_scope(self):
        handler = request_handler('/v1/documents/doc-a', self.config, 'Bearer tenant-a-token')
        with patch('nexusai_gateway.get_ingested_document', return_value=None) as get_document:
            Handler.do_GET(handler)
        self.assertEqual(response(handler), (404, {'error': 'document_not_found'}))
        get_document.assert_called_once()
        args = get_document.call_args.args
        self.assertEqual(args[0], 'doc-a')
        self.assertEqual(args[1]['dataset_ids'], ['dataset-a'])
        self.assertEqual(args[2], 'tenant-a-token')

    def test_document_read_rejects_missing_or_invalid_bearer_before_lookup(self):
        for authorization in ('', 'Bearer unknown-token', 'bearer tenant-a-token'):
            with self.subTest(authorization=authorization):
                handler = request_handler('/v1/documents/doc-a', self.config, authorization)
                with patch('nexusai_gateway.get_ingested_document') as get_document:
                    Handler.do_GET(handler)
                self.assertEqual(response(handler), (401, {'error': 'unauthorized'}))
                get_document.assert_not_called()

    def test_document_status_storage_failures_return_generic_error(self):
        failures = (
            sqlite3.OperationalError('synthetic database detail'),
            PermissionError('synthetic filesystem detail'),
        )
        for failure in failures:
            with self.subTest(error=type(failure).__name__):
                handler = request_handler('/v1/documents/doc-a', self.config,
                                          'Bearer tenant-a-token')
                with patch('nexusai_gateway.get_ingested_document', side_effect=failure):
                    Handler.do_GET(handler)
                status, body = response(handler)
                self.assertEqual((status, body), (502, {'error': 'document_status_unavailable'}))
                self.assertNotIn('detail', json.dumps(body))

    def test_evaluation_read_storage_failures_return_generic_error(self):
        failures = (
            sqlite3.OperationalError('synthetic database detail'),
            PermissionError('synthetic filesystem detail'),
        )
        for failure in failures:
            with self.subTest(error=type(failure).__name__):
                handler = request_handler('/v1/evaluations/synthetic-evaluation', self.config,
                                          'Bearer tenant-a-token')
                with patch('nexusai_gateway.get_evaluation', side_effect=failure):
                    Handler.do_GET(handler)
                status, body = response(handler)
                self.assertEqual((status, body), (502, {'error': 'evaluation_unavailable'}))
                self.assertNotIn('detail', json.dumps(body))

    def test_cross_tenant_document_and_unknown_id_are_indistinguishable_before_upstream(self):
        with tempfile.TemporaryDirectory(prefix='nexusai-document-scope-') as directory:
            config = {
                **self.config,
                'evaluation_db_path': str(Path(directory) / 'synthetic.sqlite3'),
                'ragflow_url': 'http://unused.invalid',
                'ragflow_token': 'synthetic-ragflow-token',
            }
            owner_hash = hashlib.sha256(b'tenant-a-token').hexdigest()
            with _evaluation_database(config) as db:
                db.execute('''INSERT INTO document_ingestion_requests
                    (tenant_hash,idempotency_key,request_hash,dataset_id,document_id,document_name,status,
                     created_at,updated_at,classification,job_id,version_id,content_sha256,acl_fingerprint,reused)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                           (owner_hash, 'synthetic-key', 'synthetic-request-hash', 'dataset-a',
                            'synthetic-doc-a', 'synthetic.txt', 'queued', 'fixture', 'fixture',
                            'internal', 'synthetic-job', 'synthetic-version', 'synthetic-content-hash',
                            'synthetic-acl-fingerprint', 0))

            for document_id in ('synthetic-doc-a', 'synthetic-unknown'):
                with self.subTest(document_id=document_id):
                    handler = request_handler(f'/v1/documents/{document_id}', config,
                                              'Bearer tenant-b-token')
                    with patch('nexusai_gateway._ragflow_dataset_documents') as list_documents, \
                         patch('nexusai_gateway._get_json') as get_chunks:
                        Handler.do_GET(handler)
                    self.assertEqual(response(handler), (404, {'error': 'document_not_found'}))
                    list_documents.assert_not_called()
                    get_chunks.assert_not_called()

    def test_tenant_and_missing_tokens_cannot_decide_approvals(self):
        body = {'decision': 'approve', 'expected_revision': 0}
        path = '/v1/approvals/00000000-0000-4000-8000-000000000001/decision'
        for authorization in ('', 'Bearer tenant-a-token', 'Bearer unknown-token'):
            with self.subTest(authorization=authorization):
                handler = request_handler(path, self.config, authorization, body)
                with patch('nexusai_gateway.decide_approval') as decide:
                    Handler.do_POST(handler)
                self.assertEqual(response(handler), (403, {'error': 'reviewer_required'}))
                decide.assert_not_called()

    def test_reviewer_decision_receives_only_its_configured_dataset_scope(self):
        body = {'decision': 'approve', 'expected_revision': 0}
        approval_id = '00000000-0000-4000-8000-000000000001'
        handler = request_handler(
            f'/v1/approvals/{approval_id}/decision', self.config, 'Bearer reviewer-b-token', body)
        with patch('nexusai_gateway.decide_approval', return_value=None) as decide:
            Handler.do_POST(handler)
        self.assertEqual(response(handler), (404, {'error': 'approval_not_found'}))
        args = decide.call_args.args
        self.assertEqual(args[0:3], (approval_id, 'approve', 0))
        self.assertEqual(args[3]['dataset_ids'], ['dataset-b'])
        self.assertEqual(args[4], ['dataset-b'])
        self.assertEqual(args[5], 'reviewer-b-token')

    def test_only_acl_admin_map_can_reach_acl_mutation(self):
        path = '/v1/documents/doc-a/acl'
        body = {'dataset_id': 'dataset-a', 'principals': [], 'expected_revision': 0}
        for authorization in ('', 'Bearer tenant-a-token', 'Bearer reviewer-b-token', 'Bearer unknown-token'):
            with self.subTest(authorization=authorization):
                handler = request_handler(path, self.config, authorization, body)
                with patch('nexusai_gateway.update_document_acl') as update_acl:
                    Handler.do_PUT(handler)
                self.assertEqual(response(handler), (403, {'error': 'acl_admin_required'}))
                update_acl.assert_not_called()

        handler = request_handler(path, self.config, 'Bearer acl-admin-token', body)
        with patch('nexusai_gateway.update_document_acl', return_value={'revision': 1}) as update_acl:
            Handler.do_PUT(handler)
        self.assertEqual(response(handler), (200, {'revision': 1}))
        update_acl.assert_called_once_with(
            'doc-a', 'dataset-a', [], 0, 'acl-admin-token', self.config)

    def test_acl_admin_cannot_target_a_dataset_missing_from_server_configuration(self):
        handler = request_handler('/v1/documents/doc-a/acl', self.config,
                                  'Bearer acl-admin-token', {
                                      'dataset_id': 'dataset-unknown',
                                      'principals': [],
                                      'expected_revision': 0,
                                  })
        with patch('nexusai_gateway._get_json') as ragflow_lookup, \
             patch('nexusai_gateway._evaluation_database') as evaluation_database:
            Handler.do_PUT(handler)
        self.assertEqual(response(handler), (422, {'error': 'dataset_not_configured'}))
        ragflow_lookup.assert_not_called()
        evaluation_database.assert_not_called()

    def test_acl_rejects_a_principal_assigned_to_a_different_dataset(self):
        config = {
            **self.config,
            'tenant_tokens': {
                'principal-a-token': ['dataset-a'],
                'tenant-b-token': ['dataset-b'],
            },
            'principal_tokens': {'principal-a': 'principal-a-token'},
        }
        handler = request_handler('/v1/documents/doc-b/acl', config,
                                  'Bearer acl-admin-token', {
                                      'dataset_id': 'dataset-b',
                                      'principals': ['principal-a'],
                                      'expected_revision': 0,
                                  })
        with patch('nexusai_gateway._get_json') as ragflow_lookup, \
             patch('nexusai_gateway._evaluation_database') as evaluation_database:
            Handler.do_PUT(handler)
        self.assertEqual(response(handler), (422, {'error': 'principal_not_assigned_to_dataset'}))
        ragflow_lookup.assert_not_called()
        evaluation_database.assert_not_called()

    def test_retrieval_is_prefiltered_by_grant_and_stops_after_revoke(self):
        from nexusai_gateway import search_knowledge, update_document_acl

        with tempfile.TemporaryDirectory(prefix='nexusai-retrieval-acl-') as directory:
            config = {
                **self.config,
                'evaluation_db_path': str(Path(directory) / 'synthetic.sqlite3'),
                'tenant_tokens': {
                    'tenant-a-token': ['dataset-a'],
                    'tenant-b-token': ['dataset-a'],
                },
                'principal_tokens': {'reader-a': 'tenant-a-token'},
                'ragflow_url': 'http://unused.invalid',
                'ragflow_token': 'synthetic-ragflow-token',
                'similarity_threshold': 0.15,
            }
            with patch('nexusai_gateway._get_json', return_value={
                    'code': 0, 'data': {'docs': [{'id': 'doc-a'}]}}):
                granted = update_document_acl('doc-a', 'dataset-a', ['reader-a'], 0,
                                              'synthetic-admin-token', config)
            self.assertEqual(granted['revision'], 1)

            with patch('nexusai_gateway._post_json', return_value={
                    'code': 0, 'data': {'chunks': [{
                        'id': 'chunk-a', 'document_keyword': 'policy.txt',
                        'dataset_id': 'dataset-a', 'content': 'Synthetic evidence',
                        'similarity': 0.9,
                    }]}}) as retrieve:
                allowed = search_knowledge('Synthetic question?', {
                    **config, 'dataset_ids': ['dataset-a'], 'requester_token': 'tenant-a-token',
                })
            self.assertEqual([chunk['id'] for chunk in allowed], ['chunk-a'])
            self.assertEqual(retrieve.call_args.args[1]['document_ids'], ['doc-a'])

            with patch('nexusai_gateway._post_json') as retrieve:
                cross_principal = search_knowledge('Synthetic question?', {
                    **config, 'dataset_ids': ['dataset-a'], 'requester_token': 'tenant-b-token',
                })
            self.assertEqual(cross_principal, [])
            retrieve.assert_not_called()

            with patch('nexusai_gateway._get_json', return_value={
                    'code': 0, 'data': {'docs': [{'id': 'doc-a'}]}}):
                revoked = update_document_acl('doc-a', 'dataset-a', [], 1,
                                              'synthetic-admin-token', config)
            self.assertEqual(revoked['revision'], 2)
            with patch('nexusai_gateway._post_json') as retrieve:
                after_revoke = search_knowledge('Synthetic question?', {
                    **config, 'dataset_ids': ['dataset-a'], 'requester_token': 'tenant-a-token',
                })
            self.assertEqual(after_revoke, [])
            retrieve.assert_not_called()


if __name__ == '__main__':
    unittest.main()
