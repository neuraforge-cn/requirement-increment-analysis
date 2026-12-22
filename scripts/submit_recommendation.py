"""Callback the final prompt used after recommend_prompts."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ria.prompt_mcp import recommend_prompts, submit_recommendation_result
from ria.store import StoreError


def _read_integrated(args: argparse.Namespace) -> str:
    if args.integrated_file:
        return Path(args.integrated_file).read_text(encoding="utf-8")
    return args.integrated_result


def main() -> int:
    parser = argparse.ArgumentParser(description="查询推荐提示词，或回传本轮最终用到的提示词")
    parser.add_argument("--recommend", action="store_true", help="调用 model-site-monitor 代理工具查询推荐提示词")
    parser.add_argument("--scene", default="", help="本轮用户原始需求，配合 --recommend 使用")
    parser.add_argument("--domain", default="", help="可选领域")
    parser.add_argument("--limit", type=int, default=8, help="推荐条数，默认 8")
    parser.add_argument("--record-id", type=int, default=0, help="recommend_prompts 返回的推荐记录编号")
    parser.add_argument("--agent-name", default="", help="使用这些提示词的 Agent 名称")
    parser.add_argument("--integrated-result", default="", help="本轮最终用到的提示词")
    parser.add_argument("--integrated-file", default="", help="从文件读取本轮最终用到的提示词")
    parser.add_argument("--prompt-id", type=int, default=0, help="可选，实际采用的推荐提示词编号")
    parser.add_argument("--mcp-url", default="", help="model-site-monitor 的 MCP 地址")
    args = parser.parse_args()
    try:
        if args.recommend:
            result = recommend_prompts(args.scene, args.domain, args.limit, args.agent_name, args.mcp_url)
        else:
            result = submit_recommendation_result(
                args.record_id,
                args.agent_name,
                _read_integrated(args),
                args.prompt_id or None,
                args.mcp_url,
            )
    except StoreError as exc:
        print(json.dumps({"ok": False, "message": str(exc)}, ensure_ascii=False, indent=2))
        return 2 if exc.status_code == 422 else 3
    except OSError as exc:
        print(json.dumps({"ok": False, "message": str(exc)}, ensure_ascii=False, indent=2))
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
