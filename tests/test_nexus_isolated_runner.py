"""Check the safe test runner strips configured NexusAI endpoints and credentials."""
import os
import unittest
from unittest.mock import patch

from scripts.run_nexus_isolated_regressions import MODULES, child_environment


class IsolatedRunnerTests(unittest.TestCase):
    def test_child_environment_does_not_inherit_nexusai_settings(self):
        with patch.dict(os.environ, {
            'NEXUSAI_EVALUATION_DB': '/tmp/should-not-be-used.sqlite3',
            'NEXUSAI_RAGFLOW_URL': 'http://127.0.0.1:9',
            'NEXUSAI_RAGFLOW_TOKEN': 'synthetic-test-secret',
            'NEXUSAI_BIND_HOST': '0.0.0.0',
        }, clear=False):
            env = child_environment()

        self.assertEqual(set(env), {'PATH', 'PYTHONNOUSERSITE', 'PYTHONIOENCODING'})
        self.assertEqual(len(MODULES), 14)
        self.assertNotIn('tests.test_nexus_gateway', MODULES)
        self.assertNotIn('tests.test_nexus_connectors', MODULES)
        self.assertIn('tests.test_nexus_upstream_url', MODULES)
        self.assertIn('tests.test_nexus_chat_contract', MODULES)
        self.assertIn('tests.test_nexus_connector_redirect', MODULES)
        self.assertIn(
            'tests.test_nexus_gateway.TenantScopeTests.test_malformed_model_completion_records_failure_and_fails_over',
            MODULES,
        )
        self.assertIn(
            'tests.test_nexus_gateway.TenantScopeTests.test_model_pricing_sample_does_not_treat_local_ollama_as_zero_cost',
            MODULES,
        )


if __name__ == '__main__':
    unittest.main()
