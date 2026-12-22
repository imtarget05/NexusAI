# ClamAV rootless image configuration check

The pinned upstream ClamAV image contains `/init-unprivileged`. Upstream documentation describes using this entrypoint as the `clamav` user: <https://github.com/Cisco-Talos/clamav-documentation/blob/main/src/manual/Installing/Docker.md>. Its purpose is to avoid the default `/init` operations that need root to chown mounted signature state and edit config files.

Changes in `infrastructure/clamav.Dockerfile` set `USER clamav` and `ENTRYPOINT ["/init-unprivileged"]` after the apt upgrade layer. Validation:

- `docker run --rm --network none --user clamav --entrypoint /init-unprivileged --mount type=volume,source=infrastructure_clamav-signatures,target=/var/lib/clamav,readonly nexusai-clamav:1.5.5-r1 clamd --version` returned `ClamAV 1.5.5/28219/Tue Dec 22 06:27:30 2026`. This exercised only `clamd --version`; no daemon was started.
- `docker compose -f infrastructure/clamav.compose.yml config --quiet`: pass.
- `docker build --check -f infrastructure/clamav.Dockerfile .`: pass with no warnings. BuildKit fetched base-image metadata only; it did not download image layers or install packages.
- Built and removed a one-layer probe image from the already cached `nexusai-clamav:1.5.5-r1` using `docker build --pull=false`, with `USER clamav` and `/init-unprivileged`. Inspect reported `User="clamav"` and `Entrypoint=["/init-unprivileged"]`; running `clamd --version` through that entrypoint passed with `--network none`.
- Ran `clamscan` in a transient network-disabled container as `clamav`, mounting the signature volume and a synthetic EICAR test file read-only. It reported `Eicar-Test-Signature FOUND` and expected exit code 1. No daemon or host service was opened.
- `trivy fs --skip-version-check --skip-db-update --skip-java-db-update --skip-check-update --offline-scan --scanners misconfig,secret` against the updated source: 0 misconfigurations and 0 secrets. JSON: [`nexusai-trivy-rootless-candidate-20261222T1922Z.json`](nexusai-trivy-rootless-candidate-20261222T1922Z.json), SHA-256 `8d50ff578bb4e9306318b9aa495362702a68a35cd3afbd8b22417ff1aae95724`.
- `git diff --check`: pass.

The base image was not rebuilt because the pinned base digest is not available locally as a separate image and fetching it would download software. The existing `infrastructure-clamav-1` container was not restarted or changed. A read-only inspect after commit showed it is still running image `sha256:d2546c46f93c51358ebe0ccc4d2cbd64d6e46d14cc347710ff0a08bcaa2ef233`, configured user empty (root), entrypoint `/init`. Full rootless daemon startup, healthcheck, and signature-refresh behavior therefore remain unverified. The direct EICAR engine check does not validate daemon integration. The Trivy image vulnerability findings and independent G06 security review remain open.
