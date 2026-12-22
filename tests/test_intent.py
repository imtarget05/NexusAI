import json
from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from nexusai_graph import advance,create_app
from nexusai_jobs import connect
import nexusai_intent as model


class ModelTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.cfg=dict(jobs=temp.name+"/jobs.db",evaluation_db_path=temp.name+"/acl.db",
                      tenant_tokens={"operator":["kb"],"viewer":["kb"]},
                      chat_tokens={"operator","viewer"},predict_tokens={"operator"})
        self.api=TestClient(create_app(self.cfg))
        self.headers={"Authorization":"Bearer operator"}
        self.body={"alias":"support-intent","text":"Tôi muốn hoàn tiền vé"}

    def test_reproducible(self):
        artifact=model.build()
        self.assertEqual(model.ARTIFACT.read_bytes(),artifact)
        report=json.loads(artifact)
        self.assertEqual(report["holdout"],{"total":12,"correct":12,
                         "by_label":{"baggage":{"baggage":4},"refund":{"refund":4},
                                     "schedule":{"schedule":4}}})

    def test_inference(self):
        def request(**changes):
            return self.api.post("/v1/predict",headers=self.headers,json={**self.body,**changes})
        self.assertEqual(self.api.post("/v1/predict",json=self.body).status_code,401)
        self.assertEqual(self.api.post("/v1/predict",headers={"Authorization":"Bearer viewer"},json=self.body).status_code,403)
        self.assertEqual(request(alias="unapproved").status_code,422)
        self.assertEqual(request(text="   ").status_code,422)
        result=request().json()
        self.assertEqual(result["label"],"refund")
        self.assertEqual(result["model_version"],"nb-v2")
        self.assertIsNotNone(datetime.fromisoformat(result["as_of"]).tzinfo)
        self.assertEqual(request(text="zzxyz").json()["status"],"abstained")
        path=Path(self.cfg["jobs"]).with_suffix(".invalid")
        with patch.object(model,"ARTIFACT",path):
            self.assertEqual(request().status_code,503)
            path.write_text("{}")
            response=request()
            self.assertEqual(response.status_code,503)
            self.assertNotIn("label",response.text)
        with connect(self.cfg) as db:
            self.assertEqual(db.execute("select count(*) from prediction_audit").fetchone()[0],4)
            self.assertEqual(db.execute("select count(*) from sandbox_receipts").fetchone()[0],0)

    def test_tool(self):
        body=dict(conversation_id="test",mode="predict",question=self.body["text"],kb_ids=["kb"])
        headers={**self.headers,"Idempotency-Key":"test"}
        result=self.api.post("/v1/agent-runs",json=body,headers=headers).json()
        advance(self.cfg,result["run_id"])
        status=self.api.get(result["status_url"],headers=headers).json()
        self.assertEqual(status["result"]["label"],"refund")
        self.cfg["predict_tokens"].clear()
        self.assertEqual(self.api.get(result["status_url"],headers=headers).status_code,403)
