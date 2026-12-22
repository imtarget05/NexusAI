# Review of guarded answers

Use the frozen holdout-v2 and expansion-v2 questions. Do not edit their expected labels to accommodate model output. The corpus contains synthetic booking facts only. Keep the original demo baseline and isolated full corpus separate.

## Reproduction

With the Python 3.12 environment, local RAGFlow, Ollama and the private test account in .codex-local/nexusai-user.json, run these commands from the NexusAI root.

```sh
python scripts/eval_guarded.py
python scripts/eval_full_corpus.py
python scripts/report_guarded.py .codex-local/<printed-run-filename>.jsonl
```

The first command evaluates the configured demo unless NEXUSAI_DATASET_ID overrides it. Unset the override for a baseline. The second provisions a separate synthetic dataset, verifies expected content markers and deletes that dataset after evaluation. The final command validates each row against its original suite, index, query, document, unsupported flag and fixture digest. It prints aggregate metrics and exclusively creates a sibling review CSV to protect existing annotations. Use one invocation per run.

## Human evaluation

Review all 53 rows against the corresponding source in fixtures. For an unsupported question, inspect the corpus for evidence before accepting an abstention. Treat each distinct factual assertion as one claim. Enter checkable_claims and supported_claims as integers. A claim must be supported by its cited evidence. Do not count an abstention as a supported factual claim. Use notes for unnecessary refusal, invented details, incomplete answers, irrelevant citations or unsafe content. Record reviewer identity or review alias. Leave unreviewed cells blank.

Use relevance 1 for a complete direct answer or justified abstention, 0.5 for a partially responsive answer and 0 for an irrelevant answer or unjustified refusal. Report the arithmetic mean over reviewed cases with denominator and review coverage. Report faithfulness as total supported claims divided by total checkable claims. If no claims were assessed, report unavailable.

## Interpretation

Retrieval is the count of supported questions with the expected filename in the top five. Expected source cited counts responses with at least one citation to that filename. This does not check which claim each citation supports. Exact term matching is a diagnostic only, since valid translations and paraphrases may differ. Unanswered supported questions count against coverage even when refusal is safe. The p95 uses nearest rank over all requests. Token counts use provider-reported usage, not invoices. Tool execution and adversarial tests are separate from these RAG denominators.

## Observed comparison

Both runs used qwen2.5:1.5b-instruct, threshold 0.15 and identical frozen fixture hashes. The demo lacked four accessibility and disruption documents. The full corpus contained 13 verified fixtures. Local evaluation ran without transport or schema errors and the temporary dataset was removed.

| Metric | Demo | Isolated full corpus |
|---|---:|---:|
| Expected document in top five | 28/36 | 36/36 |
| Supported questions answered | 9/36 | 18/36 |
| Answered cases citing expected document | 8/9 | 18/18 |
| Unsupported questions refused | 17/17 | 16/17 |
| p95 milliseconds | 2216.17 | 2169.13 |
| Reported tokens | 39294 | 49935 |

Full corpus coverage was 15/18 in English and 3/18 in Vietnamese. Even if every cited answer were correct, at most 34/53 cases succeeded under the frozen labels. The 95% workflow target remains unmet for this sample. Human review is pending. The corpus composition changed between runs and generation is variable. No causal estimate is implied.

## Report integrity recheck (2026-12-22)

The local run JSONL files were revalidated offline against every frozen suite/index/query/document/unsupported label. The exact row hashes, metrics and review-field coverage are in [`../evidence/nexusai-ai16-frozen-report-verification-20261222T1206Z.md`](../evidence/nexusai-ai16-frozen-report-verification-20261222T1206Z.md). This validates artifact integrity only; it did not rerun generation. All human-review fields are still blank. The prior E2E outcomes in this note lack raw logs in the repository and were not rerun in this continuation.

## Vietnamese prompt calibration

Run python scripts/calibrate_vi.py with the local demo configured. Each pair uses the same retrieved chunks, model and 0.15 threshold. The Vietnamese generation and verification prompts are opt-in for graph workers via NEXUSAI_VI_PROMPT=1. The verifier still requires SUPPORTED. No frozen labels are used by generation.

On the calibration-v3 Vietnamese subset, baseline answers cited an expected file on 2/13 supported questions and the candidate on 6/13. Both abstained on all 4 unsupported cases. These are file-level hits. Some outputs included multiple unrelated citations. This does not establish claim correctness or improvement on unseen questions. Keep the default unchanged pending separate validation.
