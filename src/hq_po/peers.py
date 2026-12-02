"""On-demand same-product lookup for the HQ PO line.

Confirmed replacements come from the catalog group. Same เบอร์แท้ and เบอร์โรงงาน
come from the live substitute suggestions. Same LOCATION1 is a separate bin-mates
group — those codes are not assumed to be substitutes. Nothing here runs until
the buyer opens สินค้าแทน on one line.
"""

from __future__ import annotations

import logging
from typing import Any

from src.hq_po.guards import HqPoError
from src.hq_po.iclow_read import (
    fetch_bcode_suppliers,
    fetch_sheet_products,
    products_at_location,
    supplier_choices,
)
from src.hq_po.stock import fetch_dual_stock, location_text
from src.hq_po.suggest import _positive_money

logger = logging.getLogger(__name__)

_PEER_CAP = 24
_LOCATION_CAP = 48
_SECTION_ORDER = ("catalog", "location", "pcode", "mcode", "other")


def peer_section(sources: list[str] | None, *, in_catalog: bool) -> str:
    """Catalog wins. A genuine-number match wins over a factory-number match.

    Cross-field hits (แท้=โรงงาน / โรงงาน=แท้) stay with the source side so
    staff still see them under เบอร์แท้ / เบอร์โรงงาน with evidence reason.
    """
    if in_catalog:
        return "catalog"
    found = {str(src or "").strip() for src in (sources or []) if str(src or "").strip()}
    if "location" in found:
        return "location"
    if "pcode" in found or "pcode_x_mcode" in found:
        return "pcode"
    if "mcode" in found or "mcode_x_pcode" in found:
        return "mcode"
    return "other"


def section_label(key: str, *, pcode: str = "", mcode: str = "", location1: str = "") -> str:
    if key == "catalog":
        return "กลุ่มทดแทน"
    if key == "location":
        loc = (location1 or "").strip()
        return f"Location เดียวกัน {loc}".strip()
    if key == "pcode":
        code = (pcode or "").strip()
        return f"เบอร์แท้เดียวกัน {code}".strip()
    if key == "mcode":
        code = (mcode or "").strip()
        return f"เบอร์โรงงานเดียวกัน {code}".strip()
    return "แนะนำอื่น"


def _fmt_match_reason(evidence: str, sources: list[str] | None = None) -> str:
    """Thai reason text for why a live substitute was suggested."""
    raw = (evidence or "").strip()
    if raw:
        return (
            raw.replace("PCODE↔PCODE=", "แท้=แท้ ")
            .replace("PCODE↔MCODE=", "แท้=โรงงาน ")
            .replace("MCODE↔MCODE=", "โรงงาน=โรงงาน ")
            .replace("MCODE↔PCODE=", "โรงงาน=แท้ ")
            .replace("PCODE=", "แท้ ")
            .replace("MCODE=", "โรงงาน ")
            .replace("CODE1=", "รหัส ")
            .replace("SIZE=", "ขนาด ")
            .replace("REMARKS→", "REMARKS→")
        )
    found = {str(src or "").strip() for src in (sources or []) if str(src or "").strip()}
    if "pcode_x_mcode" in found:
        return "แท้=โรงงาน"
    if "mcode_x_pcode" in found:
        return "โรงงาน=แท้"
    if "pcode" in found:
        return "เบอร์แท้เดียวกัน"
    if "mcode" in found:
        return "เบอร์โรงงานเดียวกัน"
    if "code_size" in found:
        return "รหัส+ขนาด"
    if "remarks" in found:
        return "REMARKS"
    return ""


def group_peer_hits(
    *,
    catalog: list[dict[str, Any]],
    suggestions: list[dict[str, Any]],
    location_mates: list[dict[str, Any]] | None = None,
    pcode: str = "",
    mcode: str = "",
    location1: str = "",
) -> list[dict[str, Any]]:
    """One row per product code. Confirmed replacements are not repeated below."""
    rows: dict[str, dict[str, Any]] = {}
    catalog_codes: set[str] = set()
    for member in catalog or []:
        code = str(member.get("bcode") or "").strip()
        if not code or code in catalog_codes:
            continue
        catalog_codes.add(code)
        rows[code] = {
            "bcode": code,
            "descr": str(member.get("descr") or "").strip(),
            "sources": ["catalog"],
            "section": "catalog",
        }
    for mate in location_mates or []:
        code = str(mate.get("bcode") or "").strip()
        if not code or code in rows:
            continue
        rows[code] = {
            "bcode": code,
            "descr": str(mate.get("descr") or "").strip(),
            "sources": ["location"],
            "section": "location",
        }
    for hit in suggestions or []:
        code = str(hit.get("bcode") or "").strip()
        if not code:
            continue
        sources = [str(src).strip() for src in (hit.get("sources") or []) if str(src or "").strip()]
        primary = str(hit.get("source") or "").strip()
        if primary and primary not in sources:
            sources.insert(0, primary)
        reason = _fmt_match_reason(str(hit.get("evidence") or ""), sources)
        if code in rows:
            if hit.get("descr") and not rows[code].get("descr"):
                rows[code]["descr"] = str(hit.get("descr") or "").strip()
            if reason and not rows[code].get("reason"):
                rows[code]["reason"] = reason
            continue
        rows[code] = {
            "bcode": code,
            "descr": str(hit.get("descr") or "").strip(),
            "sources": sources,
            "evidence": str(hit.get("evidence") or "").strip(),
            "reason": reason,
            "section": peer_section(sources, in_catalog=False),
        }
    grouped: dict[str, list[dict[str, Any]]] = {key: [] for key in _SECTION_ORDER}
    for row in rows.values():
        grouped.setdefault(str(row["section"]), []).append(row)
    out: list[dict[str, Any]] = []
    for key in _SECTION_ORDER:
        lines = grouped.get(key) or []
        if not lines:
            continue
        lines.sort(key=lambda row: str(row.get("bcode") or ""))
        out.append(
            {
                "key": key,
                "label": section_label(key, pcode=pcode, mcode=mcode, location1=location1),
                "lines": lines,
            }
        )
    return out


def _catalog_peers(bcode: str) -> list[dict[str, Any]]:
    try:
        from src.substitutes.db import get_substitutes_supabase_client, list_peers
    except Exception:
        logger.warning("hq po substitute catalog import failed", exc_info=True)
        return []
    try:
        return list(list_peers(get_substitutes_supabase_client(), bcode) or [])
    except Exception:
        logger.warning("hq po substitute catalog lookup failed", exc_info=True)
        return []


def _live_peers(bcode: str) -> list[dict[str, Any]]:
    try:
        from src.substitutes.suggest import suggest_for_bcode
    except Exception:
        logger.warning("hq po live peer import failed", exc_info=True)
        return []
    try:
        return list(suggest_for_bcode(bcode, ship_branch="HQ", cap=_PEER_CAP) or [])
    except Exception:
        logger.warning("hq po live peer lookup failed", exc_info=True)
        return []


def _location_peers(bcode: str, location1: str) -> list[dict[str, Any]]:
    loc = str(location1 or "").strip()
    if not loc:
        return []
    try:
        return products_at_location(loc, exclude=bcode, limit=_LOCATION_CAP)
    except Exception:
        logger.warning("hq po same-location lookup failed", exc_info=True)
        return []


def _money(value: Any) -> float | None:
    return _positive_money(value)


def _qtymin(meta: dict[str, Any] | None, fallback: Any = None) -> float | None:
    raw = None if meta is None else meta.get("qtymin")
    if raw is None:
        raw = fallback
    if raw is None or raw == "":
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def _decorate(
    row: dict[str, Any],
    *,
    product: dict[str, Any],
    hq: dict[str, Any] | None,
    syp: dict[str, Any] | None,
    suppliers: list[dict[str, Any]],
    mate: dict[str, Any] | None = None,
) -> dict[str, Any]:
    seed = mate or {}
    ui1 = str(product.get("ui") or seed.get("ui") or (hq or {}).get("ui1") or "").strip()
    ui2 = str(product.get("ui2") or seed.get("ui2") or (hq or {}).get("ui2") or "").strip()
    try:
        mtp2 = float(product.get("mtp2") or seed.get("mtp2") or (hq or {}).get("mtp2") or 0)
    except (TypeError, ValueError):
        mtp2 = 0.0
    if mtp2 <= 0:
        mtp2 = 1.0
    hq_qty = None if hq is None else float(hq.get("qtyoh2") or 0)
    syp_qty = None if syp is None else float(syp.get("qtyoh2") or 0)
    company = None if hq_qty is None or syp_qty is None else hq_qty + syp_qty
    vendor = ""
    vendor_name = ""
    if suppliers:
        vendor = str(suppliers[0].get("acctno") or "").strip()
        vendor_name = str(suppliers[0].get("name") or "").strip()
    if not vendor:
        vendor = str(seed.get("vendor") or product.get("vendor") or "").strip()
    return {
        "bcode": row["bcode"],
        "descr": str(product.get("descr") or seed.get("descr") or row.get("descr") or "").strip(),
        "model": str(product.get("model") or seed.get("model") or "").strip(),
        "brand": str(product.get("brand") or seed.get("brand") or "").strip(),
        "pcode": str(product.get("pcode") or seed.get("pcode") or "").strip(),
        "mcode": str(product.get("mcode") or seed.get("mcode") or "").strip(),
        "location1": str(product.get("location1") or seed.get("location1") or "").strip(),
        "ui": ui1,
        "ui1": ui1,
        "ui2": ui2,
        "mtp2": mtp2,
        "price": _money(product.get("price1")) or _money(seed.get("price1")),
        "cost": _money(product.get("costlast"))
        or _money(product.get("costnet"))
        or _money(seed.get("costlast"))
        or _money(seed.get("costnet")),
        "hq_qtyoh2": hq_qty,
        "syp_qtyoh2": syp_qty,
        "company_qtyoh2": company,
        "hq_location": location_text(hq),
        "syp_location": location_text(syp),
        "hq_qtymin": _qtymin(hq, seed.get("qtymin")),
        "vendor": vendor,
        "vendor_name": vendor_name,
        "suppliers": suppliers,
        "sources": list(row.get("sources") or []),
        "evidence": str(row.get("evidence") or "").strip(),
        "reason": str(row.get("reason") or "").strip(),
    }


def load_peers(bcode: str) -> dict[str, Any]:
    """Confirmed replacements, same LOCATION1, plus same เบอร์แท้ / เบอร์โรงงาน."""
    code = str(bcode or "").strip()
    if not code:
        raise HqPoError("missing", "ไม่มีรหัสสินค้า")
    source = fetch_sheet_products([code]).get(code) or {}
    location1 = str(source.get("location1") or "").strip()
    location_mates = _location_peers(code, location1)
    groups = group_peer_hits(
        catalog=_catalog_peers(code),
        suggestions=_live_peers(code),
        location_mates=location_mates,
        pcode=str(source.get("pcode") or "").strip(),
        mcode=str(source.get("mcode") or "").strip(),
        location1=location1,
    )
    codes = [line["bcode"] for group in groups for line in group["lines"]]
    products = fetch_sheet_products(codes) if codes else {}
    for mate in location_mates:
        peer = str(mate.get("bcode") or "").strip()
        if peer and peer not in products:
            products[peer] = {
                "descr": mate.get("descr") or "",
                "model": mate.get("model") or "",
                "brand": mate.get("brand") or "",
                "pcode": mate.get("pcode") or "",
                "mcode": mate.get("mcode") or "",
                "ui": mate.get("ui") or "",
                "ui2": mate.get("ui2") or "",
                "location1": mate.get("location1") or "",
                "mtp2": mate.get("mtp2"),
                "price1": mate.get("price1"),
                "costlast": mate.get("costlast"),
                "costnet": mate.get("costnet"),
                "vendor": mate.get("vendor") or "",
            }
    hq: dict[str, dict[str, Any]] = {}
    syp: dict[str, dict[str, Any]] = {}
    stock_ok = False
    if codes:
        hq, syp, stock_ok = fetch_dual_stock(codes, refresh=True)
    history: dict[str, list[dict[str, Any]]] = {}
    catalog: dict[str, dict[str, str]] = {}
    if codes:
        try:
            history, catalog = fetch_bcode_suppliers(codes)
        except Exception:
            logger.warning("hq po peer supplier lookup failed", exc_info=True)
    mates_by_code = {
        str(row.get("bcode") or "").strip(): row
        for row in location_mates
        if str(row.get("bcode") or "").strip()
    }
    for group in groups:
        decorated = []
        for line in group["lines"]:
            peer = str(line.get("bcode") or "").strip()
            card = catalog.get(peer) or {}
            choices = supplier_choices(
                history.get(peer) or [],
                catalog=str(card.get("acctno") or ""),
                catalog_name=str(card.get("name") or ""),
            )
            hq_meta = hq.get(peer) if stock_ok else None
            syp_meta = syp.get(peer) if stock_ok else None
            if stock_ok:
                hq_meta = hq_meta or {"qtyoh2": 0, "mtp2": 1}
                syp_meta = syp_meta or {"qtyoh2": 0, "mtp2": 1}
            decorated.append(
                _decorate(
                    line,
                    product=products.get(peer) or {},
                    hq=hq_meta,
                    syp=syp_meta,
                    suppliers=choices,
                    mate=mates_by_code.get(peer),
                )
            )
        group["lines"] = decorated
    return {
        "bcode": code,
        "pcode": str(source.get("pcode") or "").strip(),
        "mcode": str(source.get("mcode") or "").strip(),
        "location1": location1,
        "groups": groups,
    }
