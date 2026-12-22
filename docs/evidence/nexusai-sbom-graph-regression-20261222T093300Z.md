# NexusAI resolved SBOM graph regression

Observed at 2026-12-22 09:33 UTC. A targeted regression exposed that optional extras could be omitted when a package sorted before its parent in name order. The builder now traverses selected dependency states from direct requirement roots, carrying requested extras along each path and evaluating markers for the base context and active extras. This avoids relying on package-name ordering.

- `python3.12 -m unittest discover -s tests -p 'test_nexusai_resolved_sbom.py' -v`: 3/3 pass, including nested extras in reverse lexical dependency order and fail-closed behavior for a missing resolved dependency.
- Re-generated `SBOM.resolved.cdx.json` from the existing pip dry-run resolver report: 29 components, 49 dependency edges, same SHA-256 `58dd209e0441d3371585e67fedf1ef1a55fe47d94d364f2bd6e15505c5dedb8d`.
- After final lint cleanup, `env -i PATH="$PATH" PYTHONNOUSERSITE=1 PYTHONIOENCODING=utf-8 python3.12 -m unittest discover -s tests -v`: 121/121 passed. Final log: [`nexusai-full-unit-py312-20261222T093359Z.log`](nexusai-full-unit-py312-20261222T093359Z.log), SHA-256 `b9d901159c23c764c849f063a427cabb9055b5a3a6163badfa302a5f9c5e46ef`.
- `ruff check scripts/build_nexusai_python_sbom.py tests/test_nexusai_resolved_sbom.py`, `python3.12 -m py_compile nexusai_gateway.py nexusai_connectors.py nexusai_mcp.py scripts/*.py`, `actionlint .github/workflows/ci.yml`, and `git diff --check` passed locally. No remote CI ran.
- A further fixture now verifies that an unselected optional extra is omitted even when its dependency is absent from the resolved set. The focused suite is 4/4 pass; the latest sanitized full suite is 122/122 pass: [`nexusai-full-unit-py312-20261222T093847Z.log`](nexusai-full-unit-py312-20261222T093847Z.log), SHA-256 `275b00b98295dca9ae80951fc92238a526a6df2101bb7ef9b1d5aa5db7ff71c9`.

The SBOM represents the dependency snapshot in the resolver report; this regression does not resolve ClamAV image findings or provide independent security review. G06 remains partial.
