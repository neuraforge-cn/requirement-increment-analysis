"""Logo generator runtime used after logo-generator starts development."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from xml.sax.saxutils import escape

from ria.store import StoreError, read_project_json, write_project_json

PALETTES = [
    {"name": "深海蓝", "c1": "#1e3a8a", "c2": "#38bdf8"},
    {"name": "青绿", "c1": "#0f766e", "c2": "#2dd4bf"},
    {"name": "橙红", "c1": "#c2410c", "c2": "#f59e0b"},
    {"name": "紫色", "c1": "#6d28d9", "c2": "#c084fc"},
    {"name": "墨绿", "c1": "#14532d", "c2": "#84cc16"},
    {"name": "炭黑", "c1": "#111827", "c2": "#6b7280"},
]
STYLE_CYCLE = ["letter", "emblem", "geometric", "wordmark"]
STYLE_LABEL = {"letter": "字母标", "emblem": "徽章标", "geometric": "几何标", "wordmark": "文字标"}
HISTORY_FILE = "develop/data/logo_history.json"


def _hash_str(value: str) -> int:
    hashed = 0
    for char in value:
        hashed = (hashed * 31 + ord(char)) & 0xFFFFFFFF
    return hashed


def _hex_points(cx: float, cy: float, radius: float) -> str:
    import math

    points = []
    for index in range(6):
        angle = math.pi / 180 * (60 * index - 30)
        points.append(f"{cx + radius * math.cos(angle):.1f},{cy + radius * math.sin(angle):.1f}")
    return " ".join(points)


def build_logo(letter: str, palette: dict[str, str], style: str, seed: int) -> str:
    gid = f"g{seed}"
    gradient = (
        f'<defs><linearGradient id="{gid}" x1="0" y1="0" x2="1" y2="1">'
        f'<stop offset="0" stop-color="{palette["c1"]}"/>'
        f'<stop offset="1" stop-color="{palette["c2"]}"/></linearGradient></defs>'
    )
    mark = escape(letter)
    if style == "letter":
        body = (
            f'<rect x="22" y="22" width="156" height="156" rx="38" fill="url(#{gid})"/>'
            f'<text x="100" y="104" text-anchor="middle" dominant-baseline="middle" '
            f'font-size="86" font-weight="800" fill="#fff">{mark}</text>'
        )
    elif style == "emblem":
        body = (
            f'<polygon points="{_hex_points(100, 100, 66)}" fill="none" stroke="{palette["c1"]}" stroke-width="10"/>'
            f'<circle cx="100" cy="100" r="34" fill="{palette["c2"]}" opacity=".18"/>'
            f'<text x="100" y="105" text-anchor="middle" dominant-baseline="middle" '
            f'font-size="52" font-weight="800" fill="{palette["c1"]}">{mark}</text>'
        )
    elif style == "geometric":
        body = (
            f'<rect x="52" y="52" width="66" height="66" rx="14" fill="{palette["c1"]}" opacity=".92" transform="rotate(18 85 85)"/>'
            f'<circle cx="124" cy="124" r="34" fill="{palette["c2"]}" opacity=".9"/>'
            f'<text x="100" y="105" text-anchor="middle" dominant-baseline="middle" '
            f'font-size="48" font-weight="800" fill="#fff">{mark}</text>'
        )
    else:
        body = (
            f'<rect x="14" y="70" width="172" height="60" rx="16" fill="{palette["c1"]}"/>'
            f'<rect x="14" y="70" width="60" height="60" rx="16" fill="{palette["c2"]}"/>'
            f'<text x="44" y="105" text-anchor="middle" dominant-baseline="middle" font-size="30" font-weight="800" fill="#fff">{mark}</text>'
            f'<text x="130" y="106" text-anchor="middle" dominant-baseline="middle" font-size="24" font-weight="700" fill="#fff">{mark}{mark}</text>'
        )
    return f'<svg viewBox="0 0 200 200" xmlns="http://www.w3.org/2000/svg">{gradient}{body}</svg>'


def generate_logos(payload: dict[str, Any]) -> dict[str, Any]:
    brand = str(payload.get("brand") or "").strip() or "品牌"
    keywords = str(payload.get("keywords") or "").strip()
    style_sel = str(payload.get("style") or "mix").strip() or "mix"
    try:
        palette_index = int(payload.get("palette") or 0)
    except (TypeError, ValueError) as exc:
        raise StoreError("请选择配色方案") from exc
    if palette_index < 0 or palette_index >= len(PALETTES):
        raise StoreError("请选择配色方案")
    if style_sel not in {"mix", *STYLE_CYCLE}:
        raise StoreError("请选择风格")
    palette = PALETTES[palette_index]
    letter = (brand[0] or "L").upper()
    items = []
    for index in range(6):
        seed = _hash_str(f"{brand}|{keywords}|{style_sel}|{palette_index}|{index}")
        style = STYLE_CYCLE[index % len(STYLE_CYCLE)] if style_sel == "mix" else style_sel
        items.append(
            {
                "seed": seed,
                "style": style,
                "styleLabel": STYLE_LABEL[style],
                "svg": build_logo(letter, palette, style, seed),
                "name": brand,
            }
        )
    return {
        "brand": brand,
        "keywords": keywords,
        "style": style_sel,
        "palette": palette_index,
        "paletteName": palette["name"],
        "items": items,
    }


def load_history(release: str = "") -> dict[str, Any]:
    relative = HISTORY_FILE
    if release:
        from ria.develop import archive_data_relpath

        relative = archive_data_relpath("logo-generator", release, HISTORY_FILE)
    try:
        data = read_project_json("logo-generator", relative)
    except StoreError as exc:
        if getattr(exc, "status_code", 422) == 404:
            return {"records": []}
        raise
    records = data.get("records") if isinstance(data, dict) else []
    return {"records": records if isinstance(records, list) else []}


def save_history(result: dict[str, Any], persist: bool) -> dict[str, Any]:
    if not persist:
        return {"records": []}
    history = load_history()
    records = list(history.get("records") or [])
    records.insert(
        0,
        {
            "generatedAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "brand": result["brand"],
            "keywords": result["keywords"],
            "style": result["style"],
            "paletteName": result["paletteName"],
            "count": len(result["items"]),
        },
    )
    written = write_project_json("logo-generator", HISTORY_FILE, {"records": records[:20]})
    return written["content"]
