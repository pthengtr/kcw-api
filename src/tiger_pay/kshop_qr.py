"""K SHOP Thai QR payload and shareable PNG card for TR transfer bills.

The payload is the shop's static K SHOP QR with the amount (tag 54) inserted
and the CRC (tag 63) recomputed. It carries no per-bill reference.
"""

from __future__ import annotations

import binascii
import io
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import qrcode
from PIL import Image, ImageDraw, ImageFont

from src.companion.config import get_companion_bill_settings

_FONT_DIR = Path(__file__).resolve().parents[1] / "transfer" / "fonts"
_GREEN = (16, 150, 84)
_NAVY = (17, 53, 102)


def crc16(data: str) -> str:
    return f"{binascii.crc_hqx(data.encode('utf-8'), 0xFFFF):04X}"


def parse_tlv(payload: str) -> list[tuple[str, str]]:
    fields: list[tuple[str, str]] = []
    i = 0
    while i < len(payload):
        head = payload[i : i + 4]
        if len(head) < 4 or not head.isdigit():
            raise ValueError("invalid QR payload")
        length = int(head[2:])
        value = payload[i + 4 : i + 4 + length]
        if len(value) != length:
            raise ValueError("invalid QR payload length")
        fields.append((head[:2], value))
        i += 4 + length
    return fields


def _tlv(tag: str, value: str) -> str:
    return f"{tag}{len(value):02d}{value}"


def quantize_amount(amount: Decimal | float | str) -> Decimal:
    return Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def build_kshop_payload(
    amount: Decimal | float | str, template: str | None = None
) -> str:
    template = (template or get_companion_bill_settings().kshop_qr_template).strip()
    if template[-8:-4] != "6304" or crc16(template[:-4]) != template[-4:].upper():
        raise ValueError("K SHOP QR template has an invalid checksum")
    value = quantize_amount(amount)
    if value <= 0:
        raise ValueError("QR amount must be greater than zero")
    text = f"{value:.2f}"
    if len(text) > 13:
        raise ValueError("QR amount is too large")

    fields = [(t, v) for t, v in parse_tlv(template) if t not in {"54", "63"}]
    tags = [t for t, _ in fields]
    if "53" not in tags or not ({"29", "30"} & set(tags)):
        raise ValueError("K SHOP QR template is missing required fields")
    fields.insert(tags.index("53") + 1, ("54", text))
    body = "".join(_tlv(t, v) for t, v in fields) + "6304"
    return body + crc16(body)


def _font(size: int, *, bold: bool = False) -> ImageFont.FreeTypeFont:
    name = "Sarabun-Bold.ttf" if bold else "Sarabun-Regular.ttf"
    return ImageFont.truetype(str(_FONT_DIR / name), size)


def render_kshop_card(
    payload: str,
    *,
    bill_number: str,
    amount: Decimal | float | str,
    payee: str | None = None,
) -> bytes:
    payee = payee or get_companion_bill_settings().kshop_qr_payee_name
    width, height = 720, 980
    card = Image.new("RGB", (width, height), _GREEN)
    draw = ImageDraw.Draw(card)
    draw.rounded_rectangle((40, 40, width - 40, height - 40), 28, fill="white")
    draw.rounded_rectangle(
        (40, 40, width - 40, 150), 28, fill=_NAVY, corners=(True, True, False, False)
    )
    mid = width // 2
    draw.text((mid, 95), "THAI QR PAYMENT", font=_font(44, bold=True), fill="white", anchor="mm")

    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=2, box_size=10)
    qr.add_data(payload)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white").get_image().convert("RGB")
    img = img.resize((520, 520), Image.NEAREST)
    card.paste(img, ((width - 520) // 2, 170))

    draw.text((mid, 740), f"{quantize_amount(amount):,.2f} บาท", font=_font(64, bold=True), fill="black", anchor="mm")
    draw.text((mid, 815), payee, font=_font(32, bold=True), fill=_NAVY, anchor="mm")
    draw.text((mid, 875), f"บิล {bill_number}", font=_font(32), fill=(80, 80, 80), anchor="mm")

    buf = io.BytesIO()
    card.save(buf, format="PNG")
    return buf.getvalue()
