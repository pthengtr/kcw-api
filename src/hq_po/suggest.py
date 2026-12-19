"""Build the to-order list: HQ ICLOW rows plus AI safe-stock lines."""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any

from src.hq_po.group import sort_products
from src.hq_po.guards import release_badge
from src.hq_po.iclow_read import (
    fetch_bcode_suppliers,
    fetch_incoming_qty,
    fetch_sheet_products,
    fetch_to_order_rows,
    fetch_vendor_names,
    supplier_choices,
    thumb_url,
)
from src.hq_po.insight import (
    annotate_iclow_items,
    insight_only_lines,
    load_insight_policies,
    load_insight_policies_for,
    stock_codes_for_insight,
)
from src.hq_po.stock import (
    attach_locations,
    fetch_dual_stock,
    fetch_parts9_qty,
    schedule_qtyoh2_refresh,
)

logger = logging.getLogger(__name__)

# Keep short so a receive while the AI tab is open is picked up on the next poll.
_INSIGHT_TTL_SEC = 45.0
_insight_lock = threading.Lock()
_insight_cache: tuple[float, tuple[Any, ...], list[dict[str, Any]]] | None = None
_insight_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="hq-po-insight")
_insight_future: Future | None = None
_insight_future_key: tuple[Any, ...] | None = None


def insight_cache_key(iclow_bcodes: set[str], incoming: dict[str, float]) -> tuple[Any, ...]:
    held = frozenset(
        (str(bcode), round(float(qty), 4))
        for bcode, qty in (incoming or {}).items()
        if str(bcode or "").strip() and float(qty or 0) > 0
    )
    return (frozenset(iclow_bcodes), held)


def invalidate_insight_cache() -> None:
    """Drop cached AI lines so the next load re-reads live stock + ค้างรับ."""
    global _insight_cache, _insight_future, _insight_future_key
    with _insight_lock:
        _insight_cache = None
        _insight_future = None
        _insight_future_key = None


def _attach_stock(item: dict[str, Any], hq: dict[str, Any] | None, syp: dict[str, Any] | None) -> None:
    if hq is None or syp is None:
        item["hq_qtyoh2"] = None
        item["syp_qtyoh2"] = None
        item["company_qtyoh2"] = None
        return
    hq_qty = float(hq.get("qtyoh2") or 0)
    syp_qty = float(syp.get("qtyoh2") or 0)
    item["hq_qtyoh2"] = hq_qty
    item["syp_qtyoh2"] = syp_qty
    item["company_qtyoh2"] = hq_qty + syp_qty
    attach_locations(item, hq, syp)
    item["mtp2"] = float(hq.get("mtp2") or syp.get("mtp2") or 1) or 1.0
    item["hq_blocked"] = bool(hq.get("blocked"))
    try:
        item["hq_qtymin"] = float(hq["qtymin"]) if hq.get("qtymin") is not None else None
    except (TypeError, ValueError, KeyError):
        item["hq_qtymin"] = None
    if not item.get("descr"):
        item["descr"] = (hq.get("descr") or syp.get("descr") or "").strip()
    if not item.get("mcode"):
        item["mcode"] = (hq.get("mcode") or syp.get("mcode") or "").strip()
    if not item.get("ui1"):
        item["ui1"] = (hq.get("ui1") or syp.get("ui1") or "").strip()
    if not item.get("ui2"):
        item["ui2"] = (hq.get("ui2") or syp.get("ui2") or "").strip()
    if not item.get("ui"):
        item["ui"] = item.get("ui1") or ""
    if not item.get("model"):
        item["model"] = (hq.get("model") or syp.get("model") or "").strip()
    if not item.get("brand"):
        item["brand"] = (hq.get("brand") or syp.get("brand") or "").strip()
    if not item.get("pcode"):
        item["pcode"] = (hq.get("pcode") or syp.get("pcode") or "").strip()


def _positive_money(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number <= 0:
        return None
    return round(number, 2)


def _attach_missing_locations(items: list[dict[str, Any]]) -> None:
    """ที่เก็บ HQ / SYP for lines whose stock read did not already carry them."""
    missing = [
        str(item.get("bcode") or "").strip()
        for item in items
        if item.get("bcode") and "hq_location" not in item
    ]
    if not missing:
        return
    try:
        hq, syp, ok = fetch_dual_stock(sorted(set(missing)))
    except Exception:
        logger.warning("hq po location lookup failed", exc_info=True)
        return
    if not ok:
        return
    for item in items:
        bcode = str(item.get("bcode") or "").strip()
        if bcode and "hq_location" not in item:
            attach_locations(item, hq.get(bcode), syp.get(bcode))


def attach_catalog(
    items: list[dict[str, Any]],
    products: dict[str, dict[str, Any]] | None = None,
) -> None:
    """Fill ชื่อรุ่น, เบอร์แท้, เบอร์โรงงาน, ยี่ห้อ, ราคา, ทุน, and ที่เก็บ from ICMAS."""
    codes = [str(item.get("bcode") or "").strip() for item in items if item.get("bcode")]
    if not codes:
        return
    _attach_missing_locations(items)
    if products is None:
        try:
            products = fetch_sheet_products(codes)
        except Exception:
            logger.warning("hq po catalog lookup failed", exc_info=True)
            return
    for item in items:
        product = products.get(str(item.get("bcode") or "").strip()) or {}
        for key in ("model", "brand", "pcode", "mcode"):
            value = str(product.get(key) or "").strip()
            if value:
                item[key] = value
        ui1 = str(product.get("ui") or "").strip()
        if ui1:
            item["ui1"] = ui1
        ui2 = str(product.get("ui2") or "").strip()
        if ui2:
            item["ui2"] = ui2
        try:
            mtp2 = float(product.get("mtp2") or 0)
        except (TypeError, ValueError):
            mtp2 = 0.0
        if mtp2 > 0:
            item["mtp2"] = mtp2
        price = _positive_money(product.get("price1"))
        if price is not None:
            item["price"] = price
        cost = _positive_money(product.get("costlast"))
        if cost is None:
            cost = _positive_money(product.get("costnet"))
        if cost is not None:
            item["cost"] = cost


def suppliers_for_bcode(
    bcode: str,
    *,
    current: str = "",
    current_name: str = "",
) -> list[dict[str, Any]]:
    """Purchase-history suppliers for one product. The waiting list does not call this."""
    code = str(bcode or "").strip()
    if not code:
        return []
    history, catalog = fetch_bcode_suppliers([code])
    card = catalog.get(code) or {}
    return supplier_choices(
        history.get(code) or [],
        current=current,
        current_name=current_name,
        catalog=str(card.get("acctno") or ""),
        catalog_name=str(card.get("name") or ""),
    )


def _iclow_item(row: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
    vendor = row["vendor"]
    return {
        "iclow_id": row["iclow_id"],
        "vendor": vendor,
        "vendor_name": names.get(vendor),
        "bcode": row["bcode"],
        "descr": row["descr"],
        "mcode": row["mcode"],
        "qty": row["qty"],
        "ui": row["ui"],
        "source": "iclow",
        "confirmable": True,
        "hq_qtyoh2": None,
        "syp_qtyoh2": None,
        "company_qtyoh2": None,
        "mtp2": 1.0,
        "hq_blocked": False,
        "propose_meta": None,
        "prior_order": row.get("prior_order") or None,
        "legacy_docno": str(row.get("legacy_docno") or "").strip(),
    }


def _peek_insight_cache(key: frozenset[str]) -> list[dict[str, Any]] | None:
    now_m = time.monotonic()
    with _insight_lock:
        cached = _insight_cache
        if cached and (now_m - cached[0]) <= _INSIGHT_TTL_SEC and cached[1] == key:
            return list(cached[2])
    return None


def _compute_insight_only(
    policies: dict[str, dict[str, Any]],
    iclow_bcodes: frozenset[str],
    incoming: dict[str, float],
) -> list[dict[str, Any]]:
    """Live gap for products that are not already on the ICLOW list.

    Only a fresh policy can be recommended. The stock read stays off the
    waiting-list response; the AI tab is what waits for it.
    """
    codes = stock_codes_for_insight(policies, set(iclow_bcodes))
    hq, syp, ok = fetch_dual_stock(codes) if codes else ({}, {}, True)
    lines = (
        insight_only_lines(
            policies,
            iclow_bcodes=set(iclow_bcodes),
            hq_icmas=hq,
            syp_icmas=syp,
            incoming=incoming,
        )
        if ok
        else []
    )
    if ok and lines:
        shown = [str(line.get("bcode") or "").strip() for line in lines if line.get("bcode")]
        hq2, syp2, ok2 = fetch_dual_stock(shown, refresh=True)
        if ok2:
            subset = {bcode: policies[bcode] for bcode in shown if bcode in policies}
            lines = insight_only_lines(
                subset,
                iclow_bcodes=set(iclow_bcodes),
                hq_icmas=hq2,
                syp_icmas=syp2,
                incoming=incoming,
            )
    global _insight_cache
    try:
        extra_names = fetch_vendor_names([line.get("vendor") or "" for line in lines])
    except Exception:
        logger.warning("hq po insight vendor name lookup failed", exc_info=True)
        extra_names = {}
    for line in lines:
        vendor = line.get("vendor") or ""
        line["vendor_name"] = extra_names.get(vendor)
    with _insight_lock:
        _insight_cache = (time.monotonic(), insight_cache_key(set(iclow_bcodes), incoming), lines)
    return lines


def _ensure_insight_future(
    policies: dict[str, dict[str, Any]],
    iclow_bcodes: set[str],
    incoming: dict[str, float] | None = None,
) -> Future:
    """One scan at a time. A warm cache or an in-flight scan is reused."""
    global _insight_future, _insight_future_key
    held = dict(incoming or {})
    key = insight_cache_key(set(iclow_bcodes), held)
    with _insight_lock:
        cached = _insight_cache
        now_m = time.monotonic()
        if cached and (now_m - cached[0]) <= _INSIGHT_TTL_SEC and cached[1] == key:
            done: Future = Future()
            done.set_result(list(cached[2]))
            return done
        if (
            _insight_future is not None
            and not _insight_future.done()
            and _insight_future_key == key
        ):
            return _insight_future
        _insight_future_key = key
        _insight_future = _insight_executor.submit(
            _compute_insight_only, policies, frozenset(iclow_bcodes), held
        )
        return _insight_future


def _attach_parts9(
    items: list[dict[str, Any]],
    found: dict[str, float] | None = None,
) -> None:
    if found is None:
        codes = [str(item.get("bcode") or "").strip() for item in items]
        try:
            found = fetch_parts9_qty(codes)
        except Exception:
            logger.warning("hq po parts9 qty read failed", exc_info=True)
            return
    for item in items:
        qty = found.get(str(item.get("bcode") or "").strip())
        if qty:
            item["parts9_qty"] = qty


def _attach_photos(items: list[dict[str, Any]]) -> None:
    for item in items:
        bcode = str(item.get("bcode") or "").strip()
        if bcode and not item.get("photo"):
            item["photo"] = thumb_url(bcode)


def _attach_release_marks(items: list[dict[str, Any]]) -> None:
    ids: list[int] = []
    for item in items:
        try:
            iclow_id = int(item.get("iclow_id") or 0)
        except (TypeError, ValueError):
            continue
        if iclow_id > 0:
            ids.append(iclow_id)
    if not ids:
        return
    try:
        from src.hq_po.db import get_hq_po_supabase_client, release_marks_for

        marks = release_marks_for(get_hq_po_supabase_client(), ids)
    except Exception:
        logger.warning("hq po release-mark lookup failed", exc_info=True)
        return
    for item in items:
        try:
            iclow_id = int(item.get("iclow_id") or 0)
        except (TypeError, ValueError):
            continue
        mark = marks.get(iclow_id) or {}
        badge = release_badge(str(mark.get("kind") or ""), str(mark.get("previous_vendor") or ""))
        if badge:
            item["release"] = badge


def _num_eq(left: Any, right: Any) -> bool:
    try:
        a = float(left)
        b = float(right)
    except (TypeError, ValueError):
        return str(left or "") == str(right or "")
    return abs(a - b) < 1e-9


def _iclow_vendor_key(item: dict[str, Any]) -> str:
    """ICLOW vendor identity for stale checks.

    settle_waiting_vendors may clear or rewrite item["vendor"]; vendor_raw keeps
    the original ICLOW value so refresh does not look like a real change.
    """
    raw = str(item.get("vendor_raw") or "").strip()
    if raw:
        return raw
    return str(item.get("vendor") or "").strip()


def _vendors_equivalent(left: str, right: str) -> bool:
    """True when codes match, or one is only a trail note on the other account."""
    a = str(left or "").strip()
    b = str(right or "").strip()
    if a == b:
        return True
    if not a or not b:
        return False
    from src.hq_po.vendor_link import trail_parent

    # Probe with only the other code as a live account. Including both makes
    # trail_parent treat the trail form as linked and return empty.
    return trail_parent(a, {b}) == b or trail_parent(b, {a}) == a


def draft_stale_reasons(item: dict[str, Any], draft: dict[str, Any]) -> list[str]:
    """Compare live ICLOW fields to the snapshot stored when the draft was saved.

    Only real ICLOW drift that affects ordering is flagged. Vendor settle / trail
    rewrite / refresh must not count as a change.
    """
    reasons: list[str] = []
    if draft.get("base_qty") is not None and not _num_eq(item.get("qty"), draft.get("base_qty")):
        reasons.append("qty")
    base_vendor = str(draft.get("base_vendor") or "").strip()
    if draft.get("base_vendor") is not None:
        live_vendor = _iclow_vendor_key(item)
        if not _vendors_equivalent(live_vendor, base_vendor):
            reasons.append("vendor")
    live_descr = str(item.get("descr") or "").strip()
    base_descr = str(draft.get("base_descr") or "").strip()
    if draft.get("base_descr") is not None and live_descr != base_descr:
        reasons.append("product")
    return reasons


def apply_waiting_draft(item: dict[str, Any], draft: dict[str, Any]) -> None:
    """Overlay a shared draft onto one waiting line. Marks stale when live data moved.

    Always restores staff qty / unit / vendor from the draft — never reset them
    just because the underlying ICLOW snapshot went stale.
    """
    reasons = draft_stale_reasons(item, draft)
    qty = draft.get("qty")
    try:
        qty_n = float(qty) if qty is not None and qty != "" else None
    except (TypeError, ValueError):
        qty_n = None
    if qty_n is not None and qty_n > 0:
        item["order_qty"] = qty_n
    ui = str(draft.get("ui") or "").strip()
    if ui:
        item["order_ui"] = ui
    vendor = str(draft.get("vendor_acctno") or "").strip()
    if vendor:
        item["vendor"] = vendor
        name = draft.get("vendor_name")
        item["vendor_name"] = str(name).strip() if name not in (None, "") else item.get("vendor_name")
        item["vendor_blocked"] = False
    try:
        draft_l = float(draft["qtymin"]) if draft.get("qtymin") not in (None, "") else None
    except (TypeError, ValueError, KeyError):
        draft_l = None
    if draft_l is not None and draft_l > 0:
        item["order_qtymin"] = draft_l
    item["draft"] = {
        "saved": True,
        "updated_at": draft.get("updated_at"),
        "updated_by": draft.get("updated_by"),
        "stale": bool(reasons),
        "stale_reasons": reasons,
        "qtymin": draft_l if draft_l is not None and draft_l > 0 else None,
    }


def _attach_waiting_drafts(items: list[dict[str, Any]]) -> None:
    ids: list[int] = []
    for item in items:
        try:
            iclow_id = int(item.get("iclow_id") or 0)
        except (TypeError, ValueError):
            continue
        if iclow_id > 0:
            ids.append(iclow_id)
    if not ids:
        return
    try:
        from src.hq_po.db import get_hq_po_supabase_client, waiting_drafts_for

        drafts = waiting_drafts_for(get_hq_po_supabase_client(), ids)
    except Exception:
        logger.warning("hq po waiting-draft lookup failed", exc_info=True)
        return
    for item in items:
        try:
            iclow_id = int(item.get("iclow_id") or 0)
        except (TypeError, ValueError):
            continue
        draft = drafts.get(iclow_id)
        if draft:
            apply_waiting_draft(item, draft)


def _extra_draft_item(
    draft: dict[str, Any],
    *,
    product: dict[str, Any],
    names: dict[str, str],
) -> dict[str, Any]:
    """Rebuild a catalog/peer line from a shared extra draft."""
    bcode = str(draft.get("bcode") or "").strip()
    origin = str(draft.get("source") or "catalog").strip().lower() or "catalog"
    if origin not in ("catalog", "peer", "history"):
        origin = "catalog"
    vendor = str(draft.get("vendor_acctno") or "").strip()
    name = draft.get("vendor_name")
    vendor_name = str(name).strip() if name not in (None, "") else names.get(vendor)
    try:
        qty_n = float(draft.get("qty"))
    except (TypeError, ValueError):
        qty_n = 0.0
    if not (qty_n > 0):
        qty_n = 1.0
    ui = str(draft.get("ui") or "").strip() or str(product.get("ui") or "").strip()
    item = {
        "iclow_id": None,
        "source": origin,
        "confirmable": bool(vendor),
        "vendor": vendor,
        "vendor_name": vendor_name,
        "bcode": bcode,
        "descr": str(product.get("descr") or "").strip(),
        "model": str(product.get("model") or "").strip(),
        "brand": str(product.get("brand") or "").strip(),
        "pcode": str(product.get("pcode") or "").strip(),
        "mcode": str(product.get("mcode") or "").strip(),
        "ui": ui,
        "ui1": str(product.get("ui") or "").strip() or ui,
        "ui2": str(product.get("ui2") or "").strip(),
        "mtp2": product.get("mtp2") or 1,
        "qty": qty_n,
        "order_qty": qty_n,
        "order_ui": ui,
        "price": _positive_money(product.get("price1")),
        "cost": _positive_money(product.get("costlast"))
        or _positive_money(product.get("costnet")),
        "hq_qtyoh2": None,
        "syp_qtyoh2": None,
        "company_qtyoh2": None,
        "propose_meta": {"iclow_origin": origin},
        "picked": True,
        "draft": {
            "saved": True,
            "updated_at": draft.get("updated_at"),
            "updated_by": draft.get("updated_by"),
            "stale": False,
            "stale_reasons": [],
            "qtymin": None,
        },
    }
    try:
        draft_l = float(draft["qtymin"]) if draft.get("qtymin") not in (None, "") else None
    except (TypeError, ValueError, KeyError):
        draft_l = None
    if draft_l is not None and draft_l > 0:
        item["order_qtymin"] = draft_l
        item["draft"]["qtymin"] = draft_l
    return item


def _merge_extra_waiting_drafts(items: list[dict[str, Any]]) -> None:
    """Append shared catalog/peer drafts that are not already on the ICLOW list."""
    have = {
        str(item.get("bcode") or "").strip()
        for item in items
        if str(item.get("bcode") or "").strip()
    }
    try:
        from src.hq_po.db import get_hq_po_supabase_client, list_extra_waiting_drafts

        drafts = list_extra_waiting_drafts(get_hq_po_supabase_client())
    except Exception:
        logger.warning("hq po extra-draft lookup failed", exc_info=True)
        return
    pending = [
        draft
        for draft in drafts
        if _valid_bcode(draft.get("bcode"))
        and str(draft.get("bcode") or "").strip() not in have
    ]
    if not pending:
        return
    codes = [str(draft.get("bcode") or "").strip() for draft in pending]
    try:
        products = fetch_sheet_products(codes)
    except Exception:
        logger.warning("hq po extra-draft catalog lookup failed", exc_info=True)
        products = {}
    try:
        names = fetch_vendor_names(
            [str(draft.get("vendor_acctno") or "").strip() for draft in pending]
        )
    except Exception:
        logger.warning("hq po extra-draft vendor name lookup failed", exc_info=True)
        names = {}
    try:
        hq, syp, stock_ok = fetch_dual_stock(codes)
    except Exception:
        logger.warning("hq po extra-draft stock lookup failed", exc_info=True)
        hq, syp, stock_ok = {}, {}, False
    try:
        parts9 = fetch_parts9_qty(codes)
    except Exception:
        logger.warning("hq po extra-draft parts9 lookup failed", exc_info=True)
        parts9 = {}
    extras: list[dict[str, Any]] = []
    for draft in pending:
        bcode = str(draft.get("bcode") or "").strip()
        if not bcode or bcode in have:
            continue
        item = _extra_draft_item(draft, product=products.get(bcode) or {}, names=names)
        if stock_ok:
            hq_meta = hq.get(bcode)
            syp_meta = syp.get(bcode)
            if hq_meta is None or syp_meta is None:
                hq_meta = hq_meta or {"qtyoh2": 0, "mtp2": 1, "blocked": False}
                syp_meta = syp_meta or {"qtyoh2": 0, "mtp2": 1, "blocked": False}
            _attach_stock(item, hq_meta, syp_meta)
        qty = parts9.get(bcode)
        if qty:
            item["parts9_qty"] = qty
        extras.append(item)
        have.add(bcode)
    if not extras:
        return
    from src.hq_po.vendor_link import apply_vendor_blocks

    apply_vendor_blocks(extras)
    _attach_photos(extras)
    items.extend(extras)


def _catalog_for(bcodes: list[str]) -> dict[str, dict[str, Any]]:
    try:
        return fetch_sheet_products(bcodes)
    except Exception:
        logger.warning("hq po catalog lookup failed", exc_info=True)
        return {}


def _valid_bcode(value: Any) -> bool:
    """A PARTS9 code has a digit. A blank or dash line is not a product."""
    code = str(value or "").strip()
    return bool(code) and any(ch.isdigit() for ch in code)


def _doc(docs: list[dict[str, str]], docno: str, order_id: str = "") -> None:
    doc = str(docno or "").strip()
    if not doc or any(item.get("docno") == doc for item in docs):
        return
    docs.append({"docno": doc, "order_id": str(order_id or "").strip()})


def describe_holds(
    rows: list[dict[str, Any]],
    held: dict[int, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Say whether a product is on รอสั่ง, and which older PO it came back from.

    ORDERED=X is the legacy move from ordered back to รอสั่ง, so it stays on
    the list. A line already on an open HQ PO, with any other status, does not.
    """
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        bcode = str(row.get("bcode") or "").strip()
        if bcode:
            grouped.setdefault(bcode, []).append(row)
    out: dict[str, dict[str, Any]] = {}
    for bcode, group in grouped.items():
        visible = False
        docs: list[dict[str, str]] = []
        for row in group:
            try:
                iclow_id = int(row.get("iclow_id") or 0)
            except (TypeError, ValueError):
                iclow_id = 0
            ordered = str(row.get("ordered") or "").strip().upper()
            parent = held.get(iclow_id) or {}
            parent_doc = str(parent.get("docno") or "").strip()
            parent_id = str(parent.get("order_id") or "").strip()
            iclow_doc = str(row.get("docno") or "").strip()
            returned = ordered == "X"
            if returned or not parent:
                visible = True
            if returned or parent:
                _doc(docs, parent_doc, parent_id)
                if iclow_doc != parent_doc:
                    _doc(docs, iclow_doc)
        out[bcode] = {"waiting": visible, "docs": docs}
    return out


def visible_waiting_rows(
    rows: list[dict[str, Any]],
    held: dict[int, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Keep ORDERED=X. Hide any other line that already belongs to an open HQ PO."""
    visible: list[dict[str, Any]] = []
    for row in rows:
        ordered = str(row.get("ordered") or "").strip().upper()
        try:
            iclow_id = int(row.get("iclow_id") or 0)
        except (TypeError, ValueError):
            iclow_id = 0
        parent = held.get(iclow_id) or {}
        if ordered != "X" and parent:
            continue
        item = dict(row)
        if ordered == "X":
            parent_doc = str(parent.get("docno") or "").strip()
            parent_id = str(parent.get("order_id") or "").strip()
            iclow_doc = str(row.get("docno") or "").strip()
            if parent_doc.upper().startswith("HP") and parent_id:
                item["prior_order"] = {"docno": parent_doc, "order_id": parent_id}
            if iclow_doc and iclow_doc != parent_doc:
                item["legacy_docno"] = iclow_doc
            elif parent_doc and not parent_doc.upper().startswith("HP"):
                item["legacy_docno"] = parent_doc
        visible.append(item)
    return visible


def without_incoming_duplicates(
    rows: list[dict[str, Any]],
    incoming: dict[str, float] | None,
) -> list[dict[str, Any]]:
    """Hide รอสั่ง rows whose product already has enough ค้างรับ.

    A new ORDERED=N row for a bcode that still has ORDERED=Y unreceived is a
    duplicate wait when the waiting qty is covered by ค้างรับ — the Supabase
    open-line filter keys only by iclow_id, so it cannot catch this.
    When waiting qty is greater than ค้างรับ the row stays visible as สั่งเพิ่ม.
    ORDERED=X (returned from ค้างรับ) stays visible.
    When ``incoming`` is None the PARTS9 ค้างรับ read failed: leave rows as-is
    (the open-PO iclow_id filter may already have run).
    """
    if incoming is None:
        return list(rows)
    out: list[dict[str, Any]] = []
    for row in rows:
        ordered = str(row.get("ordered") or "").strip().upper()
        if ordered == "X":
            out.append(row)
            continue
        bcode = str(row.get("bcode") or "").strip()
        try:
            held_qty = float(incoming.get(bcode) or 0)
        except (TypeError, ValueError):
            held_qty = 0.0
        if held_qty <= 0:
            out.append(row)
            continue
        try:
            wait_qty = float(row.get("qty") or 0)
        except (TypeError, ValueError):
            wait_qty = 0.0
        # Covered by ค้างรับ → duplicate. Larger wait qty → keep as สั่งเพิ่ม.
        if wait_qty > 0 and wait_qty > held_qty:
            out.append(row)
    return out


def _without_held_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop lines already on an open HQ PO or that already have PARTS9 ค้างรับ.

    ORDERED=X stays, with that PO linked. If Supabase open-line lookup fails we
    still apply the PARTS9 ค้างรับ filter so same-bcode duplicates do not flood
    the waiting list (previously this path returned every row unfiltered).
    """
    ids: list[int] = []
    for row in rows:
        try:
            iclow_id = int(row.get("iclow_id") or 0)
        except (TypeError, ValueError):
            continue
        if iclow_id > 0:
            ids.append(iclow_id)
    held: dict[int, dict[str, Any]] = {}
    if ids:
        try:
            from src.hq_po.db import get_hq_po_supabase_client, open_lines_for_iclow

            held = open_lines_for_iclow(get_hq_po_supabase_client(), ids)
        except Exception:
            logger.warning("hq po open-line lookup failed", exc_info=True)
            held = {}
    try:
        incoming: dict[str, float] | None = fetch_incoming_qty()
    except Exception:
        logger.warning("hq po incoming qty read failed while filtering waiting list", exc_info=True)
        incoming = None
    return without_incoming_duplicates(visible_waiting_rows(rows, held), incoming)


def build_suggest() -> dict[str, Any]:
    """Waiting lines only. The full AI scan stays on the AI tab."""
    # A receive can land while the AI tab still holds an old insight cache.
    invalidate_insight_cache()
    rows = _without_held_rows(
        [row for row in fetch_to_order_rows() if _valid_bcode(row.get("bcode"))]
    )
    bcodes = [str(row.get("bcode") or "").strip() for row in rows if str(row.get("bcode") or "").strip()]
    # The ledger rebuild scans PIDET and SIDET. It runs after this response.
    schedule_qtyoh2_refresh(bcodes)

    def _names() -> dict[str, str]:
        try:
            return fetch_vendor_names([row["vendor"] for row in rows])
        except Exception:
            logger.warning("hq po vendor name lookup failed", exc_info=True)
            return {}

    def _incoming() -> dict[str, float]:
        try:
            return fetch_incoming_qty()
        except Exception:
            logger.warning("hq po incoming qty read failed", exc_info=True)
            return {}

    def _parts9() -> dict[str, float]:
        try:
            return fetch_parts9_qty(bcodes)
        except Exception:
            logger.warning("hq po parts9 qty read failed", exc_info=True)
            return {}

    def _policies() -> dict[str, dict[str, Any]]:
        try:
            return load_insight_policies_for(bcodes)
        except Exception:
            logger.warning("hq po insight policy read failed", exc_info=True)
            return {}

    def _settle(items: list[dict[str, Any]]) -> None:
        from src.hq_po.vendor_link import settle_waiting_vendors

        settle_waiting_vendors(items)

    with ThreadPoolExecutor(max_workers=8) as pool:
        names_f = pool.submit(_names)
        stock_f = pool.submit(fetch_dual_stock, bcodes)
        incoming_f = pool.submit(_incoming)
        parts9_f = pool.submit(_parts9)
        policies_f = pool.submit(_policies)
        products_f = pool.submit(_catalog_for, bcodes)
        names = names_f.result()
        items = [_iclow_item(row, names) for row in rows]
        settle_f = pool.submit(_settle, items)
        marks_f = pool.submit(_attach_release_marks, items)
        hq, syp, stock_ok = stock_f.result()
        incoming = incoming_f.result()
        parts9 = parts9_f.result()
        policies = policies_f.result() if stock_ok else {}
        products = products_f.result()
        settle_f.result()
        marks_f.result()
    # After settle so stale checks see the resolved vendor, then draft overlays it.
    _attach_waiting_drafts(items)
    from src.hq_po.vendor_link import apply_vendor_blocks

    apply_vendor_blocks(items)
    if stock_ok:
        for item in items:
            bcode = item.get("bcode") or ""
            hq_meta = hq.get(bcode)
            syp_meta = syp.get(bcode)
            if hq_meta is None or syp_meta is None:
                # Missing ICMAS row means that site has no stock record.
                # A failed site read is handled by stock_ok above.
                hq_meta = hq_meta or {"qtyoh2": 0, "mtp2": 1, "blocked": False}
                syp_meta = syp_meta or {"qtyoh2": 0, "mtp2": 1, "blocked": False}
            _attach_stock(item, hq_meta, syp_meta)
        if policies:
            annotate_iclow_items(items, policies, incoming=incoming)
    _attach_parts9(items, parts9)
    attach_catalog(items, products)
    _attach_photos(items)
    # Catalog / peer drafts survive refresh; skip bcodes already on ICLOW.
    _merge_extra_waiting_drafts(items)
    return {
        "items": sort_products(items),
        "stock_ok": stock_ok,
        "insight_pending": False,
    }


def build_insight_only(*, force: bool = False) -> dict[str, Any]:
    """AI lines that are not already on HQ ICLOW. Waits for the background scan."""
    if force:
        invalidate_insight_cache()
    rows = fetch_to_order_rows()
    policies = load_insight_policies()
    iclow_bcodes = {str(row.get("bcode") or "").strip() for row in rows if row.get("bcode")}
    if not policies:
        return {"items": []}
    try:
        incoming = fetch_incoming_qty()
    except Exception:
        logger.warning("hq po incoming qty read failed", exc_info=True)
        return {"items": []}
    lines = _ensure_insight_future(policies, iclow_bcodes, incoming).result()
    _attach_parts9(lines)
    attach_catalog(lines)
    _attach_photos(lines)
    from src.hq_po.vendor_link import apply_vendor_blocks

    apply_vendor_blocks(lines)
    return {"items": lines}
