"""Pure unit coverage for credential-bearing CRM redirect handling."""
import unittest
from urllib.error import URLError
from urllib.request import Request

from nexusai_connectors import (
    ConnectorSettings,
    CRMAdapter,
    _open_crm_request,
    _SameOriginRedirectHandler,
)


class CRMRedirectTests(unittest.TestCase):
    def setUp(self):
        self.handler = _SameOriginRedirectHandler()
        self.request = Request('https://crm.example.test/v1/customers/synthetic-id',
                               headers={'Authorization': 'Bearer synthetic-token'})

    def test_same_origin_redirect_is_allowed(self):
        redirected = self.handler.redirect_request(
            self.request, None, 302, 'Found', {}, 'https://crm.example.test/v1/customers/next')
        self.assertIsNotNone(redirected)

    def test_cross_origin_redirect_is_rejected_before_open(self):
        with self.assertRaisesRegex(URLError, 'crm_redirect_origin_changed'):
            self.handler.redirect_request(
                self.request, None, 302, 'Found', {}, 'https://attacker.example.test/collect')

    def test_scheme_and_port_changes_are_rejected(self):
        for target in ('http://crm.example.test/v1/next', 'https://crm.example.test:8443/v1/next'):
            with self.subTest(target=target), self.assertRaisesRegex(URLError, 'crm_redirect_origin_changed'):
                self.handler.redirect_request(self.request, None, 302, 'Found', {}, target)

    def test_non_http_initial_url_is_rejected_before_opener_creation(self):
        with self.assertRaisesRegex(URLError, 'crm_upstream_url_invalid'):
            _open_crm_request(Request('file:///tmp/synthetic'), timeout=1)

    def test_crm_adapter_rejects_non_finite_or_non_positive_limits(self):
        for timeout in (float('nan'), float('inf'), 0, -1):
            with self.subTest(timeout=timeout), self.assertRaisesRegex(
                    ValueError, 'crm_limits_must_be_finite_and_positive'):
                CRMAdapter(ConnectorSettings('https://crm.example.test', 'synthetic-token',
                                             timeout_seconds=timeout))
        for requests_per_minute in (0, -1, 1.5, True):
            with self.subTest(requests_per_minute=requests_per_minute), self.assertRaisesRegex(
                    ValueError, 'crm_limits_must_be_finite_and_positive'):
                CRMAdapter(ConnectorSettings('https://crm.example.test', 'synthetic-token',
                                             requests_per_minute=requests_per_minute))


if __name__ == '__main__':
    unittest.main()
