"""Write vendor purchase receive into HQ PARTS9 PIMAS/PIDET and stamp ICLOW.

Flag-gated via HQ_RECEIVE_PIMAS_WRITE_ENABLED. When off, returns a dry-run plan.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from src.hq_receive.calc import icmas_purchase_costs, resolve_bill_unit_price
from src.hq_receive.config import get_hq_receive_settings
from src.hq_receive.docno import bn_prefix, format_bn
from src.hq_receive.guards import HqReceiveError
from src.hq_receive import vendor_tax
from src.hq_receive.legacy_text import (
    ACCTNAME_LEN,
    PO_LEN,
    RE_LEN,
    SALE_LEN,
    clean_text,
    clean_vendor_billno,
    format_pimas_remarks,
    legacy_staff_name,
    rcvdno_for_billno,
)
from src.hq_receive.rules import (
    VARIANCE_CREDIT_NOTE,
    VARIANCE_WAIT_REST,
    assert_confirmable,
    line_po_consumed_qty,
    line_received_qty,
    line_stock_qty,
    qty_tolerance,
    resolve_line_mtp,
)
from src.hq_receive.writers.credit_note_pimas import insert_credit_note, plan_credit_note
from src.transfer.writers._engine import (
    _fetch_icmas_row,
    transfer_write_permission_hint,
    writer_engine_for_branch,
)

logger = logging.getLogger(__name__)

BOOKNO_CREDIT = "1"
BOOKNO_CASH = "2"
BILLTYPE = "1"  # purchase invoice style used by live BN bills


def sql_error_reason(exc: BaseException) -> str:
    """Staff-readable cause of a failed PARTS9 write (no raw SQL text)."""
    raw = str(exc)
    if "8152" in raw or "truncated" in raw.lower():
        return (
            "ข้อมูลบางช่อง (ชื่อผู้ใช้ ชื่อเจ้าหนี้ หรือเลขที่บิล) ยาวเกินหรือมีอักขระพิเศษที่ระบบเก่าไม่รองรับ"
        )
    if "2627" in raw or "2601" in raw or "duplicate key" in raw.lower():
        return "เลขที่เอกสารซ้ำกับที่มีอยู่แล้วในระบบเก่า"
    if "1205" in raw or "deadlock" in raw.lower() or "timeout" in raw.lower():
        return "ระบบเก่าไม่ว่างชั่วคราว"
    return "ระบบเก่าไม่ยอมรับข้อมูล"


def friendly_sql_error(exc: BaseException) -> str:
    """Staff-readable message for a failed PARTS9 write (no raw SQL text)."""
    return (
        f"บันทึกรับสินค้าเข้าระบบเก่าไม่สำเร็จ: {sql_error_reason(exc)}. "
        "ยังไม่มีการบันทึกใดๆ (ไม่เกิดบิล ไม่ตัดยอด PO ไม่เพิ่มสต็อก) "
        "สามารถกดยืนยันใหม่ได้ หากยังไม่ได้ให้แจ้งทีมไอที"
    )


def _pimas_by_billno(
    conn, vendor_doc: str, *, lock: bool = False, acctno: str = ""
) -> dict[str, Any] | None:
    hint = "WITH (UPDLOCK, HOLDLOCK)" if lock else "WITH (NOLOCK)"
    acct = str(acctno or "").strip()
    acct_sql = " AND LTRIM(RTRIM(ACCTNO)) = :a" if acct else ""
    params: dict[str, Any] = {"n": vendor_doc, "bt": BILLTYPE}
    if acct:
        params["a"] = acct
    top = "" if acct else "TOP 1 "
    result = conn.execute(
        text(
            f"""
            SELECT {top}LTRIM(RTRIM(BILLNO)) AS BILLNO,
                   LTRIM(RTRIM(ACCTNO)) AS ACCTNO,
                   AFTERTAX, BILLDATE
            FROM dbo.PIMAS {hint}
            WHERE LTRIM(RTRIM(BILLNO)) = :n
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :bt
              {acct_sql}
            """
        ),
        params,
    ).mappings()
    if not acct:
        # Post-time duplicate check: any live BILLNO collision still blocks the insert.
        row = result.first()
        return dict(row) if row else None
    found = [dict(r) for r in result.all()]
    if not found:
        return None
    # Same creditor reused the invoice number — do not guess which bill this is.
    if len(found) > 1:
        return None
    return found[0]


def _pimas_by_legacy_noteno(
    conn, acctno: str, vendor_doc: str, billdate: datetime, *, lock: bool = False
) -> dict[str, Any] | None:
    hint = "WITH (UPDLOCK, HOLDLOCK)" if lock else "WITH (NOLOCK)"
    row = conn.execute(
        text(
            f"""
            SELECT TOP 1 LTRIM(RTRIM(BILLNO)) AS BILLNO,
                   LTRIM(RTRIM(ACCTNO)) AS ACCTNO,
                   AFTERTAX, BILLDATE
            FROM dbo.PIMAS {hint}
            WHERE LTRIM(RTRIM(ACCTNO)) = :a
              AND LTRIM(RTRIM(COALESCE(NOTENO,''))) = :n
              AND BILLDATE = :d
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :bt
            """
        ),
        {"a": acctno, "n": vendor_doc, "d": billdate, "bt": BILLTYPE},
    ).mappings().first()
    return dict(row) if row else None


def find_posted_vendor_receive(
    acctno: str,
    vendor_doc: str,
    *,
    billdate: datetime | None = None,
) -> dict[str, Any] | None:
    """Read-only PARTS9 lookup for an already-posted purchase bill (no locks / writes).

    Matches native ``PIMAS.BILLNO`` = truncated vendor invoice, then legacy
    ``NOTENO`` rows when ``billdate`` is provided.
    """
    doc = clean_vendor_billno(vendor_doc) or str(vendor_doc or "").strip()
    if not doc:
        return None
    engine = writer_engine_for_branch("hq")
    with engine.connect() as conn:
        taken = _pimas_by_billno(conn, doc, lock=False, acctno=str(acctno or "").strip())
        if taken:
            return {
                "pimas_billno": str(taken.get("BILLNO") or "").strip(),
                "acctno": str(taken.get("ACCTNO") or "").strip(),
                "aftertax": taken.get("AFTERTAX"),
                "billdate": taken.get("BILLDATE"),
            }
        if billdate is not None and str(acctno or "").strip():
            row = _pimas_by_legacy_noteno(
                conn, str(acctno).strip(), doc, billdate, lock=False
            )
            if row:
                return {
                    "pimas_billno": str(row.get("BILLNO") or "").strip(),
                    "acctno": str(row.get("ACCTNO") or "").strip(),
                    "aftertax": row.get("AFTERTAX"),
                    "billdate": row.get("BILLDATE"),
                }
    return None


def _assert_not_already_posted(conn, acctno: str, vendor_doc: str, billdate: datetime) -> None:
    """Refuse to post when the truncated vendor doc already exists on PARTS9.

    New HQ-receive posts use the truncated supplier invoice as ``PIMAS.BILLNO``
    (native Kacc9 shape) and leave ``NOTENO`` blank. Also match older rows that
    stored the invoice in ``NOTENO`` with a ``BN*`` ``BILLNO``.
    """
    if not vendor_doc:
        return
    # BILLNO is the identity — collision is global (any date / vendor).
    taken = _pimas_by_billno(conn, vendor_doc, lock=True)
    if taken:
        raise HqReceiveError(
            "duplicate_vendor_bill",
            f"เลขที่บิล {vendor_doc} มีในระบบเก่าแล้ว"
            + (f" (เจ้าหนี้ {taken.get('ACCTNO')})" if taken.get("ACCTNO") else "")
            + " — ไม่บันทึกซ้ำ",
        )
    # Legacy HQ-receive: invoice in NOTENO, BILLNO was BN*.
    row = _pimas_by_legacy_noteno(conn, acctno, vendor_doc, billdate, lock=True)
    if row:
        raise HqReceiveError(
            "duplicate_vendor_bill",
            f"บิลเจ้าหนี้ {vendor_doc} ถูกบันทึกเป็น {row.get('BILLNO')} ในระบบเก่าแล้ว — ไม่บันทึกซ้ำ",
        )


def is_delivery_note(receipt: dict[str, Any]) -> bool:
    """บิลรอใบกำกับ — PARTS9 posts as GR (JOURMODE=2), not claimable VAT."""
    return str(receipt.get("doc_type") or "").strip().lower() == "delivery_note"


def product_isvat_for_receipt(receipt: dict[str, Any], receipt_tax: float) -> str | None:
    """``ICMAS.ISVAT`` this receive should stamp, or ``None`` to leave the product flag.

    A delivery-note GR is not the tax invoice yet, so มีภาษี stays as it was.
    A VAT purchase sets ``Y``. A non-VAT purchase sets ``N``.
    """
    if is_delivery_note(receipt):
        return None
    return "Y" if _is_vat(float(receipt_tax or 0), receipt) else "N"


def latest_stock_purchase(conn, bcode: str) -> dict[str, Any] | None:
    """Latest stock-moving purchase line for ``bcode`` (JOURMODE 0 is documentary only)."""
    row = conn.execute(
        text(
            """
            SELECT TOP 1
                   LTRIM(RTRIM(m.BILLNO)) AS latest_billno,
                   LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(m.JOURMODE, '')))) AS jourmode,
                   LTRIM(RTRIM(COALESCE(m.ACCTNO, ''))) AS acctno,
                   m.BILLDATE AS billdate
            FROM dbo.PIDET d
            INNER JOIN dbo.PIMAS m
              ON LTRIM(RTRIM(m.BILLNO)) = LTRIM(RTRIM(d.BILLNO))
             AND m.BILLDATE = d.BILLDATE
             AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(m.BILLTYPE, ''))))
               = LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(d.BILLTYPE, ''))))
             AND (
                   LTRIM(RTRIM(COALESCE(d.ACCTNO, ''))) = ''
                OR LTRIM(RTRIM(d.ACCTNO)) = LTRIM(RTRIM(m.ACCTNO))
             )
            WHERE LTRIM(RTRIM(d.BCODE)) = :bcode
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(d.CANCELED, '')))) <> 'Y'
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(m.CANCELED, '')))) <> 'Y'
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(m.BILLTYPE, '')))) = :bt
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(m.JOURMODE, '')))) <> '0'
              AND CONVERT(float, COALESCE(d.QTY, 0)) > 0
            ORDER BY m.BILLDATE DESC, LTRIM(RTRIM(m.BILLNO)) DESC
            """
        ),
        {"bcode": bcode, "bt": BILLTYPE},
    ).mappings().first()
    return dict(row) if row else None


def kept_product_vendor(conn, bcode: str, *, billdate: datetime) -> str | None:
    """Creditor this bill must leave on the product, or ``None`` when it may set its own.

    Call before the bill's own PIDET rows are written. The product keeps its creditor when:
    - a purchase dated after this bill exists, or
    - this bill is keyed after its date and the product is not on the creditor of the
      purchase before it. PARTS9 logs no creditor edits, so that is read as a deliberate one.
    """
    prior = latest_stock_purchase(conn, bcode)
    if not prior:
        return None
    row = conn.execute(
        text(
            """
            SELECT LTRIM(RTRIM(COALESCE(VENDOR,''))) AS VENDOR
            FROM dbo.ICMAS WITH (UPDLOCK, ROWLOCK)
            WHERE LTRIM(RTRIM(BCODE)) = :bcode
            """
        ),
        {"bcode": bcode},
    ).mappings().first()
    current = str((row or {}).get("VENDOR") or "").strip()
    prior_date = prior.get("billdate")
    if prior_date and prior_date.date() > billdate.date():
        return current
    prior_acct = str(prior.get("acctno") or "").strip()[:10]
    changed = bool(current) and current.upper() != prior_acct.upper()
    return current if changed and billdate.date() < datetime.now().date() else None


def kept_vendor_warning(bcode: str, vendor: str) -> str:
    return (
        f"เจ้าหนี้ในแฟ้มสินค้า {bcode} คงเป็น {vendor or '(ว่าง)'} "
        "— มีบิลซื้อใหม่กว่า หรือแฟ้มถูกเปลี่ยนเจ้าหนี้ไว้แล้ว"
    )


def gr_bill_tax_matched(conn, gr_billno: str, bcode: str) -> bool:
    """True when a JOURMODE 0 tax invoice for ``bcode`` points at this GR bill."""
    gr = str(gr_billno or "").strip()
    if not gr or not bcode:
        return False
    po = clean_text(gr, PO_LEN)
    row = conn.execute(
        text(
            """
            SELECT TOP 1 LTRIM(RTRIM(m.BILLNO)) AS jm0_billno
            FROM dbo.PIMAS m
            INNER JOIN dbo.PIDET d
              ON LTRIM(RTRIM(m.BILLNO)) = LTRIM(RTRIM(d.BILLNO))
             AND m.BILLDATE = d.BILLDATE
            WHERE LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(m.JOURMODE, '')))) = '0'
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(m.CANCELED, '')))) <> 'Y'
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(d.CANCELED, '')))) <> 'Y'
              AND LTRIM(RTRIM(d.BCODE)) = :bcode
              AND (
                    LTRIM(RTRIM(COALESCE(m.PO, ''))) = :gr
                 OR LTRIM(RTRIM(COALESCE(m.PO, ''))) = :po
              )
            """
        ),
        {"bcode": bcode, "gr": gr, "po": po},
    ).mappings().first()
    return bool(row)


def _read_icmas_isvat(conn, bcode: str) -> str | None:
    row = conn.execute(
        text(
            """
            SELECT LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(ISVAT, '')))) AS ISVAT
            FROM dbo.ICMAS WITH (UPDLOCK, ROWLOCK)
            WHERE LTRIM(RTRIM(BCODE)) = :bcode
            """
        ),
        {"bcode": bcode},
    ).mappings().first()
    if not row:
        return None
    return "Y" if str(row.get("ISVAT") or "").strip().upper() == "Y" else "N"


def write_icmas_isvat(conn, bcode: str, isvat: str) -> bool:
    """Write product มีภาษี when it differs. HQ→SYP master sync copies ISVAT."""
    if isvat not in {"Y", "N"}:
        return False
    current = _read_icmas_isvat(conn, bcode)
    if current is None or current == isvat:
        return False
    conn.execute(
        text(
            """
            UPDATE dbo.ICMAS
            SET ISVAT = :isvat
            WHERE LTRIM(RTRIM(BCODE)) = :bcode
            """
        ),
        {"isvat": isvat, "bcode": bcode},
    )
    return True


def stamp_icmas_isvat_for_bill(
    conn,
    *,
    bcode: str,
    billno: str,
    isvat: str | None,
) -> bool:
    """Stamp product ISVAT when this bill is still the latest stock purchase.

    ``isvat is None`` leaves the flag unchanged. A missing latest row still stamps,
    because confirm calls this just after inserting the purchase line.
    """
    if isvat not in {"Y", "N"}:
        return False
    latest = latest_stock_purchase(conn, bcode)
    latest_bn = str((latest or {}).get("latest_billno") or "").strip()
    want = str(billno or "").strip()
    if latest_bn and want and latest_bn != want:
        return False
    return write_icmas_isvat(conn, bcode, isvat)


def stamp_icmas_isvat_after_tax_match(
    conn,
    *,
    bcode: str,
    gr_billnos: set[str],
) -> bool:
    """After a GR tax-invoice match, set มีภาษี when no later purchase superseded the GR."""
    latest = latest_stock_purchase(conn, bcode)
    if latest:
        latest_bn = str(latest.get("latest_billno") or "").strip()
        jourmode = str(latest.get("jourmode") or "").strip()
        covered = {str(b or "").strip() for b in gr_billnos if str(b or "").strip()}
        if latest_bn not in covered and jourmode != "1":
            if not gr_bill_tax_matched(conn, latest_bn, bcode):
                return False
    return write_icmas_isvat(conn, bcode, "Y")


def _is_vat(receipt_tax: float, receipt: dict[str, Any]) -> bool:
    # Delivery notes always post as Non-VAT GR stock bills; VAT arrives later via JOURMODE=0.
    if is_delivery_note(receipt):
        return False
    if float(receipt_tax or 0) > 0:
        return True
    vat_mode = str(receipt.get("vat_mode") or "").lower()
    if vat_mode in {"non_vat", "nonvat", "none"}:
        return False
    if vat_mode in {"inclusive", "exclusive"}:
        return True
    vat = receipt.get("vat")
    return vat in (7, "7", 7.0, True, "Y", "y")


def _next_bn(_conn, when: datetime) -> str:
    """Allocate the next KCW ``KBN…`` id (Supabase ``kcw_billno``).

    PARTS9 ``BILLNO`` holds the truncated vendor invoice (which may itself start
    with ``BN``). The same ``KBN…`` is also stamped into ``PIMAS.REMARKS``.
    Sequence is Supabase/memory ``kcw_billno`` under the KBN prefix only — never
    seeded from PARTS9.
    """
    prefix = bn_prefix(when)
    seq = 0
    try:
        from src.hq_receive.db_v2 import max_kcw_bn_seq

        seq = int(max_kcw_bn_seq(prefix) or 0)
    except Exception:
        logger.debug("max_kcw_bn_seq unavailable; starting KBN sequence at 1", exc_info=True)
    return format_bn(seq + 1, when)


def _money(line: dict[str, Any]) -> tuple[float, float, float]:
    qty = float(line.get("qty") or 0)
    cost = float(line.get("cost") or 0)
    discount = float(line.get("discount") or 0)
    amount = float(line.get("amount") or 0)
    if amount <= 0:
        amount = max(0.0, qty * cost - discount)
    return qty, cost, amount


def cost_line_by_bcode(lines: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """The one line per bcode that sets the product's last purchase cost.

    A bill may key the same item twice — 10 at full price plus 1 free, or 5 at
    full price plus 1 at half price. The free / discounted line is a promotion,
    not the item's price, so the highest unit cost wins (ties: the last line).
    """
    out: dict[str, dict[str, Any]] = {}
    for line in lines:
        bcode = str(line.get("bcode") or "").strip()
        if not bcode:
            continue
        kept = out.get(bcode)
        if kept is None or _money(line)[1] >= _money(kept)[1]:
            out[bcode] = line
    return out


def _pidet_ui_mtp_price(
    line: dict[str, Any], product: dict[str, Any]
) -> tuple[str, float, float]:
    """PIDET UI/MTP and PRICE for the chosen pack. COSTLAST stays per primary unit.

    Native Kacc9 keeps ``PIDET.PRICE`` = keyed bill unit in the bill's money
    basis (inc-VAT when inclusive), and ``ICMAS.COSTSET1`` tracks that same
    figure per primary unit. Prefer ``bill_price`` / derived entry total;
    fall back to blended ``cost × MTP`` only for legacy lines with neither.
    """
    ui = (line.get("ui") or product.get("UI1") or "")[:10]
    mtp = resolve_line_mtp(line, product)
    bill_price = resolve_bill_unit_price(line)
    if bill_price > 0:
        # Per line UI (pack price when MTP>1) — same basis as COSTSET1 × MTP.
        price = round(bill_price, 4)
    else:
        unit_cost = float(line.get("cost") or 0)
        price = round(unit_cost * mtp, 4) if mtp > 1 else unit_cost
    return ui, mtp, price


def _apply_resolved_mtp(line: dict[str, Any], product: dict[str, Any]) -> dict[str, Any]:
    """Stamp resolved MTP onto a working copy so stock_qty uses the pack factor."""
    out = dict(line)
    out["mtp"] = resolve_line_mtp(line, product)
    if not out.get("ui"):
        out["ui"] = str(product.get("UI1") or "").strip()
    return out


def _apply_iclow_receive(
    conn,
    *,
    iclow_id: int,
    line: dict[str, Any],
    rcvdno: str,
    rcvddate: datetime,
) -> str:
    """Stamp RECEIVED when the open qty is fully covered; otherwise reduce ICLOW.QTY.

    Wait-rest / partial physical receive leaves the remainder as ค้างรับ.
    Credit-note and full receive close the ICLOW row.
    """
    row = conn.execute(
        text(
            """
            SELECT
              CONVERT(bigint, ID) AS ID,
              CONVERT(float, COALESCE(QTY, 0)) AS QTY
            FROM dbo.ICLOW WITH (UPDLOCK, HOLDLOCK)
            WHERE CONVERT(bigint, ID) = :iclow_id
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(ORDERED,'')))) = 'Y'
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) <> 'Y'
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'
            """
        ),
        {"iclow_id": int(iclow_id)},
    ).mappings().first()
    if not row:
        raise HqReceiveError(
            "iclow_missing",
            f"ไม่พบค้างรับ ICLOW {iclow_id} หรือรับไปแล้ว",
        )

    open_qty = float(row.get("QTY") or 0)
    # ICLOW.QTY is primary/UI1 units; pack bill qty must be converted via MTP.
    po_consumed = line_po_consumed_qty(line)
    action = str(line.get("variance_action") or "").strip().lower()
    # v0.4: any partial receive (bill == received < open) must reduce ICLOW.QTY,
    # not stamp RECEIVED. Same-SKU free qty does not consume PO open qty.
    # Credit-note and explicit close_remaining stamp RECEIVED='Y'.
    close_remaining = bool(line.get("po_close_remaining"))
    keep_remainder = (
        not close_remaining
        and action != VARIANCE_CREDIT_NOTE
        and po_consumed + qty_tolerance() < open_qty
    )
    if keep_remainder:
        if po_consumed <= qty_tolerance():
            return "kept"
        remaining = round(max(0.0, open_qty - po_consumed), 4)
        if remaining <= qty_tolerance():
            keep_remainder = False
        else:
            updated = conn.execute(
                text(
                    """
                    UPDATE dbo.ICLOW
                    SET QTY = :qty
                    WHERE CONVERT(bigint, ID) = :iclow_id
                      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(ORDERED,'')))) = 'Y'
                      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) <> 'Y'
                      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'
                    """
                ),
                {"qty": remaining, "iclow_id": int(iclow_id)},
            )
            if updated.rowcount != 1:
                raise HqReceiveError(
                    "iclow_conflict",
                    f"ลดจำนวนค้างรับ ICLOW {iclow_id} ไม่สำเร็จ",
                )
            return "reduced"

    stamped = conn.execute(
        text(
            """
            UPDATE dbo.ICLOW
            SET RECEIVED = 'Y',
                RCVDNO = :rcvdno,
                RCVDDATE = :rcvddate
            WHERE CONVERT(bigint, ID) = :iclow_id
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(ORDERED,'')))) = 'Y'
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) <> 'Y'
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'
            """
        ),
        {
            "rcvdno": rcvdno_for_billno(rcvdno),
            "rcvddate": rcvddate,
            "iclow_id": int(iclow_id),
        },
    )
    if stamped.rowcount != 1:
        raise HqReceiveError(
            "iclow_conflict",
            f"ปิดค้างรับ ICLOW {iclow_id} ไม่สำเร็จ",
        )
    return "received"


def plan_receive(receipt: dict[str, Any]) -> dict[str, Any]:
    """Validate and describe what would be written. Never touches PARTS9."""
    lines = assert_confirmable(receipt)
    acctno = str(receipt.get("vendor_acctno") or "").strip()
    if not acctno:
        raise HqReceiveError("missing_vendor", "ยังไม่ได้เลือกเจ้าหนี้")

    from src.hq_receive.calc import compute_totals as _compute_totals

    calc_input: list[dict[str, Any]] = []
    has_wait_rest = False
    for ln in lines:
        item = dict(ln)
        if str(item.get("variance_action") or "").strip().lower() == VARIANCE_WAIT_REST:
            orig_bill = float(item.get("bill_qty") or item.get("qty") or 0)
            pi_qty = float(item.get("qty") or 0)
            if orig_bill > 0 and abs(pi_qty - orig_bill) > qty_tolerance():
                has_wait_rest = True
                ratio = pi_qty / orig_bill
                if item.get("entry_total_inc_vat") is not None:
                    item["entry_total_inc_vat"] = round(float(item["entry_total_inc_vat"]) * ratio, 2)
                if item.get("entry_total_ex_vat") is not None:
                    item["entry_total_ex_vat"] = round(float(item["entry_total_ex_vat"]) * ratio, 2)
                if float(item.get("amount") or 0) > 0:
                    item["amount"] = round(float(item["amount"]) * ratio, 2)
                item["bill_qty"] = pi_qty
        calc_input.append(item)

    calc = _compute_totals(
        calc_input,
        {
            **receipt,
            "vat_mode": receipt.get("vat_mode")
            or ("non_vat" if not _is_vat(float(receipt.get("tax") or 0), receipt) else "inclusive"),
            # A partial (wait-rest) PI is intentionally smaller than the bill.
            "net_adjust": 0 if has_wait_rest else receipt.get("net_adjust"),
        },
    )
    calc_lines = calc.get("lines") or []
    for i, cl in enumerate(calc_lines):
        if i < len(lines):
            lines[i]["amount"] = cl.get("amount", lines[i].get("amount", 0))
            if cl.get("unit_cost_4dp"):
                lines[i]["cost"] = float(cl["unit_cost_4dp"])
            # Keep bill_price for ICMAS.COSTSET1 (ราคาตั้ง) on confirm/amend.
            if cl.get("bill_price") is not None:
                lines[i]["bill_price"] = cl.get("bill_price")
            if cl.get("mtp") is not None:
                lines[i]["mtp"] = cl.get("mtp")
    # Prefer calc engine totals; fall back to legacy when payload lacks calc fields.
    subtotal = 0.0
    for ln in lines:
        _, _, amount = _money(ln)
        subtotal += amount
    discount = float(receipt.get("discount") or 0)
    before = float(calc.get("beforetax") if calc.get("beforetax") is not None else max(0.0, subtotal - discount))
    tax = float(calc.get("tax") or 0)
    if tax <= 0 and not has_wait_rest:
        tax = float(receipt.get("tax") or 0)
    net = float(calc.get("net") or 0) or round(before + tax, 2)
    # The net keyed from the vendor's bill must equal what we post: base + VAT
    # = net, and AP/VAT/BI all follow the same figure the operator saw.
    bill_net = receipt.get("bill_net")
    if bill_net is not None and str(bill_net) != "" and not has_wait_rest:
        if abs(float(bill_net) - net) > 0.004:
            raise HqReceiveError(
                "bill_net_mismatch",
                f"ยอดสุทธิตามบิล {float(bill_net):,.2f} ไม่ตรงกับยอดที่ระบบคำนวณ {net:,.2f} "
                "— ตรวจรายการ/ส่วนลด หรือปรับเศษสตางค์ก่อนยืนยัน",
            )

    cn_plan = plan_credit_note(receipt, source_billno="(preview)")
    # Delivery-note GR: PARTS9 header is Non-VAT (TAX=0, AFTERTAX=BEFORETAX). Overlay may
    # still keep expected VAT/net for UI; stock/AP on GR use the ex-VAT goods total.
    gr_delivery = is_delivery_note(receipt)
    parts9_before = before
    parts9_tax = 0.0 if gr_delivery else tax
    parts9_after = before if gr_delivery else net
    return {
        "dry_run": True,
        "vendor_acctno": acctno,
        "vendor_name": receipt.get("vendor_name") or "",
        "vendor_billno": receipt.get("vendor_billno") or "",
        "line_count": len(lines),
        "beforetax": parts9_before,
        "tax": parts9_tax,
        "aftertax": parts9_after,
        "overlay_beforetax": before,
        "overlay_tax": tax,
        "overlay_aftertax": net,
        "is_delivery_note_gr": gr_delivery,
        "discount": float(calc.get("discount") or 0),
        "lines": lines,
        "credit_note": cn_plan,
        "write_enabled": get_hq_receive_settings().write_enabled,
    }


def post_vendor_receive(
    receipt: dict[str, Any],
    *,
    operator: str,
) -> dict[str, Any]:
    """Insert PIMAS/PIDET, bump ICMAS.QTYOH2, stamp ICLOW RECEIVED/RCVDNO on HQ KSS."""
    plan = plan_receive(receipt)
    settings = get_hq_receive_settings()
    if not settings.write_enabled:
        return {
            **plan,
            "status": "dry_run",
            "kcw_billno": None,
            "pimas_billno": None,
            "cn_billno": (plan.get("credit_note") or {}).get("prefix"),
            "message": "HQ_RECEIVE_PIMAS_WRITE_ENABLED ยังปิด — ยังไม่เขียน PARTS9",
        }

    engine = writer_engine_for_branch("hq")
    now = datetime.now()
    billdate = now.replace(hour=0, minute=0, second=0, microsecond=0)
    if receipt.get("receive_date"):
        try:
            raw = str(receipt["receive_date"])[:10]
            billdate = datetime.strptime(raw, "%Y-%m-%d")
        except ValueError:
            pass
    billtime = f"{now.hour:02d}{now.minute:02d}"
    acctno = plan["vendor_acctno"]
    acctname = clean_text(plan.get("vendor_name"), ACCTNAME_LEN)
    vendor_billno = clean_vendor_billno(plan.get("vendor_billno"))
    po_docnos = receipt.get("po_docnos") or []
    po_field = ""
    if isinstance(po_docnos, list) and po_docnos:
        po_field = clean_text(po_docnos[0], PO_LEN)
    elif receipt.get("lines"):
        po_field = clean_text((receipt["lines"][0] or {}).get("po_docno"), PO_LEN)

    pay_method = str(receipt.get("pay_method") or "credit").lower()
    cashed = "Y" if pay_method in {"cash", "ชำระสด", "สด"} else "N"

    # Old system columns are short (SALE 15 / RE 10); LINE names with emoji or
    # fancy Unicode overflow them (SQL 8152) — use a roster/safe name instead.
    sale_name = legacy_staff_name(operator, SALE_LEN)
    re_name = legacy_staff_name(operator, RE_LEN)

    cn_billno = None
    cn_plan = None
    billno = None
    kcw_billno = None
    remarks = None
    before = float(plan["beforetax"])
    tax = float(plan["tax"])
    after = float(plan["aftertax"])
    if not vendor_billno:
        raise HqReceiveError("missing_vendor_billno", "กรุณากรอกเลขที่บิลเจ้าหนี้")
    try:
        with engine.begin() as conn:
            # Resolve vendor name from APMAS when missing.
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

            for line in plan["lines"]:
                bcode = str(line.get("bcode") or "").strip()
                if not bcode or not _fetch_icmas_row(conn, bcode):
                    raise HqReceiveError("missing_icmas", f"ไม่พบรหัส {bcode} ใน ICMAS")

            _assert_not_already_posted(conn, acctno, vendor_billno, billdate)
            # Native PARTS9 shape: BILLNO = truncated supplier invoice; NOTENO blank.
            # KCW KBN… lives only in Supabase (kcw_billno); full invoice in vendor_billno.
            # Stamp the same KBN into PIMAS.REMARKS for PARTS9 reverse lookup.
            billno = vendor_billno
            kcw_billno = _next_bn(conn, now)
            tax_identity = (
                vendor_tax.load_tax_identity(
                    conn, acctno, extraction_id=receipt.get("extraction_id")
                )
                if _is_vat(tax, receipt)
                else None
            )
            taxc = vendor_tax.pimas_tax_columns(tax_identity, acctname)
            remarks = format_pimas_remarks(
                kcw_billno,
                receipt.get("receive_date") or billdate,
                tax_id=(tax_identity or {}).get("tax_id"),
            )
            # Delivery-note → GR (JOURMODE=2, no claimable VAT). Tax invoice later → JOURMODE=0.
            is_vat_bill = _is_vat(tax, receipt)
            jourmode = "1" if is_vat_bill else "2"
            vat_flag = 7.0 if is_vat_bill else 0.0
            bookno = BOOKNO_CASH if cashed == "Y" else BOOKNO_CREDIT
            # TAXIC: 'N' because PIDET.AMOUNT holds ex-VAT base (verified on
            # live PARTS9 purchase bills where PIMAS.VAT=7.0, PIDET.VAT=7.0).
            taxic = "N"
            pimas_before = float(plan["beforetax"])
            pimas_tax = float(plan["tax"])
            pimas_after = float(plan["aftertax"])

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
                      :billtype, :billdate, :billtime, :billno, :lines, :taxic,
                      :discount, 0, :beforetax, :vat, :tax, :aftertax, 0, 0,
                      'N', :cashed, 0, 0, :dueamt,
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
                    "billtype": BILLTYPE,
                    "billno": billno,
                    "lines": len(plan["lines"]),
                    "taxic": taxic,
                    "discount": float(plan.get("discount") or 0),
                    "beforetax": pimas_before,
                    "vat": vat_flag,
                    "tax": pimas_tax,
                    "aftertax": pimas_after,
                    "cashed": cashed,
                    "dueamt": 0 if cashed == "Y" else pimas_after,
                    "acctno": acctno,
                    "acctname": taxc["acctname"],
                    **taxc["params"],
                    "po": po_field or None,
                    "sale": sale_name,
                    "re": re_name,
                    "remarks": remarks,
                },
            )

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
            # COSTLAST / COSTNET / COSTSET1 / DATELAST = last-purchase cost stamp
            # (native Kacc9 parity); VENDOR = last purchase creditor (AP acctno), NULL
            # keeps the product's own when ``kept_product_vendor`` says so.
            qtyoh2_update = text(
                """
                UPDATE dbo.ICMAS
                SET QTYOH2 = :qty,
                    COSTLAST = :cost,
                    COSTNET = :costnet,
                    COSTSET1 = :costset1,
                    DATELAST = :datelast,
                    VENDOR = COALESCE(:vendor, VENDOR)
                WHERE LTRIM(RTRIM(BCODE)) = :bcode
                """
            )
            qtyoh2_update_costlast_only = text(
                """
                UPDATE dbo.ICMAS
                SET QTYOH2 = :qty, COSTLAST = :cost, VENDOR = COALESCE(:vendor, VENDOR)
                WHERE LTRIM(RTRIM(BCODE)) = :bcode
                """
            )
            # PIDET.ACCTNO (nvarchar 10) = Supp No. in PARTS9 purchase history.
            vendor_acct = (acctno or "")[:10] or None
            vat_mode = str(
                receipt.get("vat_mode")
                or ("non_vat" if not is_vat_bill else "inclusive")
            ).lower()
            cost_lines = cost_line_by_bcode(plan["lines"])
            kept_vendors = {
                b: kept_product_vendor(conn, b, billdate=billdate)
                for b in dict.fromkeys(str(ln.get("bcode") or "").strip() for ln in plan["lines"])
            }
            warnings = [
                kept_vendor_warning(b, v)
                for b, v in kept_vendors.items()
                if v is not None and v.upper() != str(vendor_acct or "").upper()
            ]
            warnings.extend(vendor_tax.tax_warnings(tax_identity))
            for i, line in enumerate(plan["lines"], start=1):
                bcode = str(line.get("bcode") or "").strip()
                qty, cost, amount = _money(line)
                product = _fetch_icmas_row(conn, bcode) or {}
                working = _apply_resolved_mtp(line, product)
                # v0.4: stock bumps by received (incl. same-SKU free) × MTP.
                stock_qty = line_stock_qty(working)
                if stock_qty <= 0:
                    stock_qty = qty * float(working.get("mtp") or 1)
                ui, mtp, price = _pidet_ui_mtp_price(working, product)
                line_vat = 7.0 if is_vat_bill else 0.0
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
                        "isvat": "Y" if is_vat_bill else "N",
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
                new_qty = float(product.get("QTYOH2") or 0) + stock_qty
                product_vendor = vendor_acct if kept_vendors[bcode] is None else None
                # Cost stamp: COSTLAST + COSTNET + COSTSET1 + DATELAST (never 0).
                # VENDOR tracks the last-purchase bill's creditor.
                # Free / promo line of an item also bought at full price: stock only.
                bill_unit = resolve_bill_unit_price(working)
                costs = (
                    icmas_purchase_costs(
                        unit_cost=cost,
                        bill_price=bill_unit if bill_unit > 0 else None,
                        mtp=mtp,
                        vat_mode=vat_mode,
                        billdate=billdate,
                    )
                    if cost_lines.get(bcode) is line
                    else {}
                )
                try:
                    if costs:
                        conn.execute(
                            qtyoh2_update,
                            {
                                "qty": new_qty,
                                "bcode": bcode,
                                "cost": costs["costlast"],
                                "costnet": costs["costnet"],
                                "costset1": costs["costset1"],
                                "datelast": costs["datelast"],
                                "vendor": product_vendor,
                            },
                        )
                    else:
                        conn.execute(
                            text(
                                """
                                UPDATE dbo.ICMAS
                                SET QTYOH2 = :qty, VENDOR = COALESCE(:vendor, VENDOR)
                                WHERE LTRIM(RTRIM(BCODE)) = :bcode
                                """
                            ),
                            {"qty": new_qty, "bcode": bcode, "vendor": product_vendor},
                        )
                except Exception:
                    # Older KSS builds may lack COSTNET/COSTSET1/DATELAST grants;
                    # keep stock + COSTLAST + VENDOR when the full stamp fails.
                    try:
                        if costs:
                            conn.execute(
                                qtyoh2_update_costlast_only,
                                {
                                    "qty": new_qty,
                                    "bcode": bcode,
                                    "cost": costs["costlast"],
                                    "vendor": product_vendor,
                                },
                            )
                        else:
                            raise
                    except Exception:
                        try:
                            fallback = text(
                                """
                                UPDATE dbo.ICMAS
                                SET QTYOH2 = :qty, VENDOR = COALESCE(:vendor, VENDOR)
                                WHERE LTRIM(RTRIM(BCODE)) = :bcode
                                """
                            )
                            conn.execute(
                                fallback,
                                {"qty": new_qty, "bcode": bcode, "vendor": product_vendor},
                            )
                        except Exception:
                            try:
                                fallback_qty = text(
                                    "UPDATE dbo.ICMAS SET QTYOH2 = :qty WHERE LTRIM(RTRIM(BCODE)) = :bcode"
                                )
                                conn.execute(fallback_qty, {"qty": new_qty, "bcode": bcode})
                            except Exception:
                                raise
                iclow_id = line.get("iclow_id")
                if iclow_id:
                    _apply_iclow_receive(
                        conn,
                        iclow_id=int(iclow_id),
                        line=working,
                        rcvdno=rcvdno_for_billno(billno),
                        rcvddate=billdate,
                    )
                # Product มีภาษี follows this purchase when it is the latest stock bill.
                # Delivery-note GR leaves ICMAS.ISVAT unchanged until the tax invoice.
                stamp_icmas_isvat_for_bill(
                    conn,
                    bcode=bcode,
                    billno=billno,
                    isvat=product_isvat_for_receipt(receipt, tax),
                )

            cn_plan = plan_credit_note(receipt, source_billno=billno)
            cn_billno = None
            if cn_plan:
                cn_billno = insert_credit_note(
                    conn,
                    cn_plan,
                    operator=operator,
                    billdate=billdate,
                    billtime=billtime,
                )
                cn_plan = {**cn_plan, "cn_billno": cn_billno}
    except HqReceiveError:
        raise
    except (ProgrammingError, DBAPIError) as exc:
        hint = transfer_write_permission_hint(exc, branch="hq", tables="PIMAS/PIDET/ICMAS/ICLOW")
        if hint:
            raise HqReceiveError("permission_denied", hint) from exc
        logger.exception("HQ receive PIMAS write failed (rolled back)")
        raise HqReceiveError("sql_error", friendly_sql_error(exc)) from exc

    return {
        "status": "confirmed",
        "dry_run": False,
        "kcw_billno": kcw_billno,
        "pimas_billno": billno,
        "cn_billno": cn_billno,
        "credit_note": cn_plan,
        "vendor_acctno": acctno,
        "line_count": len(plan["lines"]),
        "beforetax": before,
        "tax": tax,
        "aftertax": after,
        "warnings": warnings,
        "tax_identity": tax_identity,
    }
