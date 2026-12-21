"""Count remaining Agent auto-development rounds for started projects."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ria.dev_round import _read_optional_json, analyze_project
from ria.develop import get_project, list_projects, normalize_dev_strategy, normalize_status

AGENT_TRIGGERS = {"poll", "agent"}


def _today() -> str:
    return datetime.now().strftime("%Y-%m-%d")


def _agent_records(project_key: str) -> list[dict[str, Any]]:
    doc = _read_optional_json(
        "data/dev_records.json",
        {"repo": "neuraforge-cn/requirement-increment-analysis", "branch": "app", "records": []},
    )
    today = _today()
    rows = []
    for item in doc.get("records") or []:
        if not isinstance(item, dict):
            continue
        if str(item.get("projectKey") or "") != project_key:
            continue
        if item.get("dryRun"):
            continue
        if str(item.get("trigger") or "") not in AGENT_TRIGGERS:
            continue
        if str(item.get("createdAt") or "") != today:
            continue
        rows.append(item)
    return rows


def project_round_state(project: dict[str, Any]) -> dict[str, Any]:
    key = str(project.get("key") or "")
    status = normalize_status(str(project.get("status") or ""))
    strategy = normalize_dev_strategy(project.get("devStrategy"), status)
    daily_rounds = int(strategy.get("dailyRounds") or 0)
    today_count = len(_agent_records(key)) if key else 0
    remaining = max(daily_rounds - today_count, 0)
    state = {
        "key": key,
        "name": project.get("name") or key,
        "status": status,
        "dailyRounds": daily_rounds,
        "mode": strategy.get("mode") or "manual",
        "todayCount": today_count,
        "remaining": remaining,
        "skip": False,
        "reason": "",
        "executor": "agent",
    }
    if status != "developing":
        state["skip"] = True
        state["remaining"] = 0
        state["reason"] = "not-developing"
        return state
    if daily_rounds <= 0:
        state["skip"] = True
        state["remaining"] = 0
        state["reason"] = "dailyRounds=0"
        return state
    if remaining <= 0:
        state["reason"] = "quota-reached"
        return state
    state["reason"] = "remaining"
    return state


def poll_snapshot() -> dict[str, Any]:
    projects = []
    for item in list_projects():
        if normalize_status(str(item.get("status") or "")) != "developing":
            continue
        projects.append(project_round_state(item))
    pending = [item for item in projects if int(item.get("remaining") or 0) > 0]
    return {
        "executor": "agent",
        "projects": projects,
        "pending": pending,
    }


def poll_once(project_key: str = "") -> dict[str, Any]:
    started = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    pending = []
    skipped = []
    done = []
    for project in list_projects():
        key = str(project.get("key") or "")
        if project_key and key != project_key:
            continue
        if normalize_status(str(project.get("status") or "")) != "developing":
            continue
        state = project_round_state(project)
        if state["skip"]:
            skipped.append(state)
            continue
        if int(state.get("remaining") or 0) <= 0:
            done.append(state)
            continue
        analysis = analyze_project(get_project(key))
        pending.append(
            {
                **state,
                "analysis": {
                    "unimplementedCount": len(analysis.get("unimplementedRequirements") or []),
                    "missingIds": analysis.get("missingIds") or [],
                    "missingViews": analysis.get("missingViews") or [],
                    "bugs": analysis.get("bugs") or [],
                    "requirements": analysis.get("requirements") or [],
                },
            }
        )
    return {
        "startedAt": started,
        "finishedAt": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "executor": "agent",
        "pending": pending,
        "skipped": skipped,
        "done": done,
        "message": "每天轮次是当天自动开发次数。Agent 开发完一轮后立即开始下一轮，直到剩余轮次为 0。管理台不判断到期。",
    }
