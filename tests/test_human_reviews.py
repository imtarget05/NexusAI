import csv
import tempfile
import unittest
from pathlib import Path

from scripts.summarize_human_reviews import summarize_review_csv

FIELDS = ["suite", "index", "language", "query", "expected", "answer", "cited", "error",
          "supported_claims", "checkable_claims", "relevance_0_to_1", "reviewer", "notes"]


def write_rows(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)


class HumanReviewSummaryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "review.csv"

    def test_aggregates_completed_claim_and_relevance_reviews(self):
        write_rows(self.path, [
            {"suite": "holdout", "index": 1, "query": "synthetic question", "answer": "fact [1]",
             "cited": "['fare.txt']", "supported_claims": 2, "checkable_claims": 3,
             "relevance_0_to_1": "1", "reviewer": "reviewer-a"},
            {"suite": "holdout", "index": 2, "query": "synthetic OOD", "answer": "no answer",
             "cited": "[]", "supported_claims": 0, "checkable_claims": 0,
             "relevance_0_to_1": "0.5", "reviewer": "reviewer-b"},
        ])
        report = summarize_review_csv(self.path)
        self.assertTrue(report["complete"])
        self.assertEqual(report["coverage"], 1)
        self.assertEqual(report["claim_faithfulness"], 2 / 3)
        self.assertEqual(report["mean_relevance"], 0.75)
        self.assertEqual(report["reviewers"], {"reviewer-a": 1, "reviewer-b": 1})

    def test_blank_review_fields_are_reported_as_incomplete(self):
        write_rows(self.path, [{"suite": "holdout", "index": 1, "query": "synthetic", "cited": "[]"}])
        report = summarize_review_csv(self.path)
        self.assertFalse(report["complete"])
        self.assertEqual(report["unreviewed_rows"], 1)
        self.assertEqual(report["coverage"], 0)
        self.assertIsNone(report["claim_faithfulness"])

    def test_blank_citation_cell_is_a_valid_abstention_representation(self):
        write_rows(self.path, [{"suite": "holdout", "index": 1, "query": "synthetic OOD",
                               "cited": "", "supported_claims": 0, "checkable_claims": 0,
                               "relevance_0_to_1": "1", "reviewer": "reviewer-a"}])
        report = summarize_review_csv(self.path)
        self.assertTrue(report["complete"])
        self.assertEqual(report["reviewed_rows"], 1)
        self.assertIsNone(report["claim_faithfulness"])

    def test_partial_review_is_not_counted_as_complete(self):
        write_rows(self.path, [{"suite": "holdout", "index": 1, "query": "synthetic", "cited": "[]",
                               "supported_claims": 0, "reviewer": "reviewer-a"}])
        report = summarize_review_csv(self.path)
        self.assertEqual(report["partial_rows"], 1)
        self.assertEqual(report["reviewed_rows"], 0)

    def test_claims_cannot_exceed_checkable_claims(self):
        write_rows(self.path, [{"suite": "holdout", "index": 1, "query": "synthetic", "cited": "['x']",
                               "supported_claims": 2, "checkable_claims": 1,
                               "relevance_0_to_1": "1", "reviewer": "reviewer-a"}])
        with self.assertRaisesRegex(ValueError, "supported <= checkable"):
            summarize_review_csv(self.path)

    def test_abstention_cannot_receive_supported_claims(self):
        write_rows(self.path, [{"suite": "holdout", "index": 1, "query": "synthetic", "cited": "[]",
                               "supported_claims": 1, "checkable_claims": 1,
                               "relevance_0_to_1": "1", "reviewer": "reviewer-a"}])
        with self.assertRaisesRegex(ValueError, "abstention/no-citation"):
            summarize_review_csv(self.path)

    def test_duplicate_case_is_rejected(self):
        row = {"suite": "holdout", "index": 1, "query": "synthetic", "cited": "[]"}
        write_rows(self.path, [row, row])
        with self.assertRaisesRegex(ValueError, "duplicate suite/index"):
            summarize_review_csv(self.path)


if __name__ == "__main__":
    unittest.main()
