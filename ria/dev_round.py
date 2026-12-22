"""Scan developing projects, analyze prototype gaps, and implement app code."""

from __future__ import annotations

import ast
import re
from datetime import datetime
from typing import Any

from ria.dev_lock import require_project_lock
from ria.develop import list_projects, normalize_dev_strategy, normalize_status
from ria.store import (
    ROOT,
    StoreError,
    read_json,
    read_project_text,
    write_internal_json,
    write_lock,
    write_project_text,
)

ID_RE = re.compile(r"""id=["']([^"']+)["']""")
VIEW_RE = re.compile(r"""data-view=["']([^"']+)["']""")
JS_ID_RE = re.compile(r"""(?:\$\(|getElementById\()["']([^"']+)["']""")
API_RE = re.compile(r"""['"]([^'"]*api/[^'"]+)['"]""")
FEATURE_LABELS = {
    "f-status": "文档状态筛选",
    "f-type": "文档类型筛选",
    "btn-reset-docs": "文档筛选重置",
    "count-badge": "文档数量统计",
    "kb-search": "知识标题检索",
    "kb-cat-filter": "知识分类筛选",
    "btn-reset-kb": "知识筛选重置",
    "doc-mask": "文档详情弹窗",
    "modal-body": "文档正文",
    "modal-suggest": "详情内建议采纳",
    "modal-kb": "详情内关联知识",
    "form-mask": "新增/编辑表单弹窗",
    "doc-kb-checks": "文档关联知识勾选",
    "kb-sections": "知识必备章节",
    "kb-terms": "知识必备术语",
    "kb-forbidden": "知识禁用术语",
    "kb-types": "知识适用类型",
    "confirm-mask": "删除确认框",
    "toast": "操作结果提示",
}


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _read_optional_json(path: str, fallback: dict[str, Any]) -> dict[str, Any]:
    try:
        payload = read_json(path)
    except StoreError:
        return dict(fallback)
    return payload if isinstance(payload, dict) else dict(fallback)


def _next_id(prefix: str, items: list[dict[str, Any]]) -> str:
    numbers = []
    for item in items:
        raw = str(item.get("id") or "")
        if raw.startswith(prefix):
            try:
                numbers.append(int(raw.split("-")[-1]))
            except ValueError:
                continue
    return f"{prefix}{(max(numbers) if numbers else 0) + 1:03d}"


def project_requirements(project_key: str) -> list[dict[str, Any]]:
    records = list((_read_optional_json("data/records.json", {"records": []}).get("records") or []))
    manual = list((_read_optional_json("data/manual_increments.json", {"records": []}).get("records") or []))
    rows = []
    for item in records + manual:
        if isinstance(item, dict) and str(item.get("projectKey") or "") == project_key:
            rows.append(item)
    return rows


def _markup_only(html: str) -> str:
    return re.sub(r"<script\b[^>]*>.*?</script>", "", html or "", flags=re.I | re.S)


def extract_features(html: str) -> dict[str, list[str]]:
    markup = _markup_only(html)
    ids = [item for item in ID_RE.findall(markup) if item and "${" not in item and "{" not in item]
    return {
        "ids": sorted(set(ids)),
        "views": sorted(set(VIEW_RE.findall(markup))),
    }


def _feature_name(feature_id: str) -> str:
    return FEATURE_LABELS.get(feature_id) or feature_id


def analyze_project(project: dict[str, Any]) -> dict[str, Any]:
    key = str(project.get("key") or "")
    prototype_html = read_project_text(key, "prototype/index.html")
    try:
        develop_html = read_project_text(key, "develop/index.html")
    except StoreError:
        develop_html = ""
    proto = extract_features(prototype_html)
    develop = extract_features(develop_html)
    missing_ids = [item for item in proto["ids"] if item not in develop["ids"]]
    missing_views = [item for item in proto["views"] if item not in develop["views"]]
    requirements = []
    unimplemented = []
    for item in project_requirements(key):
        row = {
            "id": item.get("id"),
            "rawReq": item.get("rawReq"),
            "status": item.get("status"),
            "implemented": not missing_ids and not missing_views and bool(develop_html),
            "missingFeatures": [_feature_name(fid) for fid in missing_ids],
        }
        requirements.append(row)
        if not row["implemented"]:
            unimplemented.append(row)
    bugs = detect_bugs(project, develop_html, missing_ids, missing_views)
    return {
        "projectKey": key,
        "projectName": project.get("name") or key,
        "status": normalize_status(str(project.get("status") or "")),
        "requirements": requirements,
        "unimplementedRequirements": unimplemented,
        "prototypeFeatures": proto,
        "developFeatures": develop,
        "missingIds": missing_ids,
        "missingViews": missing_views,
        "bugs": bugs,
    }


def detect_bugs(
    project: dict[str, Any],
    develop_html: str,
    missing_ids: list[str],
    missing_views: list[str],
) -> list[dict[str, Any]]:
    key = str(project.get("key") or "")
    bugs: list[dict[str, Any]] = []
    if not develop_html:
        bugs.append({"title": "研发应用入口缺失", "detail": f"projects/{key}/develop/index.html 不存在"})
        return bugs
    html_ids = set(extract_features(develop_html)["ids"])
    for js_id in sorted(set(JS_ID_RE.findall(develop_html))):
        if js_id not in html_ids:
            bugs.append({"title": f"脚本引用了不存在的控件 {js_id}", "detail": "研发页脚本与页面结构不一致"})
    selection = project.get("techSelection") if isinstance(project.get("techSelection"), dict) else {}
    if str(selection.get("architecture") or "") == "bs":
        stack = str(selection.get("serverStack") or "python")
        server_rel = {
            "python": "develop/server/app.py",
            "nodejs": "develop/server/server.js",
            "go": "develop/server/main.go",
            "java": "develop/server/src/main/java/ria/app/Server.java",
        }.get(stack, "develop/server/app.py")
        try:
            server_text = read_project_text(key, server_rel)
        except StoreError:
            bugs.append({"title": "服务端代码缺失", "detail": server_rel})
            server_text = ""
        if stack == "python" and server_text:
            try:
                ast.parse(server_text)
            except SyntaxError as exc:
                bugs.append({"title": "服务端语法错误", "detail": str(exc)})
        for api_path in sorted(set(API_RE.findall(develop_html))):
            marker = api_path.split("api/", 1)[-1]
            hosted = (ROOT / "ria" / "main.py").read_text(encoding="utf-8")
            if marker and marker not in hosted and marker not in server_text:
                bugs.append({"title": f"接口未接通 {api_path}", "detail": "研发页调用的接口在托管服务或项目服务端中不存在"})
        if key == "doc-kb-manager":
            hosted = (ROOT / "ria" / "main.py").read_text(encoding="utf-8")
            if "kb/update" not in hosted or "kb/delete" not in hosted:
                bugs.append({"title": "知识编辑或删除接口缺失", "detail": "原型支持编辑和删除知识，研发应用尚未接通对应接口"})
            if server_text and ("kb/update" not in server_text or "kb/delete" not in server_text):
                bugs.append({"title": "项目服务端缺少知识编辑或删除", "detail": "develop/server 尚未实现原型中的知识维护能力"})
    for feature_id in missing_ids:
        bugs.append(
            {
                "title": f"原型能力未落地：{_feature_name(feature_id)}",
                "detail": f"原型包含 #{feature_id}，研发应用尚未实现",
            }
        )
    for view in missing_views:
        bugs.append({"title": f"原型页签未落地：{view}", "detail": f"研发应用缺少 data-view={view}"})
    return bugs


def _copy_template(name: str) -> str:
    path = ROOT / "ria" / "templates" / name
    if not path.is_file():
        raise StoreError(f"研发模板不存在：{name}")
    return path.read_text(encoding="utf-8")


def implement_project(project: dict[str, Any], analysis: dict[str, Any]) -> list[dict[str, Any]]:
    key = str(project.get("key") or "")
    selection = project.get("techSelection") if isinstance(project.get("techSelection"), dict) else {}
    architecture = str(selection.get("architecture") or "static")
    stack = str(selection.get("serverStack") or "")
    actions: list[dict[str, Any]] = []
    files: list[str] = []

    if architecture != "bs":
        html = read_project_text(key, "prototype/index.html")
        html = html.replace("· 原型", "· 研发应用").replace("原型页", "研发应用").replace("业务项目原型", "业务项目研发应用")
        write_project_text(key, "develop/index.html", html)
        files.append(f"projects/{key}/develop/index.html")
        actions.append(
            {
                "kind": "requirement",
                "title": "按原型同步静态研发页",
                "status": "implemented",
                "detail": "静态站点按当前原型重写研发应用入口",
                "files": files,
            }
        )
        return actions

    if key == "doc-kb-manager":
        write_project_text(key, "develop/index.html", _copy_template("doc-kb-manager-app.html"))
        files.append(f"projects/{key}/develop/index.html")
        server_map = {
            "python": ("python-dockb-server.py", "develop/server/app.py"),
            "nodejs": ("nodejs-dockb-server.js", "develop/server/server.js"),
            "go": ("go-dockb-server.go", "develop/server/main.go"),
            "java": ("java-dockb-server.java", "develop/server/src/main/java/ria/app/Server.java"),
        }
        template_name, target = server_map.get(stack, server_map["python"])
        write_project_text(key, target, _copy_template(template_name))
        files.append(f"projects/{key}/{target}")
        actions.append(
            {
                "kind": "requirement",
                "title": "按原型补齐文档知识研发应用",
                "status": "implemented",
                "detail": "补齐筛选、详情、知识编辑删除、表单校验与关联维护，并接通服务端接口",
                "files": files,
            }
        )
        return actions

    if key == "logo-generator":
        write_project_text(key, "develop/index.html", _copy_template("logo-generator-app.html"))
        files.append(f"projects/{key}/develop/index.html")
        actions.append(
            {
                "kind": "requirement",
                "title": "按原型同步 Logo 研发应用",
                "status": "implemented",
                "detail": "按当前研发模板回写 Logo 应用页",
                "files": files,
            }
        )
        return actions

    actions.append(
        {
            "kind": "requirement",
            "title": "暂无该项目的自动实现器",
            "status": "skipped",
            "detail": "已记录缺口，需补充项目实现器后再开发",
            "files": [],
        }
    )
    return actions


def _upsert_bugs(project_key: str, analysis: dict[str, Any], resolved: bool) -> list[dict[str, Any]]:
    doc = _read_optional_json(
        "data/dev_bugs.json",
        {"repo": "neuraforge-cn/requirement-increment-analysis", "branch": "app", "bugs": []},
    )
    bugs = [item for item in doc.get("bugs") or [] if isinstance(item, dict)]
    existing = {(item.get("projectKey"), item.get("title")): item for item in bugs}
    now = _now()
    current_titles = {item.get("title") for item in analysis.get("bugs") or []}
    for item in analysis.get("bugs") or []:
        key = (project_key, item.get("title"))
        row = existing.get(key)
        if row:
            row["detail"] = item.get("detail") or row.get("detail")
            row["status"] = "resolved" if resolved else "open"
            row["updatedAt"] = now
            if resolved:
                row["resolvedAt"] = now
        else:
            bugs.append(
                {
                    "id": _next_id("BUG-", bugs),
                    "projectKey": project_key,
                    "title": item.get("title"),
                    "detail": item.get("detail"),
                    "status": "resolved" if resolved else "open",
                    "source": "analysis",
                    "foundAt": now,
                    "updatedAt": now,
                    "resolvedAt": now if resolved else "",
                }
            )
    if resolved:
        for item in bugs:
            if item.get("projectKey") == project_key and item.get("status") == "open" and item.get("title") not in current_titles:
                item["status"] = "resolved"
                item["resolvedAt"] = now
                item["updatedAt"] = now
    doc["bugs"] = bugs
    write_internal_json("data/dev_bugs.json", doc)
    return [item for item in bugs if item.get("projectKey") == project_key]


def record_agent_round(project_key: str, holder: str = "", lock_checked: bool = False) -> dict[str, Any]:
    key = (project_key or "").strip()
    if not key:
        raise StoreError("请指定要记录的项目")
    if not lock_checked:
        require_project_lock(key, holder)
    return run_dev_round(
        project_key=key,
        dry_run=True,
        trigger="agent",
        respect_strategy=False,
        agent_record=True,
        holder=holder,
        lock_checked=True,
    )


def run_dev_round(
    project_key: str = "",
    dry_run: bool = False,
    trigger: str = "script",
    respect_strategy: bool = False,
    agent_record: bool = False,
    holder: str = "",
    lock_checked: bool = False,
) -> dict[str, Any]:
    started = _now()
    key = (project_key or "").strip()
    if not key:
        raise StoreError("请传入项目 key，一次只处理一个项目")
    if (not dry_run or agent_record) and not lock_checked:
        require_project_lock(key, holder)
    developing = [
        item
        for item in list_projects()
        if normalize_status(str(item.get("status") or "")) == "developing"
        and item.get("key") == key
    ]
    rounds = []
    skipped = []
    with write_lock():
        records_doc = _read_optional_json(
            "data/dev_records.json",
            {"repo": "neuraforge-cn/requirement-increment-analysis", "branch": "app", "records": []},
        )
        records = [item for item in records_doc.get("records") or [] if isinstance(item, dict)]
        for project in developing:
            strategy = normalize_dev_strategy(project.get("devStrategy"), str(project.get("status") or ""))
            if respect_strategy and int(strategy.get("dailyRounds") or 0) <= 0:
                skipped.append(
                    {
                        "projectKey": project.get("key"),
                        "projectName": project.get("name"),
                        "reason": "dailyRounds=0",
                        "strategy": strategy,
                    }
                )
                continue
            analysis = analyze_project(project)
            actions: list[dict[str, Any]] = []
            if agent_record:
                actions.append(
                    {
                        "kind": "agent",
                        "title": "Agent 已按指定完成研发",
                        "status": "recorded",
                        "detail": "编码仅在收到该项目的明确指定并领取研发锁后执行，本记录只回写扫描结果",
                        "files": [],
                    }
                )
            elif dry_run:
                actions.append(
                    {
                        "kind": "scan",
                        "title": "仅扫描未改代码",
                        "status": "skipped",
                        "detail": "dry-run 只分析需求、原型与研发实现情况",
                        "files": [],
                    }
                )
            elif analysis["unimplementedRequirements"] or analysis["bugs"]:
                actions = implement_project(project, analysis)
                analysis = analyze_project(project)
            else:
                actions.append(
                    {
                        "kind": "scan",
                        "title": "无需开发",
                        "status": "noop",
                        "detail": "需求与原型能力已在研发应用中落地，未发现未解决缺陷",
                        "files": [],
                    }
                )
            remaining_bugs = analysis.get("bugs") or []
            _upsert_bugs(
                str(project.get("key") or ""),
                analysis,
                resolved=not remaining_bugs and (agent_record or not dry_run),
            )
            result = "noop"
            if agent_record:
                result = "completed" if not remaining_bugs and not analysis.get("unimplementedRequirements") else "partial"
            elif dry_run:
                result = "scanned"
            elif remaining_bugs or analysis.get("unimplementedRequirements"):
                result = "partial"
            elif any(item.get("status") == "implemented" for item in actions):
                result = "completed"
            record = {
                "id": _next_id("DEV-", records),
                "projectKey": project.get("key"),
                "projectName": project.get("name"),
                "startedAt": started,
                "finishedAt": _now(),
                "createdAt": _today(),
                "trigger": trigger or "script",
                "dryRun": False if agent_record else dry_run,
                "strategy": strategy,
                "scan": {
                    "requirementCount": len(analysis.get("requirements") or []),
                    "unimplementedCount": len(analysis.get("unimplementedRequirements") or []),
                    "missingIds": analysis.get("missingIds") or [],
                    "missingViews": analysis.get("missingViews") or [],
                    "bugs": analysis.get("bugs") or [],
                    "requirements": analysis.get("requirements") or [],
                },
                "actions": actions,
                "result": result,
                "summary": _summary(project, analysis, actions, result),
            }
            records.append(record)
            rounds.append(record)
        records_doc["records"] = records
        write_internal_json("data/dev_records.json", records_doc)
    compiled_publish = None
    if not dry_run:
        from ria.publish import publish_compiled_after_dev

        compiled_publish = publish_compiled_after_dev(key, f"{key} 开发完成后单独发布")
    payload = {
        "startedAt": started,
        "finishedAt": _now(),
        "projectCount": len(developing),
        "projects": [item.get("key") for item in developing],
        "skipped": skipped,
        "rounds": rounds,
    }
    if compiled_publish and compiled_publish.get("needed"):
        payload["compiledPublish"] = compiled_publish
    return payload


def _summary(project: dict[str, Any], analysis: dict[str, Any], actions: list[dict[str, Any]], result: str) -> str:
    name = project.get("name") or project.get("key")
    missing = len(analysis.get("missingIds") or [])
    bugs = len(analysis.get("bugs") or [])
    implemented = sum(1 for item in actions if item.get("status") == "implemented")
    if result == "scanned":
        return f"{name} 已完成扫描：未实现能力 {missing} 项，缺陷 {bugs} 项。"
    if result == "noop":
        return f"{name} 本轮无需开发。"
    if result == "completed":
        return f"{name} 已完成 {implemented} 项应用开发，复查后缺口已关闭。"
    return f"{name} 已执行开发，仍有未实现能力 {missing} 项、缺陷 {bugs} 项。"
