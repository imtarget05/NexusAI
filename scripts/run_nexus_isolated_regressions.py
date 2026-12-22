"""Run only the reviewed NexusAI in-process/temporary-fixture regression set.

Live E2E scripts are intentionally excluded. The child environment omits all
NEXUSAI_* settings so endpoint URLs, credentials and persistent DB paths from a
developer shell cannot redirect these tests to configured services.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULES = (
    'tests.test_nexus_malware_config',
    'tests.test_nexus_clamd_protocol',
    'tests.test_nexus_ingestion_security',
    'tests.test_nexus_auth_isolation',
    'tests.test_nexus_eval_corpus',
    'tests.test_nexus_restore',
    'tests.test_nexus_web_ui',
    'tests.test_nexus_lexical_baseline',
    'tests.test_nexus_isolated_runner',
    'tests.test_nexus_upstream_url',
    'tests.test_nexus_connector_redirect',
    'tests.test_nexus_chat_contract',
    'tests.test_nexus_gateway.TenantScopeTests.test_malformed_model_completion_records_failure_and_fails_over',
    'tests.test_nexus_gateway.TenantScopeTests.test_model_pricing_sample_does_not_treat_local_ollama_as_zero_cost',
)


def child_environment() -> dict[str, str]:
    """Return a minimal environment that cannot inherit configured endpoints or credentials."""
    return {
        'PATH': os.environ.get('PATH', ''),
        'PYTHONNOUSERSITE': '1',
        'PYTHONIOENCODING': 'utf-8',
    }


def main() -> int:
    result = subprocess.run([sys.executable, '-m', 'unittest', '-v', *MODULES],
                            cwd=ROOT, env=child_environment(), check=False)
    return result.returncode


if __name__ == '__main__':
    raise SystemExit(main())
