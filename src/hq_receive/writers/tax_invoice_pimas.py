"""Post tax-invoice match as PARTS9 JOURMODE=0 VAT documentary (no stock bump).

See docs/hq-receive-gr-jm0.md. Linked from delivery-note GR bills (JOURMODE=2).
"""

from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from src.hq_receive.config import get_hq_receive_settings
from src.hq_receive.guards import HqReceiveError
from src.hq_receive import vendor_tax
from src.hq_receive.legacy_text import (
    ACCTNAME_LEN,
    PO_LEN,
    RE_LEN,
    SALE_LEN,
    clean_text,
    clean_vendor_billno,
    legacy_staff_name,
    remarks_with_tax_id,
)
from src.hq_receive.writers.receive_pimas import (
    BILLTYPE,
    BOOKNO_CREDIT,
    friendly_sql_error,
    sql_error_reason,
    stamp_icmas_isvat_after_tax_match,
)
from src.transfer.writers._engine import (
    _fetch_icmas_row,
    transfer_write_permission_hint,
    writer_engine_for_branch,
)

logger = logging.getLogger(__name__)

JM0 = "0"


def plan_tax_invoice_jm0(
    *,
    vendor_acctno: str,
    vendor_name: str,
    tax_inv_no: str,
    tax_inv_date: str | None,
    doc_base: float,
    doc_vat: float,
    doc_net: float,
    source_gr_billno: str,
    lines: list[dict[str, Any]],
    source_gr_billnos: list[str] | None = None,
) -> dict[str, Any]:
    billno = clean_vendor_billno(tax_inv_no)
    if not billno:
        raise HqReceiveError("missing_tax_inv", "กรอกเลขที่ใบกำกับภาษี")
    if not lines:
        raise HqReceiveError("missing_lines", "ไม่มีรายการสินค้าสำหรับใบกำกับภาษี")
    for ln in lines:
        qty = float(ln.get("qty") or 0)
        if qty <= 0:
            raise HqReceiveError("bad_qty", f"จำนวนใบกำกับต้องมากกว่า 0 ({ln.get('bcode')})")
    return {
        "vendor_acctno": str(vendor_acctno or "").strip(),
        "vendor_name": vendor_name or "",
        "tax_inv_no": billno,
        "tax_inv_date": (tax_inv_date or "")[:10] or None,
        "beforetax": round(float(doc_base or 0), 2),
        "tax": round(float(doc_vat or 0), 2),
        "aftertax": round(float(doc_net or 0), 2),
        "source_gr_billno": clean_text(source_gr_billno, PO_LEN),
        "source_gr_billnos": [
            clean_text(bn, PO_LEN)
            for bn in (source_gr_billnos or [source_gr_billno])
            if clean_text(bn, PO_LEN)
        ],
        "lines": lines,
    }


def _assert_sources_carry_no_vat(conn, gr_billnos: list[str]) -> None:
    """Refuse when a source bill already claims VAT — JM0 would claim it again."""
    if not gr_billnos:
        return
    rows = conn.execute(
        text(
            """
            SELECT LTRIM(RTRIM(BILLNO)) AS BILLNO
            FROM dbo.PIMAS WITH (UPDLOCK, HOLDLOCK)
            WHERE LTRIM(RTRIM(BILLNO)) IN :bns
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :bt
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'
              AND (
                    LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(JOURMODE,'')))) = '1'
                 OR CONVERT(float, COALESCE(TAX, 0)) > 0
              )
            """
        ).bindparams(bindparam("bns", expanding=True)),
        {"bns": gr_billnos, "bt": BILLTYPE},
    ).mappings().all()
    if rows:
        names = ", ".join(str(r["BILLNO"]) for r in rows)
        raise HqReceiveError(
            "source_has_vat",
            f"บิล {names} ลงภาษีซื้อในระบบเก่าแล้ว — จับคู่ซ้ำจะทำให้ภาษีซื้อซ้ำ "
            "(ปลดล็อกแก้เป็นบิลรอใบกำกับภาษีก่อน)",
        )


def _vendor_jm0(
    conn,
    *,
    vendor_acctno: str,
    tax_inv_no: str,
    gr_billnos: list[str],
    bcodes: list[str],
) -> list[dict[str, Any]]:
    """Tax invoices this app posted for the vendor that may cover the given GR bills.

    PARTS9 keeps only the first GR in ``PO``; ``REMARKS`` ends with ``+N`` when the
    invoice covers N more. Those are matched by a shared product code.
    """
    rows = conn.execute(
        text(
            """
            SELECT LTRIM(RTRIM(h.BILLNO)) AS BILLNO, h.BILLDATE,
                   CONVERT(float, COALESCE(h.BEFORETAX, 0)) AS BEFORETAX,
                   CONVERT(float, COALESCE(h.TAX, 0)) AS TAX,
                   CONVERT(float, COALESCE(h.AFTERTAX, 0)) AS AFTERTAX,
                   LTRIM(RTRIM(COALESCE(h.PO, ''))) AS PO,
                   LTRIM(RTRIM(COALESCE(h.REMARKS, ''))) AS REMARKS,
                   LTRIM(RTRIM(COALESCE(d.BCODE, ''))) AS BCODE,
                   CONVERT(float, COALESCE(d.QTY, 0)) AS QTY
            FROM dbo.PIMAS h
            LEFT JOIN dbo.PIDET d
              ON LTRIM(RTRIM(d.BILLNO)) = LTRIM(RTRIM(h.BILLNO))
             AND d.BILLDATE = h.BILLDATE
             AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(d.JOURMODE,'')))) = :jm0
             AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(d.CANCELED,'')))) <> 'Y'
            WHERE LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(h.JOURMODE,'')))) = :jm0
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(h.BILLTYPE,'')))) = :bt
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(h.CANCELED,'')))) <> 'Y'
              AND LTRIM(RTRIM(h.ACCTNO)) = :acctno
              AND h.REMARKS LIKE 'JM0 GR%'
            """
        ),
        {"jm0": JM0, "bt": BILLTYPE, "acctno": str(vendor_acctno or "").strip()},
    ).mappings().all()
    found: dict[str, dict[str, Any]] = {}
    for r in rows:
        more = re.search(r"\+(\d+)(?:##|$)", str(r["REMARKS"]))
        doc = found.setdefault(
            str(r["BILLNO"]),
            {
                "billno": str(r["BILLNO"]),
                "tax_inv_date": r["BILLDATE"].strftime("%Y-%m-%d") if r["BILLDATE"] else None,
                "beforetax": round(float(r["BEFORETAX"]), 2),
                "tax": round(float(r["TAX"]), 2),
                "aftertax": round(float(r["AFTERTAX"]), 2),
                "po": str(r["PO"]),
                "more_grs": int(more.group(1)) if more else 0,
                "qty_by_bcode": {},
            },
        )
        if r["BCODE"]:
            qty = doc["qty_by_bcode"]
            qty[r["BCODE"]] = qty.get(r["BCODE"], 0.0) + float(r["QTY"])
    codes = {str(b or "").strip() for b in bcodes}
    return [
        d
        for d in found.values()
        if d["billno"] == tax_inv_no
        or d["po"] in gr_billnos
        or (d["more_grs"] and codes & set(d["qty_by_bcode"]))
    ]


def find_vendor_jm0(
    *, vendor_acctno: str, tax_inv_no: str, gr_billnos: list[str], bcodes: list[str]
) -> list[dict[str, Any]]:
    """Read-only ``_vendor_jm0``; empty while PARTS9 writes are off."""
    if not get_hq_receive_settings().write_enabled:
        return []
    try:
        with writer_engine_for_branch("hq").connect() as conn:
            return _vendor_jm0(
                conn,
                vendor_acctno=vendor_acctno,
                tax_inv_no=tax_inv_no,
                gr_billnos=gr_billnos,
                bcodes=bcodes,
            )
    except Exception as exc:
        logger.error("JM0 lookup failed vendor=%s: %s", vendor_acctno, exc)
        raise HqReceiveError(
            "parts9_read_failed",
            "ตรวจใบกำกับในระบบเก่าไม่ได้ — ยังไม่บันทึกอะไร กรุณากดบันทึกใหม่อีกครั้ง",
        ) from exc


def post_tax_invoice_jm0(
    plan: dict[str, Any],
    *,
    operator: str,
) -> dict[str, Any]:
    """Insert JOURMODE=0 PIMAS/PIDET. Does not touch ICMAS.QTYOH2 or ICLOW.

    Product ``ICMAS.ISVAT`` becomes Y when the matched GR is still the latest
    stock purchase. Stock quantity stays on the GR.
    """
    settings = get_hq_receive_settings()
    if not settings.write_enabled:
        return {
            **plan,
            "status": "dry_run",
            "pimas_billno": plan.get("tax_inv_no"),
            "message": "HQ_RECEIVE_PIMAS_WRITE_ENABLED ยังปิด — ยังไม่เขียน PARTS9 JOURMODE=0",
        }

    engine = writer_engine_for_branch("hq")
    now = datetime.now()
    billdate = now.replace(hour=0, minute=0, second=0, microsecond=0)
    raw_date = plan.get("tax_inv_date")
    if raw_date:
        try:
            billdate = datetime.strptime(str(raw_date)[:10], "%Y-%m-%d")
        except ValueError:
            pass
    billtime = f"{now.hour:02d}{now.minute:02d}"
    billno = clean_vendor_billno(plan.get("tax_inv_no"))
    acctno = str(plan.get("vendor_acctno") or "").strip()
    acctname = clean_text(plan.get("vendor_name"), ACCTNAME_LEN)
    po_field = clean_text(plan.get("source_gr_billno"), PO_LEN) or None
    sale_name = legacy_staff_name(operator, SALE_LEN)
    re_name = legacy_staff_name(operator, RE_LEN)
    before = float(plan.get("beforetax") or 0)
    tax = float(plan.get("tax") or 0)
    after = float(plan.get("aftertax") or 0)
    lines = list(plan.get("lines") or [])

    try:
        with engine.begin() as conn:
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

            dup = conn.execute(
                text(
                    """
                    SELECT TOP 1 LTRIM(RTRIM(BILLNO)) AS BILLNO
                    FROM dbo.PIMAS WITH (UPDLOCK, HOLDLOCK)
                    WHERE LTRIM(RTRIM(BILLNO)) = :n
                      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'
                    """
                ),
                {"n": billno},
            ).mappings().first()
            if dup:
                raise HqReceiveError(
                    "duplicate_tax_inv",
                    f"เลขที่ใบกำกับ {billno} มีในระบบเก่าแล้ว — ไม่บันทึกซ้ำ",
                )

            _assert_sources_carry_no_vat(conn, list(plan.get("source_gr_billnos") or []))
            # The source rows are locked now, so an invoice posted since the caller's
            # check is visible here.
            for other in _vendor_jm0(
                conn,
                vendor_acctno=acctno,
                tax_inv_no=billno,
                gr_billnos=list(plan.get("source_gr_billnos") or []),
                bcodes=[str(ln.get("bcode") or "") for ln in lines],
            ):
                if other["billno"] not in (plan.get("known_jm0") or []):
                    raise HqReceiveError(
                        "tax_inv_concurrent",
                        f"มีการบันทึกใบกำกับ {other['billno']} ของใบส่งของชุดนี้เข้ามาพร้อมกัน — "
                        "ยังไม่บันทึกใบนี้ กรุณาโหลดหน้ารอจัดการใหม่แล้วตรวจอีกครั้ง",
                    )

            for ln in lines:
                bcode = str(ln.get("bcode") or "").strip()
                if not bcode or not _fetch_icmas_row(conn, bcode):
                    raise HqReceiveError("missing_icmas", f"ไม่พบรหัส {bcode} ใน ICMAS")

            more = len(plan.get("source_gr_billnos") or []) - 1
            remarks = clean_text(
                f"JM0 GR {po_field or ''}".strip() + (f" +{more}" if more > 0 else ""), 30
            )
            tax_identity = vendor_tax.load_tax_identity(conn, acctno)
            taxc = vendor_tax.pimas_tax_columns(tax_identity, acctname)
            if tax_identity.get("tax_id"):
                # The first GR is already in PO; keep only the marker and +N.
                remarks = remarks_with_tax_id(
                    "JM0 GR" + (f" +{more}" if more > 0 else ""), tax_identity["tax_id"]
                )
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
                      0, 0, :beforetax, 7.0, :tax, :aftertax, 0, 0,
                      'Y', 'N', 0, 0, 0,
                      :acctno, :acctname, {taxc["vals"]}:po, :sale, :re, NULL, :remarks,
                      'N', 'N', 'N', 'N'
                    )
                    """
                ),
                {
                    "jourmode": JM0,
                    "bookno": BOOKNO_CREDIT,
                    "billdate": billdate,
                    "jourtime": billtime,
                    "billtime": billtime,
                    "billtype": BILLTYPE,
                    "billno": billno,
                    "lines": len(lines),
                    "beforetax": before,
                    "tax": tax,
                    "aftertax": after,
                    "acctno": acctno,
                    "acctname": taxc["acctname"],
                    **taxc["params"],
                    "po": po_field,
                    "sale": sale_name,
                    "re": re_name,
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
                  1, 'N', 'N', 'N', 'Y',
                  :qty, :ui, :mtp, :price, :xprice, 7.0, :amount, :acctno,
                  'Y', 'N', 'N'
                )
                """
            )
            for i, ln in enumerate(lines, start=1):
                bcode = str(ln.get("bcode") or "").strip()
                product = _fetch_icmas_row(conn, bcode) or {}
                qty = float(ln.get("qty") or 0)
                price = float(ln.get("price") or ln.get("cost") or 0)
                amount = float(ln.get("amount") or 0)
                if amount <= 0 and qty > 0:
                    amount = round(qty * price, 2)
                ui = str(ln.get("ui") or product.get("UI1") or "หน่วย")[:10] or "หน่วย"
                mtp = float(ln.get("mtp") or 1) or 1.0
                conn.execute(
                    pidet_insert,
                    {
                        "jourmode": JM0,
                        "billdate": billdate,
                        "billtype": BILLTYPE,
                        "billno": billno,
                        "line": i * 10,
                        "bcode": bcode,
                        "pcode": product.get("PCODE") or None,
                        "mcode": product.get("MCODE") or None,
                        "detail": (ln.get("descr") or "")[:60],
                        "location1": str(product.get("LOCATION1") or "")[:10] or None,
                        "qty": qty,
                        "ui": ui,
                        "mtp": mtp,
                        "price": price,
                        "xprice": price,
                        "amount": amount,
                        "acctno": vendor_acct,
                    },
                )
            gr_billnos = {
                str(bn or "").strip()
                for bn in (plan.get("source_gr_billnos") or [plan.get("source_gr_billno")])
                if str(bn or "").strip()
            }
            seen_bcodes: set[str] = set()
            for ln in lines:
                bcode = str(ln.get("bcode") or "").strip()
                if not bcode or bcode in seen_bcodes:
                    continue
                seen_bcodes.add(bcode)
                stamp_icmas_isvat_after_tax_match(conn, bcode=bcode, gr_billnos=gr_billnos)
    except HqReceiveError:
        raise
    except (ProgrammingError, DBAPIError) as exc:
        # Staff see a short Thai message; keep the SQL Server cause for support.
        logger.error("JM0 post failed billno=%s billdate=%s: %s", billno, billdate, exc.orig)
        hint = transfer_write_permission_hint(exc, branch="hq", tables="PIMAS/PIDET/ICMAS")
        if hint:
            raise HqReceiveError("permission_denied", hint) from exc
        raise HqReceiveError("parts9_write_failed", friendly_sql_error(exc)) from exc
    except Exception as exc:
        raise HqReceiveError(
            "parts9_write_failed",
            f"บันทึกใบกำกับ JOURMODE=0 ไม่สำเร็จ: {sql_error_reason(exc)}",
        ) from exc

    return {
        **plan,
        "status": "posted",
        "pimas_billno": billno,
        "jourmode": JM0,
        "tax_identity": tax_identity,
        "warnings": vendor_tax.tax_warnings(tax_identity),
    }
