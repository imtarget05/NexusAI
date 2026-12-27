"""List Markdown links to missing local files without following external URLs."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
from pathlib import Path
from urllib.parse import unquote


LINK = re.compile(r"\[[^\]]+\]\(([^)]+)\)")
SKIP_DIRS = {".git", ".venv", "node_modules"}


def missing_links(root: Path) -> list[dict[str, str]]:
    missing = []
    for source in sorted(root.rglob("*.md")):
        if SKIP_DIRS.intersection(source.relative_to(root).parts):
            continue
        for target in LINK.findall(source.read_text(encoding="utf-8")):
            if target.startswith(("https://", "http://", "mailto:", "#", "data:")):
                continue
            local = unquote(target.split("#", 1)[0].split("?", 1)[0])
            if local and not (source.parent / local).exists():
                missing.append({"source": str(source.relative_to(root)), "target": target})
    return missing


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    root = args.root.resolve()
    commit = subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "HEAD"], text=True).strip()
    links = missing_links(root)
    print(json.dumps({"project_commit": commit, "missing_count": len(links),
                      "source_count": len({row["source"] for row in links}),
                      "missing_links": links}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
