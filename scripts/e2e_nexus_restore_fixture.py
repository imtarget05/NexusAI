"""Run the restore rehearsal against a synthetic SQLite source in temp storage."""
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from nexusai_gateway import _evaluation_database


def seed_synthetic_source(source: Path) -> None:
    tenant_identity = 'restore-fixture-tenant-token'
    principal = 'restore-acl-principal-token'
    tenant_hash = hashlib.sha256(tenant_identity.encode()).hexdigest()
    principal_hash = hashlib.sha256(principal.encode()).hexdigest()
    with sqlite3.connect(source) as db:
        db.execute('INSERT INTO evaluations(id,tenant_hash,created_at,result_json) VALUES(?,?,?,?)',
                   ('00000000-0000-4000-8000-000000000099', tenant_hash, 'fixture',
                    json.dumps({'result': 'fixture', 'cases': 1})))
        db.execute('''INSERT INTO model_usage
            (id,tenant_hash,created_at,model,prompt_tokens,completion_tokens,total_tokens,
             estimated_cost_usd,pricing_status,pricing_version,pricing_source,
             input_rate_usd_per_million,output_rate_usd_per_million)
            VALUES('restore-fixture-usage',?,?, 'fixture-model',10,5,15,NULL,'unpriced',NULL,NULL,NULL,NULL)''',
                   (tenant_hash, 'fixture'))
        db.execute("INSERT INTO acl_enforced_datasets(dataset_id,enabled_at) VALUES('restore-dataset','fixture')")
        db.execute("INSERT INTO document_acls VALUES('restore-document','restore-dataset',?,1,'fixture','restore-actor-hash')",
                   (json.dumps([principal_hash]),))
        db.execute("INSERT INTO document_acl_audit(document_id,dataset_id,revision,principal_hashes_json,actor_hash,changed_at) VALUES('restore-document','restore-dataset',1,?,'restore-actor-hash','fixture')",
                   (json.dumps([principal_hash]),))
        db.execute('''INSERT INTO model_circuit_breakers(model,failure_count,open_until_epoch,updated_at)
                      VALUES('restore-fixture-primary-model',3,?, 'fixture')''', (time.time() + 600,))


def main() -> int:
    source = None
    with tempfile.TemporaryDirectory(prefix='nexusai-restore-source-') as directory:
        source = Path(directory) / 'gateway-fixture.sqlite3'
        with _evaluation_database({'evaluation_db_path': str(source)}):
            pass
        seed_synthetic_source(source)
        env = {'PATH': os.environ.get('PATH', ''), 'PYTHONNOUSERSITE': '1', 'PYTHONIOENCODING': 'utf-8'}
        completed = subprocess.run(
            [sys.executable, str(ROOT / 'scripts' / 'e2e_nexus_restore.py'), '--source-db', str(source),
             '--populated-fixture'],
            cwd=ROOT, env=env, text=True, capture_output=True, check=False)
        if completed.returncode != 0:
            if completed.stdout:
                print(completed.stdout, end='')
            if completed.stderr:
                print(completed.stderr, file=sys.stderr, end='')
            return completed.returncode or 1
        try:
            restore_result = json.loads(completed.stdout)
        except json.JSONDecodeError:
            print('restore rehearsal emitted invalid JSON', file=sys.stderr)
            return 1
    temporary_source_removed = source is not None and not source.exists()
    passed = restore_result.get('result') == 'PASS' and restore_result.get('source_logically_unchanged') is True
    output = {
        'observed_at_utc': datetime.now(UTC).isoformat(timespec='seconds').replace('+00:00', 'Z'),
        'result': 'PASS' if passed and temporary_source_removed else 'FAIL',
        'source_mode': 'synthetic temporary SQLite schema',
        'network_model_or_shared_service_calls': False,
        'temporary_source_removed': temporary_source_removed,
        'restore_rehearsal': restore_result,
    }
    print(json.dumps(output, ensure_ascii=False))
    return 0 if output['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
