import tempfile
import unittest
from pathlib import Path

from scripts.build_nexusai_python_sbom import build_sbom


class ResolvedSbomTests(unittest.TestCase):
    def report(self):
        return {
            "environment": {"python_version": "3.12.0", "sys_platform": "linux"},
            "install": [
                {"requested": True, "requested_extras": ["secure"], "metadata": {"name": "app-root", "version": "1.0", "requires_dist": ["child>=1; extra == 'secure'"], "provides_extra": ["secure"], "license": "MIT"}},
                {"requested": False, "metadata": {"name": "child", "version": "2.0", "requires_dist": ["leaf; python_version >= '3.12'"], "license_expression": "Apache-2.0"}},
                {"requested": False, "metadata": {"name": "leaf", "version": "3.0", "requires_dist": []}},
            ],
        }

    def test_builds_transitive_edges_extras_markers_and_licenses(self):
        with tempfile.TemporaryDirectory() as directory:
            requirements = Path(directory) / "requirements.txt"
            requirements.write_text("app-root[secure]==1.0\n", encoding="utf-8")
            sbom = build_sbom(self.report(), str(requirements), "NexusAI", "1.0")
        refs = {component["name"]: component["bom-ref"] for component in sbom["components"]}
        dependencies = {entry["ref"]: set(entry.get("dependsOn", [])) for entry in sbom["dependencies"]}
        self.assertIn(refs["child"], dependencies[refs["app-root"]])
        self.assertIn(refs["leaf"], dependencies[refs["child"]])
        self.assertEqual(sbom["components"][0]["licenses"][0]["license"]["name"], "MIT")
        self.assertEqual(sbom["components"][1]["licenses"][0]["license"]["expression"], "Apache-2.0")

    def test_fails_closed_for_missing_resolved_dependency(self):
        report = self.report()
        report["install"] = report["install"][:1]
        with tempfile.TemporaryDirectory() as directory:
            requirements = Path(directory) / "requirements.txt"
            requirements.write_text("app-root[secure]==1.0\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "missing resolved dependency"):
                build_sbom(report, str(requirements), "NexusAI", "1.0")

    def test_propagates_extras_independent_of_package_sort_order(self):
        report = {
            "environment": {"python_version": "3.12.0", "sys_platform": "linux"},
            "install": [
                {"requested": True, "requested_extras": ["secure"], "metadata": {"name": "z-root", "version": "1", "provides_extra": ["secure"], "requires_dist": ["a-child[crypto]; extra == 'secure'"]}},
                {"requested": False, "metadata": {"name": "a-child", "version": "1", "provides_extra": ["crypto"], "requires_dist": ["b-leaf; extra == 'crypto'"]}},
                {"requested": False, "metadata": {"name": "b-leaf", "version": "1", "requires_dist": []}},
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            requirements = Path(directory) / "requirements.txt"
            requirements.write_text("z-root[secure]==1\n", encoding="utf-8")
            sbom = build_sbom(report, str(requirements), "NexusAI", "1.0")
        refs = {component["name"]: component["bom-ref"] for component in sbom["components"]}
        dependencies = {entry["ref"]: set(entry.get("dependsOn", [])) for entry in sbom["dependencies"]}
        self.assertIn(refs["a-child"], dependencies[refs["z-root"]])
        self.assertIn(refs["b-leaf"], dependencies[refs["a-child"]])

    def test_ignores_unselected_optional_dependency(self):
        report = {
            "environment": {"python_version": "3.12.0", "sys_platform": "linux"},
            "install": [
                {"requested": True, "metadata": {"name": "root", "version": "1", "provides_extra": ["docs"], "requires_dist": ["missing-doc-tool; extra == 'docs'"]}},
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            requirements = Path(directory) / "requirements.txt"
            requirements.write_text("root==1\n", encoding="utf-8")
            sbom = build_sbom(report, str(requirements), "NexusAI", "1.0")
        root_ref = sbom["components"][0]["bom-ref"]
        root_dependencies = next(entry for entry in sbom["dependencies"] if entry["ref"] == root_ref)
        self.assertEqual(root_dependencies["dependsOn"], [])


if __name__ == "__main__":
    unittest.main()
