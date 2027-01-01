# Secure RAGFlow Gateway: Isolation and Document Lifecycle

## Problem

The gateway keeps ingestion idempotency records per tenant, but RAGFlow identifies documents by dataset and upstream filename. If two configured tenant tokens share a dataset and submit the same filename and bytes, a content-only upstream name can cause the second tenant's lookup to adopt the first tenant's RAGFlow document ID.

This case study addresses ingestion identity and restart recovery. Dataset authorization and document ACL remain the controls that determine what a tenant may retrieve.

## Architecture

```mermaid
flowchart LR
    U[Authenticated bearer] --> H[Hash tenant identity]
    H --> R[Request fingerprint]
    R --> N[Opaque tenant-scoped upstream filename]
    N --> G[RAGFlow dataset]
    H --> L[(SQLite idempotency ledger)]
    L -->|persisted upstream name and document ID| G
    G --> A[Dataset scope and document ACL before retrieval]
```

The filename digest is derived from the tenant hash and the existing request fingerprint. The idempotency ledger stores the resulting `document_name`; a retry uses that stored name rather than recomputing a lookup against an unscoped content-derived filename. No new dependency or upstream source was added.

## ADR: dataset separation versus tenant-scoped names

| Option | Benefit | Cost / limitation |
|---|---|---|
| Dedicated RAGFlow dataset per tenant | Strong upstream partitioning and simpler retrieval boundaries | Requires tenant-specific dataset provisioning and migration |
| Shared dataset with document ACL | Retains a shared corpus while enforcing grants at retrieval | Requires complete ACL setup and ongoing authorization management |
| Shared dataset with tenant-scoped deterministic names (chosen fix) | Avoids accidental upload lookup/reuse across tenant tokens and preserves idempotent retry | Names alone do not authorize retrieval or replace dataset/ACL controls |

This change is intentionally additive to the existing configured bearer-to-dataset mapping, ledger, and ACL path. It does not introduce tenant membership management or claim that a shared dataset is safe without ACL.

## Evidence

The focused regression simulates the RAGFlow document catalog and sends identical content, filename, idempotency key, and dataset for two distinct tenant tokens.

| Check | Result |
|---|---|
| Before fix: both tenant requests resolve to the same upstream document ID | RED: `doc-1 == doc-1`; targeted suite ran 63 tests with 1 expected failure |
| After fix: requests create different upstream names and document IDs | PASS: targeted suite ran 63 tests |
| Same-tenant replay continues to return its original document without another upload | PASS in the same regression |
| Complete NexusAI unit suite | PASS: 190 tests |
| Live RAGFlow integration or latency benchmark | NOT RUN; local service/model was not provisioned for this task |

Commands were run from the repository root:

```sh
python3 -m unittest discover -s tests -p 'test_nexus_gateway.py' -v
python3 -m unittest discover -s tests -v
```

The first pre-fix full baseline was 189 tests, all passing. The measured result is a functional isolation/replay invariant using synthetic in-process doubles, not a live upstream deployment, answer-quality metric, or production security certification.

## Source and attribution

- Original gateway behavior and fix: `nexusai_gateway.py` (`_document_upload_name`, `ingest_document`).
- Regression: `tests/test_nexus_gateway.py` (`test_same_content_uploads_in_a_shared_dataset_use_tenant_specific_upstream_names`).
- The repository README identifies RAGFlow v1.1.0, Apache-2.0, as an upstream runtime. This change does not copy RAGFlow code or add dependencies.
- No root `LICENSE` file is tracked in the checked-out repository. Do not infer a standalone license grant from the upstream runtime's license.
- AI assistance: test design, failure analysis, code change, and documentation were AI-assisted. The implementation and local verification are the work recorded on the feature branch; no live service or hardware results are claimed.

## Limitations and next work

The configured token-to-dataset mapping remains the identity source; there is no tenant membership lifecycle or per-tenant rate limit. A shared dataset is only retrieval-safe when its ACL configuration is complete. Next, run the document lifecycle regression against the repository's pinned local RAGFlow stack and exercise a worker restart between upstream upload and ledger completion. Keep all data synthetic.
