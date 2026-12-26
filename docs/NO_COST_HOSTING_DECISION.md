# No-cost hosting decision, 26 Dec 2026

The separate public URL, <https://nexusai-lab-tan.pages.dev/>, returned HTTP
200 on 26 Dec 2026. Its checked-in `public-demo/` code is a synthetic browser
interaction. It does not host the RAGFlow retrieval stack, model runtime,
ClamAV, or the persistent tenant/job ledger.
Cloudflare's [Pages pricing](https://developers.cloudflare.com/pages/functions/pricing/)
states that static asset requests do not invoke Functions and are free and
unlimited; this demo currently has no Pages Functions.

The local runtime uses RAGFlow plus its search/storage dependencies, a model
endpoint, and ClamAV. Render's [Free plan documentation](https://render.com/docs/free)
says that Free web services spin down after 15 minutes and lose local files,
Free Postgres expires after 30 days, and a workspace has only one Free Postgres
and one Free Key Value instance. Free web services cannot receive private
network traffic. Existing active Free web services share the workspace's 750
monthly Free instance hours. Supplementary bandwidth/build usage may be billed
when a payment method is configured; payment and spend-limit state have not
been verified here.

Do not publish the gateway alone as a working RAG demo without its actual
retrieval, scanner, model, and tenant storage dependencies. Keep operator tokens
and admin routes private. The current Pages URL is an interaction preview, not
a hosted RAG quality or persistence result.
