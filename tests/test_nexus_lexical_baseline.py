"""Verify the offline lexical diagnostic uses the production evaluation scorer."""
import contextlib
import io
import json
import unittest
from pathlib import Path

from scripts.evaluate_nexus_synthetic_lexical_baseline import main


class LexicalBaselineTests(unittest.TestCase):
    def test_expansion_v2_offline_diagnostic_keeps_bilingual_and_abstention_metrics(self):
        dataset_path = Path(__file__).resolve().parents[1] / 'eval' / 'nexusai-rag-expansion-v2.json'
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(main(dataset_path), 0)
        report = json.loads(output.getvalue())

        self.assertEqual(report['dataset_version'], 'nexusai-synthetic-expansion-v2')
        self.assertEqual((report['case_count'], report['answerable_count'], report['ood_count']), (26, 18, 8))
        self.assertEqual(report['fixture_count'], 13)
        self.assertEqual(report['metrics_by_language']['en']['case_count'], 13)
        self.assertEqual(report['metrics_by_language']['vi']['case_count'], 13)
        self.assertEqual(report['metrics_by_language']['en']['ood_count'], 4)
        self.assertEqual(report['metrics_by_language']['vi']['ood_count'], 4)
        self.assertEqual(report['metrics']['recall_at_3'], 1.0)
        self.assertEqual(report['metrics']['abstain_accuracy'], 0.0)
        self.assertEqual(len(report['failed_cases']), 8)
        self.assertIn('not the configured RAGFlow retrieval', report['limits'][0])

    def test_expansion_metrics_are_reported_separately_for_english_and_vietnamese(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(main(), 0)
        report = json.loads(output.getvalue())

        self.assertEqual(report['case_count'], 18)
        self.assertEqual(report['answerable_count'], 14)
        self.assertEqual(report['ood_count'], 4)
        self.assertEqual(report['metrics']['recall_at_3'], 1.0)
        self.assertEqual(report['metrics']['abstain_accuracy'], 0.0)
        self.assertEqual(report['metrics_by_language']['en']['answerable_count'], 7)
        self.assertEqual(report['metrics_by_language']['vi']['answerable_count'], 7)
        self.assertEqual(report['metrics_by_language']['en']['recall_at_1'], 0.7143)
        self.assertEqual(report['metrics_by_language']['vi']['recall_at_1'], 0.8571)
        self.assertEqual(report['metrics_by_language']['en']['abstain_accuracy'], 0.0)
        self.assertEqual(report['metrics_by_language']['vi']['abstain_accuracy'], 0.0)
        self.assertEqual(report['max_similarity_by_class']['answerable']['count'], 14)
        self.assertEqual(report['max_similarity_by_class']['out_of_domain']['count'], 4)
        self.assertEqual(len(report['case_max_similarity']), 18)
        self.assertTrue(all(case['max_similarity'] > 0 for case in report['case_max_similarity']
                            if case['expect_empty']))
        self.assertIn('not comparable to RAGFlow similarity', report['limits'][3])
        self.assertNotIn('mean_latency_ms', report['metrics'])
        self.assertIn('not the configured RAGFlow retrieval', report['limits'][0])


if __name__ == '__main__':
    unittest.main()
