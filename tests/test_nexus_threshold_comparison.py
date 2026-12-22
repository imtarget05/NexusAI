"""Exercise the threshold-comparison harness with mocked retrieval only."""
import contextlib
import io
import json
import os
import unittest
from unittest.mock import patch

from scripts import e2e_nexus_threshold_comparison as comparison


class ThresholdComparisonHarnessTests(unittest.TestCase):
    def test_includes_expansion_v2_grounded_and_abstention_cases(self):
        output = io.StringIO()
        fake_metrics = {
            'passed_cases': 1,
            'recall_at_1': 1.0,
            'recall_at_5': 1.0,
            'mrr': 1.0,
            'citation_accuracy': 1.0,
            'abstain_accuracy': 0.5,
            'mean_latency_ms': 0.0,
        }
        with patch.dict(os.environ, {
                'NEXUSAI_RAGFLOW_TOKEN': 'synthetic-token',
                'NEXUSAI_DATASET_ID': 'synthetic-dataset'}, clear=True), \
             patch.object(comparison, 'run_evaluation', return_value=fake_metrics) as evaluate, \
             contextlib.redirect_stdout(output):
            self.assertEqual(comparison.main(), 0)

        report = json.loads(output.getvalue())
        v2_reports = [row for row in report['reports']
                      if row['dataset_version'] == 'nexusai-synthetic-expansion-v2']
        self.assertEqual(len(v2_reports), 2)
        for row in v2_reports:
            self.assertEqual(row['groups']['all']['query_count'], 26)
            self.assertEqual(row['groups']['en']['query_count'], 13)
            self.assertEqual(row['groups']['vi']['query_count'], 13)
            self.assertEqual(row['groups']['all']['abstain_accuracy'], 0.5)
        all_case_calls = [call.args[0] for call in evaluate.call_args_list if len(call.args[0]) == 26]
        self.assertEqual(len(all_case_calls), 2)
        self.assertTrue(all(sum(bool(case.get('expect_empty')) for case in cases) == 8
                            for cases in all_case_calls))


if __name__ == '__main__':
    unittest.main()
