"""Exercise the upload lease across independent local processes."""
import multiprocessing
import tempfile
import unittest

import nexusai_jobs as jobs


def _claim_after_start(config, start, results):
    start.wait(5)
    row = jobs.claim(config, lease_seconds=30)
    results.put((row["job_id"], row["lease"]) if row else None)


class UploadProcessLeaseTests(unittest.TestCase):
    def test_two_processes_claim_once_and_stale_lease_cannot_commit(self):
        with tempfile.TemporaryDirectory() as directory:
            config = {"jobs": directory + "/jobs.sqlite3", "timeout": 120}
            job_id, _, _ = jobs.enqueue(
                config, jobs.digest("synthetic-operator"), "synthetic-dataset",
                "synthetic-key", "policy.txt", b"Synthetic policy data")
            context = multiprocessing.get_context("spawn")
            start = context.Event()
            results = context.Queue()
            processes = [context.Process(
                target=_claim_after_start, args=(config, start, results)) for _ in range(2)]
            for process in processes:
                process.start()
            start.set()
            try:
                first = [results.get(timeout=10) for _ in processes]
            finally:
                for process in processes:
                    process.join(timeout=10)
                    if process.is_alive():
                        process.terminate()
                        process.join(timeout=5)
            self.assertTrue(all(process.exitcode == 0 for process in processes))
            winners = [row for row in first if row is not None]
            self.assertEqual(len(winners), 1)
            self.assertEqual(winners[0][0], job_id)

            # Simulate lease expiry without waiting; a fresh process must reclaim it.
            with jobs.connect(config) as db:
                db.execute("UPDATE uploads SET available=0 WHERE job_id=?", (job_id,))
            restart = context.Process(target=_claim_after_start, args=(config, start, results))
            restart.start()
            recovered = results.get(timeout=10)
            restart.join(timeout=10)
            if restart.is_alive():
                restart.terminate()
                restart.join(timeout=5)
            self.assertEqual(restart.exitcode, 0)
            self.assertEqual(recovered[0], job_id)
            self.assertNotEqual(recovered[1], winners[0][1])

            with jobs.connect(config) as db:
                stale = db.execute(
                    "UPDATE uploads SET status='ready' WHERE job_id=? AND lease=?",
                    (job_id, winners[0][1])).rowcount
                current = db.execute(
                    "SELECT status, lease FROM uploads WHERE job_id=?", (job_id,)).fetchone()
            self.assertEqual(stale, 0)
            self.assertEqual(tuple(current), ("running", recovered[1]))


if __name__ == "__main__":
    unittest.main()
