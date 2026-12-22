# Gemma local API smoke test

Observed at 2026-12-22 13:05 UTC against the user's loopback model service at `http://localhost:1234`. The model list reported `google/gemma-4-e2b` loaded as MLX 4-bit, with a 131072 token context. No model was loaded or downloaded by this test.

## Request 1

One synthetic prompt only, via `POST /v1/chat/completions`; temperature 0 and `max_tokens=32`. The fixture stated that synthetic booking `TR-9001` costs 4,500,000 VND and asked for the fare.

- HTTP 200; elapsed 10,381 ms.
- Response message `content` was empty.
- Usage: 59 prompt tokens, 32 completion tokens, including 30 reasoning tokens.

## Request 2

Schema probe with the same kind of synthetic prompt and `reasoning_effort: "off"` to attempt to bound/disable reasoning. The API rejected the request with HTTP 400. No answer was produced. The local service did not expose `/openapi.json` or `/api/openapi.json` (both returned “Unexpected endpoint or method”). No further inference was attempted.

## Conclusion and limits

The direct local endpoint is reachable and the model was loaded, but this smoke test did not produce usable text. Gemma is not yet proven compatible with NexusAI's configured completion contract, which targets Ollama-style `/v1/chat/completions` at the configured `ollama_url`; this smoke test did not pass through the NexusAI gateway or retrieve from RAGFlow. It is not an AI-16 corpus evaluation, human review, or gate evidence. No credentials, corpus contents, DBs, or shared project services were used.
