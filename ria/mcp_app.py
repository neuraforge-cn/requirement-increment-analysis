"""Streamable HTTP MCP endpoint for live R&D status and project coding locks."""

from __future__ import annotations

import json
import uuid
from typing import Any, Callable

from fastapi import Request
from fastapi.responses import JSONResponse, Response

from ria.dev_lock import claim_project, lock_snapshot, release_project, renew_project, require_project_lock
from ria.dev_status import dev_status_snapshot
from ria.store import StoreError

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "requirement_increment_analysis_mcp", "version": "1.0.0"}

ToolHandler = Callable[[dict[str, Any]], dict[str, Any]]


def _schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        payload["required"] = required
    return payload


TOOLS: list[dict[str, Any]] = [
    {
        "name": "ria_get_dev_status",
        "description": "读取线上项目研发状态。可传入 project_key 只看一个项目；不传则返回全部项目的阶段、策略、归档和当前研发锁。自动研发已关闭，pendingCount 应为 0。不要用本工具改代码。",
        "inputSchema": _schema(
            {"project_key": {"type": "string", "description": "可选，项目 key，例如 logo-generator"}}
        ),
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "ria_list_dev_locks",
        "description": "列出线上当前仍有效的项目研发锁。过期锁不会返回。编码前仍须调用 web__requirement-increment-analysis__ria_require_dev_lock 核验当前 holder 持锁。",
        "inputSchema": _schema({}),
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "ria_claim_dev_lock",
        "description": "向线上服务领取指定项目的研发锁。仅已启动研发的项目可领取。同一 holder 再次领取视为续期。若锁已被其他 Agent 持有，返回错误，调用方必须停止编码。",
        "inputSchema": _schema(
            {
                "project_key": {"type": "string", "description": "已启动研发的项目 key"},
                "holder": {"type": "string", "description": "当前 Agent 持有者标识，同一任务期间保持不变"},
                "note": {"type": "string", "description": "可选，本次明确指定的摘要"},
            },
            ["project_key", "holder"],
        ),
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "ria_renew_dev_lock",
        "description": "为当前 holder 续期已领取的项目研发锁。未持锁或锁在其他 Agent 手里时失败。",
        "inputSchema": _schema(
            {
                "project_key": {"type": "string", "description": "项目 key"},
                "holder": {"type": "string", "description": "当前 Agent 持有者标识"},
                "note": {"type": "string", "description": "可选，续期说明"},
            },
            ["project_key", "holder"],
        ),
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "ria_require_dev_lock",
        "description": "确认指定项目的研发锁正由当前 holder 持有。编码前必须调用；失败时立即停止，不得改 projects/<key>/develop/。",
        "inputSchema": _schema(
            {
                "project_key": {"type": "string", "description": "项目 key"},
                "holder": {"type": "string", "description": "当前 Agent 持有者标识"},
            },
            ["project_key", "holder"],
        ),
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    },
    {
        "name": "ria_release_dev_lock",
        "description": "释放当前 holder 持有的项目研发锁。不能释放其他 Agent 的锁。编码完成或任务停止后调用。",
        "inputSchema": _schema(
            {
                "project_key": {"type": "string", "description": "项目 key"},
                "holder": {"type": "string", "description": "当前 Agent 持有者标识"},
            },
            ["project_key", "holder"],
        ),
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False},
    },
]


def _text_result(payload: dict[str, Any], is_error: bool = False) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps(payload, ensure_ascii=False)}],
        "structuredContent": payload,
        "isError": is_error,
    }


def _tool_get_dev_status(arguments: dict[str, Any]) -> dict[str, Any]:
    return dev_status_snapshot(str(arguments.get("project_key") or ""))


def _tool_list_dev_locks(_arguments: dict[str, Any]) -> dict[str, Any]:
    return lock_snapshot()


def _tool_claim_dev_lock(arguments: dict[str, Any]) -> dict[str, Any]:
    return claim_project(
        str(arguments.get("project_key") or ""),
        str(arguments.get("holder") or ""),
        str(arguments.get("note") or ""),
    )


def _tool_renew_dev_lock(arguments: dict[str, Any]) -> dict[str, Any]:
    return renew_project(
        str(arguments.get("project_key") or ""),
        str(arguments.get("holder") or ""),
        str(arguments.get("note") or ""),
    )


def _tool_require_dev_lock(arguments: dict[str, Any]) -> dict[str, Any]:
    lock = require_project_lock(str(arguments.get("project_key") or ""), str(arguments.get("holder") or ""))
    return {"ok": True, "lock": lock}


def _tool_release_dev_lock(arguments: dict[str, Any]) -> dict[str, Any]:
    return release_project(str(arguments.get("project_key") or ""), str(arguments.get("holder") or ""))


HANDLERS: dict[str, ToolHandler] = {
    "ria_get_dev_status": _tool_get_dev_status,
    "ria_list_dev_locks": _tool_list_dev_locks,
    "ria_claim_dev_lock": _tool_claim_dev_lock,
    "ria_renew_dev_lock": _tool_renew_dev_lock,
    "ria_require_dev_lock": _tool_require_dev_lock,
    "ria_release_dev_lock": _tool_release_dev_lock,
}


def _rpc_result(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "result": result}


def _rpc_error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def handle_rpc(payload: dict[str, Any]) -> dict[str, Any] | None:
    method = str(payload.get("method") or "")
    req_id = payload.get("id")
    params = payload.get("params") if isinstance(payload.get("params"), dict) else {}
    if method == "initialize":
        version = str(params.get("protocolVersion") or PROTOCOL_VERSION)
        return _rpc_result(
            req_id,
            {
                "protocolVersion": version or PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
            },
        )
    if method == "notifications/initialized" or method.startswith("notifications/"):
        return None
    if method == "ping":
        return _rpc_result(req_id, {})
    if method == "tools/list":
        return _rpc_result(req_id, {"tools": TOOLS})
    if method == "tools/call":
        name = str(params.get("name") or "")
        arguments = params.get("arguments") if isinstance(params.get("arguments"), dict) else {}
        handler = HANDLERS.get(name)
        if handler is None:
            return _rpc_result(req_id, _text_result({"ok": False, "message": f"未知工具：{name}"}, True))
        try:
            return _rpc_result(req_id, _text_result(handler(arguments)))
        except StoreError as exc:
            return _rpc_result(
                req_id,
                _text_result({"ok": False, "message": str(exc), "statusCode": exc.status_code}, True),
            )
        except Exception:
            return _rpc_result(req_id, _text_result({"ok": False, "message": "研发锁服务执行失败"}, True))
    if req_id is None:
        return None
    return _rpc_error(req_id, -32601, f"Method not found: {method}")


def _session_id(request: Request) -> str:
    existing = (request.headers.get("mcp-session-id") or "").strip()
    return existing or uuid.uuid4().hex


def _with_session(response: Response, session_id: str) -> Response:
    response.headers["Mcp-Session-Id"] = session_id
    return response


async def mcp_endpoint(request: Request) -> Response:
    session_id = _session_id(request)
    accept = (request.headers.get("accept") or "").lower()
    if request.method == "GET":
        if "text/event-stream" in accept and "application/json" not in accept:
            return _with_session(Response(status_code=405), session_id)
        return _with_session(
            JSONResponse({"ok": True, "transport": "streamable-http", "path": "/mcp"}, status_code=200),
            session_id,
        )
    try:
        payload = await request.json()
    except Exception:
        return _with_session(JSONResponse(_rpc_error(None, -32700, "Parse error"), status_code=400), session_id)
    if isinstance(payload, list):
        replies = [item for item in (handle_rpc(entry) for entry in payload if isinstance(entry, dict)) if item]
        return _with_session(JSONResponse(replies), session_id)
    if not isinstance(payload, dict):
        return _with_session(JSONResponse(_rpc_error(None, -32600, "Invalid Request"), status_code=400), session_id)
    reply = handle_rpc(payload)
    if reply is None:
        return _with_session(Response(status_code=202), session_id)
    return _with_session(JSONResponse(reply), session_id)
