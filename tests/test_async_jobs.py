import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient

import nexusai_jobs as jobs


class UploadScanBoundaryTests(unittest.TestCase):
    def test_scanner_rejects_before_queuing_document_bytes(self):
        with tempfile.TemporaryDirectory() as directory:
            cfg = {'jobs': directory + '/jobs.db', 'tenant_tokens': {'private-token': ['kb']},
                   'timeout': 30, 'malware_scan_required': True}
            client = TestClient(jobs.create_app(cfg))
            headers = {'Authorization': 'Bearer private-token', 'Idempotency-Key': 'upload-1'}

            def upload():
                return client.post('/v1/documents', headers=headers, data={'dataset_id': 'kb'},
                                   files={'file': ('policy.txt', b'Synthetic policy text.')})

            with patch.object(jobs.gateway, '_scan_document_with_clamd',
                              side_effect=jobs.gateway.MalwareDetectedError):
                infected = upload()
            self.assertEqual(infected.status_code, 422)
            self.assertEqual(infected.json()['detail'], 'malware_detected')
            self.assertFalse(Path(cfg['jobs']).exists())

            with patch.object(jobs.gateway, '_scan_document_with_clamd',
                              side_effect=jobs.gateway.MalwareScannerUnavailableError):
                unavailable = upload()
            self.assertEqual(unavailable.status_code, 503)
            self.assertEqual(unavailable.json()['detail'], 'malware_scanner_unavailable')
            self.assertFalse(Path(cfg['jobs']).exists())

            with patch.object(jobs.gateway, '_scan_document_with_clamd') as scanner:
                accepted = upload()
            self.assertEqual(accepted.status_code, 202)
            scanner.assert_called_once_with(b'Synthetic policy text.', cfg)
            with jobs.connect(cfg) as db:
                rows = db.execute('SELECT content,status FROM uploads').fetchall()
            self.assertEqual([tuple(row) for row in rows],
                             [(b'Synthetic policy text.', 'queued')])


class UploadDeadlineTests(unittest.TestCase):
    def test_worker_scanner_host_follows_explicit_configuration(self):
        with patch.dict('os.environ', {
            'NEXUSAI_TENANT_DATASETS': '{"private-token":["kb"]}',
            'NEXUSAI_RAGFLOW_TOKEN': 'synthetic-ragflow-token',
            'NEXUSAI_CLAMD_HOST': 'scanner.internal',
            'NEXUSAI_CLAMD_PORT': '3310',
        }, clear=True):
            cfg = jobs.settings()
        self.assertEqual(cfg['clamd_host'], 'scanner.internal')
        self.assertEqual(cfg['clamd_port'], 3310)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.cfg = {"jobs": tmp.name+"/jobs.db", "tenant_tokens":{"private-token":["kb"]}, "timeout":30}
        with patch.object(jobs.time,"time",return_value=100):
            self.job, _, _ = jobs.enqueue(self.cfg,jobs.digest("private-token"),"kb",
                                           "key","private.txt",b"private-content")

    def result(self):
        with jobs.connect(self.cfg) as db:
            return db.execute("""SELECT status,content,failure_code FROM uploads
                              JOIN upload_deadlines USING(job_id)""").fetchone()

    def test_expired_lease_does_not_extend_deadline(self):
        with patch.object(jobs.time,"time",return_value=110):
            self.assertEqual(jobs.claim(self.cfg)["expires"],130)
        with patch.object(jobs.time,"time",return_value=131), self.assertLogs("nexusai.jobs") as logs, \
                patch.object(jobs.gateway,"ingest_document") as upload:
            self.assertTrue(jobs.work(self.cfg))
            upload.assert_not_called()
            self.assertFalse(jobs.work(self.cfg))
        self.assertEqual(tuple(self.result()),("failed",None,"deadline_exceeded"))
        self.assertIn(self.job,logs.output[0])
        self.assertNotIn("private",logs.output[0])

    def test_late_ready_cannot_override_timeout(self):
        def fetch(*args):
            clock.return_value=140
            return {"status":"ready","chunk_count":1}
        with patch.object(jobs.time,"time",return_value=101) as clock, \
                patch.object(jobs.gateway,"ingest_document",return_value=(202,{"document_id":"upstream"})), \
                patch.object(jobs.gateway,"get_ingested_document",side_effect=fetch), \
                self.assertLogs("nexusai.jobs"):
            jobs.work(self.cfg)
        self.assertEqual(tuple(self.result()),("failed",None,"deadline_exceeded"))

    def test_queue_rejects_preexisting_world_readable_file(self):
        path = Path(self.cfg['jobs'])
        path.chmod(0o644)
        with self.assertRaisesRegex(PermissionError, 'job_queue_file_permissions'):
            with jobs.connect(self.cfg):
                pass

    def test_queue_rejects_symlink(self):
        source = Path(self.cfg['jobs'])
        link = source.with_name('linked-jobs.db')
        link.symlink_to(source)
        cfg = {**self.cfg, 'jobs': str(link)}
        with self.assertRaisesRegex(PermissionError, 'job_queue_file_permissions'):
            with jobs.connect(cfg):
                pass
