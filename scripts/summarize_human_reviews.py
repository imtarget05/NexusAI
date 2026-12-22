"""Validate manually completed AI-16 review CSVs and emit aggregate-only metrics."""
import ast
import csv
import hashlib
import json
import sys
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

REQUIRED = {
    "suite", "index", "query", "expected", "answer", "cited", "error",
    "supported_claims", "checkable_claims", "relevance_0_to_1", "reviewer",
}
SCORE_FIELDS = ("supported_claims", "checkable_claims", "relevance_0_to_1", "reviewer")


def _cited(value: str, line: int) -> bool:
    if not value.strip():
        return False
    try:
        parsed = ast.literal_eval(value)
    except (SyntaxError, ValueError) as error:
        raise ValueError(f"row {line}: invalid cited field") from error
    if not isinstance(parsed, list) or any(not isinstance(item, str) for item in parsed):
        raise ValueError(f"row {line}: cited must be a list of document labels")
    return bool(parsed)


def summarize_review_csv(path: Path) -> dict:
    raw = path.read_bytes()
    rows = list(csv.DictReader(raw.decode("utf-8-sig").splitlines()))
    if not rows:
        raise ValueError("review CSV has no data rows")
    missing_columns = REQUIRED - set(rows[0])
    if missing_columns:
        raise ValueError("review CSV missing columns: " + ", ".join(sorted(missing_columns)))

    seen = set()
    reviewers = Counter()
    reviewed = partial = 0
    total_supported = total_checkable = 0
    relevance_total = Decimal(0)
    for line, row in enumerate(rows, start=2):
        try:
            index = int(row["index"])
        except (TypeError, ValueError) as error:
            raise ValueError(f"row {line}: index must be an integer") from error
        key = (row["suite"], index)
        if not row["suite"] or key in seen:
            raise ValueError(f"row {line}: missing or duplicate suite/index")
        seen.add(key)
        has_citation = _cited(row["cited"], line)
        present = [bool((row.get(field) or "").strip()) for field in SCORE_FIELDS]
        if not any(present):
            continue
        if not all(present):
            partial += 1
            continue
        try:
            supported = int(row["supported_claims"])
            checkable = int(row["checkable_claims"])
        except ValueError as error:
            raise ValueError(f"row {line}: claim counts must be integers") from error
        if supported < 0 or checkable < 0 or supported > checkable:
            raise ValueError(f"row {line}: claim counts must satisfy 0 <= supported <= checkable")
        if not has_citation and supported:
            raise ValueError(f"row {line}: abstention/no-citation row cannot have supported claims")
        try:
            relevance = Decimal(row["relevance_0_to_1"])
        except InvalidOperation as error:
            raise ValueError(f"row {line}: relevance must be numeric") from error
        if not relevance.is_finite() or not Decimal(0) <= relevance <= Decimal(1):
            raise ValueError(f"row {line}: relevance must be between 0 and 1")
        reviewer = row["reviewer"].strip()
        reviewers[reviewer] += 1
        reviewed += 1
        total_supported += supported
        total_checkable += checkable
        relevance_total += relevance

    return {
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "total_rows": len(rows),
        "reviewed_rows": reviewed,
        "partial_rows": partial,
        "unreviewed_rows": len(rows) - reviewed - partial,
        "complete": reviewed == len(rows),
        "coverage": reviewed / len(rows),
        "supported_claims": total_supported,
        "checkable_claims": total_checkable,
        "claim_faithfulness": total_supported / total_checkable if total_checkable else None,
        "mean_relevance": float(relevance_total / reviewed) if reviewed else None,
        "reviewers": dict(sorted(reviewers.items())),
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python scripts/summarize_human_reviews.py REVIEW.csv", file=sys.stderr)
        return 2
    try:
        report = summarize_review_csv(Path(argv[1]))
    except (OSError, UnicodeError, ValueError) as error:
        print(json.dumps({"error": str(error)}))
        return 2
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
