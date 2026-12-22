"""Verify tenant-scoped gateway state survives a real process restart."""
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def request(base: str, path: str, token: str, body: dict | None = None):
    headers = {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'}
    payload = json.dumps(body).encode() if body is not None else None
    try:
        with urlopen(Request(base + path, data=payload, headers=headers), timeout=3) as response:
            return response.status, json.loads(response.read())
    except HTTPError as error:
        return error.code, json.loads(error.read())


def wait_ready(base: str, process: subprocess.Popen) -> bool:
    deadline = time.monotonic() + 8
    while time.monotonic() < deadline and process.poll() is None:
        try:
            request(base, '/v1/usage', 'restart-tenant-a')
            return True
        except Exception:
            time.sleep(0.05)
    return False


def breaker_is_open_after_restart(database: Path, model: str, open_breaker: bool) -> bool:
    operation = ('_record_model_failure' if open_breaker else '_model_circuit_open')
    code = ("import json,sys; from nexusai_gateway import " + operation + " as op; "
            "cfg={'evaluation_db_path':sys.argv[1]}; model=sys.argv[2]; "
            "[op(cfg,model) for _ in range(3)] if sys.argv[3]=='open' else print(json.dumps(op(cfg,model)))")
    mode = 'open' if open_breaker else 'check'
    completed = subprocess.run([sys.executable, '-c', code, str(database), model, mode], cwd=ROOT,
                               capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        return False
    return True if open_breaker else completed.stdout.strip() == 'true'


def main() -> int:
    with socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
    database = Path(os.getenv('NEXUSAI_RESTART_DB', '.codex-local/restart-e2e.sqlite3')).resolve()
    database.parent.mkdir(parents=True, exist_ok=True)
    database.unlink(missing_ok=True)
    env = os.environ | {
        'NEXUSAI_BIND_HOST': '127.0.0.1',
        'NEXUSAI_PORT': str(port),
        'NEXUSAI_EVALUATION_DB': str(database),
        'NEXUSAI_TENANT_DATASETS': json.dumps({
            'restart-tenant-a': ['restart-dataset-a'], 'restart-tenant-b': ['restart-dataset-b']}),
        'NEXUSAI_REVIEWER_TOKENS': json.dumps({'restart-reviewer': ['restart-dataset-a']}),
        'NEXUSAI_RAGFLOW_TOKEN': 'restart-e2e-unused-token',
    }
    base = f'http://127.0.0.1:{port}'
    process = None
    result = {'result': 'FAIL'}
    try:
        process = subprocess.Popen([sys.executable, str(ROOT / 'nexusai_gateway.py')], cwd=ROOT,
                                   env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not wait_ready(base, process):
            raise RuntimeError('gateway_first_start_failed')
        breaker_model = 'restart-persistence-proof-model'
        if not breaker_is_open_after_restart(database, breaker_model, True):
            raise RuntimeError('breaker_state_seed_failed')
        create_status, created = request(base, '/v1/approvals', 'restart-tenant-a', {
            'operation': 'sandbox_refund', 'arguments': {
                'order_id': 'restart-proof-order', 'amount_minor': 3210, 'reason': 'restart persistence'}})
        approval_id = created.get('id', '')
        if create_status != 201 or not approval_id:
            raise RuntimeError('approval_create_failed')
        process.terminate()
        process.wait(timeout=5)
        process = subprocess.Popen([sys.executable, str(ROOT / 'nexusai_gateway.py')], cwd=ROOT,
                                   env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if not wait_ready(base, process):
            raise RuntimeError('gateway_restart_failed')
        owner_status, owner = request(base, f'/v1/approvals/{approval_id}', 'restart-tenant-a')
        other_status, _ = request(base, f'/v1/approvals/{approval_id}', 'restart-tenant-b')
        breaker_open = breaker_is_open_after_restart(database, breaker_model, False)
        result = {'result': 'PASS' if owner_status == 200 and owner.get('status') == 'pending' and
                  other_status == 404 and breaker_open else 'FAIL',
                  'create_status': create_status, 'owner_after_restart_status': owner_status,
                  'cross_tenant_after_restart_status': other_status,
                  'state': owner.get('status'), 'database_file_exists': database.is_file(),
                  'breaker_open_after_gateway_restart': breaker_open}
    except Exception as error:
        result = {'result': 'FAIL', 'error': str(error)}
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        database.unlink(missing_ok=True)
    print(json.dumps(result))
    return 0 if result['result'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
