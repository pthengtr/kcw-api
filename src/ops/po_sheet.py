"""SYP PO vendor sheets built from POMAS/PODET (ops). Mirrors hq_po sheets."""

from __future__ import annotations

import logging
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from src.hq_po.guards import HqPoError
from src.hq_po.sheet import _parse_date, render_forms

logger = logging.getLogger(__name__)


def _num(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        number = Decimal(str(value).replace(",", "").strip())
    except Exception:
        return None
    if not number.is_finite():
        return None
    return number


def _raw(value: Any) -> str:
    return "" if value is None else str(value).strip()


def _photo_urls(bcodes: list[str]) -> dict[str, str]:
    unique: list[str] = []
    seen: set[str] = set()
    for code in bcodes:
        if code and code not in seen:
            seen.add(code)
            unique.append(code)
    if not unique:
        return {}
    try:
        from src.parts9_explorer.search import product_thumb_url
    except Exception:
        return {}
    found: dict[str, str] = {}
    for code in unique:
        try:
            url = product_thumb_url(code)
        except Exception:
            continue
        if url:
            found[code] = url
    return found


def _vendor_card(payload: dict[str, Any]) -> dict[str, str]:
    header = payload.get("header") or {}
    acctno = _raw(header.get("acctno"))
    name = _raw(header.get("acctname"))
    card = {
        "acctno": acctno,
        "name": name,
        "addr1": "",
        "addr2": "",
        "phone": "",
        "fax": "",
        "tax_id": "",
        "contact": "",
        "term": "",
    }
    if not acctno and not name:
        return card
    try:
        from src.ops.account import get_account_detail

        det = get_account_detail(acctno=acctno, site=str(payload.get("site") or "SYP"), docno=str(header.get("docno") or "") or None)
        if det:
            if _raw(det.get("acctname")):
                card["name"] = _raw(det.get("acctname"))
            card["addr1"] = _raw(det.get("addr1"))
            card["addr2"] = _raw(det.get("addr2"))
            card["phone"] = _raw(det.get("phone"))
            card["tax_id"] = _raw(det.get("tax_id"))
            card["fax"] = _raw(det.get("fax"))
            card["contact"] = _raw(det.get("contact"))
            card["term"] = _raw(det.get("term"))
    except Exception:
        logger.warning("syp po vendor card lookup failed", exc_info=True)
    return card


def _totals(payload: dict[str, Any], lines: list[dict[str, Any]]) -> dict[str, Any]:
    header = payload.get("header") or {}
    goods = sum((ln.get("amount") for ln in lines if isinstance(ln.get("amount"), Decimal)), Decimal("0"))
    header_before = _num(header.get("beforetax"))
    header_tax = _num(header.get("tax"))
    header_after = _num(header.get("aftertax"))
    if header_before is not None and header_tax is not None and header_after is not None:
        before, tax, net = header_before, header_tax, header_after
        if lines and goods and goods != before:
            # Trust the header (same as PARTS9) unless line math is clearly present.
            before = before
    else:
        goods = goods.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if any(isinstance(ln.get("amount"), Decimal) for ln in lines) else None
        if goods is None:
            return {"goods": None, "discount": None, "before": None, "tax": None, "net": None, "words": ""}
        before = goods
        tax = (before * Decimal("0.07")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        net = before + tax
    from src.pay_notes.baht_text import baht_text

    return {
        "goods": goods.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if goods is not None else None,
        "discount": Decimal("0.00"),
        "before": before.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if before is not None else None,
        "tax": tax.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if tax is not None else None,
        "net": net.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if net is not None else None,
        "words": baht_text(net) if net is not None else "",
    }


def build_po_sheet_forms(payload: dict[str, Any]) -> dict[str, str]:
    """Vendor-facing simple/full forms for one SYP PO (POMAS/PODET)."""
    if not isinstance(payload, dict):
        raise HqPoError("empty", "ไม่มีรายการสำหรับใบสั่งซื้อ")
    header = payload.get("header") or {}
    raw_lines = payload.get("lines") or []
    if not raw_lines:
        raise HqPoError("empty", "ไม่มีรายการสำหรับใบสั่งซื้อ")

    card = _vendor_card(payload)
    bcodes: list[str] = []
    lines: list[dict[str, Any]] = []
    for index, raw in enumerate(raw_lines, start=1):
        if not isinstance(raw, dict):
            continue
        qty = _num(raw.get("qty"))
        if qty is None or qty <= 0:
            continue
        bcode = _raw(raw.get("bcode"))
        price = _num(raw.get("price"))
        amount = _num(raw.get("amount"))
        if amount is None and price is not None:
            amount = (qty * price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if bcode:
            bcodes.append(bcode)
        lines.append(
            {
                "seq": index,
                "bcode": bcode,
                "name": _raw(raw.get("detail")),
                "model": "",
                "no1": "",
                "no2": _raw(raw.get("mcode")),
                "brand": "",
                "qty": qty,
                "ui": _raw(raw.get("ui")),
                "price": price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if price is not None else None,
                "amount": amount,
                "photo": "",
            }
        )
    if not lines:
        raise HqPoError("empty", "ไม่มีรายการสำหรับใบสั่งซื้อ")
    photos = _photo_urls(bcodes)
    for ln in lines:
        ln["photo"] = photos.get(ln["bcode"]) or ""

    documents = [
        {
            "docno": _raw(header.get("docno")) or _raw(payload.get("docno")),
            "docdate": _parse_date(header.get("docdate") or date.today().isoformat()),
            "vendor": card,
            "lines": lines,
            "totals": _totals(payload, lines),
        }
    ]
    return render_forms(documents)
