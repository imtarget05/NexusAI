"""Run from NexusAI root with local RAGFlow and clamd."""
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time
import httpx

base = "http://127.0.0.1:9388/api/v1/datasets"
key = json.loads(Path(".codex-local/nexusai-user.json").read_text())["api_token"]
headers = {"Authorization":"Bearer "+key}
tenant, other = secrets.token_hex(20), secrets.token_hex(20)
created = httpx.post(base,headers=headers,json={
    "name":"async-drill-"+secrets.token_hex(6),"language":"English","parse_type":1,
    "parser_id":"general","embedding_model":"BAAI/bge-small-en-v1.5@Builtin","permission":"me"},timeout=30)
dataset = created.json()["data"]["id"]
assert dataset
try:
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ,NEXUSAI_RAGFLOW_TOKEN=key,NEXUSAI_TENANT_DATASETS=json.dumps(
            {tenant:[dataset],other:["unrelated"]}),NEXUSAI_JOB_DB=tmp+"/jobs.db",
            NEXUSAI_EVALUATION_DB=tmp+"/gateway.db",NEXUSAI_RAGFLOW_URL="http://127.0.0.1:9388",
            NEXUSAI_CLAMD_PORT="13310")
        script = """
from fastapi.testclient import TestClient
from nexusai_jobs import *
cfg=settings()
a,b=cfg['tenant_tokens']
dataset=cfg['tenant_tokens'][a][0]
client=TestClient(create_app(cfg))
def auth(t):
    return {'Authorization':'Bearer '+t}
def post(t,key='once',name='policy.txt',body=b'Synthetic booking policy: cancellation within 24 hours.'):
    return client.post('/v1/documents',headers={**auth(t),'Idempotency-Key':key},
        data={'dataset_id':dataset},files={'file':(name,body)})
assert post(b).status_code==403
assert post(a,name='bad.exe').status_code==422
first=post(a)
assert first.status_code==202
job=first.json()['job_id']
assert post(a).json()['job_id']==job
assert post(a,body=b'changed').status_code==409
assert client.get('/v1/documents/'+job,headers=auth(b)).status_code==404
assert client.get('/v1/documents',headers=auth(b)).json()['data']==[]
assert post(a,key='second').status_code==202
page=client.get('/v1/documents?limit=1',headers=auth(a)).json()
assert page['next_cursor'] and page['data'][0]['job_id']==job
assert len(client.get('/v1/documents?cursor='+str(page['next_cursor']),headers=auth(a)).json()['data'])==1
assert claim(cfg,2)['job_id']==job
os._exit(73)
"""
        assert subprocess.run([sys.executable,"-c",script],env=env).returncode==73
        print("PASS upload, replay, conflict, type, pagination, tenant isolation, exit after claim",flush=True)
        # Crash after the upstream HTTP side effect but before storing its document ID.
        crash = """
from nexusai_jobs import *
cfg=settings()
upload=gateway._ragflow_upload_document
def interrupted(*args):
    assert upload(*args)
    os._exit(74)
gateway._ragflow_upload_document=interrupted
work(cfg)
"""
        assert subprocess.run([sys.executable,"-c",crash],env=env).returncode==74
        import sqlite3
        with sqlite3.connect(env["NEXUSAI_JOB_DB"]) as jobs, sqlite3.connect(env["NEXUSAI_EVALUATION_DB"]) as ledger:
            jobs.execute("UPDATE uploads SET available=0 WHERE status='running'")
            assert ledger.execute("UPDATE document_ingestion_requests SET updated_at='2000-01-01T00:00:00+00:00' WHERE status='uploading' AND document_id IS NULL").rowcount==1
        print("PASS exit after upstream accepted upload, simulated lease expiry",flush=True)
        worker=subprocess.Popen([sys.executable,"nexusai_jobs.py"],env=env)
        try:
            import sqlite3
            with sqlite3.connect(env["NEXUSAI_JOB_DB"]) as db:
                for _ in range(90):
                    rows=db.execute("select status,document_id,content is null from uploads").fetchall()
                    if all(r[0]=="ready" for r in rows) or any(r[0]=="failed" for r in rows):
                        break
                    assert worker.poll() is None
                    time.sleep(1)
                print("Worker states",[r[0] for r in rows],flush=True)
                assert len(rows)==2 and all(r[0]=="ready" and r[1] and r[2] for r in rows)
                assert rows[0][1]==rows[1][1]
        finally:
            worker.terminate()
            worker.wait(timeout=10)
        subprocess.run([sys.executable,"-c","""
from fastapi.testclient import TestClient
from nexusai_jobs import *
cfg=settings()
client=TestClient(create_app(cfg))
headers={'Authorization':'Bearer '+next(iter(cfg['tenant_tokens']))}
for row in client.get('/v1/documents',headers=headers).json()['data']:
    assert client.get('/v1/documents/'+row['job_id'],headers=headers).json()['status']=='ready'
"""],env=env,check=True)
        docs=httpx.get(base+"/"+dataset+"/documents",headers=headers,timeout=30).json()["data"]["docs"]
        assert len(docs)==1 and docs[0]["id"]==rows[0][1]
        print("PASS worker restart, clamd, RAGFlow ready, dedup, cleared payloads and API restart")
finally:
    result=httpx.request("DELETE",base,headers=headers,json={"ids":[dataset]},timeout=30)
    assert result.json()["code"]==0
