# AI-14 local ClamAV gateway scan, 26 Dec 2026

At `2026-12-26T07:02:06Z`, the existing `infrastructure-clamav-1` container was running and healthy on the loopback `127.0.0.1:13310` port. Its image ID was `sha256:d2546c46f93c51358ebe0ccc4d2cbd64d6e46d14cc347710ff0a08bcaa2ef233`, and `clamd --version` reported `ClamAV 1.5.5/28219/Tue Dec 22 06:27:30 2026`. A direct clamd `zPING` returned `PONG`.

Using `nexusai_gateway._scan_document_with_clamd` with scanning required, a synthetic clean policy byte string was accepted and the standard EICAR antivirus test string raised `MalwareDetectedError`. Pointing the same gateway scan function to an unused loopback port raised `MalwareScannerUnavailableError`; the document was not accepted. All three probes ran in the current Python interpreter against the existing local scanner. They did not modify the running scanner or upload to RAGFlow.

This proves the local gateway scanner protocol and fail-closed behavior for those fixtures at that time. It does not prove that every API upload traverses the scanner, that the signature database catches unknown malware, multi-host availability, current image vulnerability remediation, or production readiness. AI-14 and G06 remain partial.
