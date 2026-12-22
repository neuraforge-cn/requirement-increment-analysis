"""Scan developing projects and implement unimplemented requirements or bugs."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ria.dev_lock import claim_project, lock_snapshot, release_project
from ria.dev_lock_client import remote_claim, remote_lock_snapshot, remote_release, remote_require
from ria.dev_poll import poll_once
from ria.dev_round import record_agent_round, run_dev_round
from ria.store import StoreError


def main() -> int:
    parser = argparse.ArgumentParser(description="扫描启动研发项目；编码前必须收到该项目的明确指定并领取研发锁")
    parser.add_argument("--project", default="", help="指定项目 key；写入、回写记录或领取锁时必须传入")
    parser.add_argument("--holder", default="", help="当前 Agent 持有者标识；领取、释放或编码时必须传入")
    parser.add_argument("--note", default="", help="领取研发锁时的说明，可写本次指定原文摘要")
    parser.add_argument("--dry-run", action="store_true", help="只扫描分析并写记录，不改研发代码")
    parser.add_argument("--poll", action="store_true", help="确认自动研发已关闭；不再列出待自动执行的项目")
    parser.add_argument("--agent-round", action="store_true", help="Agent 按指定完成研发后回写过程记录")
    parser.add_argument("--claim", action="store_true", help="领取指定项目的研发锁，防止多个 Agent 同时编码")
    parser.add_argument("--release", action="store_true", help="释放自己持有的项目研发锁")
    parser.add_argument("--locks", action="store_true", help="查看当前仍有效的项目研发锁")
    parser.add_argument("--online", action="store_true", help="向正在运行的管理台服务领取或核验研发锁")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="管理台服务地址，配合 --online 使用")
    args = parser.parse_args()
    project_key = args.project.strip()
    holder = args.holder.strip()
    base_url = args.base_url.strip()
    try:
        if args.locks:
            result = remote_lock_snapshot(base_url) if args.online else lock_snapshot()
        elif args.poll:
            result = poll_once(project_key=project_key)
        elif args.claim:
            if not project_key or not holder:
                raise StoreError("领取研发锁时必须传入 --project 和 --holder")
            result = remote_claim(base_url, project_key, holder, args.note) if args.online else claim_project(project_key, holder, args.note)
        elif args.release:
            if not project_key or not holder:
                raise StoreError("释放研发锁时必须传入 --project 和 --holder")
            result = remote_release(base_url, project_key, holder) if args.online else release_project(project_key, holder)
        elif not project_key:
            raise StoreError("请传入 --project，一次只处理一个项目")
        elif args.agent_round:
            if not holder:
                raise StoreError("回写研发记录前必须传入 --holder，并已领取该项目研发锁")
            if args.online:
                remote_require(base_url, project_key, holder)
            result = record_agent_round(project_key, holder)
        else:
            if not args.dry_run and not holder:
                raise StoreError("执行编码前必须传入 --holder，并已领取该项目研发锁")
            if args.online and not args.dry_run:
                remote_require(base_url, project_key, holder)
            result = run_dev_round(project_key=project_key, dry_run=args.dry_run, holder=holder)
    except StoreError as exc:
        print(json.dumps({"ok": False, "message": str(exc)}, ensure_ascii=False, indent=2))
        return 2 if exc.status_code == 422 else 3
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
