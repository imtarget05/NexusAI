"""Private local metrics. Never persist input text, tokens, raw errors or source names."""
from contextlib import contextmanager
import time

from nexusai_jobs import connect, digest


@contextmanager
def span(cfg, node):
    if node not in {"retrieval","model","read_tool","data","sandbox_refund","rag","predict"}:
        raise ValueError("invalid node")
    started=time.monotonic()
    attrs={}
    outcome="error"
    try:
        if time.time()>=cfg.get("deadline",float("inf")):
            raise TimeoutError()
        yield attrs
        if time.time()>=cfg.get("deadline",float("inf")):
            raise TimeoutError()
        outcome="ok"
    finally:
        if "trace_id" in cfg:
            tokens=attrs.get("tokens")
            if type(tokens) is not int or not 0<=tokens<=2**31-1:
                tokens=None
            elapsed=round((time.monotonic()-started)*1000,2)
            with connect(cfg) as db:
                db.execute("""INSERT INTO graph_spans(run_id,node,elapsed_ms,outcome,tokens,config_hash)
                    VALUES(?,?,?,?,?,?)""",(cfg["trace_id"],node,elapsed,outcome,tokens,
                    digest(str((cfg.get("ollama_model"),cfg.get("similarity_threshold"),cfg.get("policy_revision"))))))
