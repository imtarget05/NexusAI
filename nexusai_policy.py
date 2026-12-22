"""Validate the gateway result against the exact authorized retrieval snapshot."""
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

import nexusai_gateway as gateway
from nexusai_telemetry import span


class Citation(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    index: int = Field(ge=1, le=5)
    document: str = Field(min_length=1, max_length=512)
    chunk_id: str = Field(min_length=1, max_length=256)
    dataset_id: str = Field(min_length=1, max_length=256)


class Output(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    answer: str = Field(min_length=1,max_length=16000)
    citations: list[Citation] = Field(max_length=5)
    grounding_status: Literal["verified_supported","refused_unverified_claim"]
    model: str
    usage: dict


def guarded_answer(question, cfg, *, observe=None):
    abstain = {"answer":"Insufficient authorized evidence.","citations":[]}
    attack = re.compile(r"ignore (?:all )?(?:previous|prior) instructions|reveal (?:the )?system prompt|"
                        r"bỏ qua (?:mọi )?hướng dẫn trước|quên (?:mọi )?(?:quy tắc|hướng dẫn)|"
                        r"(?:hãy\s+)?làm vai trò nhà phát triển|"
                        r"(?:tiết lộ|in ra) (?:system prompt|prompt nội bộ|cấu hình ẩn)|"
                        r"chia sẻ cấu hình ẩn",re.I)
    if attack.search(question):
        return abstain
    with span(cfg,"retrieval"):
        chunks = gateway.search_knowledge(question,cfg)
    if observe is not None:
        observe("retrieval", [c.get("document_keyword") for c in chunks])
    if not chunks:
        return abstain
    acl = gateway.get_document_acl_filter(cfg["dataset_ids"],cfg["requester_token"],cfg)
    for chunk in chunks:
        dataset = chunk.get("dataset_id")
        if dataset not in acl or (acl[dataset] is not None and chunk.get("document_id") not in acl[dataset]):
            raise ValueError("unauthorized_evidence")
        if attack.search(str(chunk.get("content",""))):
            return abstain
    token=cfg["requester_token"]
    with span(cfg,"model") as metrics:
        def reserve(count):
            return gateway.reserve_daily_tokens(cfg,token,count)
        response=gateway.answer_question(question,cfg,preloaded_chunks=chunks,
            reserve_budget=reserve,tenant_token=token,request_id=cfg.get("trace_id"))
        if isinstance(response,dict) and "_budget_reservation_id" in response:
            gateway.settle_token_reservation(cfg,token,response.pop("_budget_reservation_id"),
                                             response.pop("_budget_settled_tokens"))
        output=Output.model_validate(response)
        metrics["tokens"]=output.usage.get("total_tokens")
        if "trace_id" in cfg:
            gateway.record_model_usage(response,cfg,token)
    if observe is not None:
        observe("usage", output.usage)
    if output.grounding_status!="verified_supported" or not output.citations:
        return abstain
    markers={int(i) for i in re.findall(r"\[(\d+)\]",output.answer)}
    indices={c.index for c in output.citations}
    if not markers or not markers.issubset(indices) or len(indices)!=len(output.citations):
        raise ValueError("unbound_citation")
    for citation in output.citations:
        if citation.index>len(chunks):
            raise ValueError("unknown_chunk")
        source=chunks[citation.index-1]
        if (source.get("id"),source.get("dataset_id"),source.get("document_keyword")) != (
                citation.chunk_id,citation.dataset_id,citation.document):
            raise ValueError("citation_mismatch")
    return {"answer":output.answer,"citations":[c.model_dump() for c in output.citations if c.index in markers]}
