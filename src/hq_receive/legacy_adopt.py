"""Adopt legacy Kacc9 PARTS9 purchase / claim / return bills into hq_receive overlay."""

from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Any

from sqlalchemy import text

from src.hq_receive import db, db_v2
from src.hq_receive.docno import bn_prefix, format_bn
from src.hq_receive.guards import HqReceiveError
from src.hq_receive import vendor_tax
from src.hq_receive.legacy_text import (
    format_pimas_remarks,
    normalize_return_claim_docno,
    parse_internal_docno_from_remarks,
    parse_kbn_from_remarks,
    resolve_legacy_vendor_billno,
)
from src.transfer.writers._engine import writer_engine_for_branch

logger = logging.getLogger(__name__)

# Columns that exist on hq_receive.receipts (no ``tax`` — that lives on credit_notes).
# Selecting a missing column makes PostgREST return a Query Error; a bare except
# then looks like "source not adopted" for claim/return import.
_OVERLAY_PIMAS_SELECT = (
    "receipt_id,short_id,status,pimas_billno,kcw_billno,"
    "vendor_acctno,vendor_name,vat,doc_type,vat_mode"
)

BILLTYPE_PURCHASE = "1"
BILLTYPE_CN_OR_CLAIM = "2"
BOOKNO_CLAIM = "3"  # warranty claim stock-out (KCWN / legacy KWCN)
BOOKNO_RETURN = "5"  # purchase credit note / goods return (KCCN)
# PARTS9 runs at compatibility level 100 — OPENJSON is not available there.
_OVERLAY_TMP = "#kcw_hq_recv_overlay"

_CLAIM_BILLNO_RE = re.compile(r"^(?:7)?(?:KCWN|KWCN)\d{4}-\d{3}$", re.IGNORECASE)
_RETURN_BILLNO_RE = re.compile(r"^(?:7)?KCCN\d{4}-\d{3}$", re.IGNORECASE)
_KIND_LABELS = {
    "purchase": "บิลซื้อ",
    "claim": "บิลเคลม",
    "return": "บิลคืนสินค้า",
}


def _iso_date(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    raw = str(value).strip()
    if not raw:
        return None
    return raw[:10]


def _num(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def classify_legacy_kind(row: dict[str, Any]) -> str | None:
    """Map a PARTS9 PIMAS row to ``purchase`` / ``claim`` / ``return`` (or None)."""
    bt = str(row.get("BILLTYPE") or "").strip()
    book = str(row.get("BOOKNO") or "").strip()
    bn = str(row.get("BILLNO") or "").strip().upper()
    if bt == BILLTYPE_PURCHASE:
        return "purchase"
    if bt != BILLTYPE_CN_OR_CLAIM:
        return None
    if book == BOOKNO_CLAIM or _CLAIM_BILLNO_RE.match(bn):
        return "claim"
    if book == BOOKNO_RETURN or _RETURN_BILLNO_RE.match(bn):
        return "return"
    # Ambiguous BILLTYPE=2: zero-money → claim, else money CN/return.
    if abs(_num(row.get("AFTERTAX"))) < 0.005 and abs(_num(row.get("BEFORETAX"))) < 0.005:
        return "claim"
    return "return"


def resolve_search_kind(q: str = "", kind: str | None = None) -> str:
    """Resolve search kind; infer claim/return from bill-number shaped queries."""
    k = str(kind or "").strip().lower()
    if k in {"purchase", "claim", "return", "all"}:
        return k
    raw = str(q or "").strip().upper()
    if _CLAIM_BILLNO_RE.match(raw) or re.match(r"^(?:7)?(?:KCWN|KWCN)", raw):
        return "claim"
    if _RETURN_BILLNO_RE.match(raw) or re.match(r"^(?:7)?KCCN", raw):
        return "return"
    return "purchase"


def _acct_key(value: Any) -> str:
    return str(value or "").strip().upper()


def _bill_key(value: Any) -> str:
    return str(value or "").strip().upper()


def _vendor_pool(acctno: str, groups: dict[str, str] | None = None) -> list[str]:
    """Exact creditor plus explicit VAT-pair siblings (KCY/7KCY), never a bare leading 7."""
    key = _acct_key(acctno)
    if not key:
        return []
    pool = [_acct_key(a) for a in db_v2.po_vendor_pool(key, groups)]
    return [a for a in pool if a] or [key]


def _same_vendor(left: Any, right: Any) -> bool:
    a = _acct_key(left)
    b = _acct_key(right)
    if not a or not b:
        return a == b
    if a == b:
        return True
    return a in _vendor_pool(b) or b in _vendor_pool(a)


def _add_overlay_purchase_keys(keys: set[str], row: dict[str, Any]) -> None:
    """Collect PARTS9 BILLNO + vendor invoice keys for one live overlay receipt.

    After legacy BN* posts, PARTS9 ``BILLNO`` may later be renamed to the vendor
    invoice while overlay still stores the old ``pimas_billno``. Excluding only
    ``pimas_billno`` then re-lists that purchase for import and hits the vendor
    unique index. Also index ``vendor_billno`` / ``kcw_billno`` so search and
    adopt can match either identity.
    """
    if str(row.get("status") or "") == "canceled":
        return
    for field in ("pimas_billno", "vendor_billno", "kcw_billno"):
        bn = str(row.get(field) or "").strip()
        if bn:
            keys.add(bn.upper())


def _add_overlay_vendor_bill_keys(
    keys: set[tuple[str, str]],
    row: dict[str, Any],
    *,
    fields: tuple[str, ...],
    groups: dict[str, str] | None = None,
) -> None:
    """Index overlay bill keys under the receipt creditor and its VAT-pair accounts."""
    if str(row.get("status") or "") == "canceled":
        return
    acct = _acct_key(row.get("vendor_acctno"))
    members = _vendor_pool(acct, groups) if acct else [""]
    for field in fields:
        bn = _bill_key(row.get(field))
        if not bn:
            continue
        for member in members:
            keys.add((member, bn))


def _overlay_pimas_keys() -> set[str]:
    """PARTS9 / vendor bill keys already present on overlay receipts (any live status)."""
    keys: set[str] = set()
    for store in (db_v2._MEMORY, db._MEMORY):  # noqa: SLF001 - shared memory maps
        for row in store.values():
            _add_overlay_purchase_keys(keys, row)
    if db._use_memory():  # noqa: SLF001
        return keys
    try:
        client = db.get_hq_receive_supabase_client()
        # Page through all overlay bill keys — a hard 5k cap hid nothing today, but
        # recent HQ-receive posts fill the newest PARTS9 window and would starve
        # legacy results if we under-count overlay keys.
        start = 0
        page = 1000
        while True:
            rows = db._rows(  # noqa: SLF001
                db._table(client, "receipts")  # noqa: SLF001
                # Include vendor_billno / kcw_billno so renamed PARTS9 BILLNOs
                # still match overlay after legacy BN* posts.
                .select("vendor_acctno,pimas_billno,vendor_billno,kcw_billno,status")
                .range(start, start + page - 1)
                .execute()
            )
            if not rows:
                break
            for r in rows:
                _add_overlay_purchase_keys(keys, r)
            if len(rows) < page:
                break
            start += page
    except Exception:
        pass
    return keys


def _overlay_purchase_vendor_keys() -> set[tuple[str, str]]:
    """(creditor, bill) keys already on overlay purchases, including VAT-pair accounts."""
    keys: set[tuple[str, str]] = set()
    fields = ("pimas_billno", "vendor_billno", "kcw_billno")
    groups = db_v2.list_vendor_po_groups()
    for store in (db_v2._MEMORY, db._MEMORY):  # noqa: SLF001
        for row in store.values():
            _add_overlay_vendor_bill_keys(keys, row, fields=fields, groups=groups)
    if db._use_memory():  # noqa: SLF001
        return keys
    try:
        client = db.get_hq_receive_supabase_client()
        start = 0
        page = 1000
        while True:
            rows = db._rows(  # noqa: SLF001
                db._table(client, "receipts")  # noqa: SLF001
                .select("vendor_acctno,pimas_billno,vendor_billno,kcw_billno,status")
                .range(start, start + page - 1)
                .execute()
            )
            if not rows:
                break
            for r in rows:
                _add_overlay_vendor_bill_keys(keys, r, fields=fields, groups=groups)
            if len(rows) < page:
                break
            start += page
    except Exception:
        pass
    return keys


def _overlay_claim_wn_keys() -> set[str]:
    keys: set[str] = set()
    for row in db._MEMORY_CLAIMS.values():  # noqa: SLF001
        bn = str(row.get("wn_billno") or "").strip()
        if bn and str(row.get("status") or "") != "canceled":
            keys.add(bn.upper())
    if db._use_memory():  # noqa: SLF001
        return keys
    try:
        client = db.get_hq_receive_supabase_client()
        start = 0
        page = 1000
        while True:
            rows = db._rows(  # noqa: SLF001
                db._table(client, "claims")  # noqa: SLF001
                .select("wn_billno,status")
                .range(start, start + page - 1)
                .execute()
            )
            if not rows:
                break
            for r in rows:
                bn = str(r.get("wn_billno") or "").strip()
                if bn and str(r.get("status") or "") != "canceled":
                    keys.add(bn.upper())
            if len(rows) < page:
                break
            start += page
    except Exception:
        pass
    return keys


def _overlay_claim_vendor_keys() -> set[tuple[str, str]]:
    keys: set[tuple[str, str]] = set()
    groups = db_v2.list_vendor_po_groups()
    for row in db._MEMORY_CLAIMS.values():  # noqa: SLF001
        _add_overlay_vendor_bill_keys(keys, row, fields=("wn_billno",), groups=groups)
    if db._use_memory():  # noqa: SLF001
        return keys
    try:
        client = db.get_hq_receive_supabase_client()
        start = 0
        page = 1000
        while True:
            rows = db._rows(  # noqa: SLF001
                db._table(client, "claims")  # noqa: SLF001
                .select("vendor_acctno,wn_billno,status")
                .range(start, start + page - 1)
                .execute()
            )
            if not rows:
                break
            for r in rows:
                _add_overlay_vendor_bill_keys(keys, r, fields=("wn_billno",), groups=groups)
            if len(rows) < page:
                break
            start += page
    except Exception:
        pass
    return keys


def _overlay_cn_keys() -> set[str]:
    keys: set[str] = set()
    for row in db._MEMORY_CREDIT_NOTES.values():  # noqa: SLF001
        bn = str(row.get("cn_billno") or "").strip()
        if bn and str(row.get("status") or "") != "canceled":
            keys.add(bn.upper())
    if db._use_memory():  # noqa: SLF001
        return keys
    try:
        client = db.get_hq_receive_supabase_client()
        start = 0
        page = 1000
        while True:
            rows = db._rows(  # noqa: SLF001
                db._table(client, "credit_notes")  # noqa: SLF001
                .select("cn_billno,status")
                .range(start, start + page - 1)
                .execute()
            )
            if not rows:
                break
            for r in rows:
                bn = str(r.get("cn_billno") or "").strip()
                if bn and str(r.get("status") or "") != "canceled":
                    keys.add(bn.upper())
            if len(rows) < page:
                break
            start += page
    except Exception:
        pass
    return keys


def _overlay_cn_vendor_keys() -> set[tuple[str, str]]:
    keys: set[tuple[str, str]] = set()
    groups = db_v2.list_vendor_po_groups()
    for row in db._MEMORY_CREDIT_NOTES.values():  # noqa: SLF001
        _add_overlay_vendor_bill_keys(keys, row, fields=("cn_billno",), groups=groups)
    if db._use_memory():  # noqa: SLF001
        return keys
    try:
        client = db.get_hq_receive_supabase_client()
        start = 0
        page = 1000
        while True:
            rows = db._rows(  # noqa: SLF001
                db._table(client, "credit_notes")  # noqa: SLF001
                .select("vendor_acctno,cn_billno,status")
                .range(start, start + page - 1)
                .execute()
            )
            if not rows:
                break
            for r in rows:
                _add_overlay_vendor_bill_keys(keys, r, fields=("cn_billno",), groups=groups)
            if len(rows) < page:
                break
            start += page
    except Exception:
        pass
    return keys


def _overlay_adopted_keys(*, kind: str) -> set[str]:
    """BILLNOs already imported for the search kind (prevents duplicate listing)."""
    if kind == "purchase":
        return _overlay_pimas_keys()
    if kind == "claim":
        return _overlay_claim_wn_keys()
    if kind == "return":
        return _overlay_cn_keys()
    # all
    return _overlay_pimas_keys() | _overlay_claim_wn_keys() | _overlay_cn_keys()


def _overlay_adopted_vendor_keys(*, kind: str) -> set[tuple[str, str]]:
    """Creditor + bill keys already imported. Same BILLNO on another creditor stays visible."""
    if kind == "purchase":
        return _overlay_purchase_vendor_keys()
    if kind == "claim":
        return _overlay_claim_vendor_keys()
    if kind == "return":
        return _overlay_cn_vendor_keys()
    return (
        _overlay_purchase_vendor_keys()
        | _overlay_claim_vendor_keys()
        | _overlay_cn_vendor_keys()
    )


def _billtype_clause(kind: str, params: dict[str, Any]) -> str:
    """SQL fragment restricting PIMAS rows by overlay kind."""
    if kind == "purchase":
        params["bt"] = BILLTYPE_PURCHASE
        return "LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :bt"
    if kind == "claim":
        params["bt"] = BILLTYPE_CN_OR_CLAIM
        params["bk"] = BOOKNO_CLAIM
        return (
            "LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :bt "
            "AND ("
            "LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BOOKNO,'')))) = :bk "
            "OR UPPER(LTRIM(RTRIM(BILLNO))) LIKE 'KWCN%' "
            "OR UPPER(LTRIM(RTRIM(BILLNO))) LIKE 'KCWN%' "
            "OR UPPER(LTRIM(RTRIM(BILLNO))) LIKE '7KWCN%' "
            "OR UPPER(LTRIM(RTRIM(BILLNO))) LIKE '7KCWN%'"
            ")"
        )
    if kind == "return":
        params["bt"] = BILLTYPE_CN_OR_CLAIM
        params["bk"] = BOOKNO_RETURN
        return (
            "LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :bt "
            "AND ("
            "LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BOOKNO,'')))) = :bk "
            "OR UPPER(LTRIM(RTRIM(BILLNO))) LIKE 'KCCN%' "
            "OR UPPER(LTRIM(RTRIM(BILLNO))) LIKE '7KCCN%'"
            ")"
        )
    # all — purchase + claim + return (not DN BILLTYPE=3)
    params["bt1"] = BILLTYPE_PURCHASE
    params["bt2"] = BILLTYPE_CN_OR_CLAIM
    params["bk_claim"] = BOOKNO_CLAIM
    params["bk_return"] = BOOKNO_RETURN
    return (
        "("
        "LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :bt1 "
        "OR ("
        "LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :bt2 "
        "AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BOOKNO,'')))) "
        "IN (:bk_claim, :bk_return)"
        ") "
        "OR UPPER(LTRIM(RTRIM(BILLNO))) LIKE 'KWCN%' "
        "OR UPPER(LTRIM(RTRIM(BILLNO))) LIKE 'KCWN%' "
        "OR UPPER(LTRIM(RTRIM(BILLNO))) LIKE '7KWCN%' "
        "OR UPPER(LTRIM(RTRIM(BILLNO))) LIKE '7KCWN%' "
        "OR UPPER(LTRIM(RTRIM(BILLNO))) LIKE 'KCCN%' "
        "OR UPPER(LTRIM(RTRIM(BILLNO))) LIKE '7KCCN%'"
        ")"
    )


def _row_to_legacy_bill(row: dict[str, Any]) -> dict[str, Any]:
    billno = str(row.get("BILLNO") or "").strip()
    vendor_doc = resolve_legacy_vendor_billno(billno=billno, noteno=row.get("NOTENO"))
    kind = classify_legacy_kind(row) or "purchase"
    return {
        "kind": kind,
        "kind_label": _KIND_LABELS.get(kind, kind),
        "pimas_billno": billno,
        "vendor_acctno": str(row.get("ACCTNO") or "").strip(),
        "vendor_name": str(row.get("ACCTNAME") or "").strip() or None,
        "vendor_billno": vendor_doc,
        "vendor_bill_date": _iso_date(row.get("BILLDATE")),
        "receive_date": _iso_date(row.get("BILLDATE")),
        "beforetax": _num(row.get("BEFORETAX")),
        "tax": _num(row.get("TAX")),
        "net": _num(row.get("AFTERTAX")),
        "discount": _num(row.get("DISCOUNT")),
        "pay_method": "cash"
        if str(row.get("CASHED") or "").strip().upper() == "Y"
        or str(row.get("BOOKNO") or "").strip() == "2"
        else "credit",
        "vat_mode": "non_vat"
        if str(row.get("JOURMODE") or "").strip() == "2"
        else "inclusive",
        "po_docnos": [p for p in [str(row.get("PO") or "").strip()] if p],
        "source_pimas_billno": str(row.get("PO") or "").strip() or None,
        "paid": str(row.get("PAID") or "").strip().upper() == "Y",
        "receiver": str(row.get("RE") or row.get("SALE") or "").strip() or None,
        "bookno": str(row.get("BOOKNO") or "").strip() or None,
        "billtype": str(row.get("BILLTYPE") or "").strip() or None,
    }


def search_legacy_pimas(
    *,
    q: str = "",
    acctno: str = "",
    kind: str | None = None,
    page: int = 1,
    page_size: int = 30,
    limit: int | None = None,
) -> dict[str, Any]:
    """Paginated HQ PIMAS rows that have no hq_receive overlay yet.

    ``kind``: ``purchase`` (default when q is generic), ``claim``, ``return``,
    or ``all``. Claim/return-shaped queries auto-select the matching kind.
    Overlay keys are excluded in SQL so pages stay filled. ``limit`` is kept as
    a page_size alias for older callers.
    """
    needle = (q or "").strip()
    acct = (acctno or "").strip()
    resolved = resolve_search_kind(needle, kind)
    page = max(1, int(page or 1))
    size = max(1, min(int(page_size if limit is None else limit or 30), 50))
    offset = (page - 1) * size
    overlaid = _overlay_adopted_vendor_keys(kind=resolved)
    engine = writer_engine_for_branch("hq")
    params: dict[str, Any] = {"off": offset, "lim": size}
    clauses = [
        "LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'",
        _billtype_clause(resolved, params),
    ]
    if acct:
        clauses.append("LTRIM(RTRIM(ACCTNO)) = :acct")
        params["acct"] = acct
    if needle:
        clauses.append(
            "(LTRIM(RTRIM(BILLNO)) LIKE :q OR LTRIM(RTRIM(COALESCE(NOTENO,''))) LIKE :q "
            "OR LTRIM(RTRIM(ACCTNO)) LIKE :q OR LTRIM(RTRIM(COALESCE(ACCTNAME,''))) LIKE :q "
            "OR LTRIM(RTRIM(COALESCE(PO,''))) LIKE :q)"
        )
        params["q"] = f"%{needle}%"
    where = " AND ".join(clauses)
    # Same pattern as src/transfer/parts9.py: load overlay keys into a temp table
    # so OFFSET pages stay filled without OPENJSON (compat level 100).
    # Column must not be named billno — SQL Server resolves unqualified BILLNO to the
    # inner column (case-insensitive) and NOT EXISTS would match every outer row.
    if overlaid:
        # Exclude by creditor + current PARTS9 BILLNO. The same invoice number on
        # another creditor is a different bill. Only treat NOTENO as a vendor-invoice
        # key on legacy BN* rows — shared pay-note NOTENO must not hide siblings.
        where = (
            f"{where} AND NOT EXISTS ("
            f"SELECT 1 FROM {_OVERLAY_TMP} AS o "
            "WHERE o.ov_acctno = UPPER(LTRIM(RTRIM(COALESCE(ACCTNO,'')))) "
            "AND ("
            "o.ov_billno = UPPER(LTRIM(RTRIM(BILLNO))) "
            "OR ("
            "UPPER(LTRIM(RTRIM(BILLNO))) LIKE 'BN%' "
            "AND LTRIM(RTRIM(COALESCE(NOTENO,''))) <> '' "
            "AND o.ov_billno = UPPER(LTRIM(RTRIM(NOTENO)))"
            ")))"
        )
    cols = """
               LTRIM(RTRIM(BILLNO)) AS BILLNO,
               LTRIM(RTRIM(ACCTNO)) AS ACCTNO,
               LTRIM(RTRIM(COALESCE(ACCTNAME,''))) AS ACCTNAME,
               LTRIM(RTRIM(COALESCE(NOTENO,''))) AS NOTENO,
               LTRIM(RTRIM(COALESCE(BOOKNO,''))) AS BOOKNO,
               LTRIM(RTRIM(COALESCE(JOURMODE,''))) AS JOURMODE,
               LTRIM(RTRIM(COALESCE(CASHED,''))) AS CASHED,
               LTRIM(RTRIM(COALESCE(PAID,''))) AS PAID,
               LTRIM(RTRIM(COALESCE(BILLTYPE,''))) AS BILLTYPE,
               BILLDATE, BEFORETAX, TAX, AFTERTAX, DISCOUNT,
               LTRIM(RTRIM(COALESCE(PO,''))) AS PO,
               LTRIM(RTRIM(COALESCE(RE,''))) AS RE,
               LTRIM(RTRIM(COALESCE(SALE,''))) AS SALE
    """
    count_sql = text(f"SELECT COUNT(*) AS n FROM dbo.PIMAS WITH (NOLOCK) WHERE {where}")
    page_sql = text(
        f"""
        SELECT {cols}
        FROM dbo.PIMAS WITH (NOLOCK)
        WHERE {where}
        ORDER BY BILLDATE DESC, BILLNO DESC
        OFFSET :off ROWS FETCH NEXT :lim ROWS ONLY
        """
    )
    drop_tmp = text(
        f"IF OBJECT_ID('tempdb..{_OVERLAY_TMP}') IS NOT NULL DROP TABLE {_OVERLAY_TMP}"
    )

    def _page(conn) -> tuple[int, list]:
        total_n = int(conn.execute(count_sql, params).scalar() or 0)
        page_rows = conn.execute(page_sql, params).mappings().all()
        return total_n, page_rows

    if overlaid:
        with engine.begin() as conn:
            conn.execute(drop_tmp)
            conn.execute(
                text(
                    f"CREATE TABLE {_OVERLAY_TMP} ("
                    "ov_acctno nvarchar(20) NOT NULL, "
                    "ov_billno nvarchar(40) NOT NULL, "
                    "PRIMARY KEY (ov_acctno, ov_billno))"
                )
            )
            raw_conn = conn.connection.driver_connection
            cursor = raw_conn.cursor()
            try:
                cursor.fast_executemany = True
                cursor.executemany(
                    f"INSERT INTO {_OVERLAY_TMP} (ov_acctno, ov_billno) VALUES (?, ?)",
                    [(acct, bn) for acct, bn in sorted(overlaid)],
                )
            finally:
                cursor.close()
            total, rows = _page(conn)
            conn.execute(drop_tmp)
    else:
        with engine.connect() as conn:
            total, rows = _page(conn)
    bills = [_row_to_legacy_bill(dict(row)) for row in rows if str(row.get("BILLNO") or "").strip()]
    return {
        "bills": bills,
        "total": total,
        "page": page,
        "page_size": size,
        "kind": resolved,
    }


def _fetch_pimas_header(conn, billno: str, acctno: str = "") -> dict[str, Any]:
    """Load one PARTS9 header. BILLNO alone is not unique across creditors."""
    bn = str(billno or "").strip()
    acct = str(acctno or "").strip()
    params: dict[str, Any] = {"bn": bn}
    acct_sql = ""
    if acct:
        acct_sql = " AND LTRIM(RTRIM(ACCTNO)) = :acct"
        params["acct"] = acct
    rows = conn.execute(
        text(
            f"""
            SELECT
                   LTRIM(RTRIM(CONVERT(nvarchar(40), ID))) AS ID,
                   LTRIM(RTRIM(BILLNO)) AS BILLNO,
                   LTRIM(RTRIM(ACCTNO)) AS ACCTNO,
                   LTRIM(RTRIM(COALESCE(ACCTNAME,''))) AS ACCTNAME,
                   LTRIM(RTRIM(COALESCE(NOTENO,''))) AS NOTENO,
                   LTRIM(RTRIM(COALESCE(BOOKNO,''))) AS BOOKNO,
                   LTRIM(RTRIM(COALESCE(JOURMODE,''))) AS JOURMODE,
                   LTRIM(RTRIM(COALESCE(CASHED,''))) AS CASHED,
                   LTRIM(RTRIM(COALESCE(CANCELED,''))) AS CANCELED,
                   LTRIM(RTRIM(COALESCE(BILLTYPE,''))) AS BILLTYPE,
                   BILLDATE, BEFORETAX, TAX, AFTERTAX, DISCOUNT, VAT,
                   LTRIM(RTRIM(COALESCE(PO,''))) AS PO,
                   LTRIM(RTRIM(COALESCE(RE,''))) AS RE,
                   LTRIM(RTRIM(COALESCE(SALE,''))) AS SALE,
                   LTRIM(RTRIM(COALESCE(ADDR1,''))) AS ADDR1,
                   LTRIM(RTRIM(COALESCE(ADDR2,''))) AS ADDR2,
                   LTRIM(RTRIM(COALESCE(REMARKS,''))) AS REMARKS
            FROM dbo.PIMAS WITH (NOLOCK)
            WHERE LTRIM(RTRIM(BILLNO)) = :bn
            {acct_sql}
            """
        ),
        params,
    ).mappings().all()
    live = [dict(r) for r in rows if str(r.get("CANCELED") or "").strip().upper() != "Y"]
    if not rows:
        label = f"{acct} {bn}".strip()
        raise HqReceiveError("pimas_missing", f"ไม่พบบิล {label} ในระบบเก่า")
    if not live:
        raise HqReceiveError("pimas_canceled", f"บิล {bn} ถูกยกเลิกในระบบเก่าแล้ว")
    if len(live) > 1:
        vendors = ", ".join(
            sorted({str(r.get("ACCTNO") or "").strip() or "?" for r in live})
        )
        raise HqReceiveError(
            "ambiguous_billno",
            f"เลขบิล {bn} มีหลายเจ้าหนี้ในระบบเก่า ({vendors}) — ระบุเจ้าหนี้ก่อนนำเข้า",
            extra={"pimas_billno": bn, "vendors": vendors},
        )
    return live[0]


def _find_overlay_by_kcw(kcw_billno: str) -> dict[str, Any] | None:
    """Non-canceled overlay that already owns this KCW id (if any)."""
    want = (kcw_billno or "").strip().upper()
    if not want:
        return None
    for row in db_v2._MEMORY.values():  # noqa: SLF001
        if str(row.get("kcw_billno") or "").strip().upper() == want:
            if str(row.get("status") or "") != "canceled":
                return dict(row)
    if db._use_memory():  # noqa: SLF001
        return None
    try:
        client = db.get_hq_receive_supabase_client()
        rows = db._rows(  # noqa: SLF001
            db._table(client, "receipts")  # noqa: SLF001
            .select("receipt_id,short_id,status,pimas_billno,kcw_billno")
            .eq("kcw_billno", kcw_billno.strip())
            .limit(5)
            .execute()
        )
        for r in rows:
            if str(r.get("status") or "") != "canceled":
                return r
        # Legacy BN vs remapped KBN: try the other prefix with same digits.
        alt = None
        if want.startswith("KBN") and len(want) == 12:
            alt = "BN" + want[3:]
        elif want.startswith("BN") and len(want) == 11:
            alt = "KBN" + want[2:]
        if alt:
            rows = db._rows(  # noqa: SLF001
                db._table(client, "receipts")  # noqa: SLF001
                .select("receipt_id,short_id,status,pimas_billno,kcw_billno")
                .eq("kcw_billno", alt)
                .limit(5)
                .execute()
            )
            for r in rows:
                if str(r.get("status") or "") != "canceled":
                    return r
    except Exception:
        pass
    return None


def _stamp_pimas_remarks(
    conn,
    *,
    billno: str,
    acctno: str,
    kcw_billno: str,
    receive_date: object,
    current_remarks: object = "",
) -> None:
    # Adopt keeps the tax id the bill was posted with; it never adds today's.
    remarks = format_pimas_remarks(kcw_billno, receive_date, current=current_remarks)
    acct = str(acctno or "").strip()
    if not acct:
        raise HqReceiveError(
            "pimas_remarks_failed",
            f"อัปเดต REMARKS ของบิล {billno} ในระบบเก่าไม่สำเร็จ",
        )
    updated = conn.execute(
        text(
            """
            UPDATE dbo.PIMAS
            SET REMARKS = :remarks
            WHERE LTRIM(RTRIM(BILLNO)) = :bn
              AND LTRIM(RTRIM(ACCTNO)) = :acct
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :bt
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'
            """
        ),
        {"remarks": remarks, "bn": billno, "acct": acct, "bt": BILLTYPE_PURCHASE},
    )
    if updated.rowcount != 1:
        raise HqReceiveError(
            "pimas_remarks_failed",
            f"อัปเดต REMARKS ของบิล {billno} ในระบบเก่าไม่สำเร็จ",
        )


def _pidet_acct_params(acctno: str) -> tuple[str, dict[str, Any]]:
    """PIDET may store the VAT-pair account, or a blank account on older rows."""
    members = _vendor_pool(acctno)
    params: dict[str, Any] = {}
    if not members:
        return "1 = 1", params
    clauses = []
    for i, member in enumerate(members):
        key = f"pa{i}"
        clauses.append(f"LTRIM(RTRIM(COALESCE(ACCTNO,''))) = :{key}")
        params[key] = member
    # Blank PIDET.ACCTNO is safe when the bill date pins the line to this header.
    clauses.append("LTRIM(RTRIM(COALESCE(ACCTNO,''))) = ''")
    return "(" + " OR ".join(clauses) + ")", params


def _fetch_pidet_rows(
    conn, billno: str, acctno: str = "", billdate: Any = None
) -> tuple[list[dict[str, Any]], str | None]:
    """Return product PIDET rows + optional reason text from remark lines.

    Lines are keyed by creditor (and VAT-pair account) plus bill date. BILLNO
    alone mixes another creditor's items when invoice numbers collide.
    """
    acct_sql, acct_params = _pidet_acct_params(acctno)
    params: dict[str, Any] = {"bn": billno, **acct_params}
    date_sql = ""
    iso = _iso_date(billdate)
    if iso:
        date_sql = " AND CONVERT(date, BILLDATE) = :bd"
        params["bd"] = iso
    rows = conn.execute(
        text(
            f"""
            SELECT CONVERT(int, LINE) AS LINE,
                   LTRIM(RTRIM(BCODE)) AS BCODE,
                   LTRIM(RTRIM(COALESCE(DETAIL,''))) AS DETAIL,
                   CONVERT(float, COALESCE(QTY,0)) AS QTY,
                   LTRIM(RTRIM(COALESCE(UI,''))) AS UI,
                   CONVERT(float, COALESCE(MTP,1)) AS MTP,
                   CONVERT(float, COALESCE(PRICE,0)) AS PRICE,
                   CONVERT(float, COALESCE(AMOUNT,0)) AS AMOUNT,
                   LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) AS CANCELED
            FROM dbo.PIDET WITH (NOLOCK)
            WHERE LTRIM(RTRIM(BILLNO)) = :bn
              AND {acct_sql}
              {date_sql}
            ORDER BY LINE
            """
        ),
        params,
    ).mappings().all()
    lines: list[dict[str, Any]] = []
    reason: str | None = None
    for row in rows:
        if str(row.get("CANCELED") or "").strip().upper() == "Y":
            continue
        bcode = str(row.get("BCODE") or "").strip()
        detail = str(row.get("DETAIL") or "").strip()
        if not bcode:
            if detail and not reason:
                reason = detail
            continue
        qty = _num(row.get("QTY"))
        price = _num(row.get("PRICE"))
        amount = _num(row.get("AMOUNT"))
        mtp = _num(row.get("MTP")) or 1.0
        line_no = int(row.get("LINE") or 0) or ((len(lines) + 1) * 10)
        ln: dict[str, Any] = {
            "line_no": line_no,
            "bcode": bcode,
            "descr": detail or None,
            "qty": qty,
            "ui": str(row.get("UI") or "").strip() or None,
            "cost": price,
            "amount": amount,
            "unit_cost": price,
        }
        if mtp > 1:
            ln["mtp"] = mtp
        lines.append(ln)
    return lines, reason


def _fetch_pidet_lines(
    conn, billno: str, acctno: str = "", billdate: Any = None
) -> list[dict[str, Any]]:
    """Purchase PIDET → overlay receipt lines (positive qty / amount)."""
    raw, _reason = _fetch_pidet_rows(conn, billno, acctno, billdate)
    lines: list[dict[str, Any]] = []
    for row in raw:
        qty = abs(_num(row.get("qty")))
        price = _num(row.get("cost"))
        amount = abs(_num(row.get("amount")))
        mtp = _num(row.get("mtp")) or 1.0
        ln: dict[str, Any] = {
            "line_no": int(row.get("line_no") or 0),
            "bcode": row.get("bcode"),
            "descr": row.get("descr"),
            "qty": qty,
            "bill_qty": qty,
            "received_qty": qty,
            "free_qty": 0.0,
            "ui": row.get("ui"),
            "cost": price,
            "discount": 0.0,
            "amount": amount,
            "status": "ok",
            "unit_cost_4dp": price,
            "line_base_2dp": amount,
        }
        if mtp > 1:
            ln["mtp"] = mtp
        lines.append(ln)
    if not lines:
        raise HqReceiveError("empty_lines", f"บิล {billno} ไม่มีรายการสินค้าในระบบเก่า")
    return lines


def _raise_already_adopted(existing: dict[str, Any], *, billno: str) -> None:
    """Refuse re-import; include ids so the UI can open the existing receipt."""
    status = str(existing.get("status") or "")
    label = db.history_display_status(existing)
    sid = existing.get("short_id") or existing.get("receipt_id") or ""
    raise HqReceiveError(
        "already_adopted",
        f"บิล {billno} มีในระบบรับเข้าแล้ว ({sid}) · สถานะ {label}",
        extra={
            "receipt_id": existing.get("receipt_id"),
            "short_id": existing.get("short_id"),
            "status": status,
            "status_label": label,
            "kcw_billno": existing.get("kcw_billno"),
            "pimas_billno": existing.get("pimas_billno"),
            "vendor_billno": existing.get("vendor_billno"),
            "vendor_acctno": existing.get("vendor_acctno"),
        },
    )


def _overlay_row_matches(
    row: dict[str, Any], *, billno: str, acctno: str = "", fields: tuple[str, ...]
) -> bool:
    want = _bill_key(billno)
    if not want or str(row.get("status") or "") == "canceled":
        return False
    if not any(_bill_key(row.get(field)) == want for field in fields):
        return False
    if acctno and not _same_vendor(row.get("vendor_acctno"), acctno):
        return False
    return True


def _find_overlay_by_pimas(billno: str, acctno: str = "") -> dict[str, Any] | None:
    bn = (billno or "").strip()
    if not bn:
        return None
    want = bn.upper()
    acct = str(acctno or "").strip()
    matched: list[dict[str, Any]] = []
    for store in (db_v2._MEMORY, db._MEMORY):  # noqa: SLF001
        for row in store.values():
            if _overlay_row_matches(
                row, billno=want, acctno=acct, fields=("pimas_billno",)
            ):
                matched.append(dict(row))
    if matched:
        if not acct and len({_acct_key(r.get("vendor_acctno")) for r in matched}) > 1:
            return None
        return matched[0]
    if db._use_memory():  # noqa: SLF001
        return None
    try:
        client = db.get_hq_receive_supabase_client()
        rows = db._rows(  # noqa: SLF001
            db._table(client, "receipts")  # noqa: SLF001
            .select(_OVERLAY_PIMAS_SELECT)
            .eq("pimas_billno", bn)
            .limit(20)
            .execute()
        )
        hits = [
            r
            for r in rows
            if _overlay_row_matches(r, billno=want, acctno=acct, fields=("pimas_billno",))
        ]
        if hits:
            if not acct and len({_acct_key(r.get("vendor_acctno")) for r in hits}) > 1:
                return None
            return hits[0]
        # Case-insensitive fallback when PARTS9 / overlay casing differs.
        rows = db._rows(  # noqa: SLF001
            db._table(client, "receipts")  # noqa: SLF001
            .select(_OVERLAY_PIMAS_SELECT)
            .ilike("pimas_billno", want)
            .limit(20)
            .execute()
        )
        hits = [
            r
            for r in rows
            if _overlay_row_matches(r, billno=want, acctno=acct, fields=("pimas_billno",))
        ]
        if not hits:
            return None
        # Without a creditor, a shared BILLNO must not pick the other vendor's receipt.
        if not acct and len({_acct_key(r.get("vendor_acctno")) for r in hits}) > 1:
            return None
        return hits[0]
    except Exception:
        logger.exception(
            "hq_receive overlay lookup by pimas_billno=%r acct=%r failed "
            "(claim/return adopt will report source_not_adopted)",
            bn,
            acct,
        )
    return None


def _find_duplicate_vendor_bill_for_group(acctno: str, vendor_billno: str) -> dict[str, Any] | None:
    """Same creditor or VAT-pair account already holds this vendor invoice."""
    doc = str(vendor_billno or "").strip()
    if not doc:
        return None
    for member in _vendor_pool(acctno) or [_acct_key(acctno)]:
        if not member:
            continue
        hit = db_v2.find_duplicate_vendor_bill(member, doc)
        if hit:
            return hit
    return None


def _child_doc_matches(row: dict[str, Any], billno: str, acctno: str, field: str) -> bool:
    if str(row.get("status") or "") == "canceled":
        return False
    if _bill_key(row.get(field)) != _bill_key(billno):
        return False
    return _same_vendor(row.get("vendor_acctno"), acctno)


def _find_adopted_claim(billno: str, acctno: str) -> dict[str, Any] | None:
    want = str(billno or "").strip()
    if not want:
        return None
    for row in db._MEMORY_CLAIMS.values():  # noqa: SLF001
        if _child_doc_matches(row, want, acctno, "wn_billno"):
            return dict(row)
    found = db.find_claim_by_wn_billno(want)
    if found and _same_vendor(found.get("vendor_acctno"), acctno):
        return found
    if db._use_memory():  # noqa: SLF001
        return None
    try:
        client = db.get_hq_receive_supabase_client()
        rows = db._rows(  # noqa: SLF001
            db._table(client, "claims")  # noqa: SLF001
            .select("*")
            .eq("wn_billno", want)
            .limit(20)
            .execute()
        )
        for row in rows:
            if _child_doc_matches(row, want, acctno, "wn_billno"):
                return row
    except Exception:
        pass
    return None


def _find_adopted_credit_note(billno: str, acctno: str) -> dict[str, Any] | None:
    want = str(billno or "").strip()
    if not want:
        return None
    for row in db._MEMORY_CREDIT_NOTES.values():  # noqa: SLF001
        if _child_doc_matches(row, want, acctno, "cn_billno"):
            return dict(row)
    found = db.find_credit_note_by_cn_billno(want)
    if found and _same_vendor(found.get("vendor_acctno"), acctno):
        return found
    if db._use_memory():  # noqa: SLF001
        return None
    try:
        client = db.get_hq_receive_supabase_client()
        rows = db._rows(  # noqa: SLF001
            db._table(client, "credit_notes")  # noqa: SLF001
            .select("*")
            .eq("cn_billno", want)
            .limit(20)
            .execute()
        )
        for row in rows:
            if _child_doc_matches(row, want, acctno, "cn_billno"):
                return row
    except Exception:
        pass
    return None


def _find_overlay_purchase(header: dict[str, Any]) -> dict[str, Any] | None:
    """Find an already-imported purchase by creditor + PARTS9 BILLNO or vendor invoice."""
    billno = str(header.get("BILLNO") or "").strip()
    acct = str(header.get("ACCTNO") or "").strip()
    existing = _find_overlay_by_pimas(billno, acct)
    if existing:
        return existing
    vendor_billno = resolve_legacy_vendor_billno(
        billno=billno, noteno=header.get("NOTENO")
    )
    if not acct or not vendor_billno:
        return None
    # Same vendor doc already confirmed/confirming/editing — do not re-insert.
    # VAT-pair accounts (KCY/7KCY) are the same creditor for this check.
    return _find_duplicate_vendor_bill_for_group(acct, vendor_billno)


def _require_source_receipt(
    source_billno: str, *, child_billno: str, acctno: str = ""
) -> dict[str, Any]:
    source = str(source_billno or "").strip()
    if not source:
        raise HqReceiveError(
            "missing_source",
            f"บิล {child_billno} ไม่มีเลขบิลซื้ออ้างอิง (PIMAS.PO) — นำเข้าไม่ได้",
        )
    receipt = _find_overlay_by_pimas(source, acctno)
    if not receipt:
        # Full receipt (with lines) may only live in db.get_receipt path.
        raise HqReceiveError(
            "source_not_adopted",
            f"ยังไม่มีบิลซื้อ {source} ในระบบรับเข้า — นำเข้าบิลซื้อก่อน แล้วค่อยดึง {child_billno}",
        )
    rid = str(receipt.get("receipt_id") or "").strip()
    if rid:
        try:
            return db.get_receipt(rid)
        except HqReceiveError:
            pass
    return receipt


def _align_lines_to_receipt(
    receipt: dict[str, Any],
    product_lines: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Prefer matching overlay receipt line_no by bcode for claim/return tracking."""
    receipt_lines = list(receipt.get("lines") or [])
    used: set[int] = set()
    out: list[dict[str, Any]] = []
    for pl in product_lines:
        bcode = str(pl.get("bcode") or "").strip()
        line_no = None
        for rl in receipt_lines:
            try:
                rln = int(rl.get("line_no") or 0)
            except (TypeError, ValueError):
                rln = 0
            if rln <= 0 or rln in used:
                continue
            if str(rl.get("bcode") or "").strip() == bcode:
                line_no = rln
                used.add(rln)
                break
        if line_no is None:
            try:
                line_no = int(pl.get("line_no") or 0)
            except (TypeError, ValueError):
                line_no = 0
            if line_no <= 0:
                line_no = (len(out) + 1) * 10
        qty = abs(_num(pl.get("qty")))
        cost = abs(_num(pl.get("unit_cost") if pl.get("unit_cost") is not None else pl.get("cost")))
        amount = abs(_num(pl.get("amount"))) or round(qty * cost, 2)
        ln: dict[str, Any] = {
            "line_no": line_no,
            "bcode": bcode,
            "descr": pl.get("descr"),
            "ui": pl.get("ui"),
            "qty": qty,
            "qty_claimed": qty,
            "qty_received": 0.0,
            "cost": cost,
            "unit_cost": cost,
            "discount": 0.0,
            "amount": amount,
        }
        if pl.get("mtp") is not None and _num(pl.get("mtp")) > 1:
            ln["mtp"] = _num(pl.get("mtp"))
        out.append(ln)
    return out


def _header_is_vat(header: dict[str, Any]) -> bool:
    bn = str(header.get("BILLNO") or "").strip().upper()
    if bn.startswith("7"):
        return True
    if str(header.get("JOURMODE") or "").strip() == "1":
        return True
    if _num(header.get("VAT")) > 0 or _num(header.get("TAX")) != 0:
        return True
    return False


def _adopt_purchase(header: dict[str, Any], *, actor: str) -> dict[str, Any]:
    billno = str(header.get("BILLNO") or "").strip()
    if str(header.get("BILLTYPE") or "").strip() != BILLTYPE_PURCHASE:
        raise HqReceiveError("not_purchase", f"บิล {billno} ไม่ใช่บิลซื้อ (BILLTYPE≠1)")
    existing = _find_overlay_purchase(header)
    if existing:
        _raise_already_adopted(existing, billno=billno)

    engine = writer_engine_for_branch("hq")
    with engine.connect() as conn:
        lines = _fetch_pidet_lines(
            conn,
            billno,
            str(header.get("ACCTNO") or "").strip(),
            header.get("BILLDATE"),
        )

    when = datetime.now()
    stamped = parse_kbn_from_remarks(header.get("REMARKS"))
    reused_kcw = False
    if stamped and _find_overlay_by_kcw(stamped) is None:
        kcw_billno = stamped
        reused_kcw = True
    else:
        prefix = bn_prefix(when)
        seq = int(db_v2.max_kcw_bn_seq(prefix) or 0)
        kcw_billno = format_bn(seq + 1, when)

    jourmode = str(header.get("JOURMODE") or "").strip()
    vat_mode = "non_vat" if jourmode == "2" else "inclusive"
    doc_type = "non_vat" if vat_mode == "non_vat" else "tax_invoice"
    cashed = str(header.get("CASHED") or "").strip().upper() == "Y"
    bookno = str(header.get("BOOKNO") or "").strip()
    pay_method = "cash" if cashed or bookno == "2" else "credit"
    vendor_billno = (
        resolve_legacy_vendor_billno(billno=billno, noteno=header.get("NOTENO"))
        or billno
    )
    # Belt-and-suspenders: unique index is (vendor_acctno, vendor_billno).
    # Identity is the real supplier invoice — not a shared pay-note NOTENO.
    dup = _find_duplicate_vendor_bill_for_group(
        str(header.get("ACCTNO") or "").strip(), vendor_billno
    )
    if dup:
        _raise_already_adopted(dup, billno=billno)
    bill_date = _iso_date(header.get("BILLDATE"))
    po = str(header.get("PO") or "").strip()
    beforetax = _num(header.get("BEFORETAX"))
    tax = _num(header.get("TAX"))
    aftertax = _num(header.get("AFTERTAX"))
    discount = _num(header.get("DISCOUNT"))

    payload = {
        "status": "confirmed",
        "vendor_acctno": str(header.get("ACCTNO") or "").strip(),
        "vendor_name": str(header.get("ACCTNAME") or "").strip() or None,
        "vendor_billno": vendor_billno,
        "vendor_bill_date": bill_date,
        "receive_date": bill_date,
        "pay_method": pay_method,
        "receiver": str(header.get("RE") or header.get("SALE") or actor or "").strip(),
        "po_docnos": [po] if po else [],
        "kcw_billno": kcw_billno,
        "pimas_billno": billno,
        "subtotal": beforetax + discount,
        "discount": discount,
        "vat": tax,
        "net": aftertax,
        "bill_net": aftertax,
        "lines": lines,
        "notes": f"adopted from PARTS9 {billno}",
        "doc_type": doc_type,
        "doc_no": vendor_billno,
        "doc_date": bill_date,
        "vat_mode": vat_mode,
        "calc_mode": "forward",
        "header_discount_type": "baht",
        "header_discount_value": discount,
        "created_by": actor,
        "updated_by": actor,
        "confirmed_at": datetime.utcnow().replace(tzinfo=None).isoformat() + "Z",
    }
    try:
        receipt = db.create_receipt(payload)
    except HqReceiveError as exc:
        # Unique (vendor_acctno, vendor_billno) race / missed pre-check → friendly adopt error.
        if exc.code in {"supabase_write_failed", "duplicate_vendor_bill"}:
            raced = _find_duplicate_vendor_bill_for_group(
                str(header.get("ACCTNO") or "").strip(), vendor_billno
            ) or _find_overlay_by_pimas(billno, str(header.get("ACCTNO") or "").strip())
            if raced:
                _raise_already_adopted(raced, billno=billno)
        raise
    with engine.begin() as conn:
        _stamp_pimas_remarks(
            conn,
            billno=billno,
            acctno=str(header.get("ACCTNO") or "").strip(),
            kcw_billno=kcw_billno,
            receive_date=bill_date or when,
            current_remarks=header.get("REMARKS"),
        )
    tax_identity = None
    if vat_mode != "non_vat":
        tax_identity = vendor_tax.snapshot_from_pimas(header)
        if tax_identity["tax_id"]:
            try:
                with engine.connect() as conn:
                    current = vendor_tax.load_tax_identity(conn, payload["vendor_acctno"])
            except Exception:  # noqa: BLE001 - the bill is already adopted
                current = {"issues": ["registry_unavailable"]}
            tax_identity = vendor_tax.compare_snapshot(tax_identity, current)
    return {
        "tax_identity": tax_identity,
        "warnings": vendor_tax.tax_warnings(tax_identity),
        "kind": "purchase",
        "receipt": receipt,
        "adopted": True,
        "pimas_billno": billno,
        "kcw_billno": kcw_billno,
        "reused_kcw_from_remarks": reused_kcw,
    }


def _adopt_claim(header: dict[str, Any], *, actor: str) -> dict[str, Any]:
    """Import PARTS9 claim (KCWN/KWCN) into overlay only — no stock/AP rewrite."""
    billno = str(header.get("BILLNO") or "").strip()
    acct = str(header.get("ACCTNO") or "").strip()
    existing = _find_adopted_claim(billno, acct)
    if existing:
        raise HqReceiveError(
            "already_adopted",
            f"บิลเคลม {billno} มีในระบบแล้ว ({existing.get('claim_id')})",
        )
    source = str(header.get("PO") or "").strip()
    receipt = _require_source_receipt(source, child_billno=billno, acctno=acct)
    if str(receipt.get("status") or "") not in {"confirmed", "editing"}:
        raise HqReceiveError(
            "source_not_confirmed",
            f"บิลซื้ออ้างอิง {source} ยังไม่ยืนยันรับเข้า — นำเข้าเคลมไม่ได้",
        )

    engine = writer_engine_for_branch("hq")
    with engine.connect() as conn:
        raw_lines, remark_reason = _fetch_pidet_rows(
            conn, billno, acct, header.get("BILLDATE")
        )
    if not raw_lines:
        raise HqReceiveError("empty_lines", f"บิลเคลม {billno} ไม่มีรายการสินค้าในระบบเก่า")
    lines = _align_lines_to_receipt(receipt, raw_lines)
    is_vat = _header_is_vat(header)
    reason = (remark_reason or "").strip() or f"นำเข้าจาก PARTS9 {billno}"
    claim = db.save_claim(
        {
            "receipt_id": receipt.get("receipt_id"),
            "source_pimas_billno": source,
            "wn_billno": billno,
            "vendor_acctno": str(header.get("ACCTNO") or "").strip()
            or receipt.get("vendor_acctno"),
            "vendor_name": str(header.get("ACCTNAME") or "").strip()
            or receipt.get("vendor_name"),
            "is_vat": is_vat,
            "status": "open",
            "reason": reason[:200],
            "lines": lines,
            "created_by": actor,
            "updated_by": actor,
        }
    )
    return {
        "kind": "claim",
        "claim": claim,
        "receipt_id": receipt.get("receipt_id"),
        "adopted": True,
        "pimas_billno": billno,
        "wn_billno": billno,
        "source_pimas_billno": source,
        "stock_touched": False,
        "ap_touched": False,
    }


def _adopt_return(header: dict[str, Any], *, actor: str) -> dict[str, Any]:
    """Import PARTS9 goods-return CN into overlay only — no stock/AP rewrite."""
    billno = str(header.get("BILLNO") or "").strip()
    internal = (
        normalize_return_claim_docno(billno)
        or parse_internal_docno_from_remarks(header.get("REMARKS"))
        or billno
    )
    acct = str(header.get("ACCTNO") or "").strip()
    existing = _find_adopted_credit_note(internal, acct)
    if existing is None and internal != billno:
        existing = _find_adopted_credit_note(billno, acct)
    if existing:
        raise HqReceiveError(
            "already_adopted",
            f"บิลคืน {existing.get('cn_billno')} มีในระบบแล้ว ({existing.get('credit_note_id')})",
        )

    source = str(header.get("PO") or "").strip()
    receipt = _require_source_receipt(source, child_billno=billno, acctno=acct)
    if str(receipt.get("status") or "") not in {"confirmed", "editing"}:
        raise HqReceiveError(
            "source_not_confirmed",
            f"บิลซื้ออ้างอิง {source} ยังไม่ยืนยันรับเข้า — นำเข้าบิลคืนไม่ได้",
        )

    engine = writer_engine_for_branch("hq")
    with engine.connect() as conn:
        raw_lines, remark_reason = _fetch_pidet_rows(
            conn, billno, acct, header.get("BILLDATE")
        )
    if not raw_lines:
        raise HqReceiveError("empty_lines", f"บิลคืน {billno} ไม่มีรายการสินค้าในระบบเก่า")
    lines = _align_lines_to_receipt(receipt, raw_lines)
    # Overlay CN lines keep positive qty/amount; header keeps PARTS9 signed totals.
    for ln in lines:
        ln["qty"] = abs(_num(ln.get("qty")))
        ln["amount"] = abs(_num(ln.get("amount")))

    is_vat = _header_is_vat(header)
    still_internal = bool(normalize_return_claim_docno(billno))
    if still_internal:
        cn_billno = billno
        vendor_cn_no = None
        vendor_cn_date = None
        status = "awaiting_vendor_doc" if is_vat else "completed"
    else:
        cn_billno = internal
        vendor_cn_no = billno
        vendor_cn_date = _iso_date(header.get("BILLDATE"))
        status = "completed"

    reason = (remark_reason or "").strip() or f"นำเข้าจาก PARTS9 {billno}"
    beforetax = _num(header.get("BEFORETAX"))
    tax = _num(header.get("TAX"))
    aftertax = _num(header.get("AFTERTAX"))
    # PARTS9 stores CN totals as negative; keep that shape for overlay.
    if beforetax > 0:
        beforetax = -beforetax
    if tax > 0:
        tax = -tax
    if aftertax > 0:
        aftertax = -aftertax

    credit_note = db.save_credit_note(
        {
            "receipt_id": receipt.get("receipt_id"),
            "source_pimas_billno": source,
            "cn_billno": cn_billno,
            "vendor_acctno": str(header.get("ACCTNO") or "").strip()
            or receipt.get("vendor_acctno"),
            "vendor_name": str(header.get("ACCTNAME") or "").strip()
            or receipt.get("vendor_name"),
            "is_vat": is_vat,
            "status": status,
            "vendor_cn_no": vendor_cn_no,
            "vendor_cn_date": vendor_cn_date,
            "beforetax": beforetax,
            "tax": tax,
            "aftertax": aftertax,
            "lines": lines,
            "kind": "return",
            "reason": reason[:200],
            "created_by": actor,
            "updated_by": actor,
        }
    )
    return {
        "kind": "return",
        "credit_note": credit_note,
        "receipt_id": receipt.get("receipt_id"),
        "adopted": True,
        "pimas_billno": billno,
        "cn_billno": cn_billno,
        "source_pimas_billno": source,
        "stock_touched": False,
        "ap_touched": False,
    }


def adopt_legacy_pimas(
    pimas_billno: str, *, actor: str, vendor_acctno: str = ""
) -> dict[str, Any]:
    """Import one PARTS9 purchase / claim / return bill into hq_receive overlay.

    Purchase → confirmed receipt (stamps KBN into REMARKS).
    Claim / return → overlay claim or credit_note only (keeps PARTS9 bill nos;
    does **not** re-cut stock or recreate AP/tax).
    ``vendor_acctno`` selects the creditor when PARTS9 reuses the same BILLNO.
    """
    billno = str(pimas_billno or "").strip()
    if not billno:
        raise HqReceiveError("missing_billno", "ระบุเลขที่บิลในระบบเก่า")

    engine = writer_engine_for_branch("hq")
    with engine.connect() as conn:
        header = _fetch_pimas_header(conn, billno, vendor_acctno)

    kind = classify_legacy_kind(header)
    if kind == "purchase":
        return _adopt_purchase(header, actor=actor)
    if kind == "claim":
        return _adopt_claim(header, actor=actor)
    if kind == "return":
        return _adopt_return(header, actor=actor)
    raise HqReceiveError(
        "unsupported_bill",
        f"บิล {billno} ไม่ใช่บิลซื้อ / เคลม / คืนสินค้าที่รองรับนำเข้า",
    )
