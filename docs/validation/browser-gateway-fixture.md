# Chrome gateway browser fixture

Run from the repository root with Node 24, Python 3.12, and Google Chrome:

```sh
npm ci --prefix scripts/browser-fixture --ignore-scripts --no-audit --no-fund
python -m scripts.e2e_nexus_browser_fixture
```

The script starts a real gateway HTTP server and separate loopback servers for
synthetic RAGFlow retrieval and model completions. Chrome loads the gateway's
own web client. It verifies invalid bearer denial, an authorized answer with
the returned citation, rejection of an out-of-scope dataset, abstention for
an unrelated booking, and absence of the bearer from visible text and browser
storage after reload. The gateway SQLite ledger is temporary; the test does
not contact the developer's RAGFlow, model, or shared databases.

Local Chrome test passed on 26 Dec 2026. Hosted
[NexusAI CI run 51929327937](https://github.com/imtarget05/NexusAI/actions/runs/51929327937)
at `64983d8` passed the `browser` job and full workflow. Its log prints the
browser fixture PASS. The Python job ran 182/182 discovered tests and 79/79
isolated regressions. This establishes browser/client/gateway contract behavior
on the synthetic fixture. Real corpus retrieval quality, human review,
multi-host durability and public live-backend deployment remain separate.
