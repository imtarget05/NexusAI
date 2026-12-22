# NexusAI G06 fresh local scan

Observed at 2026-12-22 12:58 UTC. This is a new local scan; the Trivy vulnerability database was refreshed from its configured mirror during the first scan (about 146.81 MiB). The Docker images themselves were not pulled, built, restarted, or changed.

## Python dependency audit

Command: `pip-audit -r requirements.txt -f json`

Result: exit 0, “No known vulnerabilities found”; 29 resolved packages were checked. The machine already had `pip-audit`; no software was installed. Full JSON: [nexusai-python-pip-audit-20261222T1258Z.json](nexusai-python-pip-audit-20261222T1258Z.json), SHA-256 `6c43234d22f8bc98ecbce8b1305b9a619f12279cf4b9c40d66e94e9d4e8e2b47`.

This checks the Python dependency set in `requirements.txt` against the advisory source available to pip-audit. It does not establish coverage of container OS packages, optional/dev dependency sets, or independent security review.

## ClamAV image scans

Scanner: Trivy 0.74.0; scanners: vulnerabilities; local Docker image source; offline image scan after vulnerability database refresh. Both input images were already present locally. Trivy may have reported stale embedded OS package data; scan results identify image contents, not running service health.

| Local image | Image ID / digest | Findings (C/H/M/L/Unknown) | Findings with fixed version |
| --- | --- | ---: | ---: |
| `nexusai-clamav:1.5.5-r1` | `sha256:d2546c46f93c51358ebe0ccc4d2cbd64d6e46d14cc347710ff0a08bcaa2ef233` | 1 / 71 / 134 / 143 / 20 | 0 |
| `clamav/clamav-debian:stable` | `sha256:e079692100c1c8b4d615dcecf9f198f192193cd384c66575680859823868676a` | 1 / 76 / 144 / 149 / 20 | 21 |

Complete machine-readable reports:

- [Current NexusAI ClamAV image](nexusai-clamav-current-fresh-db-20261222T1258Z.json), SHA-256 `e66f1a1e232c30e9e8dd295fd793689f08b18b1c650e52bbccce15c2a1a61d6d`.
- [Cached upstream stable image](nexusai-clamav-upstream-stable-fresh-db-20261222T1258Z.json), SHA-256 `a6fcca92a403f9589eaccdea0297ef5810897d4cafba269c0c642248a085e960`.

The refreshed scan does not show an image with zero critical/high findings; the upstream stable image has more critical/high findings than the local derived image. The local derived image metadata still reports empty configured user and `/init` entrypoint, so the committed unprivileged Dockerfile change is not reflected in the currently cached image. No image was rebuilt or service restarted. G06 remains open pending a safely remediated image, runtime verification, and independent review.
