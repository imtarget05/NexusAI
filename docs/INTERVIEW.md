# Interview Guide: Secure RAGFlow Gateway

## Case-study summary

NexusAI's ingestion ledger was tenant-scoped, but the upstream RAGFlow lookup key was based only on request content. Two tenant tokens mapped to a shared dataset could therefore resolve identical uploads to the same upstream document ID. The fix adds the authenticated tenant hash to the deterministic upstream-name digest and uses the name persisted in the tenant's ledger during recovery.

## Walkthrough

1. Start at `ingest_document` in `nexusai_gateway.py`: authorization supplies the configured dataset scope before ingestion.
2. Follow the request fingerprint and tenant hash into `_document_upload_name`.
3. Follow the DB record that stores `document_name` and the replay path that reads it back.
4. Open `DocumentIngestionTests.test_same_content_uploads_in_a_shared_dataset_use_tenant_specific_upstream_names` and explain the fake upstream catalog, two identities, and same-tenant replay.
5. Explain why this does not replace dataset scope or document ACL checks on retrieval.

## Questions to prepare for

- Why is a tenant-specific upstream name needed when the SQLite idempotency key already includes tenant identity?
- Why is a deterministic digest preferable to putting a bearer value or tenant name in a document filename?
- How does persisting the original upstream name preserve recovery after a process restart?
- What would change if every tenant had a dedicated RAGFlow dataset?
- Which evidence is synthetic, and what additional test is needed against live RAGFlow?

## Evidence boundary

The regression uses synthetic SQLite state and an in-process RAGFlow catalog double. The full unit suite passed locally. No live RAGFlow/model quality, production isolation, or latency claim is made. See [CASE_STUDY.md](CASE_STUDY.md) and [HANDOFF.md](HANDOFF.md).
