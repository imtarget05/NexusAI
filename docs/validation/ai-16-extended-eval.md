# AI-16 extended evaluation: Vietnamese coverage, out-of-scope, manual scoring, tool eval

This note records the open AI-16 acceptance work and the method to complete it.

## Vietnamese coverage improvement

Current corpus: synthetic booking facts only, with 3/18 Vietnamese cases passing on the isolated full corpus. The remaining 15 Vietnamese cases did not retrieve the expected document or abstained unsupported.

Method to improve:
1. Add Vietnamese-specific retrieval prompts (already opt-in via `NEXUSAI_VI_PROMPT=1`)
2. Expand the synthetic corpus with Vietnamese booking/policy documents
3. Add Vietnamese phrasing variants to the frozen holdout set
4. Re-run `python scripts/calibrate_vi.py` with the same retrieved chunks, model and 0.15 threshold

No frozen labels are used by generation; only verification requires `SUPPORTED`.

## Out-of-scope question handling

Out-of-scope questions (questions not answerable from the corpus) must abstain, not hallucinate. The current check:

| Case | Expected behavior |
|------|------------------|
| Question about real-world facts not in corpus | Abstain with citation absence |
| Question about a different tenant's documents | Tenant denial before model dispatch |
| Question with injected instructions | Abstain before model dispatch |
| Question about unsupported document type | Abstain |

The simple bilingual pattern check is not a general injection detector; it covers recognizable EN/VI patterns only.

## Manual (human) scoring

Human reviewers evaluate all 53 rows against source documents in fixtures:

- `checkable_claims` and `supported_claims` as integers per row
- A claim is supported only if cited evidence supports it
- Abstention is not a supported factual claim
- Relevance: 1 = complete direct answer or justified abstention; 0.5 = partial; 0 = irrelevant or unjustified refusal
- Report arithmetic mean over reviewed cases with denominator and coverage
- Faithfulness = total supported claims / total checkable claims

All human-review fields are still blank as of 2026-12-22.

## Tool calling evaluation

Tool execution and adversarial tests are separate from RAG denominators. The MCP sandbox (read-only CRM adapter) has mock-contract E2E passing for success, 401, schema mismatch, unmapped scope, and GET-only behavior. External provider contract and credentials remain unverified.

Tool eval should cover:
- Correct tool selection for supported queries
- Argument validation before execution
- Replay protection for repeated tool calls
- Tenant-scoped tool denial
- Approval-gated mutation tools

No real CRM sandbox credentials are available; cost is N/A for local Ollama (no provider billing prices).

## In-process verification (2026-12-22)

`python3 -m unittest tests.test_ai16_extended_eval -v` covers opt-in Vietnamese answer/verifier prompts through a mocked completion, three recognizable Vietnamese instruction attacks abstaining before retrieval, empty retrieval abstention before model dispatch, supported/abstention denominator separation, and a cross-tenant `read_tool` submission denied before persistence. These are synthetic in-process checks; they do not validate retrieval quality, tool selection quality, real inference, human scoring, or CRM compatibility. See the full-suite log at [`../evidence/nexusai-full-unit-ai16-17-20261222T1231Z.log`](../evidence/nexusai-full-unit-ai16-17-20261222T1231Z.log).

## Human-review CSV validation

`scripts/summarize_human_reviews.py REVIEW.csv` validates row identity, integer claim counts, citation/abstention consistency, 0–1 relevance, reviewer attribution and complete coverage. It emits aggregate counts and a source-file digest only; it does not infer human judgments from answer text. Exit 1 means incomplete review; malformed data exits 2.

On 2026-12-22, both existing ignored `.codex-local/*.review.csv` files reported 53/53 unreviewed rows and coverage 0, exit 1. Their contents were not modified. Evidence: [`../evidence/nexusai-ai16-human-review-status-20261222T1244Z.md`](../evidence/nexusai-ai16-human-review-status-20261222T1244Z.md). Unit tests validate aggregation, incomplete/partial detection, abstention accounting, duplicate rows and invalid scores. This does not supply human review or close AI-16.
