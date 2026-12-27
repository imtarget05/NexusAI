"""Independent graph workers must not execute the same local checkpoint."""
import multiprocessing
import os
import tempfile
import unittest

from fastapi.testclient import TestClient

from nexusai_graph import advance, create_app, graph_worker_lock
from nexusai_jobs import connect


def _advance(config, run_id, results):
    results.put(advance(config, run_id))


def _crash_while_locked(config):
    with graph_worker_lock(config) as acquired:
        if not acquired:
            os._exit(74)
        os._exit(73)


class GraphWorkerLockTests(unittest.TestCase):
    def test_contention_and_process_death_release_the_worker_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            config = dict(jobs=directory+'/jobs.sqlite3',
                          evaluation_db_path=directory+'/acl.sqlite3',
                          tenant_tokens={'operator':['kb']}, chat_tokens={'operator'})
            api = TestClient(create_app(config))
            response = api.post('/v1/agent-runs',
                                headers={'Authorization':'Bearer operator','Idempotency-Key':'lock-test'},
                                json={'conversation_id':'demo','mode':'data',
                                      'question':'Count my uploads','kb_ids':['kb']})
            self.assertEqual(response.status_code, 202)
            run_id = response.json()['run_id']
            context = multiprocessing.get_context('spawn')
            results = context.Queue()
            with graph_worker_lock(config) as acquired:
                self.assertTrue(acquired)
                competing = context.Process(target=_advance,args=(config,run_id,results))
                competing.start()
                self.assertFalse(results.get(timeout=15))
                competing.join(timeout=10)
                self.assertEqual(competing.exitcode,0)
                with connect(config) as db:
                    self.assertEqual(db.execute('SELECT status FROM graph_runs WHERE id=?',
                                                (run_id,)).fetchone()[0],'QUEUED')
            crashed = context.Process(target=_crash_while_locked,args=(config,))
            crashed.start()
            crashed.join(timeout=10)
            self.assertEqual(crashed.exitcode,73)
            recovered = context.Process(target=_advance,args=(config,run_id,results))
            recovered.start()
            self.assertTrue(results.get(timeout=15))
            recovered.join(timeout=10)
            self.assertEqual(recovered.exitcode,0)
            with connect(config) as db:
                self.assertEqual(db.execute('SELECT status FROM graph_runs WHERE id=?',
                                            (run_id,)).fetchone()[0],'SUCCEEDED')
                self.assertEqual(db.execute('SELECT count(*) FROM graph_events WHERE run_id=? AND event="done"',
                                            (run_id,)).fetchone()[0],1)


if __name__ == '__main__':
    unittest.main()
