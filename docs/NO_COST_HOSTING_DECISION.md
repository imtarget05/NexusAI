# No-cost hosting decision, 27 Dec 2026

The separate public URL, <https://nexusai-lab-tan.pages.dev/>, now runs a
synthetic knowledge desk on Pages Functions, D1, and Workers AI. Its data and
self-selected roles are examples. It does not host RAGFlow, Ollama, ClamAV, or
the local tenant/job ledger. Remote API and Chrome checks passed on 27 Dec;
see [the evidence](validation/public-demo-browser.md).

The account owner confirmed Workers Free. Cloudflare's [Pages Functions
pricing](https://developers.cloudflare.com/pages/functions/pricing/) counts
Functions against the Workers Free daily request allowance, while static
assets remain free. [D1 Free limits](https://developers.cloudflare.com/d1/platform/pricing/)
hard-stop at the daily read/write quotas. [Workers AI Free
allocation](https://developers.cloudflare.com/workers-ai/platform/pricing/)
hard-stops at its daily neuron allowance; the selected
[GLM 4.7 Flash model](https://developers.cloudflare.com/workers-ai/models/glm-4.7-flash/)
is Free-eligible. The app adds a 100 model-call daily D1 cap. Availability can
stop at these ceilings; the demo does not promise a service level.

The local runtime uses RAGFlow plus its search/storage dependencies, a model
endpoint, and ClamAV. Render's [Free plan documentation](https://render.com/docs/free)
says that Free web services spin down after 15 minutes and lose local files,
Free Postgres expires after 30 days, and a workspace has only one Free Postgres
and one Free Key Value instance. Free web services cannot receive private
network traffic. Existing active Free web services share the workspace's 750
monthly Free instance hours. Supplementary bandwidth/build usage may be billed
when a payment method is configured; payment and spend-limit state have not
been verified here.

Do not publish the gateway alone as a working RAGFlow demo without its actual
retrieval, scanner, model, and tenant storage dependencies. Keep operator tokens
and admin routes private. The Pages URL demonstrates only the edge slice above.
