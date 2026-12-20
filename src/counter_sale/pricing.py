"""ATPRICE → PRICEx / PRICEMx with PRICE1 fallback."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from typing import Any

_CENT = Decimal("0.01")


def _money(value) -> Decimal:
    if value is None or value == "":
        return Decimal("0.00")
    return Decimal(str(value)).quantize(_CENT, rounding=ROUND_HALF_UP)


def _slot(prices: dict[str, Any], key: str) -> Decimal | None:
    raw = prices.get(key)
    if raw is None or raw == "":
        return None
    try:
        val = _money(raw)
    except Exception:
        return None
    if val <= 0:
        return None
    return val


def list_set_price_tiers(
    prices: dict[str, Any] | None,
    *,
    use_pack: bool = False,
) -> list[tuple[int, Decimal]]:
    """Return [(tier, amount), ...] for PRICE1–5 (or PRICEM) slots that are set (>0)."""
    bag = prices or {}
    prefix = "PRICEM" if use_pack else "PRICE"
    out: list[tuple[int, Decimal]] = []
    for t in range(1, 6):
        hit = _slot(bag, f"{prefix}{t}")
        if hit is not None:
            out.append((t, hit))
    return out


def resolve_unit_price(
    prices: dict[str, Any] | None,
    *,
    atprice: int = 1,
    override: Any = None,
    use_pack: bool = False,
) -> tuple[Decimal, int, str]:
    """Return (unit_price, tier_used, source).

    Cash / walk-in: atprice=1 → PRICE1.
    Credit: ARMAS.ATPRICE → PRICE{n}; empty slot falls back toward PRICE1.
    Explicit override always wins (staff typed SIDET.PRICE).
    """
    if override is not None and str(override).strip() != "":
        return _money(override), int(atprice or 1), "override"

    bag = prices or {}
    tier = int(atprice or 1)
    if tier < 1 or tier > 5:
        tier = 1
    prefix = "PRICEM" if use_pack else "PRICE"

    for t in range(tier, 0, -1):
        hit = _slot(bag, f"{prefix}{t}")
        if hit is not None:
            return hit, t, f"{prefix}{t}".lower()

    for t in range(tier + 1, 6):
        hit = _slot(bag, f"{prefix}{t}")
        if hit is not None:
            return hit, t, f"{prefix}{t}".lower()

    other = "PRICE" if use_pack else "PRICEM"
    for t in range(1, 6):
        hit = _slot(bag, f"{other}{t}")
        if hit is not None:
            return hit, t, f"{other}{t}".lower()

    return _money(0), tier, "missing"
