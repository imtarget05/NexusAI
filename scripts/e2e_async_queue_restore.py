"""Restore a synthetic leased upload queue and reclaim it in a fresh process."""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import nexusai_jobs as jobs
from scripts.e2e_nexus_restore import backup, database_fingerprint, integrity


def main() -> int:
    with tempfile.TemporaryDirectory(prefix='nexusai-queue-restore-') as directory:
        source = Path(directory) / 'source.sqlite3'
        restored = Path(directory) / 'restored.sqlite3'
        tokens = {'synthetic-owner': ['synthetic-dataset'],
                  'synthetic-other': ['synthetic-dataset']}
        source_config = {'jobs': str(source), 'tenant_tokens': tokens, 'timeout': 30}
        document = b'Synthetic queue restore policy.'
        job_id, _, _ = jobs.enqueue(source_config, jobs.digest('synthetic-owner'),
                                    'synthetic-dataset', 'synthetic-key', 'policy.txt', document)
        original = jobs.claim(source_config, lease_seconds=1)
        if original is None or original['job_id'] != job_id:
            raise AssertionError('source_claim_missing')
        before = database_fingerprint(source)
        started = time.perf_counter()
        backup(source, restored)
        restored.chmod(0o600)
        snapshot_ms = round((time.perf_counter() - started) * 1000, 1)
        if (integrity(source) != 'ok' or integrity(restored) != 'ok' or
                database_fingerprint(restored) != before or
                database_fingerprint(source) != before):
            raise AssertionError('queue_backup_integrity_failed')

        restored_config = {**source_config, 'jobs': str(restored)}
        client = TestClient(jobs.create_app(restored_config))
        owner = client.get('/v1/documents/' + job_id,
                           headers={'Authorization': 'Bearer synthetic-owner'})
        other = client.get('/v1/documents/' + job_id,
                           headers={'Authorization': 'Bearer synthetic-other'})
        if owner.status_code != 200 or owner.json()['status'] != 'running' or other.status_code != 404:
            raise AssertionError('restored_tenant_scope_failed')

        time.sleep(max(0, original['available'] - time.time()) + 0.1)
        child = subprocess.run([sys.executable, '-c', '''
import json, sys
import nexusai_jobs as jobs
row = jobs.claim({'jobs': sys.argv[1], 'timeout': 30}, lease_seconds=10)
print(json.dumps({'job_id': row['job_id'], 'lease': row['lease']} if row else {}))
''', str(restored)], cwd=ROOT,
            capture_output=True, text=True, timeout=15, check=True)
        recovered = json.loads(child.stdout)
        if recovered.get('job_id') != job_id or recovered.get('lease') == original['lease']:
            raise AssertionError('fresh_worker_did_not_reclaim')
        with jobs.connect(restored_config) as db:
            stale = db.execute("UPDATE uploads SET status='ready' WHERE job_id=? AND lease=?",
                               (job_id, original['lease'])).rowcount
            row = db.execute('SELECT status,lease,content FROM uploads WHERE job_id=?',
                             (job_id,)).fetchone()
        if stale != 0 or tuple(row) != ('running', recovered['lease'], document):
            raise AssertionError('stale_lease_changed_restored_job')
        if database_fingerprint(source) != before:
            raise AssertionError('source_queue_changed')
        result = {'result': 'PASS', 'snapshot_ms': snapshot_ms,
                  'source_and_restore_integrity': 'ok', 'source_unchanged': True,
                  'tenant_denial': other.status_code, 'fresh_process_reclaimed': True,
                  'stale_lease_updates': stale, 'queued_bytes_restored': True,
                  'network_or_ragflow_calls': False}
    print(json.dumps(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
