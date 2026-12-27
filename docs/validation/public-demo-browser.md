# NexusAI public edge demo

The Pages site is a small synthetic knowledge desk. Pages Functions create
random one-day demo session tokens, query D1 for documents permitted to the
selected demo scope, and persist scoped chat history. The browser receives
only the permitted documents. `/api/chat` filters rows by the server-stored
scope before retrieval or model dispatch. It refuses to answer when matching
evidence is absent and returns the exact source line as its answer with a
citation. In production a Workers AI binding selects between the top two
source lines using `@cf/zai-org/glm-4.7-flash`; the model cannot create the
final answer. The local CI setting `TEST_EXTRACTIVE=1` skips the model call.

The self-selected `ticket` and `bag` demo scopes show access-control behavior
on synthetic records. They are **not enterprise authentication or identity**.
This edge demo does not run RAGFlow, the local Ollama gateway, document upload,
or an enterprise corpus. The separate [gateway browser fixture](browser-gateway-fixture.md)
checks the local gateway with isolated retrieval and model doubles.

Run `npm ci --prefix scripts/edge-demo` and
`npm ci --prefix scripts/browser-fixture`. Then initialize a local D1 database
using `edge-demo/schema.sql` and `edge-demo/seed.sql` with Wrangler and the
tracked `edge-demo/wrangler.local.toml`. Start `wrangler pages dev public-demo`
with `--d1 DEMO_DB=33333333-3333-4333-8333-333333333333`,
`--binding TEST_EXTRACTIVE=1`, the same `--persist-to` directory, and port
8795. Run `EDGE_DEMO_URL=http://127.0.0.1:8795 node scripts/edge_demo_smoke.mjs`
and `PUBLIC_DEMO_URL=http://127.0.0.1:8795 node scripts/browser-fixture/public_smoke.cjs`.
The `edge-demo-d1` CI job repeats this setup. For the deployed URL, set both
URLs to `https://nexusai-lab-tan.pages.dev` and `EDGE_REQUIRE_AI=1` for the
API smoke. The latter verifies the production model binding is actually used.

Results on 27 Dec 2026: both API and Chrome browser smoke passed against local
Wrangler D1 and the production Pages URL. The remote API smoke required and
observed the `@cf/zai-org/glm-4.7-flash` model identifier. GitHub Actions
[run 52065982127](https://github.com/imtarget05/NexusAI/actions/runs/52065982127)
passed `edge-demo-d1`, gateway browser, and Python jobs. Remote smoke covers
this narrow synthetic slice; it does not establish RAGFlow or Ollama quality.

At 06:45 UTC on 27 Dec 2026, repeated the public API smoke with
`EDGE_DEMO_URL=https://nexusai-lab-tan.pages.dev EDGE_REQUIRE_AI=1 node scripts/edge_demo_smoke.mjs`:
PASS. This checked scope isolation, citation/abstention, persisted history,
and the production Workers AI model identifier. It does not include human
review of answer quality.
The same public URL passed Chrome browser smoke again on 27 Dec 2026:
grounded answer, cross-scope denial, history, reset, and mobile layout.
