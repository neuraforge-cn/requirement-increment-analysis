"""FastAPI application for the requirement increment console."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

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


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/bootstrap")
def api_bootstrap():
    try:
        return bootstrap()
    except StoreError as exc:
        return _from_store(exc)


@app.post("/api/increments")
async def api_register_increment(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        return _error()
    try:
        return _ok(register_increment(body if isinstance(body, dict) else {}))
    except StoreError as exc:
        return _from_store(exc)


@app.get("/data/{name}")
def api_read_data(name: str) -> Any:
    try:
        return read_json(f"data/{name}")
    except StoreError as exc:
        return _from_store(exc)


@app.post("/mcp/json")
async def api_write_json(request: Request) -> JSONResponse:
    try:
        body = await request.json()
    except Exception:
        return _error()
    if not isinstance(body, dict):
        return _error()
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
def prototype(project_key: str):
    try:
        return FileResponse(prototype_file(project_key))
    except StoreError as exc:
        return _from_store(exc)


app.mount("/projects", StaticFiles(directory=str(ROOT / "projects")), name="projects")
