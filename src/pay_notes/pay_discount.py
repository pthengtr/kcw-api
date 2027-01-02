"""Payment-day discount shared by pay-notes (AP) and receive-notes (AR).

The billing note keeps its own ``discount_amount`` on the reminder. The voucher
stores note discount + payment-day discount in the existing KSS ``DISCOUNT``
column, so the payment-day part is the difference between the two. Canceling a
voucher clears ``DISCOUNT`` and with it the payment-day discount.
"""

from __future__ import annotations

import math
from typing import Any


def resolve_pay_discount(
    billamt: float, note_discount: float, raw: Any
) -> tuple[float, float, float]:
    """Return ``(pay_discount, total_discount, net)`` or raise ValueError."""
    try:
        extra = float(raw or 0)
    except (TypeError, ValueError) as exc:
        raise ValueError("ส่วนลด ณ วันชำระเงินไม่ถูกต้อง") from exc
    if not math.isfinite(extra):
        raise ValueError("ส่วนลด ณ วันชำระเงินไม่ถูกต้อง")
    if extra < 0:
        raise ValueError("ส่วนลด ณ วันชำระเงินต้องไม่ติดลบ")
    extra = round(extra, 2)
    base = float(note_discount or 0)
    net = round(float(billamt or 0) - base, 2)
    if not extra:
        return 0.0, base, net
    if net <= 0:
        raise ValueError("ใส่ส่วนลด ณ วันชำระเงินได้เฉพาะใบที่มียอดต้องชำระ")
    if extra >= net:
        raise ValueError(f"ส่วนลด ณ วันชำระเงินต้องน้อยกว่ายอดที่ต้องชำระ ({net:,.2f})")
    total = round(base + extra, 2)
    return extra, total, round(float(billamt or 0) - total, 2)


def split_voucher_discount(
    total: Any, reminder: dict[str, Any] | None, *, netamt: Any = None
) -> dict[str, float]:
    """Split a voucher's total discount back into note and payment-day parts."""
    total_f = round(float(total or 0), 2)
    base = round(float((reminder or {}).get("discount_amount") or 0), 2)
    extra = round(total_f - base, 2)
    # Without a reminder, or when KSS holds less than the note, nothing was added here.
    if not reminder or extra <= 0 or (netamt is not None and float(netamt) < 0):
        return {"note_discount": total_f, "pay_discount": 0.0}
    return {"note_discount": base, "pay_discount": extra}


def paid_total(payments: list[dict[str, Any]] | None) -> float:
    return round(sum(float(p.get("CHKAMT") or 0) for p in payments or []), 2)


def amount_matches(paid: float, net: float, *, tolerance: float) -> bool:
    if not math.isfinite(paid):
        return False
    return round(abs(round(paid, 2) - round(net, 2)), 2) <= tolerance
