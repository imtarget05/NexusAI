# Bionic Local Model API status check

At 2026-12-22 19:17 local time, loopback-only `GET http://127.0.0.1:1234/v1/models` returned HTTP 200 and listed `google/gemma-4-e2b`, `phonon-40m-multilingual`, and `text-embedding-nomic-embed-text-v1.5`.

A second read-only `GET http://127.0.0.1:1234/api/v0/models` returned HTTP 200 and reported Gemma `state=not-loaded`; `phonon-40m-multilingual` was `loaded`. The Gemma entry identifies architecture `gemma4` and quantization `4bit`. The host has 16 GiB RAM and load averages around 5. Because other session resource use is unknown, no Gemma load or inference request was sent. No server settings or state were changed.

This proves local catalog presence and current not-loaded status only. Synthetic inference, compatibility beyond the model metadata, output quality, and relevance to NexusAI evaluation remain unverified.

## Resource recheck at 2026-12-22 12:50 UTC

A read-only `GET http://127.0.0.1:1234/api/v0/models` again reported `google/gemma-4-e2b` as `not-loaded`; `phonon-40m-multilingual` remained `loaded`. Host memory free was 49% of 16 GiB and load averages were 6.88/6.65/5.93. No prompt was sent and Gemma was not loaded because the host was busy and other session resource use cannot be separated safely.
