"""Calculation engine for HQ vendor goods receipt (v0.4).

Single source of truth for money math so the desktop UI, service
totals, and PARTS9 writer agree exactly:

- Dual-direction input: enter line total (inc-VAT / ex-VAT / Non-VAT)
  as primary, or enter unit cost and derive the total.
- Same-SKU free blending: 23 buy + 1 free (same BCODE) → stock qty
  is 24, unit cost is line_base / 24. Free qty never adds AP debt and
  never consumes PO open qty (PO consumes bill/paid qty only).
- Bill-style entry: key price/unit (`bill_price`) or the printed line
  total (`line_total`) in the bill's own basis, plus line discount
  (% or baht); unit cost is derived after discount and VAT removal.
- Exact document totals: line bases are rounded to 2dp for display,
  but the header base/VAT/net are derived from the *document* total
  (discounted in the bill's basis) so 13 × 10,000 Baht stays 10,000.00
  and 765 inc-VAT less 10% is 643.46 + 45.04 = 688.50.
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

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

VAT_RATE = 0.07
# Largest เศษสตางค์ the operator may absorb to match the vendor's printed net.
MAX_NET_ADJUST = 1.00


def _f(v: Any) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def r2(v: Any) -> float:
    """Round half-up to 2dp (bill style), immune to binary float artefacts."""
    try:
        d = Decimal(repr(round(float(v or 0), 8)))
    except Exception:
        return 0.0
    return float(d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def resolve_bill_unit_price(line: dict[str, Any]) -> float:
    """Keyed bill unit in the bill's own money basis (per line UI).

    Prefer explicit ``bill_price``. Overlay persists entry as
    ``entry_total_inc_vat`` / ``entry_total_ex_vat`` (no ``bill_price``
    column), so rebuild as ``(line total after discount + discount) /
    bill_qty`` — same figure ``compute_line`` exposes as ``bill_price``.
    """
    try:
        explicit = float(line.get("bill_price") or 0)
    except (TypeError, ValueError):
        explicit = 0.0
    if explicit > 0:
        return round(explicit, 4)

    qty = _f(line.get("bill_qty", line.get("qty")))
    if qty <= 0:
        return 0.0
    disc = _f(line.get("line_discount_amount"))
    if disc <= 0:
        disc = _f(line.get("discount"))

    total = None
    for key in ("entry_total_inc_vat", "entry_total_ex_vat", "line_total"):
        raw = line.get(key)
        if raw is not None and str(raw).strip() != "":
            total = _f(raw)
            break
    if total is None:
        return 0.0
    return round((max(0.0, total) + max(0.0, disc)) / qty, 4)


def icmas_purchase_costs(
    *,
    unit_cost: float,
    bill_price: float | None = None,
    mtp: float = 1.0,
    vat_mode: str = "inclusive",
    billdate: Any = None,
) -> dict[str, Any]:
    """ICMAS cost stamps for a vendor receive — native Kacc9 / PARTS9 parity.

    Observed on HQ PARTS9 VAT receives where ``DATELAST = BILLDATE``:

    - ``COSTLAST`` — blended primary-unit cost after line discount / same-SKU
      free (ex-VAT when the bill has VAT). Same value hq-receive already wrote.
    - ``COSTNET`` — ทุนสุทธิ = ``COSTLAST × 1.07`` on VAT bills (2dp), else
      ``COSTLAST``.
    - ``COSTSET1`` — ราคาตั้ง = keyed bill unit price in the bill's own money
      basis (inc-VAT when inclusive; ex-VAT when exclusive / Non-VAT), per
      primary unit (divide by MTP for packs). Native Kacc9 keeps
      ``COSTSET1 ≈ PIDET.PRICE`` (writer stamps ``PRICE`` from ``bill_price``).
      When ``bill_price`` is missing: inclusive VAT → ``COSTNET``, else
      ``COSTLAST``.
    - ``DATELAST`` — receive / bill date.

    Does not touch sell prices (``PRICE1``…). Returns ``{}`` when ``unit_cost``
    is not positive so callers skip the cost columns.
    """
    costlast = round(_f(unit_cost), 4)
    if costlast <= 0:
        return {}
    mode = str(vat_mode or "").lower()
    has_vat = mode not in {"non_vat", "nonvat", "none"}
    inclusive = is_inclusive_vat(mode, has_vat)
    costnet = r2(costlast * (1.0 + VAT_RATE)) if has_vat else r2(costlast)

    mtp_f = _f(mtp)
    if mtp_f <= 0:
        mtp_f = 1.0
    if bill_price is not None and _f(bill_price) > 0:
        # Keep the bill's own basis (do not strip VAT) — native COSTSET1 ≈ PRICE.
        costset1 = round(_f(bill_price) / mtp_f, 4)
    elif inclusive:
        costset1 = costnet
    else:
        costset1 = costlast

    out: dict[str, Any] = {
        "costlast": costlast,
        "costnet": costnet,
        "costset1": costset1,
    }
    if billdate is not None:
        out["datelast"] = billdate
    return out


def _is_pct(kind: Any) -> bool:
    return str(kind or "").lower() in {"pct", "percent", "%"}


def parse_discount_steps(raw: Any) -> list[float]:
    """Split a typed discount like "1+0.50" / "10+5+2%" into numeric steps.

    Blank or unparsable parts count as 0; negatives are clamped to 0.
    """
    if raw is None or isinstance(raw, bool):
        return []
    if isinstance(raw, (int, float)):
        return [max(0.0, float(raw))]
    text = str(raw).replace("%", "").replace(",", "").replace("＋", "+")
    steps: list[float] = []
    for part in text.split("+"):
        part = part.strip()
        if not part:
            continue
        try:
            steps.append(max(0.0, float(part)))
        except ValueError:
            steps.append(0.0)
    return steps


def line_discount_steps(line: dict[str, Any]) -> list[float]:
    """Typed line discount steps (`line_discount_text` wins over the numeric value)."""
    text = line.get("line_discount_text")
    if text is not None and str(text).strip() != "":
        return parse_discount_steps(text)
    raw = line.get("line_discount_value")
    if raw is None or raw == "":
        raw = line.get("discount", 0)
    return parse_discount_steps(raw)


def line_discount_text(line: dict[str, Any]) -> str:
    """Discount exactly as keyed when it has more than one step (else "")."""
    text = line.get("line_discount_text")
    if text is None or str(text).strip() == "":
        raw = line.get("line_discount_value")
        text = raw if isinstance(raw, str) else ""
    text = str(text).replace("%", "").replace(" ", "").strip()
    return text if len(parse_discount_steps(text)) > 1 else ""


def _pct_factor(steps: list[float]) -> float:
    """Remaining fraction after successive percentage discounts (1+0.5 -> 0.99*0.995)."""
    factor = 1.0
    for s in steps:
        factor *= 1.0 - min(s, 100.0) / 100.0
    return factor


def line_discount_effective(line: dict[str, Any]) -> float:
    """Single number for the numeric DB column: combined % (pct) or summed baht."""
    steps = line_discount_steps(line)
    kind = line.get("line_discount_type") or line.get("discount_type")
    if _is_pct(kind):
        return round((1.0 - _pct_factor(steps)) * 100.0, 6)
    return sum(steps)


def header_discount(
    lines_subtotal: float, payload: dict[str, Any], *, legacy_factor: float = 1.0
) -> float:
    """Header discount amount from payload. Supports baht or percent.

    `lines_subtotal` must be in the bill's own price basis (inc-VAT for
    inclusive bills) so the discount matches what the vendor printed.
    The legacy plain `discount` key was an ex-VAT baht amount; pass
    `legacy_factor` (1.07 on inclusive bills) to lift it into bill basis.
    """
    return r2(sum(header_discount_steps(lines_subtotal, payload, legacy_factor=legacy_factor)))


def header_discount_chain(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """Normalised header discount steps: `[{"type": "pct"|"baht", "value": x}]`.

    `header_discounts` (list) carries cascading steps (e.g. 15% then 2.73%).
    Without it the legacy single `header_discount_type/value` pair applies.
    """
    steps = payload.get("header_discounts")
    if isinstance(steps, list) and steps:
        out = []
        for s in steps:
            if not isinstance(s, dict):
                continue
            kind = "pct" if _is_pct(s.get("type") or s.get("discount_type")) else "baht"
            out.append({"type": kind, "value": max(0.0, _f(s.get("value")))})
        return out
    return []


def header_discount_steps(
    lines_subtotal: float, payload: dict[str, Any], *, legacy_factor: float = 1.0
) -> list[float]:
    """Baht amount of each header discount step, in the bill's price basis.

    Every step is taken from the balance left after the previous steps
    (15% then 2.73% of 759.50 -> 113.93 + 17.62), each rounded to 2dp so the
    total matches the vendor's printed discount.
    """
    chain = header_discount_chain(payload)
    remaining = r2(max(0.0, lines_subtotal))
    if not chain:
        kind = payload.get("header_discount_type") or payload.get("discount_type")
        raw = payload.get("header_discount_value")
        legacy = raw is None or raw == ""
        if legacy:
            raw = payload.get("discount", 0)
        chain = [{
            "type": "pct" if _is_pct(kind) else "baht",
            "value": max(0.0, _f(raw)),
            "factor": legacy_factor if legacy else 1.0,
        }]
    amounts: list[float] = []
    for step in chain:
        value = step["value"]
        if step["type"] == "pct":
            amount = r2(remaining * min(value, 100.0) / 100.0)
        else:
            amount = r2(value * step.get("factor", 1.0))
        amount = min(amount, remaining)
        remaining = r2(remaining - amount)
        amounts.append(amount)
    return amounts


def line_discount_amount(line: dict[str, Any], line_gross: float) -> float:
    kind = line.get("line_discount_type") or line.get("discount_type")
    steps = line_discount_steps(line)
    if _is_pct(kind):
        # Cascading: each step comes off the balance left by the previous one,
        # rounded to 2dp like the printed bill (2,000 less 1+0.50% = 1,970.10).
        remaining = max(0.0, line_gross)
        total = 0.0
        for s in steps:
            amount = min(r2(remaining * min(s, 100.0) / 100.0), remaining)
            remaining = r2(remaining - amount)
            total += amount
        return r2(total)
    return r2(sum(steps))


def is_inclusive_vat(vat_mode: str | None, has_vat: bool) -> bool:
    mode = str(vat_mode or "").lower()
    if mode in {"non_vat", "nonvat", "none"}:
        return False
    if mode in {"inclusive", "inc", "gross", "รวมภาษี"}:
        return True
    if mode in {"exclusive", "ex", "net", "ไม่รวมภาษี"}:
        return False
    return bool(has_vat)


def line_entry(line: dict[str, Any]) -> dict[str, float] | None:
    """Resolve a line keyed from the vendor bill (price/unit or line total).

    Both are in the bill's own basis (inc-VAT / ex-VAT / Non-VAT):
    - entry_mode "price" (default when `bill_price` is present):
      total = bill_qty * bill_price - line discount
    - entry_mode "total" (`line_total` = amount printed after discount):
      price is derived back as (total + discount) / bill_qty.
    Returns None for legacy lines that carry neither field.
    """
    mode = str(line.get("entry_mode") or "").lower()
    if mode not in {"price", "total"}:
        if "bill_price" in line:
            mode = "price"
        elif line.get("line_total") is not None:
            mode = "total"
        else:
            return None
    qty = max(0.0, _f(line.get("bill_qty", line.get("qty"))))
    kind = line.get("line_discount_type") or line.get("discount_type")
    steps = line_discount_steps(line)
    if mode == "total":
        total = r2(max(0.0, _f(line.get("line_total"))))
        if _is_pct(kind):
            factor = max(_pct_factor(steps), 0.0001)
            disc = r2(total / factor - total)
        else:
            disc = r2(sum(steps))
        price = (total + disc) / qty if qty > 0 else 0.0
    else:
        price = max(0.0, _f(line.get("bill_price")))
        gross = qty * price
        disc = line_discount_amount(line, gross)
        total = r2(max(0.0, gross - disc))
    return {"total": total, "discount": disc, "price": price}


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
    2. bill entry (`bill_price` x qty - discount, or `line_total`)
    3. amount - header-discount share (legacy forward calc)
    4. bill_qty * cost - line discount
    Unit cost (4dp+) is base / stock_qty where stock_qty = bill + free.
    `header_discount` / `header_subtotal` are ex-VAT money.
    """
    bill_qty = max(0.0, _f(line.get("bill_qty", line.get("qty"))))
    free_qty = max(0.0, _f(line.get("free_qty")))
    if line.get("is_free_separate"):
        free_qty = max(0.0, _f(line.get("received_qty")) if line.get("received_qty") is not None else 0.0)
    received_qty = line.get("received_qty")
    received_qty = float(received_qty) if received_qty is not None else bill_qty
    mtp = _f(line.get("mtp"))
    if mtp <= 0:
        mtp = 1.0
    stock_qty = bill_qty + free_qty
    if stock_qty <= 0:
        stock_qty = max(0.0, received_qty)
    # Pack unit (UI2): convert to primary stock units for ทุน/หน่วย and ICMAS.
    stock_qty = stock_qty * mtp

    cost = _f(line.get("cost"))
    has_vat = str(vat_mode or "").lower() not in {"non_vat", "nonvat", "none"}
    inclusive = is_inclusive_vat(vat_mode, has_vat)
    divisor = 1.0 + VAT_RATE

    # --- base amount (ex-VAT) and the same line in the bill's own basis ---
    entry_inc = line.get("entry_total_inc_vat")
    entry_ex = line.get("entry_total_ex_vat")
    has_inc = entry_inc is not None and str(entry_inc) != ""
    has_ex = entry_ex is not None and str(entry_ex) != ""
    entry = None if (has_inc or has_ex) else line_entry(line)
    disc_amt = max(0.0, _f(line.get("discount")))
    if has_inc:
        inc = _f(entry_inc)
        base = inc / divisor if inclusive else inc
        bill_total = inc if inclusive else base
    elif has_ex:
        base = _f(entry_ex)
        bill_total = r2(base * divisor) if inclusive else base
    elif entry is not None:
        total = entry["total"]
        base = total / divisor if inclusive else total
        bill_total = total
        disc_amt = entry["discount"]
    elif _f(line.get("amount")) > 0:
        base = _f(line.get("amount"))
        bill_total = r2(base * divisor) if inclusive else base
    else:
        disc_amt = line_discount_amount(line, bill_qty * cost)
        base = max(0.0, bill_qty * cost - disc_amt)
        bill_total = r2(base * divisor) if inclusive else base
    if entry is not None:
        bill_price = entry["price"]
    else:
        bill_price = (bill_total + disc_amt) / bill_qty if bill_qty > 0 else 0.0

    # Header discount share (pro-rata by base) when header discount > 0.
    share = 0.0
    if header_discount > 0 and header_subtotal > 0:
        share = round(base / header_subtotal * header_discount, 4) if header_subtotal else 0.0

    base_net = max(0.0, base - share)
    base_2dp = r2(base_net)
    vat_2dp = r2(base_net * VAT_RATE) if has_vat else 0.0
    total_2dp = r2(base_2dp + vat_2dp)

    unit_cost = (base_net / stock_qty) if stock_qty > 0 else 0.0
    return {
        "bill_qty": bill_qty,
        "free_qty": free_qty,
        "received_qty": received_qty,
        "stock_qty": stock_qty,
        "mtp": mtp,
        "base": base_net,
        "base_before_hdisc": base,
        "base_2dp": base_2dp,
        "vat_2dp": vat_2dp,
        "total_2dp": total_2dp,
        "unit_cost": unit_cost,
        "unit_cost_4dp": round(unit_cost, 4),
        "discount_share": share,
        "bill_total": bill_total,
        "bill_price": bill_price,
        "line_discount_amount": disc_amt,
    }


def compute_totals(
    lines: list[dict[str, Any]],
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Header totals from computed lines, matching the vendor's own bill.

    The header is derived from the document total in the bill's basis:
    - inclusive: net = sum(line totals) - discount; base = round(net / 1.07);
      VAT = net - base (765 inc-VAT less 10% -> 643.46 + 45.04 = 688.50)
    - exclusive: base = sum(line totals) - discount; VAT = round(base * 7%)
    - non_vat:   base = net = sum(line totals) - discount
    The header discount (% or baht) applies in that same basis. Lines
    rounded to 2dp may sum to ±0.01 off the header; that delta is reported
    as `rounding_adj` (never folded into discount).

    `net_adjust` (or `bill_net` + `accept_rounding`) absorbs a small
    เศษสตางค์ difference (|x| <= MAX_NET_ADJUST) so the net equals the
    vendor's printed net. It lands in VAT (exclusive), base+VAT (inclusive)
    or base (non-VAT) — never in the lines.
    """
    vat_mode = str(payload.get("vat_mode") or "inclusive").lower()
    has_vat = vat_mode not in {"non_vat", "nonvat", "none"}
    # Legacy fallback: vat_rate=7 without mode means inclusive VAT.
    if payload.get("vat_rate") in (7, "7", 7.0) and not payload.get("vat_mode"):
        vat_mode = "inclusive"
        has_vat = True
    inclusive = is_inclusive_vat(vat_mode, has_vat)
    divisor = 1.0 + VAT_RATE

    active_idx = [
        i for i, ln in enumerate(lines)
        if str(ln.get("status") or "ok").lower() != "hold"
    ]
    pre = {i: compute_line(lines[i], vat_mode=vat_mode) for i in active_idx}
    subtotal_bill = r2(sum(p["bill_total"] for p in pre.values()))
    discount_steps = header_discount_steps(
        subtotal_bill, payload, legacy_factor=divisor if inclusive else 1.0
    )
    discount_bill = r2(sum(discount_steps))
    net_bill = r2(subtotal_bill - discount_bill)

    # ex-VAT figures for line cost allocation
    subtotal_ex = sum(p["base"] for p in pre.values())
    discount_ex = discount_bill / divisor if inclusive else discount_bill

    if has_vat and inclusive:
        base0 = r2(net_bill / divisor)
        vat0 = r2(net_bill - base0)
        net0 = net_bill
    elif has_vat:
        base0 = net_bill
        vat0 = r2(base0 * VAT_RATE)
        net0 = r2(base0 + vat0)
    else:
        base0, vat0, net0 = net_bill, 0.0, net_bill

    adj = 0.0
    raw_adj = payload.get("net_adjust")
    bill_net = payload.get("bill_net")
    has_bill_net = bill_net is not None and str(bill_net) != ""
    if raw_adj is not None and str(raw_adj) != "":
        adj = r2(_f(raw_adj))
    elif payload.get("accept_rounding") and has_bill_net:
        adj = r2(_f(bill_net) - net0)
    if abs(adj) > MAX_NET_ADJUST + 1e-9:
        adj = 0.0

    header_base, header_vat, header_net = base0, vat0, net0
    if adj:
        header_net = r2(net0 + adj)
        if has_vat and inclusive:
            header_base = r2(header_net / divisor)
            header_vat = r2(header_net - header_base)
        elif has_vat:
            header_vat = r2(vat0 + adj)
        else:
            header_base = header_net

    computed: list[dict[str, Any]] = []
    for i, ln in enumerate(lines):
        c = compute_line(
            ln,
            vat_mode=vat_mode,
            header_discount=discount_ex,
            header_subtotal=subtotal_ex,
        )
        out = dict(ln)
        out.update({
            "bill_qty": c["bill_qty"],
            "free_qty": c["free_qty"],
            "received_qty": c["received_qty"],
            "stock_qty": c["stock_qty"],
            "mtp": c["mtp"],
            "cost": round(c["unit_cost"], 4),
            "unit_cost": c["unit_cost"],
            "unit_cost_4dp": c["unit_cost_4dp"],
            "amount": r2(c["base_before_hdisc"]),
            "line_base_2dp": c["base_2dp"],
            "line_vat_2dp": c["vat_2dp"],
            "line_total_2dp": c["total_2dp"],
            "bill_price": c["bill_price"],
            "line_total": c["bill_total"],
            "line_discount_amount": c["line_discount_amount"],
            "is_free_separate": bool(ln.get("is_free_separate")),
            "qty": c["bill_qty"] if c["bill_qty"] > 0 else c["received_qty"],
            "doc_type": str(payload.get("doc_type") or "tax_invoice"),
        })
        computed.append(out)

    active = [c for i, c in enumerate(computed) if i in pre]
    sum_line_amounts = round(sum(float(c.get("amount") or 0) for c in active), 2)
    subtotal_ex_2dp = r2(subtotal_ex)
    # PIMAS.DISCOUNT: ex-VAT discount chosen so SUM(PIDET.AMOUNT) - DISCOUNT
    # = BEFORETAX to the satang (line rounding folds into it only when a
    # header discount exists; without one `rounding_adj` carries the delta).
    if discount_bill > 0:
        discount_ex_2dp = max(0.0, r2(sum_line_amounts - header_base))
    else:
        discount_ex_2dp = 0.0
    rounding_adj = r2(header_base - (sum_line_amounts - discount_ex_2dp))

    return {
        "lines": computed,
        # ex-VAT money (what PIDET.AMOUNT / PIMAS.DISCOUNT carry)
        "subtotal": subtotal_ex_2dp,
        "discount": discount_ex_2dp,
        "header_discount": discount_ex_2dp,
        # bill-basis money (what the vendor printed / the desktop shows)
        "subtotal_bill": subtotal_bill,
        "discount_bill": discount_bill,
        "discount_steps": discount_steps,
        "vat": header_vat,
        "tax": header_vat,
        "beforetax": header_base,
        "net": header_net,
        "net_calc": net0,
        "net_adjust": adj,
        "bill_net": _f(bill_net) if has_bill_net else None,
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
