"""Exercise the real clamd socket through the async upload API on synthetic bytes.

Run only when a disposable or approved local clamd is listening on loopback.
The queued upload remains in a temporary SQLite database; no worker or RAGFlow
connector is started.
"""

from __future__ import annotations

import os
import socket
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
import uvicorn

import nexusai_jobs as jobs


EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"


def main() -> None:
    host = os.environ.get("NEXUSAI_CLAMD_HOST", "127.0.0.1")
    if host not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError("live_clamd_probe_requires_loopback")
    port = int(os.environ.get("NEXUSAI_CLAMD_PORT", "13310"))
    with TemporaryDirectory(prefix="nexusai-clamd-upload-") as directory:
        path = Path(directory) / "jobs.sqlite3"
        config = {
            "jobs": str(path),
            "tenant_tokens": {"synthetic-token": ["synthetic-kb"]},
            "malware_scan_required": True,
            "clamd_host": host,
            "clamd_port": port,
            "timeout": 60,
        }
        headers = {"Authorization": "Bearer synthetic-token", "Idempotency-Key": "clean-1"}

        def upload(client: httpx.Client, content: bytes, key: str):
            return client.post("/v1/documents", headers={**headers, "Idempotency-Key": key},
                               data={"dataset_id": "synthetic-kb"},
                               files={"file": ("synthetic.txt", content, "text/plain")})

        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        server = uvicorn.Server(uvicorn.Config(jobs.create_app(config),
            host="127.0.0.1", port=listener.getsockname()[1], log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(0.05)
            assert server.started, "loopback upload API did not start"
            with httpx.Client(base_url=f"http://127.0.0.1:{listener.getsockname()[1]}",
                              timeout=35) as client:
                clean = upload(client, b"Synthetic policy: checked by local ClamAV.", "clean-1")
                assert clean.status_code == 202, (clean.status_code, clean.text)
                assert clean.json()["status"] == "queued"
                with jobs.connect(config) as db:
                    rows = db.execute("SELECT status,content FROM uploads").fetchall()
                assert len(rows) == 1 and tuple(rows[0]) == (
                    "queued", b"Synthetic policy: checked by local ClamAV.")

                infected = upload(client, EICAR, "infected-1")
                assert infected.status_code == 422, (infected.status_code, infected.text)
                assert infected.json()["detail"] == "malware_detected"
                with jobs.connect(config) as db:
                    assert db.execute("SELECT count(*) FROM uploads").fetchone()[0] == 1

                config["clamd_port"] = 1  # closed loopback port: scanner outage fails closed
                unavailable = upload(client, b"Synthetic outage probe.", "outage-1")
                assert unavailable.status_code == 503, (unavailable.status_code, unavailable.text)
                assert unavailable.json()["detail"] == "malware_scanner_unavailable"
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            listener.close()
            assert not thread.is_alive(), "loopback upload API did not stop"
        with jobs.connect(config) as db:
            assert db.execute("SELECT count(*) FROM uploads").fetchone()[0] == 1

    print("PASS loopback HTTP upload and live clamd: clean queued, EICAR/outage denied before persistence")


if __name__ == "__main__":
    main()
