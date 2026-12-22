"""Query and callback prompt recommendations through model-site-monitor tools."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from ria.dev_lock_mcp import lock_mcp_token, require_monitor_url
from ria.store import StoreError

TOOL_PREFIX = "web__prompt-platform__"
_SESSION: dict[str, str] = {}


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
            raise StoreError("提示词 MCP 响应无法解析", 502) from exc
        return payload if isinstance(payload, dict) else {}
    for line in text.splitlines():
        if line.startswith("data:"):
            try:
                payload = json.loads(line[5:].strip())
            except json.JSONDecodeError as exc:
                raise StoreError("提示词 MCP 响应无法解析", 502) from exc
            return payload if isinstance(payload, dict) else {}
    raise StoreError("提示词 MCP 响应无法解析", 502)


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
        with urllib.request.urlopen(request, timeout=40) as response:
            body = response.read().decode("utf-8", "replace")
            next_session = response.headers.get("Mcp-Session-Id") or session
    except urllib.error.HTTPError as exc:
        raise StoreError("提示词 MCP 请求失败", exc.code if exc.code >= 400 else 502) from exc
    except urllib.error.URLError as exc:
        raise StoreError("提示词 MCP 不可达", 502) from exc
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
            "clientInfo": {"name": "ria-prompt-mcp", "version": "1.0.0"},
        },
    )
    if reply.get("error"):
        raise StoreError(str((reply.get("error") or {}).get("message") or "提示词 MCP 初始化失败"), 502)
    _rpc(url, token, "notifications/initialized", notify=True)


def _tool_payload(reply: dict[str, Any]) -> dict[str, Any]:
    if reply.get("error"):
        raise StoreError(str((reply.get("error") or {}).get("message") or "提示词 MCP 调用失败"), 502)
    result = reply.get("result") if isinstance(reply.get("result"), dict) else {}
    structured = result.get("structuredContent")
    payload = structured if isinstance(structured, dict) else {}
    if not payload:
        content = result.get("content") or []
        if content and isinstance(content[0], dict):
            text = str(content[0].get("text") or "").strip()
            try:
                loaded = json.loads(text or "{}")
            except json.JSONDecodeError:
                loaded = {"text": text} if text else {}
            if isinstance(loaded, dict):
                payload = loaded
    if result.get("isError") or payload.get("ok") is False:
        status = int(payload.get("statusCode") or 409)
        raise StoreError(str(payload.get("message") or payload.get("text") or "提示词 MCP 操作失败"), status)
    return payload


def call_prompt_tool(name: str, arguments: dict[str, Any] | None = None, url: str = "") -> dict[str, Any]:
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


def recommend_prompts(scene: str, domain: str = "", limit: int = 8, agent_name: str = "", url: str = "") -> dict[str, Any]:
    query = (scene or "").strip()
    if not query:
        raise StoreError("查询推荐提示词时必须传入原始需求", 422)
    arguments: dict[str, Any] = {"scene": query, "limit": int(limit or 8)}
    if (domain or "").strip():
        arguments["domain"] = domain.strip()
    if (agent_name or "").strip():
        arguments["agent_name"] = agent_name.strip()
    return call_prompt_tool("recommend_prompts", arguments, url)


def submit_recommendation_result(
    record_id: int,
    agent_name: str,
    integrated_result: str,
    prompt_id: int | None = None,
    url: str = "",
) -> dict[str, Any]:
    rid = int(record_id or 0)
    agent = (agent_name or "").strip()
    result = (integrated_result or "").strip()
    if rid <= 0 or not agent or not result:
        raise StoreError("回传推荐结果时必须传入 record_id、agent_name 和最终用到的提示词", 422)
    arguments: dict[str, Any] = {
        "record_id": rid,
        "agent_name": agent,
        "integrated_result": result,
    }
    if prompt_id:
        arguments["prompt_id"] = int(prompt_id)
    payload = call_prompt_tool("submit_recommendation_result", arguments, url)
    status = str(payload.get("status") or "")
    if status and status != "submitted":
        raise StoreError("推荐结果尚未回传成功", 502)
    return payload
