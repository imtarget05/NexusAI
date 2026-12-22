"""Summarize complete frozen runs without treating string overlap as human review."""
import csv
import hashlib
import json
import math
import sys
from pathlib import Path


def summarize(rows):
    supported=[r for r in rows if not r["unsupported"]]
    unsupported=[r for r in rows if r["unsupported"]]
    answered=[r for r in supported if r["cited"] and not r["error"]]
    tokens=[r["tokens"] for r in rows if type(r["tokens"]) is int]
    return dict(total=len(rows),errors=sum(bool(r["error"]) for r in rows),
        supported=len(supported),retrieved_at_5=sum(r["expected"] in r["retrieved"] for r in supported),
        answered_supported=len(answered),expected_source_cited=sum(r["expected"] in r["cited"] for r in answered),
        literal_match_with_source=sum(r["literal_match"] and r["expected"] in r["cited"] for r in answered),
        unsupported=len(unsupported),correct_abstentions=sum(not r["error"] and not r["cited"] for r in unsupported),
        p95_ms=sorted(r["elapsed_ms"] for r in rows)[math.ceil(.95*len(rows))-1],
        reported_tokens=sum(tokens),rows_with_token_counts=len(tokens))


def main(path):
    root=Path(__file__).resolve().parents[1]
    rows=[json.loads(line) for line in path.read_text().splitlines()]
    expected={}
    for suite in ("holdout","expansion"):
        raw=(root/"eval"/f"nexusai-rag-{suite}-v2.json").read_bytes()
        for i,c in enumerate(json.loads(raw)["cases"],1):
            expected[suite,i]=(hashlib.sha256(raw).hexdigest(),c["query"],c.get("expected_document"),c.get("expect_empty",False))
    for r in rows:
        if expected.pop((r["suite"],r["index"]))!=(r["sha256"],r["query"],r["expected"],r["unsupported"]):
            raise ValueError("fixture changed")
    if expected:
        raise ValueError("missing rows")
    report={"overall":summarize(rows),"unique_questions":len({r["query"] for r in rows}),
            "models":sorted({r["model"] for r in rows}),"threshold":0.15,
            "run_sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
            "fixture_sha256":{r["suite"]:r["sha256"] for r in rows}}
    for field in ("language","suite"):
        report[field]={k:summarize([r for r in rows if r[field]==k]) for k in sorted({r[field] for r in rows})}
    print(json.dumps(report,indent=2))
    with path.with_suffix(".review.csv").open("x",newline="",encoding="utf-8-sig") as f:
        writer=csv.writer(f)
        fields=["suite","index","language","query","expected","answer","cited","error"]
        writer.writerow(fields+["supported_claims","checkable_claims","relevance_0_to_1","reviewer","notes"])
        for r in rows:
            values=[str(r[k] or "") for k in fields]
            writer.writerow([("'"+s if s.lstrip().startswith(("=","+","-","@")) else s) for s in values]+[""]*5)


if __name__=="__main__":
    main(Path(sys.argv[1]))
