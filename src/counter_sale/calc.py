"""VAT + line totals — UI and writers share this engine."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Literal

from src.counter_sale.margin import evaluate_line_margin
from src.counter_sale.pricing import resolve_unit_price
from src.counter_sale.units import apply_pack_fields

_CENT = Decimal("0.01")
_VAT_RATE = Decimal("7")
_VAT_DIV = Decimal("107")

# Canonical modes. Legacy inclusive/exclusive map to vat.
VatMode = Literal["vat", "non_vat", "inclusive", "exclusive"]


def normalize_vat_mode(vat_mode: str | None) -> Literal["vat", "non_vat"]:
    mode = (vat_mode or "vat").strip().lower()
    if mode == "non_vat":
        return "non_vat"
    # inclusive / exclusive / vat / anything else → vat sale
    return "vat"


def money(value) -> Decimal:
    if value is None or value == "":
        return Decimal("0.00")
    return Decimal(str(value)).quantize(_CENT, rounding=ROUND_HALF_UP)


def strip_inclusive(gross: Decimal) -> Decimal:
    """Pull VAT out of an ICMAS inclusive unit price (÷ 1.07).

    Keeps full Decimal precision — callers must round only after × qty
    (see ``line_amount``) so bill totals match the set inclusive sell price
    (e.g. 100 × 10 → 1,000.00, not 1,000.02 from early 2-dp unit rounding).
    """
    return money(gross) * Decimal("100") / _VAT_DIV


def add_exclusive(net: Decimal) -> tuple[Decimal, Decimal, Decimal]:
    before = money(net)
    tax = (before * _VAT_RATE / Decimal("100")).quantize(_CENT, rounding=ROUND_HALF_UP)
    after = (before + tax).quantize(_CENT, rounding=ROUND_HALF_UP)
    return before, tax, after


def line_amount(qty: float | Decimal, unit_price: Decimal) -> Decimal:
    """Round money only after qty × unit (unit may be unrounded Ex-VAT)."""
    return money(Decimal(str(qty)) * Decimal(str(unit_price)))


def line_is_vat(raw: dict[str, Any] | None) -> bool:
    """True when ICMAS ISVAT is Y (price includes VAT)."""
    if not raw:
        return False
    flag = raw.get("isvat")
    if flag is None:
        flag = raw.get("ISVAT")
    return str(flag or "").strip().upper() == "Y"


def unit_price_for_mode(
    unit_price: Decimal,
    *,
    vat_mode: str | None,
    isvat: bool,
) -> Decimal:
    """Non-VAT: as-is. VAT + ISVAT=Y: strip inclusive VAT. Else as-is (already net)."""
    mode = normalize_vat_mode(vat_mode)
    if mode == "vat" and isvat:
        return strip_inclusive(unit_price)
    return money(unit_price)


def bill_totals(
    line_amounts: list[Decimal],
    *,
    vat_mode: VatMode,
    inclusive_amounts: list[Decimal] | None = None,
) -> dict[str, Any]:
    """Aggregate line keyed amounts into BEFORETAX / TAX / AFTERTAX.

    VAT mode: line amounts are already net (Ex-VAT).
    When ``inclusive_amounts`` is provided (catalog ISVAT sell prices × qty),
    AFTERTAX keeps that set sell total and TAX = after − before — so
    inclusive→Ex-VAT→+7% does not drift (e.g. 130 → 130.00, not 130.01).
    Otherwise tax = before × 7% (exclusive-priced lines / legacy callers).
    Non-VAT: amounts as-is; tax = 0.
    """
    mode = normalize_vat_mode(vat_mode)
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

    before = money(sum((money(a) for a in line_amounts), Decimal("0.00")))
    if inclusive_amounts is not None:
        after = money(sum((money(a) for a in inclusive_amounts), Decimal("0.00")))
        tax = money(after - before)
    else:
        _, tax, after = add_exclusive(before)
    return {
        "vat_mode": "vat",
        "taxic": "N",
        "isvat": "Y",
        "jourmode": "1",
        "beforetax": float(before),
        "tax": float(tax),
        "aftertax": float(after),
    }


def calc_cart(
    lines: list[dict[str, Any]],
    *,
    vat_mode: VatMode,
    atprice: int = 1,
    below_cost_unlocked: set[str] | frozenset[str] | None = None,
) -> dict[str, Any]:
    """Live calc for UI: prices, margins, bill totals, hard-block flags."""
    mode = normalize_vat_mode(vat_mode)
    unlocked = below_cost_unlocked or frozenset()
    prepared: list[dict[str, Any]] = []
    amounts: list[Decimal] = []
    inclusive_amounts: list[Decimal] = []
    blocked = False
    warn_count = 0

    for idx, raw in enumerate(lines):
        row = apply_pack_fields(dict(raw))
        bcode = str(row.get("bcode") or "").strip()
        qty = float(row.get("qty") or 0)
        line_id = str(row.get("line_id") or f"L{idx}")
        override = row.get("price")
        prices = row.get("prices") or {}
        use_pack = bool(row.get("use_pack"))
        mtp = float(row.get("mtp") or 1) or 1.0
        if mtp <= 0:
            mtp = 1.0
        isvat = line_is_vat(row)
        # Per-line tier (staff picked PRICE1–5) wins over cart default ATPRICE.
        line_tier = row.get("atprice")
        try:
            line_atprice = int(line_tier) if line_tier is not None and str(line_tier).strip() != "" else int(atprice or 1)
        except (TypeError, ValueError):
            line_atprice = int(atprice or 1)
        if line_atprice < 1 or line_atprice > 5:
            line_atprice = int(atprice or 1) if 1 <= int(atprice or 1) <= 5 else 1
        gross, price_tier, price_source = resolve_unit_price(
            prices,
            atprice=line_atprice,
            override=override,
            use_pack=use_pack,
        )
        # Catalog ICMAS prices strip when ISVAT=Y; staff-typed override is already net.
        catalog_inclusive = (
            mode == "vat" and price_source != "override" and isvat
        )
        if price_source == "override":
            unit_net = money(gross)
        else:
            unit_net = unit_price_for_mode(gross, vat_mode=mode, isvat=isvat)
        amt = line_amount(qty, unit_net) if qty > 0 else money(0)
        amounts.append(amt)
        # Keep set inclusive sell total for bill-end VAT (tax = after − before).
        if qty > 0 and catalog_inclusive:
            inclusive_amounts.append(line_amount(qty, money(gross)))
        elif qty > 0 and mode == "vat":
            _, _, inc = add_exclusive(amt)
            inclusive_amounts.append(inc)
        else:
            inclusive_amounts.append(amt)
        # SIDET/UI unit is 2-dp; line amount may differ slightly when Ex-VAT was
        # kept precise through qty×unit (authoritative for bill totals).
        unit_price = money(unit_net)
        # Margin: PRICEM / pack sell is per pack; cost is per primary unit → × MTP.
        cost_scale = Decimal(str(mtp)) if use_pack and mtp > 1 else Decimal("1")
        fifo = row.get("fifo_unit")
        costlast = row.get("costlast")
        costnet = row.get("costnet")
        if cost_scale != 1:
            fifo = (Decimal(str(fifo)) * cost_scale) if fifo not in (None, "") else fifo
            costlast = (Decimal(str(costlast)) * cost_scale) if costlast not in (None, "") else costlast
            costnet = (Decimal(str(costnet)) * cost_scale) if costnet not in (None, "") else costnet
        margin = evaluate_line_margin(
            unit_price=unit_price,
            vat_mode=mode,
            fifo_unit=fifo,
            costlast=costlast,
            costnet=costnet,
        )
        below = bool(margin.get("below_cost"))
        line_unlocked = line_id in unlocked or str(row.get("below_cost_unlocked") or "") in {
            "1",
            "true",
            "Y",
        }
        hard_block = below and not line_unlocked
        if hard_block:
            blocked = True
        if margin.get("low_margin") and not below:
            warn_count += 1
        ui = str(row.get("ui") or "หน่วย")[:10]
        prepared.append(
            {
                "line_id": line_id,
                "bcode": bcode,
                "detail": str(row.get("detail") or row.get("descr") or "")[:80],
                "qty": qty,
                "ui": ui,
                "ui1": str(row.get("ui1") or "")[:10],
                "ui2": str(row.get("ui2") or "")[:10],
                "mtp2": float(row.get("mtp2") or 0) or None,
                "mtp": mtp,
                "use_pack": use_pack,
                "stock_qty": float(qty) * mtp if qty > 0 else 0.0,
                "price": float(unit_price),
                "gross_price": float(gross),
                "amount": float(amt),
                "isvat": "Y" if isvat else "N",
                "price_tier": price_tier,
                "price_source": price_source,
                "margin": margin,
                "below_cost_blocked": hard_block,
                "below_cost_unlocked": line_unlocked,
                "remark": str(row.get("remark") or "")[:60],
            }
        )

    totals = bill_totals(
        amounts,
        vat_mode=mode,
        inclusive_amounts=inclusive_amounts if mode == "vat" else None,
    )
    return {
        "lines": prepared,
        "totals": totals,
        "blocked": blocked,
        "low_margin_count": warn_count,
        "atprice": int(atprice or 1),
        "vat_mode": mode,
        "block_message": (
            "ราคาต่ำกว่าทุน — ติดต่อแอดมินเพื่อปลดบล็อก หรือแก้ราคาให้ไม่ต่ำกว่าทุน"
            if blocked
            else None
        ),
    }
