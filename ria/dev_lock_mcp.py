"""Claim and verify project coding locks through model-site-monitor tools."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from ria.publish import DEFAULT_MCP_URL, LOCAL_MCP_URL, mcp_token
from ria.store import StoreError

TOOL_PREFIX = "web__requirement-increment-analysis__"
MONITOR_URLS = {DEFAULT_MCP_URL.rstrip("/"), LOCAL_MCP_URL.rstrip("/")}
_SESSION: dict[str, str] = {}


def _cursor_mcp_token() -> str:
    path = Path.home() / ".cursor" / "mcp.json"
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    servers = payload.get("mcpServers") or payload.get("mcp") or {}
    server = servers.get("model-site-monitor") or servers.get("user-model-site-monitor") or {}
    headers = server.get("headers") or {}
    auth = str(headers.get("Authorization") or headers.get("authorization") or "").strip()
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return auth


def lock_mcp_url() -> str:
    return (os.environ.get("MCP_URL") or DEFAULT_MCP_URL).strip() or DEFAULT_MCP_URL


def _normalize_url(url: str) -> str:
    return (url or "").strip().rstrip("/")


def require_monitor_url(url: str = "") -> str:
    endpoint = _normalize_url(url or lock_mcp_url())
    if endpoint not in MONITOR_URLS:
        raise StoreError(
            "研发锁 MCP 必须调用 model-site-monitor 代理工具，地址为 "
            + DEFAULT_MCP_URL,
            422,
        )
    parsed = urlparse(endpoint)
    if (parsed.path or "").rstrip("/") != "/mcp":
        raise StoreError("研发锁 MCP 必须调用 model-site-monitor 的 /mcp 端点", 422)
    return endpoint


def lock_mcp_token() -> str:
    token = mcp_token() or _cursor_mcp_token()
    if token:
        return token
    raise StoreError(
        "领取研发锁需要 MCP 凭证。请配置 MCP_TOKEN，或调用 "
        "web__requirement-increment-analysis__ria_claim_dev_lock",
        401,
    )


def proxied_tool_name(name: str) -> str:
    raw = (name or "").strip()
    if raw.startswith(TOOL_PREFIX):
        return raw
    return TOOL_PREFIX + raw


def _parse_rpc(body: str) -> dict[str, Any]:
    text = (body or "").strip()
    if text.startswith("{") or text.startswith("["):
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise StoreError("研发锁 MCP 响应无法解析", 502) from exc
        return payload if isinstance(payload, dict) else {}
    for line in text.splitlines():
        if line.startswith("data:"):
            try:
                payload = json.loads(line[5:].strip())
            except json.JSONDecodeError as exc:
                raise StoreError("研发锁 MCP 响应无法解析", 502) from exc
            return payload if isinstance(payload, dict) else {}
    raise StoreError("研发锁 MCP 响应无法解析", 502)


def _rpc(url: str, token: str, method: str, params: dict[str, Any] | None = None, notify: bool = False) -> dict[str, Any]:
    payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
    if not notify:
        payload["id"] = 1
    if params is not None:
        payload["params"] = params
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "Authorization": "Bearer " + token,
    }
    session = _SESSION.get(url) or ""
    if session:
        headers["Mcp-Session-Id"] = session
    request = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            body = response.read().decode("utf-8", "replace")
            next_session = response.headers.get("Mcp-Session-Id") or session
    except urllib.error.HTTPError as exc:
        raise StoreError("研发锁 MCP 请求失败", exc.code if exc.code >= 400 else 502) from exc
    except urllib.error.URLError as exc:
        raise StoreError("研发锁 MCP 不可达", 502) from exc
    if next_session:
        _SESSION[url] = next_session
    if notify:
        return {}
    return _parse_rpc(body)


def _ensure_session(url: str, token: str) -> None:
    if _SESSION.get(url):
        return
    reply = _rpc(
        url,
        token,
        "initialize",
        {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "ria-dev-lock", "version": "1.0.0"},
        },
    )
    if reply.get("error"):
        raise StoreError(str((reply.get("error") or {}).get("message") or "研发锁 MCP 初始化失败"), 502)
    _rpc(url, token, "notifications/initialized", notify=True)


def _tool_payload(reply: dict[str, Any]) -> dict[str, Any]:
    if reply.get("error"):
        raise StoreError(str((reply.get("error") or {}).get("message") or "研发锁 MCP 调用失败"), 502)
    result = reply.get("result") if isinstance(reply.get("result"), dict) else {}
    structured = result.get("structuredContent")
    payload = structured if isinstance(structured, dict) else {}
    if not payload:
        content = result.get("content") or []
        if content and isinstance(content[0], dict):
            try:
                loaded = json.loads(str(content[0].get("text") or "{}"))
            except json.JSONDecodeError:
                loaded = {}
            if isinstance(loaded, dict):
                payload = loaded
    if result.get("isError") or payload.get("ok") is False:
        status = int(payload.get("statusCode") or 409)
        raise StoreError(str(payload.get("message") or "研发锁操作失败"), status)
    return payload


def call_lock_tool(name: str, arguments: dict[str, Any] | None = None, url: str = "") -> dict[str, Any]:
    endpoint = require_monitor_url(url)
    token = lock_mcp_token()
    _ensure_session(endpoint, token)
    reply = _rpc(
        endpoint,
        token,
        "tools/call",
        {"name": proxied_tool_name(name), "arguments": arguments or {}},
    )
    return _tool_payload(reply)


def mcp_dev_status(project_key: str = "", url: str = "") -> dict[str, Any]:
    arguments = {"project_key": project_key} if project_key else {}
    return call_lock_tool("ria_get_dev_status", arguments, url)


def mcp_lock_snapshot(url: str = "") -> dict[str, Any]:
    return call_lock_tool("ria_list_dev_locks", {}, url)


def mcp_claim(project_key: str, holder: str, note: str = "", url: str = "") -> dict[str, Any]:
    return call_lock_tool(
        "ria_claim_dev_lock",
        {"project_key": project_key, "holder": holder, "note": note},
        url,
    )


def mcp_renew(project_key: str, holder: str, note: str = "", url: str = "") -> dict[str, Any]:
    return call_lock_tool(
        "ria_renew_dev_lock",
        {"project_key": project_key, "holder": holder, "note": note},
        url,
    )


def mcp_require(project_key: str, holder: str, url: str = "") -> dict[str, Any]:
    return call_lock_tool(
        "ria_require_dev_lock",
        {"project_key": project_key, "holder": holder},
        url,
    )


def mcp_release(project_key: str, holder: str, url: str = "") -> dict[str, Any]:
    return call_lock_tool(
        "ria_release_dev_lock",
        {"project_key": project_key, "holder": holder},
        url,
    )
