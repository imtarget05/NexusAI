"""Configured upstream URLs must use network HTTP schemes."""
import unittest
from email.message import Message
from io import BytesIO
from unittest.mock import patch
from urllib.error import URLError
from urllib.request import Request

from nexusai_gateway import _get_json, _post_json, _ValidatedHTTPRedirectHandler


class UpstreamUrlTests(unittest.TestCase):
    def test_http_and_https_urls_are_allowed(self):
        from nexusai_gateway import validate_upstream_url

        self.assertEqual(validate_upstream_url('http://127.0.0.1:9388/api'), 'http://127.0.0.1:9388/api')
        self.assertEqual(validate_upstream_url('https://ragflow.example/api'), 'https://ragflow.example/api')

    def test_non_http_scheme_is_rejected_before_opener_creation(self):
        with patch('nexusai_gateway.build_opener') as build_opener, \
             self.assertRaisesRegex(ValueError, 'upstream_url_invalid'):
            _get_json('file:///etc/passwd')
        build_opener.assert_not_called()

    def test_url_userinfo_is_rejected_before_opener_creation(self):
        with patch('nexusai_gateway.build_opener') as build_opener, \
             self.assertRaisesRegex(ValueError, 'upstream_url_invalid'):
            _post_json('http://user:password@127.0.0.1/api', {})
        build_opener.assert_not_called()

    def test_malformed_port_is_rejected_before_opener_creation(self):
        with patch('nexusai_gateway.build_opener') as build_opener, \
             self.assertRaisesRegex(ValueError, 'upstream_url_invalid'):
            _get_json('http://127.0.0.1:invalid/api')
        build_opener.assert_not_called()

    def test_missing_hostname_is_rejected_before_opener_creation(self):
        with patch('nexusai_gateway.build_opener') as build_opener, \
             self.assertRaisesRegex(ValueError, 'upstream_url_invalid'):
            _get_json('http:///api')
        build_opener.assert_not_called()

    def test_redirect_to_another_origin_is_rejected(self):
        handler = _ValidatedHTTPRedirectHandler()
        with self.assertRaisesRegex(URLError, 'upstream_redirect_origin_changed'):
            handler.redirect_request(Request('http://ragflow.local/api'), BytesIO(), 302, 'Found',
                                     Message(), 'http://127.0.0.1/secret')

    def test_redirect_to_file_scheme_is_rejected(self):
        handler = _ValidatedHTTPRedirectHandler()
        with self.assertRaisesRegex(ValueError, 'upstream_url_invalid'):
            handler.redirect_request(Request('http://ragflow.local/api'), BytesIO(), 302, 'Found',
                                     Message(), 'file:///etc/passwd')

    def test_redirect_without_hostname_is_rejected(self):
        handler = _ValidatedHTTPRedirectHandler()
        with self.assertRaisesRegex(ValueError, 'upstream_url_invalid'):
            handler.redirect_request(Request('http://ragflow.local/api'), BytesIO(), 302, 'Found',
                                     Message(), 'http:///secret')

    def test_same_origin_redirect_is_allowed_without_network_io(self):
        handler = _ValidatedHTTPRedirectHandler()
        redirected = handler.redirect_request(Request('http://ragflow.local/api'), BytesIO(), 302, 'Found',
                                              Message(), 'http://ragflow.local/api/v2')

        self.assertEqual(redirected.full_url, 'http://ragflow.local/api/v2')

    def test_opener_uses_validating_redirect_handler(self):
        from urllib.request import HTTPRedirectHandler, build_opener

        opener = build_opener(_ValidatedHTTPRedirectHandler)
        redirect_handlers = [handler for handler in opener.handlers if isinstance(handler, HTTPRedirectHandler)]

        self.assertEqual(len(redirect_handlers), 1)
        self.assertIsInstance(redirect_handlers[0], _ValidatedHTTPRedirectHandler)


if __name__ == '__main__':
    unittest.main()
