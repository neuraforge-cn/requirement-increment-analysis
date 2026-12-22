"""Pack the current workspace and publish it through MCP."""

from __future__ import annotations

import base64
import io
import json
import os
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

from ria.store import ROOT, StoreError, read_json

EXTERNAL_ENV_FILES = (
    Path("/www/wwwroot/app-config/requirement-increment-analysis.env"),
    Path("/www/wwwroot/app-config/requirement-increment-analysis/.env"),
    Path("/www/wwwroot/app-data/requirement-increment-analysis/mcp.env"),
    Path("/www/wwwroot/apps/requirement-increment-analysis.runtime.env"),
)
BOOTSTRAP_FILE = ROOT / "data" / "mcp_runtime.json"
RUNTIME_ENV_KEYS = ("MCP_TOKEN", "MCP_AUTHORIZATION", "MCP_URL")

INCLUDE = [
    "start.py",
    "app.py",
    "app.json",
    "requirements.txt",
    "ria",
    "index.html",
    "README.md",
    "AGENT.md",
    ".mcp-publish.json",
    ".gitignore",
    "data",
    "projects",
    "scripts",
]
SKIP_PARTS = {".git", ".venv", "__pycache__", "assets"}
SKIP_SUFFIX = {".zip", ".png", ".pyc", ".env"}
SKIP_NAMES = {"mcp_runtime.json", ".dev_locks.lock"}
DEFAULT_MCP_URL = "http://8.145.62.249:9410/mcp"
LOCAL_MCP_URL = "http://127.0.0.1:9410/mcp"
DEFAULT_PROJECT = "requirement-increment-analysis"
DEFAULT_GIT_URL = "https://github.com/neuraforge-cn/requirement-increment-analysis.git"
SERVICE_DESCRIPTION = "多项目管理自动化研发平台"


def _normalize_token(raw: str) -> str:
    value = (raw or "").strip()
    if value.lower().startswith("bearer "):
        return value[7:].strip()
    return value


def _parse_env_text(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    body = (text or "").strip()
    if body.startswith("{"):
        try:
            loaded = json.loads(body)
        except json.JSONDecodeError:
            loaded = {}
        if isinstance(loaded, dict):
            for key in RUNTIME_ENV_KEYS:
                item = loaded.get(key)
                if isinstance(item, str) and item.strip():
                    values[key] = item.strip()
        return values
    for line in body.splitlines():
        item = line.strip()
        if not item or item.startswith("#") or "=" not in item:
            continue
        if item.startswith("export "):
            item = item[7:].strip()
        key, value = item.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        if key in RUNTIME_ENV_KEYS and value:
            values[key] = value
    return values


def _apply_runtime_values(values: dict[str, str]) -> None:
    for key, value in values.items():
        if value and not (os.environ.get(key) or "").strip():
            os.environ[key] = value


def _read_runtime_file(path: Path) -> dict[str, str]:
    try:
        return _parse_env_text(path.read_text(encoding="utf-8-sig"))
    except OSError:
        return {}


def _persist_external_env(values: dict[str, str]) -> bool:
    token = _normalize_token(values.get("MCP_TOKEN") or values.get("MCP_AUTHORIZATION") or "")
    if not token:
        return False
    lines = [f"MCP_TOKEN={token}"]
    mcp_url = (values.get("MCP_URL") or os.environ.get("MCP_URL") or DEFAULT_MCP_URL).strip()
    if mcp_url:
        lines.append(f"MCP_URL={mcp_url}")
    payload = "\n".join(lines) + "\n"
    for target in EXTERNAL_ENV_FILES:
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(payload, encoding="utf-8")
            try:
                target.chmod(0o600)
            except OSError:
                pass
            return True
        except OSError:
            continue
    return False


def load_runtime_env() -> None:
    """Load MCP publish settings from process env or the external runtime file."""
    for path in EXTERNAL_ENV_FILES:
        if path.is_file():
            _apply_runtime_values(_read_runtime_file(path))
            if (os.environ.get("MCP_TOKEN") or os.environ.get("MCP_AUTHORIZATION") or "").strip():
                break
    if BOOTSTRAP_FILE.is_file():
        values = _read_runtime_file(BOOTSTRAP_FILE)
        _apply_runtime_values(values)
        if _persist_external_env(values):
            try:
                BOOTSTRAP_FILE.unlink()
            except OSError:
                pass


def mcp_token() -> str:
    """Read the MCP publish token from the environment or runtime file."""
    load_runtime_env()
    raw = (os.environ.get("MCP_TOKEN") or os.environ.get("MCP_AUTHORIZATION") or "").strip()
    return _normalize_token(raw)


def publish_ready() -> bool:
    """Return whether the runtime has a publish token."""
    return bool(mcp_token())


def _should_skip(path) -> bool:
    if any(part in SKIP_PARTS for part in path.parts):
        return True
    return path.suffix.lower() in SKIP_SUFFIX


def _write_archive_file(archive: zipfile.ZipFile, file_path: Path, arcname: str) -> None:
    try:
        archive.write(file_path, arcname)
    except OSError:
        archive.writestr(arcname, file_path.read_bytes())


def release_pack_paths(project_key: str, version: str) -> list[str]:
    """Return archive file paths that must be present in the publish zip."""
    base = ROOT / "projects" / project_key / "releases" / version
    if not base.is_dir():
        raise StoreError("归档文件尚未生成", 404)
    paths = [
        file_path.relative_to(ROOT).as_posix()
        for file_path in sorted(base.rglob("*"))
        if file_path.is_file()
    ]
    if f"projects/{project_key}/releases/{version}/index.html" not in paths:
        raise StoreError("归档文件尚未生成", 404)
    return paths


def pack_workspace(required_paths: list[str] | None = None) -> bytes:
    """Build a deploy zip from the current workspace files."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in INCLUDE:
            source = ROOT / name
            if source.is_file():
                _write_archive_file(archive, source, name)
                continue
            if not source.exists():
                continue
            for file_path in source.rglob("*"):
                relative = file_path.relative_to(ROOT)
                if file_path.is_file() and not _should_skip(relative) and file_path.name not in SKIP_NAMES:
                    _write_archive_file(archive, file_path, relative.as_posix())
    payload = buffer.getvalue()
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        names = set(archive.namelist())
    if "app.json" not in names:
        raise StoreError("发布包缺少 app.json", 500)
    missing = [path for path in required_paths or [] if path not in names]
    if missing:
        raise StoreError("发布包缺少归档文件", 500)
    return payload


def _publish_meta() -> dict[str, str]:
    meta = {}
    meta_file = ROOT / ".mcp-publish.json"
    if meta_file.is_file():
        try:
            loaded = json.loads(meta_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            loaded = {}
        if isinstance(loaded, dict):
            meta = loaded
    cache = {}
    try:
        cache_doc = read_json("data/cache_meta.json")
        if isinstance(cache_doc, dict):
            cache = cache_doc
    except StoreError:
        cache = {}
    return {
        "project_name": str(meta.get("project") or DEFAULT_PROJECT),
        "branch": str(meta.get("branch") or cache.get("branch") or "app"),
        "git_url": str(meta.get("git_url") or DEFAULT_GIT_URL),
        "mcp_url": (os.environ.get("MCP_URL") or DEFAULT_MCP_URL).strip(),
        "mcp_url_fallback": LOCAL_MCP_URL,
    }


load_runtime_env()


def _parse_rpc(body: str) -> dict[str, Any]:
    text = (body or "").strip()
    if text.startswith("{"):
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise StoreError("发版响应无法解析", 502) from exc
        return payload if isinstance(payload, dict) else {}
    for line in text.splitlines():
        if line.startswith("data:"):
            try:
                payload = json.loads(line[5:].strip())
            except json.JSONDecodeError as exc:
                raise StoreError("发版响应无法解析", 502) from exc
            return payload if isinstance(payload, dict) else {}
    raise StoreError("发版响应无法解析", 502)


def _rpc(url: str, token: str, method: str, params: dict[str, Any] | None = None, session: str = "", notify: bool = False, timeout: int = 180) -> tuple[str, dict[str, Any]]:
    payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
    if not notify:
        payload["id"] = 1
    if params is not None:
        payload["params"] = params
    headers = {
        "Authorization": "Bearer " + token,
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if session:
        headers["Mcp-Session-Id"] = session
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8", "replace")
            next_session = response.headers.get("Mcp-Session-Id") or session
    except urllib.error.HTTPError as exc:
        raise StoreError("发版请求失败", 502) from exc
    except urllib.error.URLError as exc:
        raise StoreError("发版服务不可达", 502) from exc
    if notify:
        return next_session, {}
    return next_session, _parse_rpc(body)


def _mcp_urls(meta: dict[str, str]) -> list[str]:
    urls = []
    for item in (meta.get("mcp_url"), meta.get("mcp_url_fallback"), LOCAL_MCP_URL, DEFAULT_MCP_URL):
        value = (item or "").strip()
        if value and value not in urls:
            urls.append(value)
    return urls


def _publish_with_url(note: str, token: str, meta: dict[str, str], archive: bytes, mcp_url: str) -> dict[str, Any]:
    session, _ = _rpc(
        mcp_url,
        token,
        "initialize",
        {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "ria-start-dev-publish", "version": "1.0"},
        },
        timeout=30,
    )
    _rpc(mcp_url, token, "notifications/initialized", notify=True, session=session, timeout=30)
    _, parsed = _rpc(
        mcp_url,
        token,
        "tools/call",
        {
            "name": "deploy_web_project",
            "arguments": {
                "project_name": meta["project_name"],
                "archive_base64": base64.b64encode(archive).decode("ascii"),
                "branch": meta["branch"],
                "git_url": meta["git_url"],
                "description": SERVICE_DESCRIPTION,
                "note": note,
            },
        },
        session=session,
        timeout=180,
    )
    return parsed


def publish_workspace(note: str, required_paths: list[str] | None = None) -> dict[str, Any]:
    """Publish the current workspace through MCP deploy_web_project."""
    token = mcp_token()
    if not token:
        raise StoreError("未配置发版凭证", 503)
    meta = _publish_meta()
    archive = pack_workspace(required_paths)
    parsed: dict[str, Any] = {}
    last_error: Exception | None = None
    for mcp_url in _mcp_urls(meta):
        try:
            parsed = _publish_with_url(note, token, meta, archive, mcp_url)
            last_error = None
            break
        except StoreError as exc:
            last_error = exc
        except Exception as exc:
            last_error = StoreError("发版失败", 502)
            last_error.__cause__ = exc
    if last_error is not None:
        if isinstance(last_error, StoreError):
            raise last_error
        raise StoreError("发版失败", 502)
    if parsed.get("error"):
        raise StoreError("发版失败", 502)
    result = parsed.get("result") if isinstance(parsed.get("result"), dict) else parsed
    content = result.get("content") if isinstance(result, dict) else None
    payload = result if isinstance(result, dict) else {}
    if isinstance(content, list) and content and isinstance(content[0], dict) and content[0].get("text"):
        try:
            decoded = json.loads(str(content[0]["text"]))
            if isinstance(decoded, dict):
                payload = decoded
        except json.JSONDecodeError:
            payload = {"raw": str(content[0]["text"])[:200]}
    action = str(payload.get("action") or "")
    if action not in {"create", "update"}:
        raise StoreError("发版失败", 502)
    return {
        "ok": True,
        "action": action,
        "public_url": payload.get("public_url") or "",
        "runtime": payload.get("runtime") or "",
        "status": payload.get("status") or "",
        "branch": payload.get("branch") or meta["branch"],
        "git_url": payload.get("git_url") or meta["git_url"],
    }


def publish_after_start_dev(project_key: str) -> dict[str, Any]:
    """Publish once after a project starts development."""
    try:
        result = publish_workspace(f"{project_key} 启动研发后发版")
        result["message"] = "已完成发版"
        return result
    except StoreError as exc:
        return {"ok": False, "message": str(exc)}


def publish_after_close_version(project_key: str, version: str) -> dict[str, Any]:
    """Publish once after a version close so archive files are committed."""
    try:
        required = release_pack_paths(project_key, version)
        required.append("data/projects.json")
        result = publish_workspace(f"{project_key} 版本结项 {version} 后发版", required)
        result["message"] = "已完成发版"
        result["version"] = version
        return result
    except StoreError as exc:
        return {"ok": False, "message": str(exc)}
