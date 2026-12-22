"""Publish a Node/Go/Java project as its own MCP web site after development."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ria.publish import publish_compiled_project
from ria.store import StoreError


def main() -> int:
    parser = argparse.ArgumentParser(description="编译型项目开发完成后，单独发布该项目 Web 站点")
    parser.add_argument("--project", required=True, help="项目 key")
    parser.add_argument("--note", default="", help="中文发布说明")
    args = parser.parse_args()
    project_key = args.project.strip()
    note = args.note.strip() or f"{project_key} 开发完成后单独发布"
    try:
        result = publish_compiled_project(project_key, note)
    except StoreError as exc:
        print(json.dumps({"ok": False, "message": str(exc)}, ensure_ascii=False, indent=2))
        return 2 if exc.status_code == 422 else 3
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("ok") else 3


if __name__ == "__main__":
    raise SystemExit(main())
