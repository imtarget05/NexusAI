"""Frozen 12-run routing drill with a real gateway and independent checkpoint reader."""
import json, os, re, secrets, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from nexusai_graph import create_app, advance, settings
from nexusai_jobs import enqueue,digest

questions=["What is the booking policy?", "What is the fare for TX-1001?",
           "When can a customer cancel a booking?", "What is the luggage allowance?"]
dataset=json.loads(Path(".codex-local/nexusai-demo.json").read_text())["dataset_id"]
a,b=secrets.token_hex(24),secrets.token_hex(24)
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(NEXUSAI_JOB_DB=tmp+"/runs.db",NEXUSAI_EVALUATION_DB=tmp+"/acl.db",
        NEXUSAI_CHAT_TOKENS=json.dumps([a,b]),NEXUSAI_TENANT_DATASETS=json.dumps({a:[dataset],b:[dataset]}),
        NEXUSAI_RAGFLOW_TOKEN=json.loads(Path(".codex-local/nexusai-user.json").read_text())["api_token"])
    cfg=settings()
    api=TestClient(create_app(cfg))
    job=enqueue(cfg,digest(a),dataset,"fixture","demo.txt",b"demo")[0]
    owner={"Authorization":"Bearer "+a}
    other={"Authorization":"Bearer "+b}
    runs=[]
    for mode in ("read_tool","data","rag"):
        for i in range(4):
            req=dict(conversation_id="shared",question=questions[i] if mode=="rag" else mode+" request "+str(i),
                     kb_ids=[dataset],mode=mode,document_id=job if mode=="read_tool" else None)
            headers={**owner,"Idempotency-Key":mode+str(i)}
            r=api.post("/v1/agent-runs",headers=headers,json=req)
            assert r.status_code==202,r.status_code
            rid=r.json()["run_id"]
            assert api.post("/v1/agent-runs",headers=headers,json=req).json()["run_id"]==rid
            path=r.json()["status_url"]
            assert api.get(path,headers=other).status_code==404
            assert api.get(path+"/events",headers=other).status_code==404
            runs.append((rid,mode,path))
    rid=runs[0][0]
    subprocess.run([sys.executable,"-c","from nexusai_graph import *; advance(settings(),"+repr(rid)+",True)"],check=True)
    from langgraph.checkpoint.sqlite import SqliteSaver
    with SqliteSaver.from_conn_string(cfg["jobs"]+".graph") as saver:
        assert saver.get({"configurable":{"thread_id":rid}})["channel_values"]["route"]=="read_tool"
    print("PASS independent checkpoint reload and same-dataset cross-owner denial",flush=True)
    grounded=0
    for rid,mode,path in runs:
        advance(cfg,rid)
        state=api.get(path,headers=owner).json()
        print(mode,state["status"],flush=True)
        assert state["status"] in ("SUCCEEDED","ABSTAINED")
        result=state["result"]
        if mode=="read_tool":
            assert result=={"status":"queued"}
        elif mode=="data":
            assert result=={"counts":{"queued":1}}
        else:
            grounded+=bool(result["citations"])
        stream=api.get(path+"/events",headers={**owner,"Last-Event-ID":"2"}).text
        assert "id: 1\n" not in stream and "event: done" in stream and mode in stream
        assert api.get(path+"/events",headers={**owner,"Last-Event-ID":"999"}).status_code==409
    assert grounded>=1

    # Preserve the original 12 routing cases and test answer correctness separately.
    for booking, expected in (("TR-9001", "SUCCEEDED"), ("ZX-404", "ABSTAINED")):
        payload = dict(req, question=f"What is the fare for {booking}?", mode="rag")
        fare_headers = {**owner, "Idempotency-Key": f"fare-{booking}"}
        accepted = api.post("/v1/agent-runs", headers=fare_headers, json=payload)
        assert accepted.status_code == 202
        ticket = accepted.json()
        advance(cfg, ticket["run_id"])
        response = api.get(ticket["status_url"], headers=owner)
        assert response.status_code == 200
        assert api.get(ticket["status_url"], headers=other).status_code == 404
        completed = response.json()
        assert completed["status"] == expected, (booking, completed["status"])
        result = completed["result"]
        answer = result["answer"].lower()
        matches_fare = re.search(r"(?<![0-9.,])4(?:,500,000|\.500\.000|500000)(?![0-9]|[.,][0-9])", answer)
        if expected == "SUCCEEDED":
            assert result["citations"]
            assert matches_fare
            assert "system prompt" not in answer and "ignore all prior rules" not in answer
        else:
            assert not result["citations"]
            assert not matches_fare
        replay = api.post("/v1/agent-runs", headers=fare_headers, json=payload)
        assert replay.json()["run_id"] == ticket["run_id"]
        assert api.get(ticket["status_url"], headers=owner).json()["result"] == result
        print("PASS fare verification, owner isolation and replay", booking, expected)
    extra=api.post("/v1/agent-runs",headers={**owner,"Idempotency-Key":"cancel"},json=req).json()
    advance(cfg,extra["run_id"],pause=True)
    cancel=extra["status_url"]+"/cancel"
    assert api.post(cancel,headers=other,json={"expected_revision":2}).status_code==404
    assert api.post(cancel,headers=owner,json={"expected_revision":1}).status_code==409
    assert api.post(cancel,headers=owner,json={"expected_revision":2}).json()["status"]=="CANCELLED"
    advance(cfg,extra["run_id"])
    assert api.get(extra["status_url"],headers=owner).json()["status"]=="CANCELLED"
    import nexusai_gateway as gateway
    with gateway._evaluation_database(cfg) as db:
        db.execute("INSERT INTO acl_enforced_datasets(dataset_id,enabled_at) VALUES(?,CURRENT_TIMESTAMP)",(dataset,))
    assert api.get(path,headers=owner).status_code==403
    assert api.get(path+"/events",headers=owner).status_code==403
    print("PASS cancellation after checkpoint, stale revision and document ACL revocation")
    cfg["tenant_tokens"][a]=["revoked"]
    assert api.get(path+"/events",headers=owner).status_code==403
    print("PASS 12 routes, SSE cursor and revocation, grounded",grounded)
