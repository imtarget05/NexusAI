"""Reproducible local API/UI smoke with synthetic allowed and denied scope."""

import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

import nexusai_gateway
from nexusai_gateway import Handler


class NexusApiUiSmokeTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory(prefix="nexusai-api-ui-smoke-")
        self.config = {
            "tenant_tokens": {
                "tenant-a-token": ["dataset-a"],
                "tenant-b-token": ["dataset-b"],
            },
            "reviewer_tokens": {},
            "principal_tokens": {},
            "acl_admin_tokens": {},
            "ragflow_token": "synthetic-ragflow-token",
            "ragflow_url": "http://unused.invalid",
            "ollama_url": "http://unused.invalid",
            "ollama_model": "synthetic-model",
            "model_fallbacks": ["synthetic-model"],
            "model_pricing": {},
            "daily_token_budgets": {},
            "similarity_threshold": 0.15,
            "evaluation_db_path": str(Path(self.tempdir.name) / "evaluation.sqlite3"),
            "policy_revision": "synthetic-v1",
            "malware_scan_required": True,
        }
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.config = self.config
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tempdir.cleanup()

    def request(self, path, payload=None, token=None):
        headers = {}
        data = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(payload).encode()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            response = urlopen(
                Request(self.base_url + path, data=data, headers=headers), timeout=10
            )
            raw = response.read()
            return response.status, json.loads(raw) if raw.lstrip().startswith(b"{") else raw
        except HTTPError as error:
            raw = error.read()
            error.close()
            return error.code, json.loads(raw) if raw.lstrip().startswith(b"{") else raw

    def test_local_ui_allowed_chat_and_denied_cross_tenant_scope(self):
        home_status, home = self.request("/")
        css_status, _ = self.request("/static/nexus-chat.css")
        js_status, _ = self.request("/static/nexus-chat.js")
        self.assertEqual((home_status, css_status, js_status), (200, 200, 200))
        home_text = home.decode()
        self.assertIn("gateway rejects any ID outside this token", home_text)

        chunk = {
            "id": "chunk-a",
            "document_keyword": "synthetic-policy.txt",
            "dataset_id": "dataset-a",
            "content": "Synthetic booking TR-9001 fare is 4,500,000 VND.",
            "similarity": 0.9,
        }
        completion = {
            "choices": [{
                "message": {"content": "The fare for TR-9001 is 4,500,000 VND. [1]"}
            }],
            "usage": {"prompt_tokens": 10, "completion_tokens": 8, "total_tokens": 18},
        }
        verification = {
            "choices": [{"message": {"content": "SUPPORTED"}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6},
        }
        with patch("nexusai_gateway.search_knowledge", return_value=[chunk]), \
             patch("nexusai_gateway._post_json", side_effect=[completion, verification]):
            allowed_status, allowed = self.request(
                "/v1/chat",
                {"question": "What is the fare for TR-9001?", "kb_ids": ["dataset-a"]},
                "tenant-a-token",
            )

        denied_status, denied = self.request(
            "/v1/chat",
            {"question": "What is the fare for TR-9001?", "kb_ids": ["dataset-b"]},
            "tenant-a-token",
        )

        self.assertEqual(allowed_status, 200)
        self.assertEqual(allowed["grounding_status"], "verified_supported")
        self.assertEqual(allowed["citations"][0]["dataset_id"], "dataset-a")
        self.assertIn("4,500,000", allowed["answer"])
        self.assertEqual(denied_status, 403)
        self.assertEqual(denied, {"error": "dataset_scope_denied"})


if __name__ == "__main__":
    unittest.main()
