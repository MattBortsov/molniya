"""Local Molniya server: static files and the Jev API on one origin."""

from __future__ import annotations

import argparse
import os
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit


PROJECT_ROOT = Path(__file__).resolve().parent


def load_local_env(path: Path) -> None:
    """Load a small KEY=VALUE file without an external dependency."""
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("\"").strip("'")
        if key:
            os.environ.setdefault(key, value)


load_local_env(PROJECT_ROOT / ".env")

from api import blog as blog_store, leads as lead_store  # noqa: E402
from api.server import MolniyaApiHandler
from api.payments import config as payment_config, store as payment_store, reconcile as payment_worker
import threading  # noqa: E402


class DevHandler(MolniyaApiHandler, SimpleHTTPRequestHandler):
    """Serve project files while keeping secrets and source internals private."""

    def do_GET(self) -> None:  # noqa: N802
        request_path = urlsplit(self.path).path
        parts = PurePosixPath(request_path).parts

        if request_path.startswith("/api/payments/") or request_path == "/health" or request_path in {"/blog", "/blog/", "/sitemap.xml"} or request_path.startswith("/blog/"):
            MolniyaApiHandler.do_GET(self)
            return
        if request_path.startswith(("/api/", "/scripts/", "/nginx/", "/docs/")) or request_path.endswith(".py") or any(part.startswith(".") for part in parts):
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Не найдено"})
            return
        SimpleHTTPRequestHandler.do_GET(self)

    def translate_path(self, path: str) -> str:
        relative = super().translate_path(path)
        resolved = PROJECT_ROOT / Path(relative).relative_to(Path.cwd())
        if not resolved.exists() and resolved.with_suffix(".html").exists():
            return str(resolved.with_suffix(".html"))
        return str(resolved)


def run() -> None:
    parser = argparse.ArgumentParser(description="Run Molniya locally with the Jev API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    os.chdir(PROJECT_ROOT)
    blog_store.rebuild_public()
    os.environ.setdefault("MOLNIYA_PAY_DB_PATH", str(PROJECT_ROOT / ".payments-data/payments.sqlite3"))
    os.environ.setdefault("MOLNIYA_PAY_PUBLIC_ORIGIN", f"http://{args.host}:{args.port}")
    lead_store.init_db()
    threading.Thread(target=lead_store.run_email_worker, daemon=True).start()
    payment_store.initialize(payment_config.path())
    threading.Thread(target=payment_worker.run, daemon=True).start()
    server = ThreadingHTTPServer((args.host, args.port), DevHandler)
    print(f"Molniya is available at http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    run()
