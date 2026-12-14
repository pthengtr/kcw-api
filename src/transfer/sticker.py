"""5×3.5 cm product barcode stickers for TSC TE310 / TTP-244 Pro (TSPL).

    30010030                    [HQ] 13B-3-3.3
    ลูกหมากแกนเลื่อนเกียร์บน/คันเร่งมือ RH
    M5000-M9540 46x6.75x12/14
    454040-95770 | 6-23-131-06
    แท้สั่ง · หน่วย · CRRK | OTSMXLTM
    [=========== CODE 128 (full width) ===========]

Thai → Sarabun; Latin / digits → Noto Sans (bundled under fonts/).
Rasterized as BITMAP (TSC built-ins are ASCII-only). Both printers are
2-across (SIZE 102×35 mm) and invert BITMAP polarity. Barcode is 8 mm
Code 128 at the bottom — no qty and no repeated BCODE under the bars.
ชื่อย่อ (ACODE) is not printed. Location comes from that site's ICMAS.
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
# Spec sizes are in pt (1 pt = 25.4/72 mm).
PT_TO_MM = 25.4 / 72.0
BCODE_FONT_PT = 11.0
SITE_BADGE_FONT_PT = 7.5
LOCATION_FONT_PT = 9.0
NAME_FONT_PT = 9.0
NAME_FONT_MIN_PT = 8.0
MODEL_FONT_PT = 8.5
PARTS_FONT_PT = 8.5
META_FONT_PT = 7.5
# Full-width Code 128 at the bottom.
BARCODE_HEIGHT_MM = 8.0
LINE_GAP_MM = 0.55
BARCODE_GAP_MM = 0.7
SITE_BADGE_PAD_X_MM = 0.45
SITE_BADGE_PAD_Y_MM = 0.2
SITE_LOC_GAP_MM = 0.55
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

# Thai → Sarabun; Latin/digits → Noto Sans. Bundled first so print hosts without
# system Thai fonts still render correctly (DejaVu draws Thai as empty boxes).
_BUNDLED_FONTS = Path(__file__).resolve().parent / "fonts"
_FONT_WEIGHT_FILES: dict[int, tuple[str, str]] = {
    400: ("Sarabun-Regular.ttf", "NotoSans-Regular.ttf"),
    500: ("Sarabun-Medium.ttf", "NotoSans-Medium.ttf"),
    600: ("Sarabun-SemiBold.ttf", "NotoSans-SemiBold.ttf"),
    700: ("Sarabun-Bold.ttf", "NotoSans-Bold.ttf"),
}
_FONT_THAI_FALLBACK = (
    Path("/usr/share/fonts/truetype/noto/NotoSansThai-Regular.ttf"),
    Path("/usr/share/fonts/truetype/noto/NotoLoopedThai-Regular.ttf"),
    Path("/usr/share/fonts/truetype/tlwg/Waree.ttf"),
)
_FONT_THAI_BOLD_FALLBACK = (
    Path("/usr/share/fonts/truetype/noto/NotoSansThai-Bold.ttf"),
    Path("/usr/share/fonts/truetype/noto/NotoLoopedThai-Bold.ttf"),
    Path("/usr/share/fonts/truetype/tlwg/Waree-Bold.ttf"),
)
_FONT_LATIN_FALLBACK = (
    Path("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"),
    Path("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"),
    Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
)
_FONT_LATIN_BOLD_FALLBACK = (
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


def _stock_check_printer() -> tuple[str, str, int | None]:
    """LAN printer configured for the stock-check service (model, host, port)."""
    try:
        from src.stock_check.config import get_stock_check_settings

        sc = get_stock_check_settings()
        return (
            (sc.stock_check_sticker_printer_model or "").strip(),
            (sc.stock_check_sticker_printer_host or "").strip(),
            int(sc.stock_check_sticker_printer_port or 0) or None,
        )
    except Exception:
        return "", "", None


def resolve_printer(model: str = "", host: str = "") -> tuple[str, str, int]:
    """Effective (model, host, port): request > TRANSFER_* > STOCK_CHECK_STICKER_* > defaults.

    Reuses the stock-check branch printer so mobile staff need not enter IP or model.
    """
    try:
        from src.transfer.config import get_transfer_settings

        settings = get_transfer_settings()
        xfer_model = (settings.transfer_sticker_printer_model or "").strip()
        xfer_host = (settings.transfer_sticker_printer_host or "").strip()
        xfer_port = int(settings.transfer_sticker_printer_port or 0) or None
    except Exception:
        xfer_model, xfer_host, xfer_port = "", "", None

    sc_model, sc_host, sc_port = _stock_check_printer()
    eff_host = (host or xfer_host or sc_host).strip()
    eff_model = normalize_printer_model(model or xfer_model or sc_model or "te310")
    if eff_host and not xfer_host and eff_host == sc_host and sc_port:
        port = sc_port
    else:
        port = xfer_port or sc_port or PRINTER_PORT
    return eff_model, eff_host, int(port)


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
    """Legacy helper: ``{location} | {HQ|SYP}``. Layout draws site as a badge."""
    loc = (location or "").strip()
    site_key = normalize_site(site)
    if loc and site_key:
        return f"{loc} | {site_key}"
    return loc or site_key


def format_identity_line(bcode: str, location: str = "", site: str = "") -> str:
    """Legacy helper kept for callers/tests; sticker no longer prints this row."""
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
    return " · ".join(parts)


def format_parts_line(genuine_no: str = "", factory_no: str = "") -> str:
    """``เบอร์แท้ | เบอร์โรงงาน`` — skip empty sides so separators stay clean."""
    parts = [p.strip() for p in (genuine_no, factory_no) if (p or "").strip()]
    return " | ".join(parts)


def format_meta_price_line(
    brand: str = "",
    unit: str = "",
    company: str = "",
    price_code: str = "",
) -> str:
    """``ยี่ห้อ · หน่วย · เจ้าหนี้ | รหัสราคา`` without dangling separators."""
    left = format_meta_line(brand, unit, company)
    price = (price_code or "").strip()
    if left and price:
        return f"{left} | {price}"
    return left or price


def format_footer_line(factory_no: str = "", genuine_no: str = "", price_code: str = "") -> str:
    """Legacy helper (old footer order). Prefer format_parts_line + price on meta."""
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


def _normalize_weight(weight: int) -> int:
    if weight >= 700:
        return 700
    if weight >= 600:
        return 600
    if weight >= 500:
        return 500
    return 400


def _font_candidates_for_weight(weight: int) -> tuple[tuple[Path, ...], tuple[Path, ...]]:
    key = _normalize_weight(weight)
    thai_name, latin_name = _FONT_WEIGHT_FILES[key]
    boldish = key >= 600
    thai = (_BUNDLED_FONTS / thai_name,) + (
        _FONT_THAI_BOLD_FALLBACK if boldish else _FONT_THAI_FALLBACK
    )
    latin = (_BUNDLED_FONTS / latin_name,) + (
        _FONT_LATIN_BOLD_FALLBACK if boldish else _FONT_LATIN_FALLBACK
    )
    return thai, latin


def _load_font_pair(
    size: int,
    *,
    bold: bool = False,
    weight: int | None = None,
) -> tuple[ImageFont.ImageFont, ImageFont.ImageFont]:
    global _thai_font_missing_logged
    resolved = _normalize_weight(700 if bold and weight is None else (weight or 400))
    thai_cands, latin_cands = _font_candidates_for_weight(resolved)
    thai = _first_font(thai_cands, size, require_thai=True)
    latin = _first_font(latin_cands, size)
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


def _pt_to_mm(pt: float) -> float:
    return float(pt) * PT_TO_MM


def _load_font_pair_pt(
    dots_mm: int,
    pt: float,
    *,
    weight: int,
    min_px: int = 8,
) -> tuple[ImageFont.ImageFont, ImageFont.ImageFont]:
    return _load_font_pair(
        max(min_px, _mm(dots_mm, _pt_to_mm(pt))),
        weight=weight,
    )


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
    *,
    fill: int = 0,
) -> None:
    x, y = xy
    for chunk, is_thai in _script_runs(text):
        font = thai if is_thai else latin
        draw.text((x, y), chunk, font=font, fill=fill)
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


def _pt_steps(preferred_pt: float, minimum_pt: float, step: float = 0.25):
    """Preferred size down to the floor."""
    pt = float(preferred_pt)
    floor = float(minimum_pt)
    if pt < floor:
        pt = floor
    while pt > floor + 1e-9:
        yield pt
        pt = round(pt - step, 4)
    yield floor


def _run_metrics(latin: ImageFont.ImageFont, thai: ImageFont.ImageFont) -> tuple[int, int]:
    latin_ascent, latin_descent = latin.getmetrics()
    thai_ascent, thai_descent = thai.getmetrics()
    return max(int(latin_ascent), int(thai_ascent)), max(int(latin_descent), int(thai_descent))


def _line_height(latin: ImageFont.ImageFont, thai: ImageFont.ImageFont) -> int:
    ascent, descent = _run_metrics(latin, thai)
    return ascent + descent


def _mixed_ink_height(
    draw: ImageDraw.ImageDraw,
    text: str,
    latin: ImageFont.ImageFont,
    thai: ImageFont.ImageFont,
) -> int:
    """Visible text height (bbox). Falls back to em-box when empty."""
    raw = text or ""
    if not raw.strip():
        return _line_height(latin, thai)
    x = 0.0
    top: float | None = None
    bottom: float | None = None
    for chunk, is_thai in _script_runs(raw):
        font = thai if is_thai else latin
        bbox = draw.textbbox((x, 0), chunk, font=font)
        top = bbox[1] if top is None else min(top, bbox[1])
        bottom = bbox[3] if bottom is None else max(bottom, bbox[3])
        x += draw.textlength(chunk, font=font)
    if top is None or bottom is None:
        return _line_height(latin, thai)
    return max(1, int(math.ceil(bottom - top)))


def _advance_for_line(
    draw: ImageDraw.ImageDraw,
    text: str,
    latin: ImageFont.ImageFont,
    thai: ImageFont.ImageFont,
    dots_mm: int,
    pt: float,
) -> int:
    """Step to the next baseline row — nominal size, not the full em box."""
    ink = _mixed_ink_height(draw, text, latin, thai)
    nominal = _mm(dots_mm, _pt_to_mm(pt))
    return max(ink, nominal)


def _fit_name_block(
    draw: ImageDraw.ImageDraw,
    descr: str,
    dots_mm: int,
    max_width: int,
) -> tuple[list[str], ImageFont.ImageFont, ImageFont.ImageFont]:
    """Prefer one line in the 8–9 pt band; wrap only when still too wide."""
    raw = (descr or "").strip()
    latin, thai = _load_font_pair_pt(dots_mm, NAME_FONT_PT, weight=600, min_px=10)
    if not raw:
        return [], latin, thai
    # Spec band is 8–9 pt; allow a hair under 8 pt to keep one line before wrapping.
    for pt in _pt_steps(NAME_FONT_PT, 7.5):
        latin, thai = _load_font_pair_pt(dots_mm, pt, weight=600, min_px=10)
        if _text_length(draw, raw, latin, thai) <= max_width:
            return [raw], latin, thai
    latin, thai = _load_font_pair_pt(dots_mm, NAME_FONT_MIN_PT, weight=600, min_px=10)
    return _wrap_text(draw, raw, latin, thai, max_width, max_lines=2), latin, thai


def sticker_name_lines(descr: str, *, printer_model: str = "te310") -> list[str]:
    """Wrap / autofit the product name at full label width (2 lines max)."""
    profile = printer_profile(printer_model)
    dots_mm = int(profile["dots_mm"])
    probe = Image.new("1", (8, 8), 1)
    draw = ImageDraw.Draw(probe)
    lines, _latin, _thai = _fit_name_block(draw, descr, dots_mm, _name_max_width(dots_mm))
    return lines


def _draw_site_badge(
    draw: ImageDraw.ImageDraw,
    *,
    site: str,
    right: float,
    baseline: float,
    ascent: int,
    descent: int,
    latin: ImageFont.ImageFont,
    thai: ImageFont.ImageFont,
    dots_mm: int,
) -> float:
    """Draw white HQ/SYP on a black pill; return the left edge of the badge."""
    text = normalize_site(site)
    if not text:
        return right
    pad_x = _mm(dots_mm, SITE_BADGE_PAD_X_MM)
    pad_y = _mm(dots_mm, SITE_BADGE_PAD_Y_MM)
    text_w = _text_length(draw, text, latin, thai)
    box_w = text_w + pad_x * 2
    box_h = ascent + descent + pad_y * 2
    x1 = right
    x0 = x1 - box_w
    y1 = baseline + descent + pad_y
    y0 = y1 - box_h
    draw.rectangle([int(x0), int(y0), int(x1) - 1, int(y1) - 1], fill=0)
    _draw_mixed(draw, (x0 + pad_x, baseline - ascent), text, latin, thai, fill=1)
    return x0


def _draw_header_row(
    draw: ImageDraw.ImageDraw,
    label: StickerLabel,
    *,
    pad: int,
    full_w: int,
    y: float,
    dots_mm: int,
) -> float:
    """BCODE left; HQ/SYP black badge + location right. Returns y after the row."""
    bcode = (label.bcode or "").strip()
    site = normalize_site(label.site)
    location = (label.location or "").strip()

    latin_code, thai_code = _load_font_pair_pt(dots_mm, BCODE_FONT_PT, weight=700, min_px=12)
    latin_site, thai_site = _load_font_pair_pt(dots_mm, SITE_BADGE_FONT_PT, weight=700, min_px=9)
    latin_loc, thai_loc = _load_font_pair_pt(dots_mm, LOCATION_FONT_PT, weight=600, min_px=10)

    metrics = []
    if bcode:
        metrics.append(_run_metrics(latin_code, thai_code))
    if site:
        metrics.append(_run_metrics(latin_site, thai_site))
    if location:
        metrics.append(_run_metrics(latin_loc, thai_loc))
    if not metrics:
        return y
    max_ascent = max(a for a, _ in metrics)
    max_descent = max(d for _, d in metrics)
    baseline = y + max_ascent
    right = float(pad + full_w)

    if location:
        # Prefer full location text — shrink before ellipsizing.
        avail_guess = full_w
        if bcode:
            avail_guess = max(
                40,
                int(
                    full_w
                    - _text_length(draw, bcode, latin_code, thai_code)
                    - _mm(dots_mm, 2.0)
                    - (
                        _text_length(draw, site, latin_site, thai_site)
                        + 2 * _mm(dots_mm, SITE_BADGE_PAD_X_MM)
                        + _mm(dots_mm, SITE_LOC_GAP_MM)
                        if site
                        else 0
                    )
                ),
            )
        loc_text = location
        for pt in _pt_steps(LOCATION_FONT_PT, 6.5):
            latin_loc, thai_loc = _load_font_pair_pt(dots_mm, pt, weight=600, min_px=9)
            if _text_length(draw, location, latin_loc, thai_loc) <= avail_guess:
                loc_text = location
                break
        else:
            loc_text = _fit_text(draw, location, latin_loc, thai_loc, avail_guess)
        loc_w = _text_length(draw, loc_text, latin_loc, thai_loc)
        _draw_mixed(draw, (right - loc_w, baseline - _run_metrics(latin_loc, thai_loc)[0]), loc_text, latin_loc, thai_loc)
        right -= loc_w
        if site:
            right -= _mm(dots_mm, SITE_LOC_GAP_MM)

    if site:
        right = _draw_site_badge(
            draw,
            site=site,
            right=right,
            baseline=baseline,
            ascent=_run_metrics(latin_site, thai_site)[0],
            descent=_run_metrics(latin_site, thai_site)[1],
            latin=latin_site,
            thai=thai_site,
            dots_mm=dots_mm,
        )

    if bcode:
        max_bcode_w = max(20, int(right - pad - _mm(dots_mm, 0.8)))
        code_text = bcode
        for pt in _pt_steps(BCODE_FONT_PT, 8.0):
            latin_code, thai_code = _load_font_pair_pt(dots_mm, pt, weight=700, min_px=11)
            if _text_length(draw, bcode, latin_code, thai_code) <= max_bcode_w:
                code_text = bcode
                break
        else:
            code_text = _fit_text(draw, bcode, latin_code, thai_code, max_bcode_w)
        _draw_mixed(
            draw,
            (pad, baseline - _run_metrics(latin_code, thai_code)[0]),
            code_text,
            latin_code,
            thai_code,
        )

    return y + max_ascent + max_descent


def render_label_image(label: StickerLabel, *, printer_model: str = "te310") -> Image.Image:
    """Rasterize one 50×35 mm sticker at the printer's native DPI."""
    profile = printer_profile(printer_model)
    dots_mm = int(profile["dots_mm"])
    width = _mm(dots_mm, LABEL_WIDTH_MM)
    height = _mm(dots_mm, LABEL_HEIGHT_MM)
    img = Image.new("1", (width, height), 1)
    draw = ImageDraw.Draw(img)

    pad = _mm(dots_mm, LABEL_PAD_MM)
    full_w = width - pad * 2
    gap = _mm(dots_mm, LINE_GAP_MM)
    barcode_h = _mm(dots_mm, BARCODE_HEIGHT_MM)
    barcode_bottom = height - pad
    barcode_top = barcode_bottom - barcode_h
    text_bottom = barcode_top - _mm(dots_mm, BARCODE_GAP_MM)

    def _emit(
        text: str,
        *,
        preferred_pt: float,
        min_pt: float,
        weight: int,
        min_px: int,
        ellipsize: bool,
    ) -> None:
        nonlocal y
        raw = (text or "").strip()
        if not raw:
            return
        used_pt = preferred_pt
        latin, thai = _load_font_pair_pt(dots_mm, preferred_pt, weight=weight, min_px=min_px)
        shown = raw
        for pt in _pt_steps(preferred_pt, min_pt):
            latin, thai = _load_font_pair_pt(dots_mm, pt, weight=weight, min_px=min_px)
            used_pt = pt
            if _text_length(draw, raw, latin, thai) <= full_w:
                shown = raw
                break
        else:
            if not ellipsize:
                # Keep full genuine/factory text even if slightly tight.
                shown = raw
            else:
                shown = _fit_text(draw, raw, latin, thai, full_w)
        if not shown:
            return
        line_h = _advance_for_line(draw, shown, latin, thai, dots_mm, used_pt)
        if y + line_h > text_bottom:
            return
        _draw_mixed(draw, (pad, y), shown, latin, thai)
        y += line_h + gap

    y = float(pad)
    y = _draw_header_row(draw, label, pad=pad, full_w=full_w, y=y, dots_mm=dots_mm)
    y += gap

    name_lines, latin_name, thai_name = _fit_name_block(draw, label.descr, dots_mm, full_w)
    # Name size after autofit is between ~7.5–9 pt; use mid for advance.
    name_pt = NAME_FONT_PT
    if name_lines and _text_length(draw, name_lines[0], latin_name, thai_name) > full_w * 0.98:
        name_pt = NAME_FONT_MIN_PT
    for i, line in enumerate(name_lines):
        line_h = _advance_for_line(draw, line, latin_name, thai_name, dots_mm, name_pt)
        if y + line_h > text_bottom:
            break
        _draw_mixed(draw, (pad, y), line, latin_name, thai_name)
        y += line_h
        if i + 1 < len(name_lines):
            y += _mm(dots_mm, 0.15)
    if name_lines:
        y += gap

    _emit(
        label.model,
        preferred_pt=MODEL_FONT_PT,
        min_pt=6.5,
        weight=500,
        min_px=9,
        ellipsize=True,
    )
    _emit(
        format_parts_line(label.genuine_no, label.factory_no),
        preferred_pt=PARTS_FONT_PT,
        min_pt=6.0,
        weight=500,
        min_px=9,
        ellipsize=False,
    )
    _emit(
        format_meta_price_line(label.brand, label.unit, label.company, label.price_code),
        preferred_pt=META_FONT_PT,
        min_pt=5.5,
        weight=400,
        min_px=8,
        ellipsize=True,
    )

    _draw_code128(draw, label.bcode, (pad, barcode_top, width - pad, barcode_bottom))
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
