from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any, Callable

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from src.online_sale.docno import cntad_prefix, format_cntad
from src.online_sale.errors import OnlineSaleError
from src.online_sale.vat import money, totals_from_amounts
from src.online_sale.writers.tad_simas import _line_mtp, _stock_units
from src.transfer.writers._engine import (
    _fetch_icmas_row,
    transfer_write_permission_hint,
    writer_engine_for_branch,
)
from src.transfer.writers.iclow_low import ensure_hq_low_stock_iclow


def _next_cntad_billno(conn, when: datetime) -> str:
    stem = cntad_prefix(when)
    row = conn.execute(
        text(
            """
            SELECT MAX(
              TRY_CAST(
                SUBSTRING(
                  LTRIM(RTRIM(CONVERT(nvarchar(40), BILLNO))),
                  LEN(:stem) + 1,
                  40
                ) AS int
              )
            ) AS max_seq
            FROM dbo.SIMAS WITH (UPDLOCK, HOLDLOCK)
            WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BILLNO))) LIKE :pat
            """
        ),
        {"pat": stem + "%", "stem": stem},
    ).mappings().first()
    max_seq = (row or {}).get("max_seq")
    try:
        seq = int(max_seq) + 1 if max_seq is not None else 1
    except (TypeError, ValueError):
        seq = 1
    billno = format_cntad(seq, when)
    if len(billno) > 15:
        raise OnlineSaleError("billno", "เลข CNTAD ยาวเกิน 15 ตัวอักษร")
    return billno


def post_cntad(
    *,
    tad_billno: str,
    acctno: str,
    acctname: str,
    remarks: str,
    operator: str,
    lines: list[dict[str, Any]],
    reason: str = "",
) -> dict[str, Any]:
    if not lines:
        raise OnlineSaleError("lines", "เลือกสินค้าที่ต้องการคืนอย่างน้อย 1 รายการ")
    tad = (tad_billno or "").strip().upper()
    if not tad.startswith("TAD"):
        raise OnlineSaleError("tad", "อ้างอิงได้เฉพาะบิล TAD")

    engine = writer_engine_for_branch("HQ")
    now = datetime.now()
    billdate = now.replace(hour=0, minute=0, second=0, microsecond=0)
    billtime = f"{now.hour:02d}{now.minute:02d}"
    jourmode = "1"
    billtype = "2"
    bookno = "7"

    amounts: list = []
    prepared: list[dict[str, Any]] = []
    for raw in lines:
        bcode = str(raw.get("bcode") or "").strip()
        qty = abs(float(raw.get("qty") or 0))
        price = money(raw.get("price"))
        if not bcode or qty <= 0 or price <= 0:
            raise OnlineSaleError("lines", "รายการคืนไม่ครบ (รหัส/จำนวน/ราคา)")
        amount = money(Decimal(str(qty)) * price)
        amounts.append(amount)
        try:
            mtp = float(raw.get("mtp") or 0)
        except (TypeError, ValueError):
            mtp = 0.0
        prepared.append(
            {
                "bcode": bcode,
                "qty": qty,
                "price": price,
                "amount": amount,
                "detail": str(raw.get("detail") or raw.get("descr") or "")[:60],
                "ui": str(raw.get("ui") or "หน่วย")[:10],
                "mtp": mtp,
            }
        )
    # Credit note stores negative money totals
    pos_totals = totals_from_amounts(amounts)
    beforetax = -pos_totals["beforetax"]
    tax = -pos_totals["tax"]
    aftertax = -pos_totals["aftertax"]

    try:
        with engine.begin() as conn:
            billno = _next_cntad_billno(conn, now)
            conn.execute(
                text(
                    """
                    INSERT INTO dbo.SIMAS (
                      JOURMODE, JOURTYPE, JOURDATE, JOURTIME, DEPTNO, BOOKNO,
                      BILLTYPE, BILLDATE, BILLTIME, BILLNO, LINES, TAXIC,
                      DISCOUNT, DEDUCT, BEFORETAX, VAT, TAX, AFTERTAX, EXEMPT, SVCCHG,
                      PAID, CASHED, CASHAMT, CHKAMT, DUEAMT,
                      ACCTNO, ACCTNAME, PO,
                      SALE, REMARKS, POSTED1, POSTED2, CANCELED, DONE
                    ) VALUES (
                      :jourmode, 'SJ', :billdate, :jourtime, '1', :bookno,
                      :billtype, :billdate, :billtime, :billno, :lines, 'Y',
                      0, 0, :beforetax, 7, :tax, :aftertax, 0, 0,
                      'N', 'N', 0, 0, :dueamt,
                      :acctno, :acctname, :po,
                      :sale, :remarks, 'N', 'N', 'N', 'N'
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
                    "lines": len(prepared),
                    "beforetax": float(beforetax),
                    "tax": float(tax),
                    "aftertax": float(aftertax),
                    "dueamt": float(aftertax),
                    "acctno": acctno[:15],
                    "acctname": (acctname or "")[:60],
                    "po": tad[:15],
                    "sale": (operator or "")[:15],
                    "remarks": (remarks or "")[:30],
                },
            )

            sidet_insert = text(
                """
                INSERT INTO dbo.SIDET (
                  JOURMODE, JOURTYPE, JOURDATE, BILLTYPE, BILLDATE, BILLNO,
                  LINE, ITEMNO, BCODE, PCODE, MCODE, DETAIL, WHNUMBER, LOCATION1,
                  STATUS, SERIAL, TAXIC, EXMPT, ISVAT,
                  QTY, UI, MTP, PRICE, XPRICE, VAT, AMOUNT,
                  PAID, DONE, CANCELED
                ) VALUES (
                  :jourmode, 'SJ', :billdate, :billtype, :billdate, :billno,
                  :line, 1, :bcode, :pcode, :mcode, :detail, 'Y', :location1,
                  1, 'N', 'Y', 'N', 'Y',
                  :qty, :ui, :mtp, :price, 0, 0, :amount,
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

            for i, line in enumerate(prepared, start=1):
                product = _fetch_icmas_row(conn, line["bcode"])
                if not product:
                    raise OnlineSaleError("product", f"ไม่พบ BCODE {line['bcode']} ใน ICMAS")
                ui = (line["ui"] or str(product.get("UI1") or "หน่วย"))[:10]
                # Prefer MTP stored on the original TAD line when the client sends it.
                try:
                    raw_mtp = float(line.get("mtp") or 0)
                except (TypeError, ValueError):
                    raw_mtp = 0.0
                mtp = raw_mtp if raw_mtp > 0 else _line_mtp(product, ui)
                stock_qty = _stock_units(line["qty"], mtp)
                on_hand = float(product.get("QTYOH2") or 0)
                detail = line["detail"] or str(product.get("DESCR") or "")[:60]
                conn.execute(
                    sidet_insert,
                    {
                        "jourmode": jourmode,
                        "billdate": billdate,
                        "billtype": billtype,
                        "billno": billno,
                        "line": i * 10,
                        "bcode": line["bcode"],
                        "pcode": product.get("PCODE") or None,
                        "mcode": product.get("MCODE") or None,
                        "detail": detail,
                        "location1": (str(product.get("LOCATION1") or "")[:10] or None),
                        "qty": -line["qty"],
                        "ui": ui,
                        "mtp": mtp,
                        "price": float(line["price"]),
                        "amount": -float(line["amount"]),
                    },
                )
                conn.execute(
                    qtyoh2_update,
                    {"qty": on_hand + stock_qty, "bcode": line["bcode"]},
                )
    except OnlineSaleError:
        raise
    except (ProgrammingError, DBAPIError) as exc:
        hint = transfer_write_permission_hint(
            exc, branch="HQ", tables="SIMAS/SIDET/ICMAS"
        )
        if hint:
            raise OnlineSaleError("permission_denied", hint, status=502) from exc
        raise OnlineSaleError("sql_error", str(exc), status=502) from exc

    return {
        "billno": billno,
        "tad_billno": tad,
        "bill_date": billdate.date().isoformat(),
        "bill_time": billtime,
        "beforetax": float(beforetax),
        "tax": float(tax),
        "aftertax": float(aftertax),
        "reason": reason,
        "lines": len(prepared),
    }


def _flag(value: Any) -> str:
    return str(value or "").strip().upper()


def _amount(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def cntad_cancel_block(row: dict[str, Any]) -> tuple[str, str] | None:
    """Return (code, message) when this credit note must not be cancelled.

    Shared by search (to show or hide the button) and by the writer, which runs
    it again on the locked row.
    """
    if _flag(row.get("canceled")) == "Y":
        return "already_canceled", "ใบลดหนี้นี้ถูกยกเลิกแล้ว"
    noteno = str(row.get("noteno") or "").strip()
    if noteno:
        return "noted", f"วางบิลแล้ว ({noteno})"
    voucno = str(row.get("voucno1") or "").strip() or str(row.get("voucno2") or "").strip()
    if (
        voucno
        or _flag(row.get("paid")) == "Y"
        or _flag(row.get("cashed")) == "Y"
        # Credit-note money is negative, so any non-zero amount counts.
        or abs(_amount(row.get("cashamt"))) > 0.009
        or abs(_amount(row.get("chkamt"))) > 0.009
    ):
        return "paid", "ชำระแล้ว" + (f" ({voucno})" if voucno else "")
    if any(_flag(row.get(k)) == "Y" for k in ("posted1", "posted2", "done")):
        return "period_closed", "ปิดงวดบัญชีแล้ว"

    from src.hq_receive.writers.receive_amend import period_lock_date

    lock = period_lock_date()
    billed = row.get("bill_date")
    if isinstance(billed, datetime):
        billed = billed.date()
    if lock is not None and billed is not None and billed <= lock:
        return "period_closed", f"ปิดงวดบัญชีแล้ว (ล็อกถึง {lock.strftime('%d/%m/%Y')})"
    return None


def cancel_cntad(
    *, billno: str, record: Callable[[dict[str, Any]], None]
) -> dict[str, Any]:
    """Soft-cancel one CNTAD and take its returned stock back out.

    AR is the sum of non-cancelled SIMAS rows, so CANCELED='Y' alone removes the
    credit. The referenced TAD and its receipts are never written.

    ``record`` stores the history row. It runs just before commit so a history
    failure rolls the whole cancel back.
    """
    exact = (billno or "").strip().upper()
    if not exact.startswith("CNTAD"):
        raise OnlineSaleError("bill", "ยกเลิกได้เฉพาะใบลดหนี้ CNTAD")

    engine = writer_engine_for_branch("HQ")
    try:
        with engine.begin() as conn:
            # The update lock is held to commit: a second click waits here, then
            # reads CANCELED='Y' and stops before touching stock.
            header = conn.execute(
                text(
                    """
                    SELECT
                      ID AS id, BILLDATE AS bill_date, BILLTYPE AS billtype,
                      LTRIM(RTRIM(ACCTNO)) AS acctno, LTRIM(RTRIM(PO)) AS po,
                      AFTERTAX AS aftertax, CANCELED AS canceled,
                      NOTENO AS noteno, VOUCNO1 AS voucno1, VOUCNO2 AS voucno2,
                      PAID AS paid, CASHED AS cashed, CASHAMT AS cashamt, CHKAMT AS chkamt,
                      POSTED1 AS posted1, POSTED2 AS posted2, DONE AS done
                    FROM dbo.SIMAS WITH (UPDLOCK, ROWLOCK)
                    WHERE BILLNO = :exact
                    """
                ),
                {"exact": exact},
            ).mappings().all()
            if not header:
                raise OnlineSaleError("bill", f"ไม่พบบิล {exact}", status=404)
            if len(header) > 1 or str(header[0].get("billtype") or "").strip() != "2":
                raise OnlineSaleError(
                    "bill", f"ข้อมูล {exact} ในระบบเก่าไม่ถูกต้อง — แจ้ง Support", status=409
                )
            head = dict(header[0])
            block = cntad_cancel_block(head)
            if block:
                raise OnlineSaleError(
                    block[0], f"ยกเลิก {exact} ไม่ได้ — {block[1]}", status=409
                )

            lines = conn.execute(
                text(
                    """
                    SELECT
                      ID AS id, JOURMODE AS jourmode, LTRIM(RTRIM(BCODE)) AS bcode,
                      QTY AS qty, MTP AS mtp
                    FROM dbo.SIDET WITH (UPDLOCK, ROWLOCK)
                    WHERE BILLNO = :exact
                      AND COALESCE(CANCELED, 'N') <> 'Y'
                    ORDER BY LINE
                    """
                ),
                {"exact": exact},
            ).mappings().all()
            if not lines:
                raise OnlineSaleError("lines", f"{exact} ไม่มีรายการสินค้า", status=409)

            # On-hand = purchases - SUM(SIDET.QTY x MTP). A return line is negative,
            # so dropping it from the ledger moves on-hand by QTY x MTP.
            moves: dict[str, float] = {}
            for line in lines:
                bcode = str(line.get("bcode") or "").strip()
                if not bcode or str(line.get("jourmode") or "").strip() == "0":
                    continue
                units = _amount(line.get("qty")) * (_amount(line.get("mtp")) or 1.0)
                moves[bcode] = moves.get(bcode, 0.0) + units

            stock: list[dict[str, Any]] = []
            for bcode in sorted(moves):
                # Relative update, so a sale posted at the same moment is not lost.
                conn.execute(
                    text(
                        """
                        UPDATE dbo.ICMAS
                        SET QTYOH2 = COALESCE(QTYOH2, 0) + :units
                        WHERE LTRIM(RTRIM(BCODE)) = :bcode
                        """
                    ),
                    {"units": moves[bcode], "bcode": bcode},
                )
                product = _fetch_icmas_row(conn, bcode)
                if not product:
                    raise OnlineSaleError("product", f"ไม่พบ BCODE {bcode} ใน ICMAS")
                after = _amount(product.get("QTYOH2"))
                stock.append(
                    {"bcode": bcode, "before": after - moves[bcode], "after": after}
                )
                ensure_hq_low_stock_iclow(
                    conn, bcode=bcode, qtyoh=after, on=datetime.now().date()
                )

            conn.execute(
                text(
                    """
                    UPDATE dbo.SIDET SET CANCELED = 'Y'
                    WHERE BILLNO = :exact AND COALESCE(CANCELED, 'N') <> 'Y'
                    """
                ),
                {"exact": exact},
            )
            done = conn.execute(
                text(
                    """
                    UPDATE dbo.SIMAS SET CANCELED = 'Y'
                    WHERE ID = :id AND COALESCE(CANCELED, 'N') <> 'Y'
                    """
                ),
                {"id": head["id"]},
            )
            if int(done.rowcount or 0) != 1:
                raise OnlineSaleError("cancel_failed", f"ยกเลิก {exact} ไม่สำเร็จ", status=409)

            result = {
                "billno": exact,
                "tad_billno": str(head.get("po") or "").strip(),
                "acctno": str(head.get("acctno") or "").strip(),
                "aftertax": _amount(head.get("aftertax")),
                "stock": stock,
            }
            record(result)
    except (ProgrammingError, DBAPIError) as exc:
        hint = transfer_write_permission_hint(
            exc, branch="HQ", tables="SIMAS/SIDET/ICMAS/ICLOW"
        )
        if hint:
            raise OnlineSaleError("permission_denied", hint, status=502) from exc
        raise OnlineSaleError("sql_error", str(exc), status=502) from exc
    return result
