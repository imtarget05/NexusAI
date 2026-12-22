"""Multinomial naive Bayes for informational routing only."""
import hashlib
import json
import math
import re
import unicodedata
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ROOT=Path(__file__).resolve().parent
LABELS=("baggage","refund","schedule")
ALIAS="support-intent"
ARTIFACT=ROOT/"models/support-intent-v2.json"
APPROVED_SHA256="b1d48ddf3bd9eba88a5b84f7c5937d01a1d217c26d0e070a09e291d87b58dfcf"


class Prediction(BaseModel):
    model_config=ConfigDict(extra="forbid",strict=True)
    alias: Literal["support-intent"]
    text: str = Field(min_length=1,max_length=4000,pattern=r"\S")


def features(text):
    words=re.findall(r"[^\W\d_]+",unicodedata.normalize("NFC",text.casefold()))
    stop={"what","the","is","a","an","i","my","to","do","can","how","for","on","are","when",
          "tôi","có","được","là","của","và","không","cho","một","thì"}
    return [word for word in words if word not in stop]


def train(rows):
    counts={label:Counter() for label in LABELS}
    documents=Counter()
    for label,text in rows:
        counts[label].update(features(text))
        documents[label]+=1
    return dict(counts=counts,documents=documents)


def classify(model,text):
    counts=model["counts"]
    vocab=set().union(*(counts[k] for k in LABELS))
    words=[w for w in features(text) if w in vocab]
    if not words:
        return None
    scores={}
    for label in LABELS:
        freq=counts[label]
        total=sum(freq.values())+len(vocab)
        scores[label]=math.log(model["documents"][label])+sum(
            math.log((freq.get(w,0)+1)/total) for w in words)
    return max(scores,key=scores.get)


def build():
    raw=(ROOT/"fixtures/support_intents.tsv").read_bytes()
    rows=[line.split("\t") for line in raw.decode().splitlines()]
    if len({text.casefold() for _,_,text in rows})!=len(rows):
        raise ValueError("duplicate examples")
    model=train([(label,text) for split,label,text in rows if split=="train"])
    cases=[(label,classify(model,text)) for split,label,text in rows if split=="holdout"]
    model.update(alias=ALIAS,version="nb-v2",fixture_sha256=hashlib.sha256(raw).hexdigest(),
                 holdout=dict(total=len(cases),correct=sum(a==b for a,b in cases),
                              by_label={k:dict(Counter(b for a,b in cases if a==k)) for k in LABELS}))
    return (json.dumps(model,sort_keys=True,ensure_ascii=False,indent=2)+"\n").encode()


def predict(request: Prediction):
    raw=ARTIFACT.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=APPROVED_SHA256:
        raise RuntimeError("model_unavailable")
    model=json.loads(raw)
    if model["alias"]!=request.alias:
        raise RuntimeError("model_unavailable")
    label=classify(model,request.text)
    return dict(alias=request.alias,model_version=model["version"],as_of=datetime.now(timezone.utc).isoformat(),
                status="predicted" if label else "abstained",label=label)


if __name__=="__main__":
    data=build()
    ARTIFACT.write_bytes(data)
    print(hashlib.sha256(data).hexdigest(),json.loads(data)["holdout"])
