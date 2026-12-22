"""Evaluate fixed synthetic fixtures. Output is restricted to local review."""
import hashlib
import json
import os
import secrets
import sys
import tempfile
import time
from pathlib import Path

root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from nexusai_policy import guarded_answer


def main():
    os.umask(0o077)
    local=root/".codex-local"
    out=local/("guarded-"+str(time.time_ns())+".jsonl")
    print(out.name,flush=True)
    model="qwen2.5:1.5b-instruct"
    with tempfile.TemporaryDirectory() as tmp, out.open("x") as f:
        cfg=dict(ragflow_url="http://127.0.0.1:9388",ollama_url="http://127.0.0.1:11434",
                 ragflow_token=json.loads((local/"nexusai-user.json").read_text())["api_token"],
                 dataset_ids=[os.getenv("NEXUSAI_DATASET_ID") or json.loads((local/"nexusai-demo.json").read_text())["dataset_id"]],
                 requester_token=secrets.token_hex(24),evaluation_db_path=tmp+"/eval.db",
                 ollama_model=model,similarity_threshold=0.15)
        for suite in ("holdout","expansion"):
            raw=(root/"eval"/f"nexusai-rag-{suite}-v2.json").read_bytes()
            for i,case in enumerate(json.loads(raw)["cases"],1):
                q=case["query"]
                meta={}
                started=time.monotonic()
                try:
                    result=guarded_answer(q,cfg,observe=meta.__setitem__)
                    error=None
                except Exception as exc:
                    result={"answer":"","citations":[]}
                    error=type(exc).__name__
                ms=round((time.monotonic()-started)*1000,2)
                expected=case.get("expected_document")
                cited=[c["document"] for c in result["citations"]]
                answer=result["answer"].casefold()
                terms=all(t.casefold() in answer for t in case.get("expected_terms",[]))
                groups=all(any(t.casefold() in answer for t in g) for g in case.get("expected_term_groups",[]))
                row=dict(suite=suite,index=i,sha256=hashlib.sha256(raw).hexdigest(),model=model,
                         language=case.get("language","en" if q.isascii() else "vi"),query=q,
                         expected=expected,unsupported=case.get("expect_empty",False),cited=cited,
                         answer=result["answer"],retrieved=meta.get("retrieval",[])[:5],
                         tokens=meta.get("usage",{}).get("total_tokens"),elapsed_ms=ms,error=error,
                         literal_match=terms and groups if expected else None)
                print(json.dumps(row,ensure_ascii=False),file=f,flush=True)
                print(suite,i,ms,error or "ok",flush=True)


if __name__=="__main__":
    main()
