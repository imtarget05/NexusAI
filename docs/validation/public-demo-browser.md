# NexusAI public demo browser smoke, 26 Dec 2026

Run `npm ci --prefix scripts/browser-fixture --ignore-scripts --no-audit --no-fund`
and `npm --prefix scripts/browser-fixture run test:public-demo` with Node 24
and Chrome. Set `PUBLIC_DEMO_URL=https://nexusai-lab-tan.pages.dev` to repeat
against the deployed Pages URL. Without it, the test serves `public-demo/`
on a random loopback port.

The first test found that a baggage insurance question incorrectly returned
the baggage weight allowance. The public retrieval rule now abstains on
insurance, compensation and reimbursement topics missing from the fixture
corpus. The corrected local test passed. After deploying commit `32a7271` to
the existing Pages project, the same test passed on the public URL. Chrome
verified role scope, source highlighting, unsupported-question abstention,
history, reset and mobile layout. Hosted
[NexusAI CI run 51929901545](https://github.com/imtarget05/NexusAI/actions/runs/51929901545)
passed both the browser job and Python job.

The Pages app uses a fixed synthetic document collection and JavaScript
retrieval rules. It is separate from the real RAGFlow gateway, model and
document ACL service. This test does not establish RAG answer quality or
server-side authorization. The separate [gateway browser fixture](browser-gateway-fixture.md)
checks the real HTTP gateway against loopback doubles.
