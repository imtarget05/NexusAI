"""Classify tracked NexusAI blobs against a pinned RAGFlow source checkout.

Run with --ragflow-checkout pointing at the official RAGFlow v1.1.0 tag. Git blob
IDs identify byte-identical files even when their paths differ. This is file
provenance, not an authorship audit.
"""

import argparse
import json
import subprocess
from collections import defaultdict
from pathlib import Path


RAGFLOW_COMMIT = "43ee1ef65c11b15f6979c7a487fed7cc47a3da98"
EMPTY_BLOB = "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391"


def tracked_blobs(root: Path, commit: str) -> tuple[dict[str, str], dict[str, list[str]]]:
    rows = subprocess.check_output(["git", "-C", str(root), "ls-tree", "-r", "-z", commit])
    by_path = {}
    by_blob = defaultdict(list)
    for row in rows.split(b"\0"):
        if not row:
            continue
        metadata, raw_path = row.split(b"\t", 1)
        blob = metadata.split()[2].decode("ascii")
        path = raw_path.decode("utf-8")
        by_path[path] = blob
        by_blob[blob].append(path)
    return by_path, by_blob


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ragflow-checkout", type=Path, required=True)
    parser.add_argument("--project-commit", default="HEAD")
    args = parser.parse_args()
    ragflow = args.ragflow_checkout.resolve()
    commit = subprocess.check_output(["git", "-C", str(ragflow), "rev-parse", "HEAD"], text=True).strip()
    if commit != RAGFLOW_COMMIT:
        parser.error(f"RAGFlow checkout must be {RAGFLOW_COMMIT}; found {commit}")

    project = Path(__file__).resolve().parents[1]
    project_commit = subprocess.check_output(
        ["git", "-C", str(project), "rev-parse", "--verify", f"{args.project_commit}^{{commit}}"],
        text=True).strip()
    ours, _ = tracked_blobs(project, project_commit)
    upstream, upstream_by_blob = tracked_blobs(ragflow, RAGFLOW_COMMIT)
    common_paths = sorted(set(ours) & set(upstream))
    exact = []
    empty_matches = []
    for path, blob in sorted(ours.items()):
        if blob in upstream_by_blob:
            if blob == EMPTY_BLOB:
                empty_matches.append(path)
                continue
            exact.append({"project_path": path, "ragflow_paths": sorted(upstream_by_blob[blob]), "git_blob": blob})
    report = {
        "ragflow_repository": "https://github.com/infiniflow/ragflow",
        "ragflow_tag": "v1.1.0",
        "ragflow_commit": RAGFLOW_COMMIT,
        "project_commit": project_commit,
        "counts": {
            "project_paths": len(ours),
            "ragflow_paths": len(upstream),
            "same_path": len(common_paths),
            "same_path_identical": sum(ours[p] == upstream[p] for p in common_paths),
            "exact_blob_matches": len(exact),
            "empty_blob_matches": len(empty_matches),
        },
        "same_path_differences": [p for p in common_paths if ours[p] != upstream[p]],
        "exact_blob_matches": exact,
        "empty_blob_matches": empty_matches,
    }
    print(json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
