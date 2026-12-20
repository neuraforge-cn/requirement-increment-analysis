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
}
WRITABLE_JSON = {"manual_increments.json"}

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


def write_json(path: str, content: Any) -> dict[str, Any]:
    name = _safe_json_name(path)
    if name not in WRITABLE_JSON:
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

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    file_path = DATA_DIR / name
    text = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    with _WRITE_LOCK:
        created = not file_path.exists()
        fd, tmp_name = tempfile.mkstemp(prefix=f".{name}.", suffix=".tmp", dir=str(DATA_DIR))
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
    return {"path": f"data/{name}", "created": created, "content": payload}


def prototype_file(project_key: str) -> Path:
    key = (project_key or "").strip()
    if not key or "/" in key or "\\" in key or ".." in key:
        raise StoreError("页面不存在", 404)
    file_path = (PROJECTS_DIR / key / "index.html").resolve()
    if PROJECTS_DIR.resolve() not in file_path.parents or not file_path.is_file():
        raise StoreError("页面不存在", 404)
    return file_path
