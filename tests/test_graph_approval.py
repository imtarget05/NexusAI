import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from nexusai_graph import advance, create_app, prune, settings
from nexusai_jobs import connect


class GraphApprovalTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, NEXUSAI_JOB_DB=temp.name+"/runs.db",
                         NEXUSAI_EVALUATION_DB=temp.name+"/acl.db",NEXUSAI_RAGFLOW_TOKEN="unused",
                         NEXUSAI_TENANT_DATASETS=json.dumps({"alice":["kb"]}),
                         NEXUSAI_CHAT_TOKENS='["alice"]',
                         NEXUSAI_REVIEWER_TOKENS=json.dumps({"alice":["kb"],"bob":["kb"],"other":["foreign"]}))
        env.start()
        self.addCleanup(env.stop)
        self.cfg=settings()
        self.client=TestClient(create_app(self.cfg))
        self.request=dict(conversation_id="demo",question="Request sandbox review",mode="sandbox_refund",
                          kb_ids=["kb"],arguments=dict(order_id="order_1",amount_minor=1200,reason="Demo refund"))
        self.headers={"Authorization":"Bearer alice","Idempotency-Key":"test"}
        self.checker={"Authorization":"Bearer bob"}

    def start_run(self):
        response=self.client.post("/v1/agent-runs",headers=self.headers,json=self.request)
        self.assertEqual(response.status_code,202)
        self.rid=response.json()["run_id"]
        advance(self.cfg,self.rid)
        self.url="/v1/approvals/"+self.rid
        preview=self.client.get(self.url,headers=self.checker).json()
        self.assertEqual(preview["arguments"],self.request["arguments"])
        self.decision={k:preview[k] for k in ("binding","run_id","expected_revision")}
        self.decision["decision"]="approve"
        self.assertEqual(self.receipts(),0)

    def receipts(self):
        with connect(self.cfg) as db:
            return db.execute("SELECT count(*) FROM sandbox_receipts").fetchone()[0]

    def decide(self, headers=None, **overrides):
        return self.client.post("/v1/approvals",headers=headers or self.checker,
                                json={**self.decision,**overrides}).status_code

    def test_resume_in_new_process_and_replay(self):
        self.start_run()
        self.assertEqual(self.decide(self.headers),403)
        self.assertEqual(self.decide({"Authorization":"Bearer other"}),404)
        self.assertEqual(self.decide(binding="changed"),409)
        self.assertEqual(self.decide(expected_revision=0),409)
        self.assertEqual(self.decide(amount_minor=0),422)
        self.assertEqual(self.decide(),200)
        self.assertEqual(self.decide(),409)
        subprocess.run([sys.executable,"-c","from nexusai_graph import advance,settings; advance(settings(),"+repr(self.rid)+")"],check=True)
        advance(self.cfg,self.rid)
        state=self.client.get("/v1/agent-runs/"+self.rid,headers=self.headers).json()
        self.assertEqual(state["status"],"SUCCEEDED")
        self.assertFalse(state["result"]["external_provider_called"])
        self.assertEqual(self.receipts(),1)
        prune(self.cfg,time.time()+3000000)
        self.assertEqual(self.client.post("/v1/agent-runs",headers=self.headers,json=self.request).status_code,409)
        self.assertEqual(self.receipts(),1)

    def test_expiry(self):
        self.start_run()
        with patch("nexusai_graph.time.time",return_value=time.time()+500):
            self.assertEqual(self.decide(),409)
            advance(self.cfg,self.rid)
        self.assertEqual(self.receipts(),0)

    def test_rejected(self):
        self.start_run()
        self.assertEqual(self.decide(decision="reject"),200)
        advance(self.cfg,self.rid)
        self.assertEqual(self.decide(),409)
        self.assertEqual(self.receipts(),0)

    def test_policy_change_after_review(self):
        self.start_run()
        self.assertEqual(self.decide(),200)
        self.cfg["policy_revision"]="revoked"
        advance(self.cfg,self.rid)
        self.assertEqual(self.receipts(),0)
