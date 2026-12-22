"""Paired generation on a fixed retrieval snapshot per Vietnamese calibration query."""
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile
from unittest.mock import patch

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
import nexusai_gateway as gateway
from nexusai_policy import guarded_answer

os.umask(0o077)
cases=json.loads((root/"eval/nexusai-rag-calibration-v3.json").read_text())["cases"]
local=root/".codex-local"
with tempfile.TemporaryDirectory() as tmp:
    cfg=dict(ragflow_url="http://127.0.0.1:9388",ollama_url="http://127.0.0.1:11434",
             ragflow_token=json.loads((local/"nexusai-user.json").read_text())["api_token"],
             dataset_ids=[json.loads((local/"nexusai-demo.json").read_text())["dataset_id"]],
             requester_token=secrets.token_hex(24),evaluation_db_path=tmp+"/eval.db",
             ollama_model="qwen2.5:1.5b-instruct",similarity_threshold=0.15)
    for i,case in enumerate(cases):
        q=case["query"]
        if not gateway.vietnamese_text(q):
            continue
        chunks=gateway.search_knowledge(q,cfg)
        for candidate in [False,True]:
            with patch.object(gateway,"search_knowledge",return_value=chunks):
                result=guarded_answer(q,dict(cfg,vi_prompt=candidate))
            expected=case.get("expected_documents",[case.get("expected_document")])
            cited=[c["document"] for c in result["citations"]]
            print(json.dumps(dict(index=i,candidate=candidate,unsupported=case.get("expect_empty",False),
                cited=cited,source_hit=any(c in expected for c in cited),answer=result["answer"]),
                ensure_ascii=False),flush=True)
