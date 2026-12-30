"""Backward-compatible imports for DiceFrame core >= 5.0.7.

Uses upgraded bridge_core helpers when present (DiceFrame PR #1573+) and falls
back gracefully on older 5.0.7 hosts so the OneBot adapter never crashes on
startup.
"""

from __future__ import annotations

import inspect
import re
from typing import Any

from src.bots.bridge_core import card_renderer, commands, language

try:
    from src.bots.bridge_core import sheet_renderer as _sheet_renderer
except ImportError:  # pragma: no cover - older core fallback
    _sheet_renderer = None  # type: ignore[assignment]

_CARD_SUPPORTS_LANGUAGE = "language" in inspect.signature(card_renderer.render_card_png).parameters


def bridge_use_english_fallback(lang: object) -> bool:
    fn = getattr(language, "bridge_use_english_fallback", None)
    if callable(fn):
        return bool(fn(lang))
    return not language.bridge_language(lang).startswith("zh")


def brand_footer_for(lang: object = "zh-CN") -> str:
    fn = getattr(card_renderer, "brand_footer_for", None)
    if callable(fn):
        return str(fn(lang))
    return "DiceFrame · Turn a sentence into an adventure" if bridge_use_english_fallback(lang) else card_renderer.BRAND_FOOTER


def strip_inline_marks(text: str) -> str:
    fn = getattr(card_renderer, "strip_inline_marks", None)
    if callable(fn):
        return str(fn(text))
    return re.sub(r"(__[^\n]+?__)", lambda m: m.group(1)[2:-2], str(text or ""))


def render_card_compat(render_fn, out_dir, *, title, subtitle="", lines=(), footer="", hint=None, language: str = "zh-CN"):
    kwargs: dict[str, Any] = {
        "title": title,
        "subtitle": subtitle,
        "lines": lines,
        "footer": footer,
    }
    if hint is not None:
        kwargs["hint"] = hint
    if _CARD_SUPPORTS_LANGUAGE:
        kwargs["language"] = language
    return render_fn(out_dir, **kwargs)


def render_list_card_compat(out_dir, *, title, subtitle="", items=(), footer="", theme="ledger", brand_footer="", language="zh-CN"):
    fn = getattr(card_renderer, "render_list_card_png", None)
    if callable(fn):
        return fn(
            out_dir,
            title=title,
            subtitle=subtitle,
            items=items,
            footer=footer,
            theme=theme,
            brand_footer=brand_footer,
            language=language,
        )
    lines = [
        " · ".join(
            part for part in (
                str(item.get("title") or "").strip(),
                str(item.get("subtitle") or "").strip(),
                str(item.get("value") or "").strip(),
                str(item.get("meta") or "").strip(),
            ) if part
        )
        for item in items
        if isinstance(item, dict)
    ]
    if footer:
        lines.extend(["", footer])
    return render_card_compat(
        card_renderer.render_card_png,
        out_dir,
        title=title,
        subtitle=subtitle,
        lines=lines,
        footer=brand_footer or brand_footer_for(language),
        language=language,
    )


def has_sheet_renderer() -> bool:
    return _sheet_renderer is not None


def build_sheet_overview_model(*args, **kwargs) -> dict[str, Any] | None:
    if _sheet_renderer is None:
        return None
    return _sheet_renderer.build_sheet_overview_model(*args, **kwargs)


def render_sheet_overview_png(*args, **kwargs):
    if _sheet_renderer is None:
        raise RuntimeError("sheet_renderer unavailable on this core version")
    return _sheet_renderer.render_sheet_overview_png(*args, **kwargs)


def is_roster(text: str) -> bool:
    fn = getattr(commands, "is_roster", None)
    if callable(fn):
        return bool(fn(text))
    normalized = re.sub(r"\s+", " ", str(text or "").strip().lstrip("/\uff0f").strip().lower())
    return normalized in {"角色列表", "角色名单", "角色绑定", "绑定情况", "名单", "roster", "characters", "character list"}


def parse_avatar_command(text: str) -> str | None:
    fn = getattr(commands, "parse_avatar_command", None)
    if callable(fn):
        return fn(text)
    cleaned = str(text or "").strip().lstrip("/\uff0f").strip()
    match = re.match(r"^(?:生成头像|生成角色头像|ai\s*头像|角色头像|generate\s*avatar)(?:[\s:：]+(.+))?$", cleaned, re.IGNORECASE)
    return str(match.group(1) or "").strip() if match else None


def suggest_commands(text: str, *, language: str = "zh-CN", scope: str = "group", limit: int = 3) -> list[str]:
    fn = getattr(commands, "suggest_commands", None)
    if callable(fn):
        return list(fn(text, language=language, scope=scope, limit=limit))
    return []
