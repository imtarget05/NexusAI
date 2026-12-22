"""Validate clamd responses without opening a socket or starting a scanner."""
import unittest
from unittest.mock import patch

from nexusai_gateway import MalwareDetectedError, MalwareScannerUnavailableError, _scan_document_with_clamd


class FakeClamdSocket:
    def __init__(self, response):
        self.responses = list(response) if isinstance(response, (list, tuple)) else [response]
        self.sent = bytearray()

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def settimeout(self, _timeout):
        pass

    def sendall(self, data):
        self.sent.extend(data)

    def recv(self, _size):
        if not self.responses:
            return b''
        return self.responses.pop(0)


class ClamdProtocolTests(unittest.TestCase):
    def test_scan_cannot_be_disabled_by_runtime_config(self):
        with patch('nexusai_gateway.socket.create_connection') as connect:
            with self.assertRaisesRegex(MalwareScannerUnavailableError, 'malware_scanning_required'):
                _scan_document_with_clamd(b'synthetic document', {'malware_scan_required': False})
        connect.assert_not_called()

    def scan_with_response(self, response):
        scanner = FakeClamdSocket(response)
        with patch('nexusai_gateway.socket.create_connection', return_value=scanner) as connect:
            _scan_document_with_clamd(b'synthetic document', {
                'malware_scan_required': True, 'clamd_host': '127.0.0.1', 'clamd_port': 3310,
            })
        connect.assert_called_once_with(('127.0.0.1', 3310), timeout=5)
        self.assertTrue(bytes(scanner.sent).startswith(b'zINSTREAM\0'))
        self.assertTrue(bytes(scanner.sent).endswith(b'\0\0\0\0'))

    def test_exact_clean_clamd_response_is_accepted(self):
        self.scan_with_response(b'stream: OK\n')

    def test_fragmented_clean_response_is_accepted(self):
        self.scan_with_response([b'stream: ', b'O', b'K\n'])

    def test_infected_clamd_response_is_rejected(self):
        with self.assertRaisesRegex(MalwareDetectedError, 'malware_detected'):
            self.scan_with_response(b'stream: Eicar-Test-Signature FOUND\n')

    def test_malformed_ok_suffix_fails_closed(self):
        for payload in (b'not clamd OK\n', b'stream: not-a-clean-result OK\n', b''):
            with self.subTest(payload=payload):
                with self.assertRaisesRegex(MalwareScannerUnavailableError, 'malware_scanner_unavailable'):
                    self.scan_with_response(payload)

    def test_empty_signature_found_response_fails_closed(self):
        with self.assertRaisesRegex(MalwareScannerUnavailableError, 'malware_scanner_unavailable'):
            self.scan_with_response(b'stream:  FOUND\n')

    def test_connection_failure_fails_closed(self):
        with patch('nexusai_gateway.socket.create_connection', side_effect=ConnectionRefusedError):
            with self.assertRaisesRegex(MalwareScannerUnavailableError, 'malware_scanner_unavailable'):
                _scan_document_with_clamd(b'synthetic document', {
                    'malware_scan_required': True, 'clamd_host': '127.0.0.1', 'clamd_port': 3310,
                })


if __name__ == '__main__':
    unittest.main()
