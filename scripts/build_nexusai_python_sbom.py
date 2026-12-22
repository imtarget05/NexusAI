"""Build a resolved Python dependency SBOM from pip's dry-run report."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any

from pip._vendor.packaging.markers import default_environment
from pip._vendor.packaging.requirements import Requirement
from pip._vendor.packaging.utils import canonicalize_name


def build_sbom(report: dict[str, Any], requirements_path: str, app_name: str, app_version: str) -> dict[str, Any]:
    environment = default_environment()
    environment.update({key: str(value) for key, value in report.get("environment", {}).items() if key in environment})
    packages: dict[str, dict[str, Any]] = {}
    for item in report.get("install", []):
        metadata = item.get("metadata", {})
        name = canonicalize_name(metadata.get("name", ""))
        if not name or name in packages:
            raise ValueError(f"invalid or duplicate resolved package: {name!r}")
        packages[name] = {**item, "metadata": metadata}

    if not packages:
        raise ValueError("resolver report contains no packages")

    roots = {name for name, item in packages.items() if item.get("requested")}
    if not roots:
        raise ValueError("resolver report contains no requested roots")
    requirements = Path(requirements_path).read_text(encoding="utf-8").splitlines()
    direct: set[str] = set()
    direct_extras: dict[str, set[str]] = {}
    for raw in requirements:
        line = raw.strip()
        if not line or line.startswith(("#", "-", "http:", "https:")):
            continue
        requirement = Requirement(line)
        if requirement.marker and not requirement.marker.evaluate(environment):
            continue
        name = canonicalize_name(requirement.name)
        direct.add(name)
        direct_extras.setdefault(name, set()).update(requirement.extras)
    if direct != roots:
        raise ValueError(f"direct requirements do not match resolver roots: expected={sorted(direct)} actual={sorted(roots)}")

    def ref(name: str) -> str:
        metadata = packages[name]["metadata"]
        return f"pkg:pypi/{name}@{metadata['version']}"

    components: list[dict[str, Any]] = []
    for name in sorted(packages):
        metadata = packages[name]["metadata"]
        component: dict[str, Any] = {
            "type": "library", "name": metadata["name"], "version": metadata["version"],
            "purl": ref(name), "bom-ref": ref(name),
        }
        expression = metadata.get("license_expression")
        license_name = metadata.get("license")
        if expression:
            component["licenses"] = [{"license": {"expression": expression}}]
        elif license_name and license_name.strip().lower() not in {"unknown", "license unspecified"}:
            component["licenses"] = [{"license": {"name": license_name.strip()}}]
        components.append(component)
    graph: dict[str, set[str]] = {name: set() for name in packages}
    pending = [(name, frozenset(direct_extras.get(name, set()) | set(packages[name].get("requested_extras", [])))) for name in roots]
    visited: set[tuple[str, frozenset[str]]] = set()
    while pending:
        name, active_extras = pending.pop()
        state = (name, active_extras)
        if state in visited:
            continue
        visited.add(state)
        metadata = packages[name]["metadata"]
        for raw in metadata.get("requires_dist", []) or []:
            requirement = Requirement(raw)
            if requirement.marker:
                # Evaluate the base dependency context and each extra actually
                # activated along a selected root-to-package path.
                marker_passes = requirement.marker.evaluate({**environment, "extra": ""})
                if not marker_passes:
                    marker_passes = any(
                        requirement.marker.evaluate({**environment, "extra": extra})
                        for extra in active_extras
                    )
                if not marker_passes:
                    continue
            target = canonicalize_name(requirement.name)
            if target not in packages:
                raise ValueError(f"missing resolved dependency: {name} -> {target}")
            graph[name].add(target)
            pending.append((target, frozenset(requirement.extras)))

    dependencies = [
        {"ref": ref(name), "dependsOn": sorted(ref(child) for child in graph[name])}
        for name in sorted(packages)
    ]

    root_ref = f"urn:nexusai:{re.sub(r'[^a-zA-Z0-9._-]', '-', app_name)}:{app_version}"
    return {
        "bomFormat": "CycloneDX", "specVersion": "1.5", "version": 1,
        "metadata": {"component": {"type": "application", "name": app_name, "version": app_version, "bom-ref": root_ref}},
        "components": components,
        "dependencies": [{"ref": root_ref, "dependsOn": [ref(name) for name in sorted(roots)]}, *dependencies],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", required=True, help="pip install --dry-run --report JSON")
    parser.add_argument("--requirements", default="requirements.txt")
    parser.add_argument("--output", default="SBOM.resolved.cdx.json")
    args = parser.parse_args()
    report = json.loads(Path(args.report).read_text(encoding="utf-8"))
    bom = build_sbom(report, args.requirements, "NexusAI", "workspace")
    Path(args.output).write_text(json.dumps(bom, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"wrote {args.output}: {len(bom['components'])} components, {sum(len(row.get('dependsOn', [])) for row in bom['dependencies'])} edges")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
