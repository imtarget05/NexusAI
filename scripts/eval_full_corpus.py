"""Isolated synthetic corpus. Never change the configured demo dataset."""
import json
import os
from pathlib import Path
import subprocess
import sys
import httpx

root=Path(__file__).resolve().parents[1]
key=json.loads((root/".codex-local/nexusai-user.json").read_text())["api_token"]
env=dict(os.environ,NEXUSAI_RAGFLOW_TOKEN=key,NEXUSAI_RAGFLOW_URL="http://127.0.0.1:9388",
         NEXUSAI_DATASET_NAME="isolated-nexus-evaluation")
env.pop("NEXUSAI_DATASET_ID",None)
run=subprocess.run([sys.executable,"scripts/e2e_nexus_ingestion.py"],capture_output=True,env=env,cwd=root)
result=json.loads(run.stdout)
assert result["created_dataset"] and result["dataset_id"]
dataset=result["dataset_id"]
try:
    assert run.returncode==0 and result["all_bilingual_and_domain_facts_verified"]
    print("Verified documents",len(result["verified_document_names"]),flush=True)
    env["NEXUSAI_DATASET_ID"]=dataset
    subprocess.run([sys.executable,"scripts/eval_guarded.py"],check=True,env=env,cwd=root)
finally:
    response=httpx.request("DELETE","http://127.0.0.1:9388/api/v1/datasets",headers={"Authorization":"Bearer "+key},
                           json={"ids":[dataset]},timeout=30)
    assert response.json()["code"]==0
    print("Removed temporary corpus",flush=True)
