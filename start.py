"""Publish entry: listen on PORT and rewrite root paths to /s/requirement-increment-analysis."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import uvicorn

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ria.publish import load_runtime_env

load_runtime_env()

PREFIX = (os.environ.get("APP_ROOT_PATH") or "/s/requirement-increment-analysis").rstrip("/")


def _rewrite_html(body: bytes, prefix: str) -> bytes:
    text = body.decode("utf-8")
    for attr in ("href", "action", "src"):
        text = text.replace(f'{attr}="/', f'{attr}="{prefix}/')
        text = text.replace(f"{attr}='/", f"{attr}='{prefix}/")
    doubled = prefix + prefix
    text = text.replace(doubled + "/", prefix + "/")
    text = text.replace(f'"{doubled}"', f'"{prefix}"')
    return text.encode("utf-8")


class PrefixMiddleware:
    def __init__(self, app, prefix: str):
        self.app = app
        self.prefix = prefix

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan" or scope["type"] != "http" or not self.prefix:
            await self.app(scope, receive, send)
            return

        scope = dict(scope)
        path = scope.get("path") or ""
        if path == self.prefix or path.startswith(self.prefix + "/"):
            scope["path"] = path[len(self.prefix) :] or "/"
            raw = scope.get("raw_path")
            if isinstance(raw, (bytes, bytearray)):
                prefix_b = self.prefix.encode()
                if raw == prefix_b or raw.startswith(prefix_b + b"/"):
                    scope["raw_path"] = raw[len(prefix_b) :] or b"/"

        start = None
        chunks = []
        html = False

        async def send_wrapper(message):
            nonlocal start, html
            if message["type"] == "http.response.start":
                headers = list(message.get("headers") or [])
                html = any(
                    key.lower() == b"content-type" and b"text/html" in value.lower()
                    for key, value in headers
                )
                rewritten = []
                for key, value in headers:
                    if key.lower() == b"location":
                        location = value.decode("latin1")
                        if location.startswith("/") and not (
                            location == self.prefix or location.startswith(self.prefix + "/")
                        ):
                            location = self.prefix + location
                            value = location.encode("latin1")
                    if html and key.lower() == b"content-length":
                        continue
                    rewritten.append((key, value))
                start = dict(message)
                start["headers"] = rewritten
                if not html:
                    await send(start)
                return

            if message["type"] == "http.response.body" and html:
                chunks.append(message.get("body", b""))
                if message.get("more_body"):
                    return
                body = _rewrite_html(b"".join(chunks), self.prefix)
                headers = [
                    (key, value)
                    for key, value in start["headers"]
                    if key.lower() != b"content-length"
                ]
                headers.append((b"content-length", str(len(body)).encode()))
                start["headers"] = headers
                await send(start)
                await send({"type": "http.response.body", "body": body})
                return

            await send(message)

        await self.app(scope, receive, send_wrapper)


def main() -> None:
    from ria.main import app

    port = int(os.environ.get("PORT") or "8000")
    uvicorn.run(PrefixMiddleware(app, PREFIX), host="0.0.0.0", port=port)


if __name__ == "__main__":
    main()
