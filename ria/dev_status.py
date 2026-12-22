"""Live R&D status snapshot for the console, HTTP APIs, and MCP tools."""

from __future__ import annotations

from typing import Any

from ria.dev_lock import current_lock, lock_snapshot
from ria.dev_poll import poll_snapshot
from ria.develop import list_projects, normalize_status


def project_status_row(project: dict[str, Any]) -> dict[str, Any]:
    key = str(project.get("key") or "")
    status = normalize_status(str(project.get("status") or ""))
    lock = current_lock(key) if key else None
    return {
        "key": key,
        "name": project.get("name") or key,
        "status": status,
        "startedAt": project.get("startedAt") or "",
        "techSelection": project.get("techSelection") or {},
        "devStrategy": project.get("devStrategy") or {},
        "releases": project.get("releases") or [],
        "lock": lock,
        "codingAllowed": status == "developing" and lock is None,
    }


def dev_status_snapshot(project_key: str = "") -> dict[str, Any]:
    wanted = (project_key or "").strip()
    projects = []
    for item in list_projects():
        key = str(item.get("key") or "")
        if wanted and key != wanted:
            continue
        projects.append(project_status_row(item))
    if wanted and not projects:
        from ria.store import StoreError

        raise StoreError("项目不存在", 404)
    locks = lock_snapshot()
    poll = poll_snapshot()
    return {
        "autoDisabled": True,
        "source": "online-service",
        "projects": projects,
        "locks": locks.get("locks") or [],
        "pendingCount": len(poll.get("pending") or []),
    }
