"""Amend an already-posted vendor receive on HQ PARTS9 (PIMAS/PIDET) *in place*.

A confirmed receive owns one purchase invoice (``PIMAS.BILLNO`` = truncated supplier
invoice for new posts, or legacy ``BNyymmnnnnn``) that ICLOW (``RCVDNO``), pay notes
(``PIMAS.NOTENO``/``VOUCNO2``) and credit notes (``PO`` = that BILLNO) all point at.
The KCW ``KBN…`` / legacy ``BN…`` id lives in Supabase ``kcw_billno`` and is also
stamped at the start of ``PIMAS.REMARKS``. Editing keeps the same KBN and applies
only the **difference** to everything the first post already touched. When overlay
``pimas_billno`` is still a legacy ``BN*`` after PARTS9 ``BILLNO`` was renamed to
the vendor invoice, amend resolves the live row via vendor ``BILLNO`` / ``REMARKS``
(same fallback as CN/DN stamp) and heals the overlay key — it does not insert a
second bill. When the truncated supplier invoice changes on a new-shape bill,
``PIMAS``/``PIDET`` ``BILLNO`` is renamed in place (same pattern as vendor CN/DN
stamp); ``ICLOW.RCVDNO`` and child ``PIMAS.PO`` references follow. Stock / cost /
PO consumption are untouched when only the vendor bill number changes:

- ``PIMAS`` header + ``PIDET`` rows are rewritten by LINE (surplus rows are
  soft-canceled, never deleted — the writer has no DELETE grant).
- ``ICMAS.QTYOH2`` moves by (new stock qty − old stock qty) per product. Stock is
  never added a second time. HQ KSS ``trg_PIDET_sync_icmas_qtyoh2`` already rebuilds
  QTYOH2 on every PIDET write, so the delta is applied to on-hand read *before* PIDET.
- ``ICLOW`` moves only for PO lines whose consumption changed (removed, swapped,
  qty edited, newly linked): this bill's old consumption is reversed first
  (un-stamp ``RECEIVED``/``RCVDNO`` = this BN, or add the consumed qty back to
  ``QTY``) and the new one applied with the confirm rule, so a PO line is never
  consumed twice. Refused when another bill / manual close took the line since.
- ``ICMAS.COSTLAST`` / ``COSTNET`` / ``COSTSET1`` / ``DATELAST`` follow the new
  cost only while this bill is still the one that set ``COSTLAST`` and no
  later-dated purchase exists (two bills can carry the same unit cost). A product
  added by the edit takes this bill's account under the confirm rule
  (``kept_product_vendor``); a cost edit alone never touches ``ICMAS.VENDOR``.
- When the creditor changes, ``ICMAS.VENDOR`` and the product's รอสั่งซื้อ rows move
  from the old account to the new one, only while this bill is the latest stock
  purchase and the product still points at the old account. Ordered POs stay put.
- ``ICMAS.ISVAT`` follows the amended bill only while this bill is still the
  latest stock purchase. A delivery-note GR leaves the product flag until the
  tax invoice match.
- AP (``AFTERTAX``/``DUEAMT``) is rewritten on the same invoice, never added.

Paid bill: admin/exec may still correct the lines (split out free goods, unit price,
discount, wording) when every money field, the creditor, bill no., dates and the
total qty per product stay the same — see ``assert_paid_edit_neutral``. Only
``PIMAS.LINES`` / ``DISCOUNT`` are written on the header; the voucher, paid flag
and pay-note stamp are never touched.

A Kacc9 cash stamp (``PAID`` / ``CASHAMT`` / ``CHKAMT``) with no ``VOUCNO2`` is not
a voucher payment. LINE admin/exec may correct the pay method on that bill when
the rest of the edit is money-neutral and the bill is not on a pay note. The
writer then clears the stamp, writes the new ``BOOKNO`` / ``CASHED`` / ``DUEAMT``,
and leaves the bill unpaid so pay-notes can settle it. A bill with ``VOUCNO2``
still refuses a pay-method change.

Refused (nothing written): any other edit of a paid bill, pay-noted bill, posted or closed period,
canceled bill, credit-note bills, or when PARTS9 ``AFTERTAX`` matches neither
the overlay bill being edited nor the amended totals. When PARTS9 was already
corrected (e.g. VAT inclusive→exclusive) and the operator is catching the
overlay up to that same net, amend proceeds in place — no second AP / stock / tax.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from src.hq_receive.calc import icmas_purchase_costs, resolve_bill_unit_price
from src.hq_receive.config import get_hq_receive_settings
from src.hq_receive.guards import HqReceiveError
from src.hq_receive import vendor_tax
from src.hq_receive.legacy_text import (
    ACCTNAME_LEN,
    NOTENO_COL_LEN,
    PO_LEN,
    clean_text,
    clean_vendor_billno,
    format_pimas_remarks,
    remarks_has_tax_data,
    normalize_kcw_billno,
    rcvdno_for_billno,
)
from src.hq_receive.rules import (
    assert_confirmable,
    line_po_consumed_qty,
    line_received_qty,
    line_stock_qty,
    normalize_keyed_ce_date,
    qty_tolerance,
)
from src.hq_receive.writers.receive_pimas import (
    BILLTYPE,
    BOOKNO_CASH,
    BOOKNO_CREDIT,
    _apply_iclow_receive,
    _apply_resolved_mtp,
    _is_vat,
    _money,
    _pidet_ui_mtp_price,
    cost_line_by_bcode,
    gr_bill_tax_matched,
    is_delivery_note,
    kept_product_vendor,
    kept_vendor_warning,
    latest_stock_purchase,
    plan_receive,
    product_isvat_for_receipt,
    sql_error_reason,
    stamp_icmas_isvat_for_bill,
    write_icmas_isvat,
)
from src.hq_receive.writers.tax_invoice_pimas import _vendor_jm0
from src.transfer.writers._engine import (
    _fetch_icmas_row,
    transfer_write_permission_hint,
    writer_engine_for_branch,
)

logger = logging.getLogger(__name__)

_MONEY_TOL = 0.011


def resolve_apmas_vendor(acctno: str) -> dict[str, str]:
    """Return ``{acctno, name}`` for an active HQ APMAS code, or raise ``vendor_not_found``."""
    from src.transfer.writers._engine import reader_engine_for_branch

    acct = str(acctno or "").strip()
    if not acct:
        raise HqReceiveError("vendor_not_found", "กรุณาเลือกเจ้าหนี้")
    engine = reader_engine_for_branch("hq")
    with engine.connect() as conn:
        row = conn.execute(
            text(
                """
                SELECT LTRIM(RTRIM(CONVERT(nvarchar(40), ACCTNO))) AS ACCTNO,
                       LTRIM(RTRIM(CONVERT(nvarchar(200), COALESCE(ACCTNAME,'')))) AS ACCTNAME
                FROM dbo.APMAS WITH (NOLOCK)
                WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), ACCTNO))) = :a
                  AND UPPER(LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,''))))) <> 'Y'
                """
            ),
            {"a": acct},
        ).mappings().first()
    if not row:
        raise HqReceiveError(
            "vendor_not_found",
            f"ไม่พบรหัสเจ้าหนี้ {acct} ในระบบ — ตรวจรหัส APMAS แล้วลองใหม่",
        )
    name = str(row.get("ACCTNAME") or "").strip() or acct
    return {"acctno": str(row.get("ACCTNO") or acct).strip(), "name": name}


def _apmas_name_on_conn(conn, acctno: str) -> str:
    """Resolve ACCTNAME inside an open writer transaction; raises ``vendor_not_found``."""
    acct = str(acctno or "").strip()
    if not acct:
        raise HqReceiveError("vendor_not_found", "กรุณาเลือกเจ้าหนี้")
    row = conn.execute(
        text(
            """
            SELECT LTRIM(RTRIM(COALESCE(ACCTNAME,''))) AS ACCTNAME
            FROM dbo.APMAS WITH (NOLOCK)
            WHERE LTRIM(RTRIM(ACCTNO)) = :a
              AND UPPER(LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,''))))) <> 'Y'
            """
        ),
        {"a": acct},
    ).mappings().first()
    if not row:
        raise HqReceiveError(
            "vendor_not_found",
            f"ไม่พบรหัสเจ้าหนี้ {acct} ในระบบ — ตรวจรหัส APMAS แล้วลองใหม่",
        )
    return clean_text(row.get("ACCTNAME") or acct, ACCTNAME_LEN)


def _flag(value: Any) -> str:
    return str(value or "").strip().upper()


def _num(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _day(value: Any) -> date | None:
    raw = str(value or "")[:10]
    if not raw:
        return None
    try:
        return datetime.strptime(raw, "%Y-%m-%d").date()
    except ValueError:
        return None


def period_lock_date() -> date | None:
    return _day(getattr(get_hq_receive_settings(), "hq_receive_period_lock_through", ""))


# --------------------------------------------------------------------------
# Pure checks (no DB) — shared by the dry-run preview and the live write
# --------------------------------------------------------------------------


def stock_by_bcode(lines: list[dict[str, Any]]) -> dict[str, float]:
    """Physical stock the post bumped, per BCODE (same rule as ``post_vendor_receive``)."""
    out: dict[str, float] = {}
    for ln in lines:
        bcode = str(ln.get("bcode") or "").strip()
        if not bcode:
            continue
        qty = line_stock_qty(ln)
        if qty <= 0:
            qty = _num(ln.get("qty"))
        out[bcode] = round(out.get(bcode, 0.0) + qty, 4)
    return out


def _cost_by_bcode(lines: list[dict[str, Any]]) -> dict[str, float]:
    return {bcode: _money(ln)[1] for bcode, ln in cost_line_by_bcode(lines).items()}


def po_consumption(lines: list[dict[str, Any]]) -> dict[int, tuple[float, bool, str]]:
    """ICLOW id → (PO qty consumed, close remaining, variance action) for posted lines.

    Consumed qty is in primary / UI1 units (same as ICLOW.QTY), so pack bill
    lines (ลัง × MTP) close the matching open balance instead of under-cutting.
    """
    out: dict[int, tuple[float, bool, str]] = {}
    for ln in lines:
        if not ln.get("iclow_id"):
            continue
        out[int(ln["iclow_id"])] = (
            line_po_consumed_qty(ln),
            bool(ln.get("po_close_remaining")),
            str(ln.get("variance_action") or "").strip().lower(),
        )
    return out


def po_changes(old_lines: list[dict[str, Any]], new_lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """PO lines (ICLOW) whose consumption differs between the posted and the edited bill."""
    old_po = po_consumption(old_lines)
    new_po = po_consumption(new_lines)
    info = {int(ln["iclow_id"]): ln for ln in list(old_lines) + list(new_lines) if ln.get("iclow_id")}
    out: list[dict[str, Any]] = []
    for iclow_id in sorted(set(old_po) | set(new_po)):
        before, after = old_po.get(iclow_id), new_po.get(iclow_id)
        if before == after:
            continue
        ln = info[iclow_id]
        out.append({
            "iclow_id": iclow_id,
            "bcode": str(ln.get("bcode") or "").strip(),
            "po_docno": ln.get("po_docno") or "",
            "old_qty": before[0] if before else 0.0,
            "new_qty": after[0] if after else 0.0,
            "removed": after is None,
            "added": before is None,
        })
    return out


def assert_amend_scope(old_lines: list[dict[str, Any]], new_lines: list[dict[str, Any]]) -> None:
    """Credit-note bills are not supported; a PO line may appear only once (never double-post)."""
    seen: set[int] = set()
    for ln in new_lines:
        if not ln.get("iclow_id"):
            continue
        iclow_id = int(ln["iclow_id"])
        if iclow_id in seen:
            raise HqReceiveError(
                "amend_po_duplicate",
                f"รายการ PO (ICLOW {iclow_id}) ซ้ำในบิล — รวมเป็นรายการเดียวก่อนบันทึก",
            )
        seen.add(iclow_id)
    for ln in list(old_lines) + list(new_lines):
        if str(ln.get("variance_action") or "").strip().lower() == "credit_note" and (
            abs(line_received_qty(ln) - _num(ln.get("bill_qty") or ln.get("qty"))) > qty_tolerance()
        ):
            raise HqReceiveError(
                "amend_credit_note",
                f"รายการ {ln.get('bcode')} เป็นบิลที่มีใบลดหนี้ — แก้ไขบิลนี้ไม่ได้ "
                "(ใบลดหนี้ต้องปรับในระบบเก่า/ฝ่ายบัญชีก่อน)",
            )


def assert_not_period_locked(*dates: Any) -> None:
    lock = period_lock_date()
    if lock is None:
        return
    for raw in dates:
        d = _day(raw)
        if d is not None and d <= lock:
            raise HqReceiveError(
                "period_closed",
                f"บิลลงวันที่ {d.strftime('%d/%m/%Y')} อยู่ในงวดบัญชีที่ปิดแล้ว "
                f"(ล็อกถึง {lock.strftime('%d/%m/%Y')}) — แก้ไขไม่ได้",
            )


def pimas_is_paid(row: dict[str, Any]) -> bool:
    return bool(
        _flag(row.get("PAID")) == "Y"
        or str(row.get("VOUCNO2") or "").strip()
        or _num(row.get("CASHAMT")) > 0
        or _num(row.get("CHKAMT")) > 0
    )


def pimas_voucher_no(row: dict[str, Any]) -> str:
    return str(row.get("VOUCNO2") or "").strip()


def pimas_is_stamp_paid(row: dict[str, Any]) -> bool:
    """Paid only by a Kacc9 cash stamp — no payment voucher on the bill."""
    return pimas_is_paid(row) and not pimas_voucher_no(row)


def normalize_receive_pay_method(value: Any) -> str:
    raw = str(value or "credit").strip().lower()
    return "cash" if raw in {"cash", "ชำระสด", "สด"} else "credit"


def pimas_on_pay_note(row: dict[str, Any], *, old_noteno: str) -> bool:
    """NOTENO is a pay-note stamp when it is set and is not the stored supplier invoice."""
    current = str(row.get("NOTENO") or "").strip()
    return bool(current) and current != str(old_noteno or "").strip()


def assert_pimas_amendable(
    row: dict[str, Any], *, old_noteno: str, acctno: str, allow_paid: bool = False
) -> None:
    if _flag(row.get("CANCELED")) == "Y":
        raise HqReceiveError("pimas_canceled", "บิลนี้ถูกยกเลิกในระบบเก่าแล้ว แก้ไขไม่ได้")
    if str(row.get("ACCTNO") or "").strip() != acctno:
        raise HqReceiveError(
            "pimas_out_of_sync", "เจ้าหนี้ของบิลในระบบเก่าไม่ตรงกับระบบใหม่ — แก้ไขไม่ได้ กรุณาแจ้งทีมไอที"
        )
    paid = pimas_is_paid(row)
    if paid and not allow_paid:
        raise HqReceiveError(
            "payable_paid",
            "บิลนี้ชำระเจ้าหนี้แล้ว — บันทึกได้เฉพาะ admin/exec ที่เปิดจาก LINE "
            "และเฉพาะการแก้ที่ยอดเงินเท่าเดิม",
        )
    # NOTENO is pay-notes-owned. Empty = free. Matching the stored supplier
    # invoice (legacy HQ-receive write) is also free. Anything else is a stamp.
    current_note = str(row.get("NOTENO") or "").strip()
    if not paid and current_note and current_note != old_noteno:
        raise HqReceiveError(
            "payable_noted",
            f"บิลนี้ถูกผูกกับใบวางบิล/ใบชำระ ({current_note}) แล้ว — "
            "แก้ไขไม่ได้ (ยกเลิกใบวางบิลก่อน)",
        )
    if any(_flag(row.get(k)) == "Y" for k in ("POSTED1", "POSTED2", "DONE")):
        raise HqReceiveError(
            "period_closed",
            "บิลนี้ผ่านรายการบัญชี/ปิดงวดในระบบเก่าแล้ว — แก้ไขไม่ได้",
        )


def assert_pimas_vendor_doc_editable(row: dict[str, Any], *, acctno: str) -> None:
    """Vendor bill no./date may change after billing or payment; money and stamps stay.

    Still refused: canceled bill, creditor mismatch, posted / closed period.
    """
    if _flag(row.get("CANCELED")) == "Y":
        raise HqReceiveError("pimas_canceled", "บิลนี้ถูกยกเลิกในระบบเก่าแล้ว แก้ไขไม่ได้")
    if str(row.get("ACCTNO") or "").strip() != acctno:
        raise HqReceiveError(
            "pimas_out_of_sync", "เจ้าหนี้ของบิลในระบบเก่าไม่ตรงกับระบบใหม่ — แก้ไขไม่ได้ กรุณาแจ้งทีมไอที"
        )
    if any(_flag(row.get(k)) == "Y" for k in ("POSTED1", "POSTED2", "DONE")):
        raise HqReceiveError(
            "period_closed",
            "บิลนี้ผ่านรายการบัญชี/ปิดงวดในระบบเก่าแล้ว — แก้ไขไม่ได้",
        )


def _ce_day(value: Any) -> str:
    try:
        return normalize_keyed_ce_date(value, error_code="bad_date", error_label="วันที่") or ""
    except HqReceiveError:
        return str(value or "").strip()


def assert_paid_edit_neutral(
    head: dict[str, Any],
    old_receipt: dict[str, Any],
    new_receipt: dict[str, Any],
    plan: dict[str, Any],
    *,
    jourmode: str,
    billdate: datetime,
    renames_bill: bool,
    allow_pay_method: bool = False,
) -> None:
    """A paid bill may only change in ways that leave payment, VAT and stock as they are.

    Money is compared with the locked PARTS9 row (what was actually paid), not the overlay.
    """
    changed: list[str] = []
    for column, key, label in (
        ("BEFORETAX", "beforetax", "ยอดก่อน VAT"),
        ("TAX", "tax", "VAT"),
        ("AFTERTAX", "aftertax", "ยอดสุทธิ"),
    ):
        was, now = _num(head.get(column)), float(plan[key])
        if abs(was - now) > 0.005:
            changed.append(f"{label} {was:,.2f} → {now:,.2f}")

    def differs(key: str) -> bool:
        return str(old_receipt.get(key) or "").strip() != str(new_receipt.get(key) or "").strip()

    if differs("vendor_acctno"):
        changed.append("เจ้าหนี้")
    if renames_bill or clean_vendor_billno(old_receipt.get("vendor_billno")) != clean_vendor_billno(
        new_receipt.get("vendor_billno")
    ):
        changed.append("เลขที่บิล")
    if differs("doc_type") or _flag(head.get("JOURMODE")) != jourmode:
        changed.append("ประเภทเอกสาร")
    if (
        not allow_pay_method
        and normalize_receive_pay_method(old_receipt.get("pay_method"))
        != normalize_receive_pay_method(new_receipt.get("pay_method"))
    ):
        changed.append("วิธีชำระ")
    if _day(head.get("BILLDATE")) != billdate.date():
        changed.append("วันที่รับ")
    for key, label in (("vendor_bill_date", "วันที่บิล"), ("doc_date", "วันที่เอกสาร")):
        before = _ce_day(old_receipt.get(key))
        if before and before != _ce_day(new_receipt.get(key)):  # filling a blank is fine
            changed.append(label)
    for c in plan["stock_changes"]:
        changed.append(f"จำนวนรวม {c['bcode']} {c['old_qty']:,.2f} → {c['new_qty']:,.2f}")
    if changed:
        raise HqReceiveError(
            "paid_edit_not_neutral",
            "บิลนี้ชำระเจ้าหนี้แล้ว — แก้ได้เฉพาะรายการที่ไม่เปลี่ยนยอดเงิน เจ้าหนี้ เลขที่บิล วันที่ "
            f"และจำนวนรวมต่อสินค้า (ที่เปลี่ยน: {', '.join(changed)}) "
            "ถ้าต้องเปลี่ยนจริงให้ยกเลิกการชำระก่อน",
        )


def becomes_vat_bill(old_receipt: dict[str, Any], new_receipt: dict[str, Any]) -> bool:
    """The edit makes a bill that claimed no purchase VAT (ใบส่งของ / ไม่มี VAT) claim it."""
    return _is_vat(_num(new_receipt.get("vat")), new_receipt) and not _is_vat(
        _num(old_receipt.get("vat")), old_receipt
    )


# --------------------------------------------------------------------------
# Plan (dry-run)
# --------------------------------------------------------------------------


def plan_amend(old_receipt: dict[str, Any], new_receipt: dict[str, Any]) -> dict[str, Any]:
    """Validate and describe the change without touching PARTS9."""
    old_lines = assert_confirmable(old_receipt)
    new_plan = plan_receive(new_receipt)
    if new_plan.get("credit_note"):
        raise HqReceiveError(
            "amend_credit_note",
            "บิลที่แก้ไขมีรายการทำใบลดหนี้ — แก้ไขบิลที่ยืนยันแล้วไม่รองรับใบลดหนี้",
        )
    assert_amend_scope(old_lines, new_plan["lines"])
    assert_not_period_locked(old_receipt.get("receive_date"), new_receipt.get("receive_date"))
    old_stock = stock_by_bcode(old_lines)
    new_stock = stock_by_bcode(new_plan["lines"])
    stock_changes = [
        {
            "bcode": b,
            "old_qty": old_stock.get(b, 0.0),
            "new_qty": new_stock.get(b, 0.0),
            "delta": round(new_stock.get(b, 0.0) - old_stock.get(b, 0.0), 4),
        }
        for b in sorted(set(old_stock) | set(new_stock))
        if abs(new_stock.get(b, 0.0) - old_stock.get(b, 0.0)) > qty_tolerance()
    ]
    old_cost = _cost_by_bcode(old_lines)
    new_cost = _cost_by_bcode(new_plan["lines"])
    cost_changes = [
        {"bcode": b, "old_cost": old_cost.get(b), "new_cost": new_cost.get(b)}
        for b in sorted(set(old_cost) | set(new_cost))
        if abs((old_cost.get(b) or 0.0) - (new_cost.get(b) or 0.0)) > 0.00005
    ]
    return {
        **new_plan,
        "dry_run": True,
        "amend": True,
        "old_lines": old_lines,
        "stock_changes": stock_changes,
        "cost_changes": cost_changes,
        "po_changes": po_changes(old_lines, new_plan["lines"]),
    }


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
    return _num(row.get("QTYOH2"))


def _is_legacy_parts9_bn(billno: str, kcw_billno: str) -> bool:
    """True when PARTS9 ``BILLNO`` is the legacy BN* identity (vendor invoice in NOTENO)."""
    bn = str(billno or "").strip()
    kcw = str(kcw_billno or "").strip()
    separate_kcw = bool(kcw) and kcw.upper() != bn.upper()
    return bn.upper().startswith("BN") and not separate_kcw


_AMEND_PIMAS_HEAD_SQL = """
    SELECT
      LTRIM(RTRIM(BILLNO)) AS BILLNO, BILLDATE,
      LTRIM(RTRIM(COALESCE(ACCTNO,''))) AS ACCTNO,
      LTRIM(RTRIM(COALESCE(NOTENO,''))) AS NOTENO,
      LTRIM(RTRIM(COALESCE(REMARKS,''))) AS REMARKS,
      LTRIM(RTRIM(COALESCE(ACCTNAME,''))) AS ACCTNAME,
      LTRIM(RTRIM(COALESCE(ADDR1,''))) AS ADDR1,
      LTRIM(RTRIM(COALESCE(ADDR2,''))) AS ADDR2,
      CONVERT(float, COALESCE(BEFORETAX,0)) AS BEFORETAX,
      CONVERT(float, COALESCE(TAX,0)) AS TAX,
      CONVERT(float, COALESCE(AFTERTAX,0)) AS AFTERTAX,
      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(JOURMODE,'')))) AS JOURMODE,
      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(PAID,'')))) AS PAID,
      LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(VOUCNO2,'')))) AS VOUCNO2,
      CONVERT(float, COALESCE(CASHAMT,0)) AS CASHAMT,
      CONVERT(float, COALESCE(CHKAMT,0)) AS CHKAMT,
      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) AS CANCELED,
      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(POSTED1,'')))) AS POSTED1,
      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(POSTED2,'')))) AS POSTED2,
      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(DONE,'')))) AS DONE
    FROM dbo.PIMAS WITH (UPDLOCK, HOLDLOCK)
"""


def _iso_billdate(value: Any) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    day = _day(value)
    return day.isoformat() if day else ""


def _vendor_members(acctno: str) -> list[str]:
    """Exact creditor plus explicit VAT-pair siblings. Never a bare leading 7."""
    from src.hq_receive import db_v2

    key = str(acctno or "").strip().upper()
    if not key:
        return []
    members = [str(a or "").strip().upper() for a in db_v2.po_vendor_pool(key)]
    return [a for a in members if a] or [key]


def _pidet_scope_sql(acctno: str, billdate: Any) -> tuple[str, dict[str, Any]]:
    """PIDET belongs to this purchase: creditor (or VAT pair / blank) and bill date."""
    members = _vendor_members(acctno)
    params: dict[str, Any] = {}
    if not members:
        raise HqReceiveError(
            "pimas_out_of_sync",
            "เจ้าหนี้ของบิลในระบบเก่าไม่ตรงกับระบบใหม่ — แก้ไขไม่ได้ กรุณาแจ้งทีมไอที",
        )
    clauses = []
    for i, member in enumerate(members):
        key = f"pa{i}"
        clauses.append(f"LTRIM(RTRIM(COALESCE(ACCTNO,''))) = :{key}")
        params[key] = member
    # Blank PIDET.ACCTNO is this bill only when the bill date pins the line.
    clauses.append("LTRIM(RTRIM(COALESCE(ACCTNO,''))) = ''")
    sql = "(" + " OR ".join(clauses) + ")"
    iso = _iso_billdate(billdate)
    if iso:
        sql += " AND CONVERT(date, BILLDATE) = :bd"
        params["bd"] = iso
    return sql, params


def _pimas_own_sql(acctno: str, billdate: Any) -> tuple[str, dict[str, Any]]:
    """One purchase header: BILLNO is not unique across creditors."""
    acct = str(acctno or "").strip()
    if not acct:
        raise HqReceiveError(
            "pimas_out_of_sync",
            "เจ้าหนี้ของบิลในระบบเก่าไม่ตรงกับระบบใหม่ — แก้ไขไม่ได้ กรุณาแจ้งทีมไอที",
        )
    params: dict[str, Any] = {"a": acct}
    sql = " AND LTRIM(RTRIM(ACCTNO)) = :a"
    iso = _iso_billdate(billdate)
    if iso:
        sql += " AND CONVERT(date, BILLDATE) = :bd"
        params["bd"] = iso
    return sql, params


def _one_locked_pimas(rows: list[dict[str, Any]], *, billno: str, billdate: Any) -> dict[str, Any] | None:
    """Pick the one locked header. Two live rows for the same key fail closed."""
    if not rows:
        return None
    live = [r for r in rows if _flag(r.get("CANCELED")) != "Y"]
    pool = live or rows
    iso = _iso_billdate(billdate)
    if iso and len(pool) > 1:
        dated = [r for r in pool if _iso_billdate(r.get("BILLDATE")) == iso]
        if dated:
            pool = dated
    if len(pool) > 1:
        vendors = ", ".join(sorted({str(r.get("ACCTNO") or "").strip() or "?" for r in pool}))
        raise HqReceiveError(
            "ambiguous_billno",
            f"เลขบิล {billno} มีหลายรายการในระบบเก่า ({vendors}) — แก้ไขไม่ได้ กรุณาแจ้งทีมไอที",
            extra={"pimas_billno": billno, "vendors": vendors},
        )
    return pool[0]


def _lock_amend_pimas_header(
    conn,
    *,
    overlay_billno: str,
    vendor_billno: str,
    kcw_billno: str,
    acctno: str,
    billdate: Any = None,
) -> dict[str, Any] | None:
    """Lock the purchase PIMAS row for amend.

    Overlay ``pimas_billno`` may still be a legacy ``BN*`` after PARTS9 ``BILLNO``
    was renamed to the truncated vendor invoice (same shape as CN/DN stamp). Try
    current ``BILLNO``, then vendor invoice, then leading ``REMARKS`` KBN/BN stamp.
    ``BILLNO`` alone is not unique: the creditor is required on every lookup.
    """
    wanted = str(overlay_billno or "").strip()
    vendor = clean_vendor_billno(vendor_billno) or str(vendor_billno or "").strip()
    kcw = normalize_kcw_billno(kcw_billno) or str(kcw_billno or "").strip()
    acct = str(acctno or "").strip()
    if not acct:
        raise HqReceiveError(
            "pimas_out_of_sync",
            "เจ้าหนี้ของบิลในระบบเก่าไม่ตรงกับระบบใหม่ — แก้ไขไม่ได้ กรุณาแจ้งทีมไอที",
        )

    def _by_billno(bn: str) -> dict[str, Any] | None:
        bn = str(bn or "").strip()
        if not bn:
            return None
        rows = [
            dict(r)
            for r in conn.execute(
                text(
                    f"""
                    {_AMEND_PIMAS_HEAD_SQL}
                    WHERE LTRIM(RTRIM(BILLNO)) = :bn
                      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :bt
                      AND LTRIM(RTRIM(ACCTNO)) = :a
                    """
                ),
                {"bn": bn, "bt": BILLTYPE, "a": acct},
            ).mappings().all()
        ]
        return _one_locked_pimas(rows, billno=bn, billdate=billdate)

    def _by_remarks(stamp: str) -> dict[str, Any] | None:
        stamp = str(stamp or "").strip()
        if not stamp:
            return None
        rows = [
            dict(r)
            for r in conn.execute(
                text(
                    f"""
                    {_AMEND_PIMAS_HEAD_SQL}
                    WHERE LTRIM(RTRIM(COALESCE(REMARKS,''))) LIKE :pfx
                      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :bt
                      AND LTRIM(RTRIM(ACCTNO)) = :a
                    """
                ),
                {"pfx": stamp + "%", "bt": BILLTYPE, "a": acct},
            ).mappings().all()
        ]
        return _one_locked_pimas(rows, billno=stamp, billdate=billdate)

    head = _by_billno(wanted)
    if head:
        return head
    # PARTS9 already renamed to vendor invoice; overlay still points at BN*.
    if vendor and vendor.upper() != wanted.upper():
        head = _by_billno(vendor)
        if head:
            return head
    seen: set[str] = set()
    for stamp in (kcw, wanted):
        key = stamp.upper()
        if not key or key in seen:
            continue
        seen.add(key)
        head = _by_remarks(stamp)
        if head:
            return head
    return None


def _iclow_own_sql(
    *,
    lines: list[dict[str, Any]] | None,
    billno: str,
    acctno: str,
    billdate: Any,
) -> tuple[str, dict[str, Any]]:
    """PO rows received by this purchase. Short BILLNO stamps are shared across creditors."""
    ids = sorted({int(ln["iclow_id"]) for ln in lines or [] if ln.get("iclow_id")})
    if ids:
        return f"AND CONVERT(bigint, ID) IN ({', '.join(str(i) for i in ids)})", {}
    acct = str(acctno or "").strip()
    if not acct:
        raise HqReceiveError(
            "iclow_rcvdno_rename_failed",
            "ระบุเจ้าหนี้ของบิลไม่ได้ — ไม่เปลี่ยน RCVDNO ของ PO",
        )
    pidet_sql, pidet_params = _pidet_scope_sql(acct, billdate)
    pidet_sql = pidet_sql.replace("ACCTNO", "d.ACCTNO").replace("BILLDATE", "d.BILLDATE")
    return (
        f"""AND LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(VENDOR,'')))) = :own_vendor
            AND LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) IN (
                SELECT LTRIM(RTRIM(CONVERT(nvarchar(40), d.BCODE)))
                FROM dbo.PIDET d
                WHERE LTRIM(RTRIM(d.BILLNO)) = :own_bn
                  AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(d.BILLTYPE,'')))) = :bt
                  AND {pidet_sql}
            )""",
        {"own_vendor": acct, "own_bn": billno, "bt": BILLTYPE, **pidet_params},
    )


def _rename_purchase_billno(
    conn,
    *,
    old_billno: str,
    new_billno: str,
    acctno: str,
    lines: list[dict[str, Any]] | None = None,
    billdate: Any = None,
) -> None:
    """Rename purchase ``BILLNO`` on PIMAS/PIDET and retarget ICLOW.RCVDNO + child PO.

    Mirrors vendor CN/DN stamp: PIDET first, then PIMAS. Does not touch NOTENO/NOTEDATE.
    ``lines``: the posted lines, used to find this bill's own PO rows. Short invoice
    numbers are reused by other creditors, so RCVDNO alone is not this bill.
    """
    old_bn = str(old_billno or "").strip()
    new_bn = str(new_billno or "").strip()
    acct = str(acctno or "").strip()
    if not old_bn or not new_bn or old_bn.upper() == new_bn.upper():
        return
    if not acct:
        raise HqReceiveError(
            "billno_rename_failed",
            f"เปลี่ยนเลขที่บิลเจ้าหนี้ {old_bn} → {new_bn} ในระบบเก่าไม่สำเร็จ",
        )

    # Another creditor may already hold this invoice number. Refuse either way:
    # PARTS9 BILLNO is not a safe rename target while that number is live.
    clash = conn.execute(
        text(
            """
            SELECT TOP 1 LTRIM(RTRIM(BILLNO)) AS BILLNO
            FROM dbo.PIMAS WITH (UPDLOCK, HOLDLOCK)
            WHERE LTRIM(RTRIM(BILLNO)) = :b
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'
            """
        ),
        {"b": new_bn},
    ).mappings().first()
    if clash:
        raise HqReceiveError(
            "duplicate_vendor_bill",
            f"เลขที่บิล {new_bn} มีในระบบเก่าแล้ว — ไม่บันทึกซ้ำ",
        )

    pidet_sql, pidet_params = _pidet_scope_sql(acct, billdate)
    conn.execute(
        text(
            f"""
            UPDATE dbo.PIDET
            SET BILLNO = :new_bn
            WHERE LTRIM(RTRIM(BILLNO)) = :old_bn
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :bt
              AND {pidet_sql}
            """
        ),
        {"new_bn": new_bn, "old_bn": old_bn, "bt": BILLTYPE, **pidet_params},
    )
    own_sql, own_params = _pimas_own_sql(acct, billdate)
    res = conn.execute(
        text(
            f"""
            UPDATE dbo.PIMAS
            SET BILLNO = :new_bn
            WHERE LTRIM(RTRIM(BILLNO)) = :old_bn
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :bt
              {own_sql}
            """
        ),
        {"new_bn": new_bn, "old_bn": old_bn, "bt": BILLTYPE, **own_params},
    )
    if res.rowcount != 1:
        raise HqReceiveError(
            "billno_rename_failed",
            f"เปลี่ยนเลขที่บิลเจ้าหนี้ {old_bn} → {new_bn} ในระบบเก่าไม่สำเร็จ",
        )

    old_rcvd = rcvdno_for_billno(old_bn)
    new_rcvd = rcvdno_for_billno(new_bn)
    if old_rcvd and new_rcvd and old_rcvd != new_rcvd:
        # PIDET already carries the new BILLNO; scope PO rows to this bill only.
        scope_sql, scope_params = _iclow_own_sql(
            lines=lines, billno=new_bn, acctno=acct, billdate=billdate
        )
        try:
            conn.execute(
                text(
                    f"""
                    UPDATE dbo.ICLOW
                    SET RCVDNO = :new_rcvd
                    WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(RCVDNO,'')))) = :old_rcvd
                      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) = 'Y'
                      {scope_sql}
                    """
                ),
                {"new_rcvd": new_rcvd, "old_rcvd": old_rcvd, **scope_params},
            )
        except HqReceiveError:
            raise
        except Exception as exc:
            raise HqReceiveError(
                "iclow_rcvdno_rename_failed",
                f"เปลี่ยน RCVDNO ของ PO จาก {old_rcvd} → {new_rcvd} ไม่สำเร็จ",
            ) from exc

    # Child CN / claim / DN / tax rows link the purchase via PIMAS.PO = purchase BILLNO.
    # Same creditor only — another vendor can hold the same short invoice number.
    try:
        conn.execute(
            text(
                """
                UPDATE dbo.PIMAS
                SET PO = :new_bn
                WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(PO,'')))) = :old_bn
                  AND LTRIM(RTRIM(COALESCE(ACCTNO,''))) IN (:a, '')
                """
            ),
            {"new_bn": new_bn[:15], "old_bn": old_bn, "a": acct},
        )
    except Exception as exc:
        raise HqReceiveError(
            "po_ref_rename_failed",
            f"อัปเดตเอกสารอ้างอิงบิลซื้อ {old_bn} → {new_bn} ไม่สำเร็จ",
        ) from exc


def _reverse_iclow(conn, *, iclow_id: int, consumed: float, billno: str) -> None:
    """Undo what posting ``billno`` did to one ICLOW row (see ``_apply_iclow_receive``)."""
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
        raise HqReceiveError("iclow_missing", f"ไม่พบรายการ PO (ICLOW {iclow_id}) ในระบบเก่า — แก้ไขไม่ได้")
    if _flag(row.get("RECEIVED")) == "Y":
        rcvdno = str(row.get("RCVDNO") or "").strip()
        if rcvdno != rcvdno_for_billno(billno):
            raise HqReceiveError(
                "iclow_conflict",
                f"รายการ PO (ICLOW {iclow_id}) ถูกรับปิดโดยบิล {rcvdno or 'อื่น'} แล้ว — "
                "คืนยอดค้างรับให้บิลนี้ไม่ได้",
            )
        res = conn.execute(
            text(
                """
                UPDATE dbo.ICLOW
                SET RECEIVED = 'N', RCVDNO = NULL, RCVDDATE = NULL
                WHERE CONVERT(bigint, ID) = :iclow_id
                  AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) = 'Y'
                  AND LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(RCVDNO,'')))) = :bn
                """
            ),
            {"iclow_id": int(iclow_id), "bn": rcvdno_for_billno(billno)},
        )
        if res.rowcount != 1:
            raise HqReceiveError("iclow_conflict", f"เปิดยอดค้างรับ ICLOW {iclow_id} คืนไม่สำเร็จ")
        return
    if _flag(row.get("CANCELED")) == "Y":
        raise HqReceiveError(
            "iclow_conflict",
            f"รายการ PO (ICLOW {iclow_id}) ถูกปิดยอด/ยกเลิกแล้ว — คืนยอดค้างรับให้บิลนี้ไม่ได้",
        )
    if consumed <= qty_tolerance():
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
        {"qty": round(_num(row.get("QTY")) + consumed, 4), "iclow_id": int(iclow_id)},
    )
    if res.rowcount != 1:
        raise HqReceiveError("iclow_conflict", f"คืนยอดค้างรับ ICLOW {iclow_id} ไม่สำเร็จ")


def _move_product_vendor(
    conn, *, bcode: str, billno: str, old_acct: str, new_acct: str
) -> dict[str, Any]:
    """Follow a corrected creditor into ``ICMAS.VENDOR`` and unordered ICLOW rows.

    A later purchase, or a product already pointed at a third account, is left alone.
    """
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
    out = {"bcode": bcode, "old_vendor": current, "new_vendor": current, "waiting_rows": 0}
    if current.upper() not in {old_acct.upper(), new_acct.upper()}:
        return out
    latest = latest_stock_purchase(conn, bcode) or {}
    if str(latest.get("latest_billno") or "").strip().upper() != billno.upper():
        return out
    if current.upper() != new_acct.upper():
        conn.execute(
            text("UPDATE dbo.ICMAS SET VENDOR = :vendor WHERE LTRIM(RTRIM(BCODE)) = :bcode"),
            {"vendor": new_acct, "bcode": bcode},
        )
        out["new_vendor"] = new_acct
    waiting = conn.execute(
        text(
            """
            UPDATE dbo.ICLOW
            SET VENDOR = :vendor
            WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) = :bcode
              AND LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(VENDOR,'')))) = :old_vendor
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(ORDERED,'')))) <> 'Y'
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) <> 'Y'
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'
            """
        ),
        {"vendor": new_acct, "old_vendor": old_acct, "bcode": bcode},
    )
    out["waiting_rows"] = max(0, int(waiting.rowcount or 0))
    return out


# --------------------------------------------------------------------------
# Live write
# --------------------------------------------------------------------------


def rename_vendor_receive(
    receipt: dict[str, Any],
    new_billno: str,
    *,
    vendor_bill_date: str | None = None,
) -> dict[str, Any]:
    """Correct vendor bill number (and check dates) of a posted purchase.

    The KBN in ``REMARKS``, money, stock, cost, receive date (``PIMAS.BILLDATE``),
    pay-note stamp and payment voucher are not written. A bill with a credit note
    or claim is fine: its ``PO`` follows in ``_rename_purchase_billno``. Paid and
    pay-noted bills stay billed/paid; only a closed period still blocks the edit.
    ``vendor_bill_date`` lives in the overlay; PARTS9 keeps the goods-receive date.
    """
    new_bn = clean_vendor_billno(new_billno)
    overlay_billno = str(receipt.get("pimas_billno") or "").strip()
    if not new_bn:
        raise HqReceiveError("missing_vendor_billno", "กรอกเลขที่บิลเจ้าหนี้")
    if not overlay_billno or overlay_billno == "(preview)":
        raise HqReceiveError("missing_billno", "บิลนี้ไม่มีเลขที่บิลในระบบเก่า — แก้ไขไม่ได้")
    new_date = str(vendor_bill_date or receipt.get("vendor_bill_date") or "").strip()[:10]
    assert_not_period_locked(
        receipt.get("receive_date"),
        receipt.get("vendor_bill_date"),
        new_date,
    )
    out = {"pimas_billno": new_bn, "old_pimas_billno": overlay_billno}
    if not get_hq_receive_settings().write_enabled:
        return {**out, "status": "dry_run", "dry_run": True}

    acctno = str(receipt.get("vendor_acctno") or "").strip()
    kcw_id = str(receipt.get("kcw_billno") or "").strip()
    try:
        with writer_engine_for_branch("hq").begin() as conn:
            head = _lock_amend_pimas_header(
                conn,
                overlay_billno=overlay_billno,
                vendor_billno=str(receipt.get("vendor_billno") or ""),
                kcw_billno=kcw_id,
                acctno=acctno,
                billdate=receipt.get("receive_date"),
            )
            if not head:
                raise HqReceiveError(
                    "pimas_missing",
                    f"ไม่พบบิล {overlay_billno} ในระบบเก่า — แก้ไขไม่ได้ กรุณาแจ้งทีมไอที",
                )
            assert_pimas_vendor_doc_editable(head, acctno=acctno)
            head_day = head.get("BILLDATE")
            assert_not_period_locked(
                head_day.date() if isinstance(head_day, datetime) else head_day
            )
            billno = str(head.get("BILLNO") or "").strip()
            if new_bn.upper() != billno.upper():
                if _is_legacy_parts9_bn(billno, kcw_id):
                    raise HqReceiveError(
                        "legacy_bill_shape",
                        "บิลรูปแบบเก่า (เลข BN) แก้เฉพาะเลขที่บิลไม่ได้ — ให้ admin/exec ปลดล็อกแก้ไขบิล",
                    )
                _rename_purchase_billno(
                    conn,
                    old_billno=billno,
                    new_billno=new_bn,
                    acctno=acctno,
                    lines=receipt.get("lines") or [],
                    billdate=head.get("BILLDATE"),
                )
            else:
                new_bn = billno
                out["pimas_billno"] = billno
    except HqReceiveError:
        raise
    except (ProgrammingError, DBAPIError) as exc:
        hint = transfer_write_permission_hint(exc, branch="hq", tables="PIMAS/PIDET/ICLOW")
        if hint:
            raise HqReceiveError("permission_denied", hint) from exc
        logger.exception("HQ receive vendor bill rename failed (rolled back)")
        raise HqReceiveError(
            "sql_error",
            f"แก้ข้อมูลเอกสารในระบบเก่าไม่สำเร็จ: {sql_error_reason(exc)}. ยังไม่มีการแก้ไขใดๆ "
            "ลองใหม่ได้ หากยังไม่ได้ให้แจ้งทีมไอที",
        ) from exc
    return {**out, "status": "renamed", "dry_run": False}


def amend_vendor_receive(
    old_receipt: dict[str, Any],
    new_receipt: dict[str, Any],
    *,
    operator: str,
    known_jm0: list[str] | None = None,
    allow_paid: bool = False,
) -> dict[str, Any]:
    """Rewrite the posted PIMAS/PIDET of ``old_receipt`` to ``new_receipt`` (one transaction).

    ``known_jm0``: tax invoices the caller checked and found to cover other bills. Any
    other invoice that may cover this bill stops it from becoming a VAT bill.
    ``allow_paid``: the operator may edit a paid bill, limited to money-neutral changes.
    A stamp-only paid bill (no ``VOUCNO2``) may also change pay method; the false
    payment stamp is cleared and the bill is left unpaid.
    """
    plan = plan_amend(old_receipt, new_receipt)
    settings = get_hq_receive_settings()
    overlay_billno = str(old_receipt.get("pimas_billno") or "").strip()
    if not overlay_billno or overlay_billno == "(preview)":
        raise HqReceiveError("missing_billno", "บิลนี้ไม่มีเลขที่บิลในระบบเก่า — แก้ไขไม่ได้")

    # Lock/assert against the posted creditor; write the (possibly new) creditor.
    old_acctno = str(old_receipt.get("vendor_acctno") or "").strip()
    new_acctno = str(new_receipt.get("vendor_acctno") or "").strip() or old_acctno
    vendor_changed = bool(new_acctno) and new_acctno != old_acctno
    acctno = new_acctno  # PIDET / ICMAS.VENDOR / duplicate checks under target creditor
    # Legacy HQ-receive put supplier invoice in PIMAS.NOTENO (left-fit). New
    # posts leave NOTENO null and use the truncated invoice as BILLNO — compare
    # with the historical width so old rows still amend.
    old_noteno = clean_text(old_receipt.get("vendor_billno"), NOTENO_COL_LEN)
    new_vendor_doc = clean_vendor_billno(new_receipt.get("vendor_billno"))
    kcw_id = str(old_receipt.get("kcw_billno") or "").strip()
    # Provisional (dry-run / before PARTS9 resolve). Live path recomputes after
    # resolving a possible BILLNO rename that left overlay pimas_billno stale.
    billno = overlay_billno
    legacy_parts9_bn = _is_legacy_parts9_bn(billno, kcw_id)
    # New-shape: PARTS9 BILLNO is the trunc vendor — rename in place when it changes.
    # Legacy BN*: BILLNO stays; vendor invoice lives in NOTENO / overlay only.
    rename_billno = bool(
        new_vendor_doc
        and new_vendor_doc.upper() != billno.upper()
        and not legacy_parts9_bn
    )
    effective_billno = new_vendor_doc if rename_billno else billno
    if not settings.write_enabled:
        return {
            **plan,
            "status": "dry_run",
            "pimas_billno": effective_billno,
            "old_pimas_billno": overlay_billno if rename_billno else None,
            "vendor_billno_renamed": rename_billno,
            "pimas_billno_healed": False,
            "message": "HQ_RECEIVE_PIMAS_WRITE_ENABLED ยังปิด — ยังไม่เขียน PARTS9",
        }

    old_lines = plan["old_lines"]
    new_lines = plan["lines"]
    old_stock = stock_by_bcode(old_lines)
    new_stock = stock_by_bcode(new_lines)
    old_cost = _cost_by_bcode(old_lines)

    now = datetime.now()
    day = _day(new_receipt.get("receive_date")) or now.date()
    billdate = datetime(day.year, day.month, day.day)
    old_day = _day(old_receipt.get("receive_date"))
    date_changed = old_day is not None and old_day != day

    before = float(plan["beforetax"])
    tax = float(plan["tax"])
    after = float(plan["aftertax"])
    is_vat_bill = _is_vat(tax, new_receipt)
    jourmode = "1" if is_vat_bill else "2"
    pay_method = str(new_receipt.get("pay_method") or "credit").lower()
    cashed = "Y" if pay_method in {"cash", "ชำระสด", "สด"} else "N"
    bookno = BOOKNO_CASH if cashed == "Y" else BOOKNO_CREDIT
    # Keep overlay KBN/BN in REMARKS; never reallocate. Date may refresh.
    kcw_for_remarks = normalize_kcw_billno(kcw_id) or normalize_kcw_billno(billno)
    if kcw_for_remarks:
        remarks = format_pimas_remarks(kcw_for_remarks, day)
    else:
        remarks = format_pimas_remarks("", day)

    warnings: list[str] = []
    applied_stock: list[dict[str, Any]] = []
    applied_cost: list[dict[str, Any]] = []
    vendor_changes: list[dict[str, Any]] = []
    healed_pimas = False
    paid_bill: dict[str, str] | None = None
    tax_before: dict[str, Any] | None = None
    payment_stamp_cleared: dict[str, Any] | None = None
    engine = writer_engine_for_branch("hq")
    try:
        with engine.begin() as conn:
            head = _lock_amend_pimas_header(
                conn,
                overlay_billno=overlay_billno,
                vendor_billno=str(old_receipt.get("vendor_billno") or ""),
                kcw_billno=kcw_id,
                acctno=old_acctno,
                billdate=old_receipt.get("receive_date"),
            )
            if not head:
                raise HqReceiveError(
                    "pimas_missing",
                    f"ไม่พบบิล {overlay_billno} ในระบบเก่า — แก้ไขไม่ได้ กรุณาแจ้งทีมไอที",
                )
            # PARTS9 identity may already be the vendor invoice while overlay still
            # stores legacy BN* — heal before rename / line sync checks.
            billno = str(head.get("BILLNO") or "").strip()
            healed_pimas = bool(billno) and billno.upper() != overlay_billno.upper()
            legacy_parts9_bn = _is_legacy_parts9_bn(billno, kcw_id)
            rename_billno = bool(
                new_vendor_doc
                and new_vendor_doc.upper() != billno.upper()
                and not legacy_parts9_bn
            )
            effective_billno = new_vendor_doc if rename_billno else billno
            # Assert against the posted creditor (still old until UPDATE below).
            assert_pimas_amendable(
                head, old_noteno=old_noteno, acctno=old_acctno, allow_paid=allow_paid
            )
            pay_method_changed = normalize_receive_pay_method(
                old_receipt.get("pay_method")
            ) != normalize_receive_pay_method(new_receipt.get("pay_method"))
            correct_stamp = (
                allow_paid and pimas_is_stamp_paid(head) and pay_method_changed
            )
            if pimas_is_paid(head) and not correct_stamp:
                assert_paid_edit_neutral(
                    head,
                    old_receipt,
                    new_receipt,
                    plan,
                    jourmode=jourmode,
                    billdate=billdate,
                    renames_bill=rename_billno,
                )
                paid_bill = {
                    "voucno": pimas_voucher_no(head),
                    "noteno": str(head.get("NOTENO") or "").strip(),
                }
                warnings.append(
                    f"บิลนี้ชำระแล้ว{' (' + paid_bill['voucno'] + ')' if paid_bill['voucno'] else ''} "
                    "— แก้เฉพาะรายการ ยอดเงินและการชำระไม่เปลี่ยน"
                )
            elif correct_stamp:
                if pimas_on_pay_note(head, old_noteno=old_noteno):
                    note = str(head.get("NOTENO") or "").strip()
                    raise HqReceiveError(
                        "payable_noted",
                        f"บิลนี้ถูกผูกกับใบวางบิล/ใบชำระ ({note}) แล้ว — "
                        "แก้ไขไม่ได้ (ยกเลิกใบวางบิลก่อน)",
                    )
                assert_paid_edit_neutral(
                    head,
                    old_receipt,
                    new_receipt,
                    plan,
                    jourmode=jourmode,
                    billdate=billdate,
                    renames_bill=rename_billno,
                    allow_pay_method=True,
                )
                payment_stamp_cleared = {
                    "paid": _flag(head.get("PAID")),
                    "cashamt": _num(head.get("CASHAMT")),
                    "chkamt": _num(head.get("CHKAMT")),
                    "from": normalize_receive_pay_method(old_receipt.get("pay_method")),
                    "to": normalize_receive_pay_method(new_receipt.get("pay_method")),
                }
                warnings.append(
                    "แก้วิธีชำระแล้ว — ล้างสถานะชำระที่คีย์ไว้โดยยังไม่มีใบสำคัญจ่าย "
                    "บิลกลับเป็นยังไม่ชำระ ถ้าจ่ายเงินไปแล้วจริงให้แจ้งฝ่ายบัญชี"
                )
            new_acctname = clean_text(
                new_receipt.get("vendor_name") or old_receipt.get("vendor_name") or new_acctno,
                ACCTNAME_LEN,
            )
            if vendor_changed:
                new_acctname = _apmas_name_on_conn(conn, new_acctno)
            head_day = head.get("BILLDATE")
            assert_not_period_locked(
                head_day.date() if isinstance(head_day, datetime) else head_day
            )
            if becomes_vat_bill(old_receipt, new_receipt):
                # The bill row is locked, so an invoice posted since the caller's check
                # is visible here; one posted later is refused by ``source_has_vat``.
                for doc in _vendor_jm0(
                    conn,
                    vendor_acctno=old_acctno,
                    tax_inv_no="",
                    gr_billnos=[clean_text(bn, PO_LEN) for bn in (overlay_billno, billno)],
                    bcodes=[str(ln.get("bcode") or "") for ln in old_lines],
                ):
                    if doc["billno"] not in (known_jm0 or []):
                        raise HqReceiveError(
                            "amend_tax_concurrent",
                            f"มีใบกำกับ {doc['billno']} ของใบส่งของนี้ลงภาษีซื้อในระบบเก่าแล้ว — "
                            "เปลี่ยนเป็นบิล VAT ไม่ได้ ภาษีซื้อจะซ้ำ กรุณากดยกเลิกการแก้ไข "
                            "แล้วตรวจที่หน้ารอจัดการอีกครั้ง",
                        )

            posted_acct = str(head.get("ACCTNO") or old_acctno).strip()
            posted_day = head.get("BILLDATE")
            pidet_sql, pidet_params = _pidet_scope_sql(posted_acct, posted_day)
            rows = [
                dict(r)
                for r in conn.execute(
                    text(
                        f"""
                        SELECT CONVERT(int, LINE) AS LINE,
                               LTRIM(RTRIM(COALESCE(BCODE,''))) AS BCODE,
                               CONVERT(float, COALESCE(QTY,0)) AS QTY,
                               LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) AS CANCELED
                        FROM dbo.PIDET WITH (UPDLOCK, HOLDLOCK)
                        WHERE LTRIM(RTRIM(BILLNO)) = :bn
                          AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :bt
                          AND {pidet_sql}
                        ORDER BY LINE
                        """
                    ),
                    {"bn": billno, "bt": BILLTYPE, **pidet_params},
                ).mappings().all()
            ]
            active = [r for r in rows if _flag(r.get("CANCELED")) != "Y"]
            # The two systems must agree before we touch anything.
            expected = [
                (str(ln.get("bcode") or "").strip(), _money(ln)[0]) for ln in old_lines
            ]
            got = [(str(r["BCODE"]), _num(r["QTY"])) for r in active]
            if len(expected) != len(got) or any(
                e[0] != g[0] or abs(e[1] - g[1]) > 0.0001 for e, g in zip(expected, got)
            ):
                raise HqReceiveError(
                    "pidet_out_of_sync",
                    f"รายการสินค้าของบิล {billno} ในระบบเก่าไม่ตรงกับระบบใหม่ "
                    "(อาจถูกแก้ในระบบเก่าแล้ว) — แก้ไขไม่ได้ กรุณาแจ้งทีมไอทีให้ซิงค์ก่อน",
                )
            try:
                old_plan_after = plan_receive(old_receipt)["aftertax"]
            except HqReceiveError:
                old_plan_after = _num(old_receipt.get("net"))
            # PARTS9 must match the overlay we amend FROM, or already match the
            # target (catch-up after PARTS9 was corrected, e.g. VAT mode). Still
            # refuse when PARTS9 matches neither — never drop the money check.
            pimas_after = _num(head.get("AFTERTAX"))
            matches_old = abs(pimas_after - float(old_plan_after)) <= _MONEY_TOL
            matches_new = abs(pimas_after - float(after)) <= _MONEY_TOL
            if not matches_old and not matches_new:
                raise HqReceiveError(
                    "pimas_out_of_sync",
                    f"ยอดสุทธิบิล {billno} ในระบบเก่า ({pimas_after:,.2f}) "
                    f"ไม่ตรงกับระบบใหม่ ({float(old_plan_after):,.2f}) "
                    f"และไม่ตรงกับยอดที่กำลังบันทึก ({float(after):,.2f}) "
                    "— แก้ไขไม่ได้ กรุณาแจ้งทีมไอที",
                )

            # Collision under the *target* creditor (exclude self). Fires when the
            # vendor invoice changes, or when only the creditor changes onto a code
            # that already has the same invoice.
            need_dup_check = bool(new_vendor_doc) and (
                vendor_changed
                or new_vendor_doc != old_noteno
                or new_vendor_doc.upper() != billno.upper()
            )
            if need_dup_check:
                dup = conn.execute(
                    text(
                        """
                        SELECT TOP 1 LTRIM(RTRIM(BILLNO)) AS BILLNO
                        FROM dbo.PIMAS WITH (UPDLOCK, HOLDLOCK)
                        WHERE LTRIM(RTRIM(ACCTNO)) = :a
                          AND (
                            LTRIM(RTRIM(COALESCE(NOTENO,''))) = :n
                            OR LTRIM(RTRIM(BILLNO)) = :n
                          )
                          AND BILLDATE = :d
                          AND LTRIM(RTRIM(BILLNO)) <> :bn
                          AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'
                          AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :bt
                        """
                    ),
                    {
                        "a": new_acctno,
                        "n": new_vendor_doc,
                        "d": billdate,
                        "bn": billno,
                        "bt": BILLTYPE,
                    },
                ).mappings().first()
                if dup:
                    raise HqReceiveError(
                        "duplicate_vendor_bill",
                        f"บิลเจ้าหนี้ {new_vendor_doc} ถูกบันทึกเป็น {dup.get('BILLNO')} "
                        f"ของ {new_acctno} ในระบบเก่าแล้ว — ไม่บันทึกซ้ำ",
                    )

            for line in new_lines:
                bcode = str(line.get("bcode") or "").strip()
                if not bcode or not _fetch_icmas_row(conn, bcode):
                    raise HqReceiveError("missing_icmas", f"ไม่พบรหัส {bcode} ใน ICMAS")

            # PIDET writes fire trg_PIDET_sync_icmas_qtyoh2 (QTYOH2 rebuilt from the ledger),
            # so on-hand must be read before PIDET changes or the delta lands twice.
            qty_before = {
                b: _locked_qtyoh2(conn, b) for b in sorted(set(old_stock) | set(new_stock))
            }
            # Same reason: "the purchase before this bill" is only visible before the write.
            kept_vendors = {
                b: kept_product_vendor(conn, b, billdate=billdate)
                for b in sorted(set(new_stock) - set(old_stock))
            }

            # ---- Rename PARTS9 identity when trunc vendor invoice changes (new-shape) ----
            # Rename while the row still has the old ACCTNO (PIDET filter uses old).
            if rename_billno:
                _rename_purchase_billno(
                    conn,
                    old_billno=billno,
                    new_billno=effective_billno,
                    acctno=posted_acct,
                    lines=old_lines,
                    billdate=posted_day,
                )

            # Legacy BN*: keep BILLNO; refresh NOTENO only when it still holds the old invoice
            # (pay-noted stamps already refused above). New-shape leaves NOTENO null.
            legacy_noteno_sql = ""
            legacy_noteno_params: dict[str, Any] = {}
            if (
                legacy_parts9_bn
                and new_vendor_doc
                and new_vendor_doc != old_noteno
                and str(head.get("NOTENO") or "").strip() == old_noteno
            ):
                legacy_noteno_sql = ", NOTENO = :noteno"
                legacy_noteno_params["noteno"] = clean_text(new_vendor_doc, NOTENO_COL_LEN)

            # ---- PIMAS header (effective BILLNO after optional rename); never NOTEDATE ----
            vendor_sql = ""
            vendor_params: dict[str, Any] = {}
            if vendor_changed:
                vendor_sql = ", ACCTNO = :acctno, ACCTNAME = :acctname"
                vendor_params = {"acctno": new_acctno[:10], "acctname": new_acctname}
            # Tax snapshot: kept as posted. Only an explicit creditor change, or a bill
            # that first becomes a VAT bill here, takes today's registry.
            current_remarks = str(head.get("REMARKS") or "").strip()
            remarks = format_pimas_remarks(kcw_for_remarks or "", day, current=current_remarks)
            if paid_bill is None and (vendor_changed or is_vat_bill):
                snap = vendor_tax.snapshot_from_pimas(head)
                if vendor_changed or (
                    not remarks_has_tax_data(current_remarks)
                    and becomes_vat_bill(old_receipt, new_receipt)
                ):
                    tax_before = {**snap, "remarks": current_remarks}
                    ident = (
                        vendor_tax.load_tax_identity(
                            conn, new_acctno, extraction_id=new_receipt.get("extraction_id")
                        )
                        if is_vat_bill
                        else {}
                    )
                    taxc = vendor_tax.pimas_tax_columns(ident, new_acctname)
                    remarks = format_pimas_remarks(
                        kcw_for_remarks or "", day, tax_id=ident.get("tax_id")
                    )
                    if vendor_changed or (taxc["params"] and not snap["address"]):
                        vendor_sql += ", ADDR1 = :addr1, ADDR2 = :addr2"
                        vendor_params.update(
                            addr1=taxc["params"].get("addr1"), addr2=taxc["params"].get("addr2")
                        )
                    if vendor_changed:
                        vendor_params["acctname"] = taxc["acctname"]
                    elif taxc["params"] and not snap["branch_code"]:
                        vendor_sql += ", ACCTNAME = :acctname"
                        vendor_params["acctname"] = taxc["acctname"]
                    warnings.extend(vendor_tax.tax_warnings(ident))
                elif not snap["tax_id"]:
                    warnings.extend(
                        vendor_tax.tax_warnings({**snap, "issues": ["tax_id_missing"]})
                    )
            # Header still has the posted creditor and receive date until this UPDATE.
            own_sql, own_params = _pimas_own_sql(posted_acct, posted_day)
            if paid_bill is not None:
                # Paid: totals, dates, REMARKS and every payment field stay exactly as they are.
                updated = conn.execute(
                    text(
                        f"""
                        UPDATE dbo.PIMAS SET LINES = :lines, DISCOUNT = :discount
                        WHERE LTRIM(RTRIM(BILLNO)) = :bn
                          AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :bt
                          {own_sql}
                        """
                    ),
                    {
                        "lines": len(new_lines),
                        "discount": float(plan.get("discount") or 0),
                        "bn": effective_billno,
                        "bt": BILLTYPE,
                        **own_params,
                    },
                )
            else:
                updated = conn.execute(
                    text(
                        f"""
                        UPDATE dbo.PIMAS
                        SET JOURMODE = :jourmode, JOURDATE = :billdate, BILLDATE = :billdate,
                            BOOKNO = :bookno, LINES = :lines,
                            DISCOUNT = :discount, BEFORETAX = :beforetax, VAT = :vat,
                            TAX = :tax, AFTERTAX = :aftertax,
                            CASHED = :cashed, DUEAMT = :dueamt,
                            REMARKS = :remarks
                            {legacy_noteno_sql}
                            {vendor_sql}
                        WHERE LTRIM(RTRIM(BILLNO)) = :bn
                          AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :bt
                          {own_sql}
                        """
                    ),
                    {
                        "jourmode": jourmode,
                        "billdate": billdate,
                        "bookno": bookno,
                        "lines": len(new_lines),
                        "discount": float(plan.get("discount") or 0),
                        "beforetax": before,
                        "vat": 7.0 if is_vat_bill else 0.0,
                        "tax": tax,
                        "aftertax": after,
                        "cashed": cashed,
                        "dueamt": 0 if cashed == "Y" else after,
                        "remarks": remarks,
                        "bn": effective_billno,
                        "bt": BILLTYPE,
                        **legacy_noteno_params,
                        **vendor_params,
                        **own_params,
                    },
                )
            if updated.rowcount != 1:
                raise HqReceiveError(
                    "pimas_update_failed",
                    f"แก้ไขหัวบิล {effective_billno} ในระบบเก่าไม่สำเร็จ",
                )
            if payment_stamp_cleared is not None:
                cleared = conn.execute(
                    text(
                        f"""
                        UPDATE dbo.PIMAS
                        SET PAID = 'N', PAYSTAT = '', CASHAMT = 0, CHKAMT = 0,
                            VOUCNO2 = '', VOUCDATE2 = NULL
                        WHERE LTRIM(RTRIM(BILLNO)) = :bn
                          AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :bt
                          AND ISNULL(LTRIM(RTRIM(COALESCE(VOUCNO2,''))), '') = ''
                          {own_sql}
                        """
                    ),
                    {"bn": effective_billno, "bt": BILLTYPE, **own_params},
                )
                if cleared.rowcount != 1:
                    raise HqReceiveError(
                        "pimas_update_failed",
                        f"ล้างสถานะชำระของบิล {effective_billno} ไม่สำเร็จ — บิลอาจถูกออกใบสำคัญจ่ายแล้ว",
                    )

            # ---- PIDET rows by LINE (update / insert / soft-cancel surplus) ----
            by_line = {int(r["LINE"]): r for r in rows}
            def pidet_values(i, line, product):
                working = _apply_resolved_mtp(line, product)
                qty, _cost, amount = _money(working)
                ui, mtp, price = _pidet_ui_mtp_price(working, product)
                return {
                    "jourmode": jourmode,
                    "billdate": billdate,
                    "billtype": BILLTYPE,
                    "billno": effective_billno,
                    "line": i * 10,
                    "bcode": str(working.get("bcode") or "").strip(),
                    "pcode": product.get("PCODE") or None,
                    "mcode": product.get("MCODE") or None,
                    "detail": (working.get("descr") or "")[:60],
                    "location1": str(product.get("LOCATION1") or "")[:10] or None,
                    "isvat": "Y" if is_vat_bill else "N",
                    "qty": qty,
                    "ui": ui,
                    "mtp": mtp,
                    "price": price,
                    "xprice": price,
                    "vat": 7.0 if is_vat_bill else 0.0,
                    "amount": amount,
                    # PIDET.ACCTNO = Supp No. in PARTS9 purchase history.
                    "acctno": (acctno or "")[:10] or None,
                }
            pidet_update = text(
                f"""
                UPDATE dbo.PIDET
                SET JOURMODE = :jourmode, JOURDATE = :billdate, BILLDATE = :billdate,
                    BCODE = :bcode, PCODE = :pcode, MCODE = :mcode, DETAIL = :detail,
                    LOCATION1 = :location1, ISVAT = :isvat,
                    QTY = :qty, UI = :ui, MTP = :mtp, PRICE = :price, XPRICE = :xprice,
                    VAT = :vat, AMOUNT = :amount, ACCTNO = :acctno, CANCELED = 'N'
                WHERE LTRIM(RTRIM(BILLNO)) = :billno
                  AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :billtype
                  AND CONVERT(int, LINE) = :line
                  AND {pidet_sql}
                """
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
            for i, line in enumerate(new_lines, start=1):
                product = _fetch_icmas_row(conn, str(line.get("bcode") or "").strip()) or {}
                values = pidet_values(i, line, product)
                if i * 10 in by_line:
                    res = conn.execute(pidet_update, {**values, **pidet_params})
                    if res.rowcount != 1:
                        raise HqReceiveError(
                            "pidet_update_failed",
                            f"แก้ไขรายการที่ {i} ของบิล {effective_billno} ไม่สำเร็จ",
                        )
                else:
                    conn.execute(pidet_insert, values)
            for line_no in sorted(by_line):
                if line_no % 10 == 0 and 1 <= line_no // 10 <= len(new_lines):
                    continue
                if _flag(by_line[line_no].get("CANCELED")) == "Y":
                    continue
                conn.execute(
                    text(
                        f"""
                        UPDATE dbo.PIDET SET CANCELED = 'Y'
                        WHERE LTRIM(RTRIM(BILLNO)) = :billno
                          AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :billtype
                          AND CONVERT(int, LINE) = :line
                          AND {pidet_sql}
                        """
                    ),
                    {
                        "billno": effective_billno,
                        "billtype": BILLTYPE,
                        "line": line_no,
                        **pidet_params,
                    },
                )

            # ---- ICMAS: stock by DELTA only; cost stamp/VENDOR only while this bill set cost ----
            new_cost = _cost_by_bcode(new_lines)
            vendor_acct = (acctno or "")[:10] or None
            vat_mode = str(
                new_receipt.get("vat_mode")
                or old_receipt.get("vat_mode")
                or ("non_vat" if not is_vat_bill else "inclusive")
            ).lower()
            new_line_by_bcode = cost_line_by_bcode(new_lines)
            for bcode in sorted(set(old_stock) | set(new_stock)):
                delta = round(new_stock.get(bcode, 0.0) - old_stock.get(bcode, 0.0), 4)
                cost_moved = abs((old_cost.get(bcode) or 0.0) - (new_cost.get(bcode) or 0.0)) > 0.00005
                if abs(delta) <= qty_tolerance() and not cost_moved:
                    continue
                try:
                    cur = conn.execute(
                        text(
                            """
                            SELECT CONVERT(float, COALESCE(QTYOH2,0)) AS QTYOH2,
                                   CONVERT(float, COALESCE(COSTLAST,0)) AS COSTLAST
                            FROM dbo.ICMAS WITH (UPDLOCK, ROWLOCK)
                            WHERE LTRIM(RTRIM(BCODE)) = :bcode
                            """
                        ),
                        {"bcode": bcode},
                    ).mappings().first()
                    has_cost = True
                except Exception:
                    cur = conn.execute(
                        text(
                            """
                            SELECT CONVERT(float, COALESCE(QTYOH2,0)) AS QTYOH2
                            FROM dbo.ICMAS WITH (UPDLOCK, ROWLOCK)
                            WHERE LTRIM(RTRIM(BCODE)) = :bcode
                            """
                        ),
                        {"bcode": bcode},
                    ).mappings().first()
                    has_cost = False
                if not cur:
                    raise HqReceiveError("missing_icmas", f"ไม่พบรหัส {bcode} ใน ICMAS")
                qty_now = qty_before[bcode]
                qty_new = round(qty_now + delta, 4)
                if delta < 0 and qty_new < -qty_tolerance():
                    raise HqReceiveError(
                        "stock_insufficient",
                        f"ลดจำนวนรับ {bcode} ไม่ได้: สต็อกคงเหลือ {qty_now:,.2f} "
                        f"แต่ต้องหักออก {abs(delta):,.2f} (สินค้าถูกขาย/ย้ายออกไปแล้ว)",
                    )
                sets = ["QTYOH2 = :qty"]
                params: dict[str, Any] = {"qty": qty_new, "bcode": bcode}
                new_c = new_cost.get(bcode)
                old_c = old_cost.get(bcode)
                if has_cost and cost_moved and new_c and new_c > 0:
                    last = _num(cur.get("COSTLAST"))
                    # Equal cost alone does not prove this bill set it: a later purchase at the
                    # same price would get its cost and DATELAST pulled back to this bill.
                    newest = latest_stock_purchase(conn, bcode) or {}
                    newest_day = _day(newest.get("billdate"))
                    if newest_day is not None and newest_day > billdate.date():
                        warnings.append(
                            f"มีบิลซื้อ {bcode} ใหม่กว่า ({newest.get('latest_billno')}) — ไม่แก้ทุนล่าสุดในสินค้า "
                            f"(ทุนบิลนี้เปลี่ยน {old_c or 0:,.4f} → {new_c:,.4f})"
                        )
                    elif old_c is None or abs(last - old_c) <= 0.0051:
                        ln = new_line_by_bcode.get(bcode) or {}
                        mtp = float(ln.get("mtp") or 1) or 1.0
                        bill_unit = resolve_bill_unit_price(ln)
                        costs = icmas_purchase_costs(
                            unit_cost=new_c,
                            bill_price=bill_unit if bill_unit > 0 else None,
                            mtp=mtp,
                            vat_mode=vat_mode,
                            billdate=billdate,
                        )
                        sets.append("COSTLAST = :cost")
                        params["cost"] = costs.get("costlast", new_c)
                        if costs.get("costnet") is not None:
                            sets.append("COSTNET = :costnet")
                            params["costnet"] = costs["costnet"]
                        if costs.get("costset1") is not None:
                            sets.append("COSTSET1 = :costset1")
                            params["costset1"] = costs["costset1"]
                        if costs.get("datelast") is not None:
                            sets.append("DATELAST = :datelast")
                            params["datelast"] = costs["datelast"]
                        # Lines already on the bill set their creditor at confirm; a changed
                        # creditor is settled below, with its own guards.
                        if vendor_acct and bcode not in old_stock:
                            kept = kept_vendors[bcode]
                            if kept is None:
                                sets.append("VENDOR = :vendor")
                                params["vendor"] = vendor_acct
                            elif kept.upper() != vendor_acct.upper():
                                warnings.append(kept_vendor_warning(bcode, kept))
                        applied_cost.append({"bcode": bcode, "old_cost": last, "new_cost": new_c})
                    else:
                        warnings.append(
                            f"ทุนล่าสุด {bcode} ({last:,.4f}) ถูกอัปเดตโดยบิลอื่นแล้ว — ไม่แก้ทุนในสินค้า "
                            f"(ทุนบิลนี้เปลี่ยน {old_c or 0:,.4f} → {new_c:,.4f})"
                        )
                elif cost_moved and not new_c:
                    warnings.append(f"รายการ {bcode} ถูกนำออกจากบิล — ตรวจทุนล่าสุดในสินค้าด้วยตนเอง")
                conn.execute(
                    text(f"UPDATE dbo.ICMAS SET {', '.join(sets)} WHERE LTRIM(RTRIM(BCODE)) = :bcode"),
                    params,
                )
                if abs(delta) > qty_tolerance():
                    applied_stock.append(
                        {"bcode": bcode, "old_qty": old_stock.get(bcode, 0.0),
                         "new_qty": new_stock.get(bcode, 0.0), "delta": delta,
                         "qtyoh2_before": qty_now, "qtyoh2_after": qty_new}
                    )

            if vendor_changed:
                for bcode in sorted(set(old_stock) & set(new_stock)):
                    moved = _move_product_vendor(
                        conn,
                        bcode=bcode,
                        billno=effective_billno,
                        old_acct=old_acctno[:10],
                        new_acct=new_acctno[:10],
                    )
                    if moved["new_vendor"] != moved["old_vendor"] or moved["waiting_rows"]:
                        vendor_changes.append(moved)
                    elif moved["new_vendor"].upper() != new_acctno[:10].upper():
                        warnings.append(
                            f"เจ้าหนี้ในแฟ้มสินค้า {bcode} คงเป็น {moved['old_vendor'] or '(ว่าง)'} "
                            "— มีบิลซื้อใหม่กว่า หรือไม่ได้อ้างอิงเจ้าหนี้เดิมของบิลนี้"
                        )

            # Product มีภาษี follows this bill only while it is still the latest stock purchase.
            # A delivery-note GR leaves the flag until a tax invoice has matched that GR.
            isvat_target = product_isvat_for_receipt(new_receipt, tax)
            for bcode in sorted(set(old_stock) | set(new_stock)):
                if float(new_stock.get(bcode) or 0) > 0:
                    if is_delivery_note(new_receipt):
                        if gr_bill_tax_matched(conn, effective_billno, bcode):
                            stamp_icmas_isvat_for_bill(
                                conn,
                                bcode=bcode,
                                billno=effective_billno,
                                isvat="Y",
                            )
                        continue
                    stamp_icmas_isvat_for_bill(
                        conn,
                        bcode=bcode,
                        billno=effective_billno,
                        isvat=isvat_target,
                    )
                    continue
                # Line left this bill: follow the purchase that is latest now.
                latest = latest_stock_purchase(conn, bcode)
                if not latest:
                    continue
                latest_bn = str(latest.get("latest_billno") or "").strip()
                jourmode = str(latest.get("jourmode") or "").strip()
                if jourmode == "1" or gr_bill_tax_matched(conn, latest_bn, bcode):
                    write_icmas_isvat(conn, bcode, "Y")

            # ---- ICLOW: only PO lines whose consumption changed; reverse then re-apply ----
            # After an optional BILLNO rename, RCVDNO already points at effective_billno.
            new_by_iclow = {int(ln["iclow_id"]): ln for ln in new_lines if ln.get("iclow_id")}
            old_po = po_consumption(old_lines)
            for change in plan["po_changes"]:
                iclow_id = int(change["iclow_id"])
                if iclow_id in old_po:
                    _reverse_iclow(
                        conn,
                        iclow_id=iclow_id,
                        consumed=old_po[iclow_id][0],
                        billno=effective_billno,
                    )
                if iclow_id in new_by_iclow:
                    _apply_iclow_receive(
                        conn,
                        iclow_id=iclow_id,
                        line=new_by_iclow[iclow_id],
                        rcvdno=rcvdno_for_billno(effective_billno),
                        rcvddate=billdate,
                    )

            if date_changed:
                try:
                    # Received PO rows keep the posted creditor; PIDET dates already follow the edit.
                    scope_sql, scope_params = _iclow_own_sql(
                        lines=old_lines,
                        billno=effective_billno,
                        acctno=posted_acct,
                        billdate=billdate,
                    )
                    conn.execute(
                        text(
                            f"""
                            UPDATE dbo.ICLOW SET RCVDDATE = :d
                            WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(RCVDNO,'')))) = :bn
                              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) = 'Y'
                              {scope_sql}
                            """
                        ),
                        {
                            "d": billdate,
                            "bn": rcvdno_for_billno(effective_billno),
                            **scope_params,
                        },
                    )
                except Exception:
                    warnings.append("ปรับวันที่รับของใน PO ไม่สำเร็จ (ไม่กระทบสต็อก/ยอดค้างรับ)")
    except HqReceiveError:
        raise
    except (ProgrammingError, DBAPIError) as exc:
        hint = transfer_write_permission_hint(exc, branch="hq", tables="PIMAS/PIDET/ICMAS/ICLOW")
        if hint:
            raise HqReceiveError("permission_denied", hint) from exc
        logger.exception("HQ receive PIMAS amend failed (rolled back)")
        msg = (
            f"แก้ไขบิลในระบบเก่าไม่สำเร็จ: {sql_error_reason(exc)}. "
            "ยังไม่มีการแก้ไขใดๆ (ไม่เปลี่ยนสต็อก ยอดเจ้าหนี้ หรือ PO) "
            "สามารถกดบันทึกใหม่ได้ หากยังไม่ได้ให้แจ้งทีมไอที"
        )
        raise HqReceiveError("sql_error", msg) from exc

    identity_changed = rename_billno or healed_pimas
    return {
        "status": "amended",
        "dry_run": False,
        "pimas_billno": effective_billno,
        "old_pimas_billno": overlay_billno if identity_changed else None,
        "vendor_billno_renamed": rename_billno,
        "pimas_billno_healed": healed_pimas,
        "kcw_billno": kcw_id or billno,
        "vendor_acctno": acctno,
        "line_count": len(new_lines),
        "beforetax": before,
        "tax": tax,
        "aftertax": after,
        "old_aftertax": float(old_plan_after),
        "stock_changes": applied_stock,
        "cost_changes": applied_cost or plan["cost_changes"],
        "cost_applied": applied_cost,
        "paid_bill": paid_bill,
        "payment_stamp_cleared": payment_stamp_cleared,
        "tax_snapshot_before": tax_before,
        "po_changes": plan["po_changes"],
        "vendor_changes": vendor_changes,
        "warnings": warnings,
        "lines": new_lines,
    }
