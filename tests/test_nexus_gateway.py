import unittest
import json
import threading
import socket
import sqlite3
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer

from unittest.mock import patch
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import io

from nexusai_gateway import (answer_question, create_approval, create_evaluation, decide_approval, execute_approval,
                             Handler, get_approval, get_document_acl_filter, get_evaluation, resolve_dataset_scope,
                             get_model_usage, record_model_usage, get_model_attempts, record_model_attempt,
                             reserve_daily_tokens, settle_token_reservation, parse_model_pricing,
                             QuotaExceeded, run_evaluation, update_document_acl,
                             _model_circuit_open, _record_model_failure, _record_model_success)


def in_process_handler(method, path, config, token=None, body=None):
    raw = json.dumps(body).encode() if body is not None else b''
    handler = Handler.__new__(Handler)
    handler.path = path
    handler.headers = {'Content-Length': str(len(raw))}
    if token is not None:
        handler.headers['Authorization'] = f'Bearer {token}'
    handler.rfile = io.BytesIO(raw)
    handler.wfile = io.BytesIO()
    handler.server = SimpleNamespace(config=config)
    handler.send_response = lambda status: setattr(handler, '_status', status)
    handler.send_header = lambda *_args: None
    handler.end_headers = lambda: None
    {'GET': Handler.do_GET, 'POST': Handler.do_POST, 'PUT': Handler.do_PUT}[method](handler)
    return handler._status, json.loads(handler.wfile.getvalue())


class AgentWorkflowTests(unittest.TestCase):
    def test_agent_workflow_persists_and_replays_per_tenant(self):
        from nexusai_gateway import run_agent_workflow
        with TemporaryDirectory() as directory, patch('nexusai_gateway.search_knowledge', return_value=[]) as search:
            config = {'evaluation_db_path': f'{directory}/eval.sqlite', 'dataset_ids': ['d-a']}
            first = run_agent_workflow('find policy', config, 'tenant-a')
            replay = run_agent_workflow('find policy', config, 'tenant-a')
            other = run_agent_workflow('find policy', {**config, 'dataset_ids': ['d-b']}, 'tenant-b')
            import sqlite3
            with sqlite3.connect(config['evaluation_db_path']) as db:
                traces = db.execute('SELECT agent,status FROM agent_run_steps WHERE run_id=? ORDER BY sequence',
                                    (first['id'],)).fetchall()
        self.assertFalse(first['replayed'])
        self.assertTrue(replay['replayed'])
        self.assertEqual(first['id'], replay['id'])
        self.assertNotEqual(first['id'], other['id'])
        self.assertEqual(first['steps'][0]['decision'], 'single_task')
        self.assertEqual(first['steps'][-1]['status'], 'skipped')
        self.assertEqual(traces, [('supervisor', 'completed'), ('retrieval', 'no_evidence'), ('grounded_answer', 'skipped')])
        self.assertEqual(search.call_count, 2)

    def test_agent_workflow_splits_multiple_questions_and_merges_evidence(self):
        from nexusai_gateway import run_agent_workflow
        chunks = {'fare': [{'id': 'c1', 'content': 'Fare is 4500000 VND', 'document_keyword': 'fares', 'similarity': 0.9}],
                  'cancel': [{'id': 'c2', 'content': 'Cancellation is free 24 hours before', 'document_keyword': 'rules', 'similarity': 0.8}]}
        with TemporaryDirectory() as directory, patch('nexusai_gateway.search_knowledge', side_effect=lambda q, _c: chunks['fare'] if 'fare' in q else chunks['cancel']) as search, \
             patch('nexusai_gateway.answer_question', return_value={'answer': 'Grounded answer', 'citations': [{'id': 'c1'}, {'id': 'c2'}]}):
            result = run_agent_workflow('What is the TR-9001 fare and what is that cancellation policy?',
                {'evaluation_db_path': f'{directory}/eval.sqlite', 'dataset_ids': ['d-a']}, 'tenant-a')
            self.assertEqual(result['status'], 'completed')
            self.assertEqual(result['steps'][0]['decision'], 'split_retrieval')
            self.assertEqual([step['task_index'] for step in result['steps'] if step['agent'] == 'retrieval'], [1, 2])
            self.assertEqual(result['retrieved_evidence_count'], 2)
            calls = [call.args[0] for call in search.call_args_list]
            self.assertTrue(all('TR-9001' in query for query in calls))


class DocumentIngestionTests(unittest.TestCase):
    def test_clamd_stream_accepts_clean_and_rejects_infected_content(self):
        from nexusai_gateway import _scan_document_with_clamd, MalwareDetectedError

        def scanner_reply(reply):
            listener = socket.socket()
            listener.bind(('127.0.0.1', 0))
            listener.listen(1)
            port = listener.getsockname()[1]

            def serve():
                conn, _ = listener.accept()
                with conn:
                    self.assertEqual(conn.recv(10), b'zINSTREAM\0')
                    size = int.from_bytes(conn.recv(4), 'big')
                    self.assertGreater(size, 0)
                    conn.recv(size)
                    self.assertEqual(int.from_bytes(conn.recv(4), 'big'), 0)
                    conn.sendall(reply)
                listener.close()

            thread = threading.Thread(target=serve)
            thread.start()
            return port, thread

        port, thread = scanner_reply(b'stream: OK\n')
        _scan_document_with_clamd(b'clean', {'malware_scan_required': True, 'clamd_port': port})
        thread.join(2)
        port, thread = scanner_reply(b'stream: Eicar-Test-Signature FOUND\n')
        with self.assertRaises(MalwareDetectedError):
            _scan_document_with_clamd(b'eicar', {'malware_scan_required': True, 'clamd_port': port})
        thread.join(2)

    def test_required_clamd_fails_closed_when_unavailable(self):
        from nexusai_gateway import _scan_document_with_clamd, MalwareScannerUnavailableError
        with self.assertRaises(MalwareScannerUnavailableError):
            _scan_document_with_clamd(b'document', {'malware_scan_required': True,
                                                     'clamd_host': '127.0.0.1', 'clamd_port': 1})

    def test_ragflow_parse_state_maps_to_client_document_lifecycle(self):
        from nexusai_gateway import _normalize_ragflow_document_status
        self.assertEqual(_normalize_ragflow_document_status('UNSTART', 0), 'queued')
        self.assertEqual(_normalize_ragflow_document_status('RUNNING', 0), 'parsing')
        self.assertEqual(_normalize_ragflow_document_status('DONE', 1), 'ready')
        self.assertEqual(_normalize_ragflow_document_status('FAILED', 0), 'failed')

    def test_ingestion_is_tenant_scoped_idempotent_and_conflict_safe(self):
        from nexusai_gateway import ingest_document
        with TemporaryDirectory() as directory, patch('nexusai_gateway._scan_document_with_clamd'), \
             patch('nexusai_gateway._ragflow_dataset_documents', return_value=[]), \
             patch('nexusai_gateway._ragflow_upload_document', return_value='doc-1') as upload, \
             patch('nexusai_gateway._post_json', return_value={'code': 0}) as parse:
            config = {'ragflow_url': 'http://ragflow', 'ragflow_token': 'secret', 'dataset_ids': ['dataset-a'],
                      'malware_scan_required': True,
                      'evaluation_db_path': f'{directory}/nexus.sqlite'}
            status, first = ingest_document('dataset-a', 'policy.txt', b'Refunds need Finance approval.',
                                            'upload-key', config, 'tenant-a')
            replay_status, replay = ingest_document('dataset-a', 'policy.txt', b'Refunds need Finance approval.',
                                                    'upload-key', config, 'tenant-a')
            self.assertEqual(status, 202)
            self.assertEqual(replay_status, 200)
            self.assertEqual(first['document_id'], replay['document_id'])
            self.assertTrue(replay['replayed'])
            upload.assert_called_once()
            parse.assert_called_once()
            with self.assertRaises(PermissionError):
                ingest_document('dataset-b', 'policy.txt', b'Text', 'other-key', config, 'tenant-a')
            with self.assertRaisesRegex(RuntimeError, 'document_idempotency_conflict'):
                ingest_document('dataset-a', 'policy.txt', b'Different text.', 'upload-key', config, 'tenant-a')

    def test_parse_failure_retries_same_document_without_duplicate_upload(self):
        from nexusai_gateway import ingest_document
        with TemporaryDirectory() as directory, patch('nexusai_gateway._scan_document_with_clamd'), \
             patch('nexusai_gateway._ragflow_dataset_documents', return_value=[]), \
             patch('nexusai_gateway._ragflow_upload_document', return_value='doc-retry') as upload, \
             patch('nexusai_gateway._post_json', side_effect=[{'code': 1}, {'code': 0}]) as parse:
            config = {'ragflow_url': 'http://ragflow', 'ragflow_token': 'secret', 'dataset_ids': ['dataset-a'],
                      'malware_scan_required': True,
                      'evaluation_db_path': f'{directory}/nexus.sqlite'}
            with self.assertRaisesRegex(RuntimeError, 'ragflow_document_parse_failed'):
                ingest_document('dataset-a', 'retry.txt', b'Retry this parse.', 'retry-key', config, 'tenant-a')
            status, retried = ingest_document('dataset-a', 'retry.txt', b'Retry this parse.',
                                              'retry-key', config, 'tenant-a')
        self.assertEqual(status, 202)
        self.assertEqual(retried['document_id'], 'doc-retry')
        self.assertFalse(retried['replayed'])
        upload.assert_called_once()
        self.assertEqual(parse.call_count, 2)

    def test_duplicate_content_reuses_document_only_for_same_tenant_acl_and_classification(self):
        from nexusai_gateway import ingest_document
        with TemporaryDirectory() as directory, patch('nexusai_gateway._scan_document_with_clamd'), \
             patch('nexusai_gateway._ragflow_dataset_documents', return_value=[]), \
             patch('nexusai_gateway._ragflow_upload_document', side_effect=['doc-a', 'doc-b']) as upload, \
             patch('nexusai_gateway._post_json', return_value={'code': 0}) as parse:
            config = {'ragflow_url': 'http://ragflow', 'ragflow_token': 'secret', 'dataset_ids': ['dataset-a'],
                      'malware_scan_required': True,
                      'tenant_tokens': {'tenant-a': ['dataset-a'], 'tenant-b': ['dataset-a']},
                      'principal_tokens': {'reader-a': 'tenant-a', 'reader-b': 'tenant-b'},
                      'evaluation_db_path': f'{directory}/nexus.sqlite'}
            status_a, first = ingest_document('dataset-a', 'same.txt', b'Shared content.', 'key-a', config,
                                              'tenant-a', 'internal', ['reader-a'])
            status_b, second = ingest_document('dataset-a', 'same.txt', b'Shared content.', 'key-b', config,
                                               'tenant-a', 'internal', ['reader-a'])
            replay_status, replay = ingest_document('dataset-a', 'same.txt', b'Shared content.', 'key-b', config,
                                                    'tenant-a', 'internal', ['reader-a'])
            status_isolated, other = ingest_document('dataset-a', 'same.txt', b'Shared content.', 'key-c', config,
                                                     'tenant-b', 'internal', ['reader-b'])
        self.assertEqual((status_a, status_b, replay_status, status_isolated), (202, 202, 200, 202))
        self.assertEqual(first['document_id'], 'doc-a')
        self.assertEqual(second['document_id'], 'doc-a')
        self.assertTrue(second['reused'])
        self.assertTrue(replay['reused'])
        self.assertTrue(replay['replayed'])
        self.assertNotEqual(first['document_id'], other['document_id'])
        self.assertFalse(other['reused'])
        self.assertEqual(upload.call_count, 2)
        self.assertEqual(parse.call_count, 2)

    def test_same_content_uploads_in_a_shared_dataset_use_tenant_specific_upstream_names(self):
        from nexusai_gateway import ingest_document

        with TemporaryDirectory() as directory:
            config = {
                'ragflow_url': 'http://ragflow',
                'ragflow_token': 'synthetic-ragflow-token',
                'dataset_ids': ['shared-dataset'],
                'tenant_tokens': {
                    'tenant-a-token': ['shared-dataset'],
                    'tenant-b-token': ['shared-dataset'],
                },
                'evaluation_db_path': f'{directory}/nexus.sqlite',
            }
            upstream_documents = {}

            def find_document(dataset_id, _config, name=None, document_id=None):
                return [
                    {'id': stored_id, 'name': stored_name}
                    for stored_id, stored_name in upstream_documents.items()
                    if (not name or stored_name == name)
                    and (not document_id or stored_id == document_id)
                ]

            def upload_document(_dataset_id, name, _content, _config):
                document_id = f'doc-{len(upstream_documents) + 1}'
                upstream_documents[document_id] = name
                return document_id

            with patch('nexusai_gateway._scan_document_with_clamd'), \
                 patch('nexusai_gateway._ragflow_dataset_documents', side_effect=find_document), \
                 patch('nexusai_gateway._ragflow_upload_document', side_effect=upload_document) as upload, \
                 patch('nexusai_gateway._post_json', return_value={'code': 0}):
                _, tenant_a = ingest_document(
                    'shared-dataset', 'policy.txt', b'Synthetic policy.', 'same-key',
                    config, 'tenant-a-token')
                _, tenant_b = ingest_document(
                    'shared-dataset', 'policy.txt', b'Synthetic policy.', 'same-key',
                    config, 'tenant-b-token')
                _, tenant_b_replay = ingest_document(
                    'shared-dataset', 'policy.txt', b'Synthetic policy.', 'same-key',
                    config, 'tenant-b-token')

        self.assertNotEqual(tenant_a['document_id'], tenant_b['document_id'])
        self.assertNotEqual(tenant_a['name'], tenant_b['name'])
        self.assertTrue(tenant_b_replay['replayed'])
        self.assertEqual(tenant_b_replay['document_id'], tenant_b['document_id'])
        self.assertEqual(upload.call_count, 2)

    def test_ingestion_rejects_invalid_file_signatures_and_types(self):
        from nexusai_gateway import ingest_document
        with TemporaryDirectory() as directory:
            config = {'dataset_ids': ['dataset-a'], 'evaluation_db_path': f'{directory}/nexus.sqlite'}
            for name, data in [('bad.exe', b'payload'), ('bad.pdf', b'not a pdf'), ('bad.docx', b'not a zip')]:
                with self.subTest(name=name), self.assertRaises(ValueError):
                    ingest_document('dataset-a', name, data, f'key-{name}', config, 'tenant-a')


class TenantScopeTests(unittest.TestCase):
    def test_unsupported_or_unverified_model_claim_returns_citation_free_refusal(self):
        chunks = [{'id': 'c1', 'document_keyword': 'support.txt', 'dataset_id': 'd',
                   'content': 'Passenger support is available from 06:00 to 22:00.'}]
        completion = {'choices': [{'message': {'content': 'The passenger receives a hotel room [1].'}}],
                      'usage': {'prompt_tokens': 20, 'completion_tokens': 8, 'total_tokens': 28}}
        with TemporaryDirectory() as directory:
            config = {'dataset_ids': ['d'], 'similarity_threshold': 0.3, 'ragflow_url': 'http://unused',
                      'ollama_url': 'http://model', 'ollama_model': 'model',
                      'evaluation_db_path': f'{directory}/eval.sqlite'}
            with patch('nexusai_gateway.search_knowledge', return_value=chunks), patch(
                    'nexusai_gateway._post_json', return_value=completion) as complete, patch(
                    'nexusai_gateway.verify_grounded_answer', return_value=(False, {'total_tokens': 4})):
                result = answer_question('Does the passenger receive a hotel room?', config)
        self.assertEqual(complete.call_args.args[1]['temperature'], 0)
        self.assertEqual(result['answer'], 'The available sources do not verify the requested answer.')
        self.assertEqual(result['citations'], [])
        self.assertEqual(result['grounding_status'], 'refused_unverified_claim')
        self.assertEqual(result['usage']['total_tokens'], 32)

    def test_explicit_inference_language_fails_closed_even_if_small_judge_approves(self):
        chunks = [{'id': 'c1', 'document_keyword': 'luggage.txt', 'dataset_id': 'd',
                   'content': 'Each passenger may check one bag weighing up to 20 kilograms.'}]
        unsupported_answers = [
            ('Can a bicycle be checked?',
             'A bicycle is allowed because the luggage limit implies it fits within 20 kilograms.'),
            ('Can passengers pay by bank card?',
             'The fare is a monetary amount, indicating that passengers can pay by bank card.'),
        ]
        with TemporaryDirectory() as directory:
            config = {'dataset_ids': ['d'], 'similarity_threshold': 0.3, 'ragflow_url': 'http://unused',
                      'ollama_url': 'http://model', 'ollama_model': 'model',
                      'evaluation_db_path': f'{directory}/eval.sqlite'}
            for question, unsupported_answer in unsupported_answers:
                with self.subTest(question=question):
                    completion = {'choices': [{'message': {'content': unsupported_answer}}]}
                    with patch('nexusai_gateway.search_knowledge', return_value=chunks), patch(
                            'nexusai_gateway._post_json', return_value=completion), patch(
                            'nexusai_gateway.verify_grounded_answer', return_value=(True, {})) as verifier:
                        result = answer_question(question, config)
                    verifier.assert_not_called()
                    self.assertEqual(result['grounding_status'], 'refused_unverified_claim')
                    self.assertEqual(result['citations'], [])

    def test_retrieval_drops_chunks_for_a_different_explicit_booking_id(self):
        from nexusai_gateway import search_knowledge
        config = {'dataset_ids': ['d'], 'similarity_threshold': 0.3, 'ragflow_url': 'http://ragflow',
                  'ragflow_token': 'secret'}
        response = {'code': 0, 'data': {'chunks': [
            {'id': 'wrong', 'content': 'TR-9001 leaves Ho Chi Minh City at 08:30.', 'similarity': 0.9},
            {'id': 'right', 'content': 'ZX-404 leaves Da Lat at 09:10.', 'similarity': 0.4},
        ]}}
        with patch('nexusai_gateway._post_json', return_value=response):
            chunks = search_knowledge('ZX-404 leaves Da Lat at what hour?', config)
        self.assertEqual([chunk['id'] for chunk in chunks], ['right'])

    def test_retrieval_abstains_when_explicit_booking_id_is_not_in_any_chunk(self):
        from nexusai_gateway import search_knowledge
        config = {'dataset_ids': ['d'], 'similarity_threshold': 0.3, 'ragflow_url': 'http://ragflow',
                  'ragflow_token': 'secret'}
        with patch('nexusai_gateway._post_json', return_value={'code': 0, 'data': {'chunks': [
                {'id': 'wrong', 'content': 'TR-9001 fare is 4,500,000 VND.', 'similarity': 0.9}]}}):
            self.assertEqual(search_knowledge('AB-771 luggage allowance?', config), [])

    def test_usage_http_endpoint_is_authenticated_and_tenant_scoped(self):
        with TemporaryDirectory() as directory:
            config = {'tenant_tokens': {'tenant-a-token': ['d-a'], 'tenant-b-token': ['d-b']},
                             'reviewer_tokens': {}, 'acl_admin_tokens': {},
                             'evaluation_db_path': f'{directory}/eval.sqlite', 'model_pricing': {}}
            self.assertEqual(in_process_handler('GET', '/v1/usage', config)[0], 401)
            record_model_usage({'model': 'm', 'usage': {'prompt_tokens': 3, 'completion_tokens': 2, 'total_tokens': 5}}, config, 'tenant-a-token')
            self.assertEqual(in_process_handler('GET', '/v1/usage', config, 'tenant-b-token'), (200, {'models': []}))
            status, body = in_process_handler('GET', '/v1/usage', config, 'tenant-a-token')
            self.assertEqual(status, 200)
            self.assertEqual(body['models'][0]['total_tokens'], 5)

    def test_usage_storage_failure_returns_generic_unavailable(self):
        with TemporaryDirectory() as directory:
            config = {
                'tenant_tokens': {'tenant-a-token': ['dataset-a']},
                'evaluation_db_path': f'{directory}/eval.sqlite',
            }
            for failure in (sqlite3.OperationalError('synthetic database detail'),
                            PermissionError('synthetic filesystem detail')):
                with self.subTest(error=type(failure).__name__), patch(
                        'nexusai_gateway.get_model_usage', side_effect=failure):
                    status, body = in_process_handler('GET', '/v1/usage', config, 'tenant-a-token')
                    self.assertEqual((status, body), (503, {'error': 'usage_accounting_unavailable'}))
                    self.assertNotIn('detail', json.dumps(body))

    def test_model_attempt_http_endpoint_is_authenticated_and_tenant_scoped(self):
        with TemporaryDirectory() as directory:
            config = {'tenant_tokens': {'tenant-a-token': ['dataset-a'], 'tenant-b-token': ['dataset-b']},
                      'evaluation_db_path': f'{directory}/eval.sqlite'}
            record_model_attempt(config, 'tenant-a-token', 'req-http', 'model-a', 'failed', 4, 'TimeoutError')
            self.assertEqual(in_process_handler('GET', '/v1/model-attempts', config)[0], 401)
            status, body = in_process_handler('GET', '/v1/model-attempts', config, 'tenant-a-token')
            self.assertEqual(status, 200)
            self.assertEqual(body['attempts'][0]['request_id'], 'req-http')
            self.assertEqual(in_process_handler('GET', '/v1/model-attempts', config, 'tenant-b-token'),
                             (200, {'attempts': []}))

    def test_model_attempt_storage_failure_returns_generic_unavailable(self):
        config = {'tenant_tokens': {'tenant-a-token': ['dataset-a']}, 'evaluation_db_path': ':synthetic:'}
        for failure in (sqlite3.OperationalError('synthetic database detail'),
                        PermissionError('synthetic filesystem detail')):
            with self.subTest(error=type(failure).__name__), patch(
                    'nexusai_gateway.get_model_attempts', side_effect=failure):
                status, body = in_process_handler('GET', '/v1/model-attempts', config, 'tenant-a-token')
                self.assertEqual((status, body), (503, {'error': 'model_attempts_unavailable'}))
                self.assertNotIn('detail', json.dumps(body))

    def test_approval_read_storage_failure_returns_generic_unavailable(self):
        config = {'tenant_tokens': {'tenant-a-token': ['dataset-a']}, 'evaluation_db_path': ':synthetic:'}
        for failure in (sqlite3.OperationalError('synthetic database detail'),
                        PermissionError('synthetic filesystem detail'),
                        ValueError('synthetic corrupt record detail'),
                        TypeError('synthetic corrupt field detail')):
            with self.subTest(error=type(failure).__name__), patch(
                    'nexusai_gateway.get_approval', side_effect=failure):
                status, body = in_process_handler('GET', '/v1/approvals/123e4567-e89b-12d3-a456-426614174000',
                                                  config, 'tenant-a-token')
                self.assertEqual((status, body), (503, {'error': 'approval_unavailable'}))
                self.assertNotIn('detail', json.dumps(body))

    def test_corrupt_evaluation_result_returns_generic_unavailable(self):
        config = {'tenant_tokens': {'tenant-a-token': ['dataset-a']}, 'evaluation_db_path': ':synthetic:'}
        evaluation_id = '123e4567-e89b-12d3-a456-426614174000'
        failures = (json.JSONDecodeError('synthetic stored JSON detail', '{', 1),
                    TypeError('synthetic stored shape detail'))
        for failure in failures:
            with self.subTest(error=type(failure).__name__), patch(
                    'nexusai_gateway.get_evaluation', side_effect=failure):
                status, body = in_process_handler('GET', f'/v1/evaluations/{evaluation_id}',
                                                  config, 'tenant-a-token')
                self.assertEqual((status, body), (502, {'error': 'evaluation_unavailable'}))
                self.assertNotIn('detail', json.dumps(body))

    def test_approval_write_storage_failures_return_generic_unavailable(self):
        config = {
            'tenant_tokens': {'tenant-a-token': ['dataset-a']},
            'reviewer_tokens': {'reviewer-a-token': ['dataset-a']},
            'evaluation_db_path': ':synthetic:',
        }
        approval_id = '123e4567-e89b-12d3-a456-426614174000'
        requests = [
            ('/v1/approvals', 'tenant-a-token', 'create_approval',
             {'operation': 'sandbox_refund', 'arguments': {
                 'order_id': 'order-1', 'amount_minor': 123, 'reason': 'test refund'}}),
            (f'/v1/approvals/{approval_id}/decision', 'reviewer-a-token', 'decide_approval',
             {'decision': 'approve', 'expected_revision': 0}),
            (f'/v1/approvals/{approval_id}/execute', 'tenant-a-token', 'execute_approval', {}),
        ]
        for path, token, function, body in requests:
            for failure in (sqlite3.OperationalError('synthetic database detail'),
                            PermissionError('synthetic filesystem detail')):
                with self.subTest(path=path, error=type(failure).__name__), patch(
                        f'nexusai_gateway.{function}', side_effect=failure):
                    status, response = in_process_handler('POST', path, config, token, body)
                    self.assertEqual((status, response), (503, {'error': 'approval_storage_unavailable'}))
                    self.assertNotIn('detail', json.dumps(response))

    def test_agent_and_evaluation_os_failures_return_generic_unavailable(self):
        config = {'tenant_tokens': {'tenant-a-token': ['dataset-a']}, 'evaluation_db_path': ':synthetic:'}
        cases = [
            ('/v1/agent-runs', {'question': 'Synthetic question?'}, 'run_agent_workflow',
             'agent_workflow_unavailable'),
            ('/v1/evaluations', {'cases': [{}]}, 'create_evaluation', 'evaluation_unavailable'),
        ]
        for path, body, function, error_code in cases:
            with self.subTest(path=path), patch(f'nexusai_gateway.{function}',
                                                side_effect=PermissionError('synthetic storage detail')):
                status, response = in_process_handler('POST', path, config, 'tenant-a-token', body)
                self.assertEqual((status, response), (502, {'error': error_code}))
                self.assertNotIn('detail', json.dumps(response))

    def test_corrupt_agent_replay_returns_generic_unavailable(self):
        config = {'tenant_tokens': {'tenant-a-token': ['dataset-a']}, 'evaluation_db_path': ':synthetic:'}
        failure = json.JSONDecodeError('synthetic stored run detail', '{', 1)
        with patch('nexusai_gateway.run_agent_workflow', side_effect=failure):
            status, body = in_process_handler('POST', '/v1/agent-runs', config, 'tenant-a-token',
                                              {'question': 'Synthetic replay question?'})
        self.assertEqual((status, body), (502, {'error': 'agent_workflow_unavailable'}))
        self.assertNotIn('detail', json.dumps(body))

    def test_corrupt_approval_replay_returns_generic_unavailable(self):
        config = {'tenant_tokens': {'tenant-a-token': ['dataset-a']}, 'evaluation_db_path': ':synthetic:'}
        approval_id = '123e4567-e89b-12d3-a456-426614174000'
        failures = (json.JSONDecodeError('synthetic stored approval detail', '{', 1),
                    TypeError('synthetic stored approval shape detail'))
        for failure in failures:
            with self.subTest(error=type(failure).__name__), patch(
                    'nexusai_gateway.execute_approval', side_effect=failure):
                status, body = in_process_handler('POST', f'/v1/approvals/{approval_id}/execute', config,
                                                  'tenant-a-token', {})
                self.assertEqual((status, body), (503, {'error': 'approval_storage_unavailable'}))
                self.assertNotIn('detail', json.dumps(body))

    def test_non_object_approval_replay_fails_closed_in_temporary_database(self):
        invalid_result = json.dumps({'approval_id': 'other-approval', 'status': 'sandbox_refund_recorded',
                                     'amount_minor': 125, 'currency': 'VND', 'args_hash': 'wrong-hash',
                                     'policy_revision': 'sandbox-refund-v1', 'external_provider_called': False})
        for encoded_result in ('[]', None, '', invalid_result):
            with self.subTest(encoded_result=encoded_result), TemporaryDirectory() as directory:
                config = {'tenant_tokens': {'tenant-a-token': ['dataset-a']},
                          'evaluation_db_path': f'{directory}/evaluation.sqlite'}
                approval = create_approval({'order_id': 'synthetic-order', 'amount_minor': 125,
                                            'reason': 'synthetic reason'}, config, ['dataset-a'], 'tenant-a-token')
                decide_approval(approval['id'], 'approve', 0, config, ['dataset-a'], 'reviewer')
                with sqlite3.connect(config['evaluation_db_path']) as db:
                    db.execute("UPDATE approvals SET status='executed',execution_count=1,result_json=? WHERE id=?",
                               (encoded_result, approval['id']))
                status, body = in_process_handler('POST', f"/v1/approvals/{approval['id']}/execute",
                                                  config, 'tenant-a-token', {})
                self.assertEqual((status, body), (503, {'error': 'approval_storage_unavailable'}))

    def test_approved_record_with_incomplete_arguments_fails_closed(self):
        invalid_arguments = (
            '{"order_id":"synthetic-order","reason":"synthetic reason"}',
            '{"order_id":"synthetic-order","amount_minor":126,"reason":"synthetic reason"}',
        )
        for encoded_arguments in invalid_arguments:
            with self.subTest(encoded_arguments=encoded_arguments), TemporaryDirectory() as directory:
                config = {'tenant_tokens': {'tenant-a-token': ['dataset-a']},
                          'evaluation_db_path': f'{directory}/evaluation.sqlite'}
                approval = create_approval({'order_id': 'synthetic-order', 'amount_minor': 125,
                                            'reason': 'synthetic reason'}, config, ['dataset-a'], 'tenant-a-token')
                decide_approval(approval['id'], 'approve', 0, config, ['dataset-a'], 'reviewer')
                with sqlite3.connect(config['evaluation_db_path']) as db:
                    db.execute('UPDATE approvals SET args_json=? WHERE id=?',
                               (encoded_arguments, approval['id']))
                status, body = in_process_handler('POST', f"/v1/approvals/{approval['id']}/execute",
                                                  config, 'tenant-a-token', {})
                self.assertEqual((status, body), (503, {'error': 'approval_storage_unavailable'}))

    def test_reviewer_cannot_approve_tampered_arguments(self):
        with TemporaryDirectory() as directory:
            config = {'tenant_tokens': {'tenant-a-token': ['dataset-a']},
                      'reviewer_tokens': {'reviewer-token': ['dataset-a']},
                      'evaluation_db_path': f'{directory}/evaluation.sqlite'}
            approval = create_approval({'order_id': 'synthetic-order', 'amount_minor': 125,
                                        'reason': 'synthetic reason'}, config, ['dataset-a'], 'tenant-a-token')
            with sqlite3.connect(config['evaluation_db_path']) as db:
                db.execute('UPDATE approvals SET args_json=? WHERE id=?',
                           ('{"order_id":"synthetic-order","amount_minor":126,"reason":"synthetic reason"}',
                            approval['id']))
            status, body = in_process_handler('POST', f"/v1/approvals/{approval['id']}/decision",
                                              config, 'reviewer-token',
                                              {'decision': 'approve', 'expected_revision': 0})
        self.assertEqual((status, body), (503, {'error': 'approval_storage_unavailable'}))

    def test_corrupt_approval_expiry_returns_generic_unavailable(self):
        with TemporaryDirectory() as directory:
            config = {'tenant_tokens': {'tenant-a-token': ['dataset-a']},
                      'reviewer_tokens': {'reviewer-token': ['dataset-a']},
                      'evaluation_db_path': f'{directory}/evaluation.sqlite'}
            approval = create_approval({'order_id': 'synthetic-order', 'amount_minor': 125,
                                        'reason': 'synthetic reason'}, config, ['dataset-a'], 'tenant-a-token')
            with sqlite3.connect(config['evaluation_db_path']) as db:
                db.execute('UPDATE approvals SET expires_epoch=? WHERE id=?', (1e100, approval['id']))
            status, body = in_process_handler('GET', f"/v1/approvals/{approval['id']}",
                                              config, 'tenant-a-token')
            self.assertEqual((status, body), (503, {'error': 'approval_unavailable'}))
            decision_status, decision_body = in_process_handler(
                'POST', f"/v1/approvals/{approval['id']}/decision", config, 'reviewer-token',
                {'decision': 'approve', 'expected_revision': 0})
            with sqlite3.connect(config['evaluation_db_path']) as db:
                persisted_status = db.execute('SELECT status FROM approvals WHERE id=?',
                                              (approval['id'],)).fetchone()[0]
        self.assertEqual((decision_status, decision_body), (503, {'error': 'approval_storage_unavailable'}))
        self.assertEqual(persisted_status, 'pending')

    def test_executed_approval_result_must_match_bound_amount(self):
        with TemporaryDirectory() as directory:
            config = {'tenant_tokens': {'tenant-a-token': ['dataset-a']},
                      'evaluation_db_path': f'{directory}/evaluation.sqlite'}
            approval = create_approval({'order_id': 'synthetic-order', 'amount_minor': 125,
                                        'reason': 'synthetic reason'}, config, ['dataset-a'], 'tenant-a-token')
            decide_approval(approval['id'], 'approve', 0, config, ['dataset-a'], 'reviewer')
            inconsistent_result = {
                'approval_id': approval['id'], 'status': 'sandbox_refund_recorded',
                'amount_minor': 126, 'currency': 'VND', 'args_hash': approval['args_hash'],
                'policy_revision': 'sandbox-refund-v1', 'external_provider_called': False,
            }
            with sqlite3.connect(config['evaluation_db_path']) as db:
                db.execute("UPDATE approvals SET status='executed',execution_count=1,result_json=? WHERE id=?",
                           (json.dumps(inconsistent_result), approval['id']))
            status, body = in_process_handler('POST', f"/v1/approvals/{approval['id']}/execute",
                                              config, 'tenant-a-token', {})
        self.assertEqual((status, body), (503, {'error': 'approval_storage_unavailable'}))

    def test_approval_execution_count_must_match_persisted_state(self):
        for target_state, corrupted_count in (('approved', 1), ('executed', 2)):
            with self.subTest(target_state=target_state), TemporaryDirectory() as directory:
                config = {'tenant_tokens': {'tenant-a-token': ['dataset-a']},
                          'evaluation_db_path': f'{directory}/evaluation.sqlite'}
                approval = create_approval({'order_id': 'synthetic-order', 'amount_minor': 125,
                                            'reason': 'synthetic reason'}, config, ['dataset-a'], 'tenant-a-token')
                decide_approval(approval['id'], 'approve', 0, config, ['dataset-a'], 'reviewer')
                if target_state == 'executed':
                    execute_approval(approval['id'], config, ['dataset-a'], 'tenant-a-token')
                with sqlite3.connect(config['evaluation_db_path']) as db:
                    db.execute('UPDATE approvals SET execution_count=? WHERE id=?',
                               (corrupted_count, approval['id']))
                status, body = in_process_handler('POST', f"/v1/approvals/{approval['id']}/execute",
                                                  config, 'tenant-a-token', {})
                self.assertEqual((status, body), (503, {'error': 'approval_storage_unavailable'}))

    def test_document_ingestion_filesystem_failure_is_not_misreported_as_scope_denial(self):
        config = {'tenant_tokens': {'tenant-a-token': ['dataset-a']}, 'evaluation_db_path': ':synthetic:'}
        handler = Handler.__new__(Handler)
        body = b'synthetic multipart'
        handler.path = '/v1/documents'
        handler.headers = {'Authorization': 'Bearer tenant-a-token', 'Content-Length': str(len(body)),
                           'Idempotency-Key': 'synthetic-key'}
        handler.rfile = io.BytesIO(body)
        handler.wfile = io.BytesIO()
        handler.server = SimpleNamespace(config=config)
        handler.send_response = lambda status: setattr(handler, '_status', status)
        handler.send_header = lambda *_args: None
        handler.end_headers = lambda: None
        with patch.object(Handler, '_parse_document_multipart', return_value=(
                {'dataset_id': 'dataset-a', 'classification': 'internal', 'acl_principals': None},
                'synthetic.txt', b'content')), patch('nexusai_gateway.ingest_document',
                                                       side_effect=PermissionError('synthetic filesystem detail')):
            Handler.do_POST(handler)
        self.assertEqual(handler._status, 502)
        self.assertEqual(json.loads(handler.wfile.getvalue()), {'error': 'document_ingestion_unavailable'})

    def test_acl_storage_failures_return_generic_unavailable(self):
        config = {'acl_admin_tokens': {'admin-token': ['kb:admin']},
                  'tenant_tokens': {'tenant-a-token': ['dataset-a']}, 'evaluation_db_path': ':synthetic:'}
        body = {'dataset_id': 'dataset-a', 'principals': [], 'expected_revision': 0}
        for failure in (sqlite3.OperationalError('synthetic database detail'),
                        PermissionError('synthetic filesystem detail')):
            with self.subTest(error=type(failure).__name__), patch(
                    'nexusai_gateway.update_document_acl', side_effect=failure):
                status, response = in_process_handler('PUT', '/v1/documents/doc-1/acl', config, 'admin-token', body)
                self.assertEqual((status, response), (503, {'error': 'acl_storage_unavailable'}))
                self.assertNotIn('detail', json.dumps(response))

    def test_model_fallback_uses_next_configured_model_and_records_provider_usage(self):
        chunks = [{'id': 'c1', 'document_keyword': 'policy.txt', 'dataset_id': 'd', 'content': 'Fare is 10.'}]
        with TemporaryDirectory() as directory:
            config = {'dataset_ids': ['d'], 'dataset_id': 'd', 'similarity_threshold': 0.2,
                      'ragflow_url': 'http://unused', 'ollama_url': 'http://model', 'ollama_model': 'primary',
                      'model_fallbacks': ['primary', 'fallback'],
                      'evaluation_db_path': f'{directory}/eval.sqlite'}
            with patch('nexusai_gateway.search_knowledge', return_value=chunks), patch(
                'nexusai_gateway._post_json', side_effect=[TimeoutError(), {
                    'choices': [{'message': {'content': 'Fare is 10 [1]'}}],
                    'usage': {'prompt_tokens': 20, 'completion_tokens': 5, 'total_tokens': 25},
                }]) as complete, patch('nexusai_gateway.verify_grounded_answer', return_value=(True, {})):
                result = answer_question('What is the fare?', config)
        self.assertEqual(result['model'], 'fallback')
        self.assertEqual(complete.call_count, 2)
        with TemporaryDirectory() as directory:
            usage_config = {**config, 'evaluation_db_path': f'{directory}/eval.sqlite',
                            'model_pricing': {'fallback': {'input_usd_per_million': 2, 'output_usd_per_million': 4,
                                                           'version': 'test-rate-v1', 'source': 'unit-test fixture'}}}
            record_model_usage(result, usage_config, 'tenant-a')
            self.assertEqual(get_model_usage(usage_config, 'tenant-a')['models'][0]['total_tokens'], 25)
            self.assertAlmostEqual(get_model_usage(usage_config, 'tenant-a')['models'][0]['estimated_cost_usd'], 0.00006)
            usage = get_model_usage(usage_config, 'tenant-a')['models'][0]
            self.assertEqual(usage['pricing_version'], 'test-rate-v1')
            self.assertEqual(usage['pricing_source'], 'unit-test fixture')
            self.assertEqual(get_model_usage(usage_config, 'tenant-b')['models'], [])

    def test_malformed_model_completion_records_failure_and_fails_over(self):
        chunks = [{'id': 'c1', 'document_keyword': 'policy.txt', 'dataset_id': 'd', 'content': 'Fare is 10.'}]
        malformed = [{}, {'choices': []}, {'choices': [{'message': {'content': 3}}]}]
        with TemporaryDirectory() as directory:
            config = {'dataset_ids': ['d'], 'similarity_threshold': 0.2,
                      'ragflow_url': 'http://unused', 'ollama_url': 'http://model', 'ollama_model': 'primary',
                      'model_fallbacks': ['primary', 'fallback'],
                      'evaluation_db_path': f'{directory}/eval.sqlite'}
            for index, payload in enumerate(malformed):
                with self.subTest(payload=payload), patch('nexusai_gateway.search_knowledge', return_value=chunks), patch(
                        'nexusai_gateway._post_json', side_effect=[payload, {
                            'choices': [{'message': {'content': 'Fare is 10 [1]'}}]}]) as complete, patch(
                        'nexusai_gateway.verify_grounded_answer', return_value=(True, {})):
                    result = answer_question('What is the fare?', config, tenant_token='tenant-a',
                                             request_id=f'malformed-{index}')
                    self.assertEqual(result['model'], 'fallback')
                    self.assertEqual(complete.call_count, 2)
                    attempts = [attempt for attempt in get_model_attempts(config, 'tenant-a')
                                if attempt['request_id'] == f'malformed-{index}']
                    self.assertCountEqual([attempt['status'] for attempt in attempts], ['failed', 'succeeded'])

    def test_model_usage_marks_cost_unavailable_without_provider_tokens(self):
        with TemporaryDirectory() as directory:
            config = {'evaluation_db_path': f'{directory}/eval.sqlite', 'model_pricing': {'m': {
                'input_usd_per_million': 1, 'output_usd_per_million': 1,
                'version': 'test-rate-v2', 'source': 'unit-test fixture'}}}
            record_model_usage({'model': 'm', 'usage': {}}, config, 'tenant-a')
            row = get_model_usage(config, 'tenant-a')['models'][0]
            self.assertIsNone(row['estimated_cost_usd'])
            self.assertEqual(row['pricing_status'], 'unavailable')

    def test_model_pricing_sample_does_not_treat_local_ollama_as_zero_cost(self):
        sample_path = Path(__file__).resolve().parents[1] / 'config' / 'model-pricing.sample.json'
        sample_pricing = json.loads(sample_path.read_text())
        with TemporaryDirectory() as directory:
            config = {'evaluation_db_path': f'{directory}/eval.sqlite', 'model_pricing': sample_pricing}
            record_model_usage({'model': 'ollama_local', 'usage': {
                'prompt_tokens': 1000, 'completion_tokens': 500, 'total_tokens': 1500,
            }}, config, 'tenant-a')
            row = get_model_usage(config, 'tenant-a')['models'][0]

        self.assertIsNone(row['estimated_cost_usd'])
        self.assertEqual(row['pricing_status'], 'unavailable')

    def test_pricing_configuration_requires_version_source_and_finite_nonnegative_rates(self):
        with self.assertRaisesRegex(ValueError, 'requires input/output rates, version and source'):
            parse_model_pricing({'m': {'input_usd_per_million': 1, 'output_usd_per_million': 2}})
        with self.assertRaisesRegex(ValueError, 'metadata or rate is invalid'):
            parse_model_pricing({'m': {'input_usd_per_million': float('nan'), 'output_usd_per_million': 2,
                                       'version': 'v1', 'source': 'fixture'}})

    def test_usage_ledger_adds_pricing_provenance_columns_to_existing_database(self):
        with TemporaryDirectory() as directory:
            path = f'{directory}/eval.sqlite'
            db = sqlite3.connect(path)
            db.execute('''CREATE TABLE model_usage (id TEXT PRIMARY KEY,tenant_hash TEXT NOT NULL,
                created_at TEXT NOT NULL,model TEXT NOT NULL,prompt_tokens INTEGER,completion_tokens INTEGER,
                total_tokens INTEGER,estimated_cost_usd REAL,pricing_status TEXT NOT NULL)''')
            db.commit()
            db.close()
            config = {'evaluation_db_path': path, 'model_pricing': {'m': {
                'input_usd_per_million': 1, 'output_usd_per_million': 2,
                'version': 'rate-v1', 'source': 'operator schedule'}}}
            record_model_usage({'model': 'm', 'usage': {'prompt_tokens': 10, 'completion_tokens': 5,
                                                        'total_tokens': 15}}, config, 'tenant-a')
            row = get_model_usage(config, 'tenant-a')['models'][0]
            self.assertEqual(row['pricing_version'], 'rate-v1')
            self.assertEqual(row['pricing_source'], 'operator schedule')

    def test_daily_token_budget_reservation_is_atomic_and_settles_actual_usage(self):
        with TemporaryDirectory() as directory:
            config = {'evaluation_db_path': f'{directory}/eval.sqlite',
                      'daily_token_budgets': {'tenant-a': 1000}}
            first = reserve_daily_tokens(config, 'tenant-a', 700)
            with self.assertRaises(QuotaExceeded):
                reserve_daily_tokens(config, 'tenant-a', 301)
            with self.assertRaisesRegex(ValueError, 'exceeded_reserved_token_bound'):
                settle_token_reservation(config, 'tenant-a', first['id'], 701)
            settle_token_reservation(config, 'tenant-a', first['id'], 500)
            second = reserve_daily_tokens(config, 'tenant-a', 500)
            budget = get_model_usage(config, 'tenant-a')['daily_token_budget']
            self.assertEqual(budget['used_or_reserved'], 1000)
            self.assertEqual(budget['remaining'], 0)
            with self.assertRaises(QuotaExceeded):
                reserve_daily_tokens(config, 'tenant-a', 1)
            self.assertEqual(second['reserved_tokens'], 500)

    def test_chat_returns_429_before_provider_call_when_budget_is_exhausted(self):
        with TemporaryDirectory() as directory:
            config = {
                'tenant_tokens': {'tenant-a-token': ['dataset-a']}, 'reviewer_tokens': {}, 'acl_admin_tokens': {},
                'evaluation_db_path': f'{directory}/eval.sqlite', 'model_pricing': {},
                'daily_token_budgets': {'tenant-a-token': 1}, 'model_fallbacks': ['model-a'],
                'ollama_url': 'http://unused', 'similarity_threshold': 0.2,
            }
            with patch('nexusai_gateway.search_knowledge', return_value=[{
                'id': 'chunk-a', 'document_keyword': 'policy.txt', 'dataset_id': 'dataset-a',
                'content': 'Evidence'}]), patch('nexusai_gateway._post_json') as provider:
                status, body = in_process_handler('POST', '/v1/chat', config, 'tenant-a-token',
                                                  {'question': 'Question?'})
            self.assertEqual(status, 429)
            self.assertEqual(body['error'], 'daily_token_budget_exceeded')
            provider.assert_not_called()

    def test_chat_settles_reservation_to_reported_provider_usage(self):
        with TemporaryDirectory() as directory:
            config = {
                'tenant_tokens': {'tenant-a-token': ['dataset-a']}, 'reviewer_tokens': {}, 'acl_admin_tokens': {},
                'evaluation_db_path': f'{directory}/eval.sqlite', 'model_pricing': {},
                'daily_token_budgets': {'tenant-a-token': 3000}, 'model_fallbacks': ['model-a'],
                'ollama_url': 'http://unused', 'similarity_threshold': 0.2,
            }
            with patch('nexusai_gateway.search_knowledge', return_value=[{
                'id': 'chunk-a', 'document_keyword': 'policy.txt', 'dataset_id': 'dataset-a',
                'content': 'Evidence'}]), patch('nexusai_gateway._post_json', return_value={
                    'choices': [{'message': {'content': 'Answer [1]'}}],
                    'usage': {'prompt_tokens': 20, 'completion_tokens': 5, 'total_tokens': 25},
                }), patch('nexusai_gateway.verify_grounded_answer', return_value=(True, {})):
                status, body = in_process_handler('POST', '/v1/chat', config, 'tenant-a-token',
                                                  {'question': 'Question?'})
            self.assertEqual(status, 200)
            self.assertNotIn('_budget_reservation_id', body)
            usage = get_model_usage(config, 'tenant-a-token')
            self.assertEqual(usage['models'][0]['total_tokens'], 25)
            self.assertEqual(usage['daily_token_budget']['used_or_reserved'], 25)

    def test_concurrent_reservations_cannot_overbook_daily_budget(self):
        with TemporaryDirectory() as directory:
            config = {'evaluation_db_path': f'{directory}/eval.sqlite',
                      'daily_token_budgets': {'tenant-a': 500}}

            def reserve_one(_):
                try:
                    return reserve_daily_tokens(config, 'tenant-a', 100) is not None
                except QuotaExceeded:
                    return False

            with ThreadPoolExecutor(max_workers=10) as pool:
                results = list(pool.map(reserve_one, range(10)))
            self.assertEqual(sum(results), 5)
            self.assertEqual(get_model_usage(config, 'tenant-a')['daily_token_budget']['used_or_reserved'], 500)

    def test_model_outage_attempts_at_most_three_configured_models(self):
        chunks = [{'id': 'c1', 'document_keyword': 'policy.txt', 'dataset_id': 'd', 'content': 'Evidence'}]
        with TemporaryDirectory() as directory:
            config = {'dataset_ids': ['d'], 'similarity_threshold': 0.2, 'ragflow_url': 'http://unused',
                      'ollama_url': 'http://model', 'ollama_model': 'm0',
                      'model_fallbacks': ['m0', 'm1', 'm2', 'm3', 'm4'],
                      'evaluation_db_path': f'{directory}/eval.sqlite'}
            with patch('nexusai_gateway.search_knowledge', return_value=chunks), patch(
                'nexusai_gateway._post_json', side_effect=TimeoutError()) as complete:
                with self.assertRaisesRegex(RuntimeError, 'all_configured_models_unavailable'):
                    answer_question('Question?', config)
        self.assertEqual(complete.call_count, 3)

    def test_model_circuit_breaker_opens_then_expires(self):
        model = 'breaker-expiry-test'
        with TemporaryDirectory() as directory:
            config = {'evaluation_db_path': f'{directory}/eval.sqlite'}
            with patch('nexusai_gateway.time.time', return_value=100):
                for _ in range(3):
                    _record_model_failure(config, model)
                self.assertTrue(_model_circuit_open(config, model))
            with patch('nexusai_gateway.time.time', return_value=131):
                self.assertFalse(_model_circuit_open(config, model))

    def test_model_circuit_breaker_survives_new_configuration_context(self):
        model = 'breaker-persistence-test'
        with TemporaryDirectory() as directory, patch('nexusai_gateway.time.time', return_value=100):
            config = {'evaluation_db_path': f'{directory}/eval.sqlite'}
            for _ in range(3):
                _record_model_failure(config, model)
            reloaded_config = {'evaluation_db_path': f'{directory}/eval.sqlite'}
            self.assertTrue(_model_circuit_open(reloaded_config, model))
            _record_model_success(reloaded_config, model)
            self.assertFalse(_model_circuit_open(config, model))

    def test_concurrent_model_failures_open_durable_breaker(self):
        model = 'breaker-concurrent-test'
        with TemporaryDirectory() as directory, patch('nexusai_gateway.time.time', return_value=100):
            config = {'evaluation_db_path': f'{directory}/eval.sqlite'}
            with ThreadPoolExecutor(max_workers=8) as pool:
                list(pool.map(lambda _: _record_model_failure(config, model), range(8)))
            self.assertTrue(_model_circuit_open({'evaluation_db_path': config['evaluation_db_path']}, model))

    def test_model_attempts_are_persisted_and_tenant_scoped(self):
        with TemporaryDirectory() as directory:
            config = {'evaluation_db_path': f'{directory}/eval.sqlite'}
            record_model_attempt(config, 'tenant-a', 'req-1', 'model-bad', 'failed', 17, 'TimeoutError')
            record_model_attempt(config, 'tenant-a', 'req-1', 'model-good', 'succeeded', 8)
            # Reopening through the public reader proves the audit data is in SQLite, not process memory.
            attempts = get_model_attempts(config, 'tenant-a')
            self.assertEqual({item['status'] for item in attempts}, {'failed', 'succeeded'})
            failed = next(item for item in attempts if item['status'] == 'failed')
            self.assertEqual((failed['request_id'], failed['model'], failed['error_type']),
                             ('req-1', 'model-bad', 'TimeoutError'))
            self.assertEqual(get_model_attempts(config, 'tenant-b'), [])

    def test_open_model_attempt_is_logged_as_skipped(self):
        with TemporaryDirectory() as directory:
            model = 'breaker-durable-skip-test'
            config = {'dataset_ids': ['d'], 'similarity_threshold': 0.2, 'ragflow_url': 'http://unused',
                      'ollama_url': 'http://model', 'ollama_model': model,
                      'model_fallbacks': [model, 'available-model'],
                      'evaluation_db_path': f'{directory}/eval.sqlite'}
            with patch('nexusai_gateway.time.time', return_value=100):
                for _ in range(3):
                    _record_model_failure(config, model)
                response = {'choices': [{'message': {'content': 'Supported [1]'}}],
                            'usage': {'total_tokens': 12}}
                with patch('nexusai_gateway.search_knowledge', return_value=[{
                    'id': 'c1', 'document_keyword': 'policy.txt', 'dataset_id': 'd', 'content': 'Evidence'}]), patch(
                    'nexusai_gateway._post_json', return_value=response), patch(
                    'nexusai_gateway.verify_grounded_answer', return_value=(True, {})):
                    answer_question('Question?', config, tenant_token='tenant-a', request_id='req-skip')
            attempts = get_model_attempts(config, 'tenant-a')
            self.assertEqual({(item['model'], item['status']) for item in attempts},
                             {(model, 'skipped_open'), ('available-model', 'succeeded')})

    def test_open_model_is_skipped_for_next_available_fallback(self):
        model = 'breaker-open-test'
        with TemporaryDirectory() as directory:
            config = {'evaluation_db_path': f'{directory}/eval.sqlite'}
            with patch('nexusai_gateway.time.time', return_value=100):
                for _ in range(3):
                    _record_model_failure(config, model)
                chunks = [{'id': 'c1', 'document_keyword': 'policy.txt', 'dataset_id': 'd', 'content': 'Evidence'}]
                response = {'choices': [{'message': {'content': 'Supported [1]'}}],
                            'usage': {'total_tokens': 12}}
                with patch('nexusai_gateway.search_knowledge', return_value=chunks), patch(
                    'nexusai_gateway._post_json', return_value=response) as complete, patch(
                    'nexusai_gateway.verify_grounded_answer', return_value=(True, {})):
                    result = answer_question('Question?', {'dataset_ids': ['d'], 'similarity_threshold': 0.2,
                        'ollama_url': 'http://unused', 'ollama_model': model, 'evaluation_db_path': f'{directory}/eval.sqlite',
                        'model_fallbacks': [model, 'breaker-fallback']})
                self.assertEqual(result['model'], 'breaker-fallback')
                self.assertEqual(complete.call_count, 1)
                self.assertEqual(complete.call_args.args[1]['model'], 'breaker-fallback')

    def test_all_model_outage_returns_http_503(self):
        with TemporaryDirectory() as directory:
            config = {'tenant_tokens': {'tenant-a-token': ['dataset-a']}, 'reviewer_tokens': {},
                'acl_admin_tokens': {}, 'evaluation_db_path': f'{directory}/eval.sqlite', 'model_pricing': {},
                'model_fallbacks': ['http-outage-a', 'http-outage-b'], 'ollama_url': 'http://unused',
                'similarity_threshold': 0.2}
            with patch('nexusai_gateway.search_knowledge', return_value=[{
                'id': 'chunk-a', 'document_keyword': 'policy.txt', 'dataset_id': 'dataset-a', 'content': 'Evidence'}]), patch(
                'nexusai_gateway._post_json', side_effect=TimeoutError()) as provider:
                status, body = in_process_handler('POST', '/v1/chat', config, 'tenant-a-token',
                                                  {'question': 'Question?'})
            self.assertEqual(status, 503)
            self.assertEqual(body['error'], 'all_models_unavailable')
            self.assertEqual(provider.call_count, 2)

    def test_bearer_resolves_only_its_configured_dataset(self):
        scopes = {'tenant-a-token': ['dataset-a'], 'tenant-b-token': ['dataset-b']}
        self.assertEqual(resolve_dataset_scope('Bearer tenant-a-token', scopes), ['dataset-a'])
        self.assertEqual(resolve_dataset_scope('Bearer tenant-b-token', scopes), ['dataset-b'])

    def test_missing_or_unknown_bearer_has_no_scope(self):
        scopes = {'tenant-a-token': ['dataset-a']}
        self.assertIsNone(resolve_dataset_scope('', scopes))
        self.assertIsNone(resolve_dataset_scope('Bearer tenant-b-token', scopes))
        self.assertIsNone(resolve_dataset_scope('tenant-a-token', scopes))

    def test_document_acl_grant_revision_and_revoke_fail_closed(self):
        with TemporaryDirectory() as directory:
            config = {
                'evaluation_db_path': f'{directory}/eval.sqlite',
                'principal_tokens': {'tenant-a': 'a-secret', 'tenant-b': 'b-secret'},
                'tenant_tokens': {'a-secret': ['dataset-1'], 'b-secret': ['dataset-1']},
                'ragflow_url': 'http://ragflow.invalid', 'ragflow_token': 'upstream-secret',
            }
            self.assertEqual(get_document_acl_filter(['dataset-1'], 'a-secret', config), {'dataset-1': None})
            with patch('nexusai_gateway._get_json', return_value={'code': 0, 'data': {'docs': [{'id': 'doc-1'}]}}):
                created = update_document_acl('doc-1', 'dataset-1', ['tenant-a'], 0, 'admin-secret', config)
            self.assertEqual(created['revision'], 1)
            self.assertEqual(get_document_acl_filter(['dataset-1'], 'a-secret', config), {'dataset-1': ['doc-1']})
            self.assertEqual(get_document_acl_filter(['dataset-1'], 'b-secret', config), {'dataset-1': []})
            with patch('nexusai_gateway._get_json', return_value={'code': 0, 'data': {'docs': [{'id': 'doc-1'}]}}):
                with self.assertRaises(RuntimeError):
                    update_document_acl('doc-1', 'dataset-1', ['tenant-b'], 0, 'admin-secret', config)
                revoked = update_document_acl('doc-1', 'dataset-1', [], 1, 'admin-secret', config)
            self.assertEqual(revoked['revision'], 2)
            self.assertEqual(get_document_acl_filter(['dataset-1'], 'a-secret', config), {'dataset-1': []})
            with self.assertRaises(ValueError):
                with patch('nexusai_gateway._get_json', return_value={'code': 0, 'data': {'docs': []}}):
                    update_document_acl('doc-guessed', 'dataset-1', ['unknown-principal'], 0, 'admin-secret', config)

    def test_evaluation_persists_by_tenant_and_hides_other_tenant(self):
        with TemporaryDirectory() as directory:
            config = {'evaluation_db_path': f'{directory}/eval.sqlite', 'dataset_ids': ['dataset-a']}
            cases = [{'query': 'fare', 'expected_terms': ['4,500,000']}, {'query': 'unrelated', 'expect_empty': True}]
            with patch('nexusai_gateway.search_knowledge', side_effect=[
                [{'id': 'chunk-1', 'content': 'Fare 4,500,000 VND', 'similarity': 0.9}], [],
            ]):
                created = create_evaluation(cases, config, 'tenant-a')
            self.assertEqual(created['retrieval_hit_rate'], 1.0)
            self.assertEqual(get_evaluation(created['id'], config, 'tenant-a'), created)
            self.assertIsNone(get_evaluation(created['id'], config, 'tenant-b'))

    def test_evaluation_rejects_missing_or_unsupported_expectations(self):
        with self.assertRaises(ValueError):
            run_evaluation([{'query': 'fare'}], {})
        with self.assertRaises(ValueError):
            run_evaluation([{'query': 'fare', 'expected_terms': ['fare'], 'dataset_ids': ['other']}], {})

    def test_evaluation_reports_ranked_document_citation_abstain_and_latency_metrics(self):
        cases = [
            {'query': 'fare', 'expected_terms': ['4,500,000'], 'expected_document': 'policy.txt'},
            {'query': 'out of domain', 'expect_empty': True},
        ]
        with patch('nexusai_gateway.search_knowledge', side_effect=[
            [{'id': 'chunk-1', 'document_keyword': 'policy.txt', 'content': 'Fare 4,500,000 VND', 'similarity': 0.9}], [],
        ]):
            result = run_evaluation(cases, {})
        self.assertEqual(result['recall_at_1'], 1.0)
        self.assertEqual(result['recall_at_5'], 1.0)
        self.assertEqual(result['mrr'], 1.0)
        self.assertEqual(result['citation_accuracy'], 1.0)
        self.assertEqual(result['abstain_accuracy'], 1.0)
        self.assertGreaterEqual(result['mean_latency_ms'], 0)

    def test_evaluation_requires_expected_terms_in_the_cited_document(self):
        cases = [{'query': 'change fee', 'expected_terms': ['100,000 VND'], 'expected_document': 'changes.txt'}]
        chunks = [
            {'id': 'wrong', 'document_keyword': 'policy.txt', 'content': 'A 100,000 VND fee applies.', 'similarity': 0.99},
            {'id': 'right', 'document_keyword': 'changes.txt', 'content': 'One date change is allowed.', 'similarity': 0.8},
        ]
        with patch('nexusai_gateway.search_knowledge', return_value=chunks):
            result = run_evaluation(cases, {})
        self.assertEqual(result['recall_at_5'], 1.0)
        self.assertEqual(result['citation_accuracy'], 1.0)
        self.assertEqual(result['cases'][0]['terms_correct'], False)
        self.assertEqual(result['passed_cases'], 0)

    def test_evaluation_accepts_declared_bilingual_terms_and_document_variants(self):
        cases = [{
            'query': 'How many checked bags are free?',
            'expected_term_groups': [['one bag', 'một kiện']],
            'expected_documents': ['luggage-en.txt', 'luggage-vi.txt'],
        }]
        chunks = [{'id': 'vi', 'document_keyword': 'luggage-vi.txt',
                   'content': 'Mỗi hành khách được ký gửi miễn phí một kiện.', 'similarity': 0.9}]
        with patch('nexusai_gateway.search_knowledge', return_value=chunks):
            result = run_evaluation(cases, {})
        self.assertEqual(result['passed_cases'], 1)
        self.assertEqual(result['recall_at_1'], 1.0)
        self.assertEqual(result['cases'][0]['terms_correct'], True)

    def test_approval_reviewer_gate_and_execution_are_durable_and_one_time(self):
        with TemporaryDirectory() as directory:
            config = {'evaluation_db_path': f'{directory}/eval.sqlite'}
            scope = ['dataset-a']
            approval = create_approval({'order_id': 'order-1', 'amount_minor': 12345, 'reason': 'Refund test'}, config, scope, 'requester')
            self.assertEqual(approval['status'], 'pending')
            self.assertIsNone(get_approval(approval['id'], config, ['dataset-b'], 'requester'))
            approved = decide_approval(approval['id'], 'approve', 0, config, scope, 'reviewer')
            self.assertEqual(approved['status'], 'approved')
            with self.assertRaises(RuntimeError):
                decide_approval(approval['id'], 'reject', 0, config, scope, 'reviewer')
            first = execute_approval(approval['id'], config, scope, 'requester')
            second = execute_approval(approval['id'], config, scope, 'requester')
            self.assertEqual(first, second)
            self.assertEqual(first['status'], 'sandbox_refund_recorded')
            self.assertFalse(first['external_provider_called'])
            self.assertEqual(get_approval(approval['id'], config, scope, 'requester')['execution_count'], 1)

    def test_approval_is_requester_bound_and_rejects_self_review(self):
        with TemporaryDirectory() as directory:
            config = {'evaluation_db_path': f'{directory}/eval.sqlite'}
            scope = ['dataset-a']
            approval = create_approval({'order_id': 'order-1', 'amount_minor': 12345,
                                        'reason': 'Refund test'}, config, scope, 'requester')
            self.assertIsNone(get_approval(approval['id'], config, scope, 'other-requester'))
            self.assertIsNone(execute_approval(approval['id'], config, scope, 'other-requester'))
            with self.assertRaisesRegex(RuntimeError, 'self_approval_denied'):
                decide_approval(approval['id'], 'approve', 0, config, scope, 'requester')
            self.assertEqual(get_approval(approval['id'], config, scope, 'requester')['status'], 'pending')
            decide_approval(approval['id'], 'approve', 0, config, scope, 'independent-reviewer')
            self.assertIsNone(execute_approval(approval['id'], config, scope, 'other-requester'))
            result = execute_approval(approval['id'], config, scope, 'requester')
        self.assertEqual(result['status'], 'sandbox_refund_recorded')
        self.assertFalse(result['external_provider_called'])

    def test_concurrent_approval_decisions_allow_only_one_revision_winner(self):
        with TemporaryDirectory() as directory:
            config = {'evaluation_db_path': f'{directory}/eval.sqlite'}
            scope = ['dataset-a']
            approval = create_approval({'order_id': 'synthetic-order', 'amount_minor': 12345,
                                        'reason': 'Synthetic refund'}, config, scope, 'requester')
            barrier = threading.Barrier(2)

            def decide(decision):
                barrier.wait()
                try:
                    result = decide_approval(approval['id'], decision, 0, config, scope, f'reviewer-{decision}')
                    return ('success', result['status'])
                except RuntimeError as error:
                    return ('conflict', str(error))

            with ThreadPoolExecutor(max_workers=2) as executor:
                outcomes = list(executor.map(decide, ('approve', 'reject')))
            persisted = get_approval(approval['id'], config, scope, 'requester')
        self.assertEqual(sum(outcome[0] == 'success' for outcome in outcomes), 1)
        self.assertEqual(sum(outcome == ('conflict', 'stale_or_final_approval') for outcome in outcomes), 1)
        self.assertIn(persisted['status'], {'approved', 'rejected'})
        self.assertEqual(persisted['revision'], 1)

    def test_concurrent_approval_execution_replays_one_persisted_result(self):
        with TemporaryDirectory() as directory:
            config = {'evaluation_db_path': f'{directory}/eval.sqlite'}
            scope = ['dataset-a']
            approval = create_approval({'order_id': 'synthetic-order', 'amount_minor': 12345,
                                        'reason': 'Synthetic refund'}, config, scope, 'requester')
            decide_approval(approval['id'], 'approve', 0, config, scope, 'reviewer')
            barrier = threading.Barrier(2)

            def execute():
                barrier.wait()
                return execute_approval(approval['id'], config, scope, 'requester')

            with ThreadPoolExecutor(max_workers=2) as executor:
                first, second = list(executor.map(lambda _index: execute(), range(2)))
            persisted = get_approval(approval['id'], config, scope, 'requester')
        self.assertEqual(first, second)
        self.assertEqual(first['status'], 'sandbox_refund_recorded')
        self.assertEqual(first['amount_minor'], 12345)
        self.assertEqual(persisted['execution_count'], 1)

    def test_policy_revision_change_blocks_decision(self):
        with TemporaryDirectory() as directory:
            config = {'evaluation_db_path': f'{directory}/eval.sqlite', 'policy_revision': 'policy-v1'}
            approval = create_approval({'order_id': 'order-1', 'amount_minor': 12345, 'reason': 'Refund test'},
                                       config, ['dataset-a'], 'tenant-a-token')
            self.assertEqual(approval['policy_revision'], 'policy-v1')
            changed = {**config, 'policy_revision': 'policy-v2'}
            with self.assertRaisesRegex(RuntimeError, 'approval_policy_changed'):
                decide_approval(approval['id'], 'approve', 0, changed, ['dataset-a'], 'reviewer')


if __name__ == '__main__':
    unittest.main()
