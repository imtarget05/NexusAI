"""Exercise upload-to-scanner failure paths without sockets or shared state."""
import io
import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from nexusai_gateway import (
    MAX_DOCUMENT_BYTES,
    Handler,
    MalwareDetectedError,
    MalwareScannerUnavailableError,
)


def multipart_upload(filename='synthetic.txt'):
    boundary = 'nexusai-synthetic-boundary'
    body = multipart_body(boundary, [
        ('Content-Disposition: form-data; name="dataset_id"', 'synthetic-dataset'),
        ((f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
          'Content-Type: text/plain; charset=utf-8'), 'synthetic document body'),
    ])
    return boundary, body


def multipart_body(boundary, parts):
    chunks = []
    for headers, payload in parts:
        chunks.append(f'--{boundary}\r\n{headers}\r\n\r\n{payload}\r\n'.encode())
    chunks.append(f'--{boundary}--\r\n'.encode())
    return b''.join(chunks)


def upload_handler(filename='synthetic.txt', body=None, content_type=None):
    boundary, default_body = multipart_upload(filename)
    body = default_body if body is None else body
    handler = Handler.__new__(Handler)
    handler.path = '/v1/documents'
    handler.headers = {
        'Authorization': 'Bearer tenant-token',
        'Content-Length': str(len(body)),
        'Content-Type': content_type or f'multipart/form-data; boundary={boundary}',
        'Idempotency-Key': 'synthetic-upload-key',
    }
    handler.rfile = io.BytesIO(body)
    handler.wfile = io.BytesIO()
    handler.server = SimpleNamespace(config={
        'tenant_tokens': {'tenant-token': ['synthetic-dataset']},
        'reviewer_tokens': {},
        'malware_scan_required': True,
    })
    handler.send_response = Mock()
    handler.send_header = Mock()
    handler.end_headers = Mock()
    return handler


class UploadMalwareFailClosedTests(unittest.TestCase):
    def test_upload_to_dataset_outside_tenant_scope_stops_before_scanner_or_persistence(self):
        from nexusai_gateway import ingest_document

        config = {'dataset_ids': ['dataset-a'], 'malware_scan_required': True}
        with patch('nexusai_gateway._scan_document_with_clamd') as scanner, \
             patch('nexusai_gateway._evaluation_database') as evaluation_database, \
             patch('nexusai_gateway._get_json') as ragflow_request, \
             self.assertRaisesRegex(PermissionError, 'dataset_scope_denied'):
            ingest_document('dataset-b', 'synthetic.txt', b'synthetic document',
                            'synthetic-key', config, 'tenant-token')

        scanner.assert_not_called()
        evaluation_database.assert_not_called()
        ragflow_request.assert_not_called()

    def test_upload_acl_rejects_principal_outside_target_dataset_before_persistence(self):
        from nexusai_gateway import ingest_document

        config = {
            'dataset_ids': ['dataset-b'],
            'malware_scan_required': True,
            'tenant_tokens': {'principal-a-token': ['dataset-a']},
            'principal_tokens': {'principal-a': 'principal-a-token'},
        }
        with patch('nexusai_gateway._scan_document_with_clamd'), \
             patch('nexusai_gateway._evaluation_database') as evaluation_database, \
             patch('nexusai_gateway._get_json') as ragflow_request, \
             self.assertRaisesRegex(ValueError, 'principal_not_assigned_to_dataset'):
            ingest_document('dataset-b', 'synthetic.txt', b'synthetic document',
                            'synthetic-key', config, 'tenant-token', acl_principals=['principal-a'])

        evaluation_database.assert_not_called()
        ragflow_request.assert_not_called()

    def test_malformed_multipart_shapes_stop_before_scanner_or_persistence(self):
        boundary = 'nexusai-synthetic-boundary'
        malformed_cases = (
            ('application/json', multipart_upload()[1], 'multipart/form-data with boundary is required'),
            ('multipart/form-data', multipart_upload()[1], 'multipart/form-data with boundary is required'),
            (f'multipart/form-data; boundary={boundary}', multipart_body(boundary, [
                ('Content-Disposition: form-data; name="dataset_id"', 'synthetic-dataset'),
            ]), 'file and dataset_id are required'),
            (f'multipart/form-data; boundary={boundary}', multipart_body(boundary, [
                ('Content-Disposition: form-data; name="file"; filename="synthetic.txt"', 'content'),
            ]), 'file and dataset_id are required'),
            (f'multipart/form-data; boundary={boundary}', multipart_body(boundary, [
                ('Content-Disposition: form-data; name="dataset_id"', 'synthetic-dataset'),
                ('Content-Disposition: form-data; name="dataset_id"', 'other-dataset'),
                ('Content-Disposition: form-data; name="file"; filename="synthetic.txt"', 'content'),
            ]), 'unknown or duplicate multipart field'),
            (f'multipart/form-data; boundary={boundary}', multipart_body(boundary, [
                ('Content-Disposition: form-data; name="dataset_id"', 'synthetic-dataset'),
                ('Content-Disposition: form-data; name="file"; filename="first.txt"', 'first'),
                ('Content-Disposition: form-data; name="file"; filename="second.txt"', 'second'),
            ]), 'exactly one file field is required'),
            (f'multipart/form-data; boundary={boundary}', multipart_body(boundary, [
                ('Content-Disposition: form-data; name="dataset_id"', 'synthetic-dataset'),
                ('Content-Disposition: form-data; name="acl_principals"', '{not-json'),
                ('Content-Disposition: form-data; name="file"; filename="synthetic.txt"', 'content'),
            ]), 'acl_principals must be a JSON array'),
        )
        for content_type, body, expected_error in malformed_cases:
            with self.subTest(expected_error=expected_error):
                handler = upload_handler(body=body, content_type=content_type)
                with patch('nexusai_gateway._scan_document_with_clamd') as scanner, \
                     patch('nexusai_gateway._evaluation_database') as evaluation_database, \
                     patch('nexusai_gateway._get_json') as ragflow_request:
                    Handler.do_POST(handler)
                handler.send_response.assert_called_once_with(422)
                self.assertEqual(json.loads(handler.wfile.getvalue()), {'error': expected_error})
                scanner.assert_not_called()
                evaluation_database.assert_not_called()
                ragflow_request.assert_not_called()

    def test_multipart_path_and_crlf_filenames_cannot_reach_persistence(self):
        cases = (
            ('../secret.txt', 'safe .*filename'),
            ('safe\r\nX-Injected: yes.txt', 'unsupported_document_type'),
            ('safe".txt', 'unsupported_document_type'),
            ('semi;colon.txt', 'safe .*filename'),
        )
        for filename, expected_error in cases:
            with self.subTest(filename=filename):
                handler = upload_handler(filename)
                with patch('nexusai_gateway._scan_document_with_clamd') as scanner, \
                     patch('nexusai_gateway._evaluation_database') as evaluation_database, \
                     patch('nexusai_gateway._get_json') as ragflow_request:
                    Handler.do_POST(handler)
                handler.send_response.assert_called_once_with(422)
                self.assertRegex(json.loads(handler.wfile.getvalue())['error'], expected_error)
                scanner.assert_not_called()
                evaluation_database.assert_not_called()
                ragflow_request.assert_not_called()

    def test_oversized_multipart_request_is_rejected_before_body_read(self):
        handler = upload_handler()
        handler.headers['Content-Length'] = str(MAX_DOCUMENT_BYTES + 16 * 1024 + 1)
        handler.rfile = Mock()
        with patch('nexusai_gateway._scan_document_with_clamd') as scanner, \
             patch('nexusai_gateway._evaluation_database') as evaluation_database, \
             patch('nexusai_gateway._get_json') as ragflow_request:
            Handler.do_POST(handler)

        handler.send_response.assert_called_once_with(413)
        self.assertEqual(json.loads(handler.wfile.getvalue()), {'error': 'body_too_large'})
        handler.rfile.read.assert_not_called()
        scanner.assert_not_called()
        evaluation_database.assert_not_called()
        ragflow_request.assert_not_called()

    def test_unsupported_file_type_is_rejected_before_scanning_or_persistence(self):
        from nexusai_gateway import ingest_document

        config = {'dataset_ids': ['synthetic-dataset'], 'malware_scan_required': True}
        with patch('nexusai_gateway._scan_document_with_clamd') as scanner, \
             patch('nexusai_gateway._evaluation_database') as evaluation_database, \
             patch('nexusai_gateway._get_json') as ragflow_request, \
             self.assertRaisesRegex(ValueError, 'unsupported_document_type'):
            ingest_document('synthetic-dataset', 'synthetic.exe', b'synthetic bytes',
                            'synthetic-key', config, 'tenant-token')

        scanner.assert_not_called()
        evaluation_database.assert_not_called()
        ragflow_request.assert_not_called()

    def test_same_key_replay_attempt_scans_before_idempotency_lookup(self):
        from nexusai_gateway import ingest_document

        config = {'dataset_ids': ['synthetic-dataset'], 'malware_scan_required': True}
        with patch('nexusai_gateway._scan_document_with_clamd',
                   side_effect=MalwareScannerUnavailableError('malware_scanner_unavailable')) as scanner, \
             patch('nexusai_gateway._evaluation_database') as evaluation_database, \
             self.assertRaisesRegex(MalwareScannerUnavailableError, 'malware_scanner_unavailable'):
            ingest_document('synthetic-dataset', 'synthetic.txt', b'synthetic document',
                            'existing-synthetic-key', config, 'tenant-token')

        scanner.assert_called_once()
        evaluation_database.assert_not_called()

    def test_unsafe_filename_is_rejected_before_ledger_or_ragflow(self):
        from nexusai_gateway import ingest_document

        config = {'dataset_ids': ['synthetic-dataset'], 'malware_scan_required': True}
        for filename in ('../secret.txt', 'safe\r\nX-Injected: yes.txt'):
            with self.subTest(filename=filename), \
                 patch('nexusai_gateway._scan_document_with_clamd'), \
                 patch('nexusai_gateway._evaluation_database') as evaluation_database, \
                 patch('nexusai_gateway._get_json') as ragflow_request:
                with self.assertRaisesRegex(ValueError, 'safe .*filename'):
                    ingest_document('synthetic-dataset', filename, b'synthetic document',
                                    'synthetic-key', config, 'tenant-token')
                evaluation_database.assert_not_called()
                ragflow_request.assert_not_called()

    def assert_blocked_before_ledger_or_ragflow(self, scanner_error, expected_status, expected_error):
        handler = upload_handler()
        with patch('nexusai_gateway._scan_document_with_clamd', side_effect=scanner_error) as scanner, \
             patch('nexusai_gateway._evaluation_database') as evaluation_database, \
             patch('nexusai_gateway._get_json') as ragflow_request:
            Handler.do_POST(handler)

        handler.send_response.assert_called_once_with(expected_status)
        self.assertEqual(json.loads(handler.wfile.getvalue()), {'error': expected_error})
        scanner.assert_called_once()
        self.assertEqual(scanner.call_args.args[0], b'synthetic document body')
        evaluation_database.assert_not_called()
        ragflow_request.assert_not_called()

    def test_detected_signature_returns_422_before_ledger_or_ragflow(self):
        self.assert_blocked_before_ledger_or_ragflow(
            MalwareDetectedError('malware_detected'), 422, 'malware_detected')

    def test_unavailable_scanner_returns_503_before_ledger_or_ragflow(self):
        self.assert_blocked_before_ledger_or_ragflow(
            MalwareScannerUnavailableError('malware_scanner_unavailable'),
            503,
            'malware_scanner_unavailable',
        )


if __name__ == '__main__':
    unittest.main()
