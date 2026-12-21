"""Check that current workspace changes stay inside the declared task scope."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ria.store import StoreError
from ria.workspace import check_workspace, mark_baseline


def main() -> int:
    parser = argparse.ArgumentParser(description="检查本次任务改动是否越出声明的工作空间")
    parser.add_argument("--mark", action="store_true", help="在同步完成后记录当前工作区基线")
    parser.add_argument(
        "--scope",
        default="",
        choices=["", "platform", "prototype", "develop", "lifecycle"],
        help="任务作用域：platform / prototype / develop / lifecycle",
    )
    parser.add_argument("--project", default="", help="项目作用域对应的项目 key")
    args = parser.parse_args()
    try:
        if args.mark:
            result = mark_baseline()
        else:
            if not args.scope:
                raise StoreError("请求参数不正确")
            result = check_workspace(args.scope, args.project.strip())
    except StoreError as exc:
        print(json.dumps({"ok": False, "message": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
