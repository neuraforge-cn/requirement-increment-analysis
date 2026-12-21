"""Scan developing projects and implement unimplemented requirements or bugs."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ria.dev_poll import poll_once
from ria.dev_round import record_agent_round, run_dev_round


def main() -> int:
    parser = argparse.ArgumentParser(description="扫描启动研发项目，分析需求与原型落地情况并开发应用代码")
    parser.add_argument("--project", default="", help="指定项目 key；写入或回写记录时必须传入，--poll 可不传以列出全部剩余次数")
    parser.add_argument("--dry-run", action="store_true", help="只扫描分析并写记录，不改研发代码")
    parser.add_argument("--poll", action="store_true", help="列出仍有剩余自动开发次数的项目，供 Agent 连续执行；轮次为 0 的项目跳过")
    parser.add_argument("--agent-round", action="store_true", help="Agent 完成自动研发后回写过程记录")
    args = parser.parse_args()
    project_key = args.project.strip()
    if not args.poll and not project_key:
        print(json.dumps({"ok": False, "message": "请传入 --project，一次只处理一个项目"}, ensure_ascii=False, indent=2))
        return 2
    if args.poll:
        result = poll_once(project_key=project_key)
    elif args.agent_round:
        result = record_agent_round(project_key)
    else:
        result = run_dev_round(project_key=project_key, dry_run=args.dry_run)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
