"""Calculation engine for HQ vendor goods receipt (v0.4).

Single source of truth for money math so the desktop UI, service
totals, and PARTS9 writer agree exactly:

- Dual-direction input: enter line total (inc-VAT / ex-VAT / Non-VAT)
  as primary, or enter unit cost and derive the total.
- Same-SKU free blending: 23 buy + 1 free (same BCODE) → stock qty
  is 24, unit cost is line_base / 24. Free qty never adds AP debt and
  never consumes PO open qty (PO consumes bill/paid qty only).
- Exact document totals: line bases are rounded to 2dp for display,
  but the header base/VAT/net are derived from the *document* total
  so 13 × 10,000 Baht stays 10,000.00 (never 9,999.99 from 2dp unit cost).
- Rounding delta (เศษสตางค์) is kept separately from discount and
  never double-deducted (7TYI / B 337657 → rounding_adj = -0.01).

Test case 7TYI / B 337657 (inclusive VAT):
  02016200 2+0 467.50 -> base 436.92
  05013240 2+0 178.50 -> base 166.82
  23051928 1+0 142.80 -> base 133.46
  07010524 23+1 1661.75 -> base 1553.04, unit 64.7099
  Total net 2450.55, base 2290.23, VAT 160.32, sum bases 2290.24
"""

from __future__ import annotations

from typing import Any

VAT_RATE = 0.07


def _f(v: Any) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def header_discount(lines_subtotal: float, payload: dict[str, Any]) -> float:
    """Header discount amount from payload. Supports baht or percent."""
    kind = str(payload.get("header_discount_type") or payload.get("discount_type") or "").lower()
    value = _f(payload.get("header_discount_value", payload.get("discount", 0)))
    if kind == "pct" or kind == "percent" or kind == "%":
        return round(max(0.0, lines_subtotal) * value / 100.0, 2)
    return round(value, 2)


def line_discount_amount(line: dict[str, Any], line_gross: float) -> float:
    kind = str(line.get("line_discount_type") or line.get("discount_type") or "").lower()
    value = _f(line.get("line_discount_value", line.get("discount", 0)))
    if kind == "pct" or kind == "percent" or kind == "%":
        return round(max(0.0, line_gross) * value / 100.0, 2)
    return round(value, 2)


def is_inclusive_vat(vat_mode: str | None, has_vat: bool) -> bool:
    mode = str(vat_mode or "").lower()
    if mode in {"non_vat", "nonvat", "none"}:
        return False
    if mode in {"inclusive", "inc", "gross", "รวมภาษี"}:
        return True
    if mode in {"exclusive", "ex", "net", "ไม่รวมภาษี"}:
        return False
    return bool(has_vat)


def compute_line(
    line: dict[str, Any],
    *,
    vat_mode: str = "inclusive",
    header_discount: float = 0.0,
    header_subtotal: float = 0.0,
) -> dict[str, Any]:
    """Compute one draft line. Pure function, no DB.

    Resolution order for line base (ex-VAT money):
    1. explicit entry totals (entry_total_inc_vat / entry_total_ex_vat)
    2. amount - header-discount share (legacy forward calc)
    3. bill_qty * cost - line discount
    Unit cost (4dp+) is base / stock_qty where stock_qty = bill + free.
    """
    bill_qty = max(0.0, _f(line.get("bill_qty", line.get("qty"))))
    free_qty = max(0.0, _f(line.get("free_qty")))
    if line.get("is_free_separate"):
        free_qty = max(0.0, _f(line.get("received_qty")) if line.get("received_qty") is not None else 0.0)
    received_qty = line.get("received_qty")
    received_qty = float(received_qty) if received_qty is not None else bill_qty
    stock_qty = bill_qty + free_qty
    if stock_qty <= 0:
        stock_qty = max(0.0, received_qty)

    cost = _f(line.get("cost"))
    has_vat = str(vat_mode or "").lower() not in {"non_vat", "nonvat", "none"}
    inclusive = is_inclusive_vat(vat_mode, has_vat)

    # --- base amount (ex-VAT) ---
    entry_inc = line.get("entry_total_inc_vat")
    entry_ex = line.get("entry_total_ex_vat")
    if entry_inc is not None and str(entry_inc) != "":
        inc = _f(entry_inc)
        base = inc / 1.07 if inclusive else inc
    elif entry_ex is not None and str(entry_ex) != "":
        base = _f(entry_ex)
    elif _f(line.get("amount")) > 0:
        base = _f(line.get("amount"))
    else:
        disc = line_discount_amount(line, bill_qty * cost)
        base = max(0.0, bill_qty * cost - disc)

    # Header discount share (pro-rata by base) when header discount > 0.
    share = 0.0
    if header_discount > 0 and header_subtotal > 0:
        share = round(base / header_subtotal * header_discount, 4) if header_subtotal else 0.0

    base_net = max(0.0, base - share)
    base_2dp = round(base_net, 2)
    vat_2dp = round(base_net * VAT_RATE, 2) if has_vat else 0.0
    total_2dp = round(base_2dp + vat_2dp, 2)

    unit_cost = (base_net / stock_qty) if stock_qty > 0 else 0.0
    return {
        "bill_qty": bill_qty,
        "free_qty": free_qty,
        "received_qty": received_qty,
        "stock_qty": stock_qty,
        "base": base_net,
        "base_before_hdisc": base,
        "base_2dp": base_2dp,
        "vat_2dp": vat_2dp,
        "total_2dp": total_2dp,
        "unit_cost": unit_cost,
        "unit_cost_4dp": round(unit_cost, 4),
        "discount_share": share,
    }


def compute_totals(
    lines: list[dict[str, Any]],
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Header totals from computed lines. Exact-doc rounding.

    Header base = round(doc_base, 2), VAT = round(doc_base * 7%, 2),
    net = base + VAT. Lines rounded to 2dp may sum to ±0.01 off the
    header; that delta is reported as `rounding_adj` (never folded into
    discount).
    """
    vat_mode = str(payload.get("vat_mode") or "inclusive").lower()
    has_vat = vat_mode not in {"non_vat", "nonvat", "none"}
    # Legacy fallback: vat_rate=7 without mode means inclusive VAT.
    if payload.get("vat_rate") in (7, "7", 7.0) and not payload.get("vat_mode"):
        vat_mode = "inclusive"
        has_vat = True

    # First pass: bases without header discount, to get subtotal.
    pre = [
        compute_line(ln, vat_mode=vat_mode)
        for ln in lines
        if str(ln.get("status") or "ok").lower() != "hold"
    ]
    subtotal = sum(p["base"] for p in pre)
    h_disc = header_discount(subtotal, payload)

    computed: list[dict[str, Any]] = []
    for ln in lines:
        c = compute_line(ln, vat_mode=vat_mode, header_discount=h_disc, header_subtotal=subtotal)
        out = dict(ln)
        out.update({
            "bill_qty": c["bill_qty"],
            "free_qty": c["free_qty"],
            "received_qty": c["received_qty"],
            "stock_qty": c["stock_qty"],
            "cost": round(c["unit_cost"], 4),
            "unit_cost": c["unit_cost"],
            "unit_cost_4dp": c["unit_cost_4dp"],
            "amount": round(c["base_before_hdisc"], 2),
            "line_base_2dp": c["base_2dp"],
            "line_vat_2dp": c["vat_2dp"],
            "line_total_2dp": c["total_2dp"],
            "is_free_separate": bool(ln.get("is_free_separate")),
            "qty": c["bill_qty"] if c["bill_qty"] > 0 else c["received_qty"],
            "doc_type": str(payload.get("doc_type") or "tax_invoice"),
        })
        computed.append(out)

    hold_ids = {id(ln) for ln in lines if str(ln.get("status") or "ok").lower() == "hold"}
    active = [c for c, ln in zip(computed, lines) if id(ln) not in hold_ids]
    doc_base_exact = sum(c["base"] for c in
                         [compute_line(ln, vat_mode=vat_mode, header_discount=h_disc, header_subtotal=subtotal)
                          for ln in lines if str(ln.get("status") or "ok").lower() != "hold"])
    header_base = round(doc_base_exact, 2)
    header_vat = round(header_base * VAT_RATE, 2) if has_vat else 0.0
    header_net = round(header_base + header_vat, 2)
    sum_line_bases = round(sum(float(c.get("line_base_2dp") or 0) for c in active), 2)
    rounding_adj = round(header_base - sum_line_bases, 2)

    return {
        "lines": computed,
        "subtotal": round(subtotal, 2),
        "discount": h_disc,
        "header_discount": h_disc,
        "vat": header_vat,
        "tax": header_vat,
        "beforetax": header_base,
        "net": header_net,
        "rounding_adj": rounding_adj,
        "vat_mode": vat_mode,
        "calc_mode": str(payload.get("calc_mode") or "reverse"),
    }


def seven_tyi_fixture() -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, float]]:
    """Regression fixture from v0.4 §5 (7TYI / B 337657)."""
    lines = [
        {"bcode": "02016200", "bill_qty": 2, "free_qty": 0, "received_qty": 2,
         "entry_total_inc_vat": 467.50, "status": "ok", "cost": 0},
        {"bcode": "05013240", "bill_qty": 2, "free_qty": 0, "received_qty": 2,
         "entry_total_inc_vat": 178.50, "status": "ok", "cost": 0},
        {"bcode": "23051928", "bill_qty": 1, "free_qty": 0, "received_qty": 1,
         "entry_total_inc_vat": 142.80, "status": "ok", "cost": 0},
        {"bcode": "07010524", "bill_qty": 23, "free_qty": 1, "received_qty": 24,
         "entry_total_inc_vat": 1661.75, "status": "ok", "cost": 0},
    ]
    payload = {"vat_mode": "inclusive", "discount": 0}
    expected = {"beforetax": 2290.23, "vat": 160.32, "net": 2450.55, "rounding_adj": -0.01}
    return lines, payload, expected
