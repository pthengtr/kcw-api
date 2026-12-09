"""HQ PARTS9 purchase credit notes (KCCN / 7KCCN) from goods receive shortfalls / returns."""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from src.hq_receive.config import get_hq_receive_settings
from src.hq_receive.docno import cn_prefix, format_cn
from src.hq_receive.guards import HqReceiveError
from src.hq_receive.legacy_text import (
    ACCTNAME_LEN,
    SALE_LEN,
    clean_text,
    legacy_staff_name,
    rcvdno_for_billno,
)
from src.hq_receive.rules import credit_note_lines, qty_tolerance, resolve_line_mtp
from src.transfer.writers._engine import (
    _fetch_icmas_row,
    transfer_write_permission_hint,
    writer_engine_for_branch,
)

logger = logging.getLogger(__name__)

BOOKNO = "5"  # ลดหนี้ซื้อ
BILLTYPE = "2"  # purchase credit note
DEFAULT_SHORTFALL_DETAIL = "ลดหนี้จากรับสินค้า — ของขาด/ไม่ครบตามบิล"


def receipt_is_vat(receipt: dict[str, Any]) -> bool:
    tax = float(receipt.get("tax") or 0)
    if tax > 0:
        return True
    vat = receipt.get("vat")
    if vat in (7, "7", 7.0, True, "Y", "y"):
        return True
    try:
        if float(vat or 0) > 0:
            return True
    except (TypeError, ValueError):
        pass
    return False


def plan_credit_note(receipt: dict[str, Any], *, source_billno: str) -> dict[str, Any] | None:
    lines = credit_note_lines(receipt)
    if not lines:
        return None
    before = round(sum(float(ln.get("amount") or 0) for ln in lines), 2)
    is_vat = receipt_is_vat(receipt)
    tax = round(before * 0.07, 2) if is_vat else 0.0
    after = round(before + tax, 2)
    return {
        "source_pimas_billno": source_billno,
        "is_vat": is_vat,
        "prefix": cn_prefix(is_vat=is_vat),
        "beforetax": -before,
        "tax": -tax,
        "aftertax": -after,
        "lines": lines,
        "vendor_acctno": str(receipt.get("vendor_acctno") or "").strip(),
        "vendor_name": receipt.get("vendor_name") or "",
        "status": "awaiting_vendor_doc" if is_vat else "completed",
        "kind": "shortfall",
        "reason": None,
        "remark_detail": DEFAULT_SHORTFALL_DETAIL,
    }


def plan_return_credit_note(
    receipt: dict[str, Any],
    *,
    source_billno: str,
    lines: list[dict[str, Any]],
    reason: str,
) -> dict[str, Any]:
    """Build a post-confirm goods-return CN plan (does not change the original BN)."""
    if not lines:
        raise HqReceiveError("return_empty", "เลือกรายการและจำนวนที่ต้องการคืน")
    reason_txt = str(reason or "").strip()
    if not reason_txt:
        raise HqReceiveError("return_reason", "กรอกเหตุผลการคืนสินค้า")
    before = round(sum(float(ln.get("amount") or 0) for ln in lines), 2)
    if before <= 0:
        raise HqReceiveError("return_empty", "ยอดคืนต้องมากกว่า 0")
    is_vat = receipt_is_vat(receipt)
    tax = round(before * 0.07, 2) if is_vat else 0.0
    after = round(before + tax, 2)
    remark = f"คืนสินค้า — {reason_txt}"[:60]
    return {
        "source_pimas_billno": source_billno,
        "is_vat": is_vat,
        "prefix": cn_prefix(is_vat=is_vat),
        "beforetax": -before,
        "tax": -tax,
        "aftertax": -after,
        "lines": lines,
        "vendor_acctno": str(receipt.get("vendor_acctno") or "").strip(),
        "vendor_name": receipt.get("vendor_name") or "",
        "status": "awaiting_vendor_doc" if is_vat else "completed",
        "kind": "return",
        "reason": reason_txt,
        "remark_detail": remark,
    }


def fetch_pimas_sale(cn_billno: str) -> str:
    """Best-effort read of PIMAS.SALE for a KCCN/7KCCN (print issuer fallback).

    Returns empty string when the bill is missing or PARTS9 is unreachable.
    Never raises — print sheets must still render without MSSQL.
    """
    billno = str(cn_billno or "").strip()
    if not billno:
        return ""
    try:
        engine = writer_engine_for_branch("hq")
        with engine.connect() as conn:
            row = conn.execute(
                text(
                    """
                    SELECT LTRIM(RTRIM(COALESCE(SALE,''))) AS SALE
                    FROM dbo.PIMAS WITH (NOLOCK)
                    WHERE LTRIM(RTRIM(BILLNO)) = :b
                    """
                ),
                {"b": billno},
            ).mappings().first()
    except Exception:  # noqa: BLE001 - print must not fail on lookup
        logger.exception("fetch_pimas_sale failed for %s", billno)
        return ""
    return str((row or {}).get("SALE") or "").strip()


def next_cn_billno(conn, *, is_vat: bool, when: datetime | date | None = None) -> str:
    when = when or datetime.now()
    prefix = cn_prefix(is_vat=is_vat, when=when)
    row = conn.execute(
        text(
            """
            SELECT MAX(LTRIM(RTRIM(BILLNO))) AS BILLNO
            FROM dbo.PIMAS WITH (UPDLOCK, HOLDLOCK)
            WHERE LTRIM(RTRIM(BILLNO)) LIKE :pfx
            """
        ),
        {"pfx": prefix + "%"},
    ).mappings().first()
    last = str((row or {}).get("BILLNO") or "").strip()
    seq = 0
    if last.startswith(prefix):
        tail = last[len(prefix) :]
        if tail.isdigit():
            seq = int(tail)
    return format_cn(seq + 1, is_vat=is_vat, when=when)


def insert_credit_note(
    conn,
    plan: dict[str, Any],
    *,
    operator: str,
    billdate: datetime,
    billtime: str,
    remark_detail: str | None = None,
) -> str:
    """Insert PIMAS/PIDET credit note and reduce ICMAS.QTYOH2. Returns cn billno."""
    acctno = str(plan.get("vendor_acctno") or "").strip()
    if not acctno:
        raise HqReceiveError("missing_vendor", "ยังไม่ได้เลือกเจ้าหนี้สำหรับใบลดหนี้")
    lines = plan.get("lines") or []
    if not lines:
        raise HqReceiveError("credit_note_empty", "ไม่มีรายการสำหรับใบลดหนี้")
    detail_txt = str(
        remark_detail
        or plan.get("remark_detail")
        or DEFAULT_SHORTFALL_DETAIL
    ).strip()[:60] or DEFAULT_SHORTFALL_DETAIL

    acctname = clean_text(plan.get("vendor_name"), ACCTNAME_LEN)
    if not acctname:
        row = conn.execute(
            text(
                """
                SELECT LTRIM(RTRIM(COALESCE(ACCTNAME,''))) AS ACCTNAME
                FROM dbo.APMAS WITH (NOLOCK)
                WHERE LTRIM(RTRIM(ACCTNO)) = :a
                """
            ),
            {"a": acctno},
        ).mappings().first()
        acctname = clean_text((row or {}).get("ACCTNAME") or acctno, ACCTNAME_LEN)

    for line in lines:
        bcode = str(line.get("bcode") or "").strip()
        if not bcode or not _fetch_icmas_row(conn, bcode):
            raise HqReceiveError("missing_icmas", f"ไม่พบรหัส {bcode} ใน ICMAS (ใบลดหนี้)")

    is_vat = bool(plan.get("is_vat"))
    billno = next_cn_billno(conn, is_vat=is_vat, when=billdate)
    before = float(plan["beforetax"])  # already negative
    tax = float(plan["tax"])
    after = float(plan["aftertax"])
    source = str(plan.get("source_pimas_billno") or "")[:15]
    remarks = (str(billdate.strftime("%d/%m/%y"))[:30])
    jourmode = "1" if is_vat else "2"
    vat_flag = 7.0 if is_vat else 0.0

    conn.execute(
        text(
            """
            INSERT INTO dbo.PIMAS (
              JOURMODE, JOURTYPE, JOURDATE, JOURTIME, DEPTNO, BOOKNO,
              BILLTYPE, BILLDATE, BILLTIME, BILLNO, LINES, TAXIC,
              DISCOUNT, DEDUCT, BEFORETAX, VAT, TAX, AFTERTAX, EXEMPT, SVCCHG,
              PAID, CASHED, CASHAMT, CHKAMT, DUEAMT,
              ACCTNO, ACCTNAME, PO, SALE, RE, NOTENO, REMARKS,
              POSTED1, POSTED2, CANCELED, DONE
            ) VALUES (
              :jourmode, 'PJ', :billdate, :jourtime, '1', :bookno,
              :billtype, :billdate, :billtime, :billno, :lines, 'N',
              0, 0, :beforetax, :vat, :tax, :aftertax, 0, 0,
              'N', 'N', 0, 0, :dueamt,
              :acctno, :acctname, :po, :sale, :re, NULL, :remarks,
              'N', 'N', 'N', 'N'
            )
            """
        ),
        {
            "jourmode": jourmode,
            "bookno": BOOKNO,
            "billdate": billdate,
            "jourtime": billtime,
            "billtime": billtime,
            "billtype": BILLTYPE,
            "billno": billno,
            "lines": len(lines),
            "beforetax": before,
            "vat": vat_flag,
            "tax": tax,
            "aftertax": after,
            "dueamt": after,
            "acctno": acctno,
            "acctname": acctname,
            "po": source or None,
            "sale": legacy_staff_name(operator, SALE_LEN),
            "re": "ตัด30"[:10],
            "remarks": remarks,
        },
    )

    # PIDET.ACCTNO (nvarchar 10) = Supp No. in PARTS9 purchase history.
    vendor_acct = (acctno or "")[:10] or None
    pidet_insert = text(
        """
        INSERT INTO dbo.PIDET (
          JOURMODE, JOURTYPE, JOURDATE, BILLTYPE, BILLDATE, BILLNO,
          LINE, ITEMNO, BCODE, PCODE, MCODE, DETAIL, WHNUMBER, LOCATION1,
          STATUS, SERIAL, TAXIC, EXMPT, ISVAT,
          QTY, UI, MTP, PRICE, XPRICE, VAT, AMOUNT, ACCTNO,
          PAID, DONE, CANCELED
        ) VALUES (
          :jourmode, 'PJ', :billdate, :billtype, :billdate, :billno,
          :line, 1, :bcode, :pcode, :mcode, :detail, 'Y', :location1,
          1, 'N', 'N', 'N', :isvat,
          :qty, :ui, :mtp, :price, :xprice, :vat, :amount, :acctno,
          'N', 'N', 'N'
        )
        """
    )
    qtyoh2_update = text(
        """
        UPDATE dbo.ICMAS SET QTYOH2 = :qty
        WHERE LTRIM(RTRIM(BCODE)) = :bcode
        """
    )

    for i, line in enumerate(lines, start=1):
        bcode = str(line.get("bcode") or "").strip()
        qty_pos = float(line.get("qty") or 0)
        cost = float(line.get("cost") or 0)
        amount_pos = float(line.get("amount") or 0) or max(0.0, qty_pos * cost)
        qty = -abs(qty_pos)
        amount = -abs(amount_pos)
        line_vat = -round(abs(amount_pos) * 0.07, 2) if is_vat else 0.0
        product = _fetch_icmas_row(conn, bcode) or {}
        ui = (line.get("ui") or product.get("UI1") or "")[:10]
        mtp = resolve_line_mtp({**line, "ui": ui}, product)
        price = round(cost * mtp, 4) if mtp > 1 else cost
        stock_delta = qty * mtp
        conn.execute(
            pidet_insert,
            {
                "jourmode": jourmode,
                "billdate": billdate,
                "billtype": BILLTYPE,
                "billno": billno,
                "line": i * 10,
                "bcode": bcode,
                "pcode": product.get("PCODE") or None,
                "mcode": product.get("MCODE") or None,
                "detail": (line.get("descr") or "")[:60],
                "location1": str(product.get("LOCATION1") or "")[:10] or None,
                "isvat": "Y" if is_vat else "N",
                "qty": qty,
                "ui": ui,
                "mtp": mtp,
                "price": price,
                "xprice": price,
                "vat": line_vat,
                "amount": amount,
                "acctno": vendor_acct,
            },
        )
        new_qty = float(product.get("QTYOH2") or 0) + stock_delta
        conn.execute(qtyoh2_update, {"qty": new_qty, "bcode": bcode})

    # Remark line (reason) — matches live KCCN style.
    conn.execute(
        pidet_insert,
        {
            "jourmode": jourmode,
            "billdate": billdate,
            "billtype": BILLTYPE,
            "billno": billno,
            "line": (len(lines) + 1) * 10,
            "bcode": None,
            "pcode": None,
            "mcode": None,
            "detail": detail_txt,
            "location1": None,
            "isvat": "Y" if is_vat else "N",
            "qty": None,
            "ui": None,
            "mtp": 1.0,
            "price": None,
            "xprice": None,
            "vat": 0.0,
            "amount": 0.0,
            "acctno": vendor_acct,
        },
    )
    return billno


def _flag(value: Any) -> str:
    return str(value or "").strip().upper()


def _reopen_iclow_for_return(conn, *, iclow_id: int, qty: float, billno: str) -> None:
    """Re-open ค้างรับ for the returned qty only (default path leaves PO closed)."""
    qty = round(float(qty or 0), 4)
    if qty <= qty_tolerance():
        return
    row = conn.execute(
        text(
            """
            SELECT CONVERT(bigint, ID) AS ID,
                   CONVERT(float, COALESCE(QTY, 0)) AS QTY,
                   LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) AS RECEIVED,
                   LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) AS CANCELED,
                   LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(RCVDNO,'')))) AS RCVDNO
            FROM dbo.ICLOW WITH (UPDLOCK, HOLDLOCK)
            WHERE CONVERT(bigint, ID) = :iclow_id
            """
        ),
        {"iclow_id": int(iclow_id)},
    ).mappings().first()
    if not row:
        raise HqReceiveError("iclow_missing", f"ไม่พบรายการ PO (ICLOW {iclow_id}) — เปิดยอดค้างรับไม่ได้")
    if _flag(row.get("CANCELED")) == "Y":
        raise HqReceiveError(
            "iclow_conflict",
            f"รายการ PO (ICLOW {iclow_id}) ถูกปิดยอด/ยกเลิกแล้ว — เปิดยอดค้างรับไม่ได้",
        )
    if _flag(row.get("RECEIVED")) == "Y":
        rcvdno = str(row.get("RCVDNO") or "").strip()
        if rcvdno and rcvdno != rcvdno_for_billno(billno):
            raise HqReceiveError(
                "iclow_conflict",
                f"รายการ PO (ICLOW {iclow_id}) ถูกรับปิดโดยบิล {rcvdno} แล้ว — เปิดยอดค้างรับไม่ได้",
            )
        res = conn.execute(
            text(
                """
                UPDATE dbo.ICLOW
                SET RECEIVED = 'N', RCVDNO = NULL, RCVDDATE = NULL, QTY = :qty
                WHERE CONVERT(bigint, ID) = :iclow_id
                  AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) = 'Y'
                  AND (
                    LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(RCVDNO,'')))) = :bn
                    OR LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(RCVDNO,'')))) = ''
                  )
                """
            ),
            {"iclow_id": int(iclow_id), "bn": rcvdno_for_billno(billno), "qty": qty},
        )
        if res.rowcount != 1:
            raise HqReceiveError("iclow_conflict", f"เปิดยอดค้างรับ ICLOW {iclow_id} ไม่สำเร็จ")
        return
    res = conn.execute(
        text(
            """
            UPDATE dbo.ICLOW SET QTY = :qty
            WHERE CONVERT(bigint, ID) = :iclow_id
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) <> 'Y'
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'
            """
        ),
        {
            "qty": round(float(row.get("QTY") or 0) + qty, 4),
            "iclow_id": int(iclow_id),
        },
    )
    if res.rowcount != 1:
        raise HqReceiveError("iclow_conflict", f"เปิดยอดค้างรับ ICLOW {iclow_id} ไม่สำเร็จ")


def post_goods_return(
    receipt: dict[str, Any],
    *,
    lines: list[dict[str, Any]],
    reason: str,
    reopen_po: bool = False,
    operator: str,
) -> dict[str, Any]:
    """Cut stock + create KCCN/7KCCN referencing the original BN (bill itself unchanged)."""
    source = str(receipt.get("pimas_billno") or receipt.get("kcw_billno") or "").strip()
    if not source or source.startswith("("):
        raise HqReceiveError("missing_bn", "บิลนี้ยังไม่มีเลข BN ในระบบเก่า — คืนสินค้าไม่ได้")
    plan = plan_return_credit_note(
        receipt, source_billno=source, lines=lines, reason=reason
    )
    settings = get_hq_receive_settings()
    if not settings.write_enabled:
        return {
            "status": "dry_run",
            "dry_run": True,
            "cn_billno": (plan.get("prefix") or "") + "…",
            "credit_note": plan,
            "reopen_po": bool(reopen_po),
            "write_enabled": False,
        }

    now = datetime.now()
    billtime = now.strftime("%H:%M")
    engine = writer_engine_for_branch("hq")
    try:
        with engine.begin() as conn:
            cn_billno = insert_credit_note(
                conn,
                plan,
                operator=operator,
                billdate=now,
                billtime=billtime,
            )
            if reopen_po:
                for ln in lines:
                    iclow_id = ln.get("iclow_id")
                    if not iclow_id:
                        continue
                    _reopen_iclow_for_return(
                        conn,
                        iclow_id=int(iclow_id),
                        qty=float(ln.get("qty") or 0),
                        billno=source,
                    )
    except HqReceiveError:
        raise
    except (ProgrammingError, DBAPIError) as exc:
        from src.hq_receive.writers.receive_pimas import friendly_sql_error

        hint = transfer_write_permission_hint(exc, branch="hq", tables="PIMAS/PIDET/ICMAS/ICLOW")
        if hint:
            raise HqReceiveError("permission_denied", hint) from exc
        logger.exception("HQ goods return PIMAS write failed (rolled back)")
        raise HqReceiveError("sql_error", friendly_sql_error(exc)) from exc

    plan = {**plan, "cn_billno": cn_billno}
    return {
        "status": "returned",
        "dry_run": False,
        "cn_billno": cn_billno,
        "credit_note": plan,
        "reopen_po": bool(reopen_po),
        "source_pimas_billno": source,
        "write_enabled": True,
    }


def stamp_vendor_cn_doc(
    conn,
    *,
    cn_billno: str,
    vendor_cn_no: str,
    vendor_cn_date: date | datetime | None,
) -> None:
    """Fill real vendor credit-note number/date onto a temp 7KCCN bill."""
    billno = str(cn_billno or "").strip()
    note = str(vendor_cn_no or "").strip()[:15]
    if not billno:
        raise HqReceiveError("missing_cn", "ไม่พบเลขใบลดหนี้")
    if not note:
        raise HqReceiveError("missing_vendor_cn", "กรอกเลขที่ใบลดหนี้จากเจ้าหนี้")
    notedate = None
    if vendor_cn_date:
        if isinstance(vendor_cn_date, datetime):
            notedate = vendor_cn_date
        elif isinstance(vendor_cn_date, date):
            notedate = datetime(vendor_cn_date.year, vendor_cn_date.month, vendor_cn_date.day)
        else:
            raw = str(vendor_cn_date)[:10]
            notedate = datetime.strptime(raw, "%Y-%m-%d")
    row = conn.execute(
        text(
            """
            SELECT LTRIM(RTRIM(BILLNO)) AS BILLNO, CANCELED
            FROM dbo.PIMAS WITH (UPDLOCK, HOLDLOCK)
            WHERE LTRIM(RTRIM(BILLNO)) = :b
            """
        ),
        {"b": billno},
    ).mappings().first()
    if not row:
        raise HqReceiveError("cn_not_found", f"ไม่พบใบลดหนี้ {billno} ใน PARTS9")
    if str(row.get("CANCELED") or "").strip().upper() == "Y":
        raise HqReceiveError("cn_canceled", f"ใบลดหนี้ {billno} ถูกยกเลิกแล้ว")
    conn.execute(
        text(
            """
            UPDATE dbo.PIMAS
            SET NOTENO = :noteno,
                NOTEDATE = :notedate
            WHERE LTRIM(RTRIM(BILLNO)) = :b
            """
        ),
        {"noteno": note, "notedate": notedate, "b": billno},
    )
