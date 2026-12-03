"""5×3.5 cm product barcode stickers for TSC TE310 / TTP-244 Pro (TSPL).

    [=========== CODE 128 (full width) ===========]
         07051647 | E6-3-9 | SYP
    ไส้กรองเครื่อง กระดาษ
    BT50 PRO,R/G 2012
    แท้ • หน่วย • 7SSY1
    -----------------------------------------------
    FL-2137 | JU2Z6-731B | OTMTXTCM

Thai text is rasterized (TSC built-in fonts are ASCII-only) as BITMAP.
Both printers are 2-across (SIZE 102×35 mm) and invert BITMAP polarity.
Barcode is full-width (10 mm tall) for scanning. The line under it is
``{bcode} | {location} | {HQ|SYP}`` in one large row. The footer stays
``{factory} | {genuine} | {price cipher}``; the price cipher is larger
than the part numbers. ชื่อย่อ (ACODE) is not printed. Location comes
from that site's ICMAS.
"""

from __future__ import annotations

import ipaddress
import logging
import math
import socket
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any, Iterable

from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger(__name__)

LABEL_WIDTH_MM = 50.0
LABEL_HEIGHT_MM = 35.0
LABEL_GAP_MM = 2.0
LABEL_PAD_MM = 2.2
BODY_FONT_MM = 2.2
NAME_FONT_MM = 3.5
MODEL_FONT_MM = 3.1
# One line under the barcode: BCODE | location | print-site. Preferred size
# shrinks down to IDENTITY_FONT_MIN_MM so a long bin code still fits.
IDENTITY_FONT_MM = 3.8
IDENTITY_FONT_MIN_MM = 2.5
FOOT_FONT_MM = 2.3
# Price cipher (OT…X…) is a bit larger than the factory / genuine numbers.
PRICE_FONT_MM = 3.2
PRICE_FONT_MIN_MM = 2.6
# Full-width Code 128; taller bars for handheld scanners.
BARCODE_HEIGHT_MM = 10.0
# Gap under the identity line before the Thai name.
NAME_GAP_AFTER_HEADER_MM = 0.7
# Gap under the footer rule before factory | genuine | price.
FOOT_TEXT_GAP_MM = 0.45
FOOT_H_MM = 6.4
TSPL_BIT0_PRINTS_MARK = "kcw_tspl_bit0_prints"
MAX_QTY_PER_LINE = 200
MAX_COPIES_TOTAL = 1000
PRINTER_PORT = 9100
PRINTER_TIMEOUT_SEC = 8.0

PRINTER_MODELS: dict[str, dict[str, Any]] = {
    # Shop TE310: same 2-across 50×35 mm stock + BITMAP polarity as 244 Pro.
    "te310": {
        "id": "te310",
        "label": "TSC TE310",
        "dpi": 300,
        "dots_mm": 12,
        "columns": 2,
        "invert_bitmap": True,
        "column_gap_mm": 2.0,
    },
    # Shop 244 Pro: 2-across 50×35 mm stock. TSC BITMAP uses 0=printed, so we
    # invert the in-memory 1=black raster or the label comes out white-on-black.
    "ttp244pro": {
        "id": "ttp244pro",
        "label": "TSC 244 Pro",
        "dpi": 203,
        "dots_mm": 8,
        "columns": 2,
        "invert_bitmap": True,
        "column_gap_mm": 2.0,
    },
}

# Shop letter cipher printed on the sticker (ราคาทุน / ราคาขาย).
PRICE_DIGIT_TO_LETTER = {
    "0": "M",
    "1": "P",
    "2": "T",
    "3": "N",
    "4": "L",
    "5": "B",
    "6": "V",
    "7": "S",
    "8": "R",
    "9": "C",
}
PRICE_LETTER_TO_DIGIT = {v: k for k, v in PRICE_DIGIT_TO_LETTER.items()}

# Noto Sans Thai has no Latin glyphs — pair it with Noto/DejaVu for BCODE/prices.
# Bundled first: the print host often has only DejaVu, which draws Thai as empty boxes.
_BUNDLED_FONTS = Path(__file__).resolve().parent / "fonts"
_FONT_THAI_CANDIDATES = (
    _BUNDLED_FONTS / "NotoSansThai-Regular.ttf",
    Path("/usr/share/fonts/truetype/noto/NotoSansThai-Regular.ttf"),
    Path("/usr/share/fonts/truetype/noto/NotoLoopedThai-Regular.ttf"),
    Path("/usr/share/fonts/truetype/tlwg/Waree.ttf"),
    Path("/usr/share/fonts/truetype/tlwg/Loma.ttf"),
)
_FONT_THAI_BOLD_CANDIDATES = (
    _BUNDLED_FONTS / "NotoSansThai-Bold.ttf",
    Path("/usr/share/fonts/truetype/noto/NotoSansThai-Bold.ttf"),
    Path("/usr/share/fonts/truetype/noto/NotoLoopedThai-Bold.ttf"),
    Path("/usr/share/fonts/truetype/tlwg/Waree-Bold.ttf"),
)
_FONT_LATIN_CANDIDATES = (
    Path("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"),
    Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
)
_FONT_LATIN_BOLD_CANDIDATES = (
    Path("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
)

# Code 128 patterns: 6 run lengths (bar, space, bar, space, bar, space).
# Index 0–102 = data; 103=Start A, 104=Start B, 105=Start C; Stop is separate.
_CODE128_PATTERNS: tuple[tuple[int, ...], ...] = (
    (2, 1, 2, 2, 2, 2), (2, 2, 2, 1, 2, 2), (2, 2, 2, 2, 2, 1), (1, 2, 1, 2, 2, 3),
    (1, 2, 1, 3, 2, 2), (1, 3, 1, 2, 2, 2), (1, 2, 2, 2, 1, 3), (1, 2, 2, 3, 1, 2),
    (1, 3, 2, 2, 1, 2), (2, 2, 1, 2, 1, 3), (2, 2, 1, 3, 1, 2), (2, 3, 1, 2, 1, 2),
    (1, 1, 2, 2, 3, 2), (1, 2, 2, 1, 3, 2), (1, 2, 2, 2, 3, 1), (1, 1, 3, 2, 2, 2),
    (1, 2, 3, 1, 2, 2), (1, 2, 3, 2, 2, 1), (2, 2, 3, 2, 1, 1), (2, 2, 1, 1, 3, 2),
    (2, 2, 1, 2, 3, 1), (2, 1, 3, 2, 1, 2), (2, 2, 3, 1, 1, 2), (3, 1, 2, 1, 3, 1),
    (3, 1, 1, 2, 2, 2), (3, 2, 1, 1, 2, 2), (3, 2, 1, 2, 2, 1), (3, 1, 2, 2, 1, 2),
    (3, 2, 2, 1, 1, 2), (3, 2, 2, 2, 1, 1), (2, 1, 2, 1, 2, 3), (2, 1, 2, 3, 2, 1),
    (2, 3, 2, 1, 2, 1), (1, 1, 1, 3, 2, 3), (1, 3, 1, 1, 2, 3), (1, 3, 1, 3, 2, 1),
    (1, 1, 2, 3, 1, 3), (1, 3, 2, 1, 1, 3), (1, 3, 2, 3, 1, 1), (2, 1, 1, 3, 1, 3),
    (2, 3, 1, 1, 1, 3), (2, 3, 1, 3, 1, 1), (1, 1, 2, 1, 3, 3), (1, 1, 2, 3, 3, 1),
    (1, 3, 2, 1, 3, 1), (1, 1, 3, 1, 2, 3), (1, 1, 3, 3, 2, 1), (1, 3, 3, 1, 2, 1),
    (3, 1, 3, 1, 2, 1), (2, 1, 1, 3, 3, 1), (2, 3, 1, 1, 3, 1), (2, 1, 3, 1, 1, 3),
    (2, 1, 3, 3, 1, 1), (2, 1, 3, 1, 3, 1), (3, 1, 1, 1, 2, 3), (3, 1, 1, 3, 2, 1),
    (3, 3, 1, 1, 2, 1), (3, 1, 2, 1, 1, 3), (3, 1, 2, 3, 1, 1), (3, 3, 2, 1, 1, 1),
    (3, 1, 4, 1, 1, 1), (2, 2, 1, 4, 1, 1), (4, 3, 1, 1, 1, 1), (1, 1, 1, 2, 2, 4),
    (1, 1, 1, 4, 2, 2), (1, 2, 1, 1, 2, 4), (1, 2, 1, 4, 2, 1), (1, 4, 1, 1, 2, 2),
    (1, 4, 1, 2, 2, 1), (1, 1, 2, 2, 1, 4), (1, 1, 2, 4, 1, 2), (1, 2, 2, 1, 1, 4),
    (1, 2, 2, 4, 1, 1), (1, 4, 2, 1, 1, 2), (1, 4, 2, 2, 1, 1), (2, 4, 1, 2, 1, 1),
    (2, 2, 1, 1, 1, 4), (4, 1, 3, 1, 1, 1), (2, 4, 1, 1, 1, 2), (1, 3, 4, 1, 1, 1),
    (1, 1, 1, 2, 4, 2), (1, 2, 1, 1, 4, 2), (1, 2, 1, 2, 4, 1), (1, 1, 4, 2, 1, 2),
    (1, 2, 4, 1, 1, 2), (1, 2, 4, 2, 1, 1), (4, 1, 1, 2, 1, 2), (4, 2, 1, 1, 1, 2),
    (4, 2, 1, 2, 1, 1), (2, 1, 2, 1, 4, 1), (2, 1, 4, 1, 2, 1), (4, 1, 2, 1, 2, 1),
    (1, 1, 1, 1, 4, 3), (1, 1, 1, 3, 4, 1), (1, 3, 1, 1, 4, 1), (1, 1, 4, 1, 1, 3),
    (1, 1, 4, 3, 1, 1), (4, 1, 1, 1, 1, 3), (4, 1, 1, 3, 1, 1), (1, 1, 3, 1, 4, 1),
    (1, 1, 4, 1, 3, 1), (3, 1, 1, 1, 4, 1), (4, 1, 1, 1, 3, 1), (2, 1, 1, 4, 1, 2),
    (2, 1, 1, 2, 1, 4), (2, 1, 1, 2, 3, 2), (2, 3, 3, 1, 1, 1, 2),
)
_CODE128_START_B = 104
_CODE128_STOP = 106


@dataclass(frozen=True)
class StickerLabel:
    bcode: str
    descr: str = ""
    location: str = ""
    brand: str = ""
    unit: str = ""
    abbreviation: str = ""
    company: str = ""
    model: str = ""
    factory_no: str = ""
    genuine_no: str = ""
    price_code: str = ""
    site: str = ""
    qty: int = 1

    def as_preview_dict(self) -> dict[str, Any]:
        return {
            "bcode": self.bcode,
            "descr": self.descr,
            "location": self.location,
            "brand": self.brand,
            "unit": self.unit,
            "company": self.company,
            "model": self.model,
            "factory_no": self.factory_no,
            "genuine_no": self.genuine_no,
            "price_code": self.price_code,
            "site": self.site,
            "qty": self.qty,
        }


def normalize_printer_model(model: str | None) -> str:
    key = (model or "").strip().lower().replace(" ", "").replace("-", "")
    aliases = {
        "te310": "te310",
        "te300": "te310",
        "tsc te310": "te310",
        "244pro": "ttp244pro",
        "ttp244pro": "ttp244pro",
        "ttp244": "ttp244pro",
        "244": "ttp244pro",
    }
    resolved = aliases.get(key) or aliases.get((model or "").strip().lower())
    if resolved in PRINTER_MODELS:
        return resolved
    return "te310"


def printer_profile(model: str | None) -> dict[str, Any]:
    return PRINTER_MODELS[normalize_printer_model(model)]


def encode_price_digits(value: Any) -> str:
    """Map a baht amount to the shop letter cipher (270 → TSM)."""
    if value is None or value == "":
        return ""
    try:
        number = float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return ""
    if number < 0 or not math.isfinite(number):
        return ""
    whole = str(int(round(number)))
    return "".join(PRICE_DIGIT_TO_LETTER.get(ch, "") for ch in whole)


def decode_price_letters(coded: str) -> int | None:
    letters = (coded or "").strip().upper()
    if not letters:
        return None
    digits = []
    for ch in letters:
        if ch not in PRICE_LETTER_TO_DIGIT:
            return None
        digits.append(PRICE_LETTER_TO_DIGIT[ch])
    return int("".join(digits))


def format_price_code(*, cost: Any = None, sell: Any = None) -> str:
    """O = ราคาทุน, X = ราคาขาย. Example: cost 270 + sell 420 → OTSMXLTM."""
    cost_code = encode_price_digits(cost)
    sell_code = encode_price_digits(sell)
    parts: list[str] = []
    if cost_code:
        parts.append("O" + cost_code)
    if sell_code:
        parts.append("X" + sell_code)
    return "".join(parts)


def clamp_sticker_qty(qty: Any) -> int:
    try:
        n = int(round(float(qty)))
    except (TypeError, ValueError):
        return 0
    return max(0, min(n, MAX_QTY_PER_LINE))


def format_unit_line(unit: str) -> str:
    """Legacy ``หน่วย {ui1}`` line; the current layout uses the raw unit in meta."""
    raw = (unit or "").strip()
    if not raw:
        return ""
    if raw.startswith("หน่วย"):
        return raw
    return f"หน่วย {raw}"


def normalize_site(site: str | None) -> str:
    key = (site or "").strip().upper()
    if key in {"HQ", "SYP"}:
        return key
    return ""


def format_header_line(location: str, site: str = "") -> str:
    """``{location} | {HQ|SYP}`` for the box that prints the sticker (TRANSFER_SITE)."""
    loc = (location or "").strip()
    site_key = normalize_site(site)
    if loc and site_key:
        return f"{loc} | {site_key}"
    return loc or site_key


def format_identity_line(bcode: str, location: str = "", site: str = "") -> str:
    """``{bcode} | {location} | {HQ|SYP}`` on one line under the barcode."""
    parts: list[str] = []
    code = (bcode or "").strip()
    if code:
        parts.append(code)
    header = format_header_line(location, site)
    if header:
        parts.append(header)
    return " | ".join(parts)


def format_meta_line(brand: str = "", unit: str = "", company: str = "") -> str:
    parts = [p.strip() for p in (brand, unit, company) if (p or "").strip()]
    return " • ".join(parts)


def format_footer_line(factory_no: str = "", genuine_no: str = "", price_code: str = "") -> str:
    parts = [p.strip() for p in (factory_no, genuine_no, price_code) if (p or "").strip()]
    return " | ".join(parts)


def label_from_icmas(row: dict[str, Any], *, qty: int = 1, site: str = "") -> StickerLabel:
    loc1 = str(row.get("location1") or row.get("LOCATION1") or "").strip()
    loc2 = str(row.get("location2") or row.get("LOCATION2") or "").strip()
    location = loc1 or loc2
    cost = row.get("costnet")
    if cost is None:
        cost = row.get("COSTNET")
    sell = row.get("price1")
    if sell is None:
        sell = row.get("PRICE1")
    return StickerLabel(
        bcode=str(row.get("bcode") or row.get("BCODE") or "").strip(),
        descr=str(row.get("descr") or row.get("DESCR") or "").strip(),
        location=location,
        brand=str(row.get("brand") or row.get("BRAND") or "").strip(),
        unit=str(row.get("unit") or row.get("ui1") or row.get("UI1") or "").strip(),
        # ชื่อย่อ (ACODE) is intentionally omitted from stickers.
        abbreviation="",
        company=str(row.get("company") or row.get("vendor") or row.get("VENDOR") or "").strip(),
        model=str(row.get("model") or row.get("MODEL") or "").strip(),
        factory_no=str(row.get("factory_no") or row.get("mcode") or row.get("MCODE") or "").strip(),
        genuine_no=str(row.get("genuine_no") or row.get("pcode") or row.get("PCODE") or "").strip(),
        price_code=str(row.get("price_code") or "").strip()
        or format_price_code(cost=cost, sell=sell),
        site=normalize_site(site or row.get("site") or row.get("SITE")),
        qty=clamp_sticker_qty(qty),
    )


def _covers_thai(font: ImageFont.ImageFont) -> bool:
    """True when ก and ข are distinct glyphs, not the same .notdef box.

    Bounding boxes can match at small sizes even for real Thai outlines, so
    compare the raster masks. A font without Thai draws both as one empty box.
    """
    try:
        return bytes(font.getmask("ก")) != bytes(font.getmask("ข"))
    except (OSError, TypeError, ValueError):
        return False


def _first_font(
    candidates: tuple[Path, ...],
    size: int,
    *,
    require_thai: bool = False,
) -> ImageFont.ImageFont | None:
    for path in candidates:
        if not path.is_file():
            continue
        try:
            font = ImageFont.truetype(str(path), size)
        except OSError:
            continue
        if require_thai and not _covers_thai(font):
            logger.warning("skipping %s — no Thai glyphs", path)
            continue
        return font
    return None


_thai_font_missing_logged = False


def _load_font_pair(size: int, *, bold: bool = False) -> tuple[ImageFont.ImageFont, ImageFont.ImageFont]:
    global _thai_font_missing_logged
    thai = _first_font(
        _FONT_THAI_BOLD_CANDIDATES if bold else _FONT_THAI_CANDIDATES,
        size,
        require_thai=True,
    )
    latin = _first_font(_FONT_LATIN_BOLD_CANDIDATES if bold else _FONT_LATIN_CANDIDATES, size)
    fallback = ImageFont.load_default()
    if thai is None:
        if not _thai_font_missing_logged:
            logger.warning(
                "No Thai-capable font found; sticker names will print as empty boxes"
            )
            _thai_font_missing_logged = True
        thai = latin or fallback
    if latin is None:
        latin = thai or fallback
    return latin, thai


def _is_thai(ch: str) -> bool:
    return "\u0e00" <= ch <= "\u0e7f"


def _script_runs(text: str) -> list[tuple[str, bool]]:
    runs: list[tuple[str, bool]] = []
    for ch in text:
        thai = _is_thai(ch)
        if runs and runs[-1][1] == thai:
            runs[-1] = (runs[-1][0] + ch, thai)
        else:
            runs.append((ch, thai))
    return runs


def _text_length(draw: ImageDraw.ImageDraw, text: str, latin: ImageFont.ImageFont, thai: ImageFont.ImageFont) -> float:
    return sum(
        draw.textlength(chunk, font=thai if is_thai else latin)
        for chunk, is_thai in _script_runs(text)
    )


def _draw_mixed(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    latin: ImageFont.ImageFont,
    thai: ImageFont.ImageFont,
) -> None:
    x, y = xy
    for chunk, is_thai in _script_runs(text):
        font = thai if is_thai else latin
        draw.text((x, y), chunk, font=font, fill=0)
        x += draw.textlength(chunk, font=font)


def _mm(dots_mm: int, mm: float) -> int:
    return int(round(mm * dots_mm))


def _draw_code128(draw: ImageDraw.ImageDraw, text: str, box: tuple[int, int, int, int]) -> None:
    """Draw a Code 128B barcode inside (x0, y0, x1, y1)."""
    payload = (text or "").strip()
    if not payload:
        return
    values = [_CODE128_START_B]
    checksum = _CODE128_START_B
    for i, ch in enumerate(payload):
        code = ord(ch)
        if code < 32 or code > 126:
            code = 32
        value = code - 32
        values.append(value)
        checksum += value * (i + 1)
    values.append(checksum % 103)
    modules: list[int] = []
    for value in values:
        modules.extend(_CODE128_PATTERNS[value])
    modules.extend(_CODE128_PATTERNS[_CODE128_STOP])
    x0, y0, x1, y1 = box
    width = max(1, x1 - x0)
    height = max(1, y1 - y0)
    total = sum(modules)
    # Quiet zone ≈ 10 modules each side.
    total_with_quiet = total + 20
    unit = max(1, width // total_with_quiet)
    used = unit * total_with_quiet
    x = x0 + max(0, (width - used) // 2) + unit * 10
    bar = True
    for run in modules:
        w = unit * run
        if bar:
            draw.rectangle([x, y0, x + w - 1, y0 + height - 1], fill=0)
        x += w
        bar = not bar


def _fit_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    latin: ImageFont.ImageFont,
    thai: ImageFont.ImageFont,
    max_width: int,
) -> str:
    raw = (text or "").strip()
    if not raw:
        return ""
    if _text_length(draw, raw, latin, thai) <= max_width:
        return raw
    ellipsis = "…"
    for i in range(len(raw), 0, -1):
        candidate = raw[:i].rstrip() + ellipsis
        if _text_length(draw, candidate, latin, thai) <= max_width:
            return candidate
    return ellipsis


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    latin: ImageFont.ImageFont,
    thai: ImageFont.ImageFont,
    max_width: int,
    max_lines: int = 2,
) -> list[str]:
    raw = (text or "").strip()
    if not raw:
        return []
    words = raw.split()
    if not words:
        return []
    lines: list[str] = []
    current = words[0]
    for word in words[1:]:
        trial = current + " " + word
        if _text_length(draw, trial, latin, thai) <= max_width:
            current = trial
        else:
            lines.append(current)
            current = word
            if len(lines) == max_lines:
                break
    if len(lines) < max_lines:
        lines.append(current)
    if len(lines) == max_lines:
        lines[-1] = _fit_text(draw, lines[-1], latin, thai, max_width)
    return lines[:max_lines]


def _name_max_width(dots_mm: int) -> int:
    return _mm(dots_mm, LABEL_WIDTH_MM) - 2 * _mm(dots_mm, LABEL_PAD_MM)


def sticker_name_lines(descr: str, *, printer_model: str = "te310") -> list[str]:
    """Wrap the product name at full label width (2 lines max)."""
    profile = printer_profile(printer_model)
    dots_mm = int(profile["dots_mm"])
    probe = Image.new("1", (8, 8), 1)
    draw = ImageDraw.Draw(probe)
    latin, thai = _load_font_pair(max(16, _mm(dots_mm, NAME_FONT_MM)), bold=True)
    return _wrap_text(draw, descr, latin, thai, _name_max_width(dots_mm), max_lines=2)


def _mm_steps(preferred_mm: float, minimum_mm: float):
    """Preferred size down to the floor, in 0.1 mm steps."""
    start = int(round(preferred_mm * 10))
    stop = int(round(minimum_mm * 10))
    if start < stop:
        start = stop
    for tenths in range(start, stop - 1, -1):
        yield tenths / 10.0


def _font_pair_for_mm(dots_mm: int, mm: float, *, bold: bool, min_px: int):
    return _load_font_pair(max(min_px, _mm(dots_mm, mm)), bold=bold)


def _run_metrics(latin: ImageFont.ImageFont, thai: ImageFont.ImageFont) -> tuple[int, int]:
    latin_ascent, latin_descent = latin.getmetrics()
    thai_ascent, thai_descent = thai.getmetrics()
    return max(int(latin_ascent), int(thai_ascent)), max(int(latin_descent), int(thai_descent))


def _fit_single_line(
    draw: ImageDraw.ImageDraw,
    text: str,
    dots_mm: int,
    max_width: int,
    preferred_mm: float,
    minimum_mm: float,
    *,
    bold: bool,
    min_px: int,
) -> tuple[str, ImageFont.ImageFont | None, ImageFont.ImageFont | None]:
    """Largest font in [minimum, preferred] that fits; ellipsize only at the floor."""
    raw = (text or "").strip()
    if not raw:
        return "", None, None
    chosen: tuple[ImageFont.ImageFont, ImageFont.ImageFont] | None = None
    for mm in _mm_steps(preferred_mm, minimum_mm):
        latin, thai = _font_pair_for_mm(dots_mm, mm, bold=bold, min_px=min_px)
        chosen = (latin, thai)
        if _text_length(draw, raw, latin, thai) <= max_width:
            return raw, latin, thai
    assert chosen is not None
    latin, thai = chosen
    return _fit_text(draw, raw, latin, thai, max_width), latin, thai


def _draw_baseline_runs(
    draw: ImageDraw.ImageDraw,
    x: float,
    top: float,
    runs: list[tuple[str, ImageFont.ImageFont, ImageFont.ImageFont]],
) -> int:
    """Draw runs on one baseline. ``top`` is the top of the tallest em box."""
    if not runs:
        return 0
    metrics = [_run_metrics(latin, thai) for _, latin, thai in runs]
    max_ascent = max(ascent for ascent, _ in metrics)
    max_descent = max(descent for _, descent in metrics)
    baseline = top + max_ascent
    cursor = x
    for (text, latin, thai), (ascent, _) in zip(runs, metrics):
        _draw_mixed(draw, (cursor, baseline - ascent), text, latin, thai)
        cursor += _text_length(draw, text, latin, thai)
    return max_ascent + max_descent


def _footer_runs(
    draw: ImageDraw.ImageDraw,
    label: StickerLabel,
    dots_mm: int,
    max_width: int,
) -> list[tuple[str, ImageFont.ImageFont, ImageFont.ImageFont]]:
    """``factory | genuine`` at the footer size, price cipher a bit larger."""
    prefix = " | ".join(
        part.strip()
        for part in (label.factory_no, label.genuine_no)
        if (part or "").strip()
    )
    price = (label.price_code or "").strip()
    if not prefix and not price:
        return []

    foot_latin, foot_thai = _font_pair_for_mm(dots_mm, FOOT_FONT_MM, bold=True, min_px=12)
    sep = " | " if prefix and price else ""
    price_latin, price_thai = foot_latin, foot_thai
    for mm in _mm_steps(PRICE_FONT_MM, PRICE_FONT_MIN_MM if price else FOOT_FONT_MM):
        price_latin, price_thai = _font_pair_for_mm(dots_mm, mm, bold=True, min_px=12)
        width = 0.0
        if prefix:
            width += _text_length(draw, prefix, foot_latin, foot_thai)
        if sep:
            width += _text_length(draw, sep, foot_latin, foot_thai)
        if price:
            width += _text_length(draw, price, price_latin, price_thai)
        if width <= max_width:
            break

    price_w = _text_length(draw, price, price_latin, price_thai) if price else 0.0
    sep_w = _text_length(draw, sep, foot_latin, foot_thai) if sep else 0.0
    if price and price_w > max_width and not prefix:
        price = _fit_text(draw, price, price_latin, price_thai, max_width)
        price_w = _text_length(draw, price, price_latin, price_thai)
    if prefix:
        avail = int(max_width - price_w - sep_w)
        if avail <= 0:
            prefix = ""
            sep = ""
        else:
            prefix = _fit_text(draw, prefix, foot_latin, foot_thai, avail)
            if not prefix:
                sep = ""

    runs: list[tuple[str, ImageFont.ImageFont, ImageFont.ImageFont]] = []
    if prefix:
        runs.append((prefix, foot_latin, foot_thai))
    if sep and prefix and price:
        runs.append((sep, foot_latin, foot_thai))
    if price:
        runs.append((price, price_latin, price_thai))
    return runs


def render_label_image(label: StickerLabel, *, printer_model: str = "te310") -> Image.Image:
    """Rasterize one 50×35 mm sticker at the printer's native DPI."""
    profile = printer_profile(printer_model)
    dots_mm = int(profile["dots_mm"])
    width = _mm(dots_mm, LABEL_WIDTH_MM)
    height = _mm(dots_mm, LABEL_HEIGHT_MM)
    img = Image.new("1", (width, height), 1)
    draw = ImageDraw.Draw(img)

    pad = _mm(dots_mm, LABEL_PAD_MM)
    barcode_left = pad
    barcode_right = width - pad
    barcode_top = pad
    barcode_bottom = pad + _mm(dots_mm, BARCODE_HEIGHT_MM)
    full_w = width - pad * 2

    latin_name, thai_name = _load_font_pair(max(16, _mm(dots_mm, NAME_FONT_MM)), bold=True)
    latin_model, thai_model = _load_font_pair(max(15, _mm(dots_mm, MODEL_FONT_MM)), bold=True)
    latin_meta, thai_meta = _load_font_pair(max(11, _mm(dots_mm, BODY_FONT_MM)))

    _draw_code128(draw, label.bcode, (barcode_left, barcode_top, barcode_right, barcode_bottom))
    y = barcode_bottom + _mm(dots_mm, 0.2)
    identity, latin_id, thai_id = _fit_single_line(
        draw,
        format_identity_line(label.bcode, label.location, label.site),
        dots_mm,
        full_w,
        IDENTITY_FONT_MM,
        IDENTITY_FONT_MIN_MM,
        bold=True,
        min_px=14,
    )
    if identity and latin_id is not None and thai_id is not None:
        identity_w = _text_length(draw, identity, latin_id, thai_id)
        identity_x = pad + max(0, (full_w - identity_w) / 2)
        _draw_mixed(draw, (identity_x, y), identity, latin_id, thai_id)
        ascent, descent = _run_metrics(latin_id, thai_id)
        y += ascent + descent + _mm(dots_mm, NAME_GAP_AFTER_HEADER_MM)

    rule_y = height - _mm(dots_mm, FOOT_H_MM)
    draw.line(
        [(_mm(dots_mm, 1.2), rule_y), (width - _mm(dots_mm, 1.2), rule_y)],
        fill=0,
        width=1,
    )
    footer_runs = _footer_runs(draw, label, dots_mm, full_w)
    if footer_runs:
        _draw_baseline_runs(draw, pad, rule_y + _mm(dots_mm, FOOT_TEXT_GAP_MM), footer_runs)

    name_step = _mm(dots_mm, NAME_FONT_MM) + _mm(dots_mm, 0.15)
    for line in sticker_name_lines(label.descr, printer_model=printer_model):
        if y + name_step > rule_y - _mm(dots_mm, 0.2):
            break
        _draw_mixed(draw, (pad, y), line, latin_name, thai_name)
        y += name_step

    model = _fit_text(draw, label.model, latin_model, thai_model, full_w)
    if model and y + _mm(dots_mm, MODEL_FONT_MM) <= rule_y - _mm(dots_mm, 0.2):
        _draw_mixed(draw, (pad, y), model, latin_model, thai_model)
        y += _mm(dots_mm, MODEL_FONT_MM) + _mm(dots_mm, 0.3)

    meta = _fit_text(
        draw,
        format_meta_line(label.brand, label.unit, label.company),
        latin_meta,
        thai_meta,
        full_w,
    )
    if meta and y < rule_y - _mm(dots_mm, 0.4):
        _draw_mixed(draw, (pad, y), meta, latin_meta, thai_meta)

    return img


def render_label_png(label: StickerLabel, *, printer_model: str = "te310") -> bytes:
    img = render_label_image(label, printer_model=printer_model)
    # Scale preview to a crisp 4× logical size so the 5×3.5 cm card is readable.
    preview = img.convert("L").resize(
        (img.width * 2, img.height * 2),
        Image.Resampling.NEAREST,
    )
    buf = BytesIO()
    preview.save(buf, format="PNG")
    return buf.getvalue()


def _image_to_bitmap_bytes(img: Image.Image, *, invert: bool = False) -> tuple[int, int, bytes]:
    mono = img.convert("1")
    width, height = mono.size
    width_bytes = (width + 7) // 8
    pixels = mono.load()
    out = bytearray(width_bytes * height)
    i = 0
    for y in range(height):
        for xb in range(width_bytes):
            byte = 0
            for bit in range(8):
                x = xb * 8 + bit
                if x < width and pixels[x, y] == 0:
                    byte |= 0x80 >> bit
            out[i] = byte
            i += 1
    if invert:
        out = bytearray(b ^ 0xFF for b in out)
    return width_bytes, height, bytes(out)


def page_width_mm(profile: dict[str, Any]) -> float:
    columns = max(1, int(profile.get("columns") or 1))
    gap = float(profile.get("column_gap_mm") or 0)
    if columns <= 1:
        return LABEL_WIDTH_MM
    return LABEL_WIDTH_MM * columns + gap * (columns - 1)


def _compose_row_images(
    label_imgs: list[Image.Image],
    *,
    columns: int,
    dots_mm: int,
    column_gap_mm: float,
) -> Image.Image:
    if not label_imgs:
        raise ValueError("no stickers to compose")
    label_w, label_h = label_imgs[0].size
    gap = _mm(dots_mm, column_gap_mm) if columns > 1 else 0
    page_w = label_w * max(1, columns) + gap * max(0, columns - 1)
    page = Image.new("1", (page_w, label_h), 1)
    for i, img in enumerate(label_imgs[:columns]):
        if img.size != (label_w, label_h):
            img = img.resize((label_w, label_h), Image.Resampling.NEAREST)
        page.paste(img, (i * (label_w + gap), 0))
    return page


def _tspl_page(img: Image.Image, *, width_mm: float, copies: int, invert: bool) -> bytes:
    width_bytes, height, bitmap = _image_to_bitmap_bytes(img, invert=invert)
    polarity = f"REM {TSPL_BIT0_PRINTS_MARK}\r\n" if invert else ""
    header = (
        f"SIZE {width_mm:g} mm,{LABEL_HEIGHT_MM:g} mm\r\n"
        f"GAP {LABEL_GAP_MM:g} mm,0 mm\r\n"
        f"{polarity}"
        "DENSITY 10\r\n"
        "DIRECTION 0\r\n"
        "REFERENCE 0,0\r\n"
        "CLS\r\n"
        f"BITMAP 0,0,{width_bytes},{height},0,"
    ).encode("ascii")
    footer = f"\r\nPRINT 1,{max(1, copies)}\r\n".encode("ascii")
    return header + bitmap + footer


def build_label_tspl(label: StickerLabel, *, printer_model: str = "te310") -> bytes:
    """TSPL for one SKU. PRINT copies = received qty (one sticker per unit)."""
    return build_batch_tspl([label], printer_model=printer_model)


def build_batch_tspl(labels: Iterable[StickerLabel], *, printer_model: str = "te310") -> bytes:
    """Pack copies onto the printer's columns so two qty=1 SKUs share one row."""
    profile = printer_profile(printer_model)
    columns = max(1, int(profile.get("columns") or 1))
    invert = bool(profile.get("invert_bitmap"))
    dots_mm = int(profile["dots_mm"])
    width_mm = page_width_mm(profile)
    gap_mm = float(profile.get("column_gap_mm") or 0)

    tiles: list[Image.Image] = []
    for label in labels:
        if not label.bcode:
            continue
        copies = max(1, clamp_sticker_qty(label.qty) or 1)
        img = render_label_image(label, printer_model=printer_model)
        tiles.extend([img] * copies)
    if not tiles:
        return b""

    if columns <= 1:
        return b"".join(_tspl_page(img, width_mm=width_mm, copies=1, invert=invert) for img in tiles)

    chunks: list[bytes] = []
    for i in range(0, len(tiles), columns):
        row = _compose_row_images(
            tiles[i : i + columns],
            columns=columns,
            dots_mm=dots_mm,
            column_gap_mm=gap_mm,
        )
        chunks.append(_tspl_page(row, width_mm=width_mm, copies=1, invert=invert))
    return b"".join(chunks)


def count_copies(labels: Iterable[StickerLabel]) -> int:
    return sum(max(0, int(label.qty or 0)) for label in labels)


def is_lan_printer_host(host: str) -> bool:
    """Allow only loopback / RFC1918 / Tailscale CGNAT — no open-internet SSRF."""
    raw = (host or "").strip()
    if not raw or raw.startswith("[") or "%" in raw:
        return False
    if raw.lower() in {"localhost"}:
        return True
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        # Hostnames: only simple LAN-ish names (no dots required, no scheme).
        if "/" in raw or ":" in raw or " " in raw:
            return False
        return raw.replace("-", "").replace(".", "").isalnum() and len(raw) <= 64
    return bool(
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or (isinstance(ip, ipaddress.IPv4Address) and ip in ipaddress.ip_network("100.64.0.0/10"))
    )


def send_tspl(
    payload: bytes,
    *,
    host: str,
    port: int = PRINTER_PORT,
    timeout: float = PRINTER_TIMEOUT_SEC,
) -> None:
    if not payload:
        raise ValueError("empty TSPL payload")
    if not is_lan_printer_host(host):
        raise ValueError("printer host must be a LAN / Tailscale address")
    with socket.create_connection((host, int(port)), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall(payload)


def resolve_sticker_labels(
    lines: Iterable[dict[str, Any]],
    catalog: dict[str, dict[str, Any]] | None = None,
    *,
    site: str = "",
) -> list[StickerLabel]:
    """Merge receive lines (bcode + qty) with ICMAS catalog rows."""
    catalog = catalog or {}
    merged: dict[str, dict[str, Any]] = {}
    for raw in lines:
        bcode = str(raw.get("bcode") or "").strip()
        if not bcode:
            continue
        qty = clamp_sticker_qty(raw.get("qty") if raw.get("qty") is not None else raw.get("qty_receive"))
        if qty <= 0:
            continue
        if bcode in merged:
            merged[bcode]["qty"] = clamp_sticker_qty(merged[bcode]["qty"] + qty)
            continue
        merged[bcode] = {
            "bcode": bcode,
            "qty": qty,
            "descr": raw.get("descr") or "",
            "model": raw.get("model") or "",
        }
    out: list[StickerLabel] = []
    for bcode, raw in merged.items():
        row = dict(catalog.get(bcode) or {})
        row.setdefault("bcode", bcode)
        if raw.get("descr") and not row.get("descr"):
            row["descr"] = raw.get("descr")
        if raw.get("model") and not row.get("model"):
            row["model"] = raw.get("model")
        out.append(label_from_icmas(row, qty=int(raw["qty"]), site=site))
    return out


def validate_batch(labels: list[StickerLabel]) -> str | None:
    if not labels:
        return "ไม่มีรายการที่เลือกพิมพ์"
    copies = count_copies(labels)
    if copies <= 0:
        return "ระบุจำนวนดวงอย่างน้อย 1"
    if copies > MAX_COPIES_TOTAL:
        return f"พิมพ์ได้สูงสุด {MAX_COPIES_TOTAL} ดวงต่อครั้ง"
    return None


def sticker_config_payload(*, model: str = "te310", host: str = "") -> dict[str, Any]:
    resolved = normalize_printer_model(model)
    return {
        "printers": [
            {
                "id": p["id"],
                "label": p["label"],
                "dpi": p["dpi"],
                "dots_mm": p["dots_mm"],
                "columns": int(p.get("columns") or 1),
                "invert_bitmap": bool(p.get("invert_bitmap")),
            }
            for p in PRINTER_MODELS.values()
        ],
        "default_model": resolved,
        "default_host": (host or "").strip(),
        "label_width_mm": LABEL_WIDTH_MM,
        "label_height_mm": LABEL_HEIGHT_MM,
        "max_qty_per_line": MAX_QTY_PER_LINE,
        "max_copies_total": MAX_COPIES_TOTAL,
    }
