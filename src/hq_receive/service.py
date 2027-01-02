from __future__ import annotations

import logging
import time
from datetime import date
from typing import Any

from src.hq_receive import db
from src.hq_receive.calc import MAX_NET_ADJUST, VAT_RATE

logger = logging.getLogger(__name__)
_MARK_CONFIRMED_RETRY_DELAYS = (0.3, 0.8)
from src.hq_receive.calc import line_discount_effective as calc_line_discount_effective
from src.hq_receive.calc import line_discount_text as calc_line_discount_text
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
from src.hq_receive.legacy_text import clean_vendor_billno
from src.hq_receive.rules import (
    RULES_SUMMARY,
    assert_vendor_bill_header,
    line_stock_qty,
    VARIANCE_CHANGE_PRODUCT,
    VARIANCE_ACTIONS,
    line_bill_qty,
    line_mtp,
    line_received_qty,
    line_sticker_qty,
    normalize_keyed_ce_date,
    qty_tolerance,
    totals_mismatch,
)
from src.hq_receive.writers.claim_pimas import (
    convert_return_credit_to_claim,
    post_claim_receive,
    post_goods_claim,
)
from src.hq_receive.writers.credit_note_pimas import (
    cancel_posted_credit_note,
    rename_vendor_credit_note,
    post_claim_credit_note,
    post_goods_return,
    stamp_vendor_cn_doc,
    stamp_vendor_dn_doc,
)
from src.hq_receive.writers.receive_amend import (
    amend_vendor_receive,
    becomes_vat_bill,
    plan_amend,
    rename_vendor_receive,
    resolve_apmas_vendor,
)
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


def _line_mtp_value(raw: dict[str, Any]) -> float:
    try:
        mtp = float(raw.get("mtp") or 0)
    except (TypeError, ValueError):
        mtp = 0.0
    if mtp > 0:
        return mtp
    # Infer from keyed pack fields when the client sent UI2 without mtp.
    ui = str(raw.get("ui") or "").strip()
    ui2 = str(raw.get("ui2") or "").strip()
    try:
        mtp2 = float(raw.get("mtp2") or 0)
    except (TypeError, ValueError):
        mtp2 = 0.0
    if ui and ui2 and ui == ui2 and mtp2 > 1:
        return mtp2
    return 1.0


def _optional_mtp2(raw: dict[str, Any]) -> float | None:
    try:
        mtp2 = float(raw.get("mtp2")) if raw.get("mtp2") is not None else None
    except (TypeError, ValueError):
        return None
    return mtp2 if mtp2 and mtp2 > 0 else None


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
        "line_no": raw.get("line_no"),
        "iclow_id": raw.get("iclow_id"),
        "bcode": str(raw.get("bcode") or "").strip(),
        "descr": raw.get("descr") or "",
        "bill_qty": bill_qty,
        "free_qty": free_qty,
        "received_qty": received_qty,
        "qty": bill_qty if bill_qty > 0 else received_qty,
        "variance_action": action,
        "ui": raw.get("ui") or "",
        "mtp": _line_mtp_value(raw),
        "cost": float(raw.get("cost") or 0),
        "discount": float(raw.get("discount") or 0),
        "line_discount_type": str(raw.get("line_discount_type") or ""),
        # numeric column = effective value; multi-step text ("1+0.50") kept as keyed
        "line_discount_value": calc_line_discount_effective(raw),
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
    ui1 = str(raw.get("ui1") or "").strip()
    ui2 = str(raw.get("ui2") or "").strip()
    mtp2 = _optional_mtp2(raw)
    if ui1:
        row["ui1"] = ui1
    if ui2:
        row["ui2"] = ui2
    if mtp2 is not None:
        row["mtp2"] = mtp2
    # Bill-style entry (price/unit or line total, after line discount) is
    # resolved by the calc engine and stored as the bill-basis line total so
    # re-running the calc at confirm time reproduces the same money.
    disc_text = calc_line_discount_text(raw)
    if disc_text:
        # only set for multi-step discounts so plain bills never need the column
        row["line_discount_text"] = disc_text
    entry = calc_line_entry(raw)
    if entry is not None:
        inclusive = vat_mode == "inclusive"
        row["entry_total_inc_vat"] = entry["total"] if inclusive else None
        row["entry_total_ex_vat"] = None if inclusive else entry["total"]
        row["discount"] = entry["discount"]
        # Keep keyed unit in memory for COSTSET1 / PIDET.PRICE (overlay has no column).
        if entry.get("price"):
            row["bill_price"] = float(entry["price"])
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
                "mtp": cl.get("mtp", lines[i].get("mtp", 1)),
                "amount": cl.get("amount", lines[i].get("amount", 0)),
            })
            # Canonical cost for ICMAS.COSTLAST is the blended primary-unit cost (4dp).
            if cl.get("unit_cost_4dp"):
                lines[i]["cost"] = float(cl["unit_cost_4dp"])
            # Keep keyed bill unit in memory for COSTSET1 / PIDET.PRICE (not a DB column).
            if cl.get("bill_price") is not None:
                lines[i]["bill_price"] = cl.get("bill_price")
            if cl.get("line_total") is not None:
                lines[i]["line_total"] = cl.get("line_total")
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
            "mtp": cl.get("mtp"),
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
    from src.hq_receive.db_v2 import po_vendor_pool

    bill = (acctno or "").strip().upper()
    lines = list_open_lines(acctno=acctno, q=q, po_docnos=po_docnos)
    return {
        "lines": lines,
        "count": len(lines),
        "bill_vendor": bill,
        "po_vendor_pool": po_vendor_pool(bill) if bill else [],
    }


def open_pos_payload(*, acctno: str = "") -> dict[str, Any]:
    from src.hq_receive.db_v2 import po_vendor_pool

    bill = (acctno or "").strip().upper()
    pos = list_open_pos(acctno=acctno)
    return {
        "pos": pos,
        "count": len(pos),
        "bill_vendor": bill,
        "po_vendor_pool": po_vendor_pool(bill) if bill else [],
    }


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
    vendor_billno = clean_vendor_billno(payload.get("vendor_billno"))
    doc_no_raw = payload.get("doc_no")
    doc_no = clean_vendor_billno(doc_no_raw) if doc_no_raw else vendor_billno
    vendor_bill_date = normalize_keyed_ce_date(
        payload.get("vendor_bill_date"),
        error_code="bad_vendor_bill_date",
        error_label="วันที่บิล",
    )
    receive_date = normalize_keyed_ce_date(
        payload.get("receive_date") or date.today().isoformat(),
        error_code="bad_receive_date",
        error_label="วันที่รับ",
    )
    doc_date = normalize_keyed_ce_date(
        payload.get("doc_date") or vendor_bill_date,
        error_code="bad_doc_date",
        error_label="วันที่เอกสาร",
    )
    return {
        "header_discounts": chain if len(chain) > 1 else None,
        "vendor_acctno": str(payload.get("vendor_acctno") or "").strip(),
        "vendor_name": payload.get("vendor_name"),
        "vendor_billno": vendor_billno,
        "vendor_bill_date": vendor_bill_date,
        "receive_date": receive_date,
        "pay_method": payload.get("pay_method") or "credit",
        "receiver": payload.get("receiver") or actor,
        "extraction_id": payload.get("extraction_id"),
        "doc_type": doc_type,
        "doc_no": doc_no,
        "doc_date": doc_date,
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
        if "vendor_billno" in body:
            body["vendor_billno"] = clean_vendor_billno(body.get("vendor_billno"))
        if "doc_no" in body and body.get("doc_no") is not None:
            body["doc_no"] = clean_vendor_billno(body.get("doc_no"))
        _normalize_header_dates(body)
    body["updated_by"] = actor
    return db.update_receipt(receipt_id, body)


def _normalize_header_dates(body: dict[str, Any]) -> None:
    """Convert any keyed header dates on a partial draft save to ค.ศ. ISO."""
    labels = (
        ("vendor_bill_date", "bad_vendor_bill_date", "วันที่บิล"),
        ("receive_date", "bad_receive_date", "วันที่รับ"),
        ("doc_date", "bad_doc_date", "วันที่เอกสาร"),
    )
    for key, code, label in labels:
        if key in body and body.get(key):
            body[key] = normalize_keyed_ce_date(
                body.get(key), error_code=code, error_label=label
            )


def _normalize_receipt_keyed_dates(receipt: dict[str, Any]) -> dict[str, Any]:
    """Return a copy whose keyed dates are stored as ค.ศ. before PARTS9 post."""
    out = dict(receipt)
    _normalize_header_dates(out)
    return out


def _persist_normalized_receipt_dates(
    receipt_id: str, receipt: dict[str, Any], *, actor: str
) -> None:
    """Write converted ค.ศ. dates back to a still-draft overlay before confirm."""
    stored = db.get_receipt(receipt_id)
    patch: dict[str, Any] = {}
    for key in ("vendor_bill_date", "receive_date", "doc_date"):
        new = str(receipt.get(key) or "").strip()[:10]
        old = str(stored.get(key) or "").strip()[:10]
        if new and new != old:
            patch[key] = receipt[key]
    if patch:
        patch["updated_by"] = actor
        db.update_receipt(receipt_id, patch)


def _enrich_lines_with_packs(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach live PARTS9 UI1/UI2/MTP2 so the draft can show / switch packs.

    Chosen line ``ui`` / ``mtp`` stay as keyed. Never invents unit names.
    """
    if not lines:
        return lines
    bcodes = [str(ln.get("bcode") or "").strip() for ln in lines if ln.get("bcode")]
    products: dict[str, dict[str, Any]] = {}
    if bcodes:
        try:
            from src.hq_po.iclow_read import fetch_sheet_products

            products = fetch_sheet_products(bcodes) or {}
        except Exception:  # noqa: BLE001 - pack labels are display-only
            products = {}
    out: list[dict[str, Any]] = []
    for ln in lines:
        bcode = str(ln.get("bcode") or "").strip()
        product = products.get(bcode) or {}
        ui1 = str(product.get("ui") or ln.get("ui1") or "").strip()
        ui2 = str(product.get("ui2") or ln.get("ui2") or "").strip()
        try:
            mtp2 = float(product.get("mtp2") or ln.get("mtp2") or 0) or None
        except (TypeError, ValueError):
            mtp2 = None
        if mtp2 is not None and mtp2 <= 1:
            mtp2 = None
        row = dict(ln)
        if ui1:
            row["ui1"] = ui1
        if ui2:
            row["ui2"] = ui2
        if mtp2 is not None:
            row["mtp2"] = mtp2
        # Blank chosen ui → show primary from PARTS9 (not a guessed ชิ้น/unit).
        if not str(row.get("ui") or "").strip() and ui1:
            row["ui"] = ui1
        # HQ on-hand from the same ICMAS fetch (no extra query). Missing → leave null.
        if "qtyoh2" in product:
            row["qtyoh2"] = product.get("qtyoh2")
        out.append(row)
    return out


def get_draft(receipt_id: str) -> dict[str, Any]:
    receipt = db.get_receipt(receipt_id)
    lines = _enrich_lines_with_packs(list(receipt.get("lines") or []))
    return {**receipt, "lines": lines}


def cancel_receipt(receipt_id: str, *, actor: str) -> dict[str, Any]:
    """Cancel a receipt that is not confirmed yet (status only; no PARTS9 writes)."""
    return {"receipt": db.cancel_receipt(receipt_id, actor=actor)}


def history_payload(
    *,
    page: int = 1,
    page_size: int | None = None,
    limit: int | None = None,
    q: str = "",
) -> dict[str, Any]:
    """Paginated history tab payload. ``limit`` is accepted as an alias for ``page_size``."""
    size = page_size if page_size is not None else (limit if limit is not None else 30)
    return db.list_history_page(page=page, page_size=size, q=q)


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
    returned = db.returned_qty_by_line(rid)
    claimed = db.claimed_qty_by_line(rid)
    claim_open = db.claim_open_qty_by_line(rid)
    returns = []
    for cn in db.list_credit_notes(receipt_id=rid, kind="return", limit=50):
        row = dict(cn)
        row["can_convert_to_claim"] = db.return_cn_can_convert_to_claim(row)
        row["can_cancel"] = db.credit_note_can_cancel(row)
        row["can_edit_vendor_doc"] = db.credit_note_can_edit_vendor_doc(row)
        returns.append(row)
    claims = [
        c
        for c in db.list_claims(receipt_id=rid, limit=50)
        if str(c.get("status") or "") != "canceled"
    ]
    lines: list[dict[str, Any]] = []
    for ln in _enrich_lines_with_packs(list(receipt.get("lines") or [])):
        hold = str(ln.get("status") or "ok").lower() == "hold"
        storable = 0.0 if hold else max(
            0.0, line_stock_qty(ln) - float(ln.get("quarantine_qty") or 0)
        )
        try:
            line_no = int(ln.get("line_no") or 0)
        except (TypeError, ValueError):
            line_no = 0
        done = stored.get(line_no, 0.0)
        if storable <= 0:
            stage = "none"
        elif done + 1e-9 >= storable:
            stage = "done"
        elif done > 0:
            stage = "partial"
        else:
            stage = "waiting"
        received = line_received_qty(ln)
        already_ret = float(returned.get(line_no, 0.0) or 0)
        already_claim = float(claimed.get(line_no, 0.0) or 0)
        open_claim = float(claim_open.get(line_no, 0.0) or 0)
        # Claimed-out units (even after replacement in) cannot be returned/claimed again.
        available = 0.0 if hold else max(
            0.0, round(received - already_ret - already_claim, 4)
        )
        lines.append(
            {
                **ln,
                "storable_qty": storable,
                "stored_qty": done,
                "store_status": stage,
                "returned_qty": already_ret,
                "claimed_qty": already_claim,
                "claim_open_qty": open_claim,
                "returnable_qty": available,
                "claimable_qty": available,
            }
        )
    receipt = {k: v for k, v in receipt.items() if k != "lines"}
    try:
        amendments = db_v2.list_amendments(rid)
    except Exception:  # noqa: BLE001 - history display only
        amendments = []
    status = str(receipt.get("status") or "")
    confirmed = status == "confirmed"
    editing = status == "editing"
    claim_recv = db.is_claim_receive_receipt(receipt)
    can_return = (
        confirmed
        and not claim_recv
        and any(float(ln.get("returnable_qty") or 0) > qty_tolerance() for ln in lines)
    )
    can_claim = can_return
    can_recover = status == "confirming" and not receipt.get("confirmed_at")
    doc_type = str(receipt.get("doc_type") or "tax_invoice").strip().lower()
    tax_matched = False
    if confirmed and doc_type == "delivery_note":
        try:
            tax_matched = any(
                float(a.get("allocated_net") or 0) > 0.005
                for a in db_v2.list_tax_allocations(receipt_id=rid)
            )
        except Exception:  # noqa: BLE001 - detail flags are informational
            tax_matched = False
    # Unlock is the only edit entry for committed bills (admin/exec), except the vendor
    # bill number and date, which any user may correct. After unlock, staff resume key-in and
    # save via amend. Direct can_amend on confirmed is false.
    # Claim-receive overlay receipts are barcode/putaway only — never unlock/return/claim.
    return {
        "receipt": receipt,
        "lines": lines,
        "amendments": amendments,
        "returns": returns,
        "claims": claims,
        "can_amend": False,
        "can_unlock": (
            confirmed
            and not claim_recv
            and bool(str(receipt.get("pimas_billno") or "").strip())
        ),
        "can_edit_billno": (
            (confirmed or editing)
            and not claim_recv
            and not tax_matched
            and bool(str(receipt.get("pimas_billno") or "").strip())
        ),
        "can_resume_edit": editing and not claim_recv,
        "can_lock": editing and not claim_recv,
        "can_return": can_return,
        "can_claim": can_claim,
        "can_recover": can_recover,
        "is_claim_receive": claim_recv,
        "tax_invoice_matched": tax_matched,
        "status_label": db.history_display_status(receipt),
        "unlock_reason": receipt.get("unlock_reason"),
    }


def _alloc_kcw_billno_for_sync() -> str:
    """Next Supabase-only KBN… when recovering a PARTS9 bill that never got mark_confirmed."""
    from datetime import datetime

    from src.hq_receive import db_v2
    from src.hq_receive.docno import bn_prefix, format_bn

    when = datetime.now()
    prefix = bn_prefix(when)
    seq = int(db_v2.max_kcw_bn_seq(prefix) or 0)
    return format_bn(seq + 1, when)


def _receive_billdate(receipt: dict[str, Any]):
    from datetime import datetime

    now = datetime.now()
    billdate = now.replace(hour=0, minute=0, second=0, microsecond=0)
    raw = str(receipt.get("receive_date") or "")[:10]
    if raw:
        try:
            billdate = datetime.strptime(raw, "%Y-%m-%d")
        except ValueError:
            pass
    return billdate


def recover_confirming_receipt(receipt_id: str, *, actor: str) -> dict[str, Any]:
    """Unstick a receipt left in ``confirming`` without double-posting PARTS9.

    Confirm-path only (never confirmed): check PARTS9 for the vendor bill —
    if present, finish overlay as confirmed; if absent, release back to draft
    so the operator can continue keying / confirm again.
    """
    from src.hq_receive import db_v2
    from src.hq_receive.writers.receive_pimas import find_posted_vendor_receive

    rid = str(receipt_id or "").strip()
    receipt = db.get_receipt(rid)
    status = str(receipt.get("status") or "")
    if status != "confirming":
        raise HqReceiveError(
            "not_confirming",
            "กู้ได้เฉพาะบิลที่ค้างสถานะกำลังยืนยัน",
        )
    # Amend claim also uses confirming, but keeps confirmed_at from the original post.
    if receipt.get("confirmed_at"):
        raise HqReceiveError(
            "amend_confirming",
            "บิลนี้ค้างระหว่างแก้ไขบิลที่ยืนยันแล้ว — ห้ามปลดเป็นร่าง กรุณาแจ้งทีมไอที",
        )

    vendor_billno = clean_vendor_billno(receipt.get("vendor_billno"))
    acct = str(receipt.get("vendor_acctno") or "").strip()
    posted = None
    settings = get_hq_receive_settings()
    if settings.write_enabled and vendor_billno:
        try:
            posted = find_posted_vendor_receive(
                acct, vendor_billno, billdate=_receive_billdate(receipt)
            )
        except Exception as exc:
            logger.exception("PARTS9 lookup failed while recovering receipt %s", rid)
            raise HqReceiveError(
                "parts9_lookup_failed",
                "ตรวจระบบเก่าไม่สำเร็จ — ยังไม่ปลดบิลเพื่อกันบันทึกซ้ำ กรุณาลองใหม่หรือแจ้งทีมไอที",
            ) from exc
        if not posted:
            raw = str(receipt.get("vendor_billno") or "").strip()
            if raw and raw != vendor_billno:
                try:
                    posted = find_posted_vendor_receive(
                        acct, raw, billdate=_receive_billdate(receipt)
                    )
                except Exception as exc:
                    logger.exception(
                        "PARTS9 lookup (raw billno) failed while recovering receipt %s", rid
                    )
                    raise HqReceiveError(
                        "parts9_lookup_failed",
                        "ตรวจระบบเก่าไม่สำเร็จ — ยังไม่ปลดบิลเพื่อกันบันทึกซ้ำ กรุณาลองใหม่หรือแจ้งทีมไอที",
                    ) from exc

    if posted and posted.get("pimas_billno"):
        pimas_billno = str(posted["pimas_billno"])
        kcw_billno = str(receipt.get("kcw_billno") or "").strip() or _alloc_kcw_billno_for_sync()
        saved = db.mark_confirmed(
            rid,
            kcw_billno=kcw_billno,
            pimas_billno=pimas_billno,
            actor=actor,
            dry_run=False,
            vendor_billno=vendor_billno or None,
        )
        return {
            "action": "synced_confirmed",
            "receipt": saved,
            "pimas_billno": pimas_billno,
            "kcw_billno": kcw_billno,
            "message": (
                f"พบบิลในระบบเก่าแล้ว ({pimas_billno}) — ซิงค์สถานะรับเข้าแล้ว "
                "ห้ามยืนยันซ้ำ"
            ),
        }

    if not db_v2.release_claim(rid, actor=actor):
        raise HqReceiveError(
            "release_failed",
            "ปลดสถานะกำลังยืนยันไม่สำเร็จ — ลองใหม่หรือแจ้งทีมไอที",
        )
    patch: dict[str, Any] = {"updated_by": actor}
    if vendor_billno and vendor_billno != str(receipt.get("vendor_billno") or "").strip():
        patch["vendor_billno"] = vendor_billno
        patch["doc_no"] = vendor_billno
    if len(patch) > 1:
        try:
            db.update_receipt(rid, patch)
        except Exception:
            logger.exception("cleaned vendor_billno not saved for recovered receipt %s", rid)
    saved = db.get_receipt(rid)
    if str(saved.get("status") or "") != "draft":
        raise HqReceiveError(
            "release_failed",
            "ปลดสถานะกำลังยืนยันไม่สำเร็จ — ลองใหม่หรือแจ้งทีมไอที",
        )
    return {
        "action": "released_to_draft",
        "receipt": saved,
        "pimas_billno": None,
        "message": (
            "ยังไม่พบบิลในระบบเก่า — ปลดเป็นร่างแล้ว สามารถเปิดบิลเดิมคีย์ต่อหรือยืนยันใหม่ได้ "
            "(จะไม่ซ้ำสต็อก/เจ้าหนี้)"
        ),
    }


def confirm_receipt(receipt_id: str, *, actor: str) -> dict[str, Any]:
    from src.hq_receive import db_v2

    receipt = db.get_receipt(receipt_id)
    if receipt.get("status") == "canceled":
        raise HqReceiveError("already_canceled", "บิลนี้ถูกยกเลิกแล้ว ยืนยันรับเข้าไม่ได้")
    if receipt.get("status") == "confirming" and not receipt.get("confirmed_at"):
        # Stuck confirm claim: recover first (sync or release), then continue if draft.
        recovered = recover_confirming_receipt(receipt_id, actor=actor)
        if recovered.get("action") == "synced_confirmed":
            return {
                "receipt": recovered["receipt"],
                "write": {
                    "status": "confirmed",
                    "pimas_billno": recovered.get("pimas_billno"),
                    "kcw_billno": recovered.get("kcw_billno"),
                    "recovered": True,
                },
                "credit_note": None,
                "sticker_lines": [
                    {
                        "bcode": ln.get("bcode"),
                        "qty": line_sticker_qty(ln),
                        "descr": ln.get("descr") or "",
                    }
                    for ln in (recovered["receipt"].get("lines") or [])
                    if str(ln.get("status") or "ok").lower() != "hold"
                    and line_sticker_qty(ln) > 0
                ],
                "write_enabled": get_hq_receive_settings().write_enabled,
                "warnings": [recovered.get("message") or "กู้บิลจากสถานะกำลังยืนยันแล้ว"],
            }
        receipt = recovered["receipt"]
    if str(receipt.get("status") or "") == "editing":
        raise HqReceiveError(
            "use_amend",
            "บิลนี้ปลดล็อกแก้ไขแล้ว — กดบันทึกการแก้ไขบิล (ไม่ใช่ยืนยันรับเข้าใหม่)",
        )
    if receipt.get("status") not in {"draft", "dry_run"}:
        raise HqReceiveError("already_confirmed", "ใบรับนี้ยืนยันแล้ว")

    # Same truncated vendor bill no. for duplicate check and Supabase storage.
    vendor_billno = clean_vendor_billno(receipt.get("vendor_billno"))
    receipt = {
        **receipt,
        "vendor_billno": vendor_billno,
        "doc_no": clean_vendor_billno(receipt.get("doc_no")) or vendor_billno,
    }
    receipt = _normalize_receipt_keyed_dates(receipt)
    # Required on confirm only (draft save may omit); delivery_note uses DO no/date here.
    assert_vendor_bill_header(receipt)
    _persist_normalized_receipt_dates(receipt_id, receipt, actor=actor)

    # Duplicate vendor-bill guard (double-click / retry safety) — after truncation.
    dup = db_v2.find_duplicate_vendor_bill(
        str(receipt.get("vendor_acctno") or ""), vendor_billno
    )
    if dup and str(dup.get("receipt_id") or "") != str(receipt_id):
        raise HqReceiveError(
            "duplicate_vendor_bill",
            f"บิลเจ้าหนี้ {vendor_billno} รับเข้าแล้วที่ใบ {dup.get('short_id') or dup.get('receipt_id')}",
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
        # Re-apply truncation after claim reload so PARTS9 / mark_confirmed share one value.
        receipt = {
            **receipt,
            "vendor_billno": vendor_billno,
            "doc_no": clean_vendor_billno(receipt.get("doc_no")) or vendor_billno,
        }
        receipt = _normalize_receipt_keyed_dates(receipt)
        result = post_vendor_receive(receipt, operator=actor)
        warnings.extend(result.get("warnings") or [])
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
                    "kind": "shortfall",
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
                credit_note_row = db.find_active_credit_note_for_source(
                    str(pimas_billno), kind="shortfall"
                )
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


# ---------------------------------------------------------------------------
# Amend a confirmed receipt (same PARTS9 bill, difference only)
# ---------------------------------------------------------------------------

_DIFF_HEADER = (
    ("vendor_acctno", "รหัสเจ้าหนี้"),
    ("vendor_name", "ชื่อเจ้าหนี้"),
    ("vendor_billno", "เลขบิลเจ้าหนี้"),
    ("vendor_bill_date", "วันที่บิล"),
    ("receive_date", "วันที่รับ"),
    ("pay_method", "วิธีชำระ"),
    ("doc_type", "ประเภทเอกสาร"),
    ("vat_mode", "รูปแบบ VAT"),
    ("header_discount_type", "ชนิดส่วนลดท้ายบิล"),
    ("header_discount_value", "ส่วนลดท้ายบิล"),
    ("bill_net", "ยอดสุทธิตามบิล"),
    ("subtotal", "ยอดสินค้า"),
    ("discount", "ส่วนลดรวม"),
    ("vat", "VAT"),
    ("net", "ยอดสุทธิ"),
    ("notes", "หมายเหตุ"),
)
_DIFF_LINE = (
    ("bcode", "รหัสสินค้า"),
    ("bill_qty", "จำนวนบิล"),
    ("received_qty", "จำนวนรับ"),
    ("free_qty", "จำนวนแถม"),
    ("ui", "หน่วย"),
    ("line_total", "ยอดรวมรายการ"),
    ("line_discount_value", "ส่วนลดรายการ"),
    ("line_discount_type", "ชนิดส่วนลดรายการ"),
    ("unit_cost_4dp", "ทุน/หน่วย"),
    ("status", "สถานะ"),
)


def _cmp(value: Any) -> Any:
    if value is None or value == "":
        return ""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return round(float(value), 4)
    return str(value).strip()


def _line_snapshot(ln: dict[str, Any]) -> dict[str, Any]:
    total = ln.get("entry_total_inc_vat")
    if total is None:
        total = ln.get("entry_total_ex_vat")
    if total is None:
        total = ln.get("amount")
    disc = ln.get("line_discount_text") or ln.get("line_discount_value", ln.get("discount"))
    disc = 0 if disc in (None, "") else disc
    return {
        "line_no": ln.get("line_no"),
        "bcode": str(ln.get("bcode") or "").strip(),
        "descr": ln.get("descr") or "",
        "bill_qty": ln.get("bill_qty", ln.get("qty")),
        "received_qty": ln.get("received_qty"),
        "free_qty": ln.get("free_qty") or 0,
        "ui": ln.get("ui") or "",
        "line_total": total,
        "line_discount_type": (ln.get("line_discount_type") or "") if (isinstance(disc, str) and disc) or (not isinstance(disc, str) and float(disc or 0)) else "",
        "line_discount_value": disc,
        "unit_cost_4dp": ln.get("unit_cost_4dp", ln.get("cost")),
        "status": ln.get("status") or "ok",
        "po_docno": ln.get("po_docno") or "",
    }


def _receipt_snapshot(receipt: dict[str, Any]) -> dict[str, Any]:
    head = {k: receipt.get(k) for k, _ in _DIFF_HEADER}
    return {"header": head, "lines": [_line_snapshot(ln) for ln in receipt.get("lines") or []]}


def amendment_changes(old: dict[str, Any], new: dict[str, Any]) -> list[dict[str, Any]]:
    """Human-readable list of what an edit changed (header fields and lines by line_no)."""
    changes: list[dict[str, Any]] = []
    for key, label in _DIFF_HEADER:
        if _cmp(old.get(key)) != _cmp(new.get(key)):
            changes.append({"scope": "header", "field": key, "label": label,
                            "old": old.get(key), "new": new.get(key)})
    old_by = {int(ln["line_no"]): _line_snapshot(ln) for ln in old.get("lines") or [] if ln.get("line_no")}
    seen: set[int] = set()
    for ln in new.get("lines") or []:
        snap = _line_snapshot(ln)
        no = int(ln["line_no"]) if ln.get("line_no") else None
        if no is None or no not in old_by:
            changes.append({"scope": "line", "action": "added", "bcode": snap["bcode"],
                            "label": "เพิ่มรายการ", "new": snap})
            continue
        seen.add(no)
        before = old_by[no]
        for key, label in _DIFF_LINE:
            if _cmp(before.get(key)) != _cmp(snap.get(key)):
                changes.append({"scope": "line", "action": "changed", "line_no": no,
                                "bcode": snap["bcode"], "field": key, "label": label,
                                "old": before.get(key), "new": snap.get(key)})
    for no, snap in old_by.items():
        if no not in seen:
            changes.append({"scope": "line", "action": "removed", "line_no": no,
                            "bcode": snap["bcode"], "label": "ลบรายการ", "old": snap})
    return changes


def _storable(line: dict[str, Any]) -> float:
    if str(line.get("status") or "ok").lower() == "hold":
        return 0.0
    return max(0.0, line_stock_qty(line) - float(line.get("quarantine_qty") or 0))


def _assert_amend_links(receipt_id: str, old: dict[str, Any], new_lines: list[dict[str, Any]]) -> None:
    """Things outside PARTS9 that an edit must not silently invalidate."""
    from src.hq_receive import db_v2

    billno = str(old.get("pimas_billno") or "").strip()
    cn = db.find_active_credit_note_for_source(billno) if billno else None
    if cn:
        raise HqReceiveError(
            "amend_credit_note",
            f"บิลนี้มีใบลดหนี้ {cn.get('cn_billno')} — แก้ไขบิลไม่ได้ (ใบลดหนี้อ้างอิงยอดบิลเดิม) "
            'ถ้าต้องการแก้เฉพาะเลขที่บิลหรือวันที่บิล ใช้ปุ่ม "แก้ไขข้อมูลเอกสาร" ในรายละเอียดบิล',
        )
    if db_v2.list_tax_allocations(receipt_id=receipt_id):
        raise HqReceiveError(
            "amend_tax_matched",
            "บิลนี้จับคู่กับใบกำกับภาษีแล้ว — แก้ไขไม่ได้ (จะทำให้ยอดใบกำกับไม่ตรง)",
        )
    stored: dict[int, float] = {}
    stored_bcode: dict[int, str] = {}
    for log in db_v2.list_putaway(receipt_id=receipt_id):
        no = int(log.get("line_no") or 0)
        stored[no] = stored.get(no, 0.0) + float(log.get("qty_stored") or 0)
        stored_bcode.setdefault(no, str(log.get("bcode") or "").strip())
    by_no = {int(ln["line_no"]): ln for ln in new_lines if ln.get("line_no")}
    blocked: list[dict[str, Any]] = []
    for no, done in sorted(stored.items()):
        if done <= 0:
            continue
        ln = by_no.get(no)
        swapped = ln is not None and stored_bcode.get(no) and (
            str(ln.get("bcode") or "").strip() != stored_bcode[no]
        )
        if ln is None or swapped or done > _storable(ln) + 1e-9:
            blocked.append({"line_no": no, "bcode": stored_bcode.get(no) or "", "stored_qty": done})
    if blocked:
        names = ", ".join(
            f"รายการที่ {b['line_no']} ({b['bcode']}) {b['stored_qty']:,.2f}" for b in blocked
        )
        raise HqReceiveError(
            "amend_putaway",
            f"จัดเก็บเข้าที่แล้ว: {names} — ลบรายการหรือลดจำนวนรับต่ำกว่าที่จัดเก็บแล้วไม่ได้ "
            "(ยกเลิกการจัดเก็บรายการนั้นก่อน)",
            extra={"putaway_lines": blocked},
        )


def _sticker_totals(lines: list[dict[str, Any]]) -> dict[str, float]:
    out: dict[str, float] = {}
    for ln in lines:
        bcode = str(ln.get("bcode") or "").strip()
        if bcode and str(ln.get("status") or "ok").lower() != "hold":
            out[bcode] = out.get(bcode, 0.0) + line_sticker_qty(ln)
    return out


def unlock_receipt(receipt_id: str, *, actor: str, reason: str = "") -> dict[str, Any]:
    """Admin/exec soft-unlock: confirmed → editing (PARTS9 unchanged until amend save)."""
    from src.hq_receive import db_v2

    existing = db.get_receipt(receipt_id)
    if db.is_claim_receive_receipt(existing):
        raise HqReceiveError(
            "claim_receive_locked",
            "บิลรับของเคลมใช้สำหรับพิมพ์บาร์โค้ดและจัดเก็บเท่านั้น — ปลดล็อกแก้ไขไม่ได้",
        )
    receipt = db_v2.unlock_receipt(receipt_id, actor=actor, reason=reason)
    return {"receipt": receipt, "unlocked": True}


def lock_receipt(receipt_id: str, *, actor: str) -> dict[str, Any]:
    """Abandon soft unlock: editing → confirmed without PARTS9 writes."""
    from src.hq_receive import db_v2

    receipt = db_v2.lock_receipt(receipt_id, actor=actor)
    return {"receipt": receipt, "locked": True}


def search_legacy_bills_payload(
    *,
    q: str = "",
    acctno: str = "",
    kind: str | None = None,
    page: int = 1,
    page_size: int = 30,
    limit: int | None = None,
) -> dict[str, Any]:
    from src.hq_receive.legacy_adopt import search_legacy_pimas

    return search_legacy_pimas(
        q=q,
        acctno=acctno,
        kind=kind,
        page=page,
        page_size=page_size,
        limit=limit,
    )


def adopt_legacy_bill(
    pimas_billno: str, *, actor: str, vendor_acctno: str = ""
) -> dict[str, Any]:
    """Import one PARTS9 purchase, claim, or return bill into overlay (selected only)."""
    from src.hq_receive.legacy_adopt import adopt_legacy_pimas

    return adopt_legacy_pimas(
        pimas_billno, actor=actor, vendor_acctno=vendor_acctno
    )


def amend_receipt(
    receipt_id: str, payload: dict[str, Any], *, actor: str, allow_paid: bool = False
) -> dict[str, Any]:
    """Edit an unlocked (editing) receipt: same PARTS9 bill, money/stock/PO as a difference.

    Requires soft-unlock first (confirmed → editing). Creditor (ACCTNO) may change to any
    active APMAS on unpaid bills; lines may be removed / swapped / re-quantified and PO
    ค้างรับ follows. See ``writers/receive_amend.py``.

    ``allow_paid``: the caller may edit a paid bill (admin/exec), as long as no money moves.
    A stamp-only paid bill may also change pay method; the writer clears the false stamp.
    """
    from src.hq_receive import db_v2

    rid = str(receipt_id or "").strip()
    old = db.get_receipt(rid)
    status = str(old.get("status") or "")
    if status == "canceled":
        raise HqReceiveError("already_canceled", "บิลนี้ถูกยกเลิกแล้ว แก้ไขไม่ได้")
    if status != "editing":
        from src.hq_receive.db_v2 import amend_refused_message

        raise HqReceiveError(
            "not_amendable",
            amend_refused_message(status, has_confirmed_at=bool(old.get("confirmed_at"))),
        )
    reason = str(payload.get("reason") or "").strip() or str(old.get("unlock_reason") or "").strip()
    if not reason:
        raise HqReceiveError("missing_reason", "ระบุเหตุผลการแก้ไขบิล")
    old_acct = str(old.get("vendor_acctno") or "").strip()
    given = str(payload.get("vendor_acctno") or "").strip() or old_acct
    if not given:
        raise HqReceiveError("vendor_not_found", "กรุณาเลือกเจ้าหนี้")
    vendor_changed = given != old_acct
    if vendor_changed:
        apmas = resolve_apmas_vendor(given)
        vendor_name = apmas["name"]
        given = apmas["acctno"]
    else:
        vendor_name = (
            str(payload.get("vendor_name") or "").strip()
            or str(old.get("vendor_name") or "").strip()
            or given
        )

    head = _header_body(
        {**payload, "vendor_acctno": given, "vendor_name": vendor_name,
         "receiver": old.get("receiver"), "extraction_id": old.get("extraction_id"),
         "notes": payload.get("notes") if payload.get("notes") is not None else old.get("notes")},
        actor=actor,
    )
    lines = _normalize_lines(payload.get("lines"), head["vat_mode"])
    if not lines:
        raise HqReceiveError("empty_lines", "ยังไม่มีรายการสินค้า")
    old_nos = {int(ln["line_no"]) for ln in old.get("lines") or [] if ln.get("line_no")}
    claimed_nos: set[int] = set()
    for ln in lines:  # only trust line_no values that belong to this bill, once each
        try:
            no = int(ln.get("line_no") or 0)
        except (TypeError, ValueError):
            no = 0
        if no in old_nos and no not in claimed_nos:
            claimed_nos.add(no)
            ln["line_no"] = no
        else:
            ln["line_no"] = None
    totals = _totals(lines, {**payload, **head})
    stored_keys = set(db_v2._AMEND_RECEIPT_KEYS) | {"header_discounts"}
    new_body = {**head, "po_docnos": _po_docnos(payload, lines), **totals}
    new_receipt = {
        **old,
        **{k: v for k, v in new_body.items() if k in stored_keys},
        "lines": lines,
    }
    assert_vendor_bill_header(new_receipt)

    plan_amend(old, new_receipt)  # raises on any unsupported / inconsistent edit
    _assert_amend_links(rid, old, lines)
    changes = amendment_changes(old, new_receipt)
    if not changes:
        raise HqReceiveError("no_changes", "ไม่มีการเปลี่ยนแปลงจากบิลเดิม")
    known_jm0: list[str] = []
    if becomes_vat_bill(old, new_receipt):
        from src.hq_receive.doctax import assert_purchase_vat_unclaimed

        known_jm0 = assert_purchase_vat_unclaimed(old)

    new_vendor_billno = clean_vendor_billno(new_receipt.get("vendor_billno"))
    old_vendor_billno = clean_vendor_billno(old.get("vendor_billno"))
    # Overlay unique (vendor_acctno, vendor_billno) — check when either side moves.
    if new_vendor_billno and (vendor_changed or new_vendor_billno != old_vendor_billno):
        dup = db_v2.find_duplicate_vendor_bill(given, new_vendor_billno)
        if dup and str(dup.get("receipt_id") or "") != rid:
            raise HqReceiveError(
                "duplicate_vendor_bill",
                f"บิลเจ้าหนี้ {new_vendor_billno} รับเข้าแล้วที่ใบ "
                f"{dup.get('short_id') or dup.get('receipt_id')} "
                f"({given}) — ไม่บันทึกซ้ำ",
            )

    settings = get_hq_receive_settings()
    claimed = False
    if settings.write_enabled:
        db_v2.assert_amendment_log_ready()
        db_v2.claim_amend(rid, actor=actor)
        claimed = True
    try:
        result = amend_vendor_receive(
            old, new_receipt, operator=actor, known_jm0=known_jm0, allow_paid=allow_paid
        )
    except Exception:
        if claimed:
            db_v2.release_amend_claim(rid, actor=actor)
        raise
    dry_run = bool(result.get("dry_run"))
    if dry_run:
        return {
            "receipt": old,
            "write": {k: v for k, v in result.items() if k not in {"old_lines", "lines"}},
            "write_enabled": False,
            "dry_run": True,
            "changes": changes,
            "warnings": ["Dry-run: ยังไม่เขียน PARTS9 และยังไม่บันทึกการแก้ไข"],
        }

    old_stickers = _sticker_totals(old.get("lines") or [])
    new_stickers = _sticker_totals(lines)
    sticker_changes = [
        {"bcode": b, "old_qty": old_stickers.get(b, 0.0), "new_qty": new_stickers.get(b, 0.0)}
        for b in sorted(set(old_stickers) | set(new_stickers))
        if abs(new_stickers.get(b, 0.0) - old_stickers.get(b, 0.0)) > 1e-9
    ]
    new_pimas = str(result.get("pimas_billno") or old.get("pimas_billno") or "").strip()
    old_pimas = str(result.get("old_pimas_billno") or old.get("pimas_billno") or "").strip()
    identity_changed = bool(old_pimas) and bool(new_pimas) and old_pimas != new_pimas
    renamed = bool(result.get("vendor_billno_renamed")) and identity_changed
    healed = bool(result.get("pimas_billno_healed")) and identity_changed
    audit = {
        "pimas_billno": new_pimas,
        "reason": reason,
        "changes": changes,
        "before": _receipt_snapshot(old),
        "after": _receipt_snapshot(new_receipt),
        "parts9": {
            "old_aftertax": result.get("old_aftertax"),
            "aftertax": result.get("aftertax"),
            "beforetax": result.get("beforetax"),
            "tax": result.get("tax"),
            "stock_changes": result.get("stock_changes"),
            "cost_changes": result.get("cost_changes"),
            "po_changes": result.get("po_changes"),
            "vendor_changes": result.get("vendor_changes"),
            "sticker_changes": sticker_changes,
            "warnings": result.get("warnings"),
            "old_pimas_billno": old_pimas if identity_changed else None,
            "pimas_billno": new_pimas,
            "vendor_billno_renamed": renamed,
            "pimas_billno_healed": healed,
            "paid_bill": result.get("paid_bill"),
            "payment_stamp_cleared": result.get("payment_stamp_cleared"),
            "tax_snapshot_before": result.get("tax_snapshot_before"),
        },
        "sticker_increase": any(c["new_qty"] > c["old_qty"] for c in sticker_changes),
    }
    persist_body = {
        **new_body,
        "header_discounts": head.get("header_discounts"),
        "doc_no": new_vendor_billno or new_body.get("doc_no"),
    }
    if new_pimas:
        persist_body["pimas_billno"] = new_pimas
    saved = _save_amendment_with_retry(
        rid, body=persist_body,
        lines=lines, audit=audit, actor=actor, billno=new_pimas,
    )
    # Retarget claim/CN source refs when PARTS9 BILLNO changed or overlay BN* was healed.
    if identity_changed:
        _retarget_child_docs(old_pimas, new_pimas)
    _rekey_vat_evidence(old, new_receipt, new_pimas, old_pimas if renamed else None)
    warnings = list(result.get("warnings") or [])
    # Costs left alone (newer purchase / other bill) already carry the writer's own warning.
    for c in result.get("cost_applied", result.get("cost_changes")) or []:
        warnings.append(
            f"ทุน {c.get('bcode')} เปลี่ยน {float(c.get('old_cost') or 0):,.4f} → {float(c.get('new_cost') or 0):,.4f}"
            " — ตรวจผลกระทบกับต้นทุนขายที่ตัดไปแล้ว"
        )
    for c in result.get("po_changes") or []:
        warnings.append(
            f"PO {c.get('po_docno') or ''} {c.get('bcode')}: ตัดค้างรับ "
            f"{float(c.get('old_qty') or 0):,.2f} → {float(c.get('new_qty') or 0):,.2f}"
        )
    for c in result.get("vendor_changes") or []:
        waiting = int(c.get("waiting_rows") or 0)
        warnings.append(
            f"เจ้าหนี้ในแฟ้มสินค้า {c.get('bcode')} เป็น {c.get('new_vendor')}"
            + (f" (รวมรายการรอสั่งซื้อ {waiting} แถว)" if waiting else "")
        )
    if audit["sticker_increase"]:
        warnings.append("จำนวนรับเพิ่มขึ้น — พิมพ์บาร์โค้ดเพิ่มสำหรับส่วนที่เพิ่ม")
    dropped = [c for c in sticker_changes if c["new_qty"] < c["old_qty"]]
    if dropped:
        warnings.append(
            "นำบาร์โค้ดที่พิมพ์เกินออก: "
            + ", ".join(f"{c['bcode']} {c['old_qty'] - c['new_qty']:,.0f}" for c in dropped)
        )
    sticker_lines = [
        {"bcode": ln.get("bcode"), "qty": line_sticker_qty(ln), "descr": ln.get("descr") or ""}
        for ln in (saved.get("lines") or lines)
        if str(ln.get("status") or "ok").lower() != "hold" and line_sticker_qty(ln) > 0
    ]
    return {
        "receipt": saved,
        "write": {k: v for k, v in result.items() if k not in {"old_lines", "lines"}},
        "write_enabled": True,
        "dry_run": False,
        "changes": changes,
        "sticker_lines": sticker_lines,
        "sticker_changes": sticker_changes,
        "warnings": warnings,
    }


def _retarget_child_docs(old_pimas: str, new_pimas: str) -> None:
    try:
        db.retarget_source_pimas_billno(old_pimas, new_pimas)
    except Exception:
        logger.warning(
            "retarget source_pimas_billno after amend failed %s → %s",
            old_pimas,
            new_pimas,
            exc_info=True,
        )


def _rekey_vat_evidence(
    old: dict[str, Any], new: dict[str, Any], new_pimas: str, old_pimas: str | None
) -> None:
    """Best-effort: keep VAT invoice/receipt files when date, pay method, or bill no changes."""
    try:
        from src.hq_receive.vat_evidence import rekey_vat_evidence_after_amend

        rekey_vat_evidence_after_amend(
            old_receipt=old,
            new_receipt=new,
            pimas_billno=new_pimas,
            old_pimas_billno=old_pimas,
        )
    except Exception:
        logger.warning("vat evidence rekey after amend failed for %s", new_pimas, exc_info=True)


def change_vendor_billno(
    receipt_id: str,
    vendor_billno: str,
    *,
    actor: str,
    reason: str = "",
    vendor_bill_date: str | None = None,
) -> dict[str, Any]:
    """Correct vendor bill number and/or vendor bill date (no unlock, any user).

    The KBN is the bill's identity and never changes. Credit notes and claims follow
    the new number. Billed and paid bills may be corrected without canceling the
    pay note or voucher. Receive date, money, VAT, stock and cost stay. Tax-matched
    delivery notes and closed periods are still refused.
    """
    from src.hq_receive import db_v2

    rid = str(receipt_id or "").strip()
    old = db.get_receipt(rid)
    status = str(old.get("status") or "")
    if status not in {"confirmed", "editing"} or db.is_claim_receive_receipt(old):
        raise HqReceiveError("not_amendable", "แก้ข้อมูลเอกสารได้เฉพาะบิลซื้อที่รับเข้าแล้ว")
    new_no = clean_vendor_billno(vendor_billno)
    if not new_no:
        raise HqReceiveError("missing_vendor_billno", "กรอกเลขที่บิลเจ้าหนี้")
    old_no = clean_vendor_billno(old.get("vendor_billno"))
    old_date = str(old.get("vendor_bill_date") or "").strip()[:10]
    raw_date = str(vendor_bill_date or "").strip()
    if raw_date:
        new_date = normalize_keyed_ce_date(
            raw_date, error_code="bad_vendor_bill_date", error_label="วันที่บิล"
        ) or ""
        if not new_date:
            raise HqReceiveError("missing_vendor_bill_date", "กรุณากรอกวันที่บิล")
    else:
        new_date = old_date
        if not new_date:
            raise HqReceiveError("missing_vendor_bill_date", "กรุณากรอกวันที่บิล")
    old_pimas = str(old.get("pimas_billno") or "").strip()
    number_changed = new_no != old_no or new_no != old_pimas
    date_changed = new_date != old_date
    if not number_changed and not date_changed:
        raise HqReceiveError("no_changes", "เลขที่บิลและวันที่บิลเหมือนเดิม")
    if db_v2.list_tax_allocations(receipt_id=rid):
        raise HqReceiveError(
            "amend_tax_matched", "บิลนี้จับคู่กับใบกำกับภาษีแล้ว — แก้ข้อมูลเอกสารไม่ได้"
        )
    acct = str(old.get("vendor_acctno") or "").strip()
    if number_changed:
        dup = db_v2.find_duplicate_vendor_bill(acct, new_no)
        if dup and str(dup.get("receipt_id") or "") != rid:
            raise HqReceiveError(
                "duplicate_vendor_bill",
                f"บิลเจ้าหนี้ {new_no} รับเข้าแล้วที่ใบ "
                f"{dup.get('short_id') or dup.get('receipt_id')} ({acct}) — ไม่บันทึกซ้ำ",
            )

    new_pimas = new_no if number_changed else old_pimas
    new = {
        **old,
        "vendor_billno": new_no,
        "doc_no": new_no,
        "pimas_billno": new_pimas,
        "vendor_bill_date": new_date,
    }
    old_doc_date = str(old.get("doc_date") or "").strip()[:10]
    if date_changed and (not old_doc_date or old_doc_date == old_date):
        new["doc_date"] = new_date
    changes = amendment_changes(old, new)
    claimed = False
    if get_hq_receive_settings().write_enabled:
        db_v2.assert_amendment_log_ready()
        db_v2.claim_amend(rid, actor=actor, from_status=status)
        claimed = True
    try:
        result = rename_vendor_receive(old, new_no, vendor_bill_date=new_date)
    except Exception:
        if claimed:
            db_v2.release_amend_claim(rid, actor=actor, to_status=status)
        raise
    if result.get("dry_run"):
        return {
            "receipt": old,
            "dry_run": True,
            "changes": changes,
            "warnings": ["Dry-run: ยังไม่เขียน PARTS9 และยังไม่บันทึกการแก้ไข"],
        }

    body = {
        "vendor_billno": new_no,
        "doc_no": new_no,
        "pimas_billno": new_pimas,
        "vendor_bill_date": new_date,
    }
    if new.get("doc_date") and str(new.get("doc_date") or "")[:10] != old_doc_date:
        body["doc_date"] = new["doc_date"]
    saved = _save_amendment_with_retry(
        rid,
        body=body,
        lines=None,
        audit={
            "pimas_billno": new_pimas,
            "reason": str(reason or "").strip()[:200] or "แก้ไขข้อมูลเอกสาร",
            "changes": changes,
            "before": _receipt_snapshot(old),
            "after": _receipt_snapshot(new),
            "parts9": {
                "old_pimas_billno": old_pimas,
                "pimas_billno": new_pimas,
                "vendor_billno_renamed": number_changed,
                "vendor_bill_date": new_date,
                "receive_date": old.get("receive_date"),
            },
        },
        actor=actor,
        billno=new_pimas,
    )
    if number_changed:
        _retarget_child_docs(old_pimas, new_pimas)
    _rekey_vat_evidence(old, new, new_pimas, old_pimas)
    warnings: list[str] = []
    if number_changed:
        left = db.find_active_credit_note_for_source(old_pimas)
        if left and str(left.get("receipt_id") or "") == rid:
            warnings.append(
                f"ใบลดหนี้ {left.get('cn_billno')} ยังอ้างอิงเลขเดิม {old_pimas} ในระบบใหม่ — กรุณาแจ้งทีมไอที"
            )
    return {"receipt": saved, "dry_run": False, "changes": changes, "warnings": warnings}


def _save_amendment_with_retry(
    receipt_id: str,
    *,
    body: dict[str, Any],
    lines: list[dict[str, Any]] | None,
    audit: dict[str, Any],
    actor: str,
    billno: str,
) -> dict[str, Any]:
    """Persist the amendment in Supabase after PARTS9 committed (retry; never release the claim).

    One logical edit keeps one ``amendment_id`` across retries so partial failures after
    the audit insert do not create duplicate ประวัติการแก้ไข rows.
    """
    import uuid

    from src.hq_receive import db_v2

    stable_audit = {
        **audit,
        "amendment_id": str(audit.get("amendment_id") or uuid.uuid4()),
        "amended_at": audit.get("amended_at") or db_v2._now(),
    }
    delays = _MARK_CONFIRMED_RETRY_DELAYS
    last_exc: Exception | None = None
    for attempt in range(len(delays) + 1):
        try:
            return db_v2.amend_receipt(
                receipt_id, body=body, lines=lines, audit=stable_audit, actor=actor
            )
        except Exception as exc:
            last_exc = exc
            if attempt < len(delays):
                time.sleep(delays[attempt])
    logger.critical(
        "PARTS9 amended %s but Supabase amend_receipt failed for receipt %s",
        billno, receipt_id, exc_info=last_exc,
    )
    raise HqReceiveError(
        "amend_saved_supabase_failed",
        f"แก้ไขบิล {billno} ในระบบเก่าสำเร็จแล้ว แต่บันทึกประวัติ/ข้อมูลลงระบบใหม่ไม่สำเร็จ — "
        "ห้ามกดแก้ไขซ้ำ กรุณาแจ้งทีมไอทีเพื่อซิงค์บิล",
    ) from last_exc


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
                vendor_billno=clean_vendor_billno(receipt.get("vendor_billno")),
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


def credit_notes_payload(
    *, status: str = "", kind: str = "", limit: int = 80
) -> dict[str, Any]:
    return {
        "credit_notes": db.list_credit_notes(status=status, kind=kind, limit=limit)
    }


def claims_payload(*, status: str = "open", limit: int = 80) -> dict[str, Any]:
    return {"claims": db.list_claims(status=status, limit=limit)}


def _source_receipt_for_cn(cn: dict[str, Any]) -> dict[str, Any] | None:
    """Best-effort read of the BN receipt linked to a credit note (never writes)."""
    rid = str(cn.get("receipt_id") or "").strip()
    if not rid:
        return None
    try:
        return db.get_receipt(rid)
    except HqReceiveError:
        return None
    except Exception:
        return None


def _source_receipt_summary(source: dict[str, Any] | None) -> dict[str, Any] | None:
    if not source:
        return None
    return {
        "receipt_id": source.get("receipt_id"),
        "short_id": source.get("short_id"),
        "pimas_billno": source.get("pimas_billno") or source.get("kcw_billno"),
        "vendor_billno": source.get("vendor_billno"),
        "vendor_bill_date": source.get("vendor_bill_date"),
        "receive_date": source.get("receive_date"),
        "vendor_acctno": source.get("vendor_acctno"),
        "vendor_name": source.get("vendor_name"),
        "subtotal": source.get("subtotal"),
        "vat": source.get("vat"),
        "tax": source.get("tax"),
        "beforetax": source.get("beforetax"),
        "net": source.get("net"),
    }


def credit_note_detail_payload(credit_note_id: str) -> dict[str, Any]:
    """Lazy-load CN detail for รอจัดการ (read-only; no PARTS9 / stock / AP writes)."""
    from src.hq_receive.sheets.credit_note import (
        document_title,
        is_internal_document,
        reason_text,
    )

    cn = db.get_credit_note(credit_note_id)
    source = _source_receipt_for_cn(cn)
    return {
        "credit_note": cn,
        "source_receipt": _source_receipt_summary(source),
        "document_title": document_title(cn),
        "internal_document": is_internal_document(cn),
        "reason": reason_text(cn),
        "print_path": f"/hq-receive/print/credit-note/{cn.get('credit_note_id')}",
    }


def print_credit_note_html(credit_note_id: str, *, autoprint: bool = True) -> str:
    """Render KCCN/7KCCN print HTML. Read-only — does not create bills or change status."""
    from src.hq_receive.sheets.credit_note import (
        document_issuer_name,
        is_system_document_actor,
        render_credit_note_sheet,
    )
    from src.hq_receive.writers.credit_note_pimas import fetch_pimas_sale

    cn = dict(db.get_credit_note(credit_note_id))
    if str(cn.get("status") or "") == "canceled":
        raise HqReceiveError("cn_canceled", "ใบลดหนี้นี้ยกเลิกแล้ว พิมพ์ไม่ได้")
    # Overlay may keep support-backfill in created_by for audit; print prefers
    # the real PARTS9 operator (PIMAS.SALE) and blanks when still unknown.
    if is_system_document_actor(str(cn.get("created_by") or "")) and not document_issuer_name(
        cn
    ):
        sale = fetch_pimas_sale(str(cn.get("cn_billno") or ""))
        if sale and not is_system_document_actor(sale):
            cn["sale"] = sale
    return render_credit_note_sheet(
        cn, source_receipt=_source_receipt_for_cn(cn), autoprint=autoprint
    )


def _build_claim_credit_lines(
    receipt: dict[str, Any],
    claim: dict[str, Any],
    selections: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[int, float]]:
    """Price unsettled claim qty from the purchase receipt. Empty selection = all open."""
    by_claim: dict[int, dict[str, Any]] = {}
    for ln in claim.get("lines") or []:
        try:
            no = int(ln.get("line_no") or 0)
        except (TypeError, ValueError):
            no = 0
        if no > 0:
            by_claim[no] = ln
    by_receipt: dict[int, dict[str, Any]] = {}
    for ln in receipt.get("lines") or []:
        try:
            no = int(ln.get("line_no") or 0)
        except (TypeError, ValueError):
            no = 0
        if no > 0:
            by_receipt[no] = ln

    wanted: list[tuple[int, float]] = []
    if selections:
        seen: set[int] = set()
        for raw in selections:
            try:
                line_no = int(raw.get("line_no") or 0)
            except (TypeError, ValueError):
                line_no = 0
            try:
                qty = float(raw.get("qty") or 0)
            except (TypeError, ValueError):
                qty = 0.0
            if line_no <= 0 or line_no in seen or qty <= qty_tolerance():
                continue
            wanted.append((line_no, qty))
            seen.add(line_no)
    else:
        for line_no, src in by_claim.items():
            open_qty = db.claim_line_open_qty(src)
            if open_qty > qty_tolerance():
                wanted.append((line_no, open_qty))

    out: list[dict[str, Any]] = []
    line_qtys: dict[int, float] = {}
    for line_no, qty in wanted:
        src = by_claim.get(line_no)
        if not src:
            raise HqReceiveError("claim_line", f"ไม่พบรายการเคลมที่ {line_no}")
        open_qty = db.claim_line_open_qty(src)
        if qty > open_qty + qty_tolerance():
            raise HqReceiveError(
                "claim_over",
                f"รหัส {src.get('bcode')} เปลี่ยนเป็นคืนสินค้าได้เหลือ {open_qty:g} (ขอ {qty:g})",
            )
        qty = round(min(qty, open_qty), 4)
        purchase = by_receipt.get(line_no) or {}
        cost = float(
            purchase.get("unit_cost_4dp")
            if purchase.get("unit_cost_4dp") is not None
            else (
                purchase.get("cost")
                if purchase.get("cost") is not None
                else (src.get("unit_cost") or 0)
            )
        )
        if cost <= 0:
            raise HqReceiveError(
                "claim_cost",
                f"รหัส {src.get('bcode')} ไม่มีทุนจากบิลซื้อ — ออกใบลดหนี้ไม่ได้",
            )
        bill = line_bill_qty(purchase) if purchase else 0.0
        disc = float(purchase.get("discount") or 0) if purchase else 0.0
        cn_disc = round(disc * (qty / bill), 2) if bill > 0 and disc else 0.0
        if purchase.get("unit_cost_4dp") is not None:
            cn_disc = 0.0
        mtp = line_mtp(purchase or src)
        amount = round(max(0.0, qty * cost * mtp - cn_disc), 2)
        if amount <= 0:
            raise HqReceiveError(
                "claim_cost",
                f"รหัส {src.get('bcode')} ยอดคืนต้องมากกว่า 0",
            )
        out.append(
            {
                "line_no": line_no,
                "bcode": str(src.get("bcode") or purchase.get("bcode") or "").strip(),
                "descr": src.get("descr") or purchase.get("descr"),
                "ui": src.get("ui") or purchase.get("ui"),
                "mtp": src.get("mtp") if src.get("mtp") is not None else purchase.get("mtp"),
                "qty": qty,
                "cost": cost,
                "unit_cost_4dp": cost,
                "price": round(cost * mtp, 4),
                "discount": cn_disc,
                "amount": amount,
            }
        )
        line_qtys[line_no] = qty
    if not out:
        raise HqReceiveError("claim_credit_empty", "ไม่มีจำนวนเคลมค้างที่จะเปลี่ยนเป็นคืนสินค้า")
    return out, line_qtys


def credit_claim_goods(
    claim_id: str, body: dict[str, Any], *, actor: str
) -> dict[str, Any]:
    """Close unsettled claim qty with a credit note. Does not cut stock again.

    Use when the vendor issued ใบลดหนี้ instead of sending replacement goods.
    The existing KCWN stock-out stays; a new KCCN/7KCCN credits AP.
    """
    claim = db.get_claim(claim_id)
    status = str(claim.get("status") or "")
    if status in {"canceled", "closed"}:
        raise HqReceiveError("claim_closed", "รายการเคลมนี้ปิดหรือยกเลิกแล้ว")
    rid = str(claim.get("receipt_id") or "").strip()
    if not rid:
        raise HqReceiveError("missing_receipt", "เคลมนี้ยังไม่ผูกบิลซื้อ")
    receipt = db.get_receipt(rid)
    if str(receipt.get("status") or "") != "confirmed":
        raise HqReceiveError("not_confirmed", "ออกใบลดหนี้ได้เมื่อบิลซื้อยืนยันรับเข้าแล้ว")
    reason = str(body.get("reason") or claim.get("reason") or "").strip()
    if not reason:
        raise HqReceiveError("return_reason", "กรอกเหตุผลการคืนสินค้า")
    lines, line_qtys = _build_claim_credit_lines(
        receipt, claim, list(body.get("lines") or [])
    )
    wn = str(claim.get("wn_billno") or "").strip()
    result = post_claim_credit_note(
        receipt,
        lines=lines,
        reason=reason,
        wn_billno=wn,
        operator=actor,
    )
    credit_note_row = None
    warnings: list[str] = list((result.get("credit_note") or {}).get("tax_warnings") or [])
    cn_meta = result.get("credit_note") or {}
    cn_billno = result.get("cn_billno") or cn_meta.get("cn_billno")
    claim_row = claim
    if cn_meta and cn_billno and not result.get("dry_run"):
        credit_note_row = db.save_credit_note(
            {
                "receipt_id": rid,
                "source_pimas_billno": str(
                    result.get("source_pimas_billno")
                    or receipt.get("pimas_billno")
                    or claim.get("source_pimas_billno")
                    or ""
                ),
                "cn_billno": str(cn_billno),
                "vendor_acctno": receipt.get("vendor_acctno") or claim.get("vendor_acctno"),
                "vendor_name": receipt.get("vendor_name") or claim.get("vendor_name"),
                "is_vat": bool(cn_meta.get("is_vat")),
                "status": cn_meta.get("status")
                or ("awaiting_vendor_doc" if cn_meta.get("is_vat") else "completed"),
                "beforetax": cn_meta.get("beforetax"),
                "tax": cn_meta.get("tax"),
                "aftertax": cn_meta.get("aftertax"),
                "lines": cn_meta.get("lines") or lines,
                "kind": "return",
                "reason": reason,
                "created_by": actor,
            }
        )
        try:
            claim_row = db.apply_claim_credit(
                claim_id,
                line_qtys=line_qtys,
                cn_billno=str(cn_billno),
                actor=actor,
            )
        except Exception:
            logger.critical(
                "PARTS9 claim credit %s posted but claim %s was not closed",
                cn_billno,
                claim_id,
            )
            raise HqReceiveError(
                "claim_credit_saved_claim_failed",
                f"บันทึกใบลดหนี้ {cn_billno} แล้ว แต่ปิดเคลมไม่สำเร็จ — ห้ามกดซ้ำ ให้แจ้งไอที",
            )
        if credit_note_row.get("status") == "awaiting_vendor_doc":
            warnings.append(
                f"ปิดเคลม {wn} ด้วยใบลดหนี้ชั่วคราว {cn_billno} — ไม่ตัดสต็อกซ้ำ · รอเลขใบลดหนี้เจ้าหนี้ที่แท็บรอจัดการ"
            )
        else:
            warnings.append(f"ปิดเคลม {wn} ด้วยใบลดหนี้ {cn_billno} — ไม่ตัดสต็อกซ้ำ")
    elif result.get("dry_run"):
        warnings.append(
            "Dry-run: จะปิดเคลมด้วยใบลดหนี้ "
            + str((cn_meta.get("prefix") or "") + "…")
            + " โดยไม่ตัดสต็อกซ้ำ"
        )
    detail = history_detail_payload(rid)
    return {
        "claim": claim_row,
        "credit_note": credit_note_row or cn_meta,
        "cn_billno": cn_billno,
        "receipt": detail["receipt"],
        "lines": detail["lines"],
        "returns": detail["returns"],
        "claims": detail["claims"],
        "write": result,
        "write_enabled": get_hq_receive_settings().write_enabled,
        "warnings": warnings,
    }


def _claim_lines_from_return(
    receipt: dict[str, Any], cn: dict[str, Any]
) -> list[dict[str, Any]]:
    """Build claim lines from a mistaken return. Availability still counts the CN."""
    by_receipt: dict[int, dict[str, Any]] = {}
    for ln in receipt.get("lines") or []:
        try:
            no = int(ln.get("line_no") or 0)
        except (TypeError, ValueError):
            no = 0
        if no > 0:
            by_receipt[no] = ln
    out: list[dict[str, Any]] = []
    for ln in cn.get("lines") or []:
        try:
            line_no = int(ln.get("line_no") or 0)
        except (TypeError, ValueError):
            line_no = 0
        qty = float(ln.get("qty") or 0)
        bcode = str(ln.get("bcode") or "").strip()
        if line_no <= 0 or qty <= qty_tolerance() or not bcode:
            continue
        purchase = by_receipt.get(line_no) or {}
        if purchase and str(purchase.get("bcode") or "").strip() not in ("", bcode):
            raise HqReceiveError(
                "cn_line",
                f"รายการใบลดหนี้ {bcode} ไม่ตรงกับบิลซื้อ",
            )
        cost = float(
            ln.get("unit_cost_4dp")
            if ln.get("unit_cost_4dp") is not None
            else (
                ln.get("cost")
                if ln.get("cost") is not None
                else (purchase.get("unit_cost_4dp") or purchase.get("cost") or 0)
            )
        )
        out.append(
            {
                "line_no": line_no,
                "bcode": bcode,
                "descr": ln.get("descr") or purchase.get("descr"),
                "ui": ln.get("ui") or purchase.get("ui"),
                "mtp": ln.get("mtp") if ln.get("mtp") is not None else purchase.get("mtp"),
                "qty": qty,
                "qty_claimed": qty,
                "qty_received": 0.0,
                "cost": cost,
                "unit_cost": cost,
                "iclow_id": ln.get("iclow_id") or purchase.get("iclow_id"),
                "received_qty": purchase.get("received_qty") or ln.get("received_qty"),
                "bill_qty": purchase.get("bill_qty") or ln.get("bill_qty"),
            }
        )
    if not out:
        raise HqReceiveError("cn_empty", "ใบลดหนี้นี้ไม่มีรายการที่จะเปลี่ยนเป็นเคลม")
    return out


def convert_return_to_claim(
    credit_note_id: str, body: dict[str, Any], *, actor: str
) -> dict[str, Any]:
    """Turn a mistaken goods return into a claim. Stock stays cut; AP credit is removed.

    Allowed only while the return is unpaid, not on a pay note, and the vendor
    credit-note number is still blank. The KCCN is canceled first so QTYOH2
    comes back, then a KCWN cuts the same qty again.
    """
    cn = db.get_credit_note(credit_note_id)
    if str(cn.get("kind") or "").strip().lower() != "return":
        raise HqReceiveError(
            "cn_not_return",
            "เปลี่ยนเป็นเคลมได้เฉพาะใบคืนสินค้า — ใบลดหนี้ของขาดทำไม่ได้",
        )
    if str(cn.get("status") or "") == "canceled":
        raise HqReceiveError("cn_canceled", "ใบลดหนี้นี้ยกเลิกแล้ว")
    if str(cn.get("vendor_cn_no") or "").strip():
        raise HqReceiveError(
            "cn_vendor_doc",
            "กรอกเลขใบลดหนี้เจ้าหนี้แล้ว — เปลี่ยนเป็นเคลมไม่ได้",
        )
    if db.credit_note_settles_claim(cn):
        raise HqReceiveError(
            "cn_claim_settlement",
            "ใบลดหนี้นี้ปิดเคลมโดยไม่ตัดสต็อก — เปลี่ยนกลับเป็นเคลมไม่ได้",
        )
    rid = str(cn.get("receipt_id") or "").strip()
    if not rid:
        raise HqReceiveError("missing_receipt", "ใบลดหนี้นี้ยังไม่ผูกบิลซื้อ")
    receipt = db.get_receipt(rid)
    if db.is_claim_receive_receipt(receipt):
        raise HqReceiveError(
            "claim_receive_locked",
            "บิลรับของเคลมเปลี่ยนเป็นเคลมจากใบคืนไม่ได้",
        )
    if str(receipt.get("status") or "") != "confirmed":
        raise HqReceiveError("not_confirmed", "เปลี่ยนเป็นเคลมได้เมื่อบิลซื้อยืนยันรับเข้าแล้ว")
    reason = str(body.get("reason") or cn.get("reason") or "").strip()
    if not reason:
        raise HqReceiveError("claim_reason", "กรอกเหตุผลการเคลม")
    lines = _claim_lines_from_return(receipt, cn)
    cn_billno = str(cn.get("cn_billno") or "").strip()
    result = convert_return_credit_to_claim(
        receipt,
        cn_billno=cn_billno,
        lines=lines,
        reason=reason,
        operator=actor,
        vendor_acctno=str(cn.get("vendor_acctno") or receipt.get("vendor_acctno") or ""),
    )
    claim_row = None
    warnings: list[str] = list((result.get("claim") or {}).get("tax_warnings") or [])
    claim_meta = result.get("claim") or {}
    wn_billno = result.get("wn_billno") or claim_meta.get("wn_billno")
    if claim_meta and wn_billno and not result.get("dry_run"):
        try:
            db.cancel_credit_note(credit_note_id, actor=actor, reason=reason)
        except Exception:
            logger.critical(
                "PARTS9 return %s canceled and claim %s posted, but overlay CN was not canceled",
                cn_billno,
                wn_billno,
            )
            raise HqReceiveError(
                "cn_convert_overlay_failed",
                f"ยกเลิกใบคืน {cn_billno} และสร้างเคลม {wn_billno} ในระบบเก่าแล้ว แต่บันทึกสถานะไม่สำเร็จ — ห้ามกดซ้ำ ให้แจ้งไอที",
            )
        try:
            claim_row = db.save_claim(
                {
                    "receipt_id": rid,
                    "source_pimas_billno": str(
                        result.get("source_pimas_billno")
                        or receipt.get("pimas_billno")
                        or cn.get("source_pimas_billno")
                        or ""
                    ),
                    "wn_billno": str(wn_billno),
                    "vendor_acctno": receipt.get("vendor_acctno") or cn.get("vendor_acctno"),
                    "vendor_name": receipt.get("vendor_name") or cn.get("vendor_name"),
                    "is_vat": bool(claim_meta.get("is_vat")),
                    "status": "open",
                    "reason": reason,
                    "lines": lines,
                    "created_by": actor,
                }
            )
        except Exception:
            logger.critical(
                "PARTS9 claim %s posted after canceling %s but overlay claim was not saved",
                wn_billno,
                cn_billno,
            )
            raise HqReceiveError(
                "cn_convert_claim_failed",
                f"ยกเลิกใบคืน {cn_billno} และสร้างเคลม {wn_billno} แล้ว แต่บันทึกเคลมไม่สำเร็จ — ห้ามกดซ้ำ ให้แจ้งไอที",
            )
        warnings.append(
            f"เปลี่ยนใบคืน {cn_billno} เป็นเคลม {wn_billno} — สต็อกยังตัดอยู่ และยกเลิกยอดลดหนี้แล้ว"
        )
    elif result.get("dry_run"):
        warnings.append(
            "Dry-run: จะยกเลิกใบคืน "
            + cn_billno
            + " แล้วสร้างบิลเคลม "
            + str((claim_meta.get("prefix") or "") + "…")
        )
    detail = history_detail_payload(rid)
    return {
        "receipt": detail["receipt"],
        "lines": detail["lines"],
        "returns": detail["returns"],
        "claims": detail["claims"],
        "credit_note": db.get_credit_note(credit_note_id) if not result.get("dry_run") else cn,
        "claim": claim_row or claim_meta,
        "cn_billno": cn_billno,
        "wn_billno": wn_billno,
        "write": result,
        "can_return": detail["can_return"],
        "can_claim": detail["can_claim"],
        "write_enabled": get_hq_receive_settings().write_enabled,
        "warnings": warnings,
    }


def cancel_credit_note(
    credit_note_id: str, body: dict[str, Any], *, actor: str
) -> dict[str, Any]:
    """Admin cancel of an unpaid HQ credit note that still has no vendor CN number.

    Reuses the PARTS9 soft-cancel that restores stock via the PIDET trigger and
    removes the AP credit. The overlay row stays, marked canceled with the reason.
    After this, the source purchase bill can be amended.
    """
    cn = db.get_credit_note(credit_note_id)
    if str(cn.get("status") or "") == "canceled":
        raise HqReceiveError("cn_canceled", "ใบลดหนี้นี้ยกเลิกแล้ว")
    if str(cn.get("vendor_cn_no") or "").strip():
        raise HqReceiveError(
            "cn_vendor_doc",
            "กรอกเลขใบลดหนี้เจ้าหนี้แล้ว — ยกเลิกใบลดหนี้ไม่ได้",
        )
    if db.credit_note_settles_claim(cn):
        raise HqReceiveError(
            "cn_claim_settlement",
            "ใบลดหนี้นี้ปิดเคลมโดยไม่ตัดสต็อก — ยกเลิกใบลดหนี้ไม่ได้",
        )
    reason = str(body.get("reason") or "").strip()
    if not reason:
        raise HqReceiveError("cn_cancel_reason", "กรอกเหตุผลการยกเลิกใบลดหนี้")
    cn_billno = str(cn.get("cn_billno") or "").strip()
    if not cn_billno:
        raise HqReceiveError("missing_cn", "ไม่พบเลขใบลดหนี้")
    source = str(cn.get("source_pimas_billno") or "").strip()
    kind = str(cn.get("kind") or "shortfall").strip().lower() or "shortfall"
    result = cancel_posted_credit_note(
        cn_billno=cn_billno,
        vendor_acctno=str(cn.get("vendor_acctno") or ""),
        lines=list(cn.get("lines") or []),
        source_billno=source,
        reopen_po=bool(cn.get("reopen_po")),
        reverse_po=(kind == "return"),
    )
    warnings: list[str] = []
    saved = cn
    if result.get("dry_run"):
        warnings.append(
            "Dry-run: จะยกเลิกใบลดหนี้ "
            + cn_billno
            + " คืนสต็อก/เจ้าหนี้ และเก็บประวัติไว้"
        )
    else:
        try:
            saved = db.cancel_credit_note(
                credit_note_id, actor=actor, reason=reason
            )
        except Exception:
            logger.critical(
                "PARTS9 credit note %s canceled, but overlay CN was not canceled",
                cn_billno,
            )
            raise HqReceiveError(
                "cn_cancel_overlay_failed",
                f"ยกเลิกใบลดหนี้ {cn_billno} ในระบบเก่าแล้ว แต่บันทึกสถานะไม่สำเร็จ — ห้ามกดซ้ำ ให้แจ้งไอที",
            )
        if (result.get("pimas") or {}).get("already_canceled"):
            warnings.append(
                f"ยกเลิกใบลดหนี้ {cn_billno} ในระบบเก่าไว้แล้ว — บันทึกสถานะแล้ว ไม่คืนสต็อกหรือยอดเจ้าหนี้ซ้ำ แก้บิลซื้อเดิมได้"
            )
        else:
            warnings.append(
                f"ยกเลิกใบลดหนี้ {cn_billno} แล้ว — คืนสต็อกและยอดเจ้าหนี้แล้ว แก้บิลซื้อเดิมได้"
            )
    return {
        "credit_note": saved,
        "cn_billno": cn_billno,
        "source_pimas_billno": source,
        "write": result,
        "write_enabled": get_hq_receive_settings().write_enabled,
        "warnings": warnings,
        "can_amend_source": True,
    }


def claim_detail_payload(claim_id: str) -> dict[str, Any]:
    """Lazy-load claim detail for รอจัดการ / ประวัติ (read-only; no stock / AP writes)."""
    from src.hq_receive.sheets.claim import document_title, reason_text

    claim = db.get_claim(claim_id)
    source = _source_receipt_for_cn(claim)
    return {
        "claim": claim,
        "source_receipt": _source_receipt_summary(source),
        "document_title": document_title(claim),
        "reason": reason_text(claim),
        "print_path": f"/hq-receive/print/claim/{claim.get('claim_id')}",
    }


def print_claim_html(claim_id: str, *, autoprint: bool = True) -> str:
    """Render KCWN/7KCWN claim print HTML. Read-only — no stock / AP / status changes."""
    from src.hq_receive.sheets.claim import (
        document_issuer_name,
        is_system_document_actor,
        render_claim_sheet,
    )
    from src.hq_receive.writers.credit_note_pimas import fetch_pimas_sale

    claim = dict(db.get_claim(claim_id))
    if str(claim.get("status") or "") == "canceled":
        raise HqReceiveError("claim_canceled", "รายการเคลมนี้ยกเลิกแล้ว พิมพ์ไม่ได้")
    if is_system_document_actor(str(claim.get("created_by") or "")) and not document_issuer_name(
        claim
    ):
        sale = fetch_pimas_sale(str(claim.get("wn_billno") or ""))
        if sale and not is_system_document_actor(sale):
            claim["sale"] = sale
    return render_claim_sheet(
        claim, source_receipt=_source_receipt_for_cn(claim), autoprint=autoprint
    )


def _available_qty_by_line(receipt: dict[str, Any]) -> dict[int, float]:
    """received − returned − still-claimed (credited claim qty counts as returned)."""
    rid = str(receipt.get("receipt_id") or "")
    returned = db.returned_qty_by_line(rid)
    claimed = db.claimed_qty_by_line(rid)
    out: dict[int, float] = {}
    for ln in receipt.get("lines") or []:
        try:
            no = int(ln.get("line_no") or 0)
        except (TypeError, ValueError):
            continue
        if no <= 0:
            continue
        if str(ln.get("status") or "ok").lower() == "hold":
            out[no] = 0.0
            continue
        received = line_received_qty(ln)
        out[no] = max(
            0.0,
            round(
                received
                - float(returned.get(no, 0) or 0)
                - float(claimed.get(no, 0) or 0),
                4,
            ),
        )
    return out


def _build_return_lines(
    receipt: dict[str, Any], selections: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Validate return selections against received − returned − claimed qty."""
    by_no: dict[int, dict[str, Any]] = {}
    for ln in receipt.get("lines") or []:
        try:
            no = int(ln.get("line_no") or 0)
        except (TypeError, ValueError):
            continue
        if no > 0:
            by_no[no] = ln
    available = _available_qty_by_line(receipt)
    out: list[dict[str, Any]] = []
    seen: set[int] = set()
    for raw in selections or []:
        try:
            line_no = int(raw.get("line_no") or 0)
        except (TypeError, ValueError):
            line_no = 0
        if line_no <= 0 or line_no in seen:
            continue
        try:
            qty = float(raw.get("qty") or 0)
        except (TypeError, ValueError):
            qty = 0.0
        if qty <= qty_tolerance():
            continue
        ln = by_no.get(line_no)
        if not ln:
            raise HqReceiveError("return_line", f"ไม่พบรายการที่ {line_no} ในบิลนี้")
        if str(ln.get("status") or "ok").lower() == "hold":
            raise HqReceiveError("return_hold", f"รายการ {ln.get('bcode')} ถูกพัก — คืนไม่ได้")
        returnable = float(available.get(line_no, 0) or 0)
        if qty > returnable + qty_tolerance():
            raise HqReceiveError(
                "return_over",
                f"รายการ {ln.get('bcode')} คืนได้เหลือ {returnable:g} (ขอคืน {qty:g})",
            )
        qty = round(min(qty, returnable), 4)
        bill_cost = float(
            ln.get("unit_cost_4dp")
            if ln.get("unit_cost_4dp") is not None
            else (ln.get("cost") or 0)
        )
        # The credit always equals the purchase line. A page opened before the
        # price was locked still sends ``cost``; refuse it when it was edited.
        sent = raw.get("cost")
        if sent is not None and str(sent).strip() != "":
            try:
                sent_cost = float(sent)
            except (TypeError, ValueError):
                sent_cost = float("nan")
            if not abs(sent_cost - bill_cost) <= 0.0001:
                raise HqReceiveError(
                    "return_price_locked",
                    f"รายการ {ln.get('bcode')} แก้ราคาคืนไม่ได้ — ใช้ราคาจากบิลซื้อ "
                    f"{bill_cost:,.4f} (รีเฟรชหน้าแล้วทำใหม่)",
                )
        bill = line_bill_qty(ln)
        disc = float(ln.get("discount") or 0)
        cn_disc = round(disc * (qty / bill), 2) if bill > 0 and disc else 0.0
        if ln.get("unit_cost_4dp") is not None:
            cn_disc = 0.0
        # qty is in the bill's unit (ลัง), unit cost is per primary unit.
        unit_price = round(bill_cost * line_mtp(ln), 4)
        amount = round(max(0.0, qty * bill_cost * line_mtp(ln) - cn_disc), 2)
        out.append(
            {
                **dict(ln),
                "line_no": line_no,
                "qty": qty,
                "discount": cn_disc,
                "amount": amount,
                "cost": bill_cost,
                "unit_cost_4dp": bill_cost,
                "price": unit_price,
            }
        )
        seen.add(line_no)
    if not out:
        raise HqReceiveError("return_empty", "เลือกรายการและจำนวนที่ต้องการคืน")
    return out


def _build_claim_lines(
    receipt: dict[str, Any], selections: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Validate claim selections (same availability pool as return; amount 0)."""
    by_no: dict[int, dict[str, Any]] = {}
    for ln in receipt.get("lines") or []:
        try:
            no = int(ln.get("line_no") or 0)
        except (TypeError, ValueError):
            continue
        if no > 0:
            by_no[no] = ln
    available = _available_qty_by_line(receipt)
    out: list[dict[str, Any]] = []
    seen: set[int] = set()
    for raw in selections or []:
        try:
            line_no = int(raw.get("line_no") or 0)
        except (TypeError, ValueError):
            line_no = 0
        if line_no <= 0 or line_no in seen:
            continue
        try:
            qty = float(raw.get("qty") or 0)
        except (TypeError, ValueError):
            qty = 0.0
        if qty <= qty_tolerance():
            continue
        ln = by_no.get(line_no)
        if not ln:
            raise HqReceiveError("claim_line", f"ไม่พบรายการที่ {line_no} ในบิลนี้")
        if str(ln.get("status") or "ok").lower() == "hold":
            raise HqReceiveError("claim_hold", f"รายการ {ln.get('bcode')} ถูกพัก — เคลมไม่ได้")
        claimable = float(available.get(line_no, 0) or 0)
        if qty > claimable + qty_tolerance():
            raise HqReceiveError(
                "claim_over",
                f"รายการ {ln.get('bcode')} เคลมได้เหลือ {claimable:g} (ขอเคลม {qty:g})",
            )
        qty = round(min(qty, claimable), 4)
        cost = float(
            ln.get("unit_cost_4dp")
            if ln.get("unit_cost_4dp") is not None
            else (ln.get("cost") or 0)
        )
        out.append(
            {
                **dict(ln),
                "line_no": line_no,
                "qty": qty,
                "qty_claimed": qty,
                "qty_received": 0.0,
                "discount": 0.0,
                "amount": 0.0,
                "cost": cost,
                "unit_cost": cost,
            }
        )
        seen.add(line_no)
    if not out:
        raise HqReceiveError("claim_empty", "เลือกรายการและจำนวนที่ต้องการเคลม")
    return out


def return_goods(receipt_id: str, body: dict[str, Any], *, actor: str) -> dict[str, Any]:
    """Post-confirm goods return: new KCCN/7KCCN referencing BN; original bill untouched."""
    receipt = db.get_receipt(receipt_id)
    if db.is_claim_receive_receipt(receipt):
        raise HqReceiveError(
            "claim_receive_locked",
            "บิลรับของเคลมคืนสินค้าจากบิลซื้อเดิมเท่านั้น — ไม่คืนจากรายการรับเคลม",
        )
    if str(receipt.get("status") or "") != "confirmed":
        raise HqReceiveError("not_confirmed", "คืนสินค้าได้เฉพาะบิลที่ยืนยันรับเข้าแล้ว")
    reason = str(body.get("reason") or "").strip()
    reopen_po = bool(body.get("reopen_po"))
    lines = _build_return_lines(receipt, list(body.get("lines") or []))
    result = post_goods_return(
        receipt,
        lines=lines,
        reason=reason,
        reopen_po=reopen_po,
        operator=actor,
    )
    credit_note_row = None
    warnings: list[str] = list((result.get("credit_note") or {}).get("tax_warnings") or [])
    cn_meta = result.get("credit_note") or {}
    cn_billno = result.get("cn_billno") or cn_meta.get("cn_billno")
    if cn_meta and cn_billno and not result.get("dry_run"):
        credit_note_row = db.save_credit_note(
            {
                "receipt_id": receipt_id,
                "source_pimas_billno": str(
                    result.get("source_pimas_billno")
                    or receipt.get("pimas_billno")
                    or ""
                ),
                "cn_billno": str(cn_billno),
                "vendor_acctno": receipt.get("vendor_acctno"),
                "vendor_name": receipt.get("vendor_name"),
                "is_vat": bool(cn_meta.get("is_vat")),
                "status": cn_meta.get("status")
                or ("awaiting_vendor_doc" if cn_meta.get("is_vat") else "completed"),
                "beforetax": cn_meta.get("beforetax"),
                "tax": cn_meta.get("tax"),
                "aftertax": cn_meta.get("aftertax"),
                "lines": cn_meta.get("lines") or lines,
                "kind": "return",
                "reason": reason,
                "reopen_po": reopen_po,
                "created_by": actor,
            }
        )
        if credit_note_row.get("status") == "awaiting_vendor_doc":
            warnings.append(
                f"สร้างใบลดหนี้ชั่วคราว {cn_billno} — รายการรอเอกสารแสดงที่แท็บรอจัดการ"
            )
        else:
            warnings.append(f"สร้างใบลดหนี้ {cn_billno}")
    elif result.get("dry_run"):
        warnings.append(
            "Dry-run: จะสร้างใบลดหนี้ "
            + str((cn_meta.get("prefix") or "") + "…")
            + (" (รอเอกสาร VAT)" if cn_meta.get("is_vat") else "")
            + (" · เปิดยอดค้างรับ PO" if reopen_po else "")
        )
    detail = history_detail_payload(receipt_id)
    return {
        "receipt": detail["receipt"],
        "lines": detail["lines"],
        "returns": detail["returns"],
        "claims": detail["claims"],
        "write": result,
        "credit_note": credit_note_row or cn_meta,
        "can_return": detail["can_return"],
        "can_claim": detail["can_claim"],
        "write_enabled": get_hq_receive_settings().write_enabled,
        "warnings": warnings,
    }


def claim_goods(receipt_id: str, body: dict[str, Any], *, actor: str) -> dict[str, Any]:
    """Post-confirm warranty claim: KCWN/7KCWN stock-out (zero AP) + open claim overlay."""
    receipt = db.get_receipt(receipt_id)
    if db.is_claim_receive_receipt(receipt):
        raise HqReceiveError(
            "claim_receive_locked",
            "บิลรับของเคลมเคลมต่อจากบิลซื้อเดิมเท่านั้น — ไม่เคลมจากรายการรับเคลม",
        )
    if str(receipt.get("status") or "") != "confirmed":
        raise HqReceiveError("not_confirmed", "เคลมได้เฉพาะบิลที่ยืนยันรับเข้าแล้ว")
    reason = str(body.get("reason") or "").strip()
    lines = _build_claim_lines(receipt, list(body.get("lines") or []))
    result = post_goods_claim(
        receipt,
        lines=lines,
        reason=reason,
        operator=actor,
    )
    claim_row = None
    warnings: list[str] = list((result.get("claim") or {}).get("tax_warnings") or [])
    claim_meta = result.get("claim") or {}
    wn_billno = result.get("wn_billno") or claim_meta.get("wn_billno")
    if claim_meta and wn_billno and not result.get("dry_run"):
        claim_row = db.save_claim(
            {
                "receipt_id": receipt_id,
                "source_pimas_billno": str(
                    result.get("source_pimas_billno")
                    or receipt.get("pimas_billno")
                    or ""
                ),
                "wn_billno": str(wn_billno),
                "vendor_acctno": receipt.get("vendor_acctno"),
                "vendor_name": receipt.get("vendor_name"),
                "is_vat": bool(claim_meta.get("is_vat")),
                "status": "open",
                "reason": reason,
                "lines": lines,
                "created_by": actor,
            }
        )
        warnings.append(f"สร้างบิลเคลม {wn_billno} — รอรับของเคลมที่แท็บรอจัดการ")
    elif result.get("dry_run"):
        warnings.append(
            "Dry-run: จะสร้างบิลเคลม " + str((claim_meta.get("prefix") or "") + "…")
        )
    detail = history_detail_payload(receipt_id)
    return {
        "receipt": detail["receipt"],
        "lines": detail["lines"],
        "returns": detail["returns"],
        "claims": detail["claims"],
        "write": result,
        "claim": claim_row or claim_meta,
        "can_return": detail["can_return"],
        "can_claim": detail["can_claim"],
        "write_enabled": get_hq_receive_settings().write_enabled,
        "warnings": warnings,
    }


def _create_claim_receive_receipt(
    claim: dict[str, Any],
    *,
    receive_lines: list[dict[str, Any]],
    dn_billno: str,
    actor: str,
) -> dict[str, Any]:
    """Confirmed overlay receipt for one claim-receive round (barcode + putaway only).

    Stock/AP already posted via KCDN/7KCDN — this row never goes through confirm again.
    Qty on lines is only this round's received qty (partial claim receive supported).
    """
    from datetime import date as date_cls

    dn = str(dn_billno or "").strip()
    wn = str(claim.get("wn_billno") or "").strip()
    cid = str(claim.get("claim_id") or "").strip()
    today = date_cls.today().isoformat()
    lines: list[dict[str, Any]] = []
    for ln in receive_lines:
        qty = round(float(ln.get("qty") or 0), 4)
        if qty <= 0:
            continue
        cost = float(ln.get("unit_cost") or ln.get("cost") or 0)
        lines.append(
            {
                "bcode": str(ln.get("bcode") or "").strip(),
                "descr": ln.get("descr") or "",
                "ui": ln.get("ui"),
                "mtp": ln.get("mtp"),
                "qty": qty,
                "bill_qty": qty,
                "received_qty": qty,
                "free_qty": 0.0,
                "quarantine_qty": 0.0,
                "cost": cost,
                "unit_cost_4dp": cost,
                "amount": 0.0,
                "discount": 0.0,
                "status": "ok",
                "iclow_id": ln.get("iclow_id"),
            }
        )
    if not lines:
        raise HqReceiveError("claim_receive_empty", "ระบุจำนวนที่รับของเคลม")
    return db.create_receipt(
        {
            "status": "confirmed",
            "vendor_acctno": str(claim.get("vendor_acctno") or "").strip(),
            "vendor_name": claim.get("vendor_name") or "",
            "vendor_billno": dn,
            "vendor_bill_date": today,
            "receive_date": today,
            "pay_method": "credit",
            "receiver": actor,
            "po_docnos": [],
            "kcw_billno": dn,
            "pimas_billno": dn,
            "subtotal": 0.0,
            "discount": 0.0,
            "vat": 0.0,
            "net": 0.0,
            "bill_net": 0.0,
            "lines": lines,
            "notes": f"claim_receive:{cid} wn={wn}",
            "doc_type": db.CLAIM_RECEIVE_DOC_TYPE,
            "doc_no": dn,
            "doc_date": today,
            "vat_mode": "non_vat",
            "calc_mode": "forward",
            "created_by": actor,
            "updated_by": actor,
        }
    )


def receive_claim_goods(
    claim_id: str, body: dict[str, Any], *, actor: str
) -> dict[str, Any]:
    """Mark replacement received against an open claim → KCDN/7KCDN (same SKU, overlay cost).

    After a live write, also creates a confirmed overlay receipt for this round so the
    existing HQ barcode + putaway workflow can print labels and store goods. Print /
    reprint of that receipt never re-posts stock or claim outstanding.
    """
    claim = db.get_claim(claim_id)
    status = str(claim.get("status") or "")
    if status in {"canceled", "closed"}:
        raise HqReceiveError("claim_closed", "รายการเคลมนี้ปิดหรือยกเลิกแล้ว")
    by_no: dict[int, dict[str, Any]] = {}
    for ln in claim.get("lines") or []:
        try:
            by_no[int(ln.get("line_no") or 0)] = ln
        except (TypeError, ValueError):
            continue
    receive_lines: list[dict[str, Any]] = []
    line_qtys: dict[int, float] = {}
    for raw in list(body.get("lines") or []):
        try:
            line_no = int(raw.get("line_no") or 0)
        except (TypeError, ValueError):
            line_no = 0
        try:
            qty = float(raw.get("qty") or 0)
        except (TypeError, ValueError):
            qty = 0.0
        if line_no <= 0 or qty <= qty_tolerance():
            continue
        src = by_no.get(line_no)
        if not src:
            raise HqReceiveError("claim_line", f"ไม่พบรายการเคลมที่ {line_no}")
        open_qty = db.claim_line_open_qty(src)
        if qty > open_qty + qty_tolerance():
            raise HqReceiveError(
                "claim_over",
                f"รหัส {src.get('bcode')} รับของเคลมได้เหลือ {open_qty:g} (ขอรับ {qty:g})",
            )
        qty = round(min(qty, open_qty), 4)
        # Same SKU only — refuse bcode override.
        req_bcode = str(raw.get("bcode") or "").strip()
        src_bcode = str(src.get("bcode") or "").strip()
        if req_bcode and req_bcode != src_bcode:
            raise HqReceiveError(
                "claim_sku",
                f"รับของเคลมต้องเป็นรหัสเดิม {src_bcode} (ไม่รับ {req_bcode})",
            )
        cost = float(src.get("unit_cost") or src.get("cost") or 0)
        receive_lines.append(
            {
                **dict(src),
                "line_no": line_no,
                "bcode": src_bcode,
                "qty": qty,
                "cost": cost,
                "unit_cost": cost,
                "amount": 0.0,
            }
        )
        line_qtys[line_no] = qty
    if not receive_lines:
        raise HqReceiveError("claim_receive_empty", "ระบุจำนวนที่รับของเคลม")

    result = post_claim_receive(claim, lines=receive_lines, operator=actor)
    warnings: list[str] = list((result.get("receive") or {}).get("tax_warnings") or [])
    updated = claim
    dn_billno = result.get("dn_billno") or (result.get("receive") or {}).get("dn_billno")
    putaway_receipt: dict[str, Any] | None = None
    sticker_lines: list[dict[str, Any]] = []
    if not result.get("dry_run") and dn_billno:
        putaway_receipt = _create_claim_receive_receipt(
            claim,
            receive_lines=receive_lines,
            dn_billno=str(dn_billno),
            actor=actor,
        )
        updated = db.apply_claim_receive(
            claim_id,
            line_qtys=line_qtys,
            dn_billno=str(dn_billno),
            actor=actor,
            receipt_id=str(putaway_receipt.get("receipt_id") or ""),
        )
        sticker_lines = [
            {
                "bcode": ln.get("bcode"),
                "qty": int(round(line_sticker_qty(ln))),
                "descr": ln.get("descr") or "",
            }
            for ln in putaway_receipt.get("lines") or []
            if str(ln.get("bcode") or "").strip() and line_sticker_qty(ln) > 0
        ]
        sticker_lines = [ln for ln in sticker_lines if ln["qty"] > 0]
        warnings.append(f"รับของเคลมแล้ว · {dn_billno}")
    elif result.get("dry_run"):
        warnings.append(
            "Dry-run: จะสร้างบิลรับของเคลม "
            + str(((result.get("receive") or {}).get("prefix") or "") + "…")
        )
        sticker_lines = [
            {
                "bcode": ln.get("bcode"),
                "qty": int(round(float(ln.get("qty") or 0))),
                "descr": ln.get("descr") or "",
            }
            for ln in receive_lines
            if str(ln.get("bcode") or "").strip() and float(ln.get("qty") or 0) > 0
        ]
    return {
        "claim": updated,
        "write": result,
        "dn_billno": dn_billno,
        "receipt_id": (putaway_receipt or {}).get("receipt_id"),
        "receipt": putaway_receipt,
        "sticker_lines": sticker_lines,
        "write_enabled": get_hq_receive_settings().write_enabled,
        "warnings": warnings,
    }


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
    vendor_cn_date = normalize_keyed_ce_date(
        vendor_cn_date,
        error_code="bad_vendor_cn_date",
        error_label="วันที่ใบลดหนี้",
    )
    # Before PARTS9: a page left open on an already-filled CN must not rename it.
    db.assert_credit_note_awaits_vendor_doc(row)
    settings = get_hq_receive_settings()
    pimas_billno = None
    if settings.write_enabled:
        engine = writer_engine_for_branch("hq")
        with engine.begin() as conn:
            pimas_billno = stamp_vendor_cn_doc(
                conn,
                cn_billno=str(row.get("cn_billno") or ""),
                vendor_cn_no=note,
                vendor_cn_date=vendor_cn_date,
                vendor_acctno=str(row.get("vendor_acctno") or "") or None,
            )
    saved = db.complete_credit_note(
        credit_note_id,
        vendor_cn_no=note,
        vendor_cn_date=vendor_cn_date,
        actor=actor,
    )
    return {
        "credit_note": saved,
        "pimas_billno": pimas_billno,
        "write_enabled": settings.write_enabled,
        "parts9_updated": bool(settings.write_enabled),
    }


def change_vendor_credit_note(
    credit_note_id: str,
    *,
    vendor_cn_no: str,
    vendor_cn_date: str | None = None,
    actor: str,
    reason: str = "",
) -> dict[str, Any]:
    """Correct the vendor number and/or date of a filled credit note (any user).

    The KCCN is the credit note's identity and never changes. PARTS9 is written only when
    the number changes; a blank date keeps the saved one.
    """
    from src.hq_receive import db_v2

    cn = db.get_credit_note(credit_note_id)
    if str(cn.get("status") or "") == "canceled":
        raise HqReceiveError("cn_canceled", "ใบลดหนี้นี้ยกเลิกแล้ว")
    if not db.credit_note_can_edit_vendor_doc(cn):
        raise HqReceiveError(
            "cn_no_vendor_doc", "ใบลดหนี้นี้ยังไม่ได้กรอกเลขเจ้าหนี้ — กรอกครั้งแรกที่แท็บรอจัดการ"
        )
    new_no = clean_vendor_billno(vendor_cn_no)
    if not new_no:
        raise HqReceiveError("missing_vendor_cn", "กรอกเลขที่ใบลดหนี้จากเจ้าหนี้")
    saved_no = str(cn.get("vendor_cn_no") or "").strip()
    old_no = clean_vendor_billno(saved_no)
    old_date = str(cn.get("vendor_cn_date") or "")[:10] or None
    new_date = (
        normalize_keyed_ce_date(
            vendor_cn_date, error_code="bad_vendor_cn_date", error_label="วันที่ใบลดหนี้"
        )
        or old_date
    )
    cn_billno = str(cn.get("cn_billno") or "").strip()
    changes = [
        {"scope": "header", "field": field, "label": f"{label} {cn_billno}", "old": old, "new": new}
        for field, label, old, new in (
            ("vendor_cn_no", "เลขที่ใบลดหนี้", saved_no, new_no),
            ("vendor_cn_date", "วันที่ใบลดหนี้", old_date, new_date),
        )
        if old != new
    ]
    if not changes:
        raise HqReceiveError("no_changes", "เลขที่และวันที่ใบลดหนี้เหมือนเดิม")
    if not get_hq_receive_settings().write_enabled:
        return {
            "credit_note": cn,
            "dry_run": True,
            "changes": changes,
            "warnings": ["Dry-run: ยังไม่เขียน PARTS9 และยังไม่บันทึกการแก้ไข"],
        }

    rid = str(cn.get("receipt_id") or "").strip()
    if rid:
        db_v2.assert_amendment_log_ready()
    renamed = new_no.upper() != old_no.upper()
    result: dict[str, Any] = {}
    if renamed:
        result = rename_vendor_credit_note(
            cn_billno=cn_billno,
            old_billno=old_no,
            new_billno=new_no,
            vendor_acctno=str(cn.get("vendor_acctno") or "").strip(),
        )
    patch = {"vendor_cn_no": new_no, "vendor_cn_date": new_date}
    # A CN imported from Kacc9 without a KCCN uses the PARTS9 number as its id.
    if renamed and cn_billno.upper() == old_no.upper():
        patch["cn_billno"] = new_no
    saved = _save_cn_correction_with_retry(
        str(cn["credit_note_id"]),
        patch=patch,
        receipt_id=rid,
        audit={
            "pimas_billno": cn.get("source_pimas_billno"),
            "reason": str(reason or "").strip()[:200] or "แก้เลขที่/วันที่ใบลดหนี้เจ้าหนี้",
            "changes": changes,
            "before": {k: cn.get(k) for k in ("credit_note_id", "cn_billno", *patch)},
            "after": {"credit_note_id": cn["credit_note_id"], "cn_billno": cn_billno, **patch},
            "parts9": {"old_cn_billno": old_no, "cn_billno": new_no} if renamed else {},
        },
        actor=actor,
        parts9_written=renamed,
    )
    if renamed and cn.get("is_vat"):
        from src.hq_receive.vat_evidence import rekey_vat_evidence_for_credit_note

        rekey_vat_evidence_for_credit_note(
            old_billno=old_no, new_billno=new_no, billdate=result.get("billdate")
        )
    return {"credit_note": saved, "dry_run": False, "changes": changes, "warnings": []}


def _save_cn_correction_with_retry(
    credit_note_id: str,
    *,
    patch: dict[str, Any],
    receipt_id: str,
    audit: dict[str, Any],
    actor: str,
    parts9_written: bool,
) -> dict[str, Any]:
    """Save the audit row, then the credit note (one ``amendment_id`` across retries)."""
    import uuid

    from src.hq_receive import db_v2

    audit = {**audit, "amendment_id": str(uuid.uuid4()), "amended_at": db_v2._now()}
    last_exc: Exception | None = None
    for delay in (*_MARK_CONFIRMED_RETRY_DELAYS, None):
        try:
            if receipt_id:
                db_v2.record_amendment(receipt_id, audit, actor=actor)
            return db.correct_credit_note_vendor_doc(credit_note_id, patch, actor=actor)
        except Exception as exc:
            last_exc = exc
            if delay is not None:
                time.sleep(delay)
    number = patch["vendor_cn_no"]
    logger.critical(
        "vendor CN correction to %s not saved for credit note %s (PARTS9 written: %s)",
        number, credit_note_id, parts9_written, exc_info=last_exc,
    )
    raise HqReceiveError(
        "cn_edit_save_failed",
        (
            f"แก้เลขใบลดหนี้เป็น {number} ในระบบเก่าแล้ว แต่บันทึกในระบบใหม่ไม่สำเร็จ — "
            f"กดแก้เป็นเลข {number} อีกครั้งเพื่อบันทึกให้ครบ ถ้ายังไม่ได้ให้แจ้งทีมไอที"
            if parts9_written
            else "บันทึกใบลดหนี้ไม่สำเร็จ — ยังไม่มีการแก้ไข ลองใหม่อีกครั้ง"
        ),
    ) from last_exc


def ensure_claim_receive_barcode_receipt(
    claim_id: str,
    *,
    dn_billno: str,
    actor: str,
) -> dict[str, Any]:
    """Return (creating if needed) the overlay receipt for one past claim-receive round.

    Lets staff print barcodes / enter putaway for receives that predate the
    claim-receive overlay feature. Never re-posts stock or changes claim outstanding.
    """
    claim = db.get_claim(claim_id)
    internal = str(dn_billno or "").strip()
    if not internal:
        raise HqReceiveError("missing_dn", "ไม่พบเลข KCDN")
    hit: dict[str, Any] | None = None
    for rec in claim.get("receives") or []:
        if not isinstance(rec, dict):
            continue
        if str(rec.get("dn_billno") or "").strip() == internal:
            hit = rec
            break
    if hit is None:
        raise HqReceiveError("dn_not_on_claim", f"เคลมนี้ไม่มีใบรับ {internal}")

    linked_rid = str(hit.get("receipt_id") or "").strip()
    if linked_rid:
        try:
            existing = db.get_receipt(linked_rid)
        except HqReceiveError:
            existing = None
        if existing and db.is_claim_receive_receipt(existing):
            sticker_lines = [
                {
                    "bcode": ln.get("bcode"),
                    "qty": int(round(line_sticker_qty(ln))),
                    "descr": ln.get("descr") or "",
                }
                for ln in existing.get("lines") or []
                if str(ln.get("bcode") or "").strip() and line_sticker_qty(ln) > 0
            ]
            sticker_lines = [ln for ln in sticker_lines if ln["qty"] > 0]
            return {
                "claim": claim,
                "dn_billno": internal,
                "receipt_id": linked_rid,
                "receipt": existing,
                "sticker_lines": sticker_lines,
                "created": False,
            }

    by_no: dict[int, dict[str, Any]] = {}
    for ln in claim.get("lines") or []:
        try:
            by_no[int(ln.get("line_no") or 0)] = ln
        except (TypeError, ValueError):
            continue
    receive_lines: list[dict[str, Any]] = []
    for raw in list(hit.get("lines") or []):
        if not isinstance(raw, dict):
            continue
        try:
            line_no = int(raw.get("line_no") or 0)
        except (TypeError, ValueError):
            line_no = 0
        try:
            qty = float(raw.get("qty") or 0)
        except (TypeError, ValueError):
            qty = 0.0
        if line_no <= 0 or qty <= qty_tolerance():
            continue
        src = by_no.get(line_no)
        if not src:
            raise HqReceiveError("claim_line", f"ไม่พบรายการเคลมที่ {line_no}")
        cost = float(src.get("unit_cost") or src.get("cost") or 0)
        receive_lines.append(
            {
                **dict(src),
                "line_no": line_no,
                "bcode": str(src.get("bcode") or "").strip(),
                "qty": round(qty, 4),
                "cost": cost,
                "unit_cost": cost,
                "amount": 0.0,
            }
        )
    if not receive_lines:
        raise HqReceiveError("claim_receive_empty", "รอบรับนี้ไม่มีรายการสำหรับพิมพ์บาร์โค้ด")

    putaway_receipt = _create_claim_receive_receipt(
        claim,
        receive_lines=receive_lines,
        dn_billno=internal,
        actor=actor,
    )
    vendor_dn = str(hit.get("vendor_dn_no") or "").strip()
    if vendor_dn:
        db.sync_claim_receive_vendor_labels(
            str(putaway_receipt.get("receipt_id") or ""),
            vendor_dn_no=vendor_dn,
            vendor_dn_date=hit.get("vendor_dn_date"),
            pimas_billno=vendor_dn,
            actor=actor,
        )
        putaway_receipt = db.get_receipt(str(putaway_receipt.get("receipt_id") or ""))
    updated = db.link_claim_receive_receipt(
        claim_id,
        dn_billno=internal,
        receipt_id=str(putaway_receipt.get("receipt_id") or ""),
        actor=actor,
    )
    sticker_lines = [
        {
            "bcode": ln.get("bcode"),
            "qty": int(round(line_sticker_qty(ln))),
            "descr": ln.get("descr") or "",
        }
        for ln in putaway_receipt.get("lines") or []
        if str(ln.get("bcode") or "").strip() and line_sticker_qty(ln) > 0
    ]
    sticker_lines = [ln for ln in sticker_lines if ln["qty"] > 0]
    return {
        "claim": updated,
        "dn_billno": internal,
        "receipt_id": putaway_receipt.get("receipt_id"),
        "receipt": putaway_receipt,
        "sticker_lines": sticker_lines,
        "created": True,
    }


def fill_vendor_claim_dn(
    claim_id: str,
    *,
    dn_billno: str,
    vendor_dn_no: str,
    vendor_dn_date: str | None,
    actor: str,
) -> dict[str, Any]:
    """Stamp vendor DN onto a claim receive: rename PARTS9 BILLNO, keep KCDN in REMARKS."""
    claim = db.get_claim(claim_id)
    internal = str(dn_billno or "").strip()
    note = str(vendor_dn_no or "").strip()
    if not internal:
        raise HqReceiveError("missing_dn", "ไม่พบเลข KCDN")
    if not note:
        raise HqReceiveError("missing_vendor_dn", "กรอกเลขที่ใบรับของเคลมจากเจ้าหนี้")
    vendor_dn_date = normalize_keyed_ce_date(
        vendor_dn_date,
        error_code="bad_vendor_dn_date",
        error_label="วันที่ใบรับของเคลม",
    )
    receives = list(claim.get("receives") or [])
    hit = None
    for rec in receives:
        if not isinstance(rec, dict):
            continue
        if str(rec.get("dn_billno") or "").strip() == internal:
            hit = rec
            break
    if hit is None:
        raise HqReceiveError("dn_not_on_claim", f"เคลมนี้ไม่มีใบรับ {internal}")
    if str(hit.get("vendor_dn_no") or "").strip():
        raise HqReceiveError("dn_already_completed", "กรอกเลขที่เจ้าหนี้ของใบรับเคลมแล้ว")

    settings = get_hq_receive_settings()
    pimas_billno = None
    if settings.write_enabled:
        engine = writer_engine_for_branch("hq")
        with engine.begin() as conn:
            pimas_billno = stamp_vendor_dn_doc(
                conn,
                dn_billno=internal,
                vendor_dn_no=note,
                vendor_dn_date=vendor_dn_date,
                vendor_acctno=str(claim.get("vendor_acctno") or "") or None,
            )
    saved = db.set_claim_receive_vendor_dn(
        claim_id,
        dn_billno=internal,
        vendor_dn_no=note,
        vendor_dn_date=vendor_dn_date,
        actor=actor,
    )
    # Keep barcode/putaway overlay receipt labels in sync with the vendor DN (display only).
    linked_rid = str(hit.get("receipt_id") or "").strip()
    if linked_rid:
        db.sync_claim_receive_vendor_labels(
            linked_rid,
            vendor_dn_no=note,
            vendor_dn_date=vendor_dn_date,
            pimas_billno=str(pimas_billno or note),
            actor=actor,
        )
    return {
        "claim": saved,
        "dn_billno": internal,
        "vendor_dn_no": note,
        "pimas_billno": pimas_billno,
        "receipt_id": linked_rid or None,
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

    waiting = [
        r for r in (putaway.queue_payload().get("receipts") or [])
        if r.get("stage") == "waiting_print"
    ]
    full_by_id = db.get_receipts_batch(
        [str(r.get("receipt_id") or "") for r in waiting],
        with_lines=True,
        line_columns="receipt_id,line_no,bcode,descr,status,qty,bill_qty,received_qty,free_qty,quarantine_qty",
    )
    out: list[dict[str, Any]] = []
    for r in waiting:
        rid = str(r.get("receipt_id") or "")
        full = full_by_id.get(rid)
        if not full:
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
