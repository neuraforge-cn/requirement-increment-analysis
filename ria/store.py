"""JSON file store for the requirement increment console."""

from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
PROJECTS_DIR = ROOT / "projects"

READABLE_JSON = {
    "projects.json",
    "records.json",
    "requirements.json",
    "manual_increments.json",
    "cache_meta.json",
    "tech_catalog.json",
}
WRITABLE_JSON = {"manual_increments.json"}
INTERNAL_WRITABLE_JSON = {"projects.json"}

_WRITE_LOCK = threading.RLock()


def write_lock() -> threading.RLock:
    return _WRITE_LOCK


class StoreError(ValueError):
    """Raised when a JSON path or payload is invalid."""

    def __init__(self, message: str = "请求参数不正确", status_code: int = 422):
        super().__init__(message)
        self.status_code = status_code


def _safe_json_name(path: str) -> str:
    raw = (path or "").replace("\\", "/").strip()
    if not raw or ".." in raw or ".git" in raw or raw.startswith("/"):
        raise StoreError("请求参数不正确")
    name = Path(raw).name
    if raw not in {f"data/{name}", name}:
        raise StoreError("请求参数不正确")
    if name not in READABLE_JSON:
        raise StoreError("请求参数不正确")
    return name


def read_json(path: str) -> Any:
    name = _safe_json_name(path)
    file_path = DATA_DIR / name
    if not file_path.is_file():
        raise StoreError("数据文件不存在", 404)
    try:
        return json.loads(file_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise StoreError("数据文件无法解析") from exc


def _atomic_write_json(file_path: Path, payload: dict[str, Any]) -> bool:
    file_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    created = not file_path.exists()
    fd, tmp_name = tempfile.mkstemp(prefix=f".{file_path.name}.", suffix=".tmp", dir=str(file_path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, file_path)
    except Exception:
        try:
            os.remove(tmp_name)
        except OSError:
            pass
        raise
    return created


def write_json(path: str, content: Any) -> dict[str, Any]:
    name = _safe_json_name(path)
    if name not in WRITABLE_JSON:
        raise StoreError("请求参数不正确")
    return _write_named_json(name, content, WRITABLE_JSON)


def write_internal_json(path: str, content: Any) -> dict[str, Any]:
    name = _safe_json_name(path)
    if name not in INTERNAL_WRITABLE_JSON:
        raise StoreError("请求参数不正确")
    return _write_named_json(name, content, INTERNAL_WRITABLE_JSON)


def _write_named_json(name: str, content: Any, allowed: set[str]) -> dict[str, Any]:
    if name not in allowed:
        raise StoreError("请求参数不正确")
    if isinstance(content, str):
        try:
            payload = json.loads(content)
        except json.JSONDecodeError as exc:
            raise StoreError("请求参数不正确") from exc
    elif isinstance(content, (dict, list)):
        payload = content
    else:
        raise StoreError("请求参数不正确")
    if not isinstance(payload, dict):
        raise StoreError("请求参数不正确")

    file_path = DATA_DIR / name
    with _WRITE_LOCK:
        created = _atomic_write_json(file_path, payload)
    return {"path": f"data/{name}", "created": created, "content": payload}


def _safe_project_key(project_key: str) -> str:
    key = (project_key or "").strip()
    if not key or "/" in key or "\\" in key or ".." in key:
        raise StoreError("页面不存在", 404)
    return key


def project_dir(project_key: str) -> Path:
    key = _safe_project_key(project_key)
    path = (PROJECTS_DIR / key).resolve()
    if PROJECTS_DIR.resolve() not in path.parents and path != PROJECTS_DIR.resolve():
        raise StoreError("页面不存在", 404)
    return path


def _safe_project_relpath(project_key: str, relative: str) -> Path:
    rel = (relative or "").replace("\\", "/").strip()
    if not rel or rel.startswith("/") or ".." in rel or ".git" in rel:
        raise StoreError("请求参数不正确")
    base = project_dir(project_key)
    file_path = (base / rel).resolve()
    if base not in file_path.parents and file_path != base:
        raise StoreError("请求参数不正确")
    return file_path


def read_project_json(project_key: str, relative: str) -> Any:
    file_path = _safe_project_relpath(project_key, relative)
    if not file_path.is_file():
        raise StoreError("数据文件不存在", 404)
    try:
        return json.loads(file_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise StoreError("数据文件无法解析") from exc


def write_project_json(project_key: str, relative: str, payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise StoreError("请求参数不正确")
    file_path = _safe_project_relpath(project_key, relative)
    with _WRITE_LOCK:
        created = _atomic_write_json(file_path, payload)
    return {"path": f"projects/{project_key}/{relative}", "created": created, "content": payload}


def write_project_text(project_key: str, relative: str, text: str) -> Path:
    file_path = _safe_project_relpath(project_key, relative)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    with _WRITE_LOCK:
        file_path.write_text(text, encoding="utf-8", newline="\n")
    return file_path


def read_project_text(project_key: str, relative: str) -> str:
    file_path = _safe_project_relpath(project_key, relative)
    if not file_path.is_file():
        raise StoreError("页面不存在", 404)
    return file_path.read_text(encoding="utf-8")


PROTOTYPE_REL = "prototype/index.html"
DEVELOP_REL = "develop/index.html"
LEGACY_PROTOTYPE_REL = "index.html"
LEGACY_DEVELOP_REL = "app/index.html"


def _existing_project_file(project_key: str, relatives: tuple[str, ...], missing: str) -> Path:
    key = _safe_project_key(project_key)
    for relative in relatives:
        file_path = (PROJECTS_DIR / key / relative).resolve()
        if PROJECTS_DIR.resolve() in file_path.parents and file_path.is_file():
            return file_path
    raise StoreError(missing, 404)


def prototype_file(project_key: str) -> Path:
    return _existing_project_file(
        project_key,
        (PROTOTYPE_REL, LEGACY_PROTOTYPE_REL),
        "页面不存在",
    )


def app_file(project_key: str) -> Path:
    return _existing_project_file(
        project_key,
        (DEVELOP_REL, LEGACY_DEVELOP_REL),
        "研发应用尚未生成",
    )
