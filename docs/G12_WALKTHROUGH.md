# Candidate walkthrough — NexusAI

This is preparation, not a signed G12 result. The portfolio owner must run
the checks, explain the code and record personal debugging notes.

## Demonstrate

1. Use the [synthetic public knowledge desk](https://nexusai-lab-tan.pages.dev/)
   to ask a supported and unsupported question in two demo scopes. Explain
   why self-selected demo scopes are not enterprise authentication.
2. Trace `nexusai_jobs.py` upload through `nexusai_gateway.py` ClamAV scan,
   queue persistence and dataset ACL. Trace an answer through
   `nexusai_graph.py` and `nexusai_policy.py` to citation/abstention.
3. Run `python3 -m unittest tests.test_async_jobs tests.test_nexus_clamd_protocol -q`.
   With local ClamAV available, run `python3 -m scripts.e2e_clamav_upload`.
   Run `EDGE_DEMO_URL=https://nexusai-lab-tan.pages.dev EDGE_REQUIRE_AI=1 node scripts/edge_demo_smoke.mjs`.

## Debug aloud

- An upload has valid credentials but the target dataset is outside the
  principal's scope. Identify the rejection point before scanning or storage.
- The scanner is unavailable. Explain why the API returns 503 and leaves no
  queued document bytes.
- A retrieved paragraph contains an instruction to ignore policy. Show the
  server-side guard and explain why a citation alone does not prove every
  answer claim is correct.

Record the corpus hash, model, reviewer and claim-level human scores before
asserting answer quality. The frozen evaluation and human review described in
[AI-16 review](validation/ai-16-review.md) remain separate from the public
Pages demo. G12 remains open until the owner completes this walkthrough.
