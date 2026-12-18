"""Plan retrospective ICMAS COSTNET / DATELAST / COSTSET1 after hq-receive gap.

Pure helpers used by ``scripts/remediate_hq_receive_icmas_costs.py`` (dry-run
default; ``COSTSET1`` review-only).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from src.hq_receive.calc import icmas_purchase_costs

COST_MATCH_TOL = 0.02


def _f(v: Any) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def as_date(v: Any) -> date | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    text_v = str(v).strip()
    if not text_v:
        return None
    try:
        return datetime.fromisoformat(text_v[:10]).date()
    except ValueError:
        return None


def classify_cost_row(
    *,
    bcode: str,
    billno: str,
    billdate: Any,
    unit_cost: float,
    has_vat: bool,
    remarks: str,
    costlast: float,
    costnet: float,
    costset1: float,
    datelast: Any,
    bill_price: float | None = None,
    mtp: float = 1.0,
    free_qty: float = 0.0,
    line_discount: float = 0.0,
) -> dict[str, Any]:
    """Pure planner for one ICMAS row vs its latest hq-receive purchase line."""
    base = {
        "bcode": bcode,
        "last_billno": billno,
        "last_billdate": as_date(billdate),
        "remarks": (remarks or "")[:60],
        "costlast": round(_f(costlast), 4),
        "costnet_old": round(_f(costnet), 2),
        "costset1_old": round(_f(costset1), 4),
        "datelast_old": as_date(datelast),
    }
    unit = round(_f(unit_cost), 4)
    if unit <= 0:
        return {**base, "action": "skip", "reason": "bill_unit_not_positive"}
    if abs(_f(costlast) - unit) > COST_MATCH_TOL:
        return {
            **base,
            "action": "skip_manual_or_newer_cost",
            "reason": (
                f"COSTLAST {_f(costlast):.4f} ≠ bill unit {unit:.4f} "
                "(manual edit or later cost stamp)"
            ),
        }

    vat_mode = "inclusive" if has_vat else "non_vat"
    costs = icmas_purchase_costs(
        unit_cost=unit,
        bill_price=bill_price,
        mtp=mtp,
        vat_mode=vat_mode,
        billdate=billdate,
    )
    if not costs:
        return {**base, "action": "skip", "reason": "no_cost_stamp"}

    net_new = float(costs["costnet"])
    set1_new = float(costs["costset1"])
    date_new = as_date(costs.get("datelast") or billdate)
    net_ok = abs(_f(costnet) - net_new) < 0.02
    date_ok = as_date(datelast) == date_new
    set1_ok = abs(_f(costset1) - set1_new) < 0.02

    discount_impact = bool(_f(free_qty) > 0 or _f(line_discount) > 0)
    if bill_price is not None and _f(bill_price) > 0 and has_vat:
        if abs(_f(bill_price) - net_new) > 0.05:
            discount_impact = True

    out = {
        **base,
        "costnet_new": net_new,
        "costset1_new": set1_new,
        "datelast_new": date_new,
        "discount_or_free": discount_impact,
        "bill_price": None if bill_price is None else round(_f(bill_price), 4),
    }
    if net_ok and date_ok:
        out["action"] = "ok_net_date"
        out["reason"] = "COSTNET and DATELAST already match"
    else:
        out["action"] = "fix_net_date"
        parts = []
        if not net_ok:
            parts.append(f"COSTNET {_f(costnet):.2f}→{net_new:.2f}")
        if not date_ok:
            parts.append(f"DATELAST {as_date(datelast)}→{date_new}")
        out["reason"] = "; ".join(parts) or "update"

    if set1_ok:
        out["costset1_action"] = "ok"
        out["costset1_reason"] = "COSTSET1 already matches proposed"
    else:
        out["costset1_action"] = "review"
        out["costset1_reason"] = (
            f"COSTSET1 {_f(costset1):.4f}→{set1_new:.4f}"
            + (" (line has free/discount — check ราคาตั้ง)" if discount_impact else "")
        )
    return out
