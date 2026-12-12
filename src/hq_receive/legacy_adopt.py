"""Adopt legacy Kacc9 PARTS9 purchase bills into hq_receive overlay."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import text

from src.hq_receive import db, db_v2
from src.hq_receive.docno import bn_prefix, format_bn
from src.hq_receive.guards import HqReceiveError
from src.hq_receive.legacy_text import (
    clean_vendor_billno,
    format_pimas_remarks,
    parse_kbn_from_remarks,
)
from src.transfer.writers._engine import writer_engine_for_branch

BILLTYPE_PURCHASE = "1"
# PARTS9 runs at compatibility level 100 — OPENJSON is not available there.
_OVERLAY_TMP = "#kcw_hq_recv_overlay"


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


def _overlay_pimas_keys() -> set[str]:
    """PARTS9 BILLNOs already present on overlay receipts (any live status)."""
    keys: set[str] = set()
    for row in db_v2._MEMORY.values():  # noqa: SLF001 - shared memory map
        bn = str(row.get("pimas_billno") or "").strip()
        if bn and str(row.get("status") or "") not in {"canceled"}:
            keys.add(bn.upper())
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
                .select("pimas_billno,status")
                .not_.is_("pimas_billno", "null")
                .range(start, start + page - 1)
                .execute()
            )
            if not rows:
                break
            for r in rows:
                bn = str(r.get("pimas_billno") or "").strip()
                if bn and str(r.get("status") or "") != "canceled":
                    keys.add(bn.upper())
            if len(rows) < page:
                break
            start += page
    except Exception:
        pass
    return keys


def _row_to_legacy_bill(row: dict[str, Any]) -> dict[str, Any]:
    billno = str(row.get("BILLNO") or "").strip()
    vendor_doc = clean_vendor_billno(row.get("NOTENO")) or billno
    return {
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
        "paid": str(row.get("PAID") or "").strip().upper() == "Y",
        "receiver": str(row.get("RE") or row.get("SALE") or "").strip() or None,
    }


def search_legacy_pimas(
    *,
    q: str = "",
    acctno: str = "",
    page: int = 1,
    page_size: int = 30,
    limit: int | None = None,
) -> dict[str, Any]:
    """Paginated HQ purchase PIMAS rows that have no hq_receive overlay yet.

    Searches the full PARTS9 purchase book (not a recent TOP window). Overlay keys
    are excluded in SQL so pages stay filled and totals stay accurate. ``limit`` is
    kept as a page_size alias for older callers.
    """
    needle = (q or "").strip()
    acct = (acctno or "").strip()
    page = max(1, int(page or 1))
    size = max(1, min(int(page_size if limit is None else limit or 30), 50))
    offset = (page - 1) * size
    overlaid = _overlay_pimas_keys()
    engine = writer_engine_for_branch("hq")
    clauses = [
        "LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'",
        "LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :bt",
    ]
    params: dict[str, Any] = {"bt": BILLTYPE_PURCHASE, "off": offset, "lim": size}
    if acct:
        clauses.append("LTRIM(RTRIM(ACCTNO)) = :acct")
        params["acct"] = acct
    if needle:
        clauses.append(
            "(LTRIM(RTRIM(BILLNO)) LIKE :q OR LTRIM(RTRIM(COALESCE(NOTENO,''))) LIKE :q "
            "OR LTRIM(RTRIM(ACCTNO)) LIKE :q OR LTRIM(RTRIM(COALESCE(ACCTNAME,''))) LIKE :q)"
        )
        params["q"] = f"%{needle}%"
    where = " AND ".join(clauses)
    # Same pattern as src/transfer/parts9.py: load overlay keys into a temp table
    # so OFFSET pages stay filled without OPENJSON (compat level 100).
    # Column must not be named billno — SQL Server resolves unqualified BILLNO to the
    # inner column (case-insensitive) and NOT EXISTS would match every outer row.
    if overlaid:
        where = (
            f"{where} AND NOT EXISTS ("
            f"SELECT 1 FROM {_OVERLAY_TMP} AS o "
            "WHERE o.ov_billno = UPPER(LTRIM(RTRIM(BILLNO))))"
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
                    f"CREATE TABLE {_OVERLAY_TMP} "
                    "(ov_billno nvarchar(40) NOT NULL PRIMARY KEY)"
                )
            )
            raw_conn = conn.connection.driver_connection
            cursor = raw_conn.cursor()
            try:
                cursor.fast_executemany = True
                cursor.executemany(
                    f"INSERT INTO {_OVERLAY_TMP} (ov_billno) VALUES (?)",
                    [(k,) for k in sorted(overlaid)],
                )
            finally:
                cursor.close()
            total, rows = _page(conn)
            conn.execute(drop_tmp)
    else:
        with engine.connect() as conn:
            total, rows = _page(conn)
    bills = [_row_to_legacy_bill(dict(row)) for row in rows if str(row.get("BILLNO") or "").strip()]
    return {"bills": bills, "total": total, "page": page, "page_size": size}


def _fetch_pimas_header(conn, billno: str) -> dict[str, Any]:
    row = conn.execute(
        text(
            """
            SELECT TOP 1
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
                   LTRIM(RTRIM(COALESCE(REMARKS,''))) AS REMARKS
            FROM dbo.PIMAS WITH (NOLOCK)
            WHERE LTRIM(RTRIM(BILLNO)) = :bn
            """
        ),
        {"bn": billno},
    ).mappings().first()
    if not row:
        raise HqReceiveError("pimas_missing", f"ไม่พบบิล {billno} ในระบบเก่า")
    if str(row.get("CANCELED") or "").strip().upper() == "Y":
        raise HqReceiveError("pimas_canceled", f"บิล {billno} ถูกยกเลิกในระบบเก่าแล้ว")
    if str(row.get("BILLTYPE") or "").strip() != BILLTYPE_PURCHASE:
        raise HqReceiveError("not_purchase", f"บิล {billno} ไม่ใช่บิลซื้อ (BILLTYPE≠1)")
    return dict(row)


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


def _stamp_pimas_remarks(conn, *, billno: str, kcw_billno: str, receive_date: object) -> None:
    remarks = format_pimas_remarks(kcw_billno, receive_date)
    updated = conn.execute(
        text(
            """
            UPDATE dbo.PIMAS
            SET REMARKS = :remarks
            WHERE LTRIM(RTRIM(BILLNO)) = :bn
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :bt
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'
            """
        ),
        {"remarks": remarks, "bn": billno, "bt": BILLTYPE_PURCHASE},
    )
    if updated.rowcount != 1:
        raise HqReceiveError(
            "pimas_remarks_failed",
            f"อัปเดต REMARKS ของบิล {billno} ในระบบเก่าไม่สำเร็จ",
        )


def _fetch_pidet_lines(conn, billno: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        text(
            """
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
            ORDER BY LINE
            """
        ),
        {"bn": billno},
    ).mappings().all()
    lines: list[dict[str, Any]] = []
    for row in rows:
        if str(row.get("CANCELED") or "").strip().upper() == "Y":
            continue
        qty = _num(row.get("QTY"))
        price = _num(row.get("PRICE"))
        amount = _num(row.get("AMOUNT"))
        mtp = _num(row.get("MTP")) or 1.0
        line_no = int(row.get("LINE") or 0) or ((len(lines) + 1) * 10)
        ln: dict[str, Any] = {
            "line_no": line_no,
            "bcode": str(row.get("BCODE") or "").strip(),
            "descr": str(row.get("DETAIL") or "").strip() or None,
            "qty": qty,
            "bill_qty": qty,
            "received_qty": qty,
            "free_qty": 0.0,
            "ui": str(row.get("UI") or "").strip() or None,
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


def _find_overlay_by_pimas(billno: str) -> dict[str, Any] | None:
    bn = (billno or "").strip()
    if not bn:
        return None
    for row in db_v2._MEMORY.values():  # noqa: SLF001
        if str(row.get("pimas_billno") or "").strip().upper() == bn.upper():
            if str(row.get("status") or "") != "canceled":
                return dict(row)
    if db._use_memory():  # noqa: SLF001
        return None
    try:
        client = db.get_hq_receive_supabase_client()
        rows = db._rows(  # noqa: SLF001
            db._table(client, "receipts")  # noqa: SLF001
            .select("receipt_id,short_id,status,pimas_billno,kcw_billno")
            .eq("pimas_billno", bn)
            .limit(5)
            .execute()
        )
        for r in rows:
            if str(r.get("status") or "") != "canceled":
                return r
    except Exception:
        pass
    return None


def adopt_legacy_pimas(pimas_billno: str, *, actor: str) -> dict[str, Any]:
    """Import one PARTS9 purchase bill into hq_receive as confirmed overlay."""
    billno = str(pimas_billno or "").strip()
    if not billno:
        raise HqReceiveError("missing_billno", "ระบุเลขที่บิลในระบบเก่า")
    existing = _find_overlay_by_pimas(billno)
    if existing:
        raise HqReceiveError(
            "already_adopted",
            f"บิล {billno} มีในระบบรับเข้าแล้ว ({existing.get('short_id') or existing.get('receipt_id')})",
        )

    engine = writer_engine_for_branch("hq")
    with engine.connect() as conn:
        header = _fetch_pimas_header(conn, billno)
        lines = _fetch_pidet_lines(conn, billno)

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
    vendor_billno = clean_vendor_billno(header.get("NOTENO")) or billno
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
    # Prefer timezone-aware now from db helper via create path.
    receipt = db.create_receipt(payload)
    # Stamp (or refresh) KBN into PARTS9 REMARKS so Kacc9 can reverse-link.
    with engine.begin() as conn:
        _stamp_pimas_remarks(
            conn,
            billno=billno,
            kcw_billno=kcw_billno,
            receive_date=bill_date or when,
        )
    return {
        "receipt": receipt,
        "adopted": True,
        "pimas_billno": billno,
        "kcw_billno": kcw_billno,
        "reused_kcw_from_remarks": reused_kcw,
    }
