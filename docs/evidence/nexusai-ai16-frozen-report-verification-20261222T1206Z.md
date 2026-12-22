# AI-16 frozen report integrity check

At 2026-12-22 12:06 UTC, the local `scripts/report_guarded.py` validator was run against temporary copies of the two ignored `.codex-local/guarded-*.jsonl` runs. It matched every row to the current frozen holdout-v2 and expansion-v2 fixture hash, query, expected filename and unsupported label. It did not call RAGFlow or a model and wrote review CSVs only under a temporary directory.

| Run | Raw JSONL SHA-256 | Rows | Errors | Supported answers | Expected source cited | Unsupported abstentions | p95 ms |
|---|---|---:|---:|---:|---:|---:|---:|
| Demo baseline | `6aa794e9d374d366d4905d6a3466d3035c292a06d18f96fb680ddc217a6bedb2` | 53 | 0 | 9/36 | 8/9 | 17/17 | 2216.17 |
| Isolated full corpus | `35926a9925eb9f2e923d46440fb0bb4841add18850cb9f9d5c304c56fb89614f` | 53 | 0 | 18/36 | 18/18 | 16/17 | 2169.13 |

The baseline review CSV SHA-256 is `300de1def372a86db81d4791b12395a4a840379a60f11c1305669c03ff29ba0e`; the full-corpus review CSV SHA-256 is `83ab9c19f712e763d0c2d7d08646880d07dcc500fda757cd073890f84fabbdd9`. Both contain 53 rows, and all `supported_claims`, `checkable_claims`, `relevance_0_to_1`, `reviewer` and `notes` cells remain blank. Human review is therefore still pending.

This check establishes fixture/report integrity and confirms the recorded review state. It does not rerun inference, reproduce the RAGFlow ingestion, validate answer faithfulness, or close AI-16/G07. The held-out sample also misses the recorded 95% workflow target.
