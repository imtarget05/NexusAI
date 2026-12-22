"""Loopback SSE drill with an actual Uvicorn process and durable SQLite state."""
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

import httpx
from langgraph.checkpoint.sqlite import SqliteSaver

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nexusai_graph import advance, prune, settings
from nexusai_jobs import connect

owner, reader, stranger = [secrets.token_hex(24) for _ in range(3)]
headers = {"Authorization": "Bearer "+owner, "Idempotency-Key": "test"}
request = dict(mode="data", kb_ids=["demo"], conversation_id="test", question="Count my uploads")

with tempfile.TemporaryDirectory() as tmp, socket.socket() as sock:
    os.environ.update(NEXUSAI_JOB_DB=tmp+"/jobs.db", NEXUSAI_EVALUATION_DB=tmp+"/acl.db",
                      NEXUSAI_RAGFLOW_TOKEN="unused", NEXUSAI_PREDICT_TOKENS=json.dumps([owner]), NEXUSAI_CHAT_TOKENS=json.dumps([owner,stranger]),
                      NEXUSAI_TENANT_DATASETS=json.dumps({t:["demo"] for t in (owner,reader,stranger)}))
    cfg = settings()
    sock.bind(("127.0.0.1",0))
    sock.listen()
    server = subprocess.Popen([sys.executable,"-m","uvicorn","nexusai_graph:create_app","--factory",
                               "--fd",str(sock.fileno()),"--log-level","warning"],pass_fds=(sock.fileno(),))
    try:
        with httpx.Client(base_url="http://127.0.0.1:"+str(sock.getsockname()[1]),timeout=10,trust_env=False) as api:
            endpoint="/v1/agent-runs"
            denied={**headers,"Authorization":"Bearer "+reader}
            prediction={"alias":"support-intent","text":"What is the baggage allowance?"}
            assert api.post("/v1/predict",headers=denied,json=prediction).status_code==403
            result=api.post("/v1/predict",headers=headers,json=prediction).json()
            assert result["model_version"]=="nb-v2" and result["label"]=="baggage"
            assert result["as_of"] and result["request_id"]
            print("PASS authorized versioned prediction via Uvicorn and unauthorized denial")
            assert api.post(endpoint,headers=denied,json=request).status_code==403
            result=api.post(endpoint,headers=headers,json=request)
            assert result.status_code==202
            rid=result.json()["run_id"]
            url=endpoint+"/"+rid
            assert api.get(url+"/events",headers={"Authorization":"Bearer "+stranger}).status_code==404
            with api.stream("GET",url+"/events",headers=headers) as response:
                assert response.status_code==200 and response.headers["content-type"].startswith("text/event-stream")
                lines=response.iter_lines()
                assert next(lines)=="id: 1"
                assert next(lines)=="event: state"
                assert json.loads(next(lines)[6:])["status"]=="QUEUED"
            advance(cfg,rid,pause=True)
            with api.stream("GET",url+"/events",headers={**headers,"Last-Event-ID":"1"}) as response:
                lines=response.iter_lines()
                assert next(lines)=="id: 2"
                advance(cfg,rid)
                tail=list(lines)
                assert "id: 1" not in tail and tail.count("event: done")==1
                assert "id: 3" in tail and "id: 4" in tail
            assert api.get(url+"/events",headers={**headers,"Last-Event-ID":"4"}).text==""
            print("PASS live SSE before worker, reconnect, terminal cursor, scope and owner checks")
            pending=api.post(endpoint,headers={**headers,"Idempotency-Key":"pending"},json=request).json()
            def checkpoint():
                with SqliteSaver.from_conn_string(cfg["jobs"]+".graph") as saver:
                    return saver.get({"configurable":{"thread_id":rid}})
            assert checkpoint() and prune(cfg)==0
            assert prune(cfg,time.time()+90000)==1
            assert checkpoint() is None
            with connect(cfg) as db:
                assert not db.execute("SELECT 1 FROM graph_events WHERE run_id=?",(rid,)).fetchone()
            assert api.get(url,headers=headers).status_code==404
            assert api.get(pending["status_url"],headers=headers).json()["status"]=="QUEUED"
            print("PASS expired thread, event and result cleanup, pending run preserved")
    finally:
        server.terminate()
        server.wait(timeout=10)
