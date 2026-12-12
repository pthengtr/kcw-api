"""Add-product lookups for HQ receive, backed by the shared PARTS9 search / create services.

Nothing here has its own search or BCODE logic: product search is
``parts9_explorer.search.search_products``, the form's category list / copy-source read /
auto-numbered create are the explorer's too. This module only decorates search hits with the
selected vendor's open PO lines (ค้างรับ) so the operator can bind a PO or add off-PO.
"""

from __future__ import annotations

from typing import Any

from src.hq_receive.guards import HqReceiveError
from src.hq_receive.iclow_open import list_open_lines


def _first_photo(product: dict[str, Any]) -> str:
    photos = [p for p in (product.get("photos") or []) if p]
    return str(photos[0]) if photos else ""


def _open_lines_by_bcode(acctno: str) -> dict[str, list[dict[str, Any]]]:
    acct = (acctno or "").strip()
    if not acct:
        return {}
    try:
        lines = list_open_lines(acctno=acct)
    except Exception:
        # PO linking is optional: search must still work when ICLOW is unreachable.
        return {}
    by: dict[str, list[dict[str, Any]]] = {}
    for line in lines:
        code = str(line.get("bcode") or "").strip()
        if code:
            by.setdefault(code, []).append(line)
    return by


def decorate_hit(product: dict[str, Any], open_lines: list[dict[str, Any]]) -> dict[str, Any]:
    prices = product.get("prices") or {}
    cost = product.get("costlast")
    ui1 = str(product.get("ui1") or "").strip()
    ui2 = str(product.get("ui2") or "").strip()
    try:
        mtp2 = float(product.get("mtp2") or 0) or None
    except (TypeError, ValueError):
        mtp2 = None
    return {
        "bcode": product.get("bcode") or "",
        "descr": product.get("descr") or "",
        "brand": product.get("brand") or "",
        "model": product.get("model") or "",
        "pcode": product.get("pcode") or "",
        "mcode": product.get("mcode") or "",
        "location1": product.get("location1") or "",
        "code1": product.get("code1") or "",
        "ui": ui1,
        "ui1": ui1,
        "ui2": ui2,
        "mtp2": mtp2 if mtp2 and mtp2 > 0 else None,
        "price1": prices.get("PRICE1"),
        "qtyoh2": product.get("qtyoh2"),
        # Latest cost (COSTLAST, falling back to COSTNET) — prefilled as the cost hint.
        "costlast": cost if cost else None,
        "photo": _first_photo(product),
        "open_po_lines": open_lines,
        "open_qty": round(sum(float(ln.get("qty") or 0) for ln in open_lines), 4),
    }


def search_payload(*, q: str = "", acctno: str = "", limit: int = 30) -> dict[str, Any]:
    """PARTS9 product search; hits carry the vendor's open PO lines (empty when none)."""
    from src.parts9_explorer.search import search_products

    text = (q or "").strip()
    if not text:
        return {"products": [], "count": 0, "error": None}
    # Same search as the explorer, but every SKU is receivable: no shop-only / do-not-restock filter.
    products, error = search_products(
        text, site="hq", include_skip=True, shop_only=False, limit=limit
    )
    open_map = _open_lines_by_bcode(acctno)
    hits = [decorate_hit(p, open_map.get(str(p.get("bcode") or "").strip(), [])) for p in products]
    # Items still on a PO for this vendor first, then the explorer's own relevance order.
    hits.sort(key=lambda h: 0 if h["open_po_lines"] else 1)
    return {"products": hits, "count": len(hits), "error": error}


def categories_payload() -> dict[str, Any]:
    from src.parts9_explorer.bcode import list_categories

    return {"categories": list_categories()}


def product_payload(bcode: str) -> dict[str, Any]:
    """Full HQ product (same shape as the explorer's) — source for "copy from existing"."""
    from src.parts9_explorer.search import get_product

    product, error = get_product(bcode, site="hq")
    return {"product": product, "error": error}


def create_payload(payload: dict[str, Any], *, actor: str) -> dict[str, Any]:
    """Create a product through the explorer's auto-numbering writer (BCODE from category)."""
    from src.parts9_explorer.writes import ExplorerWriteError, create_product_from_explorer

    try:
        product = create_product_from_explorer(payload, actor=actor)
    except ExplorerWriteError as exc:
        raise HqReceiveError(exc.code, exc.message) from exc
    return {"product": product, "bcode": product.get("bcode")}


def update_payload(
    bcode: str, payload: dict[str, Any], *, actor: str, site: str = "hq"
) -> dict[str, Any]:
    """Save จัดการสินค้า through the same writer as PARTS9 explorer (prices / note / extras)."""
    from src.parts9_explorer.writes import ExplorerWriteError, update_product_from_explorer

    fields = dict(payload)
    fields.pop("site", None)
    try:
        product = update_product_from_explorer(
            bcode, fields, site=site or "hq", actor=actor
        )
    except ExplorerWriteError as exc:
        raise HqReceiveError(exc.code, exc.message) from exc
    return {"product": product}


def qtymin_payload(bcode: str, qtymin: Any, *, site: str = "hq") -> dict[str, Any]:
    """Per-site L (QTYMIN), same endpoint shape as PARTS9 explorer."""
    from src.parts9_explorer.writes import ExplorerWriteError, update_qtymin_from_explorer

    try:
        return update_qtymin_from_explorer(bcode, qtymin, site=site or "hq")
    except ExplorerWriteError as exc:
        raise HqReceiveError(exc.code, exc.message) from exc
