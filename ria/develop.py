"""Project lifecycle, technology selection, and app scaffolding."""

from __future__ import annotations

from datetime import date
from typing import Any

from ria.store import (
    DEVELOP_REL,
    StoreError,
    app_file,
    prototype_file,
    read_json,
    write_internal_json,
    write_lock,
    write_project_json,
    write_project_text,
)

DEFAULT_TECH_SELECTION = {
    "architecture": "static",
    "frontend": "native-js",
    "serverStack": "",
    "note": "",
    "selectedAt": "",
}
PROJECT_STATUSES = {"prototype", "developing", "delivered"}
STATUS_LABELS = {
    "prototype": "原型阶段",
    "developing": "启动研发",
    "delivered": "已交付",
    "active": "原型阶段",
}
TEMPLATE_DIR_NAME = "templates"


def normalize_status(status: str) -> str:
    value = (status or "").strip() or "prototype"
    if value == "active":
        return "prototype"
    if value not in PROJECT_STATUSES:
        return "prototype"
    return value


def tech_catalog() -> dict[str, Any]:
    return read_json("data/tech_catalog.json")


def _catalog_ids(catalog: dict[str, Any], field: str) -> set[str]:
    return {str(item.get("id")) for item in catalog.get(field) or [] if isinstance(item, dict)}


def default_tech_selection() -> dict[str, Any]:
    return dict(DEFAULT_TECH_SELECTION)


def normalize_tech_selection(selection: Any) -> dict[str, Any]:
    if isinstance(selection, dict) and str(selection.get("architecture") or "").strip():
        current = dict(selection)
        current.setdefault("frontend", "native-js")
        if str(current.get("architecture") or "") == "static":
            current["serverStack"] = ""
        current.setdefault("serverStack", "")
        current.setdefault("note", "")
        current.setdefault("selectedAt", "")
        return current
    return default_tech_selection()


def _projects_doc() -> dict[str, Any]:
    doc = read_json("data/projects.json")
    if not isinstance(doc, dict):
        raise StoreError("数据文件无法解析")
    projects = []
    for item in doc.get("projects") or []:
        if not isinstance(item, dict):
            continue
        project = dict(item)
        project["status"] = normalize_status(str(project.get("status") or ""))
        project["techSelection"] = normalize_tech_selection(project.get("techSelection"))
        project.setdefault("app", "")
        project.setdefault("startedAt", "")
        projects.append(project)
    doc["projects"] = projects
    return doc


def list_projects() -> list[dict[str, Any]]:
    return list(_projects_doc().get("projects") or [])


def get_project(project_key: str) -> dict[str, Any]:
    key = (project_key or "").strip()
    for item in list_projects():
        if item.get("key") == key:
            return item
    raise StoreError("归属项目不存在", 404)


def _save_projects(doc: dict[str, Any]) -> dict[str, Any]:
    written = write_internal_json("data/projects.json", doc)
    return written["content"]


def validate_tech_selection(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise StoreError("请完成技术选型")
    catalog = tech_catalog()
    architecture = str(payload.get("architecture") or "").strip()
    frontend = str(payload.get("frontend") or "native-js").strip() or "native-js"
    server_stack = str(payload.get("serverStack") or "").strip()
    forbidden = {str(item).strip().lower() for item in catalog.get("forbiddenFrontend") or []}
    if architecture not in _catalog_ids(catalog, "architecture"):
        raise StoreError("请选择静态站点或 BS 架构")
    if frontend.lower() in forbidden or "node_modules" in frontend.lower():
        raise StoreError("禁止使用需要 node_modules 依赖的前端语言")
    if frontend not in _catalog_ids(catalog, "frontend"):
        raise StoreError("前端仅允许原生 HTML/JS，禁止需要 node_modules 的技术")
    if architecture == "static":
        server_stack = ""
    elif server_stack not in _catalog_ids(catalog, "serverStack"):
        raise StoreError("请选择服务端技术栈")
    return {
        "architecture": architecture,
        "frontend": frontend,
        "serverStack": server_stack,
        "note": str(payload.get("note") or "").strip(),
        "selectedAt": date.today().isoformat(),
    }


def save_tech_selection(project_key: str, payload: dict[str, Any]) -> dict[str, Any]:
    with write_lock():
        doc = _projects_doc()
        selection = validate_tech_selection(payload)
        found = False
        for item in doc["projects"]:
            if item.get("key") == project_key:
                if normalize_status(str(item.get("status") or "")) == "delivered":
                    raise StoreError("已交付项目不能再改技术选型")
                item["techSelection"] = selection
                item["updatedAt"] = date.today().isoformat()
                found = True
                break
        if not found:
            raise StoreError("归属项目不存在", 404)
        saved = _save_projects(doc)
        return {"project": get_project(project_key), "projects": saved}


def _template_text(name: str) -> str:
    from ria.store import ROOT

    path = ROOT / "ria" / TEMPLATE_DIR_NAME / name
    if not path.is_file():
        raise StoreError("研发应用模板不存在", 500)
    return path.read_text(encoding="utf-8")


def _server_template(stack: str, project_key: str) -> tuple[str, str]:
    mapping = {
        ("python", "logo-generator"): ("python-logo-server.py", "develop/server/app.py"),
        ("python", "doc-kb-manager"): ("python-dockb-server.py", "develop/server/app.py"),
        ("nodejs", "logo-generator"): ("nodejs-logo-server.js", "develop/server/server.js"),
        ("nodejs", "doc-kb-manager"): ("nodejs-dockb-server.js", "develop/server/server.js"),
        ("go", "logo-generator"): ("go-logo-server.go", "develop/server/main.go"),
        ("go", "doc-kb-manager"): ("go-dockb-server.go", "develop/server/main.go"),
    }
    item = mapping.get((stack, project_key))
    if not item:
        raise StoreError("当前项目尚未提供对应服务端模板")
    return item


def scaffold_app(project: dict[str, Any]) -> str:
    key = str(project.get("key") or "")
    selection = project.get("techSelection") if isinstance(project.get("techSelection"), dict) else {}
    architecture = str(selection.get("architecture") or "")
    if architecture == "bs":
        template = {
            "logo-generator": "logo-generator-app.html",
            "doc-kb-manager": "doc-kb-manager-app.html",
        }.get(key)
        if not template:
            raise StoreError("当前项目尚未提供对应研发模板")
        html = _template_text(template)
    else:
        html = prototype_file(key).read_text(encoding="utf-8")
        html = html.replace("· 原型", "· 研发应用").replace("原型页", "研发应用")
        html = html.replace("业务项目原型", "业务项目研发应用")
    write_project_text(key, DEVELOP_REL, html)
    if architecture == "bs":
        stack = str(selection.get("serverStack") or "")
        template_name, target = _server_template(stack, key)
        write_project_text(key, target, _template_text(template_name))
        if stack == "go":
            write_project_text(key, "develop/server/go.mod", f"module {key}-server\n\ngo 1.22\n")
        if key == "logo-generator":
            write_project_json(key, "develop/data/logo_history.json", {"records": []})
        if key == "doc-kb-manager":
            from ria.apps.dockb import load_workspace

            load_workspace(persist=True)
    return f"projects/{key}/{DEVELOP_REL}"


def start_development(project_key: str) -> dict[str, Any]:
    with write_lock():
        doc = _projects_doc()
        target = None
        for item in doc["projects"]:
            if item.get("key") == project_key:
                target = item
                break
        if target is None:
            raise StoreError("归属项目不存在", 404)
        status = normalize_status(str(target.get("status") or ""))
        if status == "delivered":
            raise StoreError("已交付项目不能重新启动研发")
        selection = normalize_tech_selection(target.get("techSelection"))
        target["techSelection"] = validate_tech_selection(selection)
        target["status"] = "developing"
        target["startedAt"] = target.get("startedAt") or date.today().isoformat()
        target["updatedAt"] = date.today().isoformat()
        target["app"] = scaffold_app(target)
        saved = _save_projects(doc)
        return {"project": get_project(project_key), "projects": saved}


def require_developing(project_key: str) -> dict[str, Any]:
    project = get_project(project_key)
    if normalize_status(str(project.get("status") or "")) not in {"developing", "delivered"}:
        raise StoreError("请先启动研发", 409)
    if not project.get("app"):
        raise StoreError("研发应用尚未生成", 404)
    return project


def read_app_html(project_key: str) -> str:
    require_developing(project_key)
    return app_file(project_key).read_text(encoding="utf-8")
