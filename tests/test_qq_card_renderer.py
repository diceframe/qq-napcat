import pytest
from PIL import Image, ImageDraw, ImageFont

from src.bots.bridge_core import card_renderer
from src.bots.bridge_core.card_renderer import (
    _fit_by_pixel,
    _load_font,
    _text_width,
    _wrap_by_pixel,
)


def _has_usable_cjk_font() -> bool:
    try:
        _load_font(21)
        return True
    except RuntimeError:
        return False


@pytest.mark.skipif(not _has_usable_cjk_font(), reason="no usable CJK font installed on this host")
def test_wrapping_accounts_for_first_line_indent():
    font = _load_font(21)
    image = Image.new("RGB", (10, 10))
    draw = ImageDraw.Draw(image)
    content_width = 600
    indent_px = _text_width(draw, "　　", font)
    text = "尤洛沿着白马寺藏经阁外墙一路疾行，银针上残留的冷光忽明忽暗，像是在催促她立刻做出决定。"

    lines = _wrap_by_pixel(draw, text, font, content_width, first_line_max_width=content_width - indent_px)

    assert lines
    assert _text_width(draw, lines[0], font) + indent_px <= content_width
    for line in lines[1:]:
        assert _text_width(draw, line, font) <= content_width


def test_fit_by_pixel_adds_ellipsis_within_width():
    font = ImageFont.load_default(size=19)
    image = Image.new("RGB", (10, 10))
    draw = ImageDraw.Draw(image)

    fitted = _fit_by_pixel(draw, "这是一个很长很长很长的卡片副标题", font, 120)

    assert fitted.endswith("…")
    assert _text_width(draw, fitted, font) <= 120


def test_load_font_without_cjk_font_raises(monkeypatch):
    monkeypatch.setattr(card_renderer, "_cjk_font_candidates", lambda: [])
    with pytest.raises(RuntimeError, match="No usable CJK font"):
        _load_font(20)
