# AI-11 — Local Ollama model pricing limitation

## Status
Open / documented limitation.

## Summary
NexusAI runs local inference through Ollama (`http://127.0.0.1:11434`, default model `qwen2.5:1.5b-instruct`) rather than a metered third-party LLM provider. **Ollama local inference has no provider billing price.** Consequently, model cost tracking in NexusAI is **estimation only**, not a real charge.

## Code evidence

### `nexusai_gateway.py` — `record_model_usage()` (nexusai_gateway.py:593)
Usage records persist to the `model_usage` table with:
- `estimated_cost_usd REAL` — populated only when both usage tokens and valid versioned pricing are present.
- `pricing_status TEXT` — set to `estimated_from_provider_usage_and_versioned_rate` when pricing is valid, otherwise `unavailable` and `estimated_cost_usd` is `NULL`.
- `pricing_version`, `pricing_source`, `input_rate_usd_per_million`, `output_rate_usd_per_million` — recorded from the configured pricing entry.

When no valid pricing entry exists for a model, `cost` is `None` and `status` is `unavailable`. No provider invoice or billing integration is consulted.

### `config/model-pricing.sample.json`
The sample is now an empty object (`{}`). It does not supply a zero-rate Ollama entry because no operator billing price is available. With no matching configured rate, usage is recorded with `pricing_status=unavailable` and `estimated_cost_usd=NULL`.

An operator must provide actual versioned rates before the gateway reports a monetary estimate. Token usage remains available without pricing.

Regression evidence: `tests.test_nexus_gateway.TenantScopeTests.test_model_pricing_sample_does_not_treat_local_ollama_as_zero_cost` loads this sample and records synthetic token usage into a temporary SQLite fixture; it asserts `estimated_cost_usd` remains `NULL` and `pricing_status` is `unavailable`. The test is selected individually by `scripts/run_nexus_isolated_regressions.py`, avoiding the other gateway tests that start a local HTTP listener.

### Configuration (nexusai_gateway.py:1481)
Pricing is supplied via `NEXUSAI_MODEL_PRICING_JSON` (default `{}`), i.e. empty unless an operator explicitly provides rates.

## Honest limitation
- There is **no actual operator billing price** for locally-run Ollama inference.
- `estimated_cost_usd` is derived from token counts multiplied by operator-supplied versioned rates; it represents an **estimate only**, never a real charge.
- Until an actual operator price for local Ollama is available, AI-11 remains **PARTIAL**: cost tracking works structurally, but no real monetary cost is attributable.
