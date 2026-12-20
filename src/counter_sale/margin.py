"""FIFO-preferred cost vs sell; hard-block below cost; warn margin < 5%."""

from __future__ import annotations

import os
from decimal import Decimal
from typing import Any, Literal

VatMode = Literal["vat", "non_vat", "inclusive", "exclusive"]

_EPS = Decimal("0.0001")


def margin_warn_pct() -> Decimal:
    raw = (os.getenv("MARGIN_WARN_PCT") or "0.05").strip()
    try:
        return Decimal(raw)
    except Exception:
        return Decimal("0.05")


def _dec(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        number = Decimal(str(value).replace(",", ""))
    except Exception:
        return None
    if number != number:  # NaN
        return None
    return number


def sell_net(unit_price: Any, vat_mode: VatMode) -> Decimal | None:
    """unit_price is already net for VAT mode (stripped upstream when ISVAT=Y)."""
    price = _dec(unit_price)
    if price is None:
        return None
    # Legacy: if a caller still passes inclusive gross with vat_mode=inclusive, strip.
    mode = (vat_mode or "vat").strip().lower()
    if mode == "inclusive":
        return (price / Decimal("1.07")).quantize(Decimal("0.0001"))
    return price


def cost_net(
    *,
    fifo_unit: Any = None,
    costlast: Any = None,
    costnet: Any = None,
) -> tuple[Decimal | None, str]:
    """Priority: FIFO on-hand unit → COSTLAST → strip(COSTNET)."""
    fifo = _dec(fifo_unit)
    if fifo is not None and fifo > 0:
        return fifo, "fifo"
    last = _dec(costlast)
    if last is not None and last > 0:
        return last, "costlast"
    net = _dec(costnet)
    if net is not None and net > 0:
        # COSTNET is often VAT-inc (COSTLAST×1.07); strip for net compare.
        return (net / Decimal("1.07")).quantize(Decimal("0.0001")), "costnet"
    return None, "none"


def evaluate_line_margin(
    *,
    unit_price: Any,
    vat_mode: VatMode,
    fifo_unit: Any = None,
    costlast: Any = None,
    costnet: Any = None,
) -> dict[str, Any]:
    sn = sell_net(unit_price, vat_mode)
    cn, cost_source = cost_net(fifo_unit=fifo_unit, costlast=costlast, costnet=costnet)
    if sn is None or sn <= 0:
        return {
            "sell_net": None,
            "cost_net": float(cn) if cn is not None else None,
            "cost_source": cost_source,
            "margin": None,
            "below_cost": False,
            "low_margin": False,
            "has_cost": cn is not None,
        }
    if cn is None:
        return {
            "sell_net": float(sn),
            "cost_net": None,
            "cost_source": "none",
            "margin": None,
            "below_cost": False,
            "low_margin": False,
            "has_cost": False,
        }
    margin = (sn - cn) / sn
    below = sn + _EPS < cn
    warn = (not below) and margin < margin_warn_pct()
    return {
        "sell_net": float(sn),
        "cost_net": float(cn),
        "cost_source": cost_source,
        "margin": float(margin),
        "margin_pct": float((margin * 100).quantize(Decimal("0.1"))),
        "below_cost": below,
        "low_margin": warn,
        "has_cost": True,
        "warn_threshold_pct": float(margin_warn_pct() * 100),
    }
