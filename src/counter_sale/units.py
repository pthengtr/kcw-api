"""Pack / unit helpers for counter sale (UI1/UI2/MTP2).

PARTS9 sometimes stamps ``*`` on a unit label (e.g. ``ลัง*``). Compare after
stripping stars; never rewrite ICMAS UI1/UI2.
"""

from __future__ import annotations

from typing import Any


def normalize_ui(ui: Any) -> str:
    """Strip ``*`` marks for comparison only — leave PARTS9 values untouched."""
    return str(ui or "").replace("*", "").strip()


def ui_eq(a: Any, b: Any) -> bool:
    left = normalize_ui(a)
    right = normalize_ui(b)
    return bool(left) and left == right


def product_ui1(product: dict[str, Any] | None) -> str:
    card = product or {}
    return str(card.get("UI1") or card.get("ui1") or card.get("ui") or "").strip()


def product_ui2(product: dict[str, Any] | None) -> str:
    card = product or {}
    return str(card.get("UI2") or card.get("ui2") or "").strip()


def product_mtp2(product: dict[str, Any] | None) -> float:
    card = product or {}
    try:
        mtp2 = float(card.get("MTP2") if card.get("MTP2") is not None else card.get("mtp2") or 0)
    except (TypeError, ValueError):
        mtp2 = 0.0
    return mtp2 if mtp2 > 1 else 0.0


def line_mtp(asked_ui: Any, product: dict[str, Any] | None = None) -> float:
    """MTP for the chosen line UI. UI2 (pack) → MTP2; UI1 / unknown → 1.

    Comparison ignores ``*`` on either side so ``ลัง*`` matches ``ลัง``.
    """
    card = product or {}
    asked = str(asked_ui or "").strip()
    ui2 = product_ui2(card)
    mtp2 = product_mtp2(card)
    if asked and ui2 and ui_eq(asked, ui2) and mtp2 > 1:
        return mtp2
    return 1.0


def is_pack_ui(asked_ui: Any, product: dict[str, Any] | None = None) -> bool:
    return line_mtp(asked_ui, product) > 1


def stock_units(qty: Any, mtp: Any) -> float:
    try:
        factor = float(mtp or 0) or 1.0
    except (TypeError, ValueError):
        factor = 1.0
    if factor <= 0:
        factor = 1.0
    try:
        amount = abs(float(qty or 0))
    except (TypeError, ValueError):
        amount = 0.0
    return amount * factor


def apply_pack_fields(row: dict[str, Any], product: dict[str, Any] | None = None) -> dict[str, Any]:
    """Stamp ui1/ui2/mtp2/mtp/use_pack from product + chosen ui (in place)."""
    card = product or {}
    ui1 = product_ui1(card) or str(row.get("ui1") or "").strip()
    ui2 = product_ui2(card) or str(row.get("ui2") or "").strip()
    mtp2 = product_mtp2(card)
    if mtp2 <= 1:
        try:
            mtp2 = float(row.get("mtp2") or 0)
        except (TypeError, ValueError):
            mtp2 = 0.0
        if mtp2 <= 1:
            mtp2 = 0.0
    if ui1:
        row["ui1"] = ui1
    if ui2:
        row["ui2"] = ui2
    if mtp2 > 1:
        row["mtp2"] = mtp2
    chosen = str(row.get("ui") or "").strip()
    if not chosen and ui1:
        row["ui"] = ui1
        chosen = ui1
    pack = {
        "UI1": ui1,
        "UI2": ui2,
        "MTP2": mtp2,
        "ui1": ui1,
        "ui2": ui2,
        "mtp2": mtp2,
    }
    mtp = line_mtp(chosen, pack)
    row["mtp"] = mtp
    row["use_pack"] = mtp > 1
    return row


__all__ = [
    "normalize_ui",
    "ui_eq",
    "product_ui1",
    "product_ui2",
    "product_mtp2",
    "line_mtp",
    "is_pack_ui",
    "stock_units",
    "apply_pack_fields",
]
