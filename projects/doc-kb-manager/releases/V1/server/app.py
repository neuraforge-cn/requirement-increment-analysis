"""Doc KB BS server. Python standard library only."""

from __future__ import annotations

import json
import os
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "index.html"
DATA = ROOT / "data" / "workspace.json"
TODAY = date.today().isoformat()


def seed_workspace():
    return {
        "docs": [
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
                "suggestions": [],
                "status": "fresh",
            }
        ],
        "kb": [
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
            }
        ],
        "history": [],
        "lastScanAt": "",
    }


def save_workspace(workspace):
    DATA.parent.mkdir(parents=True, exist_ok=True)
    DATA.write_text(json.dumps(workspace, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return workspace


def load_workspace():
    if DATA.is_file():
        return json.loads(DATA.read_text(encoding="utf-8"))
    return save_workspace(seed_workspace())


def next_id(prefix, items):
    numbers = []
    for item in items:
        value = str(item.get("id") or "")
        if value.startswith(prefix + "-"):
            try:
                numbers.append(int(value.split("-", 1)[1]))
            except ValueError:
                pass
    return f"{prefix}-{(max(numbers) if numbers else 0) + 1:02d}"


def scan_doc(doc, kb_items):
    suggestions = []
    body = str(doc.get("body") or "")
    sections = set(doc.get("sections") or [])
    linked = set(doc.get("kb") or [])
    for kb in kb_items:
        applies = kb.get("appliesToTypes") or []
        if applies and doc.get("type") not in applies:
            continue
        for section in kb.get("requiredSections") or []:
            if section not in sections:
                suggestions.append({"title": f"补充章节：{section}", "desc": f"按知识「{kb.get('title')}」补齐章节 {section}。", "patch": {"sections": list(sections | {section})}})
        for term in kb.get("requiredTerms") or []:
            if term not in body:
                suggestions.append({"title": f"补齐术语：{term}", "desc": f"正文缺少必备术语 {term}。", "patch": {"body": body + f"\n{term}"}})
        for term in kb.get("forbiddenTerms") or []:
            if term and term in body:
                suggestions.append({"title": f"替换禁用术语：{term}", "desc": f"正文出现禁用术语 {term}。", "patch": {"body": body.replace(term, (kb.get("canonical") or {}).get(term, ""))}})
        if kb.get("id") not in linked:
            suggestions.append({"title": f"补齐关联：{kb.get('title')}", "desc": "文档尚未关联对应知识条目。", "patch": {"kb": list(linked | {kb.get('id')})}})
    doc["suggestions"] = suggestions
    doc["status"] = "review" if suggestions else "fresh"
    return doc


def scan_all(workspace):
    for doc in workspace.get("docs") or []:
        scan_doc(doc, workspace.get("kb") or [])
    workspace["lastScanAt"] = TODAY
    workspace.setdefault("history", []).insert(0, {"at": TODAY, "action": "扫描", "detail": "按知识库扫描优化"})
    return save_workspace(workspace)


class Handler(BaseHTTPRequestHandler):
    def _json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        return json.loads(raw.decode("utf-8") or "{}")

    def do_GET(self):
        path = urlparse(self.path).path
        if path in {"/", "/index.html", "/develop", "/develop/", "/app", "/app/"}:
            data = APP.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if path.endswith("/api/dockb/workspace"):
            self._json({"code": 0, "message": "ok", "data": load_workspace()})
            return
        self._json({"code": 404, "message": "页面不存在"}, 404)

    def do_POST(self):
        path = urlparse(self.path).path
        try:
            payload = self._read_json() if path.endswith(("/adopt", "/docs", "/kb", "/kb/update", "/kb/delete")) else {}
        except json.JSONDecodeError:
            self._json({"code": 422, "message": "请求参数不正确"}, 422)
            return
        workspace = load_workspace()
        if path.endswith("/api/dockb/scan"):
            self._json({"code": 0, "message": "ok", "data": scan_all(workspace)})
            return
        if path.endswith("/api/dockb/adopt"):
            doc_id = str(payload.get("docId") or "")
            title = str(payload.get("title") or "")
            target = next((item for item in workspace.get("docs") or [] if item.get("id") == doc_id), None)
            if not target:
                self._json({"code": 404, "message": "文档不存在"}, 404)
                return
            suggestion = next((item for item in target.get("suggestions") or [] if item.get("title") == title), None)
            if not suggestion:
                self._json({"code": 404, "message": "建议不存在"}, 404)
                return
            patch = suggestion.get("patch") or {}
            target.update({key: value for key, value in patch.items() if value is not None})
            scan_doc(target, workspace.get("kb") or [])
            workspace.setdefault("history", []).insert(0, {"at": TODAY, "action": "采纳", "detail": f"{target.get('title')}：{title}"})
            self._json({"code": 0, "message": "ok", "data": save_workspace(workspace)})
            return
        if path.endswith("/api/dockb/docs"):
            title = str(payload.get("title") or "").strip()
            doc_type = str(payload.get("type") or "").strip()
            if not title:
                self._json({"code": 422, "message": "请输入文档名称"}, 422)
                return
            if not doc_type:
                self._json({"code": 422, "message": "请选择类型"}, 422)
                return
            workspace.setdefault("docs", []).append(
                {
                    "id": next_id("DOC", workspace.get("docs") or []),
                    "type": doc_type,
                    "title": title,
                    "owner": str(payload.get("owner") or "研发效能组"),
                    "desc": str(payload.get("desc") or "").strip(),
                    "updatedAt": TODAY,
                    "kb": payload.get("kb") if isinstance(payload.get("kb"), list) else [],
                    "sections": [],
                    "body": str(payload.get("body") or "").strip(),
                    "suggestions": [],
                    "status": "review",
                }
            )
            scan_all(workspace)
            self._json({"code": 0, "message": "ok", "data": load_workspace()})
            return
        if path.endswith("/api/dockb/kb"):
            title = str(payload.get("title") or "").strip()
            if not title:
                self._json({"code": 422, "message": "请输入知识标题"}, 422)
                return
            workspace.setdefault("kb", []).append(
                {
                    "id": next_id("KB", workspace.get("kb") or []),
                    "cat": str(payload.get("cat") or "").strip() or "协同规范",
                    "title": title,
                    "points": str(payload.get("points") or "").strip(),
                    "requiredSections": [],
                    "requiredTerms": [],
                    "forbiddenTerms": [],
                    "canonical": {},
                    "appliesToTypes": [],
                }
            )
            scan_all(workspace)
            self._json({"code": 0, "message": "ok", "data": load_workspace()})
            return
        if path.endswith("/api/dockb/kb/update"):
            kb_id = str(payload.get("id") or "").strip()
            target = next((item for item in workspace.get("kb") or [] if item.get("id") == kb_id), None)
            if not target:
                self._json({"code": 404, "message": "知识条目不存在"}, 404)
                return
            title = str(payload.get("title") or "").strip()
            if not title:
                self._json({"code": 422, "message": "请输入知识标题"}, 422)
                return
            target["title"] = title
            target["cat"] = str(payload.get("cat") or "").strip() or target.get("cat")
            target["points"] = str(payload.get("points") or "").strip()
            target["requiredSections"] = payload.get("requiredSections") if isinstance(payload.get("requiredSections"), list) else []
            target["requiredTerms"] = payload.get("requiredTerms") if isinstance(payload.get("requiredTerms"), list) else []
            target["forbiddenTerms"] = payload.get("forbiddenTerms") if isinstance(payload.get("forbiddenTerms"), list) else []
            target["appliesToTypes"] = payload.get("appliesToTypes") if isinstance(payload.get("appliesToTypes"), list) else []
            workspace.setdefault("history", []).insert(0, {"at": TODAY, "action": "编辑知识", "detail": f"{kb_id} {title}"})
            scan_all(workspace)
            self._json({"code": 0, "message": "ok", "data": load_workspace()})
            return
        if path.endswith("/api/dockb/kb/delete"):
            kb_id = str(payload.get("id") or "").strip()
            target = next((item for item in workspace.get("kb") or [] if item.get("id") == kb_id), None)
            if not target:
                self._json({"code": 404, "message": "知识条目不存在"}, 404)
                return
            workspace["kb"] = [item for item in workspace.get("kb") or [] if item.get("id") != kb_id]
            for doc in workspace.get("docs") or []:
                doc["kb"] = [item for item in doc.get("kb") or [] if item != kb_id]
            workspace.setdefault("history", []).insert(0, {"at": TODAY, "action": "删除知识", "detail": f"{kb_id} {target.get('title')}"})
            scan_all(workspace)
            self._json({"code": 0, "message": "ok", "data": load_workspace()})
            return
        self._json({"code": 404, "message": "页面不存在"}, 404)


if __name__ == "__main__":
    port = int(os.environ.get("PORT") or "8080")
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
