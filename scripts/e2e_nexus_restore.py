"""Back up an explicitly selected NexusAI SQLite DB and verify a restored copy."""
import argparse
import base64
import hashlib
import json
import sqlite3
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nexusai_gateway import _model_circuit_open, get_document_acl_filter, get_evaluation, get_model_usage


def backup(source: Path, destination: Path) -> None:
    with sqlite3.connect(source, timeout=15) as src, sqlite3.connect(destination) as dst:
        src.backup(dst)


def integrity(path: Path) -> str:
    with sqlite3.connect(path) as db:
        return db.execute('PRAGMA integrity_check').fetchone()[0]


def quote_identifier(identifier: str) -> str:
    """Quote a SQLite identifier read from a database schema."""
    return '"' + identifier.replace('"', '""') + '"'


def table_counts(path: Path) -> dict[str, int]:
    with sqlite3.connect(path) as db:
        tables = [row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        return {table: db.execute(f'SELECT count(*) FROM {quote_identifier(table)}').fetchone()[0]  # noqa: S608,RUF100 - schema-derived identifiers are escaped by quote_identifier
                for table in tables}


def database_fingerprint(path: Path) -> str:
    """Hash the logical SQLite schema and rows, including values, in stable order."""
    def encode(value):
        if isinstance(value, bytes):
            return {'blob_base64': base64.b64encode(value).decode('ascii')}
        return value

    with sqlite3.connect(path, timeout=15) as db:
        schema = db.execute(
            "SELECT type,name,tbl_name,sql FROM sqlite_master "
            "WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name,tbl_name"
        ).fetchall()
        payload = {'schema': schema, 'tables': []}
        tables = [row[0] for row in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        for table in tables:
            columns = [row[1] for row in db.execute(f'PRAGMA table_info({quote_identifier(table)})')]
            order = ','.join(quote_identifier(column) for column in columns)
            rows = db.execute(f'SELECT * FROM {quote_identifier(table)} ORDER BY {order}').fetchall()  # noqa: S608,RUF100 - schema-derived identifiers are escaped by quote_identifier
            payload['tables'].append({
                'name': table,
                'columns': columns,
                'rows': [[encode(value) for value in row] for row in rows],
            })
    serialized = json.dumps(payload, sort_keys=True, separators=(',', ':'), ensure_ascii=False)
    return hashlib.sha256(serialized.encode('utf-8')).hexdigest()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Back up an explicitly selected NexusAI SQLite database to an isolated restore copy.')
    parser.add_argument('--source-db', type=Path, required=True,
                        help='existing SQLite source database to read; no default database path is used')
    parser.add_argument('--populated-fixture', action='store_true',
                        help='verify the synthetic rows already present in a disposable fixture source')
    args = parser.parse_args(argv)
    source = args.source_db.expanduser().resolve()
    if not source.is_file():
        parser.error('--source-db must name an existing regular file; no database will be created')

    total_started = time.perf_counter()
    tenant_fixture_identity = 'restore-fixture-tenant-token'
    ungranted_fixture_identity = 'restore-fixture-ungranted-token'
    tenant_hash = hashlib.sha256(tenant_fixture_identity.encode()).hexdigest()
    evaluation_id = '00000000-0000-4000-8000-000000000099' if args.populated_fixture else str(uuid4())
    with tempfile.TemporaryDirectory(prefix='nexusai-restore-') as directory:
        backup_path = Path(directory) / 'backup.sqlite3'
        staged_path = Path(directory) / 'staged.sqlite3'
        restored_path = Path(directory) / 'restored.sqlite3'
        source_fingerprint_before = database_fingerprint(source)
        snapshot_started = time.perf_counter()
        backup(source, staged_path)
        principal = 'restore-acl-principal-token'
        principal_hash = hashlib.sha256(principal.encode()).hexdigest()
        if not args.populated_fixture:
            # For an intentionally selected existing DB, synthetic data is added
            # only to the isolated staged copy, never to the selected source.
            with sqlite3.connect(staged_path) as db:
                db.execute('INSERT INTO evaluations(id,tenant_hash,created_at,result_json) VALUES(?,?,?,?)',
                           (evaluation_id, tenant_hash, datetime.now(UTC).isoformat(),
                            json.dumps({'result': 'fixture', 'cases': 1})))
                db.execute('''INSERT INTO model_usage
                    (id,tenant_hash,created_at,model,prompt_tokens,completion_tokens,total_tokens,
                     estimated_cost_usd,pricing_status,pricing_version,pricing_source,
                     input_rate_usd_per_million,output_rate_usd_per_million)
                    VALUES('restore-fixture-usage',?,?, 'fixture-model',10,5,15,NULL,'unpriced',NULL,NULL,NULL,NULL)''',
                           (tenant_hash, datetime.now(UTC).isoformat()))
                db.execute("INSERT INTO acl_enforced_datasets(dataset_id,enabled_at) VALUES('restore-dataset','fixture')")
                db.execute("INSERT INTO document_acls VALUES('restore-document','restore-dataset',?,1,'fixture','restore-actor-hash')",
                           (json.dumps([principal_hash]),))
                db.execute("INSERT INTO document_acl_audit(document_id,dataset_id,revision,principal_hashes_json,actor_hash,changed_at) VALUES('restore-document','restore-dataset',1,?,'restore-actor-hash','fixture')",
                           (json.dumps([principal_hash]),))
                db.execute('''INSERT INTO model_circuit_breakers(model,failure_count,open_until_epoch,updated_at)
                              VALUES('restore-fixture-primary-model',3,?, 'fixture')''', (time.time() + 600,))
        snapshot_ms = round((time.perf_counter() - snapshot_started) * 1000, 1)
        restore_started = time.perf_counter()
        backup(staged_path, backup_path)
        backup(backup_path, restored_path)
        source_counts = table_counts(source)
        original_counts = table_counts(staged_path)
        restored_counts = table_counts(restored_path)
        staged_fingerprint = database_fingerprint(staged_path)
        restored_fingerprint = database_fingerprint(restored_path)
        source_matches_staged = source_fingerprint_before == staged_fingerprint
        restored_matches_staged = staged_fingerprint == restored_fingerprint
        restored_config = {'evaluation_db_path': str(restored_path)}
        evaluation = get_evaluation(evaluation_id, restored_config, tenant_fixture_identity)
        cross_tenant = get_evaluation(evaluation_id, restored_config, ungranted_fixture_identity)
        usage = get_model_usage(restored_config, tenant_fixture_identity)
        restored_acl = get_document_acl_filter(['restore-dataset'], principal, restored_config)
        denied_acl = get_document_acl_filter(['restore-dataset'], 'ungranted-principal-token', restored_config)
        open_model_breaker_restored = _model_circuit_open(restored_config, 'restore-fixture-primary-model')
        restore_verify_ms = round((time.perf_counter() - restore_started) * 1000, 1)
        source_fingerprint_after = database_fingerprint(source)
        source_unchanged = source_fingerprint_before == source_fingerprint_after
        source_snapshot_valid = not args.populated_fixture or source_matches_staged
        integrity_checks_passed = all(integrity(path) == 'ok' for path in (staged_path, backup_path, restored_path))
        passed = (integrity_checks_passed and source_snapshot_valid and restored_matches_staged
                  and original_counts == restored_counts and evaluation is not None and cross_tenant is None
                  and restored_counts.get('evaluations', 0) > 0
                  and len(usage['models']) == 1 and usage['models'][0]['total_tokens'] == 15
                  and restored_acl == {'restore-dataset': ['restore-document']}
                  and denied_acl == {'restore-dataset': []} and open_model_breaker_restored
                  and source_unchanged)
        result = {'result': 'PASS' if passed else 'FAIL', 'source_tables': source_counts,
                  'staged_tables': original_counts,
                  'restored_tables': restored_counts, 'tenant_evaluation_restored': evaluation is not None,
                  'synthetic_tenant_evaluation_restored': evaluation is not None and evaluation.get('result') == 'fixture',
                  'cross_tenant_hidden': cross_tenant is None,
                  'model_usage_models_restored': len(usage['models']),
                  'fixture_usage_tokens_restored': usage['models'][0]['total_tokens'] if usage['models'] else None,
                  'isolated_acl_fixture_restored': restored_acl == {'restore-dataset': ['restore-document']},
                  'ungranted_principal_denied_after_restore': denied_acl == {'restore-dataset': []},
                  'open_model_breaker_restored': open_model_breaker_restored,
                  'source_logically_unchanged': source_unchanged,
                  'source_matches_staged_snapshot': source_matches_staged,
                  'restored_snapshot_matches_staged': restored_matches_staged,
                  'sqlite_integrity_checks_passed': integrity_checks_passed,
                  'source_fingerprint_before': source_fingerprint_before,
                  'source_fingerprint_after': source_fingerprint_after,
                  'staged_fingerprint': staged_fingerprint,
                  'restored_fingerprint': restored_fingerprint,
                  'snapshot_ms': snapshot_ms, 'restore_and_verify_ms': restore_verify_ms,
                  'total_ms': round((time.perf_counter() - total_started) * 1000, 1)}
    print(json.dumps(result))
    return 0 if result['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
