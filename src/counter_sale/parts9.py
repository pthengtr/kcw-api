"""PARTS9 product + customer lookups for counter sale (HQ/SYP)."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import text

from src.parts9_explorer.db import format_sql_error, get_site_engine
from src.parts9_explorer.fifo import _PRODUCT_SQL, _float, _product_card
from src.receive_notes.parts9 import get_debtor as _rn_get_debtor
from src.receive_notes.parts9 import search_debtors as _rn_search_debtors

log = logging.getLogger("kcw.counter_sale.parts9")


def _site(branch: str) -> str:
    return "syp" if (branch or "").strip().upper() == "SYP" else "hq"


def customer_credit_blocked(acctname: str = "", remarks: str = "") -> bool:
    """PARTS9 marks งดเครดิต in ARMAS.ACCTNAME / REMARKS (no dedicated flag column)."""
    name = str(acctname or "")
    rem = str(remarks or "")
    blob = f"{name}\n{rem}"
    return (
        "งดให้เครดิต" in blob
        or "งดเครดิต" in blob
        or "***งด" in name
    )


def _customer_row(
    *,
    acctno: str,
    acctname: str,
    mobile: str = "",
    atprice: int = 1,
    remarks: str = "",
) -> dict[str, Any]:
    tier = int(atprice or 1)
    if tier < 1 or tier > 5:
        tier = 1
    blocked = customer_credit_blocked(acctname, remarks)
    return {
        "acctno": str(acctno or "").strip(),
        "acctname": str(acctname or "").strip(),
        "mobile": str(mobile or "").strip(),
        "atprice": tier,
        "credit_blocked": blocked,
        # Aliases kept for older UI checks / clients.
        "no_credit": blocked,
        "credit_hold": blocked,
    }


def search_customers(branch: str, q: str, *, limit: int = 30) -> list[dict[str, Any]]:
    """ARMAS search with ATPRICE for price-tier defaults."""
    site = _site(branch)
    needle = (q or "").strip()
    if len(needle) < 1:
        return []
    eng = get_site_engine(site)
    pat = f"%{needle}%"
    sql = text(
        """
        SELECT TOP (:lim)
          LTRIM(RTRIM(ACCTNO)) AS acctno,
          LTRIM(RTRIM(ACCTNAME)) AS acctname,
          LTRIM(RTRIM(COALESCE(MOBILE, ''))) AS mobile,
          TRY_CAST(ATPRICE AS int) AS atprice,
          LTRIM(RTRIM(COALESCE(REMARKS, ''))) AS remarks
        FROM dbo.ARMAS WITH (NOLOCK)
        WHERE ISNULL(CANCELED, 'N') <> 'Y'
          AND (
            LTRIM(RTRIM(ACCTNO)) LIKE :pat
            OR LTRIM(RTRIM(ACCTNAME)) LIKE :pat
            OR LTRIM(RTRIM(COALESCE(MOBILE, ''))) LIKE :pat
          )
        ORDER BY ACCTNAME
        """
    )
    try:
        with eng.connect() as conn:
            rows = conn.execute(sql, {"pat": pat, "lim": int(limit)}).mappings().all()
    except Exception as exc:
        # Fallback without ATPRICE if column missing on a legacy DB.
        log.warning("customer search with ATPRICE failed: %s", exc)
        raw = _rn_search_debtors(site, q, limit=limit)
        return [
            _customer_row(
                acctno=str(r.get("acctno") or ""),
                acctname=str(r.get("acctname") or ""),
                mobile=str(r.get("tax_id") or r.get("mobile") or ""),
            )
            for r in raw
        ]
    out: list[dict[str, Any]] = []
    for r in rows:
        out.append(
            _customer_row(
                acctno=str(r.get("acctno") or ""),
                acctname=str(r.get("acctname") or ""),
                mobile=str(r.get("mobile") or ""),
                atprice=int(r.get("atprice") or 1),
                remarks=str(r.get("remarks") or ""),
            )
        )
    return out


def get_customer(branch: str, acctno: str) -> dict[str, Any] | None:
    hits = search_customers(branch, acctno, limit=5)
    acct = (acctno or "").strip()
    for h in hits:
        if h.get("acctno") == acct:
            return h
    # Header fields from receive-notes helper
    row = _rn_get_debtor(_site(branch), acct)
    if not row:
        return None
    return _customer_row(
        acctno=str(row.get("acctno") or acct),
        acctname=str(row.get("acctname") or ""),
        mobile=str(row.get("tax_id") or row.get("mobile") or ""),
    )


def fifo_unit_cost(bcode: str) -> float | None:
    """HQ fifo.product on-hand unit cost (shared for SYP)."""
    code = (bcode or "").strip()
    if not code:
        return None
    try:
        from src.db.engine import get_engine

        with get_engine().connect() as conn:
            row = conn.execute(_PRODUCT_SQL, {"bcode": code}).mappings().first()
        if not row:
            return None
        card = _product_card(row)
        return _float(card.get("on_hand_unit_cost"))
    except Exception:
        log.debug("fifo lookup failed for %s", code, exc_info=True)
        return None


def lookup_product(branch: str, bcode: str) -> dict[str, Any] | None:
    code = (bcode or "").strip()
    if not code:
        return None
    site = _site(branch)
    eng = get_site_engine(site)
    sql = text(
        """
        SELECT TOP 1
          LTRIM(RTRIM(BCODE)) AS bcode,
          LTRIM(RTRIM(DESCR)) AS descr,
          LTRIM(RTRIM(COALESCE(PCODE, ''))) AS pcode,
          LTRIM(RTRIM(COALESCE(MCODE, ''))) AS mcode,
          LTRIM(RTRIM(COALESCE(UI1, N'หน่วย'))) AS ui1,
          LTRIM(RTRIM(COALESCE(UI2, ''))) AS ui2,
          TRY_CAST(MTP2 AS float) AS mtp2,
          TRY_CAST(PRICE1 AS float) AS price1,
          TRY_CAST(PRICE2 AS float) AS price2,
          TRY_CAST(PRICE3 AS float) AS price3,
          TRY_CAST(PRICE4 AS float) AS price4,
          TRY_CAST(PRICE5 AS float) AS price5,
          TRY_CAST(PRICEM1 AS float) AS pricem1,
          TRY_CAST(PRICEM2 AS float) AS pricem2,
          TRY_CAST(PRICEM3 AS float) AS pricem3,
          TRY_CAST(PRICEM4 AS float) AS pricem4,
          TRY_CAST(PRICEM5 AS float) AS pricem5,
          TRY_CAST(COSTLAST AS float) AS costlast,
          TRY_CAST(COSTNET AS float) AS costnet,
          TRY_CAST(QTYOH2 AS float) AS qtyoh2,
          LTRIM(RTRIM(COALESCE(ISVAT, 'N'))) AS isvat
        FROM dbo.ICMAS WITH (NOLOCK)
        WHERE LTRIM(RTRIM(BCODE)) = :bcode
        """
    )
    try:
        with eng.connect() as conn:
            row = conn.execute(sql, {"bcode": code}).mappings().first()
    except Exception as exc:
        raise RuntimeError(format_sql_error(exc, site=site)) from exc
    if not row:
        return None
    prices = {
        "PRICE1": row.get("price1"),
        "PRICE2": row.get("price2"),
        "PRICE3": row.get("price3"),
        "PRICE4": row.get("price4"),
        "PRICE5": row.get("price5"),
        "PRICEM1": row.get("pricem1"),
        "PRICEM2": row.get("pricem2"),
        "PRICEM3": row.get("pricem3"),
        "PRICEM4": row.get("pricem4"),
        "PRICEM5": row.get("pricem5"),
    }
    isvat = str(row.get("isvat") or "N").strip().upper() or "N"
    if isvat not in {"Y", "N"}:
        isvat = "Y" if isvat.startswith("Y") else "N"
    return {
        "bcode": str(row.get("bcode") or code).strip(),
        "descr": str(row.get("descr") or "").strip(),
        "pcode": str(row.get("pcode") or "").strip(),
        "mcode": str(row.get("mcode") or "").strip(),
        "ui": str(row.get("ui1") or "หน่วย").strip(),
        "ui1": str(row.get("ui1") or "หน่วย").strip(),
        "ui2": str(row.get("ui2") or "").strip(),
        "mtp2": float(row.get("mtp2") or 1) or 1.0,
        "prices": prices,
        "price1": row.get("price1"),
        "costlast": row.get("costlast"),
        "costnet": row.get("costnet"),
        "qtyoh2": float(row.get("qtyoh2") or 0),
        "isvat": isvat,
        "fifo_unit": fifo_unit_cost(code),
    }


def _pos_search_hit(product: dict[str, Any]) -> dict[str, Any]:
    """Map PARTS9 explorer search hit → POS list fields (select still uses lookup_product)."""
    prices = product.get("prices") or {}
    ui1 = str(product.get("ui1") or "").strip() or "หน่วย"
    ui2 = str(product.get("ui2") or "").strip()
    try:
        mtp2 = float(product.get("mtp2") or 0) or 1.0
    except (TypeError, ValueError):
        mtp2 = 1.0
    return {
        "bcode": str(product.get("bcode") or "").strip(),
        "descr": str(product.get("descr") or "").strip(),
        "pcode": str(product.get("pcode") or "").strip(),
        "mcode": str(product.get("mcode") or "").strip(),
        "brand": str(product.get("brand") or "").strip(),
        "model": str(product.get("model") or "").strip(),
        "location": str(product.get("location") or "").strip(),
        "location1": str(product.get("location1") or "").strip(),
        "location2": str(product.get("location2") or "").strip(),
        "ui": ui1,
        "ui1": ui1,
        "ui2": ui2,
        "mtp2": mtp2 if mtp2 > 0 else 1.0,
        "prices": prices,
        "price1": prices.get("PRICE1"),
        "qtyoh2": float(product.get("qtyoh2") or 0),
    }


def search_products(branch: str, q: str, *, limit: int = 20) -> list[dict[str, Any]]:
    """POS search popup — same query logic as PARTS9 explorer Service ค้นหา.

    Cart add still uses ``lookup_product`` (exact BCODE) so barcode scan / sale
    pricing / VAT / stock cut stay unchanged.
    """
    needle = (q or "").strip()
    if len(needle) < 1:
        return []
    from src.parts9_explorer.search import search_products as explorer_search

    site = _site(branch)
    top = max(1, min(int(limit), 50))
    products, error = explorer_search(
        needle,
        site=site,
        # Match Service ค้นหา PARTS9 defaults (รวมไม่สั่งเพิ่ม + เฉพาะร้าน).
        include_skip=True,
        shop_only=True,
        limit=top,
    )
    if error:
        raise RuntimeError(error)
    return [_pos_search_hit(p) for p in products if str(p.get("bcode") or "").strip()]
