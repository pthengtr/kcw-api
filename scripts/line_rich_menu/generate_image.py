#!/usr/bin/env python3
"""Generate the KCW LINE rich-menu PNG (2500x1686, full-height, 3x2 taps).

Classic Navy & Burgundy: navy header "KCW SERVICES", flat #FAFAFA cells,
thin #E0E4E9 dividers, outline icons (wine for Tiger Pay / AR, navy elsewhere).
Actions live in menu_spec.json — this file only paints the image.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "rich_menu.png"
FONTS = ROOT / "fonts"

W, H = 2500, 1686
SCALE = 2
SW, SH = W * SCALE, H * SCALE

# Classic Navy & Burgundy palette
NAVY = (32, 53, 77)  # #20354D
WINE = (146, 46, 64)  # #922E40
TEXT = (40, 57, 75)  # #28394B
CELL = (250, 250, 250)  # #FAFAFA
LINE = (224, 228, 233)  # #E0E4E9
WHITE = (255, 255, 255)

COL_WIDTHS = [833, 834, 833]
HEADER_H = 240
ROW_H = (H - HEADER_H) // 2  # 723
ROW0_Y = HEADER_H
ROW1_Y = HEADER_H + ROW_H  # 963
assert HEADER_H + ROW_H * 2 == H

CELLS = [
    {"title": "ไทเกอร์เพย์", "icon": "pay", "color": "wine"},
    {"title": "เช็คสต็อก", "icon": "boxes", "color": "navy"},
    {"title": "ค้นหา PARTS9", "icon": "search", "color": "navy"},
    {"title": "โอนสินค้า", "icon": "transfer", "color": "navy"},
    {"title": "รับชำระลูกหนี้", "icon": "ar", "color": "wine"},
    {"title": "บริการทั้งหมด", "icon": "apps", "color": "navy"},
]


def _px(n: float) -> int:
    return int(round(n * SCALE))


def _accent(name: str) -> tuple[int, int, int]:
    return WINE if name == "wine" else NAVY


def _font(name: str, size: int) -> ImageFont.FreeTypeFont:
    path = FONTS / name
    candidates = [path] if path.is_file() else []
    candidates.extend(
        Path(p)
        for p in (
            "/usr/share/fonts/truetype/noto/NotoSansThai-Bold.ttf",
            "/usr/share/fonts/truetype/noto/NotoSansThai-Regular.ttf",
            "/usr/share/fonts/truetype/noto/NotoLoopedThai-Bold.ttf",
            "/usr/share/fonts/truetype/noto/NotoLoopedThai-Regular.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        )
    )
    for cand in candidates:
        if cand.is_file():
            return ImageFont.truetype(str(cand), size=size)
    return ImageFont.load_default()


def _center_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.ImageFont,
    fill: tuple[int, ...],
) -> None:
    x, y = xy
    bbox = draw.textbbox((0, 0), text, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text((x - tw // 2 - bbox[0], y - th // 2 - bbox[1]), text, font=font, fill=fill)


def _stroke() -> int:
    return max(_px(5.5), 7)


def _draw_boxes_icon(draw: ImageDraw.ImageDraw, cx: int, cy: int, color) -> None:
    sw = _stroke()
    draw.rounded_rectangle(
        [cx - _px(54), cy - _px(4), cx + _px(28), cy + _px(54)],
        radius=_px(10),
        outline=color,
        width=sw,
    )
    draw.rounded_rectangle(
        [cx - _px(28), cy - _px(40), cx + _px(54), cy + _px(22)],
        radius=_px(10),
        outline=color,
        width=sw,
    )
    draw.line([(cx - _px(28), cy - _px(8)), (cx + _px(54), cy - _px(8))], fill=color, width=_px(5))


def _draw_pay_icon(draw: ImageDraw.ImageDraw, cx: int, cy: int, color) -> None:
    sw = _stroke()
    draw.rounded_rectangle(
        [cx - _px(72), cy - _px(48), cx + _px(72), cy + _px(48)],
        radius=_px(14),
        outline=color,
        width=sw,
    )
    draw.line([(cx - _px(72), cy - _px(16)), (cx + _px(72), cy - _px(16))], fill=color, width=sw)
    draw.rounded_rectangle(
        [cx - _px(48), cy + _px(10), cx - _px(8), cy + _px(28)],
        radius=_px(4),
        outline=color,
        width=_px(4),
    )
    draw.rounded_rectangle(
        [cx + _px(18), cy + _px(14), cx + _px(48), cy + _px(24)],
        radius=_px(3),
        outline=color,
        width=_px(4),
    )


def _draw_search_icon(draw: ImageDraw.ImageDraw, cx: int, cy: int, color) -> None:
    sw = _stroke()
    r = _px(40)
    ox, oy = _px(10), _px(8)
    draw.ellipse([cx - r - ox, cy - r - oy, cx + r - ox, cy + r - oy], outline=color, width=sw)
    draw.line(
        [(cx + _px(22), cy + _px(22)), (cx + _px(56), cy + _px(56))],
        fill=color,
        width=_px(8),
    )


def _draw_transfer_icon(draw: ImageDraw.ImageDraw, cx: int, cy: int, color) -> None:
    """Two opposing horizontal arrows — stock transfer."""
    sw = _stroke()
    # Top arrow →
    y1 = cy - _px(22)
    draw.line([(cx - _px(56), y1), (cx + _px(40), y1)], fill=color, width=sw)
    draw.polygon(
        [
            (cx + _px(28), y1 - _px(18)),
            (cx + _px(60), y1),
            (cx + _px(28), y1 + _px(18)),
        ],
        outline=color,
    )
    draw.line([(cx + _px(28), y1 - _px(18)), (cx + _px(60), y1)], fill=color, width=_px(5))
    draw.line([(cx + _px(28), y1 + _px(18)), (cx + _px(60), y1)], fill=color, width=_px(5))
    # Bottom arrow ←
    y2 = cy + _px(26)
    draw.line([(cx + _px(56), y2), (cx - _px(40), y2)], fill=color, width=sw)
    draw.polygon(
        [
            (cx - _px(28), y2 - _px(18)),
            (cx - _px(60), y2),
            (cx - _px(28), y2 + _px(18)),
        ],
        outline=color,
    )
    draw.line([(cx - _px(28), y2 - _px(18)), (cx - _px(60), y2)], fill=color, width=_px(5))
    draw.line([(cx - _px(28), y2 + _px(18)), (cx - _px(60), y2)], fill=color, width=_px(5))


def _draw_ar_icon(draw: ImageDraw.ImageDraw, cx: int, cy: int, color) -> None:
    """Receipt / note outline for receive debtor payment."""
    sw = _stroke()
    draw.rounded_rectangle(
        [cx - _px(44), cy - _px(54), cx + _px(44), cy + _px(54)],
        radius=_px(10),
        outline=color,
        width=sw,
    )
    for y in (-22, -2, 18):
        w = _px(48 if y < 18 else 28)
        draw.line(
            [(cx - _px(24), cy + _px(y)), (cx - _px(24) + w, cy + _px(y))],
            fill=color,
            width=_px(5),
        )
    # Coin hint at bottom-right of note
    rx, ry = cx + _px(36), cy + _px(36)
    draw.ellipse([rx - _px(22), ry - _px(22), rx + _px(22), ry + _px(22)], outline=color, width=_px(5))


def _draw_apps_icon(draw: ImageDraw.ImageDraw, cx: int, cy: int, color) -> None:
    """3x3 outline waffle — all services."""
    sw = max(_px(4.5), 6)
    size = _px(22)
    gap = _px(14)
    start = -(size * 3 + gap * 2) // 2
    for row in range(3):
        for col in range(3):
            x0 = cx + start + col * (size + gap)
            y0 = cy + start + row * (size + gap)
            draw.rounded_rectangle(
                [x0, y0, x0 + size, y0 + size],
                radius=_px(5),
                outline=color,
                width=sw,
            )


def _draw_icon(draw: ImageDraw.ImageDraw, name: str, cx: int, cy: int, color) -> None:
    if name == "boxes":
        _draw_boxes_icon(draw, cx, cy, color)
    elif name == "pay":
        _draw_pay_icon(draw, cx, cy, color)
    elif name == "search":
        _draw_search_icon(draw, cx, cy, color)
    elif name == "transfer":
        _draw_transfer_icon(draw, cx, cy, color)
    elif name == "ar":
        _draw_ar_icon(draw, cx, cy, color)
    else:
        _draw_apps_icon(draw, cx, cy, color)


def generate(*, cells: list[dict] | None = None, out: Path | None = None) -> Path:
    cell_list = cells or CELLS
    dest = out or OUT
    if len(cell_list) != 6:
        raise SystemExit("Classic rich menu expects exactly 6 cells (3x2)")

    img = Image.new("RGBA", (SW, SH), (*CELL, 255))
    draw = ImageDraw.Draw(img)

    # Navy header bar
    draw.rectangle([0, 0, SW, _px(HEADER_H)], fill=(*NAVY, 255))
    header_font = _font("Prompt-SemiBold.ttf", _px(96))
    # Prefer a clean Latin bold if Prompt is Thai-biased at this size
    latin = Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf")
    if latin.is_file():
        header_font = ImageFont.truetype(str(latin), size=_px(96))
    _center_text(draw, (SW // 2, _px(HEADER_H) // 2), "KCW SERVICES", header_font, WHITE)

    # Cell backgrounds already CELL; draw thin dividers
    line_w = max(_px(2), 2)
    # Vertical column lines
    x = 0
    for i, cw in enumerate(COL_WIDTHS[:-1]):
        x += _px(cw)
        draw.line([(x, _px(HEADER_H)), (x, SH)], fill=(*LINE, 255), width=line_w)
    # Horizontal row line between the two rows
    mid_y = _px(ROW1_Y)
    draw.line([(0, mid_y), (SW, mid_y)], fill=(*LINE, 255), width=line_w)
    # Top edge under header
    draw.line([(0, _px(HEADER_H)), (SW, _px(HEADER_H))], fill=(*LINE, 255), width=line_w)

    title_max_w = min(_px(w) for w in COL_WIDTHS) - _px(64)

    def _fit_font(name: str, texts: list[str], max_w: int, max_size: int, min_size: int):
        dummy = ImageDraw.Draw(Image.new("RGB", (8, 8)))
        for size in range(max_size, min_size - 1, -1):
            font = _font(name, size)
            if all(
                dummy.textbbox((0, 0), t, font=font)[2]
                - dummy.textbbox((0, 0), t, font=font)[0]
                <= max_w
                for t in texts
            ):
                return font, size
        return _font(name, min_size), min_size

    title_font, title_size = _fit_font(
        "Prompt-SemiBold.ttf",
        [c["title"] for c in cell_list],
        title_max_w,
        _px(88),
        _px(56),
    )
    print(
        f"Title font {title_size // SCALE}px · header {HEADER_H}px · "
        f"row {ROW_H}px · palette Classic Navy & Burgundy"
    )

    row_specs = [(_px(ROW0_Y), _px(ROW_H)), (_px(ROW1_Y), _px(ROW_H))]
    idx = 0
    for row_y, row_h in row_specs:
        x = 0
        for cw in COL_WIDTHS:
            cell = cell_list[idx]
            scw = _px(cw)
            cx = x + scw // 2
            icon_y = row_y + row_h * 38 // 100
            title_y = row_y + row_h * 72 // 100
            color = _accent(cell.get("color", "navy"))
            _draw_icon(draw, cell["icon"], cx, icon_y, color)
            _center_text(draw, (cx, title_y), cell["title"], title_font, TEXT)
            x += scw
            idx += 1

    rgb = img.convert("RGB").resize((W, H), Image.Resampling.LANCZOS)
    dest.parent.mkdir(parents=True, exist_ok=True)
    rgb.save(dest, format="PNG", optimize=True)
    size_kb = dest.stat().st_size / 1024
    if size_kb > 1024:
        raise SystemExit(f"Image too large for LINE rich menu: {size_kb:.0f} KB (max 1 MB)")
    print(f"Wrote {dest} ({size_kb:.1f} KB)")
    return dest


if __name__ == "__main__":
    generate()
