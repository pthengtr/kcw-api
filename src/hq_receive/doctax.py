"""Service 2 — DO → Tax Invoice matching + unified follow-up queue.

A delivery note (ใบส่งของ, รอใบกำกับ) posts a GR stock bill (JOURMODE=2).
The later tax invoice posts PARTS9 JOURMODE=0 (VAT documentary, no stock bump)
plus overlay tax_invoice_docs / allocations. See docs/hq-receive-gr-jm0.md.
"""
from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timezone
from typing import Any

from src.hq_receive import db, db_v2
from src.hq_receive.guards import HqReceiveError
from src.hq_receive.legacy_text import PO_LEN, clean_text, clean_vendor_billno
from src.hq_receive.rules import (
    line_received_qty,
    normalize_keyed_ce_date,
    qty_tolerance,
    total_tolerance,
)

logger = logging.getLogger(__name__)

_ANOMALY_KINDS = frozenset({"discrepancy", "amount_variance", "other"})
_QUEUE_FETCH_LIMIT = 400


def _remaining_for_receipt(receipt_id: str, *, net: float | None = None) -> float:
    """Uninvoiced net balance on a DO receipt (net - allocated)."""
    rid = str(receipt_id or "").strip()
    if net is None:
        try:
            receipt = db.get_receipt(rid)
            net_val = float(receipt.get("net") or 0)
        except HqReceiveError:
            return 0.0
    else:
        net_val = float(net or 0)
    allocated = sum(
        float(a.get("allocated_net") or 0) for a in db_v2.list_tax_allocations(receipt_id=rid)
    )
    return round(max(0.0, net_val - allocated), 2)


def _remaining_balances(
    receipt_nets: dict[str, float], allocations: list[dict[str, Any]] | None = None
) -> dict[str, float]:
    """receipt_id → remaining uninvoiced net, from one batched allocation query."""
    if not receipt_nets:
        return {}
    if allocations is None:
        allocations = db_v2.list_tax_allocations_for_receipts(list(receipt_nets.keys()))
    allocated: dict[str, float] = {rid: 0.0 for rid in receipt_nets}
    for a in allocations:
        rid = str(a.get("receipt_id") or "")
        if rid in allocated:
            allocated[rid] += float(a.get("allocated_net") or 0)
    return {
        rid: round(max(0.0, float(net or 0) - allocated.get(rid, 0.0)), 2)
        for rid, net in receipt_nets.items()
    }


def _allocated_qty_by_receipt(
    receipt_ids: list[str], allocations: list[dict[str, Any]] | None = None
) -> dict[str, dict[int, float]]:
    """receipt_id → line_no → qty already on tax invoices, from one batched query."""
    out: dict[str, dict[int, float]] = {str(rid): {} for rid in receipt_ids}
    if allocations is None:
        allocations = db_v2.list_tax_allocations_for_receipts(list(out.keys()))
    for a in allocations:
        used = out.get(str(a.get("receipt_id") or ""))
        if used is None:
            continue
        for ln in a.get("line_allocations") or []:
            try:
                no = int(ln.get("line_no") or 0)
            except (TypeError, ValueError):
                continue
            if no <= 0:
                continue
            used[no] = round(used.get(no, 0.0) + float(ln.get("qty") or 0), 4)
    return out


def _is_held(line: dict[str, Any]) -> bool:
    return str(line.get("status") or "ok").lower() == "hold"


def _open_lines_for_receipt(
    receipt: dict[str, Any], used: dict[int, float] | None = None
) -> list[dict[str, Any]]:
    """DO lines with remaining qty open for tax-invoice allocation.

    ``unit_net`` is the line's share of the DO net per unit, in the same money the
    DO balance uses (inc-VAT, after header discount). ``cost`` is ex-VAT.
    """
    rid = str(receipt.get("receipt_id") or "")
    if used is None:
        used = _allocated_qty_by_receipt([rid]).get(rid, {})
    # Held lines never reached the GR, so there is nothing to invoice.
    lines = [ln for ln in receipt.get("lines") or [] if not _is_held(ln)]
    amount_total = sum(float(ln.get("amount") or 0) for ln in lines)
    net_ratio = float(receipt.get("net") or 0) / amount_total if amount_total > 0 else 0.0
    rows: list[dict[str, Any]] = []
    for ln in lines:
        try:
            no = int(ln.get("line_no") or 0)
        except (TypeError, ValueError):
            no = 0
        if no <= 0:
            continue
        received = line_received_qty(ln)
        rem = round(max(0.0, received - used.get(no, 0.0)), 4)
        line_net = float(ln.get("amount") or 0) * net_ratio
        rows.append(
            {
                "receipt_id": rid,
                "line_no": no,
                "bcode": ln.get("bcode"),
                "descr": ln.get("descr") or "",
                "ui": ln.get("ui"),
                "mtp": ln.get("mtp") or 1,
                "cost": ln.get("unit_cost_4dp") or ln.get("cost") or 0,
                "amount": ln.get("amount") or 0,
                "received_qty": received,
                "allocated_qty": used.get(no, 0.0),
                "remaining_qty": rem,
                "unit_net": round(line_net / received, 6) if received > 0 else 0.0,
            }
        )
    return rows


def _matched_net_by_receipt(
    by_receipt: dict[str, list[dict[str, Any]]],
    open_lines: dict[str, list[dict[str, Any]]],
    remaining_map: dict[str, float],
) -> dict[str, float]:
    """DO balance (inc-VAT) covered by the matched qty.

    When every open qty is matched the whole balance closes, so satang rounding
    never leaves a finished DO in the queue.
    """
    tol = qty_tolerance()
    out: dict[str, float] = {}
    for rid, rows in by_receipt.items():
        matched: dict[int, float] = {}
        for x in rows:
            no = int(x["line_no"])
            matched[no] = matched.get(no, 0.0) + float(x["qty"])
        lines = open_lines.get(rid) or []
        balance = float(remaining_map.get(rid, 0.0))
        if all(float(ln["remaining_qty"]) - matched.get(int(ln["line_no"]), 0.0) <= tol for ln in lines):
            out[rid] = round(balance, 2)
            continue
        value = sum(matched.get(int(ln["line_no"]), 0.0) * float(ln["unit_net"]) for ln in lines)
        out[rid] = round(min(value, balance), 2)
    return out


def _load_matchable_receipts(
    receipt_ids: list[str], vendor_acctno: str
) -> tuple[list[str], dict[str, dict[str, Any]]]:
    """Selected delivery notes: each one confirmed, awaiting a tax invoice, same vendor."""
    ids = list(dict.fromkeys(str(r).strip() for r in receipt_ids if str(r or "").strip()))
    full = db.get_receipts_batch(ids, with_lines=True)
    vendors = {vendor_acctno} if vendor_acctno else set()
    for rid in ids:
        receipt = full.get(rid)
        if not receipt:
            raise HqReceiveError("missing_receipt", f"ไม่พบใบส่งของ {rid}")
        label = receipt.get("pimas_billno") or receipt.get("vendor_billno") or rid
        if (
            str(receipt.get("status") or "") != "confirmed"
            or str(receipt.get("doc_type") or "") != "delivery_note"
        ):
            raise HqReceiveError(
                "not_open_delivery_note", f"บิล {label} ไม่ใช่ใบส่งของที่รอใบกำกับภาษี"
            )
        vendors.add(str(receipt.get("vendor_acctno") or "").strip())
        if len(vendors) > 1:
            raise HqReceiveError(
                "tax_vendor_mismatch",
                f"ใบส่งของ {label} เป็นของบริษัทอื่น — ใบกำกับใบเดียวต้องเป็นบริษัทเดียวกัน",
            )
    return ids, full


def _jm0_lines_from_explicit(
    line_allocations: list[dict[str, Any]],
    open_lines: dict[str, list[dict[str, Any]]],
) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    """Validate explicit line qty allocations; return JM0 lines + per-receipt alloc rows."""
    by_receipt: dict[str, list[dict[str, Any]]] = {}
    left = {
        (rid, int(ln["line_no"])): float(ln["remaining_qty"])
        for rid, lines in open_lines.items()
        for ln in lines
    }
    jm0: list[dict[str, Any]] = []
    tol = qty_tolerance()
    for raw in line_allocations:
        rid = str(raw.get("receipt_id") or "").strip()
        try:
            line_no = int(raw.get("line_no") or 0)
        except (TypeError, ValueError):
            line_no = 0
        qty = float(raw.get("qty") or 0)
        if not rid or line_no <= 0 or qty <= tol:
            continue
        if rid not in open_lines:
            raise HqReceiveError("missing_receipt", f"ไม่พบใบส่งของ {rid}")
        open_ln = next((x for x in open_lines[rid] if int(x["line_no"]) == line_no), None)
        if not open_ln:
            raise HqReceiveError("tax_line", f"ไม่พบรายการที่ {line_no} ในใบส่งของ")
        remaining = left[(rid, line_no)]
        if qty > remaining + tol:
            raise HqReceiveError(
                "tax_qty_overflow",
                f"รหัส {open_ln.get('bcode')} จับคู่ได้เหลือ {remaining:g} (ขอ {qty:g})",
            )
        qty = round(min(qty, remaining), 4)
        # Same line sent twice must not pass the cap twice.
        left[(rid, line_no)] = round(remaining - qty, 4)
        unit = float(open_ln.get("cost") or 0)
        amount = round(qty * unit, 2)
        row = {
            "receipt_id": rid,
            "line_no": line_no,
            "bcode": open_ln.get("bcode"),
            "descr": open_ln.get("descr") or "",
            "qty": qty,
            "price": unit,
            "cost": unit,
            "amount": amount,
            "ui": open_ln.get("ui"),
            "mtp": open_ln.get("mtp") or 1,
        }
        jm0.append(row)
        by_receipt.setdefault(rid, []).append(row)
    if not jm0:
        raise HqReceiveError("missing_lines", "เลือกจำนวนสินค้าในใบกำกับอย่างน้อย 1 รายการ")
    return jm0, by_receipt


def _jm0_lines_proportional(
    open_lines_map: dict[str, list[dict[str, Any]]],
    remaining_map: dict[str, float],
    alloc_net: float,
) -> tuple[list[dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    """When UI sends only header net: scale open DO lines by money share."""
    total_remaining = sum(remaining_map.values())
    jm0: list[dict[str, Any]] = []
    by_receipt: dict[str, list[dict[str, Any]]] = {}
    for rid, remaining in remaining_map.items():
        if remaining <= 0.005:
            continue
        share = alloc_net * (remaining / total_remaining) if total_remaining else alloc_net
        share = round(share, 2)
        open_lines = [ln for ln in open_lines_map.get(rid) or [] if float(ln["remaining_qty"]) > 0]
        line_total = sum(float(ln.get("amount") or 0) for ln in open_lines) or 1.0
        for ln in open_lines:
            ratio = float(ln.get("amount") or 0) / line_total
            # Qty share of this money slice vs line's full remaining value.
            rem_qty = float(ln["remaining_qty"])
            rem_amt = float(ln.get("amount") or 0) or (rem_qty * float(ln.get("cost") or 0))
            if rem_amt <= 0:
                continue
            qty = round(rem_qty * (share * ratio) / rem_amt, 4) if rem_amt else 0.0
            qty = min(qty, rem_qty)
            if qty <= qty_tolerance():
                continue
            unit = float(ln.get("cost") or 0)
            amount = round(qty * unit, 2)
            row = {
                "receipt_id": rid,
                "line_no": ln["line_no"],
                "bcode": ln.get("bcode"),
                "descr": ln.get("descr") or "",
                "qty": qty,
                "price": unit,
                "cost": unit,
                "amount": amount,
                "ui": ln.get("ui"),
                "mtp": ln.get("mtp") or 1,
            }
            jm0.append(row)
            by_receipt.setdefault(rid, []).append(row)
    if not jm0:
        raise HqReceiveError("missing_lines", "ใบส่งของที่เลือกไม่มีจำนวนค้างให้จับคู่")
    return jm0, by_receipt


def _tax_invoice_date(value: str | None) -> str | None:
    """Keyed invoice date as a CE ISO date.

    Staff type พ.ศ. years (2569) into the date box. PARTS9 ``smalldatetime`` ends in
    2079, so such a year fails the whole JOURMODE=0 post.
    """
    return normalize_keyed_ce_date(
        value, error_code="bad_tax_inv_date", error_label="วันที่ใบกำกับ"
    )


def _gr_billnos(receipts: list[dict[str, Any]]) -> list[str]:
    """PARTS9 bill numbers of the delivery notes, as ``PIMAS.PO`` stores them."""
    names = [clean_text(r.get("pimas_billno"), PO_LEN) for r in receipts]
    return list(dict.fromkeys(n for n in names if n))


def _qty_by_bcode(lines: list[dict[str, Any]]) -> dict[str, float]:
    out: dict[str, float] = {}
    for ln in lines:
        bcode = str(ln.get("bcode") or "").strip()
        out[bcode] = out.get(bcode, 0.0) + float(ln.get("qty") or 0)
    return out


def _alloc_lines(allocations: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {**ln, "receipt_id": str(a.get("receipt_id") or "")}
        for a in allocations
        for ln in a.get("line_allocations") or []
    ]


def _same_qty(a: dict[Any, float], b: dict[Any, float]) -> bool:
    return all(abs(a.get(k, 0.0) - b.get(k, 0.0)) <= 0.01 for k in a.keys() | b.keys())


def _invoice_fully_linked(parts9_doc: dict[str, Any], allocations: list[dict[str, Any]]) -> bool:
    """Every delivery note the PARTS9 invoice counts has its overlay allocation."""
    return len({str(a.get("receipt_id") or "") for a in allocations}) > parts9_doc["more_grs"]


def _describe_parts9_invoice(doc: dict[str, Any]) -> str:
    return (
        f"วันที่ {doc.get('tax_inv_date') or '-'} ยอดรวม {doc['aftertax']:,.2f} "
        f"ภาษี {doc['tax']:,.2f} ใบส่งของ {doc.get('po') or '-'}"
        + (f" และอีก {doc['more_grs']} ใบ" if doc.get("more_grs") else "")
    )


def _overlay_matches(
    vendor: str, billnos: set[str]
) -> tuple[dict[str, dict[str, Any]], dict[str, list[dict[str, Any]]]]:
    """Overlay invoices of the vendor, and the allocations of ``billnos``, by invoice number."""
    docs = {
        clean_vendor_billno(d.get("tax_inv_no")): d
        for d in db_v2.list_vendor_tax_docs(vendor)
    }
    by_id = {str(docs[bn]["tax_doc_id"]): bn for bn in billnos if bn in docs}
    saved: dict[str, list[dict[str, Any]]] = {}
    for a in db_v2.list_tax_allocations_checked("tax_doc_id", list(by_id)):
        saved.setdefault(by_id[str(a.get("tax_doc_id") or "")], []).append(a)
    return docs, saved


def _receipt_bcodes(receipts: list[dict[str, Any]]) -> list[str]:
    return [str(ln.get("bcode") or "").strip() for r in receipts for ln in r.get("lines") or []]


def assert_purchase_vat_unclaimed(receipt: dict[str, Any]) -> list[str]:
    """Refuse to make this bill a VAT bill while a tax invoice in PARTS9 may cover it.

    An invoice whose match never reached the overlay leaves the delivery note looking
    open, but its VAT is already claimed. Returns the PARTS9 invoices checked and found
    to belong to other delivery notes.
    """
    from src.hq_receive.writers.tax_invoice_pimas import find_vendor_jm0

    vendor = str(receipt.get("vendor_acctno") or "").strip()
    posted = find_vendor_jm0(
        vendor_acctno=vendor,
        tax_inv_no="",
        gr_billnos=_gr_billnos([receipt]),
        bcodes=_receipt_bcodes([receipt]),
    )
    if not posted:
        return []
    _docs, saved = _overlay_matches(vendor, {d["billno"] for d in posted})
    rid = str(receipt.get("receipt_id") or "")
    for doc in posted:
        linked = saved.get(doc["billno"], [])
        if not _invoice_fully_linked(doc, linked) or any(
            str(a.get("receipt_id") or "") == rid for a in linked
        ):
            raise HqReceiveError(
                "amend_tax_unlinked",
                f"เปลี่ยนเป็นบิล VAT ไม่ได้ — ใบกำกับ {doc['billno']} "
                f"({_describe_parts9_invoice(doc)}) ลงภาษีซื้อในระบบเก่าแล้วแต่ยังจับคู่ใบส่งของไม่เสร็จ "
                "ภาษีซื้อจะซ้ำ กรุณากดยกเลิกการแก้ไข แล้วจับคู่ใบกำกับเลขเดิมที่หน้ารอจัดการให้เสร็จก่อน",
                extra={"tax_inv_no": doc["billno"]},
            )
    return [d["billno"] for d in posted]


def _tax_invoice_state(
    *, vendor: str, no: str, receipts: list[dict[str, Any]]
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, list[dict[str, Any]], list[str]]:
    """What both systems already hold for this invoice number.

    Returns (PARTS9 invoice, overlay doc, its allocations, PARTS9 invoices checked).
    Refuses when another invoice in PARTS9 covers these delivery notes but its match
    never reached the overlay — a second invoice number would claim the VAT twice.
    """
    from src.hq_receive.writers.tax_invoice_pimas import find_vendor_jm0

    billno = clean_vendor_billno(no)
    posted = {
        d["billno"]: d
        for d in find_vendor_jm0(
            vendor_acctno=vendor,
            tax_inv_no=billno,
            gr_billnos=_gr_billnos(receipts),
            bcodes=_receipt_bcodes(receipts),
        )
    }
    docs, saved = _overlay_matches(vendor, {billno, *posted})
    for bn, parts9_doc in posted.items():
        if bn != billno and not _invoice_fully_linked(parts9_doc, saved.get(bn, [])):
            raise HqReceiveError(
                "tax_inv_unlinked",
                f"ใบกำกับ {bn} ({_describe_parts9_invoice(parts9_doc)}) ลงภาษีซื้อในระบบเก่าแล้ว "
                "แต่ยังจับคู่ใบส่งของไม่เสร็จ — ยังไม่บันทึกใบนี้ "
                f"กรุณากรอกเลข {bn} ตามยอดเดิมแล้วกดบันทึกเพื่อกู้สถานะก่อน",
                extra={
                    "tax_inv_no": bn,
                    "tax_inv_date": parts9_doc.get("tax_inv_date"),
                    "doc_net": parts9_doc["aftertax"],
                    "doc_vat": parts9_doc["tax"],
                },
            )
    return posted.get(billno), docs.get(billno), saved.get(billno, []), list(posted)


def _is_repeat_save(
    doc: dict[str, Any],
    saved: list[dict[str, Any]],
    *,
    doc_net: float,
    line_allocations: list[dict[str, Any]] | None,
) -> bool:
    """The request asks for exactly what this saved invoice already holds."""
    if doc_net and abs(float(doc.get("doc_net") or 0) - float(doc_net)) > 0.011:
        return False
    stored = _alloc_lines(saved)
    if not line_allocations or not stored:
        return True

    def by_line(lines: list[dict[str, Any]]) -> dict[tuple[str, int], float]:
        out: dict[tuple[str, int], float] = {}
        for ln in lines:
            key = (str(ln.get("receipt_id") or "").strip(), int(ln.get("line_no") or 0))
            out[key] = out.get(key, 0.0) + float(ln.get("qty") or 0)
        return out

    return _same_qty(by_line(line_allocations), by_line(stored))


def _assert_same_parts9_invoice(
    parts9_doc: dict[str, Any],
    *,
    tax_inv_date: str | None,
    doc_base: float,
    doc_vat: float,
    doc_net: float,
    gr_billnos: list[str],
    lines: list[dict[str, Any]],
) -> None:
    """Link an already posted invoice only when the request describes that invoice."""
    wrong = []
    if tax_inv_date and parts9_doc.get("tax_inv_date") != tax_inv_date:
        wrong.append("วันที่")
    if any(
        abs(float(parts9_doc[key]) - float(value or 0)) > 0.011
        for key, value in (("beforetax", doc_base), ("tax", doc_vat), ("aftertax", doc_net))
    ):
        wrong.append("ยอดเงิน")
    if parts9_doc["po"] not in gr_billnos or parts9_doc["more_grs"] != len(gr_billnos) - 1:
        wrong.append("ใบส่งของที่เลือก")
    if not _same_qty(parts9_doc["qty_by_bcode"], _qty_by_bcode(lines)):
        wrong.append("จำนวนสินค้า")
    if wrong:
        raise HqReceiveError(
            "tax_recover_mismatch",
            f"ใบกำกับ {parts9_doc['billno']} มีในระบบเก่าแล้ว "
            f"({_describe_parts9_invoice(parts9_doc)}) แต่{' / '.join(wrong)}ไม่ตรงกับที่กรอก — "
            "ยังไม่บันทึกอะไร กรุณาแก้ให้ตรงแล้วกดบันทึกอีกครั้ง",
        )


def create_tax_invoice(
    *,
    vendor_acctno: str,
    tax_inv_no: str,
    tax_inv_date: str | None,
    received_date: str | None,
    doc_base: float,
    doc_vat: float,
    doc_net: float,
    receipt_ids: list[str],
    proof_paths: list[str] | None = None,
    actor: str = "",
    tax_month: str | None = None,
    line_allocations: list[dict[str, Any]] | None = None,
    accept_variance: bool = False,
) -> dict[str, Any]:
    """Match one vendor tax invoice to one or more delivery notes of the same vendor.

    Refuses before any write when the invoice total differs from the matched DO
    value by more than the bill tolerance, unless ``accept_variance`` is set.

    PARTS9 is written first, then the overlay. Saving the same invoice again is safe:
    it links an invoice PARTS9 already holds (``result=recovered``) or returns the
    finished one (``already_saved``), and never posts twice.
    """
    no = (tax_inv_no or "").strip()
    if not no:
        raise HqReceiveError("missing_tax_inv", "กรอกเลขที่ใบกำกับภาษี")
    if not receipt_ids:
        raise HqReceiveError("missing_receipts", "เลือกใบส่งของที่จะจับคู่ อย่างน้อย 1 ใบ")
    tax_inv_date = _tax_invoice_date(tax_inv_date)
    received_date = normalize_keyed_ce_date(
        received_date, error_code="bad_received_date", error_label="วันที่รับใบกำกับ"
    )
    db_v2.tax_overlay_in_memory()  # refuses here, before PARTS9, when Supabase is down
    ids, full = _load_matchable_receipts(receipt_ids, str(vendor_acctno or "").strip())
    vendor_acctno = str(vendor_acctno or full[ids[0]].get("vendor_acctno") or "").strip()
    posted, saved_doc, saved, known_jm0 = _tax_invoice_state(
        vendor=vendor_acctno, no=no, receipts=[full[rid] for rid in ids]
    )
    saved_ids = list(dict.fromkeys(str(a.get("receipt_id") or "") for a in saved))
    all_ids = list(dict.fromkeys([*ids, *saved_ids]))
    ids = [rid for rid in ids if rid not in saved_ids]
    if saved_doc and not ids and _is_repeat_save(
        saved_doc, saved, doc_net=doc_net, line_allocations=line_allocations
    ):
        return {**saved_doc, "allocations": saved, "result": "already_saved"}
    if saved_doc and (not ids or not posted):
        raise HqReceiveError("tax_doc_duplicate", f"ใบกำกับภาษี {no} มีในระบบแล้ว — ไม่บันทึกซ้ำ")
    if saved_ids and line_allocations:
        line_allocations = [
            x for x in line_allocations if str(x.get("receipt_id") or "").strip() in ids
        ]

    allocations = db_v2.list_tax_allocations_checked("receipt_id", ids)
    nets = {rid: float(full[rid].get("net") or 0) for rid in ids}
    remaining_map = _remaining_balances(nets, allocations)
    total_remaining = sum(remaining_map.values())
    if total_remaining <= 0:
        raise HqReceiveError("nothing_to_allocate", "ใบส่งของที่เลือกไม่มียอดค้างให้จับคู่")

    alloc_net = float(doc_net or 0)
    if (doc_base or doc_vat) and doc_net:
        if abs(float(doc_base or 0) + float(doc_vat or 0) - alloc_net) > 0.011:
            raise HqReceiveError(
                "tax_doc_total", "ยอดก่อนภาษี + ภาษี ไม่เท่ากับยอดรวมใบกำกับภาษี — ตรวจยอดอีกครั้ง"
            )
    used_map = _allocated_qty_by_receipt(ids, allocations)
    open_lines = {rid: _open_lines_for_receipt(full[rid], used_map.get(rid, {})) for rid in ids}
    if line_allocations:
        jm0_lines, by_receipt = _jm0_lines_from_explicit(list(line_allocations), open_lines)
        for rid in ids:
            if rid not in by_receipt:
                raise HqReceiveError(
                    "tax_receipt_no_qty",
                    f"ใบส่งของ {full[rid].get('pimas_billno') or rid} ยังไม่ได้ระบุจำนวนที่จับคู่",
                )
        shares = _matched_net_by_receipt(by_receipt, open_lines, remaining_map)
        matched_net = round(sum(shares.values()), 2)
        # If caller keyed doc_net, keep it; else derive from lines + VAT.
        if alloc_net <= 0:
            base = round(sum(float(x.get("amount") or 0) for x in jm0_lines), 2)
            alloc_net = round(base + float(doc_vat or 0), 2) if doc_vat else round(base * 1.07, 2)
            if not doc_base:
                doc_base = base
            if not doc_vat:
                doc_vat = round(alloc_net - base, 2)
                doc_base = base
    else:
        jm0_lines, by_receipt = _jm0_lines_proportional(open_lines, remaining_map, alloc_net)
        shares = {
            rid: round(alloc_net * (remaining_map.get(rid, 0.0) / total_remaining), 2)
            if total_remaining
            else alloc_net
            for rid in by_receipt
        }
        matched_net = round(total_remaining, 2)

    matched_net = round(matched_net + sum(float(a.get("allocated_net") or 0) for a in saved), 2)
    difference = round(alloc_net - matched_net, 2)
    variance = abs(difference) > total_tolerance()
    if variance and not accept_variance:
        raise HqReceiveError(
            "tax_amount_mismatch",
            f"ยอดใบกำกับ {alloc_net:,.2f} ไม่ตรงกับยอดใบส่งของที่จับคู่ {matched_net:,.2f} "
            f"(ต่าง {difference:+,.2f}) — ตรวจจำนวน/ยอด หรือยืนยันส่วนต่างก่อนบันทึก",
            extra={"doc_net": alloc_net, "matched_net": matched_net, "difference": difference},
        )

    # Post PARTS9 JOURMODE=0 before overlay commit so a failed write does not mark matched.
    from src.hq_receive.writers.tax_invoice_pimas import plan_tax_invoice_jm0, post_tax_invoice_jm0

    first = full.get(ids[0]) or {}
    gr_billno = str(first.get("pimas_billno") or first.get("vendor_billno") or "")
    # Prefer a GR billno that still has allocation when multi-DO.
    for rid in ids:
        if rid in by_receipt and (full.get(rid) or {}).get("pimas_billno"):
            gr_billno = str((full.get(rid) or {}).get("pimas_billno"))
            break
    gr_billnos = []
    for rid in ids:
        bn = str((full.get(rid) or {}).get("pimas_billno") or "").strip()
        if bn and bn not in gr_billnos:
            gr_billnos.append(bn)
    jm0_plan = plan_tax_invoice_jm0(
        vendor_acctno=vendor_acctno or str(first.get("vendor_acctno") or ""),
        vendor_name=str(first.get("vendor_name") or ""),
        tax_inv_no=no,
        tax_inv_date=tax_inv_date,
        doc_base=float(doc_base or 0),
        doc_vat=float(doc_vat or 0),
        doc_net=alloc_net,
        source_gr_billno=gr_billno,
        source_gr_billnos=gr_billnos or [gr_billno],
        lines=jm0_lines,
    )
    if posted:
        linked = {**full, **db.get_receipts_batch(saved_ids, with_lines=False)} if saved_ids else full
        _assert_same_parts9_invoice(
            posted,
            tax_inv_date=tax_inv_date,
            doc_base=doc_base,
            doc_vat=doc_vat,
            doc_net=alloc_net,
            gr_billnos=_gr_billnos([linked.get(rid) or {} for rid in all_ids]),
            lines=[*jm0_lines, *_alloc_lines(saved)],
        )
        parts9 = {"status": "recovered", "pimas_billno": posted["billno"], "jourmode": "0"}
    else:
        jm0_plan["known_jm0"] = known_jm0
        parts9 = post_tax_invoice_jm0(jm0_plan, operator=actor or "hq-receive")

    doc_payload = {
        "vendor_acctno": vendor_acctno,
        "tax_inv_no": no,
        "tax_inv_date": tax_inv_date,
        "received_date": received_date,
        "tax_month": tax_month,
        "doc_base": float(doc_base or 0),
        "doc_vat": float(doc_vat or 0),
        "doc_net": alloc_net,
        "proof_paths": proof_paths or [],
        "status": "matched",
        "created_by": actor,
    }
    try:
        doc = dict(saved_doc or db_v2.save_tax_invoice_doc(doc_payload))
        # Fixed ids: two people recovering the same invoice cannot store it twice.
        key = f"hq-receive-tax:{doc['tax_doc_id']}"
        if variance:
            db_v2.save_follow_up({
                "id": str(uuid.uuid5(uuid.NAMESPACE_URL, key)),
                "kind": "amount_variance",
                "receipt_id": ids[0],
                "status": "open",
                "payload": {
                    "tax_inv_no": no,
                    "tax_net": alloc_net,
                    "do_remaining": total_remaining,
                    "matched_net": matched_net,
                    "difference": difference,
                    "receipt_ids": all_ids,
                },
                "created_by": actor,
            }, strict=True)
        # Last: the allocations are what takes the delivery notes off รอจัดการ.
        new_allocations = db_v2.save_tax_allocations([
            {
                "alloc_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{key}:{rid}")),
                "tax_doc_id": doc["tax_doc_id"],
                "receipt_id": rid,
                "allocated_base": round(sum(float(x.get("amount") or 0) for x in rows), 2),
                "allocated_vat": 0.0,
                "allocated_net": shares.get(
                    rid, round(sum(float(x.get("amount") or 0) for x in rows), 2)
                ),
                "line_allocations": [
                    {
                        "line_no": x.get("line_no"),
                        "bcode": x.get("bcode"),
                        "qty": x.get("qty"),
                        "amount": x.get("amount"),
                    }
                    for x in rows
                ],
                "created_by": actor,
            }
            for rid, rows in by_receipt.items()
        ])
    except Exception as exc:
        if parts9.get("status") not in ("posted", "recovered"):
            raise
        logger.error(
            "tax invoice %s is in PARTS9 but not linked: vendor=%s receipts=%s: %s",
            no, vendor_acctno, all_ids, exc,
        )
        raise HqReceiveError(
            "tax_overlay_pending",
            f"ใบกำกับ {no} ลงภาษีซื้อในระบบเก่าแล้ว แต่ระบบใหม่ยังจับคู่ใบส่งของไม่สำเร็จ "
            "ใบส่งของจึงยังแสดงว่าค้าง — กดบันทึกซ้ำด้วยเลขและยอดเดิมเพื่อจับคู่ให้เสร็จ "
            "(ไม่ลงภาษีซ้ำ) ห้ามใช้เลขอื่น",
            extra={"tax_inv_no": no},
        ) from exc
    doc["variance"] = variance
    doc["warnings"] = list(parts9.get("warnings") or [])
    doc["matched_net"] = matched_net
    doc["difference"] = difference
    doc["allocations"] = [*saved, *new_allocations]
    doc["result"] = "recovered" if posted else "saved"
    doc["parts9"] = {
        "status": parts9.get("status"),
        "pimas_billno": parts9.get("pimas_billno"),
        "jourmode": parts9.get("jourmode") or "0",
    }
    return doc


def list_tax_docs(*, vendor_acctno: str = "") -> dict[str, Any]:
    docs = db_v2.list_tax_invoice_docs(vendor_acctno=vendor_acctno)
    return {"tax_docs": docs, "count": len(docs)}


def open_do_payload(*, vendor_acctno: str = "") -> dict[str, Any]:
    """Confirmed DO receipts with remaining uninvoiced balance + open lines."""
    candidates: list[dict[str, Any]] = []
    nets: dict[str, float] = {}
    # All open DOs for this vendor — a month-end invoice covers notes older than
    # the newest receipts, and matching must offer every unmatched delivery note.
    for r in db.list_confirmed_delivery_notes(vendor_acctno=vendor_acctno):
        if str(r.get("status") or "") != "confirmed":
            continue
        if vendor_acctno and str(r.get("vendor_acctno") or "") != vendor_acctno:
            continue
        if str(r.get("doc_type") or "tax_invoice") != "delivery_note":
            continue
        rid = str(r.get("receipt_id") or "")
        if not rid:
            continue
        candidates.append(r)
        nets[rid] = float(r.get("net") or 0)
    remaining_map = _remaining_balances(nets)
    open_ids = [rid for rid, rem in remaining_map.items() if rem > 0.005]
    # Load lines only for DOs that still have an uninvoiced balance.
    full = db.get_receipts_batch(open_ids, with_lines=True) if open_ids else {}
    used_map = _allocated_qty_by_receipt(open_ids) if open_ids else {}
    out = []
    for r in candidates:
        rid = str(r.get("receipt_id") or "")
        remaining = remaining_map.get(rid, 0.0)
        if remaining <= 0.005:
            continue
        receipt = full.get(rid) or r
        open_lines = _open_lines_for_receipt(receipt, used_map.get(rid, {}))
        out.append({
            "receipt_id": r.get("receipt_id"),
            "short_id": r.get("short_id"),
            "pimas_billno": r.get("pimas_billno"),
            "vendor_billno": r.get("vendor_billno"),
            "receive_date": r.get("receive_date"),
            "net": r.get("net"),
            "remaining_net": remaining,
            "lines": open_lines,
        })
    return {"do_receipts": out}


def _queue_category(kind: str) -> str:
    k = str(kind or "other")
    if k in ("credit_note", "claim_open", "claim_dn", "pending_tax_inv"):
        return k
    return "anomaly"


def _parse_queue_dt(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, date) and not isinstance(value, datetime):
        return datetime(value.year, value.month, value.day, tzinfo=timezone.utc)
    text = str(value).strip()
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        try:
            d = date.fromisoformat(text[:10])
            return datetime(d.year, d.month, d.day, tzinfo=timezone.utc)
        except ValueError:
            return None


def _days_open(created_at: Any) -> int | None:
    dt = _parse_queue_dt(created_at)
    if not dt:
        return None
    now = datetime.now(timezone.utc)
    return max(0, (now.date() - dt.astimezone(timezone.utc).date()).days)


def _queue_date_label(created_at: Any) -> str:
    dt = _parse_queue_dt(created_at)
    if not dt:
        return ""
    return dt.astimezone(timezone.utc).date().isoformat()


def _normalize_work_status(raw: str) -> str:
    st = (raw or "open").strip().lower()
    if st in ("done", "resolved", "completed", "closed"):
        return "done"
    if st in ("all", "*"):
        return "all"
    return "open"


def _claim_open_qty_and_bcodes(claim: dict[str, Any]) -> tuple[float, list[str]]:
    open_qty = 0.0
    bcodes: list[str] = []
    for ln in claim.get("lines") or []:
        q = db.claim_line_open_qty(ln)
        if q > 0:
            open_qty += q
        b = str(ln.get("bcode") or "").strip()
        if b and b not in bcodes:
            bcodes.append(b)
    return round(open_qty, 4), bcodes


def _enrich_queue_item(it: dict[str, Any]) -> dict[str, Any]:
    """Add table/search fields without changing action payload/kind."""
    kind = str(it.get("kind") or "other")
    p = dict(it.get("payload") or {})
    work = _normalize_work_status(str(it.get("status") or "open"))
    created = it.get("created_at")
    vendor = str(
        p.get("vendor")
        or p.get("vendor_name")
        or it.get("vendor_name")
        or ""
    ).strip()
    vendor_acctno = str(
        p.get("vendor_acctno") or it.get("vendor_acctno") or ""
    ).strip()
    billno = ""
    detail = ""
    status_label = "งานค้าง" if work == "open" else "เรียบร้อยแล้ว"

    if kind == "credit_note":
        billno = str(p.get("cn_billno") or "").strip()
        kind_lbl = "คืนสินค้า" if str(p.get("cn_kind") or "") == "return" else "สินค้าไม่ครบ"
        parts = [kind_lbl]
        if p.get("source_pimas_billno"):
            parts.append(f"บิลซื้อ {p.get('source_pimas_billno')}")
        if p.get("vendor_cn_no"):
            parts.append(f"เลขเจ้าหนี้ {p.get('vendor_cn_no')}")
        if p.get("aftertax") is not None:
            parts.append(f"สุทธิ {p.get('aftertax')}")
        if p.get("reason"):
            parts.append(str(p.get("reason")))
        detail = " · ".join(str(x) for x in parts if x)
        cn_st = str(p.get("cn_status") or "")
        if cn_st == "canceled":
            status_label = "ยกเลิก"
            work = "done"
        elif work == "done" or cn_st == "completed":
            status_label = "ครบแล้ว"
            work = "done"
        elif p.get("is_vat") and cn_st == "awaiting_vendor_doc":
            status_label = "รอเอกสาร"
        else:
            status_label = "ใบลดหนี้"
    elif kind == "claim_open":
        billno = str(p.get("wn_billno") or "").strip()
        parts = []
        if p.get("source_pimas_billno"):
            parts.append(f"บิลซื้อ {p.get('source_pimas_billno')}")
        if p.get("open_qty") is not None:
            parts.append(f"ค้างรับ {p.get('open_qty')}")
        codes = p.get("bcodes") or []
        if codes:
            parts.append(", ".join(str(c) for c in codes[:4]))
        if p.get("reason"):
            parts.append(str(p.get("reason")))
        detail = " · ".join(str(x) for x in parts if x)
        cst = str(p.get("claim_status") or "")
        if work == "done" or cst == "closed":
            status_label = "ครบแล้ว"
            work = "done"
        elif cst == "partial":
            status_label = "รับบางส่วน"
        else:
            status_label = "รอรับเคลม"
    elif kind == "claim_dn":
        billno = str(p.get("dn_billno") or "").strip()
        parts = ["รับของเคลม"]
        if p.get("wn_billno"):
            parts.append(f"เคลม {p.get('wn_billno')}")
        if p.get("source_pimas_billno"):
            parts.append(f"บิลซื้อ {p.get('source_pimas_billno')}")
        detail = " · ".join(str(x) for x in parts if x)
        if work == "done" or p.get("vendor_dn_no"):
            status_label = "ครบแล้ว"
            work = "done"
        else:
            status_label = "รอเลข DN เจ้าหนี้"
    elif kind == "pending_tax_inv":
        billno = str(
            p.get("pimas_billno") or p.get("short_id") or p.get("tax_inv_no") or ""
        ).strip()
        if p.get("remaining_net") is not None and work == "open":
            detail = f"ค้างใบกำกับ {p.get('remaining_net')}"
            status_label = "รอใบกำกับภาษี"
        elif p.get("tax_inv_no"):
            detail = f"เลขที่ {p.get('tax_inv_no')}"
            if p.get("doc_net") is not None:
                detail += f" · สุทธิ {p.get('doc_net')}"
            status_label = "รับใบกำกับแล้ว"
            work = "done"
        else:
            detail = str(p.get("short_id") or "")
            status_label = "รอใบกำกับภาษี" if work == "open" else "เรียบร้อยแล้ว"
        if not vendor:
            vendor = str(p.get("vendor_name") or "").strip()
        if not vendor_acctno:
            vendor_acctno = str(p.get("vendor_acctno") or "").strip()
    elif kind == "discrepancy":
        billno = str(p.get("bcode") or "").strip()
        detail = str(p.get("kind") or "")
        status_label = "รายการผิดปกติ" if work == "open" else "ตรวจแล้ว"
    elif kind == "amount_variance":
        billno = str(p.get("tax_inv_no") or it.get("id") or "").strip()
        parts = []
        if p.get("tax_net") is not None:
            parts.append(f"ยอดใบกำกับ {p.get('tax_net')}")
        if p.get("matched_net") is not None:
            parts.append(f"ใบส่งของที่จับคู่ {p.get('matched_net')}")
        elif p.get("do_remaining") is not None:
            parts.append(f"ค้างใบส่งของ {p.get('do_remaining')}")
        detail = " · ".join(str(x) for x in parts if x)
        status_label = "ส่วนต่างยอด" if work == "open" else "ตรวจแล้ว"
    else:
        billno = str(it.get("id") or "").strip()
        detail = str(p) if p else ""
        status_label = "อื่น ๆ" if work == "open" else "ดำเนินการแล้ว"

    # Queue "บริษัท" column: creditor code only (e.g. 7SCG) — keep rows compact on mobile.
    company = vendor_acctno or vendor

    out = dict(it)
    out["status"] = work
    out["category"] = _queue_category(kind)
    out["date"] = _queue_date_label(created)
    out["billno"] = billno
    out["vendor"] = vendor
    out["vendor_acctno"] = vendor_acctno
    out["company"] = company
    out["detail"] = detail
    out["status_label"] = status_label
    out["days_open"] = _days_open(created)
    out["payload"] = p
    return out


def _queue_search_haystack(it: dict[str, Any]) -> str:
    p = it.get("payload") or {}
    parts: list[Any] = [
        it.get("billno"),
        it.get("vendor"),
        it.get("vendor_acctno"),
        it.get("company"),
        it.get("detail"),
        it.get("status_label"),
        it.get("id"),
        p.get("cn_billno"),
        p.get("wn_billno"),
        p.get("dn_billno"),
        p.get("vendor_dn_no"),
        p.get("bcode"),
        p.get("source_pimas_billno"),
        p.get("short_id"),
        p.get("pimas_billno"),
        p.get("vendor_billno"),
        p.get("vendor"),
        p.get("vendor_name"),
        p.get("vendor_acctno"),
        p.get("tax_inv_no"),
        p.get("reason"),
    ]
    for b in p.get("bcodes") or []:
        parts.append(b)
    for ln in p.get("lines") or []:
        if isinstance(ln, dict):
            parts.append(ln.get("bcode"))
    return " ".join(str(x or "") for x in parts).lower()


def _queue_matches(it: dict[str, Any], needle: str) -> bool:
    n = (needle or "").strip().lower()
    if not n:
        return True
    return n in _queue_search_haystack(it)


def _dedupe_queue(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str]] = set()
    unique: list[dict[str, Any]] = []
    for it in items:
        key = (str(it.get("kind") or ""), str(it.get("id") or ""))
        if key[1] and key in seen:
            continue
        if key[1]:
            seen.add(key)
        unique.append(it)
    return unique


def _append_credit_notes(
    items: list[dict[str, Any]], *, cn_status: str, work_status: str
) -> set[str]:
    cn_ids: set[str] = set()
    for cn in db.list_credit_notes(status=cn_status, limit=_QUEUE_FETCH_LIMIT):
        cid = str(cn.get("credit_note_id") or "")
        if cid:
            cn_ids.add(cid)
        items.append(
            {
                "kind": "credit_note",
                "id": cn.get("credit_note_id"),
                "status": work_status,
                "payload": {
                    "cn_billno": cn.get("cn_billno"),
                    "is_vat": cn.get("is_vat"),
                    "aftertax": cn.get("aftertax"),
                    "source_pimas_billno": cn.get("source_pimas_billno"),
                    "vendor": cn.get("vendor_name") or cn.get("vendor_acctno"),
                    "vendor_acctno": cn.get("vendor_acctno"),
                    "vendor_name": cn.get("vendor_name"),
                    "cn_kind": cn.get("kind") or "shortfall",
                    "cn_status": cn.get("status"),
                    "reason": cn.get("reason"),
                    "vendor_cn_no": cn.get("vendor_cn_no"),
                    "vendor_cn_date": cn.get("vendor_cn_date"),
                    "can_convert_to_claim": db.return_cn_can_convert_to_claim(cn),
                    "can_cancel": db.credit_note_can_cancel(cn),
                    "can_edit_vendor_doc": db.credit_note_can_edit_vendor_doc(cn),
                },
                "created_at": cn.get("created_at") or cn.get("updated_at"),
            }
        )
    return cn_ids


def _append_claims(
    items: list[dict[str, Any]], *, claim_status: str, work_status: str
) -> None:
    for claim in db.list_claims(status=claim_status, limit=_QUEUE_FETCH_LIMIT):
        open_qty, bcodes = _claim_open_qty_and_bcodes(claim)
        # Open list may include partial with no remaining qty — still show if status open/partial.
        if work_status == "open" and open_qty <= 0 and str(claim.get("status") or "") == "closed":
            continue
        items.append(
            {
                "kind": "claim_open",
                "id": claim.get("claim_id"),
                "status": work_status,
                "payload": {
                    "wn_billno": claim.get("wn_billno"),
                    "source_pimas_billno": claim.get("source_pimas_billno"),
                    "vendor": claim.get("vendor_name") or claim.get("vendor_acctno"),
                    "vendor_acctno": claim.get("vendor_acctno"),
                    "vendor_name": claim.get("vendor_name"),
                    "reason": claim.get("reason"),
                    "claim_status": claim.get("status"),
                    "open_qty": open_qty,
                    "bcodes": bcodes,
                    "receipt_id": claim.get("receipt_id"),
                    "lines": claim.get("lines") or [],
                },
                "created_at": claim.get("created_at") or claim.get("updated_at"),
            }
        )


def _append_claim_dns_awaiting_vendor(items: list[dict[str, Any]]) -> None:
    """Queue rows for KCDN receives that still need the vendor DN number."""
    for status in ("open", "partial", "closed"):
        for claim in db.list_claims(status=status, limit=_QUEUE_FETCH_LIMIT):
            for rec in claim.get("receives") or []:
                if not isinstance(rec, dict):
                    continue
                dn = str(rec.get("dn_billno") or "").strip()
                if not dn:
                    continue
                if str(rec.get("vendor_dn_no") or "").strip():
                    continue
                items.append(
                    {
                        "kind": "claim_dn",
                        "id": f"{claim.get('claim_id')}:{dn}",
                        "status": "open",
                        "payload": {
                            "claim_id": claim.get("claim_id"),
                            "dn_billno": dn,
                            "wn_billno": claim.get("wn_billno"),
                            "source_pimas_billno": claim.get("source_pimas_billno"),
                            "vendor": claim.get("vendor_name") or claim.get("vendor_acctno"),
                            "vendor_acctno": claim.get("vendor_acctno"),
                            "vendor_name": claim.get("vendor_name"),
                            "vendor_dn_no": rec.get("vendor_dn_no"),
                            "receipt_id": rec.get("receipt_id"),
                            "received_at": rec.get("received_at"),
                        },
                        "created_at": rec.get("received_at")
                        or claim.get("updated_at")
                        or claim.get("created_at"),
                    }
                )


def _append_follow_ups(
    items: list[dict[str, Any]], *, fu_status: str, work_status: str
) -> None:
    for fu in db_v2.list_follow_ups(status=fu_status, limit=_QUEUE_FETCH_LIMIT):
        row = dict(fu)
        row["kind"] = str(row.get("kind") or "other")
        row["status"] = work_status
        if row.get("payload") is None:
            row["payload"] = {}
        items.append(row)


def _append_discrepancies(
    items: list[dict[str, Any]], *, disc_status: str, work_status: str
) -> None:
    for d in db.list_discrepancies(status=disc_status, limit=_QUEUE_FETCH_LIMIT):
        items.append(
            {
                "kind": "discrepancy",
                "id": d.get("discrepancy_id"),
                "status": work_status,
                "payload": {
                    "bcode": d.get("bcode"),
                    "kind": d.get("kind"),
                    "detail": d.get("detail"),
                },
                "created_at": d.get("created_at"),
            }
        )


def _append_pending_tax_open(items: list[dict[str, Any]]) -> None:
    do_rows: list[dict[str, Any]] = []
    nets: dict[str, float] = {}
    # Every confirmed DO, not the latest 400 receipts — old notes still waiting
    # for a tax invoice must stay on รอจัดการ.
    for r in db.list_confirmed_delivery_notes():
        if str(r.get("status") or "") != "confirmed":
            continue
        if str(r.get("doc_type") or "tax_invoice") != "delivery_note":
            continue
        rid = str(r.get("receipt_id") or "")
        if not rid:
            continue
        do_rows.append(r)
        nets[rid] = float(r.get("net") or 0)
    remaining_map = _remaining_balances(nets)
    for r in do_rows:
        rid = str(r.get("receipt_id") or "")
        remaining = remaining_map.get(rid, 0.0)
        if remaining > 0.005:
            items.append(
                {
                    "kind": "pending_tax_inv",
                    "id": rid,
                    "status": "open",
                    "payload": {
                        "short_id": r.get("short_id"),
                        "remaining_net": remaining,
                        "vendor_acctno": r.get("vendor_acctno"),
                        "vendor_name": r.get("vendor_name"),
                        "pimas_billno": r.get("pimas_billno"),
                        "vendor_billno": r.get("vendor_billno"),
                    },
                    "created_at": r.get("updated_at") or r.get("created_at"),
                }
            )


def _append_tax_docs_done(items: list[dict[str, Any]]) -> None:
    for doc in db_v2.list_tax_invoice_docs(limit=_QUEUE_FETCH_LIMIT):
        items.append(
            {
                "kind": "pending_tax_inv",
                "id": doc.get("tax_doc_id"),
                "status": "done",
                "payload": {
                    "tax_inv_no": doc.get("tax_inv_no"),
                    "tax_inv_date": doc.get("tax_inv_date"),
                    "vendor_acctno": doc.get("vendor_acctno"),
                    "doc_net": doc.get("doc_net"),
                    "short_id": doc.get("tax_inv_no"),
                },
                "created_at": doc.get("created_at") or doc.get("received_date"),
            }
        )


def _collect_queue_items(*, want_open: bool, want_done: bool) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    cn_ids: set[str] = set()

    if want_open:
        _append_follow_ups(items, fu_status="open", work_status="open")
        cn_ids |= _append_credit_notes(
            items, cn_status="awaiting_vendor_doc", work_status="open"
        )
        _append_claims(items, claim_status="open", work_status="open")
        _append_claim_dns_awaiting_vendor(items)
        _append_discrepancies(items, disc_status="open", work_status="open")
        _append_pending_tax_open(items)

    if want_done:
        _append_follow_ups(items, fu_status="resolved", work_status="done")
        cn_ids |= _append_credit_notes(
            items, cn_status="completed", work_status="done"
        )
        _append_claims(items, claim_status="closed", work_status="done")
        _append_discrepancies(items, disc_status="resolved", work_status="done")
        _append_tax_docs_done(items)

    # Drop follow-ups that merely point at an already-listed credit note.
    if cn_ids:
        items = [
            it
            for it in items
            if it.get("kind") == "credit_note"
            or not it.get("credit_note_id")
            or str(it.get("credit_note_id")) not in cn_ids
        ]
    return _dedupe_queue(items)


def _empty_counts() -> dict[str, int]:
    return {
        "all": 0,
        "credit_note": 0,
        "claim_open": 0,
        "claim_dn": 0,
        "pending_tax_inv": 0,
        "anomaly": 0,
    }


def _count_open_by_category(items: list[dict[str, Any]]) -> dict[str, int]:
    counts = _empty_counts()
    for it in items:
        if str(it.get("status") or "") != "open":
            continue
        cat = _queue_category(str(it.get("kind") or "other"))
        counts[cat] = counts.get(cat, 0) + 1
        counts["all"] += 1
    return counts


def queue_payload(
    *,
    status: str = "open",
    kind: str = "",
    q: str = "",
    page: int = 1,
    page_size: int = 30,
) -> dict[str, Any]:
    """Unified รอจัดการ queue with category / status / search / pagination.

    ``status``: open (งานค้าง) | done (เรียบร้อยแล้ว) | all
    ``kind``: blank/all | credit_note | claim_open | pending_tax_inv | anomaly
    Search runs over the full collected queue (not only the current page).
    Tab ``counts`` are always open/pending totals by category.
    """
    work = _normalize_work_status(status)
    want_open = work in ("open", "all")
    want_done = work in ("done", "all")
    # Open counts for tabs always need the open set.
    open_items = _collect_queue_items(want_open=True, want_done=False)
    open_enriched = [_enrich_queue_item(it) for it in open_items]
    counts = _count_open_by_category(open_enriched)

    if work == "open":
        pool = open_enriched
    else:
        raw = _collect_queue_items(want_open=want_open, want_done=want_done)
        pool = [_enrich_queue_item(it) for it in raw]

    kind_key = (kind or "").strip().lower()
    if kind_key in ("", "all", "*"):
        kind_key = ""
    elif kind_key == "anomaly":
        pass
    elif kind_key not in ("credit_note", "claim_open", "claim_dn", "pending_tax_inv"):
        # Legacy single-kind filters (discrepancy / amount_variance / other).
        pool = [it for it in pool if str(it.get("kind") or "") == kind_key]
        kind_key = "__legacy__"

    if kind_key == "anomaly":
        pool = [it for it in pool if _queue_category(str(it.get("kind") or "")) == "anomaly"]
    elif kind_key and kind_key != "__legacy__":
        pool = [it for it in pool if _queue_category(str(it.get("kind") or "")) == kind_key]

    if work == "open":
        pool = [it for it in pool if str(it.get("status") or "") == "open"]
    elif work == "done":
        pool = [it for it in pool if str(it.get("status") or "") == "done"]

    needle = (q or "").strip()
    if needle:
        pool = [it for it in pool if _queue_matches(it, needle)]

    pool.sort(key=lambda r: str(r.get("created_at") or ""), reverse=True)

    page = max(1, int(page or 1))
    page_size = max(1, min(int(page_size or 30), 100))
    total = len(pool)
    start = (page - 1) * page_size
    page_rows = pool[start : start + page_size]

    return {
        "queue": page_rows,
        "count": total,
        "total": total,
        "page": page,
        "page_size": page_size,
        "counts": counts,
    }


def resolve_follow_up(fid: str, *, actor: str) -> dict[str, Any]:
    return db_v2.resolve_follow_up(fid, actor=actor)
