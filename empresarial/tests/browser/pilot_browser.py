"""Ejecutar desde empresarial, con Playwright para Node y Chromium instalados."""
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import uvicorn


def run() -> None:
    root = Path(__file__).resolve().parents[2]
    sys.path.insert(0, str(root))
    with tempfile.TemporaryDirectory() as temp, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        os.environ.update(
            APP_ENV="development",
            PILOT_FEEDBACK="1",
            PILOT_EXCLUDED_TENANTS="",
            DATABASE_URL=f"sqlite:///{Path(temp).as_posix()}/pilot.db",
            RESEARCH_DATABASE_URL="",
        )
        from app.main import create_app

        app = create_app(testing=True)
        server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(0.05)
            else:
                raise RuntimeError("No inició el servidor temporal")
            subprocess.run(
                ["node", str(Path(__file__).with_suffix(".cjs")), str(port)], check=True, timeout=110
            )
        finally:
            server.should_exit = True
            thread.join(8)


if __name__ == "__main__":
    run()
