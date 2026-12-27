"""Owner-bound sandbox LangGraph runs backed by a private SQLite file."""
import json
import inspect
import fcntl
import os
import stat
import time
import uuid
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
from typing import Literal, TypedDict

from fastapi import FastAPI, Header, HTTPException
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field, ConfigDict

import nexusai_gateway as gateway
from nexusai_policy import guarded_answer
from nexusai_intent import Prediction, predict, ALIAS
from nexusai_telemetry import span
from fastapi.responses import StreamingResponse
from nexusai_jobs import connect, digest, settings as job_settings


def settings():
    cfg = job_settings()
    grants = json.loads(os.getenv("NEXUSAI_CHAT_TOKENS", "[]"))
    if not isinstance(grants,list) or not all(isinstance(t,str) and t in cfg["tenant_tokens"] for t in grants):
        raise ValueError("invalid chat:use grants")
    cfg["chat_tokens"] = frozenset(grants)
    inference=json.loads(os.getenv("NEXUSAI_PREDICT_TOKENS","[]"))
    if not isinstance(inference,list) or not all(isinstance(t,str) and t in cfg["tenant_tokens"] for t in inference):
        raise ValueError("invalid prediction grants")
    cfg["predict_tokens"]=frozenset(inference)
    cfg["reviewer_tokens"] = json.loads(os.getenv("NEXUSAI_REVIEWER_TOKENS","{}"))
    reviewers = cfg["reviewer_tokens"]
    if not isinstance(reviewers,dict) or any(not t or not isinstance(ids,list) or not ids
            or not all(isinstance(i,str) and i for i in ids) for t,ids in reviewers.items()):
        raise ValueError("invalid reviewer configuration")
    cfg["policy_revision"] = os.getenv("NEXUSAI_APPROVAL_POLICY_REVISION","sandbox-v1")
    budgets=json.loads(os.getenv("NEXUSAI_DAILY_TOKEN_BUDGETS","{}"))
    if not isinstance(budgets,dict) or not all(type(v) is int and v>0 for v in budgets.values()):
        raise ValueError("invalid budgets")
    cfg["daily_token_budgets"]=budgets
    cfg["vi_prompt"]=os.getenv("NEXUSAI_VI_PROMPT")=="1"
    cfg["retention"] = int(os.getenv("NEXUSAI_RUN_RETENTION_SECONDS","86400"))
    if not 60 <= cfg["retention"] <= 2592000:
        raise ValueError("invalid run retention")
    return cfg


def prune(cfg, now=None):
    """Single-worker cleanup, safe to retry after either SQLite commit."""
    cutoff = (time.time() if now is None else now) - cfg.get("retention",86400)
    with connect(cfg) as db:
        ids = db.execute("""SELECT id FROM graph_runs WHERE deadline<?
            AND status IN ('CANCELLED','SUCCEEDED','ABSTAINED','FAILED') LIMIT 100""",(cutoff,)).fetchall()
        if ids:
            with SqliteSaver.from_conn_string(str(cfg["jobs"])+".graph") as saver:
                saver.setup()
                for row in ids:
                    saver.delete_thread(row["id"])
                    db.execute("DELETE FROM graph_approval WHERE run_id=?",(row["id"],))
                    db.execute("DELETE FROM graph_spans WHERE run_id=?",(row["id"],))
                    db.execute("DELETE FROM graph_events WHERE run_id=?",(row["id"],))
                    db.execute("DELETE FROM graph_runs WHERE id=?",(row["id"],))
        return len(ids)


class Refund(BaseModel):
    model_config = ConfigDict(strict=True,extra="forbid")
    order_id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,200}$")
    amount_minor: int = Field(ge=1,le=100_000_000_000)
    reason: str = Field(min_length=3,max_length=200,pattern=r"^\S.+\S$")


class Decision(BaseModel):
    model_config = ConfigDict(strict=True,extra="forbid")
    run_id: str
    expected_revision: int
    binding: str
    decision: Literal["approve","reject"]


class Run(BaseModel):
    model_config = ConfigDict(extra="forbid")
    arguments: Refund | None = None
    conversation_id: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,100}$")
    mode: Literal["rag", "data", "read_tool", "sandbox_refund", "predict"]
    question: str = Field(min_length=1, max_length=4000)
    kb_ids: list[str] = Field(min_length=1, max_length=20)
    document_id: str | None = None


class Cancellation(BaseModel):
    expected_revision: int = Field(ge=1)


class State(TypedDict, total=False):
    mode: str
    route: str
    result: dict


def initialize(cfg):
    with connect(cfg) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS graph_runs(
            id TEXT PRIMARY KEY, owner TEXT NOT NULL, operation TEXT NOT NULL, request TEXT NOT NULL,
            acl TEXT NOT NULL, status TEXT NOT NULL, deadline REAL NOT NULL, revision INTEGER DEFAULT 1,
            result TEXT, UNIQUE(owner,operation))""")
        db.execute("""CREATE TABLE IF NOT EXISTS graph_approval(
            run_id TEXT PRIMARY KEY, binding TEXT NOT NULL, decision TEXT, reviewer TEXT)""")
        db.execute("""CREATE TABLE IF NOT EXISTS sandbox_receipts(
            owner TEXT, operation TEXT, binding TEXT NOT NULL, run_id TEXT UNIQUE, amount_minor INTEGER,
            PRIMARY KEY(owner,operation))""")
        db.execute("""CREATE TABLE IF NOT EXISTS graph_spans(
            run_id TEXT,node TEXT,elapsed_ms REAL,outcome TEXT,tokens INTEGER,config_hash TEXT)""")
        db.execute("CREATE INDEX IF NOT EXISTS spans_run ON graph_spans(run_id)")
        db.execute("""CREATE TABLE IF NOT EXISTS prediction_audit(
            request_id TEXT PRIMARY KEY,owner TEXT,status TEXT,model_version TEXT,as_of TEXT,
            created_at INTEGER DEFAULT (unixepoch()))""")
        db.execute("""CREATE TABLE IF NOT EXISTS graph_events(
            run_id TEXT, seq INTEGER, event TEXT, data TEXT, PRIMARY KEY(run_id,seq))""")


def scope(cfg, token, req):
    if req.mode=="predict" and token not in cfg.get("predict_tokens",()):
        raise HTTPException(403,"prediction_scope_required")
    if token not in cfg.get("chat_tokens",()):
        raise HTTPException(403,"chat_scope_required")
    if not set(req.kb_ids).issubset(cfg["tenant_tokens"].get(token, [])):
        raise HTTPException(403, "dataset_denied")
    acl = gateway.get_document_acl_filter(req.kb_ids, token, cfg)
    return digest(json.dumps(acl, sort_keys=True))


def binding(cfg,row):
    return digest(json.dumps([row["id"],row["owner"],row["request"],row["acl"],row["deadline"],
                              cfg.get("policy_revision","sandbox-v1")]))


def event(db, rid, name, data):
    db.execute("""INSERT INTO graph_events SELECT ?,coalesce(max(seq),0)+1,?,?
                  FROM graph_events WHERE run_id=?""", (rid,name,json.dumps(data),rid))


def invoke_checkpointed(app, state, options):
    """Use synchronous checkpoint durability when supported by the installed LangGraph API."""
    kwargs = {'durability': 'sync'} if 'durability' in inspect.signature(app.invoke).parameters else {}
    return app.invoke(state, options, **kwargs)


@contextmanager
def graph_worker_lock(cfg):
    """Fence independent local worker processes; a crash releases this OS lock."""
    path=Path(str(cfg["jobs"])+".graph.worker.lock")
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    fd=os.open(path,os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    try:
        if stat.S_IMODE(os.fstat(fd).st_mode) & 0o077:
            raise PermissionError("graph_worker_lock_permissions")
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            try:
                yield True
            finally:
                fcntl.flock(fd,fcntl.LOCK_UN)
    finally:
        os.close(fd)


def fenced_worker(operation):
    @wraps(operation)
    def run(cfg,rid,pause=False):
        with graph_worker_lock(cfg) as acquired:
            if not acquired:
                return False
            operation(cfg,rid,pause=pause)
            return True
    return run


def create_app(config=None):
    cfg = config or settings()
    initialize(cfg)
    app = FastAPI()

    def principal(header):
        if not gateway.resolve_dataset_scope(header,cfg["tenant_tokens"]):
            raise HTTPException(401)
        return header[7:]

    def owned(db, rid, auth):
        token = principal(auth)
        row = db.execute("SELECT * FROM graph_runs WHERE id=? AND owner=?", (rid,digest(token))).fetchone()
        if not row:
            raise HTTPException(404)
        if scope(cfg,token,Run.model_validate_json(row["request"])) != row["acl"]:
            raise HTTPException(403,"acl_changed")
        return row

    @app.post("/v1/predict")
    def inference(body: Prediction, authorization: str = Header("")):
        token=principal(authorization)
        if token not in cfg.get("predict_tokens",()):
            raise HTTPException(403,"prediction_scope_required")
        request_id=uuid.uuid4().hex
        try:
            result=predict(body)
        except (OSError,RuntimeError):
            result={"status":"unavailable"}
        with connect(cfg) as db:
            db.execute("""INSERT INTO prediction_audit(request_id,owner,status,model_version,as_of)
                          VALUES(?,?,?,?,?)""",(request_id,digest(token),result["status"],
                                                result.get("model_version"),result.get("as_of")))
        if result["status"]=="unavailable":
            raise HTTPException(503,dict(request_id=request_id,error="model_unavailable"))
        return dict(request_id=request_id,**result)

    @app.post("/v1/agent-runs",status_code=202)
    def submit(req: Run, authorization: str = Header(""), idempotency_key: str = Header(min_length=1,max_length=200)):
        token = principal(authorization)
        if not req.question.strip() or (req.mode=="read_tool" and not req.document_id):
            raise HTTPException(422)
        if (req.mode=="sandbox_refund") != (req.arguments is not None):
            raise HTTPException(422,"invalid_arguments")
        acl = scope(cfg,token,req)
        owner, op = digest(token), digest(idempotency_key)
        with connect(cfg) as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT * FROM graph_runs WHERE owner=? AND operation=?", (owner,op)).fetchone()
            if not old and db.execute("SELECT 1 FROM sandbox_receipts WHERE owner=? AND operation=?",
                                      (owner,op)).fetchone():
                raise HTTPException(409,"operation_already_recorded")
            if old:
                if old["request"]!=req.model_dump_json() or old["acl"]!=acl:
                    raise HTTPException(409)
                rid, status = old["id"], old["status"]
            else:
                rid, status = uuid.uuid4().hex, "QUEUED"
                db.execute("INSERT INTO graph_runs(id,owner,operation,request,acl,status,deadline) VALUES(?,?,?,?,?,?,?)",
                           (rid,owner,op,req.model_dump_json(),acl,status,time.time()+120))
                event(db,rid,"state",dict(status=status))
        return dict(run_id=rid,status=status,status_url="/v1/agent-runs/"+rid)

    @app.get("/v1/agent-runs/{rid}")
    def status(rid: str, authorization: str = Header("")):
        with connect(cfg) as db:
            row=owned(db,rid,authorization)
            return dict(run_id=rid,status=row["status"],revision=row["revision"],result=json.loads(row["result"] or "null"))

    @app.get("/v1/approvals/{rid}")
    def preview(rid: str, authorization: str = Header("")):
        permitted=gateway.resolve_dataset_scope(authorization,cfg.get("reviewer_tokens",{}))
        if not permitted:
            raise HTTPException(403)
        with connect(cfg) as db:
            row=db.execute("SELECT * FROM graph_runs WHERE id=?",(rid,)).fetchone()
            if (not row or row["status"]!="WAITING_APPROVAL" or time.time()>=row["deadline"]
                or not set(Run.model_validate_json(row["request"]).kb_ids).issubset(permitted)
                or row["owner"]==digest(authorization[7:])):
                raise HTTPException(404)
            return dict(run_id=rid,expected_revision=row["revision"],**json.loads(row["result"]))

    @app.post("/v1/approvals")
    def decide(body: Decision, authorization: str = Header("")):
        permitted=gateway.resolve_dataset_scope(authorization,cfg.get("reviewer_tokens",{}))
        if not permitted:
            raise HTTPException(403)
        reviewer=digest(authorization[7:])
        with connect(cfg) as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT * FROM graph_runs WHERE id=?",(body.run_id,)).fetchone()
            if not row or not set(Run.model_validate_json(row["request"]).kb_ids).issubset(permitted):
                raise HTTPException(404)
            if row["owner"]==reviewer:
                raise HTTPException(403)
            if (row["status"]!="WAITING_APPROVAL" or row["revision"]!=body.expected_revision
                or time.time()>=row["deadline"] or body.binding!=binding(cfg,row)):
                raise HTTPException(409)
            if not db.execute("""UPDATE graph_approval SET reviewer=?,decision=?
                    WHERE run_id=? AND binding=? AND decision IS NULL""",
                    (reviewer,body.decision,body.run_id,body.binding)).rowcount:
                raise HTTPException(409)
            state="RUNNING" if body.decision=="approve" else "CANCELLED"
            db.execute("UPDATE graph_runs SET status=?,revision=revision+1,result=NULL WHERE id=?",(state,body.run_id))
            event(db,body.run_id,"state" if state=="RUNNING" else "done",dict(status=state))
            return dict(status=state)

    @app.post("/v1/agent-runs/{rid}/cancel")
    def cancel(rid: str, request: Cancellation, authorization: str = Header("")):
        with connect(cfg) as db:
            db.execute("BEGIN IMMEDIATE")
            row=owned(db,rid,authorization)
            if request.expected_revision!=row["revision"] or row["status"] not in ("QUEUED","RUNNING","WAITING_APPROVAL"):
                raise HTTPException(409,"revision_conflict")
            db.execute("UPDATE graph_runs SET status='CANCELLED',revision=revision+1 WHERE id=?",(rid,))
            event(db,rid,"done",dict(status="CANCELLED"))
            return dict(run_id=rid,status="CANCELLED",revision=row["revision"]+1)

    @app.get("/v1/agent-runs/{rid}/events")
    def events(rid: str, authorization: str = Header(""), last_event_id: int = Header(0,ge=0)):
        with connect(cfg) as db:
            owned(db,rid,authorization)
            rows=db.execute("SELECT * FROM graph_events WHERE run_id=? ORDER BY seq",(rid,)).fetchall()
            if last_event_id>rows[-1]["seq"]:
                raise HTTPException(409,"resync")
        def stream():
            cursor=last_event_id
            until=time.monotonic()+30
            while time.monotonic()<until:
                with connect(cfg) as db:
                    db.execute("BEGIN")
                    try:
                        run=owned(db,rid,authorization)
                    except HTTPException:
                        yield "event: error\ndata: {\"error\":\"access_denied\"}\n\n"
                        return
                    pending=db.execute("SELECT * FROM graph_events WHERE run_id=? AND seq>? ORDER BY seq",
                                       (rid,cursor)).fetchall()
                for item in pending:
                    cursor=item["seq"]
                    yield f"id: {cursor}\nevent: {item['event']}\ndata: {item['data']}\n\n"
                    if item["event"]=="done":
                        return
                if run["status"] not in ("QUEUED","RUNNING"):
                    return
                time.sleep(0.25)
            yield ": reconnect\n\n"
        return StreamingResponse(stream(),media_type="text/event-stream",
                                 headers={"Cache-Control":"no-store","X-Accel-Buffering":"no"})
    return app


@fenced_worker
def advance(cfg, rid, pause=False):
    # The durable run ID, never a client conversation ID, selects the checkpoint.
    with connect(cfg) as db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT * FROM graph_runs WHERE id=?",(rid,)).fetchone()
        if row and row["status"]=="WAITING_APPROVAL" and row["deadline"]<=time.time():
            db.execute("UPDATE graph_runs SET status='FAILED',result=NULL,revision=revision+1 WHERE id=?",(rid,))
            event(db,rid,"done",dict(status="FAILED",error="expired"))
            return
        if not row or row["status"] not in ("QUEUED","RUNNING"):
            return
        req=Run.model_validate_json(row["request"])
        token=next((t for t in cfg["tenant_tokens"] if digest(t)==row["owner"]), "")
        if row["status"]=="QUEUED":
            db.execute("UPDATE graph_runs SET status='RUNNING',revision=revision+1 WHERE id=?",(rid,))
            event(db,rid,"state",dict(status="RUNNING",node="router"))

    def guard():
        with connect(cfg) as db:
            if not db.execute("SELECT 1 FROM graph_runs WHERE id=? AND status='RUNNING'",(rid,)).fetchone():
                raise PermissionError()
        if time.time()>=row["deadline"] or not token or scope(cfg,token,req)!=row["acl"]:
            raise PermissionError()

    cfg=dict(cfg,trace_id=rid,deadline=row["deadline"])

    def read(state):
        with span(cfg,state["route"]):
            return perform(state)

    def perform(state):
        guard()
        if state["route"]=="predict":
            return {"result":predict(Prediction(alias=ALIAS,text=req.question))}
        if state["route"]=="sandbox_refund":
            return {"result":{"amount_minor":req.arguments.amount_minor,"currency":"VND",
                              "external_provider_called":False,"status":"sandbox_refund_recorded"}}
        if state["route"]=="rag":
            result=guarded_answer(req.question,dict(cfg,dataset_ids=req.kb_ids,requester_token=token,
                similarity_threshold=cfg.get("similarity_threshold",0.15),
                ollama_url=cfg.get("ollama_url","http://127.0.0.1:11434"),
                ollama_model=cfg.get("ollama_model","qwen2.5:1.5b-instruct")))
            return {"result":{"answer":result["answer"],"citations":result["citations"]}}
        with connect(cfg) as db:
            args=(row["owner"],json.dumps(req.kb_ids))
            where=" FROM uploads WHERE owner=? AND dataset_id IN (SELECT value FROM json_each(?))"
            if state["route"]=="data":
                counts=db.execute("SELECT status,count(*)"+where+" GROUP BY status",args)
                return {"result":{"counts":dict(counts.fetchall())}}
            item=db.execute("SELECT status"+where+" AND job_id=?",(*args,req.document_id)).fetchone()
            return {"result":{"status":item[0] if item else "not_found"}}

    graph=StateGraph(State)
    graph.add_node("router",lambda state: {"route":state["mode"]})
    graph.add_edge(START,"router")
    graph.add_conditional_edges("router",lambda state: state["route"],{k:k for k in ("rag","data","read_tool","sandbox_refund","predict")})
    for node in ("rag","data","read_tool","sandbox_refund","predict"):
        graph.add_node(node,read)
        graph.add_edge(node,END)
    try:
        guard()
        with SqliteSaver.from_conn_string(str(cfg["jobs"])+".graph") as saver:
            app=graph.compile(checkpointer=saver,interrupt_before=["sandbox_refund"],interrupt_after=["router"] if pause else [])
            options={"configurable":{"thread_id":rid}}
            saved=app.get_state(options)
            if req.mode=="sandbox_refund":
                with connect(cfg) as db:
                    approval=db.execute("SELECT * FROM graph_approval WHERE run_id=?",(rid,)).fetchone()
                if not approval:
                    if not saved.values:
                        invoke_checkpointed(app,{"mode":req.mode},options)
                    if app.get_state(options).next!=("sandbox_refund",):
                        raise RuntimeError("unexpected_checkpoint")
                    with connect(cfg) as db:
                        pending=dict(binding=binding(cfg,row),arguments=req.arguments.model_dump(),
                                     expires=row["deadline"],policy=cfg.get("policy_revision","sandbox-v1"))
                        if db.execute("""UPDATE graph_runs SET status='WAITING_APPROVAL',result=?,revision=revision+1
                                         WHERE id=? AND status='RUNNING'""",(json.dumps(pending),rid)).rowcount:
                            db.execute("INSERT INTO graph_approval(run_id,binding) VALUES(?,?)",(rid,pending["binding"]))
                            event(db,rid,"state",dict(status="WAITING_APPROVAL",node="sandbox_refund"))
                    return
                if (approval["binding"]!=binding(cfg,row) or approval["decision"]!="approve"
                    or not any(digest(t)==approval["reviewer"] and set(req.kb_ids).issubset(ids)
                               for t,ids in cfg.get("reviewer_tokens",{}).items())):
                    raise PermissionError()
            if saved.values and not saved.next:
                output=saved.values
            else:
                output=invoke_checkpointed(app,None if saved.values else {"mode":req.mode},options)
            if pause:
                return
            guard()
            result=output["result"]
            status="ABSTAINED" if ((req.mode=="rag" and not result["citations"]) or
                                   (req.mode=="predict" and result["status"]=="abstained")) else "SUCCEEDED"
    except (PermissionError,HTTPException,RuntimeError,OSError,ValueError):
        result,status=None,"FAILED"
    with connect(cfg) as db:
        if db.execute("""UPDATE graph_runs SET status=?,result=?,revision=revision+1
                         WHERE id=? AND status='RUNNING'""",(status,json.dumps(result),rid)).rowcount:
            if req.mode=="sandbox_refund" and status=="SUCCEEDED":
                if time.time()>=row["deadline"]:
                    db.execute("UPDATE graph_runs SET status='FAILED',result=NULL WHERE id=?",(rid,))
                    status,result="FAILED",None
                else:
                    db.execute("INSERT INTO sandbox_receipts VALUES(?,?,?,?,?)",
                               (row["owner"],row["operation"],binding(cfg,row),rid,req.arguments.amount_minor))
            event(db,rid,"state",dict(node=req.mode,status=status))
            event(db,rid,"done",dict(status=status,result=result))


if __name__=="__main__":
    cfg=settings()
    initialize(cfg)
    next_cleanup=0
    while True:
        if time.monotonic()>=next_cleanup:
            prune(cfg)
            next_cleanup=time.monotonic()+60
        with connect(cfg) as db:
            row=db.execute("SELECT id FROM graph_runs WHERE status IN ('QUEUED','RUNNING') OR (status='WAITING_APPROVAL' AND deadline<=?) ORDER BY rowid LIMIT 1",(time.time(),)).fetchone()
        if row:
            if not advance(cfg,row[0]):
                time.sleep(0.5)
        else:
            time.sleep(0.5)
