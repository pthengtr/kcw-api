"""Post cash/credit counter sales to PARTS9 SIMAS/SIDET and cut ICMAS.QTYOH2."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from src.counter_sale.books import SaleBook, cashed_for, get_book, jourmode_for
from src.counter_sale.calc import VatMode, bill_totals, line_amount, money, normalize_vat_mode
from src.counter_sale.docno import (
    format_nonvat_billno,
    format_vat_billno,
    nonvat_stem,
    vat_stem,
)
from src.counter_sale.errors import CounterSaleError
from src.counter_sale.units import line_mtp as _resolve_line_mtp
from src.counter_sale.units import stock_units as _stock_units
from src.transfer.writers._engine import (
    _fetch_icmas_row,
    transfer_write_permission_hint,
    writer_engine_for_branch,
)
from src.transfer.writers.iclow_low import ensure_hq_low_stock_iclow


def _line_mtp(product: dict[str, Any], ui: str) -> float:
    """Match POS / Service: UI2 uses MTP2; strip ``*`` before comparing units."""
    return _resolve_line_mtp(ui, product)


def _next_billno(conn, book: SaleBook, when: datetime) -> str:
    if book.vat_kind == "vat":
        stem = vat_stem(book.prefix, when)
        pat = stem + "%"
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
            {"pat": pat, "stem": stem},
        ).mappings().first()
        max_seq = (row or {}).get("max_seq")
        seq = int(max_seq) + 1 if max_seq is not None else 1
        return format_vat_billno(book.prefix, seq, when)

    stem = nonvat_stem(book.prefix, when)
    pat = stem + "%"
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
        {"pat": pat, "stem": stem},
    ).mappings().first()
    max_seq = (row or {}).get("max_seq")
    seq = int(max_seq) + 1 if max_seq is not None else 1
    return format_nonvat_billno(book.prefix, seq, when)


def post_sale(
    *,
    branch: str,
    sale_kind: str,
    vat_mode: VatMode,
    bookno: str | None = None,
    prefix: str | None = None,
    acctno: str,
    acctname: str,
    operator: str,
    lines: list[dict[str, Any]],
    remarks: str = "",
    allow_oversell: bool = False,
    skip_stock: bool = False,
    totals: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not lines:
        raise CounterSaleError("lines", "เพิ่มอย่างน้อย 1 รายการสินค้า")

    vat_kind = normalize_vat_mode(vat_mode)
    book = get_book(
        branch,
        sale_kind=sale_kind,  # type: ignore[arg-type]
        vat_kind=vat_kind,  # type: ignore[arg-type]
        bookno=bookno,
        prefix=prefix,
    )
    if book is None:
        raise CounterSaleError("book", f"ไม่พบสมุดสำหรับ {branch}/{sale_kind}/{vat_kind}")

    prepared: list[dict[str, Any]] = []
    amounts: list[Decimal] = []
    for raw in lines:
        bcode = str(raw.get("bcode") or "").strip()
        qty = float(raw.get("qty") or 0)
        price = money(raw.get("price"))
        if not bcode:
            raise CounterSaleError("lines", "มีรายการที่ไม่มีรหัสสินค้า")
        if qty <= 0:
            raise CounterSaleError("lines", f"จำนวนของ {bcode} ต้องมากกว่า 0")
        if price <= 0:
            raise CounterSaleError("lines", f"ราคาของ {bcode} ต้องมากกว่า 0")
        # Prefer calc amount (precise Ex-VAT × qty) over re-multiplying 2-dp PRICE.
        if raw.get("amount") is not None and raw.get("amount") != "":
            amount = money(raw.get("amount"))
        else:
            amount = line_amount(qty, price)
        if amount <= 0:
            raise CounterSaleError("lines", f"ยอดของ {bcode} ต้องมากกว่า 0")
        amounts.append(amount)
        prepared.append(
            {
                "bcode": bcode,
                "qty": qty,
                "price": price,
                "amount": amount,
                "detail": str(raw.get("detail") or raw.get("descr") or "")[:60],
                "ui": str(raw.get("ui") or "หน่วย")[:10],
                "remark": str(raw.get("remark") or "")[:60],
            }
        )

    # Prefer calc totals (inclusive sell preserved at bill end) over re-deriving
    # tax as before × 7%, which can drift 0.01 on some ISVAT prices (e.g. 130).
    if not (
        totals
        and all(k in totals for k in ("beforetax", "tax", "aftertax", "taxic", "isvat"))
    ):
        totals = bill_totals(amounts, vat_mode=vat_mode)
    aftertax = Decimal(str(totals["aftertax"]))
    jourmode = jourmode_for(book.vat_kind)
    cashed = cashed_for(book.sale_kind)
    taxic = totals["taxic"]
    isvat = totals["isvat"]
    vat_rate = 7 if isvat == "Y" else 0

    engine = writer_engine_for_branch(branch.upper())
    now = datetime.now()
    billdate = now.replace(hour=0, minute=0, second=0, microsecond=0)
    billtime = f"{now.hour:02d}{now.minute:02d}"
    dueamt = float(aftertax) if cashed == "N" else 0.0
    cashamt = float(aftertax) if cashed == "Y" else 0.0

    try:
        with engine.begin() as conn:
            billno = _next_billno(conn, book, now)
            header_remarks = (remarks or "")[:30]
            conn.execute(
                text(
                    """
                    INSERT INTO dbo.SIMAS (
                      JOURMODE, JOURTYPE, JOURDATE, JOURTIME, DEPTNO, BOOKNO,
                      BILLTYPE, BILLDATE, BILLTIME, BILLNO, LINES, TAXIC,
                      DISCOUNT, DEDUCT, BEFORETAX, VAT, TAX, AFTERTAX, EXEMPT, SVCCHG,
                      PAID, CASHED, CASHAMT, CHKAMT, DUEAMT,
                      ACCTNO, ACCTNAME,
                      SALE, REMARKS, POSTED1, POSTED2, CANCELED, DONE
                    ) VALUES (
                      :jourmode, 'SJ', :billdate, :jourtime, '1', :bookno,
                      '1', :billdate, :billtime, :billno, :lines, :taxic,
                      0, 0, :beforetax, :vat, :tax, :aftertax, 0, 0,
                      'N', :cashed, :cashamt, 0, :dueamt,
                      :acctno, :acctname,
                      :sale, :remarks, 'N', 'N', 'N', 'N'
                    )
                    """
                ),
                {
                    "jourmode": jourmode,
                    "bookno": book.bookno,
                    "billdate": billdate,
                    "jourtime": billtime,
                    "billtime": billtime,
                    "billno": billno,
                    "lines": len(prepared),
                    "taxic": taxic,
                    "beforetax": float(totals["beforetax"]),
                    "vat": vat_rate,
                    "tax": float(totals["tax"]),
                    "aftertax": float(aftertax),
                    "cashed": cashed,
                    "cashamt": cashamt,
                    "dueamt": dueamt,
                    "acctno": (acctno or "000")[:15],
                    "acctname": (acctname or "")[:60],
                    "sale": (operator or "")[:15],
                    "remarks": header_remarks,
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
                  :jourmode, 'SJ', :billdate, '1', :billdate, :billno,
                  :line, 1, :bcode, :pcode, :mcode, :detail, 'Y', :location1,
                  1, 'N', :taxic, 'N', :isvat,
                  :qty, :ui, :mtp, :price, 0, :vat_rate, :amount,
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
                    raise CounterSaleError("product", f"ไม่พบ BCODE {line['bcode']} ใน ICMAS")
                ui = (line["ui"] or str(product.get("UI1") or "หน่วย"))[:10]
                mtp = _line_mtp(product, ui)
                stock_qty = _stock_units(line["qty"], mtp)
                on_hand = float(product.get("QTYOH2") or 0)
                if not skip_stock and not allow_oversell and on_hand < stock_qty:
                    raise CounterSaleError(
                        "stock",
                        f"{line['bcode']} สต็อกคงเหลือ {on_hand:g} ไม่พอขาย {line['qty']:g} {ui}",
                        details={"bcode": line["bcode"], "qtyoh": on_hand, "need": stock_qty},
                    )
                detail = line["detail"] or str(product.get("DESCR") or "")
                # Soft-SKU / note: prepend into DETAIL (SIDET has no reliable REMARKS col).
                note = (line.get("remark") or "").strip()
                if note:
                    detail = f"{note} {detail}".strip()[:60]
                else:
                    detail = detail[:60]
                conn.execute(
                    sidet_insert,
                    {
                        "jourmode": jourmode,
                        "billdate": billdate,
                        "billno": billno,
                        "line": i * 10,
                        "bcode": line["bcode"],
                        "pcode": product.get("PCODE") or None,
                        "mcode": product.get("MCODE") or None,
                        "detail": detail,
                        "location1": (str(product.get("LOCATION1") or "")[:10] or None),
                        "taxic": taxic,
                        "isvat": isvat,
                        "qty": line["qty"],
                        "ui": ui,
                        "mtp": mtp,
                        "price": float(line["price"]),
                        "vat_rate": vat_rate,
                        "amount": float(line["amount"]),
                    },
                )
                if not skip_stock:
                    new_qty = on_hand - stock_qty
                    conn.execute(qtyoh2_update, {"qty": new_qty, "bcode": line["bcode"]})
                    if branch.upper() == "HQ":
                        ensure_hq_low_stock_iclow(
                            conn,
                            bcode=line["bcode"],
                            qtyoh=new_qty,
                            on=billdate.date(),
                        )
    except CounterSaleError:
        raise
    except (ProgrammingError, DBAPIError) as exc:
        hint = transfer_write_permission_hint(
            exc, branch=branch.upper(), tables="SIMAS/SIDET/ICMAS/ICLOW"
        )
        if hint:
            raise CounterSaleError("permission_denied", hint) from exc
        raise CounterSaleError("sql_error", str(exc)) from exc

    return {
        "billno": billno,
        "branch": branch.upper(),
        "sale_kind": book.sale_kind,
        "vat_kind": book.vat_kind,
        "bookno": book.bookno,
        "prefix": book.prefix,
        "bill_date": billdate.date().isoformat(),
        "bill_time": billtime,
        "beforetax": float(totals["beforetax"]),
        "tax": float(totals["tax"]),
        "aftertax": float(aftertax),
        "cashed": cashed,
        "acctno": acctno,
        "acctname": acctname,
        "lines": len(prepared),
    }
