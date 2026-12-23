"""Project lifecycle, technology selection, and app scaffolding."""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from ria.store import (
    DEVELOP_REL,
    StoreError,
    app_file,
    copy_develop_to_release,
    list_release_versions_on_disk,
    prototype_file,
    read_json,
    read_project_text,
    release_index_file,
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
DEFAULT_DEV_STRATEGY = {
    "dailyRounds": 0,
    "mode": "manual",
    "updatedAt": "",
}
RELEASE_VERSION_PREFIX = "V"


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
        project["devStrategy"] = normalize_dev_strategy(project.get("devStrategy"), project["status"])
        project["releases"] = normalize_releases(project.get("releases"), str(project.get("key") or ""))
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
                if normalize_status(str(item.get("status") or "")) != "prototype":
                    raise StoreError("启动研发后不能再改技术选型")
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
        ("java", "logo-generator"): ("java-logo-server.java", "develop/server/src/main/java/ria/app/Server.java"),
        ("java", "doc-kb-manager"): ("java-dockb-server.java", "develop/server/src/main/java/ria/app/Server.java"),
    }
    item = mapping.get((stack, project_key))
    if item:
        return item
    generic = {
        "python": ("generic-python-server.py", "develop/server/app.py"),
        "nodejs": ("generic-nodejs-server.js", "develop/server/server.js"),
        "go": ("generic-go-server.go", "develop/server/main.go"),
        "java": ("generic-java-server.java", "develop/server/src/main/java/ria/app/Server.java"),
    }
    item = generic.get(stack)
    if not item:
        raise StoreError("请选择服务端技术栈")
    return item


def _prototype_app_html(project_key: str) -> str:
    html = prototype_file(project_key).read_text(encoding="utf-8")
    html = html.replace("· 原型", "· 研发应用").replace("原型页", "研发应用")
    return html.replace("业务项目原型", "业务项目研发应用")


def scaffold_app(project: dict[str, Any]) -> str:
    key = str(project.get("key") or "")
    selection = project.get("techSelection") if isinstance(project.get("techSelection"), dict) else {}
    architecture = str(selection.get("architecture") or "")
    if architecture == "bs":
        template = {
            "logo-generator": "logo-generator-app.html",
            "doc-kb-manager": "doc-kb-manager-app.html",
        }.get(key)
        html = _template_text(template) if template else _prototype_app_html(key)
    else:
        html = _prototype_app_html(key)
    write_project_text(key, DEVELOP_REL, html)
    if architecture == "bs":
        stack = str(selection.get("serverStack") or "")
        template_name, target = _server_template(stack, key)
        write_project_text(key, target, _template_text(template_name))
        if stack == "go":
            write_project_text(key, "develop/server/go.mod", f"module {key}-server\n\ngo 1.22\n")
        if stack == "java":
            write_project_text(key, "develop/server/pom.xml", _template_text("java-server-pom.xml"))
        if key == "logo-generator":
            write_project_json(key, "develop/data/logo_history.json", {"records": []})
        if key == "doc-kb-manager":
            from ria.apps.dockb import load_workspace

            load_workspace(persist=True)
    return f"projects/{key}/{DEVELOP_REL}"


def normalize_dev_strategy(strategy: Any, status: str = "prototype") -> dict[str, Any]:
    current = dict(DEFAULT_DEV_STRATEGY)
    if isinstance(strategy, dict):
        try:
            rounds = int(strategy.get("dailyRounds"))
        except (TypeError, ValueError):
            rounds = 0
        if 0 <= rounds <= 100:
            current["dailyRounds"] = rounds
        current["mode"] = "manual" if current["dailyRounds"] == 0 else "auto"
        current["updatedAt"] = str(strategy.get("updatedAt") or "")
    if normalize_status(status) == "prototype" and not isinstance(strategy, dict):
        return dict(DEFAULT_DEV_STRATEGY)
    return current


def parse_daily_rounds(payload: dict[str, Any]) -> int:
    if not isinstance(payload, dict) or "dailyRounds" not in payload:
        raise StoreError("请确认每天研发修改轮次")
    try:
        rounds = int(payload.get("dailyRounds"))
    except (TypeError, ValueError) as exc:
        raise StoreError("每天研发修改轮次须为 0 到 100") from exc
    if rounds < 0 or rounds > 100:
        raise StoreError("每天研发修改轮次须为 0 到 100")
    return rounds


def build_dev_strategy(daily_rounds: int) -> dict[str, Any]:
    return {
        "dailyRounds": daily_rounds,
        "mode": "manual" if daily_rounds == 0 else "auto",
        "updatedAt": date.today().isoformat(),
    }


def normalize_release_version(version: str) -> str:
    value = (version or "").strip().upper()
    if not value.startswith(RELEASE_VERSION_PREFIX) or not value[1:].isdigit() or int(value[1:]) < 1:
        raise StoreError("归档版本不存在", 404)
    return f"{RELEASE_VERSION_PREFIX}{int(value[1:])}"


def normalize_releases(releases: Any, project_key: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    if isinstance(releases, list):
        for item in releases:
            if not isinstance(item, dict):
                continue
            try:
                version = normalize_release_version(str(item.get("version") or ""))
            except StoreError:
                continue
            if version in seen:
                continue
            seen.add(version)
            items.append(
                {
                    "version": version,
                    "path": str(item.get("path") or f"projects/{project_key}/releases/{version}/index.html"),
                    "archivedAt": str(item.get("archivedAt") or ""),
                }
            )
    if project_key:
        for version in list_release_versions_on_disk(project_key):
            if version in seen:
                continue
            seen.add(version)
            items.append(
                {
                    "version": version,
                    "path": f"projects/{project_key}/releases/{version}/index.html",
                    "archivedAt": "",
                }
            )
    items.sort(key=lambda item: int(str(item["version"])[1:]))
    return items


def next_release_version(project: dict[str, Any]) -> str:
    numbers = [int(str(item.get("version") or "V0")[1:]) for item in project.get("releases") or [] if str(item.get("version") or "").startswith("V")]
    key = str(project.get("key") or "")
    if key:
        numbers.extend(int(version[1:]) for version in list_release_versions_on_disk(key))
    next_number = max(numbers) + 1 if numbers else 1
    return f"{RELEASE_VERSION_PREFIX}{next_number}"


def start_development(project_key: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    daily_rounds = parse_daily_rounds(payload or {})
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
        if status in {"developing", "delivered"}:
            raise StoreError("项目已启动研发，不能关闭或重新启动")
        selection = normalize_tech_selection(target.get("techSelection"))
        target["techSelection"] = validate_tech_selection(selection)
        target["status"] = "developing"
        target["startedAt"] = target.get("startedAt") or date.today().isoformat()
        target["updatedAt"] = date.today().isoformat()
        target["devStrategy"] = build_dev_strategy(daily_rounds)
        target["releases"] = normalize_releases(target.get("releases"), project_key)
        target["app"] = scaffold_app(target)
        saved = _save_projects(doc)
        return {"project": get_project(project_key), "projects": saved}


def save_dev_strategy(project_key: str, payload: dict[str, Any]) -> dict[str, Any]:
    daily_rounds = parse_daily_rounds(payload)
    with write_lock():
        doc = _projects_doc()
        found = False
        for item in doc["projects"]:
            if item.get("key") == project_key:
                status = normalize_status(str(item.get("status") or ""))
                if status not in {"developing", "delivered"}:
                    raise StoreError("请先启动研发", 409)
                item["devStrategy"] = build_dev_strategy(daily_rounds)
                item["updatedAt"] = date.today().isoformat()
                found = True
                break
        if not found:
            raise StoreError("归属项目不存在", 404)
        saved = _save_projects(doc)
        return {"project": get_project(project_key), "projects": saved}


def close_version(project_key: str) -> dict[str, Any]:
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
        if status not in {"developing", "delivered"}:
            raise StoreError("请先启动研发", 409)
        target["releases"] = normalize_releases(target.get("releases"), project_key)
        version = next_release_version(target)
        path = copy_develop_to_release(project_key, version)
        target["releases"].append(
            {
                "version": version,
                "path": path,
                "archivedAt": date.today().isoformat(),
            }
        )
        target["updatedAt"] = date.today().isoformat()
        saved = _save_projects(doc)
        return {
            "project": get_project(project_key),
            "projects": saved,
            "release": {"version": version, "path": path},
        }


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


def inject_archive_guard(html: str, version: str) -> str:
    guard = f"""<script>
(function(){{
  var RELEASE = {json.dumps(version)};
  function banner(){{
    if(document.getElementById('ria-archive-banner')) return;
    var bar = document.createElement('div');
    bar.id = 'ria-archive-banner';
    bar.textContent = '归档版本 ' + RELEASE + '，研发代码只读，不允许变更';
    bar.style.cssText = 'position:sticky;top:0;z-index:9999;padding:10px 16px;background:#7c2d12;color:#fff;font:14px/1.5 sans-serif';
    if(document.body) document.body.insertBefore(bar, document.body.firstChild);
  }}
  if(document.readyState === 'loading') document.addEventListener('DOMContentLoaded', banner);
  else banner();
  var rawFetch = window.fetch;
  window.fetch = function(input, init){{
    var method = String((init && init.method) || (input && input.method) || 'GET').toUpperCase();
    if(method !== 'GET' && method !== 'HEAD'){{
      return Promise.resolve(new Response(JSON.stringify({{code:409,message:'归档版本研发代码不允许变更'}}),{{status:409,headers:{{'Content-Type':'application/json'}}}}));
    }}
    var url = typeof input === 'string' ? input : ((input && input.url) || '');
    if(url && url.indexOf('/api/') >= 0){{
      var next = new URL(url, location.href);
      next.searchParams.set('release', RELEASE);
      input = next.href;
    }}
    return rawFetch.call(this, input, init);
  }};
}})();
</script>
"""
    marker = "</body>"
    if marker in html:
        return html.replace(marker, guard + marker, 1)
    return html + guard


def read_release_html(project_key: str, version: str) -> str:
    require_developing(project_key)
    normalized = normalize_release_version(version)
    release_index_file(project_key, normalized)
    html = read_project_text(project_key, f"releases/{normalized}/index.html")
    return inject_archive_guard(html, normalized)


def archive_data_relpath(project_key: str, version: str, live_relative: str) -> str:
    normalized = normalize_release_version(version)
    relative = (live_relative or "").replace("\\", "/").strip()
    if relative.startswith("develop/"):
        relative = relative[len("develop/") :]
    return f"releases/{normalized}/{relative}"
