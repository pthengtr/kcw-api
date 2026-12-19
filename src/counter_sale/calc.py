"""VAT + line totals — UI and writers share this engine."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Literal

from src.counter_sale.margin import evaluate_line_margin
from src.counter_sale.pricing import resolve_unit_price

_CENT = Decimal("0.01")
_VAT_RATE = Decimal("7")
_VAT_DIV = Decimal("107")

VatMode = Literal["inclusive", "exclusive", "non_vat"]


def money(value) -> Decimal:
    if value is None or value == "":
        return Decimal("0.00")
    return Decimal(str(value)).quantize(_CENT, rounding=ROUND_HALF_UP)


def split_inclusive(total: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    after = money(total)
    tax = (after * _VAT_RATE / _VAT_DIV).quantize(_CENT, rounding=ROUND_HALF_UP)
    before = (after - tax).quantize(_CENT, rounding=ROUND_HALF_UP)
    return before, tax, after


def add_exclusive(net: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    before = money(net)
    tax = (before * _VAT_RATE / Decimal("100")).quantize(_CENT, rounding=ROUND_HALF_UP)
    after = (before + tax).quantize(_CENT, rounding=ROUND_HALF_UP)
    return before, tax, after


def line_amount(qty: float | Decimal, unit_price: Decimal) -> Decimal:
    return money(Decimal(str(qty)) * unit_price)


def bill_totals(
    line_amounts: list[Decimal],
    *,
    vat_mode: VatMode,
) -> dict[str, Any]:
    """Aggregate line keyed amounts into BEFORETAX / TAX / AFTERTAX."""
    mode = (vat_mode or "inclusive").strip().lower()
    if mode == "non_vat":
        total = sum((money(a) for a in line_amounts), Decimal("0.00"))
        total = money(total)
        return {
            "vat_mode": "non_vat",
            "taxic": "N",
            "isvat": "N",
            "jourmode": "2",
            "beforetax": float(total),
            "tax": 0.0,
            "aftertax": float(total),
        }

    before = Decimal("0.00")
    tax = Decimal("0.00")
    after = Decimal("0.00")
    if mode == "exclusive":
        for raw in line_amounts:
            b, t, a = add_exclusive(money(raw))
            before += b
            tax += t
            after += a
        taxic = "N"
    else:
        for raw in line_amounts:
            b, t, a = split_inclusive(money(raw))
            before += b
            tax += t
            after += a
        taxic = "Y"
    return {
        "vat_mode": "exclusive" if mode == "exclusive" else "inclusive",
        "taxic": taxic,
        "isvat": "Y",
        "jourmode": "1",
        "beforetax": float(money(before)),
        "tax": float(money(tax)),
        "aftertax": float(money(after)),
    }


def calc_cart(
    lines: list[dict[str, Any]],
    *,
    vat_mode: VatMode,
    atprice: int = 1,
    below_cost_unlocked: set[str] | frozenset[str] | None = None,
) -> dict[str, Any]:
    """Live calc for UI: prices, margins, bill totals, hard-block flags."""
    unlocked = below_cost_unlocked or frozenset()
    prepared: list[dict[str, Any]] = []
    amounts: list[Decimal] = []
    blocked = False
    warn_count = 0

    for idx, raw in enumerate(lines):
        bcode = str(raw.get("bcode") or "").strip()
        qty = float(raw.get("qty") or 0)
        line_id = str(raw.get("line_id") or f"L{idx}")
        override = raw.get("price")
        prices = raw.get("prices") or {}
        use_pack = bool(raw.get("use_pack"))
        unit_price, price_tier, price_source = resolve_unit_price(
            prices,
            atprice=atprice,
            override=override,
            use_pack=use_pack,
        )
        amt = line_amount(qty, unit_price) if qty > 0 else money(0)
        amounts.append(amt)
        margin = evaluate_line_margin(
            unit_price=unit_price,
            vat_mode=vat_mode,
            fifo_unit=raw.get("fifo_unit"),
            costlast=raw.get("costlast"),
            costnet=raw.get("costnet"),
        )
        below = bool(margin.get("below_cost"))
        line_unlocked = line_id in unlocked or str(raw.get("below_cost_unlocked") or "") in {
            "1",
            "true",
            "Y",
        }
        hard_block = below and not line_unlocked
        if hard_block:
            blocked = True
        if margin.get("low_margin") and not below:
            warn_count += 1
        prepared.append(
            {
                "line_id": line_id,
                "bcode": bcode,
                "detail": str(raw.get("detail") or raw.get("descr") or "")[:80],
                "qty": qty,
                "ui": str(raw.get("ui") or "หน่วย")[:10],
                "price": float(unit_price),
                "amount": float(amt),
                "price_tier": price_tier,
                "price_source": price_source,
                "margin": margin,
                "below_cost_blocked": hard_block,
                "below_cost_unlocked": line_unlocked,
                "remark": str(raw.get("remark") or "")[:60],
            }
        )

    totals = bill_totals(amounts, vat_mode=vat_mode)
    return {
        "lines": prepared,
        "totals": totals,
        "blocked": blocked,
        "low_margin_count": warn_count,
        "atprice": int(atprice or 1),
        "block_message": (
            "ราคาต่ำกว่าทุน — ติดต่อแอดมินเพื่อปลดบล็อก หรือแก้ราคาให้ไม่ต่ำกว่าทุน"
            if blocked
            else None
        ),
    }
