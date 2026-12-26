"""Generic BS server. Python standard library only."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "index.html"


class Handler(BaseHTTPRequestHandler):
    def _json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlparse(self.path).path
        if path in {"/", "/index.html", "/develop", "/develop/", "/app", "/app/"}:
            data = APP.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if path.endswith("/health") or path.endswith("/api/health"):
            self._json({"code": 0, "message": "ok", "data": {"status": "ok"}})
            return
        self._json({"code": 404, "message": "页面不存在"}, 404)


if __name__ == "__main__":
    import os

    port = int(os.environ.get("PORT") or "8080")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
