"""Logo generator BS server. Python standard library only."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "index.html"
HISTORY = ROOT / "data" / "logo_history.json"


def load_history():
    if not HISTORY.is_file():
        return {"records": []}
    return json.loads(HISTORY.read_text(encoding="utf-8"))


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
        if path.endswith("/api/logo/history"):
            self._json({"code": 0, "message": "ok", "data": load_history()})
            return
        self._json({"code": 404, "message": "页面不存在"}, 404)

    def do_POST(self):
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(raw.decode("utf-8") or "{}")
        except json.JSONDecodeError:
            self._json({"code": 422, "message": "请求参数不正确"}, 422)
            return
        if not path.endswith("/api/logo/generate"):
            self._json({"code": 404, "message": "页面不存在"}, 404)
            return
        brand = str(payload.get("brand") or "").strip()
        if not brand:
            self._json({"code": 422, "message": "请输入品牌名称"}, 422)
            return
        item = {
            "seed": abs(hash(brand)) % 100000,
            "style": "letter",
            "styleLabel": "字母标",
            "name": brand,
            "svg": f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 200"><rect width="200" height="200" rx="32" fill="#1e3a8a"/><text x="100" y="112" text-anchor="middle" font-size="72" fill="#fff">{brand[0]}</text></svg>',
        }
        history = load_history()
        history.setdefault("records", []).insert(0, {"brand": brand, "count": 1})
        HISTORY.parent.mkdir(parents=True, exist_ok=True)
        HISTORY.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        self._json({"code": 0, "message": "ok", "data": {"brand": brand, "items": [item] * 6, "history": history["records"]}})


if __name__ == "__main__":
    import os

    port = int(os.environ.get("PORT") or "8080")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
