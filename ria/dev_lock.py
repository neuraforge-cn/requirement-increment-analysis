"""Per-project coding locks so only one Agent develops a started project at a time."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from ria.develop import get_project, normalize_status
from ria.store import StoreError, process_lock, read_json, write_internal_json, write_lock

LOCK_TTL_HOURS = 2
EMPTY_DOC = {
    "repo": "neuraforge-cn/requirement-increment-analysis",
    "branch": "app",
    "locks": [],
}


def _now() -> datetime:
    return datetime.now()


def _stamp(value: datetime) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S")


def _parse_stamp(value: str) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None


def _read_doc() -> dict[str, Any]:
    try:
        payload = read_json("data/dev_locks.json")
    except StoreError:
        return dict(EMPTY_DOC)
    if not isinstance(payload, dict):
        return dict(EMPTY_DOC)
    locks = [item for item in payload.get("locks") or [] if isinstance(item, dict)]
    return {
        "repo": payload.get("repo") or EMPTY_DOC["repo"],
        "branch": payload.get("branch") or EMPTY_DOC["branch"],
        "locks": locks,
    }


def _active_locks(locks: list[dict[str, Any]], now: datetime | None = None) -> list[dict[str, Any]]:
    current = now or _now()
    active = []
    for item in locks:
        expires = _parse_stamp(str(item.get("expiresAt") or ""))
        if expires and expires <= current:
            continue
        if str(item.get("projectKey") or "").strip():
            active.append(item)
    return active


def lock_snapshot() -> dict[str, Any]:
    doc = _read_doc()
    return {
        "repo": doc["repo"],
        "branch": doc["branch"],
        "locks": _active_locks(doc["locks"]),
    }


def current_lock(project_key: str) -> dict[str, Any] | None:
    key = (project_key or "").strip()
    for item in lock_snapshot()["locks"]:
        if str(item.get("projectKey") or "") == key:
            return item
    return None


def require_project_lock(project_key: str, holder: str = "") -> dict[str, Any]:
    key = (project_key or "").strip()
    owner = (holder or "").strip()
    if not key or not owner:
        raise StoreError("执行编码前必须传入项目 key 和持有者标识")
    held = current_lock(key)
    if not held:
        raise StoreError("请先领取该项目的研发锁，再执行编码。可调用 web__requirement-increment-analysis__ria_claim_dev_lock", 409)
    if str(held.get("holder") or "") != owner:
        raise StoreError("该项目正在由其他 Agent 编码，已停止本次任务。请等待对方释放或锁过期后再领取", 409)
    return held


def claim_project(project_key: str, holder: str, note: str = "") -> dict[str, Any]:
    key = (project_key or "").strip()
    owner = (holder or "").strip()
    if not key or not owner:
        raise StoreError("请传入项目 key 和持有者标识")
    project = get_project(key)
    if normalize_status(str(project.get("status") or "")) != "developing":
        raise StoreError("只有已启动研发的项目才能领取编码锁")
    now = _now()
    with process_lock("dev_locks"):
        with write_lock():
            doc = _read_doc()
            active = _active_locks(doc["locks"], now)
            held = next((item for item in active if str(item.get("projectKey") or "") == key), None)
            if held and str(held.get("holder") or "") != owner:
                raise StoreError("该项目正在由其他 Agent 编码，已停止本次任务。请等待对方释放或锁过期后再领取", 409)
            record = {
                "projectKey": key,
                "holder": owner,
                "claimedAt": str(held.get("claimedAt") or _stamp(now)) if held else _stamp(now),
                "expiresAt": _stamp(now + timedelta(hours=LOCK_TTL_HOURS)),
                "note": (note or "").strip(),
            }
            locks = [item for item in active if str(item.get("projectKey") or "") != key]
            locks.append(record)
            doc["locks"] = locks
            write_internal_json("data/dev_locks.json", doc)
    return {"ok": True, "lock": record}


def renew_project(project_key: str, holder: str, note: str = "") -> dict[str, Any]:
    key = (project_key or "").strip()
    owner = (holder or "").strip()
    held = current_lock(key)
    if not held:
        raise StoreError("请先领取该项目的研发锁，再续期。可调用 web__requirement-increment-analysis__ria_claim_dev_lock", 409)
    if str(held.get("holder") or "") != owner:
        raise StoreError("该项目正在由其他 Agent 编码，已停止本次任务。请等待对方释放或锁过期后再领取", 409)
    return claim_project(key, owner, note or str(held.get("note") or ""))


def release_project(project_key: str, holder: str) -> dict[str, Any]:
    key = (project_key or "").strip()
    owner = (holder or "").strip()
    if not key or not owner:
        raise StoreError("请传入项目 key 和持有者标识")
    with process_lock("dev_locks"):
        with write_lock():
            doc = _read_doc()
            active = _active_locks(doc["locks"])
            held = next((item for item in active if str(item.get("projectKey") or "") == key), None)
            if held and str(held.get("holder") or "") != owner:
                raise StoreError("只能释放自己持有的项目研发锁。请核对该项目当前 holder", 409)
            doc["locks"] = [item for item in active if str(item.get("projectKey") or "") != key]
            write_internal_json("data/dev_locks.json", doc)
    return {"ok": True, "released": key, "holder": owner}
