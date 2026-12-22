"""Domain services for bootstrap data and increment registration."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from ria.dev_lock import lock_snapshot
from ria.dev_poll import poll_snapshot
from ria.develop import list_projects, tech_catalog
from ria.store import StoreError, read_json, write_json, write_lock

CHANGE_TYPES = {"add", "modify", "delete", "refine"}
STATUSES = {"pending", "in-progress", "review", "completed"}
PRIORITIES = {"P0", "P1", "P2"}
ID_PATTERN = re.compile(r"^INC-(\d+)$")


def bootstrap() -> dict[str, Any]:
    projects_doc = read_json("data/projects.json")
    records_doc = read_json("data/records.json")
    requirements_doc = read_json("data/requirements.json")
    manual_doc = read_json("data/manual_increments.json")
    cache_doc = read_json("data/cache_meta.json")
    try:
        dev_records_doc = read_json("data/dev_records.json")
    except StoreError:
        dev_records_doc = {"records": []}
    try:
        dev_bugs_doc = read_json("data/dev_bugs.json")
    except StoreError:
        dev_bugs_doc = {"bugs": []}
    seed_records = records_doc.get("records") or []
    manual_records = manual_doc.get("records") or []
    return {
        "repo": projects_doc.get("repo") or records_doc.get("repo"),
        "branch": projects_doc.get("branch") or records_doc.get("branch"),
        "projects": list_projects(),
        "records": seed_records,
        "requirements": requirements_doc.get("requirements") or [],
        "manual": manual_doc,
        "cache": cache_doc,
        "techCatalog": tech_catalog(),
        "devRecords": dev_records_doc.get("records") or [],
        "devBugs": dev_bugs_doc.get("bugs") or [],
        "devPoll": poll_snapshot(),
        "devLocks": lock_snapshot().get("locks") or [],
        "nextId": next_increment_id(seed_records, manual_records),
    }


def next_increment_id(seed_records: list[Any], manual_records: list[Any]) -> str:
    numbers: list[int] = []
    for item in list(seed_records) + list(manual_records):
        if not isinstance(item, dict):
            continue
        matched = ID_PATTERN.match(str(item.get("id") or ""))
        if matched:
            numbers.append(int(matched.group(1)))
    nxt = (max(numbers) if numbers else 0) + 1
    return f"INC-{nxt:03d}"


def _require_text(payload: dict[str, Any], field: str, message: str) -> str:
    value = str(payload.get(field) or "").strip()
    if not value:
        raise StoreError(message)
    return value


def validate_increment(payload: dict[str, Any], projects: list[Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise StoreError("请求参数不正确")
    project_keys = {str(item.get("key")) for item in projects if isinstance(item, dict)}
    project_key = str(payload.get("projectKey") or "").strip()
    if not project_key:
        raise StoreError("请明确选择归属项目。管理平台自身需求不登记")
    if project_key not in project_keys:
        raise StoreError("归属项目不存在")
    raw_req = str(payload.get("rawReq") or "")
    if not raw_req.strip():
        raise StoreError("请输入原始需求描述")
    change_type = str(payload.get("changeType") or "").strip()
    status = str(payload.get("status") or "").strip()
    priority = str(payload.get("priority") or "").strip()
    if change_type not in CHANGE_TYPES:
        raise StoreError("请选择变更类型")
    if status not in STATUSES:
        raise StoreError("请选择状态")
    if priority not in PRIORITIES:
        raise StoreError("请选择优先级")

    files = payload.get("affectedFiles") or []
    if isinstance(files, str):
        files = [part.strip() for part in files.split(",") if part.strip()]
    if not isinstance(files, list):
        raise StoreError("影响文件格式不正确")
    affected = [str(item).strip() for item in files if str(item).strip()]

    github_ref = payload.get("githubRef") if isinstance(payload.get("githubRef"), dict) else {}
    created_at = str(payload.get("createdAt") or "").strip() or date.today().isoformat()
    return {
        "projectKey": project_key,
        "rawReq": raw_req,
        "changeType": change_type,
        "status": status,
        "priority": priority,
        "beforeSummary": str(payload.get("beforeSummary") or "").strip(),
        "afterSummary": str(payload.get("afterSummary") or "").strip(),
        "affectedFiles": affected,
        "versionTag": str(payload.get("versionTag") or "").strip(),
        "owner": str(payload.get("owner") or "").strip(),
        "note": str(payload.get("note") or "").strip(),
        "impact": str(payload.get("impact") or "").strip(),
        "createdAt": created_at,
        "githubRef": {
            "repo": str(github_ref.get("repo") or "").strip(),
            "branch": str(github_ref.get("branch") or "").strip(),
            "baseCommit": str(github_ref.get("baseCommit") or "").strip(),
        },
        "source": "manual",
    }


def validate_manual_document(payload: dict[str, Any]) -> dict[str, Any]:
    records = payload.get("records")
    if records is None:
        records = []
    if not isinstance(records, list):
        raise StoreError("手动增量清单格式不正确")
    projects = (read_json("data/projects.json").get("projects") or [])
    cleaned = []
    seen: set[str] = set()
    for item in records:
        if not isinstance(item, dict):
            raise StoreError("手动增量清单格式不正确")
        record = validate_increment(item, projects)
        record_id = str(item.get("id") or "").strip()
        if not ID_PATTERN.match(record_id):
            raise StoreError("增量编号不正确")
        if record_id in seen:
            raise StoreError("增量编号重复")
        seen.add(record_id)
        record["id"] = record_id
        cleaned.append(record)
    return {
        "repo": str(payload.get("repo") or "neuraforge-cn/requirement-increment-analysis"),
        "branch": str(payload.get("branch") or "app"),
        "source": "manual",
        "records": cleaned,
    }


def register_increment(payload: dict[str, Any]) -> dict[str, Any]:
    with write_lock():
        boot = bootstrap()
        record = validate_increment(payload, boot["projects"])
        manual_doc = boot["manual"] if isinstance(boot["manual"], dict) else {}
        records = list(manual_doc.get("records") or [])
        record["id"] = next_increment_id(boot["records"], records)
        if not record["githubRef"]["repo"]:
            record["githubRef"]["repo"] = str(boot.get("repo") or "")
        if not record["githubRef"]["branch"]:
            record["githubRef"]["branch"] = str(boot.get("branch") or "")
        if not record["githubRef"]["baseCommit"]:
            cache = boot.get("cache") if isinstance(boot.get("cache"), dict) else {}
            record["githubRef"]["baseCommit"] = str(cache.get("cachedCommit") or "")
        records.append(record)
        written = write_json(
            "data/manual_increments.json",
            {
                "repo": manual_doc.get("repo") or boot.get("repo"),
                "branch": manual_doc.get("branch") or boot.get("branch"),
                "source": "manual",
                "records": records,
            },
        )
        return {"record": record, "manual": written["content"]}


def write_manual_document(path: str, content: Any) -> dict[str, Any]:
    if isinstance(content, str):
        import json

        try:
            payload = json.loads(content)
        except json.JSONDecodeError as exc:
            raise StoreError("请求参数不正确") from exc
    elif isinstance(content, dict):
        payload = content
    else:
        raise StoreError("请求参数不正确")
    with write_lock():
        cleaned = validate_manual_document(payload)
        return write_json(path, cleaned)
