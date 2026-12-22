"""Task workspace scopes and out-of-bound change checks."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from ria.store import ROOT, StoreError, read_json

BASELINE_FILE = ROOT / ".workspace-baseline.json"
SCOPES = {"platform", "prototype", "develop", "lifecycle"}
SKIP_PARTS = {".git", ".venv", "__pycache__", "assets", "node_modules", "target", ".gradle"}
SKIP_SUFFIX = {".zip", ".png", ".pyc", ".class", ".jar", ".war", ".ear", ".exe"}
SKIP_NAMES = {".workspace-baseline.json", "mcp_runtime.json", ".dev_locks.lock"}
PLATFORM_ROOT_FILES = {
    "start.py",
    "app.py",
    "app.json",
    "requirements.txt",
    "index.html",
    "README.md",
    "AGENT.md",
    ".gitignore",
    ".mcp-publish.json",
}
PLATFORM_PREFIXES = ("ria/", "scripts/", "data/")
PROJECT_LEDGERS = {
    "prototype": {
        "data/projects.json",
        "data/records.json",
        "data/requirements.json",
        "data/manual_increments.json",
        "data/cache_meta.json",
    },
    "develop": {
        "data/dev_records.json",
        "data/dev_bugs.json",
        "data/dev_locks.json",
        "data/cache_meta.json",
    },
    "lifecycle": {
        "data/projects.json",
        "data/cache_meta.json",
    },
}
LEDGER_SPECS = {
    "data/projects.json": ("projects", "key"),
    "data/records.json": ("records", "projectKey"),
    "data/requirements.json": ("requirements", "projectKey"),
    "data/manual_increments.json": ("records", "projectKey"),
    "data/dev_records.json": ("records", "projectKey"),
    "data/dev_bugs.json": ("bugs", "projectKey"),
    "data/dev_locks.json": ("locks", "projectKey"),
}


def _posix(path: Path | str) -> str:
    text = str(path).replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text


def _should_skip(relative: str) -> bool:
    parts = Path(relative).parts
    if any(part in SKIP_PARTS for part in parts):
        return True
    name = Path(relative).name
    if name in SKIP_NAMES or name.endswith(".env"):
        return True
    return Path(relative).suffix.lower() in SKIP_SUFFIX


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _iter_workspace_files() -> list[Path]:
    files: list[Path] = []
    for file_path in ROOT.rglob("*"):
        if not file_path.is_file():
            continue
        relative = file_path.relative_to(ROOT).as_posix()
        if _should_skip(relative):
            continue
        files.append(file_path)
    return files


def snapshot_workspace() -> dict[str, Any]:
    files: dict[str, str] = {}
    ledgers: dict[str, Any] = {}
    for file_path in _iter_workspace_files():
        relative = file_path.relative_to(ROOT).as_posix()
        payload = file_path.read_bytes()
        files[relative] = _digest(payload)
        if relative in LEDGER_SPECS:
            try:
                ledgers[relative] = json.loads(payload.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                ledgers[relative] = None
    return {
        "head": _git_head(),
        "files": files,
        "ledgers": ledgers,
        "projectKeys": sorted(_project_keys_from_ledger(ledgers.get("data/projects.json"))),
    }


def mark_baseline() -> dict[str, Any]:
    snapshot = snapshot_workspace()
    BASELINE_FILE.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {
        "ok": True,
        "baseline": BASELINE_FILE.name,
        "fileCount": len(snapshot["files"]),
        "projectKeys": snapshot["projectKeys"],
        "head": snapshot["head"],
    }


def _git_head() -> str:
    result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    return (result.stdout or "").strip() if result.returncode == 0 else ""


def _git_changed_files() -> list[str] | None:
    diff = subprocess.run(
        ["git", "diff", "--name-only", "HEAD"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    untracked = subprocess.run(
        ["git", "ls-files", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if diff.returncode != 0 or untracked.returncode != 0:
        return None
    names = []
    for raw in (diff.stdout or "").splitlines() + (untracked.stdout or "").splitlines():
        relative = _posix(raw.strip())
        if relative and not _should_skip(relative):
            names.append(relative)
    return sorted(set(names))


def _git_show(relative: str) -> bytes | None:
    result = subprocess.run(
        ["git", "show", f"HEAD:{relative}"],
        cwd=ROOT,
        capture_output=True,
        check=False,
    )
    if result.returncode != 0:
        return None
    return result.stdout


def load_baseline() -> dict[str, Any] | None:
    if not BASELINE_FILE.is_file():
        return None
    try:
        payload = json.loads(BASELINE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return payload if isinstance(payload, dict) else None


def _project_keys_from_ledger(payload: Any) -> set[str]:
    keys: set[str] = set()
    if not isinstance(payload, dict):
        return keys
    for item in payload.get("projects") or []:
        if isinstance(item, dict) and str(item.get("key") or "").strip():
            keys.add(str(item.get("key")).strip())
    return keys


def _current_project_keys() -> set[str]:
    try:
        return _project_keys_from_ledger(read_json("data/projects.json"))
    except StoreError:
        return set()


def _baseline_project_keys(baseline: dict[str, Any] | None) -> set[str]:
    if baseline and isinstance(baseline.get("projectKeys"), list):
        return {str(item) for item in baseline.get("projectKeys") or [] if str(item).strip()}
    raw = _git_show("data/projects.json")
    if raw:
        try:
            return _project_keys_from_ledger(json.loads(raw.decode("utf-8")))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return set()
    return _current_project_keys()


def changed_files(baseline: dict[str, Any] | None = None) -> list[str]:
    current = snapshot_workspace()
    if baseline and isinstance(baseline.get("files"), dict):
        previous = {str(path): str(digest) for path, digest in baseline["files"].items()}
        names = set(previous) | set(current["files"])
        return sorted(path for path in names if previous.get(path) != current["files"].get(path))
    git_names = _git_changed_files()
    if git_names is not None:
        return git_names
    raise StoreError("无法比较工作区改动", 500)


def _project_key_of(relative: str) -> str:
    parts = relative.split("/")
    if len(parts) >= 2 and parts[0] == "projects":
        return parts[1]
    return ""


def _is_platform_path(relative: str) -> bool:
    if relative in PLATFORM_ROOT_FILES:
        return True
    return relative.startswith(PLATFORM_PREFIXES)


def _allowed_path(
    relative: str,
    scope: str,
    project_key: str,
    baseline_keys: set[str],
) -> bool:
    owner = _project_key_of(relative)
    if scope == "platform":
        if owner:
            return owner not in baseline_keys
        return _is_platform_path(relative)
    if relative in PROJECT_LEDGERS.get(scope, set()):
        return True
    if owner != project_key:
        return False
    if scope == "prototype":
        return relative.startswith(f"projects/{project_key}/prototype/")
    if scope == "develop":
        return relative.startswith(f"projects/{project_key}/develop/")
    if scope == "lifecycle":
        return relative.startswith(f"projects/{project_key}/develop/") or relative.startswith(
            f"projects/{project_key}/releases/"
        )
    return False


def _load_ledger(relative: str, baseline: dict[str, Any] | None) -> Any:
    if baseline and isinstance(baseline.get("ledgers"), dict) and relative in baseline["ledgers"]:
        return baseline["ledgers"][relative]
    raw = _git_show(relative)
    if raw is None:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None


def _current_ledger(relative: str) -> Any:
    path = ROOT / relative
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _group_rows(payload: Any, array_field: str, key_field: str) -> dict[str, list[Any]]:
    grouped: dict[str, list[Any]] = {}
    if not isinstance(payload, dict):
        return grouped
    for item in payload.get(array_field) or []:
        if not isinstance(item, dict):
            continue
        key = str(item.get(key_field) or "").strip()
        grouped.setdefault(key, []).append(item)
    return grouped


def _ledger_violations(
    relative: str,
    scope: str,
    project_key: str,
    baseline: dict[str, Any] | None,
    baseline_keys: set[str],
) -> list[str]:
    spec = LEDGER_SPECS.get(relative)
    if not spec:
        return []
    array_field, key_field = spec
    before = _group_rows(_load_ledger(relative, baseline), array_field, key_field)
    after = _group_rows(_current_ledger(relative), array_field, key_field)
    violations: list[str] = []
    keys = set(before) | set(after)
    for key in sorted(keys):
        if not key:
            if before.get(key) != after.get(key):
                violations.append(f"{relative} 含有未绑定项目的台账变更")
            continue
        if scope == "platform":
            if key in baseline_keys and before.get(key) != after.get(key):
                violations.append(f"{relative} 改动了已有项目 {key} 的台账")
            continue
        if key != project_key and before.get(key) != after.get(key):
            violations.append(f"{relative} 改动了其他项目 {key} 的台账")
    return violations


def check_workspace(scope: str, project_key: str = "") -> dict[str, Any]:
    scope_name = (scope or "").strip()
    key = (project_key or "").strip()
    if scope_name not in SCOPES:
        raise StoreError("请求参数不正确")
    if scope_name != "platform" and not key:
        raise StoreError("请求参数不正确")
    if key and ("/" in key or "\\" in key or ".." in key):
        raise StoreError("请求参数不正确")

    baseline = load_baseline()
    baseline_keys = _baseline_project_keys(baseline)
    changed = changed_files(baseline)
    violations: list[str] = []
    for relative in changed:
        if not _allowed_path(relative, scope_name, key, baseline_keys):
            violations.append(f"越界改动: {relative}")
        violations.extend(_ledger_violations(relative, scope_name, key, baseline, baseline_keys))

    unique = []
    seen = set()
    for item in violations:
        if item not in seen:
            seen.add(item)
            unique.append(item)
    return {
        "ok": not unique,
        "scope": scope_name,
        "project": key,
        "baseline": "file" if baseline else "git",
        "changed": changed,
        "violations": unique,
    }
