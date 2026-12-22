import json
import tempfile
import time
import unittest
from unittest.mock import patch

import nexusai_gateway as gateway
from nexusai_graph import initialize
from nexusai_jobs import connect
from nexusai_telemetry import span


class TestCombinedTrace(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.secret = "synthetic-bearer-secret"
        self.config = {
            "jobs": temp.name + "/jobs.sqlite",
            "evaluation_db_path": temp.name + "/evaluation.sqlite",
            "trace_id": "synthetic-run-1",
            "requester_token": self.secret,
            "dataset_ids": ["synthetic-kb"],
            "ollama_model": "synthetic-model",
            "similarity_threshold": 0.15,
            "policy_revision": "test-v1",
        }
        initialize(self.config)

    def test_span_persists_allowlisted_fields_and_redacts_identity(self):
        with span(self.config, "retrieval") as metrics:
            metrics["tokens"] = 128

        with connect(self.config) as db:
            row = dict(db.execute("SELECT * FROM graph_spans WHERE run_id=?",
                                  ("synthetic-run-1",)).fetchone())
        self.assertEqual(row["node"], "retrieval")
        self.assertEqual(row["outcome"], "ok")
        self.assertGreaterEqual(row["elapsed_ms"], 0)
        self.assertEqual(row["tokens"], 128)
        self.assertEqual(len(row["config_hash"]), 64)
        self.assertNotIn(self.secret, json.dumps(row))

    def test_expired_node_deadline_records_timeout_without_running_body(self):
        expired = dict(self.config, deadline=time.time() - 1)
        with self.assertRaises(TimeoutError):
            with span(expired, "read_tool"):
                self.fail("expired node body ran")

        with connect(self.config) as db:
            row = db.execute("SELECT outcome FROM graph_spans WHERE run_id=?",
                             ("synthetic-run-1",)).fetchone()
        self.assertEqual(row["outcome"], "error")

    def test_unlisted_node_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "invalid node"):
            with span(self.config, "arbitrary-untrusted-value"):
                pass

    def test_model_http_timeout_is_capped_by_run_deadline(self):
        config = {"ollama_url": "http://127.0.0.1:1", "ollama_model": "synthetic-model",
                  "deadline": 1005}
        chunks = [{"id": "chunk-1", "dataset_id": "kb", "document_keyword": "synthetic.txt",
                   "content": "Hành lý xách tay tối đa 7 kg."}]
        responses = [
            {"choices": [{"message": {"content": "Hành lý xách tay tối đa 7 kg [1]."}}],
             "usage": {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10}},
            {"choices": [{"message": {"content": "SUPPORTED"}}],
             "usage": {"prompt_tokens": 3, "completion_tokens": 1, "total_tokens": 4}},
        ]
        with patch.object(gateway.time, "time", side_effect=[1000, 1004]), \
             patch.object(gateway, "_model_circuit_open", return_value=False), \
             patch.object(gateway, "_record_model_success"), \
             patch.object(gateway, "_post_json", side_effect=responses) as post:
            result = gateway.answer_question(
                "Hành lý xách tay tối đa bao nhiêu?", config, preloaded_chunks=chunks)

        self.assertEqual(result["grounding_status"], "verified_supported")
        self.assertEqual([call.kwargs["timeout"] for call in post.call_args_list], [5, 1])

    def test_ragflow_retrieval_timeout_is_capped_by_run_deadline(self):
        config = {"dataset_ids": ["kb"], "similarity_threshold": 0.15,
                  "ragflow_url": "http://127.0.0.1:1", "ragflow_token": "synthetic-token",
                  "deadline": 1005}
        with patch.object(gateway.time, "time", return_value=1000), \
             patch.object(gateway, "_post_json", return_value={"code": 0, "data": {"chunks": []}}) as post:
            self.assertEqual(gateway.search_knowledge("synthetic question", config), [])
        self.assertEqual(post.call_args.kwargs["timeout"], 5)

    def test_http_timeout_uses_configured_cap_without_deadline(self):
        self.assertEqual(gateway._deadline_timeout({}, 90), 90)
        with patch.object(gateway.time, "time", return_value=1006):
            with self.assertRaisesRegex(TimeoutError, "request_deadline_exceeded"):
                gateway._deadline_timeout({"deadline": 1005}, 180)


if __name__ == "__main__":
    unittest.main()
