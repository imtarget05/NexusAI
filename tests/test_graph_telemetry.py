import json
import tempfile
import time
import unittest
from unittest.mock import patch

from nexusai_graph import initialize
from nexusai_jobs import connect
from nexusai_policy import guarded_answer
from nexusai_telemetry import span
import nexusai_gateway as gateway


class TraceTests(unittest.TestCase):
    def setUp(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.token="SECRET-SEED-ABC"
        self.cfg=dict(jobs=root.name+"/jobs.db",evaluation_db_path=root.name+"/usage.db",
                      requester_token=self.token,trace_id="run1",dataset_ids=["kb"],
                      ollama_url="http://127.0.0.1:11434",ollama_model="test-model",
                      daily_token_budgets={self.token:1})
        initialize(self.cfg)

    def test_deadline(self):
        with self.assertRaises(TimeoutError):
            with span(dict(self.cfg,deadline=time.time()-1),"read_tool"):
                self.fail("expired tool ran")

    def test_budget_and_redaction(self):
        chunk=dict(document_keyword=self.token,content=self.token,id="chunk",dataset_id="kb")
        with patch.object(gateway,"search_knowledge",return_value=[chunk]),patch.object(gateway,"_post_json") as model:
            with self.assertRaises(gateway.QuotaExceeded):
                guarded_answer(self.token,self.cfg)
            model.assert_not_called()
            self.cfg["daily_token_budgets"][self.token]=50000
            model.side_effect=[{"choices":[{"message":{"content":answer}}],
                                "usage":{"prompt_tokens":10,"completion_tokens":2,"total_tokens":12}}
                               for answer in ("example [1]","SUPPORTED")]
            guarded_answer(self.token,self.cfg)
        with connect(self.cfg) as db:
            rows=[dict(r) for r in db.execute("SELECT * FROM graph_spans")]
        self.assertEqual([r["node"] for r in rows],["retrieval","model","retrieval","model"])
        self.assertEqual(rows[1]["outcome"],"error")
        self.assertEqual(rows[-1]["tokens"],24)
        self.assertNotIn(self.token,json.dumps(rows))
        usage=gateway.get_model_usage(self.cfg,self.token)
        self.assertEqual(usage["daily_token_budget"]["used_or_reserved"],24)
