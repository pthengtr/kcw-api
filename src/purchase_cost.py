"""Unit cost (ทุน/หน่วย) for purchase-history lines, shared by every history view.

Same principle as the receive calc (``src/hq_receive/calc.py``): ``PIDET.AMOUNT`` is
the line total after the line discount, ``PIMAS.DISCOUNT`` is the bill discount
shared across lines pro-rata by AMOUNT, and the unit cost is that net divided by
the line QTY **once**. Read-only: nothing in the database is changed.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import bindparam, text

_log = logging.getLogger(__name__)
_VAT_DIVISOR = 1.07


def _f(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def line_unit_cost(
    *,
    amount: Any,
    qty: Any,
    taxic: Any = "",
    discount: Any = 0.0,
    subtotal: Any = 0.0,
) -> float | None:
    """Cost per unit after line + bill discount, ex-VAT. ``None`` when not computable."""
    amt = _f(amount)
    q = _f(qty)
    if amt is None or q is None or abs(q) < 1e-9:
        return None
    disc = _f(discount) or 0.0
    sub = _f(subtotal) or 0.0
    net = amt
    if disc > 0 and abs(sub) > 1e-9:
        net = amt - (amt / sub) * disc
    if str(taxic or "").strip().upper() == "Y":
        net = net / _VAT_DIVISOR
    return round(net / q, 4)


def _bill_key(billno: Any, billdate: Any) -> tuple[str, str]:
    return str(billno or "").strip(), str(billdate or "").strip()[:10]


def fetch_bill_discounts(site: str, bills: set[tuple[str, str]]) -> dict[tuple[str, str], tuple[float, float]]:
    """``{(billno, billdate): (PIMAS.DISCOUNT, SUM(PIDET.AMOUNT))}`` for bills with a discount.

    Best effort: PARTS9 being unreachable leaves line-discount-only costs.
    """
    numbers = sorted({b for b, _ in bills if b})
    if not numbers:
        return {}
    sql = text(
        """
        SELECT LTRIM(RTRIM(CONVERT(nvarchar(40), m.BILLNO))) AS billno,
               CONVERT(varchar(10), m.BILLDATE, 23) AS billdate,
               CONVERT(float, m.DISCOUNT) AS discount,
               (SELECT SUM(CONVERT(float, d.AMOUNT)) FROM dbo.PIDET d WITH (NOLOCK)
                 WHERE d.BILLNO = m.BILLNO AND d.BILLDATE = m.BILLDATE
                   AND d.BILLTYPE = m.BILLTYPE AND d.JOURMODE = m.JOURMODE
                   AND UPPER(LTRIM(RTRIM(COALESCE(d.CANCELED, '')))) <> 'Y') AS subtotal
        FROM dbo.PIMAS m WITH (NOLOCK)
        WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), m.BILLNO))) IN :nos
          AND COALESCE(m.DISCOUNT, 0) <> 0
        """
    ).bindparams(bindparam("nos", expanding=True))
    out: dict[tuple[str, str], tuple[float, float]] = {}
    try:
        from src.parts9_explorer.db import get_site_engine

        with get_site_engine(site).connect() as conn:
            for row in conn.execute(sql, {"nos": numbers}).mappings():
                key = _bill_key(row["billno"], row["billdate"])
                out[key] = (float(row["discount"] or 0), float(row["subtotal"] or 0))
    except Exception:
        _log.warning("purchase bill discount lookup failed (%s)", site, exc_info=True)
    return out


def attach_unit_cost(
    rows: list[dict[str, Any]],
    *,
    site: str,
    discounts: dict[tuple[str, str], tuple[float, float]] | None = None,
) -> list[dict[str, Any]]:
    """Set ``unit_cost`` on lowercase-keyed purchase rows (billno, billdate, qty, amount, taxic)."""
    if discounts is None:
        discounts = fetch_bill_discounts(
            site, {_bill_key(r.get("billno"), r.get("billdate")) for r in rows}
        )
    for row in rows:
        disc, sub = discounts.get(_bill_key(row.get("billno"), row.get("billdate")), (0.0, 0.0))
        row["unit_cost"] = line_unit_cost(
            amount=row.get("amount"),
            qty=row.get("qty"),
            taxic=row.get("taxic"),
            discount=disc,
            subtotal=sub,
        )
    return rows
