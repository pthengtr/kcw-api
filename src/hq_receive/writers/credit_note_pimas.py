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
from src.hq_receive import vendor_tax
from src.hq_receive.legacy_text import (
    ACCTNAME_LEN,
    SALE_LEN,
    clean_text,
    clean_vendor_billno,
    format_pimas_remarks,
    legacy_staff_name,
    parse_internal_docno_from_remarks,
    rcvdno_for_billno,
    seq_from_prefixed_docno,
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
        raise HqReceiveError(
            "return_free_only",
            "รายการที่เลือกเป็นของแถม (ราคา 0) ไม่มียอดให้ลดหนี้ — "
            "เลือกรายการที่จ่ายเงินร่วมด้วย หรือใช้ เคลม",
        )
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

    Looks up by current ``BILLNO`` first, then by leading internal id in
    ``REMARKS`` (after vendor CN replaced ``BILLNO``). Returns empty string when
    the bill is missing or PARTS9 is unreachable. Never raises — print sheets
    must still render without MSSQL.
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
            if not row:
                row = conn.execute(
                    text(
                        """
                        SELECT TOP 1 LTRIM(RTRIM(COALESCE(SALE,''))) AS SALE
                        FROM dbo.PIMAS WITH (NOLOCK)
                        WHERE LTRIM(RTRIM(COALESCE(REMARKS,''))) LIKE :pfx
                        ORDER BY BILLDATE DESC, BILLNO DESC
                        """
                    ),
                    {"pfx": billno + "%"},
                ).mappings().first()
    except Exception:  # noqa: BLE001 - print must not fail on lookup
        logger.exception("fetch_pimas_sale failed for %s", billno)
        return ""
    return str((row or {}).get("SALE") or "").strip()


def _max_seq_for_cn_prefix(conn, prefix: str) -> int:
    """Highest sequence for ``prefix`` from BILLNO or REMARKS (after BILLNO rename)."""
    rows = conn.execute(
        text(
            """
            SELECT LTRIM(RTRIM(BILLNO)) AS BILLNO,
                   LTRIM(RTRIM(COALESCE(REMARKS,''))) AS REMARKS
            FROM dbo.PIMAS WITH (UPDLOCK, HOLDLOCK)
            WHERE LTRIM(RTRIM(BILLNO)) LIKE :pfx
               OR LTRIM(RTRIM(COALESCE(REMARKS,''))) LIKE :pfx
            """
        ),
        {"pfx": prefix + "%"},
    ).mappings().all()
    seq = 0
    for row in rows or ():
        for raw in (row.get("BILLNO"), parse_internal_docno_from_remarks(row.get("REMARKS"))):
            n = seq_from_prefixed_docno(raw, prefix)
            if n is not None and n > seq:
                seq = n
    return seq


def next_cn_billno(conn, *, is_vat: bool, when: datetime | date | None = None) -> str:
    when = when or datetime.now()
    prefix = cn_prefix(is_vat=is_vat, when=when)
    seq = _max_seq_for_cn_prefix(conn, prefix)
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
    """Insert PIMAS/PIDET credit note and reduce ICMAS.QTYOH2. Returns cn billno.

    ``plan["skip_stock"]`` posts the money credit with PIDET qty 0 and leaves
    ``ICMAS.QTYOH2`` unchanged. Use when the goods already left on a claim
    (KCWN) and the vendor issued a credit note instead of a replacement.
    """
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
    skip_stock = bool(plan.get("skip_stock"))
    billno = next_cn_billno(conn, is_vat=is_vat, when=billdate)
    before = float(plan["beforetax"])  # already negative
    tax = float(plan["tax"])
    after = float(plan["aftertax"])
    source = str(plan.get("source_pimas_billno") or "")[:15]
    # Stamp internal KCCN/7KCCN into REMARKS (like purchase KBN) so BILLNO can
    # later become the vendor CN number without losing the KCW track. NOTENO
    # stays null for pay-notes.
    tax_identity = vendor_tax.child_tax_identity(conn, acctno, source) if is_vat else None
    if tax_identity:
        plan["tax_warnings"] = vendor_tax.tax_warnings(tax_identity)
    taxc = vendor_tax.pimas_tax_columns(tax_identity, acctname)
    remarks = format_pimas_remarks(
        billno, billdate, tax_id=(tax_identity or {}).get("tax_id")
    )
    jourmode = "1" if is_vat else "2"
    vat_flag = 7.0 if is_vat else 0.0

    conn.execute(
        text(
            f"""
            INSERT INTO dbo.PIMAS (
              JOURMODE, JOURTYPE, JOURDATE, JOURTIME, DEPTNO, BOOKNO,
              BILLTYPE, BILLDATE, BILLTIME, BILLNO, LINES, TAXIC,
              DISCOUNT, DEDUCT, BEFORETAX, VAT, TAX, AFTERTAX, EXEMPT, SVCCHG,
              PAID, CASHED, CASHAMT, CHKAMT, DUEAMT,
              ACCTNO, ACCTNAME, {taxc["cols"]}PO, SALE, RE, NOTENO, REMARKS,
              POSTED1, POSTED2, CANCELED, DONE
            ) VALUES (
              :jourmode, 'PJ', :billdate, :jourtime, '1', :bookno,
              :billtype, :billdate, :billtime, :billno, :lines, 'N',
              0, 0, :beforetax, :vat, :tax, :aftertax, 0, 0,
              'N', 'N', 0, 0, :dueamt,
              :acctno, :acctname, {taxc["vals"]}:po, :sale, :re, NULL, :remarks,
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
            "acctname": taxc["acctname"],
            **taxc["params"],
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
        # skip_stock: goods already left on KCWN. Qty 0 keeps QTYOH2, FIFO,
        # and VAT-inventory from counting the same unit a second time.
        # Header stays a normal unpaid BOOKNO=5 credit note so AP still moves.
        qty = 0.0 if skip_stock else -abs(qty_pos)
        amount = -abs(amount_pos)
        line_vat = -round(abs(amount_pos) * 0.07, 2) if is_vat else 0.0
        product = _fetch_icmas_row(conn, bcode) or {}
        ui = (line.get("ui") or product.get("UI1") or "")[:10]
        mtp = resolve_line_mtp({**line, "ui": ui}, product)
        price = round(cost * mtp, 4) if mtp > 1 else cost
        stock_delta = qty * mtp
        detail = str(line.get("descr") or "")
        if skip_stock and qty_pos:
            detail = f"{detail} x{qty_pos:g}".strip()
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
                "detail": detail[:60],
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
        if not skip_stock:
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


def post_claim_credit_note(
    receipt: dict[str, Any],
    *,
    lines: list[dict[str, Any]],
    reason: str,
    wn_billno: str,
    operator: str,
) -> dict[str, Any]:
    """Credit AP for claimed goods without cutting stock again.

    The KCWN bill already removed the units. This posts a normal KCCN/7KCCN
    (BOOKNO=5, negative AP) with PIDET qty 0 so on-hand stays put.
    """
    source = str(receipt.get("pimas_billno") or receipt.get("kcw_billno") or "").strip()
    if not source or source.startswith("("):
        raise HqReceiveError("missing_bn", "บิลนี้ยังไม่มีเลข BN ในระบบเก่า — ออกใบลดหนี้ไม่ได้")
    wn = str(wn_billno or "").strip()
    plan = plan_return_credit_note(
        receipt, source_billno=source, lines=lines, reason=reason
    )
    plan["skip_stock"] = True
    plan["wn_billno"] = wn
    plan["remark_detail"] = (f"ปิดเคลม {wn} — {reason}".strip(" —"))[:60]
    settings = get_hq_receive_settings()
    if not settings.write_enabled:
        return {
            "status": "dry_run",
            "dry_run": True,
            "cn_billno": (plan.get("prefix") or "") + "…",
            "credit_note": plan,
            "skip_stock": True,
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
    except HqReceiveError:
        raise
    except (ProgrammingError, DBAPIError) as exc:
        from src.hq_receive.writers.receive_pimas import friendly_sql_error

        hint = transfer_write_permission_hint(exc, branch="hq", tables="PIMAS/PIDET/ICMAS")
        if hint:
            raise HqReceiveError("permission_denied", hint) from exc
        logger.exception("HQ claim credit-note PIMAS write failed (rolled back)")
        raise HqReceiveError("sql_error", friendly_sql_error(exc)) from exc

    plan = {**plan, "cn_billno": cn_billno}
    return {
        "status": "credited",
        "dry_run": False,
        "cn_billno": cn_billno,
        "credit_note": plan,
        "skip_stock": True,
        "source_pimas_billno": source,
        "write_enabled": True,
    }


def _move_pidet_billno(
    conn,
    *,
    old_billno: str,
    new_billno: str,
    acctno: str,
    doc_label: str,
    duplicate_code: str,
) -> None:
    """Refuse a taken ``BILLNO``, then move the document's PIDET lines to it."""
    clash = conn.execute(
        text(
            """
            SELECT TOP 1 LTRIM(RTRIM(BILLNO)) AS BILLNO
            FROM dbo.PIMAS WITH (UPDLOCK, HOLDLOCK)
            WHERE LTRIM(RTRIM(BILLNO)) = :b
            """
        ),
        {"b": new_billno},
    ).mappings().first()
    if clash:
        raise HqReceiveError(
            duplicate_code,
            f"เลขที่{doc_label}เจ้าหนี้ {new_billno} มีในระบบเก่าแล้ว",
        )

    # Rename PIDET first (FK-style BILLNO link), then PIMAS. Never touch NOTENO.
    # Scope by BILLNO + ACCTNO when possible (duplicate BILLNO across vendors exists).
    conn.execute(
        text(
            """
            UPDATE dbo.PIDET
            SET BILLNO = :new_bn
            WHERE LTRIM(RTRIM(BILLNO)) = :old_bn
              AND (
                :a = ''
                OR LTRIM(RTRIM(COALESCE(ACCTNO,''))) = :a
                OR LTRIM(RTRIM(COALESCE(ACCTNO,''))) = ''
              )
            """
        ),
        {"new_bn": new_billno, "old_bn": old_billno, "a": acctno},
    )


def stamp_vendor_doc_billno(
    conn,
    *,
    internal_billno: str,
    vendor_billno: str,
    vendor_acctno: str | None = None,
    doc_label: str = "เอกสาร",
    missing_internal_code: str = "missing_doc",
    missing_vendor_code: str = "missing_vendor_doc",
    not_found_code: str = "doc_not_found",
    canceled_code: str = "doc_canceled",
    duplicate_code: str = "duplicate_vendor_doc",
    rename_failed_code: str = "doc_rename_failed",
) -> str:
    """Replace temp internal ``BILLNO`` with the vendor document number.

    Keeps the internal KCW id in ``PIMAS.REMARKS`` (same pattern as purchase
    KBN). Does **not** write ``NOTENO``/``NOTEDATE`` — those belong to
    pay-notes. Optional ``vendor_acctno`` disambiguates duplicate BILLNOs.

    Returns the PARTS9 ``BILLNO`` after the update (truncated vendor number).
    """
    internal = str(internal_billno or "").strip()
    new_billno = clean_vendor_billno(vendor_billno)
    acctno = str(vendor_acctno or "").strip()
    if not internal:
        raise HqReceiveError(missing_internal_code, f"ไม่พบเลข{doc_label}")
    if not new_billno:
        raise HqReceiveError(missing_vendor_code, f"กรอกเลขที่{doc_label}จากเจ้าหนี้")

    params: dict[str, Any] = {"b": internal}
    acct_sql = ""
    if acctno:
        acct_sql = " AND LTRIM(RTRIM(ACCTNO)) = :a"
        params["a"] = acctno

    row = conn.execute(
        text(
            f"""
            SELECT LTRIM(RTRIM(BILLNO)) AS BILLNO,
                   LTRIM(RTRIM(COALESCE(REMARKS,''))) AS REMARKS,
                   LTRIM(RTRIM(ACCTNO)) AS ACCTNO,
                   BILLDATE,
                   CANCELED
            FROM dbo.PIMAS WITH (UPDLOCK, HOLDLOCK)
            WHERE LTRIM(RTRIM(BILLNO)) = :b
            {acct_sql}
            """
        ),
        params,
    ).mappings().first()
    if not row:
        # Already renamed: find via leading REMARKS stamp.
        pfx_params: dict[str, Any] = {"pfx": internal + "%"}
        pfx_acct = ""
        if acctno:
            pfx_acct = " AND LTRIM(RTRIM(ACCTNO)) = :a"
            pfx_params["a"] = acctno
        row = conn.execute(
            text(
                f"""
                SELECT TOP 1 LTRIM(RTRIM(BILLNO)) AS BILLNO,
                       LTRIM(RTRIM(COALESCE(REMARKS,''))) AS REMARKS,
                       LTRIM(RTRIM(ACCTNO)) AS ACCTNO,
                       BILLDATE,
                       CANCELED
                FROM dbo.PIMAS WITH (UPDLOCK, HOLDLOCK)
                WHERE LTRIM(RTRIM(COALESCE(REMARKS,''))) LIKE :pfx
                {pfx_acct}
                ORDER BY BILLDATE DESC, BILLNO DESC
                """
            ),
            pfx_params,
        ).mappings().first()
    if not row:
        raise HqReceiveError(not_found_code, f"ไม่พบ{doc_label} {internal} ใน PARTS9")
    if str(row.get("CANCELED") or "").strip().upper() == "Y":
        raise HqReceiveError(canceled_code, f"{doc_label} {internal} ถูกยกเลิกแล้ว")

    old_billno = str(row.get("BILLNO") or "").strip()
    old_acct = str(row.get("ACCTNO") or "").strip()
    stamped = parse_internal_docno_from_remarks(row.get("REMARKS")) or internal
    remarks = format_pimas_remarks(
        stamped, row.get("BILLDATE"), current=row.get("REMARKS")
    )

    if old_billno.upper() == new_billno.upper():
        conn.execute(
            text(
                """
                UPDATE dbo.PIMAS
                SET REMARKS = :remarks
                WHERE LTRIM(RTRIM(BILLNO)) = :b
                  AND LTRIM(RTRIM(ACCTNO)) = :a
                """
            ),
            {"remarks": remarks, "b": old_billno, "a": old_acct},
        )
        return old_billno

    _move_pidet_billno(
        conn,
        old_billno=old_billno,
        new_billno=new_billno,
        acctno=old_acct,
        doc_label=doc_label,
        duplicate_code=duplicate_code,
    )
    res = conn.execute(
        text(
            """
            UPDATE dbo.PIMAS
            SET BILLNO = :new_bn,
                REMARKS = :remarks
            WHERE LTRIM(RTRIM(BILLNO)) = :old_bn
              AND LTRIM(RTRIM(ACCTNO)) = :a
            """
        ),
        {
            "new_bn": new_billno,
            "remarks": remarks,
            "old_bn": old_billno,
            "a": old_acct,
        },
    )
    if res.rowcount != 1:
        raise HqReceiveError(
            rename_failed_code,
            f"เปลี่ยนเลขที่{doc_label} {old_billno} → {new_billno} ไม่สำเร็จ",
        )
    return new_billno


def stamp_vendor_cn_doc(
    conn,
    *,
    cn_billno: str,
    vendor_cn_no: str,
    vendor_cn_date: date | datetime | None,
    vendor_acctno: str | None = None,
) -> str:
    """Replace temp KCCN/7KCCN ``BILLNO`` with the vendor CN number."""
    # vendor_cn_date is stored on the overlay only (complete_credit_note).
    _ = vendor_cn_date
    return stamp_vendor_doc_billno(
        conn,
        internal_billno=cn_billno,
        vendor_billno=vendor_cn_no,
        vendor_acctno=vendor_acctno,
        doc_label="ใบลดหนี้",
        missing_internal_code="missing_cn",
        missing_vendor_code="missing_vendor_cn",
        not_found_code="cn_not_found",
        canceled_code="cn_canceled",
        duplicate_code="duplicate_vendor_cn",
        rename_failed_code="cn_rename_failed",
    )


def stamp_vendor_dn_doc(
    conn,
    *,
    dn_billno: str,
    vendor_dn_no: str,
    vendor_dn_date: date | datetime | None = None,
    vendor_acctno: str | None = None,
) -> str:
    """Replace temp KCDN/7KCDN ``BILLNO`` with the vendor DN number."""
    _ = vendor_dn_date
    return stamp_vendor_doc_billno(
        conn,
        internal_billno=dn_billno,
        vendor_billno=vendor_dn_no,
        vendor_acctno=vendor_acctno,
        doc_label="ใบเพิ่มหนี้/รับของเคลม",
        missing_internal_code="missing_dn",
        missing_vendor_code="missing_vendor_dn",
        not_found_code="dn_not_found",
        canceled_code="dn_canceled",
        duplicate_code="duplicate_vendor_dn",
        rename_failed_code="dn_rename_failed",
    )


def _cn_flag(value: Any) -> str:
    return str(value or "").strip().upper()


def _lock_return_credit_note(
    conn,
    *,
    cn_billno: str,
    vendor_acctno: str,
) -> dict[str, Any]:
    """Lock the PARTS9 KCCN/7KCCN that still uses the internal bill number."""
    internal = str(cn_billno or "").strip()
    acct = str(vendor_acctno or "").strip()
    if not internal:
        raise HqReceiveError("missing_cn", "ไม่พบเลขใบลดหนี้")
    params: dict[str, Any] = {"b": internal}
    acct_sql = ""
    if acct:
        acct_sql = " AND LTRIM(RTRIM(ACCTNO)) = :a"
        params["a"] = acct
    row = conn.execute(
        text(
            f"""
            SELECT TOP 1
              LTRIM(RTRIM(BILLNO)) AS BILLNO,
              BILLDATE,
              LTRIM(RTRIM(COALESCE(ACCTNO,''))) AS ACCTNO,
              LTRIM(RTRIM(COALESCE(REMARKS,''))) AS REMARKS,
              LTRIM(RTRIM(COALESCE(NOTENO,''))) AS NOTENO,
              LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(PAID,'')))) AS PAID,
              LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(VOUCNO2,'')))) AS VOUCNO2,
              CONVERT(float, COALESCE(CASHAMT,0)) AS CASHAMT,
              CONVERT(float, COALESCE(CHKAMT,0)) AS CHKAMT,
              LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) AS CANCELED,
              LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(POSTED1,'')))) AS POSTED1,
              LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(POSTED2,'')))) AS POSTED2,
              LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(DONE,'')))) AS DONE,
              LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BOOKNO,'')))) AS BOOKNO,
              LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) AS BILLTYPE
            FROM dbo.PIMAS WITH (UPDLOCK, HOLDLOCK)
            WHERE LTRIM(RTRIM(BILLNO)) = :b
            {acct_sql}
            """
        ),
        params,
    ).mappings().first()
    if not row:
        raise HqReceiveError(
            "cn_not_found",
            f"ไม่พบใบลดหนี้ {internal} ใน PARTS9 หรือเลขบิลถูกเปลี่ยนเป็นเลขเจ้าหนี้แล้ว",
        )
    return dict(row)


def _cn_refuse_suffix(action: str) -> str:
    if action == "rename":
        return "แก้เลขที่ใบลดหนี้ไม่ได้"
    return "ยกเลิกใบลดหนี้ไม่ได้" if action == "cancel" else "เปลี่ยนเป็นเคลมไม่ได้"


def assert_return_credit_note_cancelable(
    row: dict[str, Any], *, cn_billno: str, action: str = "claim"
) -> None:
    """Refuse cancel when the mistaken return is paid, noted, posted, or renamed."""
    from src.hq_receive.writers.receive_amend import assert_not_period_locked

    refuse = _cn_refuse_suffix(action)
    if _cn_flag(row.get("CANCELED")) == "Y":
        raise HqReceiveError("cn_canceled", "ใบลดหนี้นี้ถูกยกเลิกในระบบเก่าแล้ว")
    if str(row.get("BOOKNO") or "").strip() != BOOKNO or str(row.get("BILLTYPE") or "").strip() != BILLTYPE:
        raise HqReceiveError("cn_shape", f"เอกสารนี้ไม่ใช่ใบลดหนี้ซื้อ — {refuse}")
    if str(row.get("BILLNO") or "").strip().upper() != str(cn_billno or "").strip().upper():
        raise HqReceiveError(
            "cn_vendor_doc",
            f"ใบลดหนี้นี้มีเลขเจ้าหนี้แล้ว — {refuse}",
        )
    if (
        _cn_flag(row.get("PAID")) == "Y"
        or str(row.get("VOUCNO2") or "").strip()
        or float(row.get("CASHAMT") or 0) > 0
        or float(row.get("CHKAMT") or 0) > 0
    ):
        raise HqReceiveError(
            "payable_paid",
            f"ใบลดหนี้นี้ชำระเจ้าหนี้แล้ว — {refuse}",
        )
    if str(row.get("NOTENO") or "").strip():
        raise HqReceiveError(
            "payable_noted",
            f"ใบลดหนี้นี้ถูกผูกกับใบวางบิล/ใบชำระ ({row.get('NOTENO')}) แล้ว — {refuse}",
        )
    if any(_cn_flag(row.get(k)) == "Y" for k in ("POSTED1", "POSTED2", "DONE")):
        raise HqReceiveError(
            "period_closed",
            f"ใบลดหนี้นี้ผ่านรายการบัญชี/ปิดงวดในระบบเก่าแล้ว — {refuse}",
        )
    assert_not_period_locked(row.get("BILLDATE"))


def _rename_vendor_cn(
    conn, *, cn_billno: str, old_billno: str, new_billno: str, vendor_acctno: str
) -> dict[str, Any]:
    internal = str(cn_billno or "").strip().upper()
    try:
        row = _lock_return_credit_note(
            conn, cn_billno=old_billno, vendor_acctno=vendor_acctno
        )
    except HqReceiveError as exc:
        if exc.code != "cn_not_found":
            raise
        # An earlier try can commit here while the overlay save fails. The KCCN stamp
        # proves the row is this credit note, so the retry only finishes the overlay.
        try:
            row = _lock_return_credit_note(
                conn, cn_billno=new_billno, vendor_acctno=vendor_acctno
            )
        except HqReceiveError:
            row = {}
        if not internal or parse_internal_docno_from_remarks(row.get("REMARKS")) != internal:
            raise HqReceiveError(
                "cn_not_found",
                f"ไม่พบใบลดหนี้ {old_billno} ของเจ้าหนี้ {vendor_acctno} ในระบบเก่า — "
                "แก้เลขไม่ได้ กรุณาแจ้งทีมไอที",
            ) from exc
        return row
    stamped = parse_internal_docno_from_remarks(row.get("REMARKS"))
    if stamped and stamped != internal:
        raise HqReceiveError(
            "cn_mismatch",
            f"เลข {old_billno} ในระบบเก่าเป็นของ {stamped} ไม่ใช่ {cn_billno} — "
            "แก้เลขไม่ได้ กรุณาแจ้งทีมไอที",
        )
    assert_return_credit_note_cancelable(row, cn_billno=old_billno, action="rename")
    old = str(row.get("BILLNO") or "").strip()
    acct = str(row.get("ACCTNO") or "").strip()
    _move_pidet_billno(
        conn,
        old_billno=old,
        new_billno=new_billno,
        acctno=acct,
        doc_label="ใบลดหนี้",
        duplicate_code="duplicate_vendor_cn",
    )
    res = conn.execute(
        text(
            """
            UPDATE dbo.PIMAS
            SET BILLNO = :new_bn
            WHERE LTRIM(RTRIM(BILLNO)) = :old_bn
              AND LTRIM(RTRIM(COALESCE(ACCTNO,''))) = :a
            """
        ),
        {"new_bn": new_billno, "old_bn": old, "a": acct},
    )
    if res.rowcount != 1:
        raise HqReceiveError(
            "cn_rename_failed", f"เปลี่ยนเลขที่ใบลดหนี้ {old} → {new_billno} ไม่สำเร็จ"
        )
    return row


def rename_vendor_credit_note(
    *, cn_billno: str, old_billno: str, new_billno: str, vendor_acctno: str
) -> dict[str, Any]:
    """Correct the vendor number of a filled KCCN/7KCCN (``BILLNO`` only, one transaction).

    The row is found by its *current* vendor number and creditor. The KCCN in
    ``REMARKS``, money, stock and the link to the purchase bill are not written.
    """
    if not get_hq_receive_settings().write_enabled:
        return {"status": "dry_run", "dry_run": True}
    try:
        with writer_engine_for_branch("hq").begin() as conn:
            row = _rename_vendor_cn(
                conn,
                cn_billno=cn_billno,
                old_billno=old_billno,
                new_billno=new_billno,
                vendor_acctno=vendor_acctno,
            )
    except HqReceiveError:
        raise
    except (ProgrammingError, DBAPIError) as exc:
        from src.hq_receive.writers.receive_pimas import friendly_sql_error

        hint = transfer_write_permission_hint(exc, branch="hq", tables="PIMAS/PIDET")
        if hint:
            raise HqReceiveError("permission_denied", hint) from exc
        logger.exception("HQ credit-note vendor number rename failed (rolled back)")
        raise HqReceiveError("sql_error", friendly_sql_error(exc)) from exc
    return {"status": "renamed", "dry_run": False, "billdate": row.get("BILLDATE")}


def cancel_return_credit_note(
    conn,
    *,
    cn_billno: str,
    vendor_acctno: str,
    lines: list[dict[str, Any]] | None = None,
    source_billno: str = "",
    action: str = "claim",
    reverse_po: bool = False,
    reopen_po: bool = False,
) -> dict[str, Any]:
    """Soft-cancel a mistaken return CN so the QTYOH2 trigger restores stock.

    Header and PIDET lines are marked ``CANCELED='Y'``. The trigger recomputes
    ``ICMAS.QTYOH2`` from remaining active PIDET rows; this function does not
    add the quantity back itself. Standalone cancel also undoes a return that
    re-opened PO ค้างรับ.
    """
    row = _lock_return_credit_note(
        conn, cn_billno=cn_billno, vendor_acctno=vendor_acctno
    )
    # A prior cancel can succeed in PARTS9 while overlay status stays open.
    # Retry must only finish the overlay — never restore stock, AP, or PO again.
    if action == "cancel" and _cn_flag(row.get("CANCELED")) == "Y":
        if str(row.get("BOOKNO") or "").strip() != BOOKNO or str(
            row.get("BILLTYPE") or ""
        ).strip() != BILLTYPE:
            raise HqReceiveError(
                "cn_shape",
                "เอกสารนี้ไม่ใช่ใบลดหนี้ซื้อ — ยกเลิกใบลดหนี้ไม่ได้",
            )
        row["already_canceled"] = True
        return row
    assert_return_credit_note_cancelable(row, cn_billno=cn_billno, action=action)
    billno = str(row.get("BILLNO") or "").strip()
    acct = str(row.get("ACCTNO") or "").strip()
    pidet = conn.execute(
        text(
            """
            SELECT CONVERT(int, LINE) AS LINE,
                   LTRIM(RTRIM(COALESCE(BCODE,''))) AS BCODE,
                   CONVERT(float, QTY) AS QTY,
                   LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) AS CANCELED
            FROM dbo.PIDET WITH (UPDLOCK, HOLDLOCK)
            WHERE LTRIM(RTRIM(BILLNO)) = :b
              AND LTRIM(RTRIM(COALESCE(ACCTNO,''))) = :a
            """
        ),
        {"b": billno, "a": acct[:10]},
    ).mappings().all()
    stock_lines = [
        ln
        for ln in pidet or ()
        if str(ln.get("BCODE") or "").strip() and _cn_flag(ln.get("CANCELED")) != "Y"
    ]
    if not stock_lines:
        raise HqReceiveError("cn_empty", f"ใบลดหนี้ {billno} ไม่มีรายการสินค้า")
    if all(abs(float(ln.get("QTY") or 0)) <= qty_tolerance() for ln in stock_lines):
        raise HqReceiveError(
            "cn_claim_settlement",
            "ใบลดหนี้นี้ปิดเคลมโดยไม่ตัดสต็อก — "
            + (
                "ยกเลิกใบลดหนี้ไม่ได้"
                if action == "cancel"
                else "เปลี่ยนกลับเป็นเคลมไม่ได้"
            ),
        )
    if reverse_po:
        _restore_return_po(
            conn,
            lines=lines or [],
            source_billno=source_billno,
            reopen_po=reopen_po,
        )
    else:
        _assert_return_po_not_reopened(
            conn,
            lines=lines or [],
            source_billno=source_billno,
        )
    det = conn.execute(
        text(
            """
            UPDATE dbo.PIDET
            SET CANCELED = 'Y'
            WHERE LTRIM(RTRIM(BILLNO)) = :b
              AND LTRIM(RTRIM(COALESCE(ACCTNO,''))) = :a
              AND UPPER(LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,''))))) <> 'Y'
            """
        ),
        {"b": billno, "a": acct[:10]},
    )
    if int(det.rowcount or 0) < 1:
        raise HqReceiveError("cn_cancel_failed", f"ยกเลิกรายการใบลดหนี้ {billno} ไม่สำเร็จ")
    head = conn.execute(
        text(
            """
            UPDATE dbo.PIMAS
            SET CANCELED = 'Y'
            WHERE LTRIM(RTRIM(BILLNO)) = :b
              AND LTRIM(RTRIM(ACCTNO)) = :a
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BOOKNO,'')))) = :book
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :btype
              AND UPPER(LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,''))))) <> 'Y'
            """
        ),
        {"b": billno, "a": acct, "book": BOOKNO, "btype": BILLTYPE},
    )
    if int(head.rowcount or 0) != 1:
        raise HqReceiveError("cn_cancel_failed", f"ยกเลิกใบลดหนี้ {billno} ไม่สำเร็จ")
    return row


def _assert_return_po_not_reopened(
    conn,
    *,
    lines: list[dict[str, Any]],
    source_billno: str,
) -> None:
    """Refuse when this return reopened a PO line that the receipt had closed."""
    source = str(source_billno or "").strip()
    for ln in lines or []:
        iclow_id = ln.get("iclow_id")
        if not iclow_id:
            continue
        try:
            received = float(ln.get("received_qty") or ln.get("qty") or 0)
            bill = float(ln.get("bill_qty") or received or 0)
        except (TypeError, ValueError):
            continue
        # Partial receives leave ICLOW open on purpose. A closed PO that is
        # open again after a full receive means the return reopened ค้างรับ.
        if bill > 0 and received + qty_tolerance() < bill:
            continue
        row = conn.execute(
            text(
                """
                SELECT LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) AS RECEIVED,
                       LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(RCVDNO,'')))) AS RCVDNO,
                       LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) AS CANCELED
                FROM dbo.ICLOW WITH (UPDLOCK, HOLDLOCK)
                WHERE CONVERT(bigint, ID) = :id
                """
            ),
            {"id": int(iclow_id)},
        ).mappings().first()
        if not row or _cn_flag(row.get("CANCELED")) == "Y":
            continue
        if _cn_flag(row.get("RECEIVED")) == "Y":
            continue
        rcvdno = str(row.get("RCVDNO") or "").strip()
        if rcvdno and source and rcvdno != rcvdno_for_billno(source):
            continue
        raise HqReceiveError(
            "cn_po_reopened",
            "ใบคืนนี้เปิดยอดค้างรับ PO แล้ว — เปลี่ยนเป็นเคลมไม่ได้",
        )


def return_po_restore_action(
    line: dict[str, Any],
    iclow_row: dict[str, Any],
    *,
    reopen_po: bool,
    source_billno: str,
) -> str | None:
    """How cancel should undo a return's PO effect: ``reclose``, ``subtract``, or none."""
    iclow_id = line.get("iclow_id")
    if not iclow_id:
        return None
    if _cn_flag(iclow_row.get("CANCELED")) == "Y":
        return None
    try:
        received = float(line.get("received_qty") or line.get("qty") or 0)
        bill = float(line.get("bill_qty") or received or 0)
        qty = float(line.get("qty") or 0)
    except (TypeError, ValueError):
        return None
    if qty <= qty_tolerance():
        return None
    full_receive = not (bill > 0 and received + qty_tolerance() < bill)
    currently_open = _cn_flag(iclow_row.get("RECEIVED")) != "Y"
    rcvdno = str(iclow_row.get("RCVDNO") or "").strip()
    source = str(source_billno or "").strip()
    if rcvdno and source and rcvdno != rcvdno_for_billno(source):
        return None
    if reopen_po:
        if not currently_open:
            return None
        return "reclose" if full_receive else "subtract"
    # Older returns did not store reopen_po. A full receive leaves ICLOW closed
    # unless that return re-opened ค้างรับ.
    if full_receive and currently_open:
        return "reclose"
    return None


def _restore_return_po(
    conn,
    *,
    lines: list[dict[str, Any]],
    source_billno: str,
    reopen_po: bool,
) -> None:
    """Undo ICLOW changes made when the goods return re-opened ค้างรับ."""
    source = str(source_billno or "").strip()
    for ln in lines or []:
        iclow_id = ln.get("iclow_id")
        if not iclow_id:
            continue
        row = conn.execute(
            text(
                """
                SELECT LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) AS RECEIVED,
                       LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(RCVDNO,'')))) AS RCVDNO,
                       LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) AS CANCELED,
                       CONVERT(float, COALESCE(QTY, 0)) AS QTY
                FROM dbo.ICLOW WITH (UPDLOCK, HOLDLOCK)
                WHERE CONVERT(bigint, ID) = :id
                """
            ),
            {"id": int(iclow_id)},
        ).mappings().first()
        if not row:
            continue
        action = return_po_restore_action(
            ln, dict(row), reopen_po=reopen_po, source_billno=source
        )
        if action == "reclose":
            res = conn.execute(
                text(
                    """
                    UPDATE dbo.ICLOW
                    SET RECEIVED = 'Y',
                        RCVDNO = :rcvdno,
                        RCVDDATE = CONVERT(date, GETDATE())
                    WHERE CONVERT(bigint, ID) = :id
                      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) <> 'Y'
                      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'
                    """
                ),
                {"id": int(iclow_id), "rcvdno": rcvdno_for_billno(source) if source else None},
            )
            if int(res.rowcount or 0) != 1:
                raise HqReceiveError(
                    "iclow_conflict",
                    f"ปิดยอดค้างรับ ICLOW {iclow_id} คืนไม่สำเร็จ",
                )
        elif action == "subtract":
            try:
                qty = float(ln.get("qty") or 0)
            except (TypeError, ValueError):
                qty = 0.0
            open_qty = float(row.get("QTY") or 0)
            new_qty = round(open_qty - qty, 4)
            if new_qty < -qty_tolerance():
                raise HqReceiveError(
                    "iclow_conflict",
                    f"คืนยอดค้างรับ ICLOW {iclow_id} ไม่สำเร็จ — จำนวนค้างรับน้อยกว่าจำนวนที่คืน",
                )
            res = conn.execute(
                text(
                    """
                    UPDATE dbo.ICLOW SET QTY = :qty
                    WHERE CONVERT(bigint, ID) = :id
                      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) <> 'Y'
                      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'
                    """
                ),
                {"id": int(iclow_id), "qty": max(0.0, new_qty)},
            )
            if int(res.rowcount or 0) != 1:
                raise HqReceiveError(
                    "iclow_conflict",
                    f"คืนยอดค้างรับ ICLOW {iclow_id} ไม่สำเร็จ",
                )


def cancel_posted_credit_note(
    *,
    cn_billno: str,
    vendor_acctno: str,
    lines: list[dict[str, Any]] | None = None,
    source_billno: str = "",
    reopen_po: bool = False,
    reverse_po: bool = False,
) -> dict[str, Any]:
    """Cancel a posted KCCN/7KCCN in PARTS9. Overlay status is updated by the caller."""
    settings = get_hq_receive_settings()
    if not settings.write_enabled:
        return {
            "status": "dry_run",
            "dry_run": True,
            "cn_billno": cn_billno,
            "write_enabled": False,
        }
    engine = writer_engine_for_branch("hq")
    try:
        with engine.begin() as conn:
            row = cancel_return_credit_note(
                conn,
                cn_billno=cn_billno,
                vendor_acctno=vendor_acctno,
                lines=lines,
                source_billno=source_billno,
                action="cancel",
                reverse_po=reverse_po,
                reopen_po=reopen_po,
            )
    except HqReceiveError:
        raise
    except (ProgrammingError, DBAPIError) as exc:
        from src.hq_receive.writers.receive_pimas import friendly_sql_error

        hint = transfer_write_permission_hint(
            exc, branch="hq", tables="PIMAS/PIDET/ICMAS/ICLOW"
        )
        if hint:
            raise HqReceiveError("permission_denied", hint) from exc
        logger.exception("HQ credit-note cancel PIMAS write failed (rolled back)")
        raise HqReceiveError("sql_error", friendly_sql_error(exc)) from exc
    return {
        "status": "canceled",
        "dry_run": False,
        "cn_billno": cn_billno,
        "pimas": row,
        "write_enabled": True,
    }
