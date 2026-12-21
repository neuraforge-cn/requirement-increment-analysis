"""Decide which started projects are due for Agent development rounds."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ria.dev_round import _read_optional_json, analyze_project
from ria.develop import get_project, list_projects, normalize_dev_strategy, normalize_status

SECONDS_PER_DAY = 86400
AGENT_TRIGGERS = {"poll", "agent"}


def _now() -> datetime:
    return datetime.now()


def _today() -> str:
    return _now().strftime("%Y-%m-%d")


def _parse_time(value: str) -> datetime | None:
    text = (value or "").strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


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


def project_poll_state(project: dict[str, Any]) -> dict[str, Any]:
    key = str(project.get("key") or "")
    status = normalize_status(str(project.get("status") or ""))
    strategy = normalize_dev_strategy(project.get("devStrategy"), status)
    daily_rounds = int(strategy.get("dailyRounds") or 0)
    records = _agent_records(key) if key else []
    today_count = len(records)
    last_at = ""
    if records:
        last_at = str(records[-1].get("finishedAt") or records[-1].get("startedAt") or "")
    state = {
        "key": key,
        "name": project.get("name") or key,
        "status": status,
        "dailyRounds": daily_rounds,
        "mode": strategy.get("mode") or "manual",
        "todayCount": today_count,
        "lastAt": last_at,
        "skip": False,
        "due": False,
        "reason": "",
        "executor": "agent",
    }
    if status != "developing":
        state["skip"] = True
        state["reason"] = "not-developing"
        return state
    if daily_rounds <= 0:
        state["skip"] = True
        state["reason"] = "dailyRounds=0"
        return state
    if today_count >= daily_rounds:
        state["reason"] = "quota-reached"
        return state
    if today_count == 0:
        state["due"] = True
        state["reason"] = "due"
        return state
    last_time = _parse_time(last_at)
    interval = SECONDS_PER_DAY / daily_rounds
    if last_time is None or (_now() - last_time).total_seconds() >= interval:
        state["due"] = True
        state["reason"] = "due"
        return state
    state["reason"] = "waiting-interval"
    return state


def poll_snapshot() -> dict[str, Any]:
    projects = []
    for item in list_projects():
        if normalize_status(str(item.get("status") or "")) != "developing":
            continue
        projects.append(project_poll_state(item))
    due = [item for item in projects if item.get("due")]
    return {
        "executor": "agent",
        "running": False,
        "projects": projects,
        "due": due,
    }


def poll_once(project_key: str = "") -> dict[str, Any]:
    started = _now().strftime("%Y-%m-%d %H:%M:%S")
    due = []
    skipped = []
    waiting = []
    for project in list_projects():
        key = str(project.get("key") or "")
        if project_key and key != project_key:
            continue
        if normalize_status(str(project.get("status") or "")) != "developing":
            continue
        state = project_poll_state(project)
        if state["skip"]:
            skipped.append(state)
            continue
        if not state["due"]:
            waiting.append(state)
            continue
        analysis = analyze_project(get_project(key))
        due.append(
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
        "finishedAt": _now().strftime("%Y-%m-%d %H:%M:%S"),
        "executor": "agent",
        "due": due,
        "skipped": skipped,
        "waiting": waiting,
        "message": "到期项目由 Agent 执行自动研发编程，管理台服务不改研发代码",
    }
