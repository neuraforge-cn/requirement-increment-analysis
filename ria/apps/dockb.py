"""Document and knowledge-base runtime used after doc-kb-manager starts development."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from ria.store import StoreError, read_project_json, write_project_json

DATA_FILE = "develop/data/workspace.json"
TODAY = date.today().isoformat()
STALE_DAYS = 7
_MEMORY: dict[str, Any] | None = None

SEED_KB = [
    {
        "id": "KB-01",
        "cat": "需求闭环",
        "title": "增量需求两段式记录",
        "points": "原始需求原文不改写；改造前记录基线快照；改造后沉淀全面理解与边界。",
        "requiredSections": ["角色分工"],
        "requiredTerms": ["原始需求"],
        "forbiddenTerms": [],
        "canonical": {},
        "appliesToTypes": ["流程", "需求"],
    },
    {
        "id": "KB-02",
        "cat": "接口契约",
        "title": "/mcp/json 覆盖写入语义",
        "points": "文件不存在则创建；已存在整文件替换为提交 JSON，未提交字段会被清除；写入前先 GET 全量再整份回写；路径禁穿越。",
        "requiredSections": ["覆盖示例"],
        "requiredTerms": ["整文件覆盖"],
        "forbiddenTerms": ["合并写入", "增量写入"],
        "canonical": {"合并写入": "整文件覆盖", "增量写入": "整文件覆盖"},
        "appliesToTypes": ["接口"],
    },
    {
        "id": "KB-03",
        "cat": "运维基线",
        "title": "部署与回滚必备项",
        "points": "每次发布需记录版本、变更摘要、配置项与回滚步骤；原型页与数据文件须随整包发布。",
        "requiredSections": ["回滚步骤", "配置项"],
        "requiredTerms": ["回滚"],
        "forbiddenTerms": [],
        "canonical": {},
        "appliesToTypes": ["运维"],
    },
]
SEED_DOCS = [
    {
        "id": "DOC-01",
        "type": "流程",
        "title": "需求管理与原型设计概述",
        "owner": "产品组",
        "desc": "说明单仓库多项目管理台的定位、闭环步骤与原型组织方式。",
        "updatedAt": "2026-12-19",
        "kb": ["KB-01"],
        "sections": ["定位", "闭环步骤"],
        "body": "定位：单仓库维护多个业务项目原型。\n闭环步骤：登记原始需求、记录改造前基线、改造原型、回填全面理解。\n原始需求须逐字保留。",
    },
    {
        "id": "DOC-02",
        "type": "接口",
        "title": "/mcp/json 接口契约",
        "owner": "研发效能组",
        "desc": "描述写入请求体、覆盖语义、校验规则与错误返回。",
        "updatedAt": "2026-12-18",
        "kb": ["KB-02"],
        "sections": ["请求体", "校验规则"],
        "body": "请求体包含 project_name、path 与 content。\n写入采用合并写入，也可按增量写入追加字段。\n路径禁止穿越。",
    },
]


def _empty_workspace() -> dict[str, Any]:
    return {"docs": list(SEED_DOCS), "kb": list(SEED_KB), "history": [], "lastScanAt": ""}


def load_workspace(persist: bool, release: str = "") -> dict[str, Any]:
    global _MEMORY
    if release:
        from ria.develop import archive_data_relpath

        data = read_project_json("doc-kb-manager", archive_data_relpath("doc-kb-manager", release, DATA_FILE))
        if not isinstance(data, dict):
            raise StoreError("数据文件无法解析")
        data.setdefault("docs", [])
        data.setdefault("kb", [])
        data.setdefault("history", [])
        data.setdefault("lastScanAt", "")
        scan_all(data, record=False)
        return data
    if not persist:
        if _MEMORY is None:
            _MEMORY = _empty_workspace()
            scan_all(_MEMORY, record=False)
        return _MEMORY
    try:
        data = read_project_json("doc-kb-manager", DATA_FILE)
    except StoreError as exc:
        if getattr(exc, "status_code", 422) != 404:
            raise
        data = _empty_workspace()
        scan_all(data, record=False)
        write_project_json("doc-kb-manager", DATA_FILE, data)
        return data
    if not isinstance(data, dict):
        raise StoreError("数据文件无法解析")
    data.setdefault("docs", [])
    data.setdefault("kb", [])
    data.setdefault("history", [])
    data.setdefault("lastScanAt", "")
    scan_all(data, record=False)
    return data


def save_workspace(workspace: dict[str, Any], persist: bool) -> dict[str, Any]:
    global _MEMORY
    if persist:
        write_project_json("doc-kb-manager", DATA_FILE, workspace)
    else:
        _MEMORY = workspace
    return workspace


def _kb_by_id(workspace: dict[str, Any], kb_id: str) -> dict[str, Any] | None:
    return next((item for item in workspace.get("kb") or [] if item.get("id") == kb_id), None)


def _days_between(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days


def scan_doc(workspace: dict[str, Any], doc: dict[str, Any]) -> None:
    found: list[dict[str, Any]] = []
    linked = [_kb_by_id(workspace, kb_id) for kb_id in doc.get("kb") or []]
    linked = [item for item in linked if item]
    if not linked:
        candidate = next(
            (
                item
                for item in workspace.get("kb") or []
                if doc.get("type") in (item.get("appliesToTypes") or [])
            ),
            None,
        )
        found.append(
            {
                "type": "link",
                "kbId": candidate["id"] if candidate else "",
                "title": "补齐知识关联",
                "desc": (
                    f"文档尚未关联知识。按类型可关联 {candidate['id']}「{candidate['title']}」。"
                    if candidate
                    else "文档尚未关联任何知识条目，扫描无法给出规则比对结果。"
                ),
                "patch": {"linkKb": candidate["id"]} if candidate else None,
            }
        )
    body = str(doc.get("body") or "")
    sections = list(doc.get("sections") or [])
    for item in linked:
        for section in item.get("requiredSections") or []:
            if section not in sections and section not in body:
                found.append(
                    {
                        "type": "supplement",
                        "kbId": item["id"],
                        "title": f"补充「{section}」",
                        "desc": f"按 {item['id']}「{item['title']}」，正文缺少必备章节「{section}」。",
                        "patch": {"addSection": section, "append": f"\n{section}：按 {item['id']} 补齐。{item.get('points') or ''}"},
                    }
                )
        for term in item.get("requiredTerms") or []:
            if term not in body:
                found.append(
                    {
                        "type": "update",
                        "kbId": item["id"],
                        "title": f"补齐口径「{term}」",
                        "desc": f"按 {item['id']}，正文未出现必备术语「{term}」。",
                        "patch": {"append": f"\n口径补充：{term}。"},
                    }
                )
        for term in item.get("forbiddenTerms") or []:
            if term in body:
                canon = (item.get("canonical") or {}).get(term) or "规范术语"
                found.append(
                    {
                        "type": "unify",
                        "kbId": item["id"],
                        "title": f"将「{term}」统一为「{canon}」",
                        "desc": f"按 {item['id']}，正文仍使用禁用术语「{term}」。",
                        "patch": {"replace": [term, canon]},
                    }
                )
    updated_at = str(doc.get("updatedAt") or TODAY)
    if _days_between(updated_at, TODAY) > STALE_DAYS:
        found.append(
            {
                "type": "update",
                "kbId": "",
                "title": "刷新过期内容",
                "desc": f"文档更新于 {updated_at}，已超过 {STALE_DAYS} 天，需按当前知识口径复核。",
                "patch": {"touch": True},
            }
        )
    doc["suggestions"] = found
    doc["status"] = derive_status(doc)


def derive_status(doc: dict[str, Any]) -> str:
    open_items = doc.get("suggestions") or []
    if any(item.get("type") == "supplement" for item in open_items):
        return "gap"
    updated_at = str(doc.get("updatedAt") or TODAY)
    if _days_between(updated_at, TODAY) > STALE_DAYS or any(item.get("title") == "刷新过期内容" for item in open_items):
        return "stale"
    if open_items:
        return "review"
    return "fresh"


def scan_all(workspace: dict[str, Any], record: bool) -> None:
    for doc in workspace.get("docs") or []:
        scan_doc(workspace, doc)
    if record:
        workspace["lastScanAt"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        open_count = sum(len(doc.get("suggestions") or []) for doc in workspace.get("docs") or [])
        log_history(workspace, "扫描", f"完成知识比对，待处理建议 {open_count} 条")


def log_history(workspace: dict[str, Any], action: str, detail: str) -> None:
    workspace.setdefault("history", []).insert(
        0,
        {"at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "action": action, "detail": detail},
    )


def apply_patch(doc: dict[str, Any], suggestion: dict[str, Any]) -> None:
    patch = suggestion.get("patch") or {}
    sections = list(doc.get("sections") or [])
    if patch.get("addSection") and patch["addSection"] not in sections:
        sections.append(patch["addSection"])
        doc["sections"] = sections
    if patch.get("append"):
        doc["body"] = str(doc.get("body") or "") + str(patch["append"])
    if patch.get("replace"):
        source, target = patch["replace"]
        doc["body"] = str(doc.get("body") or "").replace(source, target)
    kb = list(doc.get("kb") or [])
    if patch.get("linkKb") and patch["linkKb"] not in kb:
        kb.append(patch["linkKb"])
        doc["kb"] = kb
    if patch.get("touch") or patch.get("append") or patch.get("replace") or patch.get("addSection") or patch.get("linkKb"):
        doc["updatedAt"] = TODAY


def update_kb(workspace: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
    kb_id = str(payload.get("id") or "").strip()
    target = _kb_by_id(workspace, kb_id)
    if not target:
        raise StoreError("知识条目不存在", 404)
    title = str(payload.get("title") or "").strip()
    cat = str(payload.get("cat") or "").strip()
    points = str(payload.get("points") or "").strip()
    if not title:
        raise StoreError("请输入知识标题")
    if not cat:
        raise StoreError("请选择分类")
    if not points:
        raise StoreError("请输入要点")
    target["title"] = title
    target["cat"] = cat
    target["points"] = points
    target["requiredSections"] = [str(item).strip() for item in payload.get("requiredSections") or [] if str(item).strip()]
    target["requiredTerms"] = [str(item).strip() for item in payload.get("requiredTerms") or [] if str(item).strip()]
    target["forbiddenTerms"] = [str(item).strip() for item in payload.get("forbiddenTerms") or [] if str(item).strip()]
    target["appliesToTypes"] = [str(item).strip() for item in payload.get("appliesToTypes") or [] if str(item).strip()]
    scan_all(workspace, record=False)
    log_history(workspace, "编辑知识", f"{kb_id} {title}")
    return workspace


def delete_kb(workspace: dict[str, Any], kb_id: str) -> dict[str, Any]:
    target = _kb_by_id(workspace, kb_id)
    if not target:
        raise StoreError("知识条目不存在", 404)
    workspace["kb"] = [item for item in workspace.get("kb") or [] if item.get("id") != kb_id]
    for doc in workspace.get("docs") or []:
        doc["kb"] = [item for item in doc.get("kb") or [] if item != kb_id]
    scan_all(workspace, record=False)
    log_history(workspace, "删除知识", f"{kb_id} {target.get('title')}")
    return workspace


def next_id(prefix: str, items: list[dict[str, Any]]) -> str:
    numbers = []
    for item in items:
        raw = str(item.get("id") or "")
        if "-" in raw:
            try:
                numbers.append(int(raw.split("-")[1]))
            except ValueError:
                continue
    nxt = (max(numbers) if numbers else 0) + 1
    return f"{prefix}-{nxt:02d}"
