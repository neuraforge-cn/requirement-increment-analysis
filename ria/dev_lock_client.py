"""Call the running console lock APIs. Used by local scripts; Agents should prefer MCP tools."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from ria.store import StoreError


def _request(base_url: str, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    url = base_url.rstrip("/") + path
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            body = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = {}
        message = str(parsed.get("message") or raw or "研发锁请求失败")
        raise StoreError(message, exc.code) from exc
    except urllib.error.URLError as exc:
        raise StoreError("研发锁服务不可达", 502) from exc
    if isinstance(body, dict) and "data" in body and "code" in body:
        if int(body.get("code") or 0) != 0:
            raise StoreError(str(body.get("message") or "研发锁请求失败"), int(body.get("code") or 422))
        data_body = body.get("data")
        return data_body if isinstance(data_body, dict) else {"ok": True, "data": data_body}
    return body if isinstance(body, dict) else {"ok": True, "data": body}


def remote_lock_snapshot(base_url: str) -> dict[str, Any]:
    return _request(base_url, "GET", "/api/dev-locks")


def remote_dev_status(base_url: str, project_key: str = "") -> dict[str, Any]:
    path = "/api/dev-status"
    if project_key:
        path += "?project_key=" + project_key
    return _request(base_url, "GET", path)


def remote_claim(base_url: str, project_key: str, holder: str, note: str = "") -> dict[str, Any]:
    return _request(
        base_url,
        "POST",
        "/api/dev-locks/claim",
        {"project_key": project_key, "holder": holder, "note": note},
    )


def remote_release(base_url: str, project_key: str, holder: str) -> dict[str, Any]:
    return _request(
        base_url,
        "POST",
        "/api/dev-locks/release",
        {"project_key": project_key, "holder": holder},
    )


def remote_require(base_url: str, project_key: str, holder: str) -> dict[str, Any]:
    return _request(
        base_url,
        "POST",
        "/api/dev-locks/require",
        {"project_key": project_key, "holder": holder},
    )
