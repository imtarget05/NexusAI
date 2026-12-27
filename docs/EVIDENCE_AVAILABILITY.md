# Evidence availability in the public source snapshot

The public repository omits private history and raw local execution logs.
An [inventory of local Markdown links](evidence/local-link-inventory-20261227.json)
at commit `86d00f9` found **123 missing local targets across 22 Markdown files**.
Most are historical JSON or log attachments under `docs/evidence/`. A missing
target is **not available evidence** for the claim beside its link. It must
not be represented as a checked-in test result or used to close a release gate.

The largest concentrations are `docs/evidence/nexusai-current-local-status-20261222.md`
(42 missing targets), `docs/G06-security-evidence.md` (36),
`docs/AI-eval-corpus-evidence.md` (10), and `docs/G03-restore-evidence.md` (7).
The Markdown notes remain historical development records. Representative raw
filenames were not found in the current public Git history, temporary recovery
directory, or Downloads search. No replacement artifacts were fabricated.

For current, independently accessible checks, use the
[hosted CI runs](https://github.com/imtarget05/NexusAI/actions) tied to a
specific commit, the [browser fixture](validation/browser-gateway-fixture.md),
the [live local ClamAV HTTP probe](validation/ai-14-clamav-live-20261226.md),
and the [public demo validation](validation/public-demo-browser.md). Those
checks have their own stated scope and do not replace missing corpus review,
multi-host durability, or full RAGFlow production evidence.

Regenerate the local inventory with
`python3 scripts/audit_local_doc_links.py`. It checks relative Markdown link
targets only; it does not follow external URLs or validate the truth of a
document's claim. Recover original raw artifacts only if their provenance and
privacy can be verified before publication.
