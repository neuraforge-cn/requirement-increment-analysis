"""FastAPI application for the requirement increment console."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ria.store import ROOT, StoreError, bootstrap, prototype_file, read_json, write_json

INDEX_FILE = ROOT / "index.html"

app = FastAPI(title="requirement-increment-analysis", docs_url=None, redoc_url=None)


def _error(message: str = "请求参数不正确", status_code: int = 422) -> JSONResponse:
    return JSONResponse({"code": status_code, "message": message}, status_code=status_code)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/bootstrap")
def api_bootstrap() -> dict[str, Any]:
    return bootstrap()


@app.get("/data/{name}")
def api_read_data(name: str) -> Any:
    try:
        return read_json(f"data/{name}")
    except StoreError:
        return _error()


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
        data = write_json(str(path), content)
    except StoreError:
        return _error()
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
    except StoreError:
        return _error("页面不存在", 404)


app.mount("/projects", StaticFiles(directory=str(ROOT / "projects")), name="projects")
