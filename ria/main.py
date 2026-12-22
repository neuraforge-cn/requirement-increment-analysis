"""FastAPI application for the requirement increment console."""

from __future__ import annotations

import threading
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from ria.apps import dockb, logo
from ria.dev_lock import claim_project, lock_snapshot, release_project, renew_project, require_project_lock
from ria.dev_poll import poll_snapshot
from ria.dev_status import dev_status_snapshot
from ria.mcp_app import mcp_endpoint
from ria.develop import (
    close_version,
    read_app_html,
    read_release_html,
    require_developing,
    save_dev_strategy,
    save_tech_selection,
    start_development,
    tech_catalog,
)
from ria.publish import publish_after_close_version, publish_after_start_dev, publish_ready, publish_workspace
from ria.service import bootstrap, register_increment, write_manual_document
from ria.store import ROOT, StoreError, prototype_file, read_json

INDEX_FILE = ROOT / "index.html"

app = FastAPI(title="requirement-increment-analysis", docs_url=None, redoc_url=None)


def _error(message: str = "请求参数不正确", status_code: int = 422) -> JSONResponse:
    return JSONResponse({"code": status_code, "message": message}, status_code=status_code)


def _ok(data: Any) -> JSONResponse:
    return JSONResponse({"code": 0, "message": "ok", "data": data})


def _from_store(exc: StoreError) -> JSONResponse:
    return _error(str(exc), getattr(exc, "status_code", 422))


async def _json_body(request: Request) -> dict[str, Any] | JSONResponse:
    try:
        body = await request.json()
    except Exception:
        return _error()
    return body if isinstance(body, dict) else _error()


@app.get("/health")
def health() -> dict[str, Any]:
    snapshot = poll_snapshot()
    return {
        "status": "ok",
        "publishReady": publish_ready(),
        "devRounds": {
            "executor": "agent",
            "pendingCount": len(snapshot.get("pending") or []),
            "autoDisabled": True,
        },
    }


@app.get("/api/dev-poll")
def api_dev_poll() -> dict[str, Any]:
    return poll_snapshot()


@app.get("/api/dev-status")
def api_dev_status(project_key: str = "") -> Any:
    try:
        return dev_status_snapshot(project_key)
    except StoreError as exc:
        return _from_store(exc)


@app.get("/api/dev-locks")
def api_dev_locks() -> dict[str, Any]:
    return lock_snapshot()


@app.post("/api/dev-locks/claim")
async def api_claim_dev_lock(request: Request) -> JSONResponse:
    body = await _json_body(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        return _ok(
            claim_project(
                str(body.get("project_key") or body.get("projectKey") or ""),
                str(body.get("holder") or ""),
                str(body.get("note") or ""),
            )
        )
    except StoreError as exc:
        return _from_store(exc)


@app.post("/api/dev-locks/renew")
async def api_renew_dev_lock(request: Request) -> JSONResponse:
    body = await _json_body(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        return _ok(
            renew_project(
                str(body.get("project_key") or body.get("projectKey") or ""),
                str(body.get("holder") or ""),
                str(body.get("note") or ""),
            )
        )
    except StoreError as exc:
        return _from_store(exc)


@app.post("/api/dev-locks/require")
async def api_require_dev_lock(request: Request) -> JSONResponse:
    body = await _json_body(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        lock = require_project_lock(
            str(body.get("project_key") or body.get("projectKey") or ""),
            str(body.get("holder") or ""),
        )
        return _ok({"ok": True, "lock": lock})
    except StoreError as exc:
        return _from_store(exc)


@app.post("/api/dev-locks/release")
async def api_release_dev_lock(request: Request) -> JSONResponse:
    body = await _json_body(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        return _ok(
            release_project(
                str(body.get("project_key") or body.get("projectKey") or ""),
                str(body.get("holder") or ""),
            )
        )
    except StoreError as exc:
        return _from_store(exc)


@app.api_route("/mcp", methods=["GET", "POST"])
@app.api_route("/mcp/", methods=["GET", "POST"])
async def api_mcp(request: Request):
    return await mcp_endpoint(request)


@app.get("/api/bootstrap")
def api_bootstrap():
    try:
        return bootstrap()
    except StoreError as exc:
        return _from_store(exc)


@app.get("/api/tech-catalog")
def api_tech_catalog():
    try:
        return tech_catalog()
    except StoreError as exc:
        return _from_store(exc)


@app.post("/api/increments")
async def api_register_increment(request: Request) -> JSONResponse:
    body = await _json_body(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        return _ok(register_increment(body))
    except StoreError as exc:
        return _from_store(exc)


@app.post("/api/projects/{project_key}/tech-selection")
async def api_tech_selection(project_key: str, request: Request) -> JSONResponse:
    body = await _json_body(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        return _ok(save_tech_selection(project_key, body))
    except StoreError as exc:
        return _from_store(exc)


def _publish_in_background(note: str, project_key: str = "") -> None:
    if project_key:
        publish_after_start_dev(project_key)
        return
    try:
        publish_workspace(note)
    except StoreError:
        return


def _publish_close_version(project_key: str, version: str) -> None:
    publish_after_close_version(project_key, version)


def _attach_publish(result: dict[str, Any], note: str, project_key: str) -> dict[str, Any]:
    if publish_ready():
        threading.Thread(
            target=_publish_in_background,
            args=(note, project_key),
            daemon=True,
        ).start()
        result["publish"] = {"ok": False, "pending": True, "message": "正在发版"}
    else:
        result["publish"] = {"ok": False, "message": "未配置发版凭证"}
    return result


def _release_query(request: Request) -> str:
    return str(request.query_params.get("release") or "").strip()


def _refuse_archived_write(request: Request) -> None:
    if _release_query(request):
        raise StoreError("归档版本研发代码不允许变更", 409)


@app.post("/api/projects/{project_key}/start-dev")
async def api_start_dev(project_key: str, request: Request) -> JSONResponse:
    body = await _json_body(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        result = start_development(project_key, body)
        return _ok(_attach_publish(result, f"{project_key} 启动研发后发版", project_key))
    except StoreError as exc:
        return _from_store(exc)
    except Exception:
        return _error("启动研发失败", 500)


@app.post("/api/projects/{project_key}/dev-strategy")
async def api_dev_strategy(project_key: str, request: Request) -> JSONResponse:
    body = await _json_body(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        result = save_dev_strategy(project_key, body)
        return _ok(_attach_publish(result, f"{project_key} 修改研发策略后发版", project_key))
    except StoreError as exc:
        return _from_store(exc)
    except Exception:
        return _error("研发策略保存失败", 500)


@app.post("/api/projects/{project_key}/close-version")
def api_close_version(project_key: str) -> JSONResponse:
    try:
        result = close_version(project_key)
        version = str((result.get("release") or {}).get("version") or "")
        if publish_ready():
            threading.Thread(
                target=_publish_close_version,
                args=(project_key, version),
                daemon=True,
            ).start()
            result["publish"] = {"ok": False, "pending": True, "message": "正在发版"}
        else:
            result["publish"] = {"ok": False, "message": "未配置发版凭证"}
        return _ok(result)
    except StoreError as exc:
        return _from_store(exc)
    except Exception:
        return _error("版本结项失败", 500)


@app.post("/api/publish")
def api_publish() -> JSONResponse:
    try:
        if not publish_ready():
            raise StoreError("未配置发版凭证", 503)
        threading.Thread(
            target=_publish_in_background,
            args=("手动触发发版",),
            daemon=True,
        ).start()
        return _ok({"ok": False, "pending": True, "message": "正在发版"})
    except StoreError as exc:
        return _from_store(exc)
    except Exception:
        return _error("发版失败", 502)


@app.get("/data/{name}")
def api_read_data(name: str) -> Any:
    try:
        return read_json(f"data/{name}")
    except StoreError as exc:
        return _from_store(exc)


@app.post("/mcp/json")
async def api_write_json(request: Request) -> JSONResponse:
    body = await _json_body(request)
    if isinstance(body, JSONResponse):
        return body
    project_name = body.get("project_name")
    path = body.get("path")
    content = body.get("content")
    if project_name != "requirement-increment-analysis" or not path or content is None:
        return _error()
    try:
        data = write_manual_document(str(path), content)
    except StoreError as exc:
        return _from_store(exc)
    return JSONResponse(
        {
            "code": 0,
            "message": "ok",
            "data": {
                "project_name": project_name,
                "path": data["path"],
                "created": data["created"],
                "content": data["content"],
            },
        }
    )


@app.get("/")
@app.get("/index.html")
def index() -> FileResponse:
    return FileResponse(INDEX_FILE)


@app.get("/projects/{project_key}")
@app.get("/projects/{project_key}/")
@app.get("/projects/{project_key}/index.html")
def prototype_legacy(project_key: str):
    try:
        prototype_file(project_key)
        return RedirectResponse(url=f"/projects/{project_key}/prototype/", status_code=302)
    except StoreError as exc:
        return _from_store(exc)


@app.get("/projects/{project_key}/prototype")
@app.get("/projects/{project_key}/prototype/")
@app.get("/projects/{project_key}/prototype/index.html")
def prototype(project_key: str):
    try:
        return FileResponse(prototype_file(project_key))
    except StoreError as exc:
        return _from_store(exc)


@app.get("/projects/{project_key}/app")
@app.get("/projects/{project_key}/app/")
@app.get("/projects/{project_key}/app/index.html")
def developed_app_legacy(project_key: str):
    try:
        read_app_html(project_key)
        return RedirectResponse(url=f"/projects/{project_key}/develop/", status_code=302)
    except StoreError as exc:
        return _from_store(exc)


@app.get("/projects/{project_key}/develop")
@app.get("/projects/{project_key}/develop/")
@app.get("/projects/{project_key}/develop/index.html")
def developed_app(project_key: str):
    try:
        return HTMLResponse(read_app_html(project_key))
    except StoreError as exc:
        return _from_store(exc)


@app.get("/projects/{project_key}/releases/{version}")
@app.get("/projects/{project_key}/releases/{version}/")
@app.get("/projects/{project_key}/releases/{version}/index.html")
def archived_app(project_key: str, version: str):
    try:
        return HTMLResponse(read_release_html(project_key, version))
    except StoreError as exc:
        return _from_store(exc)


def _persist_enabled(project_key: str) -> bool:
    project = require_developing(project_key)
    selection = project.get("techSelection") if isinstance(project.get("techSelection"), dict) else {}
    return str(selection.get("architecture") or "") == "bs"


@app.post("/projects/logo-generator/api/logo/generate")
async def api_logo_generate(request: Request) -> JSONResponse:
    body = await _json_body(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        _refuse_archived_write(request)
        persist = _persist_enabled("logo-generator")
        result = logo.generate_logos(body)
        history = logo.save_history(result, persist)
        result["history"] = history.get("records") or []
        return _ok(result)
    except StoreError as exc:
        return _from_store(exc)


@app.get("/projects/logo-generator/api/logo/history")
def api_logo_history(request: Request) -> JSONResponse:
    try:
        persist = _persist_enabled("logo-generator")
        release = _release_query(request)
        if release:
            return _ok(logo.load_history(release))
        return _ok(logo.load_history() if persist else {"records": []})
    except StoreError as exc:
        return _from_store(exc)


@app.get("/projects/doc-kb-manager/api/dockb/workspace")
def api_dockb_workspace(request: Request) -> JSONResponse:
    try:
        persist = _persist_enabled("doc-kb-manager")
        release = _release_query(request)
        if release:
            return _ok(dockb.load_workspace(False, release))
        return _ok(dockb.load_workspace(persist))
    except StoreError as exc:
        return _from_store(exc)


@app.post("/projects/doc-kb-manager/api/dockb/scan")
def api_dockb_scan(request: Request) -> JSONResponse:
    try:
        _refuse_archived_write(request)
        persist = _persist_enabled("doc-kb-manager")
        workspace = dockb.load_workspace(persist)
        dockb.scan_all(workspace, record=True)
        return _ok(dockb.save_workspace(workspace, persist))
    except StoreError as exc:
        return _from_store(exc)


@app.post("/projects/doc-kb-manager/api/dockb/adopt")
async def api_dockb_adopt(request: Request) -> JSONResponse:
    body = await _json_body(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        _refuse_archived_write(request)
        persist = _persist_enabled("doc-kb-manager")
        workspace = dockb.load_workspace(persist)
        doc_id = str(body.get("docId") or "")
        title = str(body.get("title") or "")
        target = next((item for item in workspace.get("docs") or [] if item.get("id") == doc_id), None)
        if not target:
            raise StoreError("文档不存在", 404)
        suggestion = next((item for item in target.get("suggestions") or [] if item.get("title") == title), None)
        if not suggestion:
            raise StoreError("建议不存在", 404)
        dockb.apply_patch(target, suggestion)
        dockb.scan_doc(workspace, target)
        dockb.log_history(workspace, "采纳", f"{target.get('title')}：{title}")
        return _ok(dockb.save_workspace(workspace, persist))
    except StoreError as exc:
        return _from_store(exc)


@app.post("/projects/doc-kb-manager/api/dockb/docs")
async def api_dockb_add_doc(request: Request) -> JSONResponse:
    body = await _json_body(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        _refuse_archived_write(request)
        persist = _persist_enabled("doc-kb-manager")
        title = str(body.get("title") or "").strip()
        doc_type = str(body.get("type") or "").strip()
        if not title:
            raise StoreError("请输入文档名称")
        if not doc_type:
            raise StoreError("请选择类型")
        workspace = dockb.load_workspace(persist)
        workspace.setdefault("docs", []).append(
            {
                "id": dockb.next_id("DOC", workspace.get("docs") or []),
                "type": doc_type,
                "title": title,
                "owner": str(body.get("owner") or "研发效能组"),
                "desc": str(body.get("desc") or "").strip(),
                "updatedAt": dockb.TODAY,
                "kb": body.get("kb") if isinstance(body.get("kb"), list) else [],
                "sections": [],
                "body": str(body.get("body") or "").strip(),
            }
        )
        dockb.scan_all(workspace, record=False)
        dockb.log_history(workspace, "新增文档", title)
        return _ok(dockb.save_workspace(workspace, persist))
    except StoreError as exc:
        return _from_store(exc)


@app.post("/projects/doc-kb-manager/api/dockb/kb")
async def api_dockb_add_kb(request: Request) -> JSONResponse:
    body = await _json_body(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        _refuse_archived_write(request)
        persist = _persist_enabled("doc-kb-manager")
        title = str(body.get("title") or "").strip()
        if not title:
            raise StoreError("请输入知识标题")
        workspace = dockb.load_workspace(persist)
        workspace.setdefault("kb", []).append(
            {
                "id": dockb.next_id("KB", workspace.get("kb") or []),
                "cat": str(body.get("cat") or "").strip() or "协同规范",
                "title": title,
                "points": str(body.get("points") or "").strip(),
                "requiredSections": [],
                "requiredTerms": [],
                "forbiddenTerms": [],
                "canonical": {},
                "appliesToTypes": [],
            }
        )
        dockb.scan_all(workspace, record=False)
        dockb.log_history(workspace, "新增知识", title)
        return _ok(dockb.save_workspace(workspace, persist))
    except StoreError as exc:
        return _from_store(exc)


@app.post("/projects/doc-kb-manager/api/dockb/kb/update")
async def api_dockb_update_kb(request: Request) -> JSONResponse:
    body = await _json_body(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        _refuse_archived_write(request)
        persist = _persist_enabled("doc-kb-manager")
        workspace = dockb.load_workspace(persist)
        dockb.update_kb(workspace, body)
        return _ok(dockb.save_workspace(workspace, persist))
    except StoreError as exc:
        return _from_store(exc)


@app.post("/projects/doc-kb-manager/api/dockb/kb/delete")
async def api_dockb_delete_kb(request: Request) -> JSONResponse:
    body = await _json_body(request)
    if isinstance(body, JSONResponse):
        return body
    try:
        _refuse_archived_write(request)
        persist = _persist_enabled("doc-kb-manager")
        workspace = dockb.load_workspace(persist)
        dockb.delete_kb(workspace, str(body.get("id") or "").strip())
        return _ok(dockb.save_workspace(workspace, persist))
    except StoreError as exc:
        return _from_store(exc)


app.mount("/projects", StaticFiles(directory=str(ROOT / "projects")), name="projects")
