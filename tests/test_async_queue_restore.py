"""Keep the leased-job restore drill on the hosted Python test path."""
import io
import json
import unittest
from contextlib import redirect_stdout

from scripts.e2e_async_queue_restore import main


class AsyncQueueRestoreTests(unittest.TestCase):
    def test_fresh_process_reclaims_restored_job_without_cross_tenant_access(self):
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(), 0)
        result = json.loads(output.getvalue())
        self.assertEqual(result['source_and_restore_integrity'], 'ok')
        self.assertTrue(result['source_unchanged'])
        self.assertEqual(result['tenant_denial'], 404)
        self.assertTrue(result['fresh_process_reclaimed'])
        self.assertEqual(result['stale_lease_updates'], 0)
        self.assertTrue(result['queued_bytes_restored'])


if __name__ == '__main__':
    unittest.main()
