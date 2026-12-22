"""JSON file store for the requirement increment console."""

from __future__ import annotations

import json
import os
import shutil
import stat
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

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
    "dev_records.json",
    "dev_bugs.json",
    "dev_locks.json",
}
WRITABLE_JSON = {"manual_increments.json"}
INTERNAL_WRITABLE_JSON = {"projects.json", "dev_records.json", "dev_bugs.json", "dev_locks.json"}

_WRITE_LOCK = threading.RLock()
_FILE_LOCKS: dict[str, threading.RLock] = {}
_FILE_LOCKS_GUARD = threading.Lock()


def write_lock() -> threading.RLock:
    return _WRITE_LOCK


def _named_thread_lock(name: str) -> threading.RLock:
    with _FILE_LOCKS_GUARD:
        lock = _FILE_LOCKS.get(name)
        if lock is None:
            lock = threading.RLock()
            _FILE_LOCKS[name] = lock
        return lock


@contextmanager
def process_lock(name: str) -> Iterator[None]:
    """Serialize writers across threads and processes that share this data directory."""
    safe = "".join(ch for ch in (name or "store") if ch.isalnum() or ch in {"-", "_"}) or "store"
    thread_lock = _named_thread_lock(safe)
    lock_path = DATA_DIR / f".{safe}.lock"
    with thread_lock:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(lock_path, "a+b")
        try:
            handle.seek(0, os.SEEK_END)
            if handle.tell() < 1:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            yield
        finally:
            try:
                handle.seek(0)
                if os.name == "nt":
                    import msvcrt

                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
            handle.close()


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


def _normalized_relpath(relative: str) -> str:
    return (relative or "").replace("\\", "/").strip().lstrip("./")


def is_archived_relpath(relative: str) -> bool:
    rel = _normalized_relpath(relative)
    return rel == "releases" or rel.startswith("releases/")


def _assert_writable_project_relpath(relative: str) -> None:
    if is_archived_relpath(relative):
        raise StoreError("归档版本研发代码不允许变更", 409)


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
    _assert_writable_project_relpath(relative)
    file_path = _safe_project_relpath(project_key, relative)
    with _WRITE_LOCK:
        created = _atomic_write_json(file_path, payload)
    return {"path": f"projects/{project_key}/{relative}", "created": created, "content": payload}


def write_project_text(project_key: str, relative: str, text: str) -> Path:
    _assert_writable_project_relpath(relative)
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


def release_index_file(project_key: str, version: str) -> Path:
    return _existing_project_file(
        project_key,
        (f"releases/{version}/index.html",),
        "归档版本不存在",
    )


def list_release_versions_on_disk(project_key: str) -> list[str]:
    releases_dir = project_dir(project_key) / "releases"
    if not releases_dir.is_dir():
        return []
    versions: list[str] = []
    for item in releases_dir.iterdir():
        name = item.name
        if item.is_dir() and name.startswith("V") and name[1:].isdigit() and (item / "index.html").is_file():
            versions.append(name)
    versions.sort(key=lambda value: int(value[1:]))
    return versions


def _make_tree_readonly(path: Path) -> None:
    file_mode = stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH
    dir_mode = file_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH
    for root, dirs, files in os.walk(path):
        for name in files:
            try:
                Path(root, name).chmod(file_mode)
            except OSError:
                pass
        for name in dirs:
            try:
                Path(root, name).chmod(dir_mode)
            except OSError:
                pass
    try:
        path.chmod(dir_mode)
    except OSError:
        pass


def _ignore_build_artifacts(directory: str, names: list[str]) -> set[str]:
    ignored: set[str] = set()
    folder = Path(directory)
    for name in names:
        lower = name.lower()
        if name in {"target", "node_modules", ".gradle"}:
            ignored.add(name)
            continue
        if lower.endswith((".class", ".jar", ".war", ".ear", ".exe")):
            ignored.add(name)
            continue
        if name == "app" and folder.name in {"develop", "server"}:
            ignored.add(name)
    return ignored


def copy_develop_to_release(project_key: str, version: str) -> str:
    base = project_dir(project_key)
    src = (base / "develop").resolve()
    dst = (base / "releases" / version).resolve()
    if base not in src.parents or base not in dst.parents:
        raise StoreError("请求参数不正确")
    if not src.is_dir() or not (src / "index.html").is_file():
        raise StoreError("研发文件尚未生成", 404)
    if dst.exists():
        raise StoreError("该版本归档已存在", 409)
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, dst, ignore=_ignore_build_artifacts)
    _make_tree_readonly(dst)
    return f"projects/{project_key}/releases/{version}/index.html"
