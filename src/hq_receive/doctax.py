"""Service 2 — DO → Tax Invoice matching + unified follow-up queue.

A delivery note (ใบส่งของ, รอใบกำกับ) posts stock once. The later tax
invoice is matched in the overlay only — it never re-posts stock/AP.
Amounts: variance → รอจัดการ review before any adjustment.
"""
from __future__ import annotations

from typing import Any

from src.hq_receive import db, db_v2
from src.hq_receive.guards import HqReceiveError


def _remaining_for_receipt(receipt_id: str) -> float:
    """Uninvoiced net balance on a DO receipt (net - allocated)."""
    try:
        receipt = db.get_receipt(receipt_id)
        net = float(receipt.get("net") or 0)
    except HqReceiveError:
        return 0.0
    allocated = sum(float(a.get("allocated_net") or 0) for a in db_v2.list_tax_allocations(receipt_id=receipt_id))
    return round(max(0.0, net - allocated), 2)


def create_tax_invoice(*, vendor_acctno: str, tax_inv_no: str, tax_inv_date: str | None,
                       received_date: str | None, doc_base: float, doc_vat: float, doc_net: float,
                       receipt_ids: list[str], proof_paths: list[str] | None = None,
                       actor: str = "", tax_month: str | None = None) -> dict[str, Any]:
    no = (tax_inv_no or "").strip()
    if not no:
        raise HqReceiveError("missing_tax_inv", "กรอกเลขที่ใบกำกับภาษี")
    if not receipt_ids:
        raise HqReceiveError("missing_receipts", "เลือกใบส่งของที่จะจับคู่ อย่างน้อย 1 ใบ")
    # Allocate proportionally to remaining balances across chosen DOs.
    total_remaining = sum(_remaining_for_receipt(r) for r in receipt_ids)
    if total_remaining <= 0:
        raise HqReceiveError("nothing_to_allocate", "ใบส่งของที่เลือกไม่มียอดค้างให้จับคู่")
    doc = db_v2.save_tax_invoice_doc({
        "vendor_acctno": vendor_acctno,
        "tax_inv_no": no,
        "tax_inv_date": tax_inv_date,
        "received_date": received_date,
        "tax_month": tax_month,
        "doc_base": float(doc_base or 0),
        "doc_vat": float(doc_vat or 0),
        "doc_net": float(doc_net or 0),
        "proof_paths": proof_paths or [],
        "status": "matched",
        "created_by": actor,
    })
    alloc_net = float(doc_net or 0)
    # Guard against over-allocation beyond DO remaining → variance review flag.
    variance = abs(alloc_net - total_remaining) > 0.005
    if variance:
        db_v2.save_follow_up({
            "kind": "amount_variance",
            "receipt_id": receipt_ids[0],
            "status": "open",
            "payload": {"tax_inv_no": no, "tax_net": alloc_net, "do_remaining": total_remaining,
                        "receipt_ids": receipt_ids},
            "created_by": actor,
        })
    for rid in receipt_ids:
        remaining = _remaining_for_receipt(rid)
        share = alloc_net * (remaining / total_remaining) if total_remaining else alloc_net
        share = round(share, 2)
        db_v2.save_tax_allocation({
            "tax_doc_id": doc["tax_doc_id"],
            "receipt_id": rid,
            "allocated_base": 0.0,
            "allocated_vat": 0.0,
            "allocated_net": share,
            "created_by": actor,
        })
    doc["variance"] = variance
    doc["allocations"] = db_v2.list_tax_allocations(tax_doc_id=doc["tax_doc_id"])
    return doc


def list_tax_docs(*, vendor_acctno: str = "") -> dict[str, Any]:
    docs = db_v2.list_tax_invoice_docs(vendor_acctno=vendor_acctno)
    return {"tax_docs": docs, "count": len(docs)}


def open_do_payload(*, vendor_acctno: str = "") -> dict[str, Any]:
    """Confirmed DO receipts with remaining uninvoiced balance."""
    out = []
    for r in db.list_history(limit=100):
        if str(r.get("status") or "") != "confirmed":
            continue
        if vendor_acctno and str(r.get("vendor_acctno") or "") != vendor_acctno:
            continue
        try:
            full = db.get_receipt(str(r.get("receipt_id")))
        except HqReceiveError:
            continue
        if str(full.get("doc_type") or "tax_invoice") != "delivery_note":
            continue
        remaining = _remaining_for_receipt(str(r.get("receipt_id")))
        out.append({
            "receipt_id": r.get("receipt_id"),
            "short_id": r.get("short_id"),
            "pimas_billno": r.get("pimas_billno"),
            "net": r.get("net"),
            "remaining_net": remaining,
        })
    return {"do_receipts": out}


def queue_payload(*, status: str = "open") -> dict[str, Any]:
    """Unified รอจัดการ: follow_ups + CN awaiting + tx-invoice variance + anomalies."""
    items = db_v2.list_follow_ups(status=status)
    # Surface CN awaiting vendor doc as queue items too.
    cn_ids: set[str] = set()
    for cn in db.list_credit_notes(status="awaiting_vendor_doc", limit=50):
        cn_ids.add(str(cn.get("credit_note_id") or ""))
        items.append({"kind": "credit_note", "id": cn.get("credit_note_id"), "status": "open",
                      "payload": {"cn_billno": cn.get("cn_billno"), "is_vat": cn.get("is_vat"),
                                  "aftertax": cn.get("aftertax"),
                                  "source_pimas_billno": cn.get("source_pimas_billno"),
                                  "vendor": cn.get("vendor_name") or cn.get("vendor_acctno")},
                      "created_at": cn.get("created_at")})
    # A follow-up already linked to a listed credit note is the same job — show once.
    items = [
        it for it in items
        if it.get("kind") == "credit_note"
        or not it.get("credit_note_id")
        or str(it.get("credit_note_id")) not in cn_ids
    ]
    for d in db.list_discrepancies(status="open", limit=50):
        items.append({"kind": "discrepancy", "id": d.get("discrepancy_id"), "status": "open",
                      "payload": {"bcode": d.get("bcode"), "kind": d.get("kind"), "detail": d.get("detail")},
                      "created_at": d.get("created_at")})
    # Pending tax invoices: confirmed DO receipts with remaining > 0.
    for r in db.list_history(limit=100):
        if str(r.get("status") or "") != "confirmed":
            continue
        try:
            full = db.get_receipt(str(r.get("receipt_id")))
        except HqReceiveError:
            continue
        if str(full.get("doc_type") or "tax_invoice") == "delivery_note":
            remaining = _remaining_for_receipt(str(r.get("receipt_id")))
            if remaining > 0.005:
                items.append({"kind": "pending_tax_inv", "id": str(r.get("receipt_id")), "status": "open",
                              "payload": {"short_id": r.get("short_id"), "remaining_net": remaining,
                                          "vendor_acctno": full.get("vendor_acctno") or r.get("vendor_acctno"),
                                          "vendor_name": r.get("vendor_name"),
                                          "pimas_billno": r.get("pimas_billno")},
                              "created_at": full.get("updated_at")})
    # Never list the same job twice (same kind + id).
    seen: set[tuple[str, str]] = set()
    unique: list[dict[str, Any]] = []
    for it in items:
        key = (str(it.get("kind") or ""), str(it.get("id") or ""))
        if key[1] and key in seen:
            continue
        seen.add(key)
        unique.append(it)
    return {"queue": unique, "count": len(unique)}


def resolve_follow_up(fid: str, *, actor: str) -> dict[str, Any]:
    return db_v2.resolve_follow_up(fid, actor=actor)
