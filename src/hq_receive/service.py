from __future__ import annotations

import logging
import time
from datetime import date
from typing import Any

from src.hq_receive import db
from src.hq_receive.calc import MAX_NET_ADJUST, VAT_RATE

logger = logging.getLogger(__name__)
_MARK_CONFIRMED_RETRY_DELAYS = (0.3, 0.8)
from src.hq_receive.calc import line_entry as calc_line_entry
from src.hq_receive import invoice_ai
from src.hq_receive import stickers as sticker_svc
from src.hq_receive.config import get_hq_receive_settings
from src.hq_receive.guards import HqReceiveError
from src.hq_receive.icmas_create import create_product, update_product
from src.hq_receive.iclow_open import (
    list_open_lines,
    list_open_pos,
    list_open_vendors,
    search_vendors,
)
from src.hq_receive.rules import (
    RULES_SUMMARY,
    VARIANCE_CHANGE_PRODUCT,
    VARIANCE_ACTIONS,
    line_bill_qty,
    line_sticker_qty,
    totals_mismatch,
)
from src.hq_receive.writers.credit_note_pimas import stamp_vendor_cn_doc
from src.hq_receive.writers.receive_pimas import post_vendor_receive
from src.transfer.writers._engine import writer_engine_for_branch


def _line_amount(line: dict[str, Any]) -> float:
    amount = float(line.get("amount") or 0)
    if amount > 0:
        return amount
    # Draft totals follow bill qty (money on the vendor invoice).
    qty = line_bill_qty(line) if line.get("bill_qty") is not None else float(line.get("qty") or 0)
    cost = float(line.get("cost") or 0)
    discount = float(line.get("discount") or 0)
    return max(0.0, qty * cost - discount)


def _normalize_line(
    raw: dict[str, Any], *, index: int = 0, vat_mode: str = "inclusive"
) -> dict[str, Any] | None:
    bill_qty = float(raw["bill_qty"]) if raw.get("bill_qty") is not None else float(raw.get("qty") or 0)
    free_qty = float(raw.get("free_qty") or 0)
    if raw.get("received_qty") is not None:
        received_qty = float(raw.get("received_qty") or 0)
    else:
        received_qty = bill_qty + free_qty
    # Receiving only free stock (bill 0, free/received > 0) is valid.
    if bill_qty <= 0 and received_qty <= 0 and free_qty <= 0:
        return None
    status = str(raw.get("status") or "ok").lower()
    if status not in {"ok", "hold", "mismatch"}:
        status = "ok"
    action = str(raw.get("variance_action") or "").strip().lower() or None
    if action and action not in VARIANCE_ACTIONS:
        action = None
    if action == VARIANCE_CHANGE_PRODUCT:
        status = "hold"
        raw = {**raw, "hold_reason": raw.get("hold_reason") or "เปลี่ยนสินค้า"}
    row = {
        "iclow_id": raw.get("iclow_id"),
        "bcode": str(raw.get("bcode") or "").strip(),
        "descr": raw.get("descr") or "",
        "bill_qty": bill_qty,
        "free_qty": free_qty,
        "received_qty": received_qty,
        "qty": bill_qty if bill_qty > 0 else received_qty,
        "variance_action": action,
        "ui": raw.get("ui") or "",
        "cost": float(raw.get("cost") or 0),
        "discount": float(raw.get("discount") or 0),
        "line_discount_type": str(raw.get("line_discount_type") or ""),
        "line_discount_value": raw.get("line_discount_value", raw.get("discount", 0)),
        "amount": 0.0,
        "entry_total_inc_vat": raw.get("entry_total_inc_vat"),
        "entry_total_ex_vat": raw.get("entry_total_ex_vat"),
        "po_docno": raw.get("po_docno") or raw.get("hq_po_docno") or "",
        "status": status,
        "hold_reason": raw.get("hold_reason"),
        "force_ok": bool(raw.get("force_ok")),
        "po_close_remaining": bool(raw.get("po_close_remaining")),
        "quarantine_qty": float(raw.get("quarantine_qty") or 0),
        "is_free_separate": bool(raw.get("is_free_separate")),
        "match_score": raw.get("match_score"),
        "flags": list(raw.get("flags") or []),
    }
    # Bill-style entry (price/unit or line total, after line discount) is
    # resolved by the calc engine and stored as the bill-basis line total so
    # re-running the calc at confirm time reproduces the same money.
    entry = calc_line_entry(raw)
    if entry is not None:
        inclusive = vat_mode == "inclusive"
        row["entry_total_inc_vat"] = entry["total"] if inclusive else None
        row["entry_total_ex_vat"] = None if inclusive else entry["total"]
        row["discount"] = entry["discount"]
        row["line_discount_value"] = raw.get("line_discount_value", raw.get("discount", 0))
    else:
        row["amount"] = _line_amount(row)
    if not row["bcode"] and status != "hold":
        raise HqReceiveError("missing_bcode", "มีรายการที่ไม่มีรหัสสินค้า")
    if not row["bcode"]:
        row["bcode"] = f"HOLD-{index + 1}"
        row["status"] = "hold"
    return row


def _normalize_lines(
    lines: list[dict[str, Any]] | None, vat_mode: str = "inclusive"
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for raw in lines or []:
        row = _normalize_line(raw, index=len(out), vat_mode=vat_mode)
        if row is not None:
            out.append(row)
    return out


DOC_TYPES = {"tax_invoice", "delivery_note", "non_vat"}


def _resolve_doc_type(payload: dict[str, Any]) -> str:
    doc_type = str(payload.get("doc_type") or "").strip().lower()
    if doc_type in DOC_TYPES:
        return doc_type
    if str(payload.get("vat_mode") or "").strip().lower() in {"non_vat", "nonvat", "none"}:
        return "non_vat"
    return "tax_invoice"


def _resolve_vat_mode(payload: dict[str, Any]) -> str:
    # Non-VAT documents never carry VAT, whatever the price-basis field says.
    if str(payload.get("doc_type") or "").strip().lower() == "non_vat":
        return "non_vat"
    mode = str(payload.get("vat_mode") or "").strip().lower()
    if mode in {"inclusive", "inc", "gross", "รวมภาษี"}:
        return "inclusive"
    if mode in {"exclusive", "ex", "net", "ไม่รวมภาษี"}:
        return "exclusive"
    if mode in {"non_vat", "nonvat", "none"}:
        return "non_vat"
    if payload.get("vat_rate") in (7, "7", 7.0) or float(payload.get("tax") or 0) > 0:
        return "inclusive"
    if payload.get("vat_rate") in (0, "0") or str(payload.get("doc_type") or "").lower() == "non_vat":
        return "non_vat"
    return "inclusive"


def _totals(lines: list[dict[str, Any]], payload: dict[str, Any]) -> dict[str, float]:
    # v0.4 calc engine: figure VAT mode, then compute exact-doc totals.
    from src.hq_receive.calc import compute_totals as _compute_totals

    mode = _resolve_vat_mode(payload)
    calc = _compute_totals(lines, {**payload, "vat_mode": mode})
    # Keep line-level calc results for the draft response.
    calc_lines = calc.get("lines") or []
    for i, cl in enumerate(calc_lines):
        if i < len(lines):
            lines[i].update({
                "unit_cost": cl.get("unit_cost"),
                "unit_cost_4dp": cl.get("unit_cost_4dp"),
                "line_base_2dp": cl.get("line_base_2dp"),
                "line_vat_2dp": cl.get("line_vat_2dp"),
                "line_total_2dp": cl.get("line_total_2dp"),
                "stock_qty": cl.get("stock_qty"),
                "amount": cl.get("amount", lines[i].get("amount", 0)),
            })
            # Canonical cost for PIDET.PRICE is the blended unit cost (4dp).
            if cl.get("unit_cost_4dp"):
                lines[i]["cost"] = float(cl["unit_cost_4dp"])
    return {
        "subtotal": float(calc.get("subtotal") or 0),
        "discount": float(calc.get("discount") or 0),
        "header_discount": float(calc.get("header_discount") or 0),
        "vat": float(calc.get("vat") or 0),
        "tax": float(calc.get("tax") or 0),
        "beforetax": float(calc.get("beforetax") or 0),
        "net": float(calc.get("net") or 0),
        "rounding_adj": float(calc.get("rounding_adj") or 0),
        "subtotal_bill": float(calc.get("subtotal_bill") or 0),
        "discount_bill": float(calc.get("discount_bill") or 0),
        "net_calc": float(calc.get("net_calc") or 0),
        "net_adjust": float(calc.get("net_adjust") or 0),
    }


def _opt_float(value: Any) -> float | None:
    if value is None or str(value).strip() == "":
        return None
    try:
        return round(float(value), 2)
    except (TypeError, ValueError):
        return None


def calc_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Live preview for the key-in page: the very same math as save/confirm."""
    mode = _resolve_vat_mode(payload)
    raw_lines = payload.get("lines") or []
    rows: list[dict[str, Any]] = []
    index_of: list[int] = []
    for i, raw in enumerate(raw_lines):
        try:
            row = _normalize_line(raw, index=len(rows), vat_mode=mode)
        except HqReceiveError:
            row = None
        if row is not None:
            rows.append(row)
            index_of.append(i)
    from src.hq_receive.calc import compute_totals as _compute_totals

    calc = _compute_totals(rows, {**payload, "vat_mode": mode})
    lines_out: list[dict[str, Any]] = [{} for _ in raw_lines]
    for pos, cl in zip(index_of, calc.get("lines") or []):
        lines_out[pos] = {
            "bill_price": cl.get("bill_price"),
            "line_total": cl.get("line_total"),
            "line_discount_amount": cl.get("line_discount_amount"),
            "unit_cost_4dp": cl.get("unit_cost_4dp"),
            "stock_qty": cl.get("stock_qty"),
        }
    bill_net = _opt_float(payload.get("bill_net"))
    net = float(calc.get("net") or 0)
    return {
        "vat_mode": mode,
        "doc_type": _resolve_doc_type(payload),
        "subtotal_bill": float(calc.get("subtotal_bill") or 0),
        "discount_bill": float(calc.get("discount_bill") or 0),
        "discount_steps": calc.get("discount_steps") or [],
        "beforetax": float(calc.get("beforetax") or 0),
        "vat": float(calc.get("vat") or 0),
        "net": net,
        "net_calc": float(calc.get("net_calc") or 0),
        "net_adjust": float(calc.get("net_adjust") or 0),
        "rounding_adj": float(calc.get("rounding_adj") or 0),
        "bill_net": bill_net,
        "bill_net_diff": None if bill_net is None else round(bill_net - net, 2),
        "max_net_adjust": MAX_NET_ADJUST,
        "lines": lines_out,
    }


def vendors_payload(*, q: str = "") -> dict[str, Any]:
    return {"vendors": search_vendors(q)}


def open_vendors_payload() -> dict[str, Any]:
    return {"vendors": list_open_vendors()}


def open_lines_payload(
    *,
    acctno: str = "",
    q: str = "",
    po_docnos: list[str] | None = None,
) -> dict[str, Any]:
    lines = list_open_lines(acctno=acctno, q=q, po_docnos=po_docnos)
    return {"lines": lines, "count": len(lines)}


def open_pos_payload(*, acctno: str = "") -> dict[str, Any]:
    pos = list_open_pos(acctno=acctno)
    return {"pos": pos, "count": len(pos)}


def create_product_payload(payload: dict[str, Any], *, actor: str) -> dict[str, Any]:
    product = create_product(payload, actor=actor)
    return {"product": product}


def update_product_payload(
    bcode: str, payload: dict[str, Any], *, actor: str
) -> dict[str, Any]:
    product = update_product(bcode, payload, actor=actor)
    return {"product": product}


def _header_body(payload: dict[str, Any], *, actor: str) -> dict[str, Any]:
    """Header fields shared by create/save, always explicit (never None)."""
    doc_type = _resolve_doc_type(payload)
    vat_mode = _resolve_vat_mode({**payload, "doc_type": doc_type})
    hdr_value = payload.get("header_discount_value")
    if hdr_value is None:
        # Legacy `discount` was an ex-VAT baht amount; the draft stores the
        # header discount in the bill's own basis.
        hdr_value = round(float(payload.get("discount") or 0) * (1.0 + VAT_RATE if vat_mode == "inclusive" else 1.0), 2)
    # Cascading header discounts: header_discount_type/value mirror step 1
    # (legacy readers); `header_discounts` keeps the full chain only when >1.
    from src.hq_receive.calc import header_discount_chain

    chain = header_discount_chain(payload)
    hdr_type = payload.get("header_discount_type") or "baht"
    if chain:
        hdr_type, hdr_value = chain[0]["type"], chain[0]["value"]
    return {
        "header_discounts": chain if len(chain) > 1 else None,
        "vendor_acctno": str(payload.get("vendor_acctno") or "").strip(),
        "vendor_name": payload.get("vendor_name"),
        "vendor_billno": str(payload.get("vendor_billno") or "").strip(),
        "vendor_bill_date": payload.get("vendor_bill_date") or None,
        "receive_date": payload.get("receive_date") or date.today().isoformat(),
        "pay_method": payload.get("pay_method") or "credit",
        "receiver": payload.get("receiver") or actor,
        "extraction_id": payload.get("extraction_id"),
        "doc_type": doc_type,
        "doc_no": payload.get("doc_no") or payload.get("vendor_billno") or "",
        "doc_date": payload.get("doc_date") or payload.get("vendor_bill_date") or None,
        "vat_mode": vat_mode,
        "calc_mode": payload.get("calc_mode") or "reverse",
        "header_discount_type": hdr_type,
        "header_discount_value": float(hdr_value or 0),
        "bill_net": _opt_float(payload.get("bill_net")),
        "notes": payload.get("notes"),
    }


def _po_docnos(payload: dict[str, Any], lines: list[dict[str, Any]]) -> list[str]:
    return payload.get("po_docnos") or sorted(
        {
            str(ln.get("po_docno") or "").strip()
            for ln in lines
            if str(ln.get("po_docno") or "").strip()
        }
    )


def create_draft(payload: dict[str, Any], *, actor: str) -> dict[str, Any]:
    head = _header_body(payload, actor=actor)
    lines = _normalize_lines(payload.get("lines"), head["vat_mode"])
    if not lines:
        raise HqReceiveError("empty_lines", "ยังไม่มีรายการสินค้า")
    totals = _totals(lines, {**payload, **head})
    body = {
        **head,
        "po_docnos": _po_docnos(payload, lines),
        "lines": lines,
        "created_by": actor,
        "updated_by": actor,
        **totals,
    }
    if not body["vendor_acctno"]:
        raise HqReceiveError("missing_vendor", "ยังไม่ได้เลือกเจ้าหนี้")
    return db.create_receipt(body)


def save_draft(receipt_id: str, payload: dict[str, Any], *, actor: str) -> dict[str, Any]:
    if "lines" in payload:
        head = _header_body(payload, actor=actor)
        lines = _normalize_lines(payload.get("lines"), head["vat_mode"])
        if not lines:
            raise HqReceiveError("empty_lines", "ยังไม่มีรายการสินค้า")
        body = {**head, "lines": lines, "po_docnos": _po_docnos(payload, lines)}
        body.update(_totals(lines, {**payload, **head}))
    else:
        body = {k: v for k, v in payload.items() if v is not None}
    body["updated_by"] = actor
    return db.update_receipt(receipt_id, body)


def get_draft(receipt_id: str) -> dict[str, Any]:
    return db.get_receipt(receipt_id)


def cancel_receipt(receipt_id: str, *, actor: str) -> dict[str, Any]:
    """Cancel a receipt that is not confirmed yet (status only; no PARTS9 writes)."""
    return {"receipt": db.cancel_receipt(receipt_id, actor=actor)}


def history_payload(*, limit: int = 40) -> dict[str, Any]:
    return {"receipts": db.list_history(limit=limit)}


def history_detail_payload(receipt_id: str) -> dict[str, Any]:
    """Read-only bill detail for the history tab (no PARTS9 / stock / PO / AP writes).

    Lines carry the putaway state computed from existing putaway logs:
    ``store_status`` is one of none | waiting | partial | done.
    """
    from src.hq_receive import db_v2
    from src.hq_receive.rules import line_stock_qty

    receipt = db.get_receipt(receipt_id)
    rid = str(receipt.get("receipt_id") or receipt_id)
    stored: dict[int, float] = {}
    try:
        for log in db_v2.list_putaway(receipt_id=rid):
            no = int(log.get("line_no") or 0)
            stored[no] = stored.get(no, 0.0) + float(log.get("qty_stored") or 0)
    except Exception:  # noqa: BLE001 - putaway state is informational only
        stored = {}
    lines: list[dict[str, Any]] = []
    for ln in receipt.get("lines") or []:
        hold = str(ln.get("status") or "ok").lower() == "hold"
        storable = 0.0 if hold else max(
            0.0, line_stock_qty(ln) - float(ln.get("quarantine_qty") or 0)
        )
        done = stored.get(int(ln.get("line_no") or 0), 0.0)
        if storable <= 0:
            stage = "none"
        elif done + 1e-9 >= storable:
            stage = "done"
        elif done > 0:
            stage = "partial"
        else:
            stage = "waiting"
        lines.append(
            {**ln, "storable_qty": storable, "stored_qty": done, "store_status": stage}
        )
    receipt = {k: v for k, v in receipt.items() if k != "lines"}
    return {"receipt": receipt, "lines": lines}


def confirm_receipt(receipt_id: str, *, actor: str) -> dict[str, Any]:
    from src.hq_receive import db_v2

    receipt = db.get_receipt(receipt_id)
    if receipt.get("status") == "canceled":
        raise HqReceiveError("already_canceled", "บิลนี้ถูกยกเลิกแล้ว ยืนยันรับเข้าไม่ได้")
    if receipt.get("status") not in {"draft", "dry_run"}:
        raise HqReceiveError("already_confirmed", "ใบรับนี้ยืนยันแล้ว")

    # Duplicate vendor-bill guard (double-click / retry safety).
    dup = db_v2.find_duplicate_vendor_bill(
        str(receipt.get("vendor_acctno") or ""), str(receipt.get("vendor_billno") or "")
    )
    if dup and str(dup.get("receipt_id") or "") != str(receipt_id):
        raise HqReceiveError(
            "duplicate_vendor_bill",
            f"บิลเจ้าหนี้ {receipt.get('vendor_billno')} รับเข้าแล้วที่ใบ {dup.get('short_id') or dup.get('receipt_id')}",
        )

    warnings: list[str] = []
    if totals_mismatch(receipt.get("expected_net"), receipt.get("net")):
        warnings.append("ยอดสุทธิในฟอร์มไม่ตรงกับยอดบิลที่ AI อ่านได้")

    claimed = False
    try:
        # Atomic claim (draft → confirming) — fails fast on concurrent confirm
        # or when Supabase persistence is unavailable for a live PARTS9 write.
        receipt = db_v2.claim_confirm(receipt_id, actor=actor)
        claimed = True
        result = post_vendor_receive(receipt, operator=actor)
    except Exception:
        if claimed:
            try:
                db_v2.release_claim(receipt_id, actor=actor)
            except Exception:
                pass
        raise
    dry_run = bool(result.get("dry_run"))
    kcw_billno = result.get("kcw_billno") or result.get("pimas_billno") or ""
    pimas_billno = result.get("pimas_billno") or kcw_billno or ""
    if dry_run and not kcw_billno:
        kcw_billno = "(preview)"
        pimas_billno = "(preview)"

    credit_note_row = None
    cn_meta = result.get("credit_note")
    cn_billno = result.get("cn_billno") or (cn_meta or {}).get("cn_billno")
    if cn_meta and cn_billno and not dry_run:
        try:
            credit_note_row = db.save_credit_note(
                {
                    "receipt_id": receipt_id,
                    "source_pimas_billno": str(pimas_billno),
                    "cn_billno": str(cn_billno),
                    "vendor_acctno": receipt.get("vendor_acctno"),
                    "vendor_name": receipt.get("vendor_name"),
                    "is_vat": bool(cn_meta.get("is_vat")),
                    "status": cn_meta.get("status") or (
                        "awaiting_vendor_doc" if cn_meta.get("is_vat") else "completed"
                    ),
                    "beforetax": cn_meta.get("beforetax"),
                    "tax": cn_meta.get("tax"),
                    "aftertax": cn_meta.get("aftertax"),
                    "lines": cn_meta.get("lines") or [],
                    "created_by": actor,
                }
            )
            if credit_note_row.get("status") == "awaiting_vendor_doc":
                warnings.append(
                    f"สร้างใบลดหนี้ชั่วคราว {cn_billno} — กรอกเลขที่/วันที่จากเจ้าหนี้ที่แท็บใบลดหนี้"
                )
            else:
                warnings.append(f"สร้างใบลดหนี้ {cn_billno}")
        except HqReceiveError as exc:
            if exc.code == "credit_note_duplicate":
                credit_note_row = db.find_active_credit_note_for_source(str(pimas_billno))
                warnings.append(exc.message)
            else:
                raise
    elif cn_meta and dry_run:
        warnings.append(
            "Dry-run: จะสร้างใบลดหนี้ "
            + str((cn_meta.get("prefix") or "") + "…")
            + (" (รอเอกสาร VAT)" if cn_meta.get("is_vat") else "")
        )

    saved = _mark_confirmed_with_retry(
        receipt_id,
        kcw_billno=str(kcw_billno),
        pimas_billno=str(pimas_billno),
        actor=actor,
        dry_run=dry_run,
        receipt=receipt,
    )
    if not dry_run:
        _remember_vendor_vat(receipt, actor=actor)
    sticker_lines = [
        {
            "bcode": ln.get("bcode"),
            "qty": line_sticker_qty(ln),
            "descr": ln.get("descr") or "",
        }
        for ln in (saved.get("lines") or receipt.get("lines") or [])
        if str(ln.get("status") or "ok").lower() != "hold" and line_sticker_qty(ln) > 0
    ]
    return {
        "receipt": saved,
        "write": result,
        "credit_note": credit_note_row,
        "sticker_lines": sticker_lines,
        "write_enabled": get_hq_receive_settings().write_enabled,
        "warnings": warnings,
    }


def _mark_confirmed_with_retry(
    receipt_id: str,
    *,
    kcw_billno: str,
    pimas_billno: str,
    actor: str,
    dry_run: bool,
    receipt: dict[str, Any],
) -> dict[str, Any]:
    """Persist confirmed state in Supabase after PARTS9 write (with retry).

    If PARTS9 already committed (`not dry_run`) and Supabase still fails after
    retries, keep the receipt in `confirming` (never release claim) and surface
    a clear error naming `pimas_billno` so the operator does not double-post.
    """
    delays = () if dry_run else _MARK_CONFIRMED_RETRY_DELAYS
    last_exc: Exception | None = None
    for attempt in range(len(delays) + 1):
        try:
            return db.mark_confirmed(
                receipt_id,
                kcw_billno=kcw_billno,
                pimas_billno=pimas_billno,
                actor=actor,
                dry_run=dry_run,
            )
        except Exception as exc:
            last_exc = exc
            if attempt < len(delays):
                time.sleep(delays[attempt])
    if dry_run and last_exc is not None:
        raise last_exc
    logger.critical(
        "PARTS9 posted %s (vendor=%s vendor_bill=%s net=%s) but Supabase mark_confirmed failed for receipt %s",
        pimas_billno,
        receipt.get("vendor_acctno"),
        receipt.get("vendor_billno"),
        receipt.get("net"),
        receipt_id,
        exc_info=last_exc,
    )
    raise HqReceiveError(
        "post_saved_supabase_failed",
        f"บันทึกรับสินค้าเข้าระบบเก่าสำเร็จแล้ว (เลขที่ {pimas_billno}) "
        "แต่บันทึกสถานะลงระบบใหม่ไม่สำเร็จ — ห้ามกดยืนยันหรือรับเข้าซ้ำ กรุณาแจ้งทีมไอทีเพื่อซิงค์ประวัติบิล",
    ) from last_exc


def _remember_vendor_vat(receipt: dict[str, Any], *, actor: str) -> None:
    """Remember the latest VAT format used with this vendor (best-effort)."""
    from src.hq_receive import db_v2

    acct = str(receipt.get("vendor_acctno") or "").strip()
    if not acct:
        return
    try:
        mode = _resolve_vat_mode(receipt)
        prev = db_v2.get_vendor_pref(acct) or {}
        db_v2.save_vendor_pref(
            {
                "vendor_acctno": acct,
                "default_vat_mode": mode,
                "default_credit_days": prev.get("default_credit_days"),
                "updated_by": actor,
            }
        )
    except Exception:
        pass  # preference is a convenience; never fail a posted receipt


def credit_notes_payload(*, status: str = "", limit: int = 80) -> dict[str, Any]:
    return {"credit_notes": db.list_credit_notes(status=status, limit=limit)}


def fill_vendor_credit_note(
    credit_note_id: str,
    *,
    vendor_cn_no: str,
    vendor_cn_date: str | None,
    actor: str,
) -> dict[str, Any]:
    row = db.get_credit_note(credit_note_id)
    note = str(vendor_cn_no or "").strip()
    if not note:
        raise HqReceiveError("missing_vendor_cn", "กรอกเลขที่ใบลดหนี้จากเจ้าหนี้")
    settings = get_hq_receive_settings()
    if settings.write_enabled:
        engine = writer_engine_for_branch("hq")
        with engine.begin() as conn:
            stamp_vendor_cn_doc(
                conn,
                cn_billno=str(row.get("cn_billno") or ""),
                vendor_cn_no=note,
                vendor_cn_date=vendor_cn_date,
            )
    saved = db.complete_credit_note(
        credit_note_id,
        vendor_cn_no=note,
        vendor_cn_date=vendor_cn_date,
        actor=actor,
    )
    return {
        "credit_note": saved,
        "write_enabled": settings.write_enabled,
        "parts9_updated": bool(settings.write_enabled),
    }


def extract_invoice(
    *,
    image_bytes: bytes,
    content_type: str | None,
    vendor_acctno: str,
    file_name: str,
    actor: str,
) -> dict[str, Any]:
    return invoice_ai.extract_invoice_from_image(
        image_bytes,
        content_type=content_type,
        vendor_acctno=vendor_acctno,
        file_name=file_name,
        actor=actor,
    )


def match_invoice(extraction_id: str, *, vendor_acctno: str = "", actor: str = "") -> dict[str, Any]:
    matched = invoice_ai.match_extraction_to_open(
        extraction_id, vendor_acctno=vendor_acctno
    )
    if matched.get("discrepancies"):
        db.save_discrepancies(
            matched["discrepancies"],
            extraction_id=extraction_id,
            actor=actor,
        )
    return matched


def discrepancies_payload(*, status: str = "open", limit: int = 80) -> dict[str, Any]:
    return {"discrepancies": db.list_discrepancies(status=status, limit=limit)}


def sticker_config() -> dict[str, Any]:
    return sticker_svc.config_payload()


def sticker_preview(body: dict[str, Any]) -> dict[str, Any]:
    return sticker_svc.preview(
        body.get("lines") or [],
        printer_model=str(body.get("printer_model") or ""),
        all_previews=bool(body.get("all_previews")),
    )


def _assert_receipt_not_canceled(receipt_id: Any) -> None:
    rid = str(receipt_id or "").strip()
    if not rid:
        return
    try:
        receipt = db.get_receipt(rid)
    except HqReceiveError as exc:
        if exc.code == "not_found":
            return
        raise
    if receipt.get("status") == "canceled":
        raise HqReceiveError("receipt_canceled", "บิลนี้ถูกยกเลิกแล้ว พิมพ์บาร์โค้ดไม่ได้")


def sticker_print(body: dict[str, Any], *, actor: str) -> dict[str, Any]:
    _assert_receipt_not_canceled(body.get("receipt_id"))
    seen: set[str] = set()
    for ln in body.get("lines") or []:
        rid = str(ln.get("receipt_id") or "").strip()
        if rid and rid not in seen:
            seen.add(rid)
            _assert_receipt_not_canceled(rid)
    return sticker_svc.print_or_download(
        body.get("lines") or [],
        action=str(body.get("action") or "download"),
        printer_model=str(body.get("printer_model") or ""),
        printer_host=str(body.get("printer_host") or ""),
        receipt_id=body.get("receipt_id"),
        pimas_billno=body.get("pimas_billno"),
        actor=actor,
    )


def sticker_jobs(*, receipt_id: str | None = None, limit: int = 40) -> dict[str, Any]:
    jobs = sticker_svc.list_jobs(receipt_id=receipt_id, limit=limit)
    # Display/search only: attach the vendor (เจ้าหนี้) bill number and company code (vendor_acctno);
    # receipt_id/pimas_billno stay as-is.
    vendor_by_rid: dict[str, str] = {}
    acct_by_rid: dict[str, str] = {}
    try:
        for h in db.list_history(limit=1000):
            rid_h = str(h.get("receipt_id"))
            vendor_by_rid[rid_h] = str(h.get("vendor_billno") or "").strip()
            acct_by_rid[rid_h] = str(h.get("vendor_acctno") or "").strip()
    except Exception:
        pass
    out: list[dict[str, Any]] = []
    for j in jobs:
        rid = str(j.get("receipt_id") or "")
        if rid and rid not in vendor_by_rid:
            try:
                full = db.get_receipt(rid)
                vendor_by_rid[rid] = str(full.get("vendor_billno") or "").strip()
                acct_by_rid[rid] = str(full.get("vendor_acctno") or "").strip()
            except Exception:
                vendor_by_rid[rid] = ""
                acct_by_rid[rid] = ""
        out.append({
            **j,
            "vendor_billno": vendor_by_rid.get(rid, ""),
            "vendor_acctno": str(j.get("vendor_acctno") or acct_by_rid.get(rid, "") or "").strip(),
        })
    return {"jobs": out}


def sticker_pending_payload() -> dict[str, Any]:
    """Confirmed receipts still in the "รอพิมพ์" stage, with printable lines (read-only).

    Uses the same stage rule as the top status bar (putaway.queue_payload), so the
    count shown there always matches what the barcode tab can list.
    """
    from src.hq_receive import putaway

    out: list[dict[str, Any]] = []
    for r in putaway.queue_payload().get("receipts") or []:
        if r.get("stage") != "waiting_print":
            continue
        try:
            full = db.get_receipt(str(r.get("receipt_id")))
        except HqReceiveError:
            continue
        lines = [
            {
                "bcode": ln.get("bcode"),
                "qty": int(round(line_sticker_qty(ln))),
                "descr": ln.get("descr") or "",
            }
            for ln in full.get("lines") or []
            if str(ln.get("bcode") or "").strip() and line_sticker_qty(ln) > 0
        ]
        lines = [ln for ln in lines if ln["qty"] > 0]
        if not lines:
            continue
        out.append({
            "receipt_id": r.get("receipt_id"),
            "short_id": r.get("short_id"),
            "vendor_acctno": r.get("vendor_acctno"),
            "vendor_name": r.get("vendor_name"),
            "pimas_billno": r.get("pimas_billno"),
            "vendor_billno": str(r.get("vendor_billno") or full.get("vendor_billno") or "").strip(),
            "lines": lines,
        })
    return {"receipts": out, "count": len(out)}


def meta_payload() -> dict[str, Any]:
    settings = get_hq_receive_settings()
    return {
        "service": "kcw-hq-receive",
        "write_enabled": settings.write_enabled,
        "listen_port": settings.hq_receive_listen_port,
        "today": date.today().isoformat(),
        "cost_tolerance_pct": settings.hq_receive_cost_tolerance_pct,
        "qty_tolerance": settings.hq_receive_qty_tolerance,
        "total_tolerance": settings.hq_receive_total_tolerance,
        "sticker_printer_model": sticker_svc.resolve_printer()[0],
        "rules": RULES_SUMMARY,
    }
