"""Read HQ ค้างรับ from ICLOW. Never writes RECEIVED here."""

from __future__ import annotations

from typing import Any

from src.hq_po.iclow_read import (
    fetch_incoming_lines,
    fetch_sheet_products,
    fetch_vendor_cards,
    search_vendors as search_apmas_vendors,
    thumb_url,
)


def _po_key(row: dict[str, Any]) -> str:
    return str(row.get("hq_po_docno") or row.get("docno") or "").strip()


def _line_preview(row: dict[str, Any]) -> dict[str, Any]:
    """Compact product row shown under an open PO checkbox."""
    return {
        "bcode": str(row.get("bcode") or "").strip(),
        "descr": str(row.get("descr") or "").strip(),
        "model": str(row.get("model") or "").strip(),
        "brand": str(row.get("brand") or "").strip(),
        "pcode": str(row.get("pcode") or "").strip(),
        "mcode": str(row.get("mcode") or "").strip(),
        "photo": str(row.get("photo") or "").strip(),
        "qty": float(row.get("qty") or 0),
        "ui": str(row.get("ui") or "").strip(),
        "qtyoh2": row.get("qtyoh2"),
    }


def _enrich_costs(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach ICMAS cost + identity fields and a product photo URL."""
    bcodes = [str(r.get("bcode") or "").strip() for r in rows if r.get("bcode")]
    products = fetch_sheet_products(bcodes) if bcodes else {}
    photo_cache: dict[str, str] = {}
    out: list[dict[str, Any]] = []
    for row in rows:
        bcode = str(row.get("bcode") or "").strip()
        product = products.get(bcode) or {}
        costlast = float(product.get("costlast") or 0) or 0.0
        costnet = float(product.get("costnet") or 0) or 0.0
        cost = costlast if costlast > 0 else costnet
        if bcode and bcode not in photo_cache:
            photo_cache[bcode] = thumb_url(bcode)
        ui1 = str(product.get("ui") or "").strip()
        ui2 = str(product.get("ui2") or "").strip()
        try:
            mtp2 = float(product.get("mtp2") or 0) or None
        except (TypeError, ValueError):
            mtp2 = None
        qtyoh2 = product.get("qtyoh2") if bcode and product else None
        # Keep the ICLOW stamp unit when present so pack POs stay in ลัง/กล่อง.
        stamped_ui = str(row.get("ui") or "").strip()
        out.append(
            {
                **row,
                "descr": str(product.get("descr") or row.get("descr") or "").strip(),
                "model": str(product.get("model") or row.get("model") or "").strip(),
                "brand": str(product.get("brand") or row.get("brand") or "").strip(),
                "pcode": str(product.get("pcode") or row.get("pcode") or "").strip(),
                "mcode": str(product.get("mcode") or row.get("mcode") or "").strip(),
                "location1": str(product.get("location1") or row.get("location1") or "").strip(),
                "code1": str(product.get("code1") or row.get("code1") or "").strip(),
                "ui": stamped_ui or ui1,
                "ui1": ui1,
                "ui2": ui2,
                "mtp2": mtp2 if mtp2 and mtp2 > 0 else None,
                "photo": photo_cache.get(bcode) or "",
                "costlast": costlast if costlast > 0 else None,
                "costnet": costnet if costnet > 0 else None,
                "cost": cost,
                "price1": product.get("price1"),
                "qtyoh2": qtyoh2,
            }
        )
    return out


def _po_vendor_pool(acctno: str) -> set[str]:
    """Bill vendor plus explicit PO-share siblings (uppercase)."""
    acct = (acctno or "").strip().upper()
    if not acct:
        return set()
    try:
        from src.hq_receive.db_v2 import po_vendor_pool

        return {a.strip().upper() for a in po_vendor_pool(acct) if str(a or "").strip()}
    except Exception:
        return {acct}


def list_open_lines(
    *,
    acctno: str = "",
    q: str = "",
    po_docnos: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Ordered-not-received HQ ICLOW lines, optionally filtered by vendor / PO / search.

    When ``acctno`` is in a vendor PO group, open lines from sibling AP codes in
    the same group are included. The bill still posts to the selected acctno.
    """
    acct = (acctno or "").strip().upper()
    needle = (q or "").strip().lower()
    wanted_pos = {
        str(p or "").strip().upper()
        for p in (po_docnos or [])
        if str(p or "").strip()
    }
    rows = fetch_incoming_lines()
    if acct:
        pool = _po_vendor_pool(acct)
        rows = [r for r in rows if (r.get("vendor") or "").strip().upper() in pool]
    if needle:
        rows = [
            r
            for r in rows
            if needle in (r.get("bcode") or "").lower()
            or needle in (r.get("descr") or "").lower()
            or needle in (r.get("docno") or "").lower()
            or needle in (r.get("vendor") or "").lower()
            or needle in (r.get("mcode") or "").lower()
            or needle in (r.get("pcode") or "").lower()
        ]

    iclow_ids = [int(r["iclow_id"]) for r in rows if r.get("iclow_id")]
    po_by_iclow: dict[int, dict[str, Any]] = {}
    try:
        from src.hq_po.db import get_hq_po_supabase_client, open_lines_for_iclow

        client = get_hq_po_supabase_client()
        po_by_iclow = open_lines_for_iclow(client, iclow_ids)
    except Exception:
        po_by_iclow = {}

    vendors = fetch_vendor_cards([r.get("vendor") or "" for r in rows])
    out: list[dict[str, Any]] = []
    for row in rows:
        vendor = (row.get("vendor") or "").strip()
        card = vendors.get(vendor) or {}
        po = po_by_iclow.get(int(row["iclow_id"])) or {}
        enriched = {
            **row,
            "vendor_name": card.get("name") or "",
            "vendor_term": card.get("term") or "",
            "hq_po_docno": (po.get("docno") or row.get("docno") or "").strip(),
            "hq_po_line_id": po.get("line_id"),
            "hq_po_order_id": po.get("order_id"),
        }
        if wanted_pos:
            key = _po_key(enriched).upper()
            if key not in wanted_pos:
                continue
        out.append(enriched)
    # PO stamp order (docno + ICLOW id), not BCODE alpha — matches the paper PO.
    enriched = _enrich_costs(out)
    enriched.sort(
        key=lambda r: (
            str(r.get("hq_po_docno") or r.get("docno") or "").strip(),
            int(r.get("iclow_id") or 0),
        )
    )
    return enriched


def list_open_pos(*, acctno: str = "") -> list[dict[str, Any]]:
    """Open POs for a vendor (or all), rolled up from ค้างรับ lines.

    Each PO includes a ``lines`` preview so the operator can verify the bill
    without opening it first.
    """
    lines = list_open_lines(acctno=acctno)
    by: dict[str, dict[str, Any]] = {}
    for line in lines:
        po = _po_key(line) or "(ไม่มีเลข PO)"
        bucket = by.setdefault(
            po,
            {
                "po_docno": po,
                "vendor": (line.get("vendor") or "").strip(),
                "vendor_name": line.get("vendor_name") or "",
                "line_count": 0,
                "qty_total": 0.0,
                "docdate": line.get("docdate"),
                "lines": [],
            },
        )
        bucket["line_count"] += 1
        bucket["qty_total"] += float(line.get("qty") or 0)
        bucket["lines"].append(_line_preview(line))
        if line.get("vendor_name"):
            bucket["vendor_name"] = line["vendor_name"]
        if line.get("docdate") and (
            not bucket.get("docdate") or str(line["docdate"]) < str(bucket["docdate"])
        ):
            bucket["docdate"] = line["docdate"]
    rows = list(by.values())
    rows.sort(key=lambda r: (str(r.get("docdate") or ""), r.get("po_docno") or ""), reverse=True)
    return rows


def list_open_vendors(*, q: str = "") -> list[dict[str, Any]]:
    """Vendors that still have ค้างรับ lines, with counts.

    Also lists PO-group siblings that have no own ICLOW rows so ops can pick the
    bill AP code (e.g. 7SCL5) while POs live under another member (7SCL).
    """
    lines = list_open_lines()
    by: dict[str, dict[str, Any]] = {}
    for line in lines:
        acct = (line.get("vendor") or "").strip().upper()
        if not acct:
            continue
        bucket = by.setdefault(
            acct,
            {
                "acctno": acct,
                "name": line.get("vendor_name") or acct,
                "line_count": 0,
                "qty_total": 0.0,
                "po_group": None,
                "po_shared": False,
            },
        )
        bucket["line_count"] += 1
        bucket["qty_total"] += float(line.get("qty") or 0)
        if line.get("vendor_name"):
            bucket["name"] = line["vendor_name"]

    try:
        from src.hq_receive.db_v2 import list_vendor_po_groups

        groups = list_vendor_po_groups()
    except Exception:
        groups = {}

    if groups:
        for acct_key in list(by.keys()):
            group = groups.get(acct_key)
            if not group:
                continue
            siblings = [a for a, gk in groups.items() if gk == group]
            shared = len(siblings) > 1
            by[acct_key]["po_group"] = group
            by[acct_key]["po_shared"] = shared
            for sibling in siblings:
                if sibling in by:
                    by[sibling]["po_group"] = group
                    by[sibling]["po_shared"] = shared
                    continue
                by[sibling] = {
                    "acctno": sibling,
                    "name": sibling,
                    "line_count": 0,
                    "qty_total": 0.0,
                    "po_group": group,
                    "po_shared": shared,
                }
        # Names for siblings that never appeared on ICLOW rows.
        missing = [a for a, row in by.items() if not row.get("name") or row["name"] == a]
        if missing:
            cards = fetch_vendor_cards(missing)
            for acct, card in cards.items():
                key = str(acct or "").strip().upper()
                if key in by and card.get("name"):
                    by[key]["name"] = card["name"]

    needle = (q or "").strip().lower()
    rows = list(by.values())
    if needle:
        rows = [
            r
            for r in rows
            if needle in (r.get("acctno") or "").lower()
            or needle in (r.get("name") or "").lower()
        ]
    rows.sort(key=lambda r: ((r.get("name") or "").lower(), r.get("acctno") or ""))
    return rows


def search_vendors(q: str, *, limit: int = 30) -> list[dict[str, Any]]:
    """Open-vendor list when q is empty; otherwise APMAS search + open counts."""
    open_map = {str(r["acctno"]).strip().upper(): r for r in list_open_vendors()}
    if not (q or "").strip():
        return list(open_map.values())[:limit]

    hits = search_apmas_vendors(q, limit=limit)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for hit in hits:
        acct = str(hit.get("acctno") or hit.get("ACCTNO") or "").strip().upper()
        name = str(hit.get("name") or hit.get("ACCTNAME") or "").strip()
        if not acct or acct in seen:
            continue
        seen.add(acct)
        open_row = open_map.get(acct) or {}
        out.append(
            {
                "acctno": acct,
                "name": name or open_row.get("name") or acct,
                "line_count": int(open_row.get("line_count") or 0),
                "qty_total": float(open_row.get("qty_total") or 0),
                "has_open": bool(open_row),
                "po_group": open_row.get("po_group"),
                "po_shared": bool(open_row.get("po_shared")),
            }
        )
        if len(out) >= limit:
            break
    return out
