"""Local durable upload service. Run API and worker as separate processes."""
import hashlib
import logging
import json
import os
import sqlite3
import stat
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, Header, HTTPException, Query, Response, UploadFile
from starlette.concurrency import run_in_threadpool

import nexusai_gateway as gateway


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def settings():
    tokens = json.loads(os.environ["NEXUSAI_TENANT_DATASETS"])
    if not isinstance(tokens, dict) or not tokens or not all(
        token and isinstance(ids, list) and ids and all(isinstance(i, str) and i for i in ids)
        for token, ids in tokens.items()
    ):
        raise ValueError("invalid tenant configuration")
    timeout = int(os.getenv("NEXUSAI_JOB_TIMEOUT_SECONDS", "1800"))
    if not 1 <= timeout <= 86400:
        raise ValueError("invalid job deadline")
    return dict(timeout=timeout, tenant_tokens=tokens, jobs=os.getenv("NEXUSAI_JOB_DB", ".codex-local/jobs.sqlite3"),
                evaluation_db_path=os.getenv("NEXUSAI_EVALUATION_DB", ".codex-local/nexusai-evaluations.sqlite3"),
                ragflow_url=os.getenv("NEXUSAI_RAGFLOW_URL", "http://127.0.0.1:9388"),
                ragflow_token=os.environ["NEXUSAI_RAGFLOW_TOKEN"], malware_scan_required=True,
                clamd_host=os.getenv("NEXUSAI_CLAMD_HOST", "127.0.0.1"),
                clamd_port=int(os.getenv("NEXUSAI_CLAMD_PORT", "13310")))


@contextmanager
def connect(cfg):
    path = Path(cfg["jobs"])
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink():
        raise PermissionError('job_queue_file_permissions')
    path.touch(mode=0o600, exist_ok=True)
    if stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise PermissionError('job_queue_file_permissions')
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    try:
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS uploads(
                seq INTEGER PRIMARY KEY, job_id TEXT UNIQUE, owner TEXT, dataset_id TEXT,
                operation TEXT, fingerprint TEXT, filename TEXT, content BLOB, status TEXT,
                document_id TEXT, available REAL DEFAULT 0, lease TEXT, failures INTEGER DEFAULT 0,
                UNIQUE(owner,operation))""")
            db.execute("""CREATE TABLE IF NOT EXISTS upload_deadlines(
                job_id TEXT PRIMARY KEY, expires REAL NOT NULL, failure_code TEXT)""")
            yield db
    finally:
        db.close()


def enqueue(cfg, owner, dataset, key, name, content):
    fingerprint = hashlib.sha256(json.dumps([dataset, name]).encode()+content).hexdigest()
    with connect(cfg) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT * FROM uploads WHERE owner=? AND operation=?", (owner, key)).fetchone()
        if row:
            if fingerprint != row["fingerprint"]:
                raise HTTPException(409, "key_conflict")
            return row["job_id"], row["status"], True
        job = uuid.uuid4().hex
        db.execute("""INSERT INTO uploads(job_id,owner,dataset_id,operation,fingerprint,filename,content,status)
                      VALUES(?,?,?,?,?,?,?,'queued')""", (job, owner, dataset, key, fingerprint, name, content))
        db.execute("INSERT INTO upload_deadlines(job_id,expires) VALUES(?,?)",
                   (job,time.time()+cfg.get("timeout",1800)))
        return job, "queued", False


def create_app(config=None):
    cfg = config or settings()
    app = FastAPI()

    def authorize(header):
        scope = gateway.resolve_dataset_scope(header, cfg["tenant_tokens"])
        if not scope:
            raise HTTPException(401, "authentication_required")
        return digest(header[7:]), scope

    @app.post("/v1/documents", status_code=202)
    async def upload(response: Response, dataset_id: str = Form(), file: UploadFile = File(),
                     authorization: str = Header(""), idempotency_key: str = Header(min_length=1, max_length=200)):
        owner, scope = authorize(authorization)
        if dataset_id not in scope:
            raise HTTPException(403, "dataset_denied")
        data = await file.read(gateway.MAX_DOCUMENT_BYTES+1)
        if len(data)>gateway.MAX_DOCUMENT_BYTES:
            raise HTTPException(413, "too_large")
        try:
            gateway.validate_document_content(file.filename, data)
        except ValueError:
            raise HTTPException(422, "invalid_document") from None
        try:
            await run_in_threadpool(gateway._scan_document_with_clamd, data, cfg)
        except gateway.MalwareDetectedError:
            raise HTTPException(422, "malware_detected") from None
        except gateway.MalwareScannerUnavailableError:
            raise HTTPException(503, "malware_scanner_unavailable") from None
        job, status, replay = await run_in_threadpool(
            enqueue, cfg, owner, dataset_id, digest(idempotency_key), file.filename, data)
        if replay:
            response.status_code = 200
        return dict(job_id=job, status=status, replayed=replay)

    @app.get("/v1/documents/{job_id}")
    def status(job_id: str, authorization: str = Header("")):
        owner, scope = authorize(authorization)
        with connect(cfg) as db:
            row = db.execute("SELECT job_id,dataset_id,document_id,status,failure_code FROM uploads LEFT JOIN upload_deadlines USING(job_id) WHERE owner=? AND job_id=?",
                             (owner,job_id)).fetchone()
            if not row or row["dataset_id"] not in scope:
                raise HTTPException(404, "not_found")
            return dict(row)

    @app.get("/v1/documents")
    def listing(authorization: str = Header(""), cursor: int = Query(0,ge=0), limit: int = Query(25,ge=1,le=100)):
        owner, scope = authorize(authorization)
        with connect(cfg) as db:
            rows = db.execute("""SELECT seq,job_id,dataset_id,document_id,status FROM uploads
                WHERE owner=? AND seq>? AND dataset_id IN (SELECT value FROM json_each(?))
                ORDER BY seq LIMIT ?""", (owner,cursor,json.dumps(scope),limit+1)).fetchall()
            return dict(data=[dict(r) for r in rows[:limit]],next_cursor=rows[limit-1]["seq"] if len(rows)>limit else None)
    return app


def claim(cfg, lease_seconds=180):
    with connect(cfg) as db:
        row = db.execute("""UPDATE uploads SET lease=?,available=?,status='running'
            WHERE seq=(SELECT seq FROM uploads WHERE status IN ('running','queued','parsing')
            AND (available<=? OR seq IN (SELECT u.seq FROM uploads u JOIN upload_deadlines d USING(job_id)
                WHERE d.expires<=? AND u.status IN ('running','queued','parsing')))
            ORDER BY available,seq LIMIT 1) RETURNING *""",
            (uuid.uuid4().hex,time.time()+lease_seconds,time.time(),time.time())).fetchone()
        if row:
            db.execute("INSERT OR IGNORE INTO upload_deadlines(job_id,expires) VALUES(?,?)",
                       (row["job_id"],time.time()+cfg.get("timeout",1800)))
            expires = db.execute("SELECT expires FROM upload_deadlines WHERE job_id=?", (row["job_id"],)).fetchone()[0]
            return dict(row,expires=expires)


def work(cfg):
    row = claim(cfg)
    if not row:
        return False
    token = next((t for t, ids in cfg["tenant_tokens"].items()
                  if digest(t)==row["owner"] and row["dataset_id"] in ids), None)
    doc, failures = row["document_id"], row["failures"]
    state = "failed"
    try:
        if token and time.time()<row["expires"]:
            scoped = dict(cfg,dataset_ids=[row["dataset_id"]])
            if not doc:
                _, result = gateway.ingest_document(row["dataset_id"],row["filename"],row["content"],
                    "async-"+row["job_id"],scoped,token)
                doc = result["document_id"]
            info = gateway.get_ingested_document(doc, scoped, token) if doc else None
            state = info["status"] if info else "parsing"
            if state=="ready" and info["chunk_count"]<1:
                state = "parsing"
    except ValueError:
        state = "failed"
    except (RuntimeError, OSError, sqlite3.Error):
        failures += 1
        state = "failed" if failures>=8 else "queued"
    with connect(cfg) as db:
        if time.time()>=row["expires"]:
            state, reason = "failed", "deadline_exceeded"
        else:
            reason = "processing_failed" if token else "access_revoked"
        changed = db.execute("""UPDATE uploads SET status=?,document_id=?,lease=NULL,failures=?,available=?,
            content=CASE WHEN ? OR ? IS NOT NULL THEN NULL ELSE content END WHERE seq=? AND lease=?""",
            (state,doc,failures,time.time()+min(60,2**failures),state in ("failed","ready"),doc,row["seq"],row["lease"])).rowcount
        if changed and state=="failed":
            db.execute("UPDATE upload_deadlines SET failure_code=? WHERE job_id=?", (reason,row["job_id"]))
    if changed and state=="failed":
        logging.getLogger("nexusai.jobs").warning("job_failed id=%s reason=%s",row["job_id"],reason)
    return True


if __name__ == "__main__":
    config = settings()
    while True:
        if not work(config):
            time.sleep(0.5)
