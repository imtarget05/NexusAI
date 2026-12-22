"""Verify static UI routes without opening an HTTP server."""
import io
import unittest
from unittest.mock import Mock

from nexusai_gateway import Handler


def request_handler(path):
    handler = Handler.__new__(Handler)
    handler.path = path
    handler.wfile = io.BytesIO()
    handler.send_response = Mock()
    handler.send_header = Mock()
    handler.end_headers = Mock()
    return handler


def header_values(handler):
    return {call.args[0].lower(): call.args[1] for call in handler.send_header.call_args_list}


class NexusWebUITests(unittest.TestCase):
    def test_home_is_served_with_no_store_and_restrictive_same_origin_policy(self):
        handler = request_handler('/')
        Handler.do_GET(handler)

        handler.send_response.assert_called_once_with(200)
        headers = header_values(handler)
        self.assertEqual(headers['content-type'], 'text/html; charset=utf-8')
        self.assertEqual(headers['cache-control'], 'no-store')
        self.assertIn("connect-src 'self'", headers['content-security-policy'])
        self.assertIn('X-Content-Type-Options'.lower(), headers)
        html = handler.wfile.getvalue().decode()
        self.assertIn('/static/nexus-chat.css', html)
        self.assertIn('/static/nexus-chat.js', html)
        self.assertIn('id="kb-ids"', html)
        self.assertIn('gateway rejects any ID outside this token', html)
        self.assertNotIn('https://', html)

    def test_chat_client_uses_real_same_origin_route_without_browser_storage(self):
        handler = request_handler('/static/nexus-chat.js')
        Handler.do_GET(handler)

        handler.send_response.assert_called_once_with(200)
        self.assertEqual(header_values(handler)['content-type'], 'text/javascript; charset=utf-8')
        script = handler.wfile.getvalue().decode()
        self.assertIn("fetch('/v1/chat'", script)
        self.assertIn("document.querySelector('#kb-ids')", script)
        self.assertIn('payload.kb_ids = kbIds', script)
        self.assertIn('JSON.stringify(payload)', script)
        self.assertNotIn('let payload;', script)
        self.assertIn('responseBody = await response.json()', script)
        self.assertIn('response.status', script)
        self.assertIn("if (!response.ok)", script)
        self.assertIn("showState('ERROR', `HTTP ${response.status}`)", script)
        self.assertIn("showState('ERROR', 'INVALID RESPONSE')", script)
        self.assertIn('!Array.isArray(responseBody.citations)', script)
        self.assertIn("typeof responseBody.abstained !== 'boolean'", script)
        self.assertIn('complete documented chat response', script)
        self.assertIn('message.textContent = responseBody.answer', script)
        self.assertIn("responseBody.abstained ? 'ABSTAINED' : 'ANSWERED'", script)
        self.assertIn('responseBody.abstained === hasCitations', script)
        self.assertIn('const REQUEST_TIMEOUT_MS = 30000', script)
        self.assertIn('const controller = new AbortController()', script)
        self.assertIn('signal: controller.signal', script)
        self.assertIn("showState('ERROR', 'REQUEST TIMED OUT')", script)
        self.assertIn('clearTimeout(timeout)', script)
        self.assertIn("document.querySelector('#response-trace')", script)
        self.assertIn('responseBody.trace_id.slice(0, 128)', script)
        self.assertLess(script.index('if (!response.ok)'), script.index('const hasCitations'))
        self.assertNotIn('localStorage', script)
        self.assertNotIn('innerHTML', script)

    def test_chat_client_clears_timeout_and_unlocks_after_http_response(self):
        handler = request_handler('/static/nexus-chat.js')
        Handler.do_GET(handler)
        script = handler.wfile.getvalue().decode()
        self.assertLess(script.index('clearTimeout(timeout)'), script.index('askButton.disabled = false'))
        self.assertIn("message.textContent = 'The gateway did not respond within 30 seconds.", script)

    def test_unknown_static_path_stays_not_found(self):
        handler = request_handler('/static/not-available.js')
        Handler.do_GET(handler)

        handler.send_response.assert_called_once_with(404)
        self.assertEqual(handler.wfile.getvalue(), b'{"error": "not_found"}')


if __name__ == '__main__':
    unittest.main()
