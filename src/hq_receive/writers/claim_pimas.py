"""HQ PARTS9 warranty claim stock moves: KCWN/7KCWN out, KCDN/7KCDN replacement in.

Header BEFORETAX/TAX/AFTERTAX stay 0 (AP untouched). PIDET.PRICE copies overlay
purchase unit cost for cost lineage; AMOUNT stays 0. COSTLAST is not updated.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any, Callable

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from src.hq_receive.config import get_hq_receive_settings
from src.hq_receive.docno import dn_prefix, format_dn, format_wn, wn_prefix
from src.hq_receive.guards import HqReceiveError
from src.hq_receive import vendor_tax
from src.hq_receive.legacy_text import (
    ACCTNAME_LEN,
    SALE_LEN,
    clean_text,
    format_pimas_remarks,
    legacy_staff_name,
    parse_internal_docno_from_remarks,
    seq_from_prefixed_docno,
)
from src.hq_receive.rules import qty_tolerance, resolve_line_mtp
from src.hq_receive.writers.credit_note_pimas import receipt_is_vat
from src.transfer.writers._engine import (
    _fetch_icmas_row,
    transfer_write_permission_hint,
    writer_engine_for_branch,
)

logger = logging.getLogger(__name__)

# Claim out (warranty return expecting replacement)
WN_BOOKNO = "3"
WN_BILLTYPE = "2"
# Claim receive (replacement stock-in) — match legacy PARTS9:
# Non-VAT KCDN → book 6; VAT 7KCDN → book 3 (e.g. KCDN6911-002 / 7KCDN6707-002).
DN_BOOKNO_NONVAT = "6"
DN_BOOKNO_VAT = "3"
DN_BILLTYPE = "3"


def dn_bookno(*, is_vat: bool) -> str:
    return DN_BOOKNO_VAT if is_vat else DN_BOOKNO_NONVAT


def plan_goods_claim(
    receipt: dict[str, Any],
    *,
    source_billno: str,
    lines: list[dict[str, Any]],
    reason: str,
) -> dict[str, Any]:
    if not lines:
        raise HqReceiveError("claim_empty", "เลือกรายการและจำนวนที่ต้องการเคลม")
    reason_txt = str(reason or "").strip()
    if not reason_txt:
        raise HqReceiveError("claim_reason", "กรอกเหตุผลการเคลม")
    for ln in lines:
        qty = float(ln.get("qty") or 0)
        if qty <= qty_tolerance():
            raise HqReceiveError("claim_empty", "จำนวนเคลมต้องมากกว่า 0")
        if not str(ln.get("bcode") or "").strip():
            raise HqReceiveError("claim_empty", "รายการเคลมต้องมีรหัสสินค้า")
    is_vat = receipt_is_vat(receipt)
    remark = f"เคลม — {reason_txt}"[:60]
    return {
        "source_pimas_billno": source_billno,
        "is_vat": is_vat,
        "prefix": wn_prefix(is_vat=is_vat),
        "beforetax": 0.0,
        "tax": 0.0,
        "aftertax": 0.0,
        "lines": lines,
        "vendor_acctno": str(receipt.get("vendor_acctno") or "").strip(),
        "vendor_name": receipt.get("vendor_name") or "",
        "kind": "claim",
        "reason": reason_txt,
        "remark_detail": remark,
        "bookno": WN_BOOKNO,
        "billtype": WN_BILLTYPE,
        "qty_sign": -1,
    }


def plan_claim_receive(
    claim: dict[str, Any],
    *,
    lines: list[dict[str, Any]],
) -> dict[str, Any]:
    if not lines:
        raise HqReceiveError("claim_receive_empty", "ระบุจำนวนที่รับของเคลม")
    for ln in lines:
        qty = float(ln.get("qty") or 0)
        if qty <= qty_tolerance():
            raise HqReceiveError("claim_receive_empty", "จำนวนรับของเคลมต้องมากกว่า 0")
        if not str(ln.get("bcode") or "").strip():
            raise HqReceiveError("claim_receive_empty", "รายการรับเคลมต้องมีรหัสสินค้า")
    is_vat = bool(claim.get("is_vat"))
    source = str(claim.get("source_pimas_billno") or "").strip()
    reason = str(claim.get("reason") or "").strip()
    remark = f"รับของเคลม — {claim.get('wn_billno') or ''}"[:60]
    if reason:
        remark = f"รับของเคลม — {reason}"[:60]
    return {
        "source_pimas_billno": source,
        "is_vat": is_vat,
        "prefix": dn_prefix(is_vat=is_vat),
        "beforetax": 0.0,
        "tax": 0.0,
        "aftertax": 0.0,
        "lines": lines,
        "vendor_acctno": str(claim.get("vendor_acctno") or "").strip(),
        "vendor_name": claim.get("vendor_name") or "",
        "kind": "claim_receive",
        "reason": reason or None,
        "remark_detail": remark,
        "bookno": dn_bookno(is_vat=is_vat),
        "billtype": DN_BILLTYPE,
        "qty_sign": 1,
        "wn_billno": claim.get("wn_billno"),
    }


def _max_seq_for_prefix(conn, prefix: str) -> int:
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


def _next_prefixed_billno(
    conn,
    *,
    prefix: str,
    format_fn: Callable[..., str],
    is_vat: bool,
    when: datetime | date | None,
) -> str:
    when = when or datetime.now()
    seq = _max_seq_for_prefix(conn, prefix)
    return format_fn(seq + 1, is_vat=is_vat, when=when)


def next_wn_billno(conn, *, is_vat: bool, when: datetime | date | None = None) -> str:
    return _next_prefixed_billno(
        conn,
        prefix=wn_prefix(is_vat=is_vat, when=when),
        format_fn=format_wn,
        is_vat=is_vat,
        when=when,
    )


def next_dn_billno(conn, *, is_vat: bool, when: datetime | date | None = None) -> str:
    return _next_prefixed_billno(
        conn,
        prefix=dn_prefix(is_vat=is_vat, when=when),
        format_fn=format_dn,
        is_vat=is_vat,
        when=when,
    )


def _locked_qtyoh2(conn, bcode: str) -> float:
    row = conn.execute(
        text(
            """
            SELECT CONVERT(float, COALESCE(QTYOH2,0)) AS QTYOH2
            FROM dbo.ICMAS WITH (UPDLOCK, ROWLOCK)
            WHERE LTRIM(RTRIM(BCODE)) = :bcode
            """
        ),
        {"bcode": bcode},
    ).mappings().first()
    if not row:
        raise HqReceiveError("missing_icmas", f"ไม่พบรหัส {bcode} ใน ICMAS")
    return float(row.get("QTYOH2") or 0)


def insert_zero_money_stock_bill(
    conn,
    plan: dict[str, Any],
    *,
    operator: str,
    billdate: datetime,
    billtime: str,
    allocate_billno: Callable[..., str],
) -> str:
    """Insert zero-AP PIMAS/PIDET stock move. Returns allocated BILLNO."""
    acctno = str(plan.get("vendor_acctno") or "").strip()
    if not acctno:
        raise HqReceiveError("missing_vendor", "ยังไม่ได้เลือกเจ้าหนี้สำหรับบิลเคลม")
    lines = plan.get("lines") or []
    if not lines:
        raise HqReceiveError("claim_empty", "ไม่มีรายการสำหรับบิลเคลม")
    detail_txt = str(plan.get("remark_detail") or "เคลม").strip()[:60] or "เคลม"
    bookno = str(plan.get("bookno") or WN_BOOKNO)
    billtype = str(plan.get("billtype") or WN_BILLTYPE)
    qty_sign = int(plan.get("qty_sign") or -1)
    if qty_sign not in (-1, 1):
        raise HqReceiveError("claim_sign", "ทิศทางสต็อกเคลมไม่ถูกต้อง")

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
            raise HqReceiveError("missing_icmas", f"ไม่พบรหัส {bcode} ใน ICMAS (เคลม)")

    is_vat = bool(plan.get("is_vat"))
    billno = allocate_billno(conn, is_vat=is_vat, when=billdate)
    source = str(plan.get("source_pimas_billno") or "")[:15]
    # Stamp internal KCWN/KCDN into REMARKS (like purchase KBN / return KCCN)
    # so BILLNO can later become the vendor DN/CN without losing the KCW id.
    # NOTENO stays null for pay-notes.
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
              0, 0, 0, :vat, 0, 0, 0, 0,
              'N', 'N', 0, 0, 0,
              :acctno, :acctname, {taxc["vals"]}:po, :sale, :re, NULL, :remarks,
              'N', 'N', 'N', 'N'
            )
            """
        ),
        {
            "jourmode": jourmode,
            "bookno": bookno,
            "billdate": billdate,
            "jourtime": billtime,
            "billtime": billtime,
            "billtype": billtype,
            "billno": billno,
            "lines": len(lines),
            "vat": vat_flag,
            "acctno": acctno,
            "acctname": taxc["acctname"],
            **taxc["params"],
            "po": source or None,
            "sale": legacy_staff_name(operator, SALE_LEN),
            "re": "ตัด30"[:10],
            "remarks": remarks,
        },
    )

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
        qty_pos = abs(float(line.get("qty") or 0))
        cost = float(line.get("cost") or line.get("unit_cost") or 0)
        product = _fetch_icmas_row(conn, bcode) or {}
        ui = (line.get("ui") or product.get("UI1") or "")[:10]
        mtp = resolve_line_mtp({**line, "ui": ui}, product)
        price = round(cost * mtp, 4) if mtp > 1 else cost
        qty = qty_sign * qty_pos
        stock_delta = qty * mtp
        before = _locked_qtyoh2(conn, bcode)
        new_qty = before + stock_delta
        if qty_sign < 0 and new_qty < -1e-9:
            raise HqReceiveError(
                "stock_insufficient",
                f"สต็อก {bcode} ไม่พอสำหรับเคลม (คงเหลือ {before:.4f})",
            )
        conn.execute(
            pidet_insert,
            {
                "jourmode": jourmode,
                "billdate": billdate,
                "billtype": billtype,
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
                "vat": 0.0,
                "amount": 0.0,
                "acctno": vendor_acct,
            },
        )
        conn.execute(qtyoh2_update, {"qty": new_qty, "bcode": bcode})

    conn.execute(
        pidet_insert,
        {
            "jourmode": jourmode,
            "billdate": billdate,
            "billtype": billtype,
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


def post_goods_claim(
    receipt: dict[str, Any],
    *,
    lines: list[dict[str, Any]],
    reason: str,
    operator: str,
) -> dict[str, Any]:
    """Cut stock + create KCWN/7KCWN (zero AP) referencing the original purchase BILLNO."""
    source = str(receipt.get("pimas_billno") or receipt.get("kcw_billno") or "").strip()
    if not source or source.startswith("("):
        raise HqReceiveError("missing_bn", "บิลนี้ยังไม่มีเลข BN ในระบบเก่า — เคลมไม่ได้")
    plan = plan_goods_claim(
        receipt, source_billno=source, lines=lines, reason=reason
    )
    settings = get_hq_receive_settings()
    if not settings.write_enabled:
        return {
            "status": "dry_run",
            "dry_run": True,
            "wn_billno": (plan.get("prefix") or "") + "…",
            "claim": plan,
            "source_pimas_billno": source,
            "write_enabled": False,
        }

    now = datetime.now()
    billtime = now.strftime("%H:%M")
    engine = writer_engine_for_branch("hq")
    try:
        with engine.begin() as conn:
            wn_billno = insert_zero_money_stock_bill(
                conn,
                plan,
                operator=operator,
                billdate=now,
                billtime=billtime,
                allocate_billno=next_wn_billno,
            )
    except HqReceiveError:
        raise
    except (ProgrammingError, DBAPIError) as exc:
        from src.hq_receive.writers.receive_pimas import friendly_sql_error

        hint = transfer_write_permission_hint(exc, branch="hq", tables="PIMAS/PIDET/ICMAS")
        if hint:
            raise HqReceiveError("permission_denied", hint) from exc
        logger.exception("HQ goods claim PIMAS write failed (rolled back)")
        raise HqReceiveError("sql_error", friendly_sql_error(exc)) from exc

    plan = {**plan, "wn_billno": wn_billno}
    return {
        "status": "claimed",
        "dry_run": False,
        "wn_billno": wn_billno,
        "claim": plan,
        "source_pimas_billno": source,
        "write_enabled": True,
    }


def convert_return_credit_to_claim(
    receipt: dict[str, Any],
    *,
    cn_billno: str,
    lines: list[dict[str, Any]],
    reason: str,
    operator: str,
    vendor_acctno: str = "",
) -> dict[str, Any]:
    """Cancel a mistaken return CN, then post the claim in the same transaction.

    Cancel restores the stock the return cut. The new KCWN cuts it again, so
    on-hand stays where it was and AP credit from the return is removed.
    """
    from src.hq_receive.writers.credit_note_pimas import cancel_return_credit_note

    source = str(receipt.get("pimas_billno") or receipt.get("kcw_billno") or "").strip()
    if not source or source.startswith("("):
        raise HqReceiveError("missing_bn", "บิลนี้ยังไม่มีเลข BN ในระบบเก่า — เปลี่ยนเป็นเคลมไม่ได้")
    plan = plan_goods_claim(
        receipt, source_billno=source, lines=lines, reason=reason
    )
    settings = get_hq_receive_settings()
    if not settings.write_enabled:
        return {
            "status": "dry_run",
            "dry_run": True,
            "wn_billno": (plan.get("prefix") or "") + "…",
            "claim": plan,
            "cn_billno": cn_billno,
            "source_pimas_billno": source,
            "write_enabled": False,
        }

    now = datetime.now()
    billtime = now.strftime("%H:%M")
    engine = writer_engine_for_branch("hq")
    acct = str(vendor_acctno or receipt.get("vendor_acctno") or "").strip()
    try:
        with engine.begin() as conn:
            cancel_return_credit_note(
                conn,
                cn_billno=cn_billno,
                vendor_acctno=acct,
                lines=lines,
                source_billno=source,
            )
            wn_billno = insert_zero_money_stock_bill(
                conn,
                plan,
                operator=operator,
                billdate=now,
                billtime=billtime,
                allocate_billno=next_wn_billno,
            )
    except HqReceiveError:
        raise
    except (ProgrammingError, DBAPIError) as exc:
        from src.hq_receive.writers.receive_pimas import friendly_sql_error

        hint = transfer_write_permission_hint(exc, branch="hq", tables="PIMAS/PIDET/ICMAS/ICLOW")
        if hint:
            raise HqReceiveError("permission_denied", hint) from exc
        logger.exception("HQ return-to-claim PIMAS write failed (rolled back)")
        raise HqReceiveError("sql_error", friendly_sql_error(exc)) from exc

    plan = {**plan, "wn_billno": wn_billno}
    return {
        "status": "claimed",
        "dry_run": False,
        "wn_billno": wn_billno,
        "claim": plan,
        "cn_billno": cn_billno,
        "source_pimas_billno": source,
        "write_enabled": True,
    }


def post_claim_receive(
    claim: dict[str, Any],
    *,
    lines: list[dict[str, Any]],
    operator: str,
) -> dict[str, Any]:
    """Add stock + create KCDN/7KCDN (zero AP) for open claim lines (same SKU)."""
    plan = plan_claim_receive(claim, lines=lines)
    settings = get_hq_receive_settings()
    if not settings.write_enabled:
        return {
            "status": "dry_run",
            "dry_run": True,
            "dn_billno": (plan.get("prefix") or "") + "…",
            "receive": plan,
            "wn_billno": claim.get("wn_billno"),
            "write_enabled": False,
        }

    now = datetime.now()
    billtime = now.strftime("%H:%M")
    engine = writer_engine_for_branch("hq")
    try:
        with engine.begin() as conn:
            dn_billno = insert_zero_money_stock_bill(
                conn,
                plan,
                operator=operator,
                billdate=now,
                billtime=billtime,
                allocate_billno=next_dn_billno,
            )
    except HqReceiveError:
        raise
    except (ProgrammingError, DBAPIError) as exc:
        from src.hq_receive.writers.receive_pimas import friendly_sql_error

        hint = transfer_write_permission_hint(exc, branch="hq", tables="PIMAS/PIDET/ICMAS")
        if hint:
            raise HqReceiveError("permission_denied", hint) from exc
        logger.exception("HQ claim receive PIMAS write failed (rolled back)")
        raise HqReceiveError("sql_error", friendly_sql_error(exc)) from exc

    plan = {**plan, "dn_billno": dn_billno}
    return {
        "status": "received",
        "dry_run": False,
        "dn_billno": dn_billno,
        "receive": plan,
        "wn_billno": claim.get("wn_billno"),
        "write_enabled": True,
    }
