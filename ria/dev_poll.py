"""Poll started projects and launch development rounds from strategy."""

from __future__ import annotations

import os
import threading
from datetime import datetime
from typing import Any

from ria.dev_round import _read_optional_json, run_dev_round
from ria.develop import list_projects, normalize_dev_strategy, normalize_status
from ria.publish import publish_ready, publish_workspace

POLL_INTERVAL_SECONDS = 60
SECONDS_PER_DAY = 86400
POLL_TRIGGER = "poll"

_STOP = threading.Event()
_THREAD: threading.Thread | None = None
_LOCK = threading.Lock()
_LAST_RESULT: dict[str, Any] = {}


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


def _poll_records(project_key: str) -> list[dict[str, Any]]:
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
        if str(item.get("trigger") or "") != POLL_TRIGGER:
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
    records = _poll_records(key) if key else []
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
    return {
        "running": bool(_THREAD and _THREAD.is_alive()),
        "intervalSeconds": POLL_INTERVAL_SECONDS,
        "projects": projects,
        "lastResult": dict(_LAST_RESULT),
    }


def _changed_files(round_result: dict[str, Any]) -> bool:
    for record in round_result.get("rounds") or []:
        for action in record.get("actions") or []:
            if action.get("status") == "implemented" and action.get("files"):
                return True
    return False


def _publish_after_poll(project_key: str) -> None:
    try:
        publish_workspace(f"{project_key} 自动研发轮次后发版")
    except Exception:
        return


def poll_once(project_key: str = "") -> dict[str, Any]:
    started = _now().strftime("%Y-%m-%d %H:%M:%S")
    started_rounds = []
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
        result = run_dev_round(project_key=key, dry_run=False, trigger=POLL_TRIGGER, respect_strategy=True)
        started_rounds.extend(result.get("rounds") or [])
        if _changed_files(result) and publish_ready():
            threading.Thread(
                target=_publish_after_poll,
                args=(key,),
                name=f"ria-dev-poll-publish-{key}",
                daemon=True,
            ).start()
    payload = {
        "startedAt": started,
        "finishedAt": _now().strftime("%Y-%m-%d %H:%M:%S"),
        "started": [item.get("projectKey") for item in started_rounds],
        "skipped": skipped,
        "waiting": waiting,
        "rounds": started_rounds,
    }
    with _LOCK:
        _LAST_RESULT.clear()
        _LAST_RESULT.update(payload)
    return payload


def _loop() -> None:
    while not _STOP.is_set():
        try:
            poll_once()
        except Exception:
            pass
        if _STOP.wait(POLL_INTERVAL_SECONDS):
            break


def start_dev_poller() -> None:
    global _THREAD
    if os.environ.get("RIA_DISABLE_DEV_POLL", "").strip() in {"1", "true", "yes"}:
        return
    with _LOCK:
        if _THREAD and _THREAD.is_alive():
            return
        _STOP.clear()
        _THREAD = threading.Thread(target=_loop, name="ria-dev-poller", daemon=True)
        _THREAD.start()


def stop_dev_poller() -> None:
    _STOP.set()
