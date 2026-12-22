# NexusAI local security and release evidence

Run date: 2026-12-22 UTC. Scope is local repository checks and the existing local ClamAV image; no service restart, package installation, remote CI, deployment, exploit attempt, or production claim was made.

## Python dependencies

- `pip-audit 2.10.1 -r requirements.txt --format json`: exit 0, “No known vulnerabilities found”. It resolved 29 packages. The command emitted cache deserialization warnings but completed successfully. Raw report: [`nexusai-pip-audit-fresh-20261222T092533Z.json`](nexusai-pip-audit-fresh-20261222T092533Z.json), SHA-256 `6c43234d22f8bc98ecbce8b1305b9a619f12279cf4b9c40d66e94e9d4e8e2b47`.
- `pip install --dry-run --report ... -r requirements.txt` completed without installing packages. Its evidence JSON was reduced to the 29 resolved package names/versions, `Requires-Dist`, selected roots/extras, license metadata, and resolver environment; upstream descriptions and unrelated metadata were removed. Sanitized resolver report: [`nexusai-pip-resolve-fresh-20261222T092533Z.json`](nexusai-pip-resolve-fresh-20261222T092533Z.json), SHA-256 `597a5ddbede55970345d115897ce78314d1fff82212e4bdc9a33e1aa2ab5c2d2`. Rebuilding the SBOM from this sanitized report still produces 29 components and 49 dependency edges, same SBOM hash.
- Generated resolved CycloneDX 1.5: [`nexusai-python-resolved-sbom-20261222T092533Z.cdx.json`](nexusai-python-resolved-sbom-20261222T092533Z.cdx.json). It has 29 packages, 49 dependency edges, and license metadata on 29/29 components; this is package metadata, not legal license review. SHA-256 `58dd209e0441d3371585e67fedf1ef1a55fe47d94d364f2bd6e15505c5dedb8d`.

## Container scan

- Fresh Trivy DB updated 2026-12-22 07:12 UTC, downloaded 08:13 UTC, then used offline against local image `nexusai-clamav:1.5.5-r1`, digest `sha256:d2546c46f93c51358ebe0ccc4d2cbd64d6e46d14cc347710ff0a08bcaa2ef233` (`linux/arm64`).
- Result: 1 critical, 71 high, 134 medium, 143 low, 20 unknown. All 72 critical/high records have no fixed version in this DB. The image remains a release blocker. Detailed report: [`nexusai-clamav-trivy-freshdb-20261222T081406Z.json`](nexusai-clamav-trivy-freshdb-20261222T081406Z.json), SHA-256 `dd50c9827e0361365c6a2165d0d1b3e84f33f464aa99d850648c776fee317876`.
- Trivy scanned the existing local image without rebuilding or restarting the ClamAV service. No exploit test was run.

## Tests and workflow validation

- `python3.12 -m unittest discover -s tests -v`: 120/120 passed. This includes unit/in-process mock tests; it is not browser E2E, human review, production inference, or a security review. Log: [`nexusai-full-unit-py312-20261222T081020Z.log`](nexusai-full-unit-py312-20261222T081020Z.log), SHA-256 `21b32e446ffaf515a82eef7f7c6a4ab1956b92deb6ff33c5f71c21b070d3a176`.
- `python3.12 -m py_compile nexusai_gateway.py nexusai_connectors.py nexusai_mcp.py scripts/*.py`: passed.
- `actionlint .github/workflows/ci.yml`: passed locally. No remote workflow was triggered.
- `git diff --check`: passed.

## Remaining G06 blockers

The fresh Python audit found no known advisories for the currently resolved 29-package set, and the prior direct-only SBOM gap is addressed by the generated resolved SBOM. G06 remains open: the ClamAV image has 72 critical/high records without fixed versions, and no independent security review or approval evidence exists. This report cannot close the gate.
