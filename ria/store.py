"""JSON file store for the requirement increment console."""

from __future__ import annotations

import json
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


class StoreError(ValueError):
    """Raised when a JSON path or payload is invalid."""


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
        raise StoreError("请求参数不正确")
    try:
        return json.loads(file_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise StoreError("请求参数不正确") from exc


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
    created = not file_path.exists()
    file_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return {"path": f"data/{name}", "created": created, "content": payload}


def bootstrap() -> dict[str, Any]:
    projects_doc = read_json("data/projects.json")
    records_doc = read_json("data/records.json")
    requirements_doc = read_json("data/requirements.json")
    manual_doc = read_json("data/manual_increments.json")
    cache_doc = read_json("data/cache_meta.json")
    return {
        "repo": projects_doc.get("repo") or records_doc.get("repo"),
        "branch": projects_doc.get("branch") or records_doc.get("branch"),
        "projects": projects_doc.get("projects") or [],
        "records": records_doc.get("records") or [],
        "requirements": requirements_doc.get("requirements") or [],
        "manual": manual_doc,
        "cache": cache_doc,
    }


def prototype_file(project_key: str) -> Path:
    key = (project_key or "").strip()
    if not key or "/" in key or "\\" in key or ".." in key:
        raise StoreError("请求参数不正确")
    file_path = (PROJECTS_DIR / key / "index.html").resolve()
    if PROJECTS_DIR.resolve() not in file_path.parents or not file_path.is_file():
        raise StoreError("请求参数不正确")
    return file_path
