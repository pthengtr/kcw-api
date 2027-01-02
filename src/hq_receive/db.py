from __future__ import annotations

import logging
import uuid
from datetime import datetime, timezone
from functools import lru_cache
from typing import Any

from supabase import Client, create_client

from src.hq_receive.config import get_hq_receive_settings
from src.hq_receive.guards import HqReceiveError

logger = logging.getLogger(__name__)

SCHEMA = "hq_receive"

# Process-local fallback when Supabase schema is not applied yet.
_MEMORY: dict[str, dict[str, Any]] = {}
_MEMORY_EXTRACTIONS: dict[str, dict[str, Any]] = {}
_MEMORY_DISCREPANCIES: list[dict[str, Any]] = []
_MEMORY_PRINT_JOBS: list[dict[str, Any]] = []
_MEMORY_CREDIT_NOTES: dict[str, dict[str, Any]] = {}
_MEMORY_CLAIMS: dict[str, dict[str, Any]] = {}


@lru_cache
def get_hq_receive_supabase_client() -> Client:
    settings = get_hq_receive_settings()
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HqReceiveError("supabase_missing", "ยังไม่ได้ตั้ง Supabase สำหรับรับสินค้าเข้า")
    return create_client(settings.supabase_url, settings.supabase_service_role_key)


def _table(client: Client, name: str):
    return client.schema(SCHEMA).from_(name)


def _rows(resp) -> list[dict[str, Any]]:
    return [dict(row) for row in (resp.data or [])]


def _first(resp) -> dict[str, Any]:
    data = resp.data
    if isinstance(data, list):
        return dict(data[0]) if data else {}
    if isinstance(data, dict):
        return dict(data)
    return {}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _use_memory() -> bool:
    try:
        client = get_hq_receive_supabase_client()
        _table(client, "receipts").select("receipt_id").limit(1).execute()
        return False
    except Exception:
        return True


def create_receipt(payload: dict[str, Any]) -> dict[str, Any]:
    receipt_id = str(uuid.uuid4())
    status = str(payload.get("status") or "draft").strip() or "draft"
    row = {
        "receipt_id": receipt_id,
        "short_id": payload.get("short_id") or receipt_id[:8].upper(),
        "status": status,
        "vendor_acctno": payload.get("vendor_acctno") or "",
        "vendor_name": payload.get("vendor_name"),
        "vendor_billno": payload.get("vendor_billno") or "",
        "vendor_bill_date": payload.get("vendor_bill_date"),
        "receive_date": payload.get("receive_date"),
        "pay_method": payload.get("pay_method") or "credit",
        "receiver": payload.get("receiver") or "",
        "po_docnos": payload.get("po_docnos") or [],
        "kcw_billno": payload.get("kcw_billno"),
        "pimas_billno": payload.get("pimas_billno"),
        "subtotal": float(payload.get("subtotal") or 0),
        "discount": float(payload.get("discount") or 0),
        "vat": float(payload.get("vat") or 0),
        "net": float(payload.get("net") or 0),
        "lines": payload.get("lines") or [],
        "notes": payload.get("notes"),
        "extraction_id": payload.get("extraction_id"),
        "doc_type": payload.get("doc_type") or "tax_invoice",
        "doc_no": payload.get("doc_no"),
        "doc_date": payload.get("doc_date"),
        "vat_mode": payload.get("vat_mode") or "inclusive",
        "calc_mode": payload.get("calc_mode") or "reverse",
        "header_discount_type": payload.get("header_discount_type") or "baht",
        "header_discount_value": float(payload.get("header_discount_value", payload.get("discount", 0)) or 0),
        "rounding_adj": float(payload.get("rounding_adj") or 0),
        "bill_net": payload.get("bill_net"),
        "net_adjust": float(payload.get("net_adjust") or 0),
        "created_by": payload.get("created_by"),
        "updated_by": payload.get("updated_by"),
        "created_at": _now(),
        "updated_at": _now(),
        "confirmed_at": payload.get("confirmed_at") if status == "confirmed" else None,
    }
    if status == "confirmed" and not row["confirmed_at"]:
        row["confirmed_at"] = _now()
    # Extra column (migration 20261209100000): only sent for multi-step discounts
    # so single-discount bills keep working before the migration is applied.
    if payload.get("header_discounts"):
        row["header_discounts"] = payload["header_discounts"]
    if _use_memory():
        # Same numbering Supabase gives (line_no = position × 10).
        row["lines"] = [{**ln, "line_no": i * 10} for i, ln in enumerate(row["lines"], start=1)]
        _MEMORY[receipt_id] = row
        row = dict(row)
        row["_storage"] = "memory"
        return row

    inserted_id = None
    try:
        client = get_hq_receive_supabase_client()
        lines = row.pop("lines")
        inserted = _first(_table(client, "receipts").insert(row).execute())
        if not inserted or not inserted.get("receipt_id"):
            raise HqReceiveError(
                "supabase_write_failed",
                "บันทึกใบรับสินค้าลงฐานข้อมูลใหม่ไม่สำเร็จ",
            )
        inserted_id = inserted["receipt_id"]
        line_rows = []
        for i, line in enumerate(lines, start=1):
            line_rows.append(_line_row(inserted_id, i * 10, line))
        if line_rows:
            _table(client, "lines").insert(line_rows).execute()
        inserted["lines"] = line_rows
        inserted["_storage"] = "supabase"
        return inserted
    except HqReceiveError:
        raise
    except Exception as exc:
        logger.exception("Failed to create hq_receive receipt in Supabase")
        if inserted_id:
            try:
                _table(client, "receipts").delete().eq("receipt_id", inserted_id).execute()
            except Exception:
                pass
        raw = str(exc)
        low = raw.lower()
        # Postgres 23505 / PostgREST unique on (vendor_acctno, vendor_billno).
        if (
            "23505" in raw
            or "duplicate key" in low
            or "unique" in low
            or "hq_receive_receipts_vendor_bill_uq" in low
        ):
            vb = str(row.get("vendor_billno") or "").strip()
            raise HqReceiveError(
                "duplicate_vendor_bill",
                f"บิลเจ้าหนี้ {vb or '-'} มีในระบบรับเข้าแล้ว",
            ) from exc
        raise HqReceiveError(
            "supabase_write_failed",
            f"บันทึกใบรับสินค้าลงฐานข้อมูลใหม่ไม่สำเร็จ: {exc}",
        ) from exc


def _line_row(receipt_id: str, line_no: int, line: dict[str, Any]) -> dict[str, Any]:
    bill_qty = line.get("bill_qty")
    received_qty = line.get("received_qty")
    qty = float(line.get("qty") or 0)
    row = {
        "receipt_id": receipt_id,
        "line_no": line_no,
        "iclow_id": line.get("iclow_id"),
        "bcode": line.get("bcode") or "",
        "descr": line.get("descr"),
        "qty": qty,
        "bill_qty": float(bill_qty) if bill_qty is not None else qty,
        "received_qty": float(received_qty) if received_qty is not None else qty,
        "free_qty": float(line.get("free_qty") or 0),
        "entry_total_inc_vat": line.get("entry_total_inc_vat"),
        "entry_total_ex_vat": line.get("entry_total_ex_vat"),
        "unit_cost_4dp": line.get("unit_cost_4dp"),
        "line_discount_type": line.get("line_discount_type"),
        "line_discount_value": line.get("line_discount_value"),
        "line_base_2dp": line.get("line_base_2dp"),
        "line_vat_2dp": line.get("line_vat_2dp"),
        "quarantine_qty": float(line.get("quarantine_qty") or 0),
        "po_close_remaining": bool(line.get("po_close_remaining")),
        "is_free_separate": bool(line.get("is_free_separate")),
        "variance_action": line.get("variance_action"),
        "ui": line.get("ui"),
        "cost": float(line.get("cost") or 0),
        "discount": float(line.get("discount") or 0),
        "amount": float(line.get("amount") or 0),
        "po_docno": line.get("po_docno") or line.get("hq_po_docno"),
        "status": line.get("status") or "ok",
        "hold_reason": line.get("hold_reason"),
    }
    # Multi-step line discount as keyed ("1+0.50"); only sent when used so
    # bills without it keep working before the column exists.
    if line.get("line_discount_text"):
        row["line_discount_text"] = str(line["line_discount_text"])
    # Pack MTP (UI2); only sent when > 1 so UI1-only bills work before migration.
    try:
        mtp = float(line.get("mtp") or 0)
    except (TypeError, ValueError):
        mtp = 0.0
    if mtp > 1:
        row["mtp"] = mtp
    return row


# Overlay key-in may edit true drafts and soft-unlocked posted bills.
EDITABLE_STATUSES = frozenset({"draft", "editing"})


def _not_draft(status: str) -> HqReceiveError:
    if status == "canceled":
        return HqReceiveError("not_draft", "บิลนี้ถูกยกเลิกแล้ว แก้ไขไม่ได้")
    if status == "editing":
        return HqReceiveError("not_draft", "บิลนี้กำลังปลดล็อกแก้ไข — รีเฟรชแล้วลองใหม่")
    return HqReceiveError("not_draft", "ใบรับนี้ยืนยันแล้ว แก้ไขไม่ได้")


def update_receipt(receipt_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    rid = str(receipt_id or "").strip()
    if not rid:
        raise HqReceiveError("missing_id", "ไม่พบรหัสใบรับ")

    if _use_memory() or rid in _MEMORY:
        row = _MEMORY.get(rid)
        if not row:
            raise HqReceiveError("not_found", "ไม่พบใบรับสินค้า")
        if row.get("status") not in EDITABLE_STATUSES:
            raise _not_draft(str(row.get("status") or ""))
        for key in (
            "vendor_acctno",
            "vendor_name",
            "vendor_billno",
            "vendor_bill_date",
            "receive_date",
            "pay_method",
            "receiver",
            "po_docnos",
            "subtotal",
            "discount",
            "vat",
            "net",
            "lines",
            "notes",
            "extraction_id",
            "doc_type",
            "doc_no",
            "doc_date",
            "vat_mode",
            "calc_mode",
            "header_discount_type",
            "header_discount_value",
            "header_discounts",
            "rounding_adj",
            "bill_net",
            "net_adjust",
            "updated_by",
        ):
            if key in payload:
                row[key] = payload[key]
        if "lines" in payload:
            row["lines"] = [
                {**ln, "line_no": i * 10} for i, ln in enumerate(payload.get("lines") or [], start=1)
            ]
        row["updated_at"] = _now()
        _MEMORY[rid] = row
        out = dict(row)
        out["_storage"] = "memory"
        return out

    client = get_hq_receive_supabase_client()
    existing = _first(
        _table(client, "receipts").select("*").eq("receipt_id", rid).limit(1).execute()
    )
    if not existing:
        raise HqReceiveError("not_found", "ไม่พบใบรับสินค้า")
    if existing.get("status") not in EDITABLE_STATUSES:
        raise _not_draft(str(existing.get("status") or ""))

    patch = {k: payload[k] for k in (
        "vendor_acctno",
        "vendor_name",
        "vendor_billno",
        "vendor_bill_date",
        "receive_date",
        "pay_method",
        "receiver",
        "po_docnos",
        "subtotal",
        "discount",
        "vat",
        "net",
        "notes",
        "extraction_id",
        "doc_type",
        "doc_no",
        "doc_date",
        "vat_mode",
        "calc_mode",
        "header_discount_type",
        "header_discount_value",
        "rounding_adj",
        "bill_net",
        "net_adjust",
        "updated_by",
    ) if k in payload}
    if payload.get("header_discounts") or (
        "header_discounts" in payload and existing.get("header_discounts")
    ):
        patch["header_discounts"] = payload.get("header_discounts")
    patch["updated_at"] = _now()
    updated = _first(
        _table(client, "receipts").update(patch).eq("receipt_id", rid).execute()
    )
    if "lines" in payload:
        _table(client, "lines").delete().eq("receipt_id", rid).execute()
        line_rows = []
        for i, line in enumerate(payload.get("lines") or [], start=1):
            line_rows.append(_line_row(rid, i * 10, line))
        if line_rows:
            _table(client, "lines").insert(line_rows).execute()
        updated["lines"] = line_rows
    else:
        updated["lines"] = _rows(
            _table(client, "lines").select("*").eq("receipt_id", rid).order("line_no").execute()
        )
    updated["_storage"] = "supabase"
    return updated


def get_receipt(receipt_id: str) -> dict[str, Any]:
    rid = str(receipt_id or "").strip()
    if rid in _MEMORY:
        out = dict(_MEMORY[rid])
        out["_storage"] = "memory"
        return out
    if _use_memory():
        raise HqReceiveError("not_found", "ไม่พบใบรับสินค้า")
    client = get_hq_receive_supabase_client()
    row = _first(
        _table(client, "receipts").select("*").eq("receipt_id", rid).limit(1).execute()
    )
    if not row:
        raise HqReceiveError("not_found", "ไม่พบใบรับสินค้า")
    row["lines"] = _rows(
        _table(client, "lines").select("*").eq("receipt_id", rid).order("line_no").execute()
    )
    row["_storage"] = "supabase"
    return row


def mark_confirmed(
    receipt_id: str,
    *,
    kcw_billno: str,
    pimas_billno: str,
    actor: str,
    dry_run: bool,
    vendor_billno: str | None = None,
) -> dict[str, Any]:
    rid = str(receipt_id or "").strip()
    # Dry-run keeps draft so the operator can confirm again after enabling writes.
    status = "draft" if dry_run else "confirmed"
    if rid in _MEMORY or _use_memory():
        row = _MEMORY.get(rid)
        if not row:
            raise HqReceiveError("not_found", "ไม่พบใบรับสินค้า")
        row["status"] = status
        if vendor_billno is not None:
            row["vendor_billno"] = vendor_billno
            row["doc_no"] = vendor_billno
        if not dry_run:
            row["kcw_billno"] = kcw_billno
            row["pimas_billno"] = pimas_billno
            row["confirmed_at"] = _now()
        row["updated_by"] = actor
        row["updated_at"] = _now()
        row["last_dry_run_at"] = _now() if dry_run else row.get("last_dry_run_at")
        _MEMORY[rid] = row
        out = dict(row)
        out["_storage"] = "memory"
        out["_dry_run"] = dry_run
        return out

    client = get_hq_receive_supabase_client()
    patch: dict[str, Any] = {
        "status": status,
        "updated_by": actor,
        "updated_at": _now(),
    }
    if vendor_billno is not None:
        patch["vendor_billno"] = vendor_billno
        patch["doc_no"] = vendor_billno
    if not dry_run:
        patch.update(
            {
                "kcw_billno": kcw_billno,
                "pimas_billno": pimas_billno,
                "confirmed_at": _now(),
            }
        )
    updated = _first(
        _table(client, "receipts")
        .update(patch)
        .eq("receipt_id", rid)
        .execute()
    )
    if not updated:
        raise HqReceiveError(
            "supabase_write_failed",
            f"ไม่พบใบรับสินค้า {rid} ในฐานข้อมูลใหม่ระหว่างอัปเดตสถานะยืนยัน",
        )
    updated["lines"] = _rows(
        _table(client, "lines").select("*").eq("receipt_id", rid).order("line_no").execute()
    )
    updated["_storage"] = "supabase"
    updated["_dry_run"] = dry_run
    return updated


CANCELABLE_STATUSES = ("draft", "dry_run")


def _not_cancelable(status: str) -> HqReceiveError:
    if status == "canceled":
        return HqReceiveError("already_canceled", "บิลนี้ถูกยกเลิกแล้ว")
    if status == "editing":
        return HqReceiveError(
            "not_cancelable",
            "ยกเลิกไม่ได้ — บิลนี้ปลดล็อกแก้ไขอยู่ (ใช้ล็อกกลับ หรือบันทึกการแก้ไข)",
        )
    return HqReceiveError(
        "not_cancelable", "ยกเลิกไม่ได้ — บิลนี้ยืนยันรับเข้าแล้วหรือกำลังยืนยันอยู่"
    )


def cancel_receipt(receipt_id: str, *, actor: str) -> dict[str, Any]:
    """Mark a not-yet-confirmed receipt as canceled (status only).

    Never touches PARTS9 (stock / PO / cost / AP) or products created while keying.
    """
    rid = str(receipt_id or "").strip()
    if not rid:
        raise HqReceiveError("missing_id", "ไม่พบรหัสใบรับ")

    if rid in _MEMORY or _use_memory():
        row = _MEMORY.get(rid)
        if not row:
            raise HqReceiveError("not_found", "ไม่พบใบรับสินค้า")
        if row.get("status") not in CANCELABLE_STATUSES:
            raise _not_cancelable(str(row.get("status") or ""))
        row["status"] = "canceled"
        row["updated_by"] = actor
        row["updated_at"] = _now()
        _MEMORY[rid] = row
        out = dict(row)
        out["_storage"] = "memory"
        return out

    client = get_hq_receive_supabase_client()
    # Optimistic guard: only unconfirmed rows transition (races with confirm).
    updated = _first(
        _table(client, "receipts")
        .update({"status": "canceled", "updated_by": actor, "updated_at": _now()})
        .eq("receipt_id", rid)
        .in_("status", list(CANCELABLE_STATUSES))
        .execute()
    )
    if not updated:
        existing = _first(
            _table(client, "receipts").select("status").eq("receipt_id", rid).limit(1).execute()
        )
        if not existing:
            raise HqReceiveError("not_found", "ไม่พบใบรับสินค้า")
        raise _not_cancelable(str(existing.get("status") or ""))
    updated["lines"] = _rows(
        _table(client, "lines").select("*").eq("receipt_id", rid).order("line_no").execute()
    )
    updated["_storage"] = "supabase"
    return updated


_HISTORY_STATUS_LABELS = {
    "draft": "ร่าง",
    "dry_run": "ร่าง (ทดสอบ)",
    "editing": "ปลดล็อกแก้ไข",
    "confirming": "กำลังยืนยัน",
    "confirmed": "รับเข้าแล้ว",
    "canceled": "ยกเลิก",
}

# Display/search labels for overlay doc_type (history status chip uses delivery_note).
_HISTORY_DOC_TYPE_LABELS = {
    "delivery_note": "รอใบกำกับภาษี",
    "tax_invoice": "บิล VAT",
    "non_vat": "บิลไม่มี VAT",
    "claim_receive": "รับของเคลม",
}

CLAIM_RECEIVE_DOC_TYPE = "claim_receive"


def is_claim_receive_receipt(row: dict[str, Any] | None) -> bool:
    """Overlay receipt created only for barcode/putaway after KCDN claim receive."""
    if not row:
        return False
    return str(row.get("doc_type") or "").strip().lower() == CLAIM_RECEIVE_DOC_TYPE


def sync_claim_receive_vendor_labels(
    receipt_id: str,
    *,
    vendor_dn_no: str,
    vendor_dn_date: str | None = None,
    pimas_billno: str | None = None,
    actor: str = "",
) -> dict[str, Any] | None:
    """Update display labels on a claim-receive overlay receipt after vendor DN fill.

    Never touches lines, stock, or claim outstanding — barcode/putaway linkage only.
    """
    rid = str(receipt_id or "").strip()
    note = str(vendor_dn_no or "").strip()
    if not rid or not note:
        return None
    row = None
    if rid in _MEMORY or _use_memory():
        row = _MEMORY.get(rid)
    else:
        try:
            client = get_hq_receive_supabase_client()
            row = _first(
                _table(client, "receipts").select("*").eq("receipt_id", rid).limit(1).execute()
            )
        except Exception:
            logger.exception("sync_claim_receive_vendor_labels load failed %s", rid)
            return None
    if not row or not is_claim_receive_receipt(row):
        return None
    if str(row.get("status") or "") != "confirmed":
        return None
    patch: dict[str, Any] = {
        "vendor_billno": note,
        "doc_no": note,
        "updated_by": actor or row.get("updated_by"),
        "updated_at": _now(),
    }
    new_pimas = str(pimas_billno or note).strip()
    if new_pimas:
        patch["pimas_billno"] = new_pimas
    if vendor_dn_date:
        patch["vendor_bill_date"] = vendor_dn_date
        patch["doc_date"] = vendor_dn_date
    row.update(patch)
    if rid in _MEMORY or _use_memory() or row.get("_storage") == "memory":
        _MEMORY[rid] = row
        out = dict(row)
        out["_storage"] = "memory"
        return out
    try:
        client = get_hq_receive_supabase_client()
        updated = _first(
            _table(client, "receipts").update(patch).eq("receipt_id", rid).execute()
        )
        full = {**(updated or row), "_storage": "supabase"}
        if "lines" not in full:
            lines = _rows(
                _table(client, "lines").select("*").eq("receipt_id", rid).order("line_no").execute()
            )
            full["lines"] = lines
        return full
    except Exception:
        logger.exception("sync_claim_receive_vendor_labels write failed %s", rid)
        return None


# pay_method comes from the overlay row so an amended value wins over any older PARTS9 copy.
_HISTORY_LIST_COLS = (
    "receipt_id,short_id,status,vendor_acctno,vendor_name,vendor_billno,"
    "kcw_billno,pimas_billno,receive_date,net,pay_method,doc_type,confirmed_at,updated_at,extraction_id"
)


def history_display_status(row: dict[str, Any]) -> str:
    """Thai status for history list/detail. Confirmed DO → รอใบกำกับภาษี."""
    status = str(row.get("status") or "")
    doc_type = str(row.get("doc_type") or "tax_invoice")
    if status in {"confirmed", "editing"} and doc_type == "delivery_note":
        return "รอใบกำกับภาษี"
    if status in {"confirmed", "editing"} and doc_type == CLAIM_RECEIVE_DOC_TYPE:
        return "รับของเคลม"
    return _HISTORY_STATUS_LABELS.get(status, status or "-")


def _history_search_needle(q: str) -> str:
    # Strip PostgREST ``or`` / like metacharacters so a typed bill no cannot break the filter.
    return (
        (q or "")
        .strip()
        .replace("%", "")
        .replace("_", "")
        .replace("*", "")
        .replace(",", " ")
        .replace("(", " ")
        .replace(")", " ")
        .strip()
    )


def _history_row_matches(row: dict[str, Any], needle: str) -> bool:
    n = (needle or "").strip().lower()
    if not n:
        return True
    status = str(row.get("status") or "")
    doc_type = str(row.get("doc_type") or "")
    hay = " ".join(
        [
            str(row.get(k) or "")
            for k in (
                "vendor_billno",
                "kcw_billno",
                "pimas_billno",
                "vendor_acctno",
                "vendor_name",
                "status",
                "doc_type",
                "short_id",
                "receipt_id",
            )
        ]
        + [
            _HISTORY_STATUS_LABELS.get(status, ""),
            history_display_status(row),
            _HISTORY_DOC_TYPE_LABELS.get(doc_type, ""),
        ]
    ).lower()
    return n in hay


def _history_status_codes_for_needle(needle: str) -> list[str]:
    n = (needle or "").strip().lower()
    if not n:
        return []
    return [
        code
        for code, label in _HISTORY_STATUS_LABELS.items()
        if n in code.lower() or n in label.lower()
    ]


def _history_doc_types_for_needle(needle: str) -> list[str]:
    n = (needle or "").strip().lower()
    if not n:
        return []
    return [
        code
        for code, label in _HISTORY_DOC_TYPE_LABELS.items()
        if n in code.lower() or n in label.lower()
    ]


def _history_filter_parts(needle: str) -> list[str]:
    # PostgREST ``or`` + ``ilike`` on text columns only.
    # ``receipt_id`` is uuid — ``ilike`` yields Postgres 42883 (uuid ~~* unknown).
    parts = [
        f"vendor_billno.ilike.%{needle}%",
        f"kcw_billno.ilike.%{needle}%",
        f"pimas_billno.ilike.%{needle}%",
        f"vendor_acctno.ilike.%{needle}%",
        f"vendor_name.ilike.%{needle}%",
        f"short_id.ilike.%{needle}%",
        f"status.ilike.%{needle}%",
        f"doc_type.ilike.%{needle}%",
    ]
    try:
        parts.append(f"receipt_id.eq.{uuid.UUID(str(needle))}")
    except (ValueError, TypeError, AttributeError):
        pass
    for code in _history_status_codes_for_needle(needle):
        parts.append(f"status.eq.{code}")
    for code in _history_doc_types_for_needle(needle):
        parts.append(f"doc_type.eq.{code}")
    return parts


def _query_history(
    *, limit: int, offset: int = 0, q: str = "", with_count: bool = False
) -> tuple[list[dict[str, Any]], int]:
    """Newest-first history slice. When ``with_count``, ``total`` is the full match count."""
    limit = max(0, int(limit))
    offset = max(0, int(offset))
    needle = _history_search_needle(q)
    if _use_memory():
        rows = sorted(
            _MEMORY.values(),
            key=lambda r: r.get("updated_at") or "",
            reverse=True,
        )
        if needle:
            rows = [r for r in rows if _history_row_matches(r, needle)]
        total = len(rows)
        page = [{**r, "_storage": "memory"} for r in rows[offset : offset + limit]]
        return page, total

    client = get_hq_receive_supabase_client()
    select_kwargs: dict[str, Any] = {}
    if with_count:
        select_kwargs["count"] = "exact"
    query = (
        _table(client, "receipts")
        .select(_HISTORY_LIST_COLS, **select_kwargs)
        .order("updated_at", desc=True)
    )
    if needle:
        query = query.or_(",".join(_history_filter_parts(needle)))
    if limit <= 0:
        if with_count:
            resp = query.limit(0).execute()
            return [], int(resp.count or 0)
        return [], 0
    resp = query.range(offset, offset + limit - 1).execute()
    rows = _rows(resp)
    if with_count:
        return rows, int(resp.count if resp.count is not None else len(rows))
    return rows, len(rows)


def list_history(*, limit: int = 40, offset: int = 0, q: str = "") -> list[dict[str, Any]]:
    """Recent receipts for the history tab / backlog helpers.

    Default (no ``q``): newest ``limit`` rows from ``offset`` — keeps callers fast.
    With ``q``: search bill / vendor / status fields across the database (not just
    the recent window), still capped by ``limit``.
    """
    rows, _total = _query_history(limit=limit, offset=offset, q=q, with_count=False)
    return rows


def list_history_page(
    *, page: int = 1, page_size: int = 30, q: str = ""
) -> dict[str, Any]:
    """Paginated history for the UI: one page of rows + total matching count."""
    page = max(1, int(page or 1))
    page_size = max(1, min(int(page_size or 30), 100))
    offset = (page - 1) * page_size
    rows, total = _query_history(
        limit=page_size, offset=offset, q=q, with_count=True
    )
    return {
        "receipts": rows,
        "total": total,
        "page": page,
        "page_size": page_size,
    }


_DO_LIST_PAGE = 1000


def list_confirmed_delivery_notes(
    *, vendor_acctno: str = "", q: str = ""
) -> list[dict[str, Any]]:
    """Every confirmed ใบส่งของ, newest first. Pages past PostgREST max-rows.

    Queue / tax matching must not use the recent-history window: old DOs can
    still be waiting for a tax invoice after hundreds of newer receipts.
    """
    vendor = str(vendor_acctno or "").strip()
    needle = _history_search_needle(q)

    def _keep(row: dict[str, Any]) -> bool:
        if str(row.get("status") or "") != "confirmed":
            return False
        if str(row.get("doc_type") or "tax_invoice") != "delivery_note":
            return False
        if vendor and str(row.get("vendor_acctno") or "") != vendor:
            return False
        if needle and not _history_row_matches(row, needle):
            return False
        return True

    if _use_memory():
        rows = [
            {**r, "_storage": "memory"}
            for r in _MEMORY.values()
            if _keep(r)
        ]
        rows.sort(key=lambda r: r.get("updated_at") or "", reverse=True)
        return rows

    client = get_hq_receive_supabase_client()
    out: list[dict[str, Any]] = []
    start = 0
    while True:
        query = (
            _table(client, "receipts")
            .select(_HISTORY_LIST_COLS)
            .eq("status", "confirmed")
            .eq("doc_type", "delivery_note")
            .order("updated_at", desc=True)
        )
        if vendor:
            query = query.eq("vendor_acctno", vendor)
        if needle:
            query = query.or_(",".join(_history_filter_parts(needle)))
        page = _rows(query.range(start, start + _DO_LIST_PAGE - 1).execute())
        out.extend(page)
        if len(page) < _DO_LIST_PAGE:
            break
        start += _DO_LIST_PAGE
    return out


def _chunked(values: list[str], size: int = 80) -> list[list[str]]:
    return [values[i : i + size] for i in range(0, len(values), size)] if values else []


def get_receipts_batch(
    receipt_ids: list[str], *, with_lines: bool = True, line_columns: str | None = None
) -> dict[str, dict[str, Any]]:
    """Fetch many receipts in 1–2 queries (headers + optional lines). Keys by receipt_id."""
    ids = [str(r).strip() for r in receipt_ids if str(r or "").strip()]
    if not ids:
        return {}
    uniq = list(dict.fromkeys(ids))

    out: dict[str, dict[str, Any]] = {}
    missing: list[str] = []
    for rid in uniq:
        row = _MEMORY.get(rid)
        if not row:
            missing.append(rid)
            continue
        item = dict(row)
        if not with_lines:
            item = {k: v for k, v in item.items() if k != "lines"}
        elif "lines" not in item:
            item["lines"] = []
        item["_storage"] = "memory"
        out[rid] = item

    if _use_memory() or not missing:
        return out

    client = get_hq_receive_supabase_client()
    fetched_ids: list[str] = []
    for chunk in _chunked(missing):
        for row in _rows(
            _table(client, "receipts").select("*").in_("receipt_id", chunk).execute()
        ):
            rid = str(row.get("receipt_id") or "")
            if not rid:
                continue
            row["lines"] = []
            row["_storage"] = "supabase"
            out[rid] = row
            fetched_ids.append(rid)

    if with_lines and fetched_ids:
        cols = line_columns or "*"
        lines_by_rid: dict[str, list[dict[str, Any]]] = {rid: [] for rid in fetched_ids}
        for chunk in _chunked(fetched_ids):
            for ln in _rows(
                _table(client, "lines")
                .select(cols)
                .in_("receipt_id", chunk)
                .order("line_no")
                .execute()
            ):
                rid = str(ln.get("receipt_id") or "")
                if rid in lines_by_rid:
                    lines_by_rid[rid].append(ln)
        for rid, lines in lines_by_rid.items():
            out[rid]["lines"] = lines
    elif not with_lines:
        for rid in fetched_ids:
            out[rid].pop("lines", None)
    return out


def list_print_jobs_for_receipts(receipt_ids: list[str]) -> list[dict[str, Any]]:
    """All barcode print jobs for the given receipt ids (batched; no per-bill round-trips)."""
    ids = [str(r).strip() for r in receipt_ids if str(r or "").strip()]
    if not ids:
        return []
    uniq = list(dict.fromkeys(ids))
    mem = [dict(r) for r in _MEMORY_PRINT_JOBS if str(r.get("receipt_id") or "") in set(uniq)]
    if _use_memory():
        return mem
    try:
        client = get_hq_receive_supabase_client()
        rows: list[dict[str, Any]] = []
        for chunk in _chunked(uniq):
            rows.extend(
                _rows(
                    _table(client, "barcode_print_jobs")
                    .select("*")
                    .in_("receipt_id", chunk)
                    .order("created_at", desc=True)
                    .execute()
                )
            )
        return rows or mem
    except Exception:
        return mem


def save_extraction(row: dict[str, Any]) -> dict[str, Any]:
    eid = str(row.get("extraction_id") or uuid.uuid4())
    payload = {
        "extraction_id": eid,
        "vendor_acctno": row.get("vendor_acctno") or "",
        "file_name": row.get("file_name"),
        "content_type": row.get("content_type"),
        "file_sha256": row.get("file_sha256"),
        "raw_text": row.get("raw_text"),
        "structured": row.get("structured") or {},
        "confidence": row.get("confidence"),
        "created_by": row.get("created_by"),
        "created_at": row.get("created_at") or _now(),
    }
    lines = row.get("lines") or (payload["structured"].get("lines") if isinstance(payload["structured"], dict) else [])
    _MEMORY_EXTRACTIONS[eid] = {**row, **payload, "lines": lines}

    if _use_memory():
        out = dict(_MEMORY_EXTRACTIONS[eid])
        out["_storage"] = "memory"
        return out

    client = get_hq_receive_supabase_client()
    inserted = _first(_table(client, "invoice_extractions").insert(payload).execute())
    line_rows = []
    for i, line in enumerate(lines or [], start=1):
        line_rows.append(
            {
                "extraction_id": eid,
                "line_no": int(line.get("line_no") or i * 10),
                "raw_code": line.get("raw_code"),
                "raw_name": line.get("raw_name"),
                "brand": line.get("brand"),
                "model": line.get("model"),
                "qty": line.get("qty"),
                "ui": line.get("ui"),
                "cost": line.get("cost"),
                "discount": line.get("discount"),
                "amount": line.get("amount"),
                "confidence": line.get("confidence"),
            }
        )
    if line_rows:
        _table(client, "invoice_extraction_lines").insert(line_rows).execute()
    inserted["lines"] = line_rows
    inserted["structured"] = payload["structured"]
    inserted["_storage"] = "supabase"
    _MEMORY_EXTRACTIONS[eid] = inserted
    return inserted


def get_extraction(extraction_id: str) -> dict[str, Any]:
    eid = str(extraction_id or "").strip()
    if eid in _MEMORY_EXTRACTIONS:
        return dict(_MEMORY_EXTRACTIONS[eid])
    if _use_memory():
        raise HqReceiveError("not_found", "ไม่พบผลอ่านบิล")
    client = get_hq_receive_supabase_client()
    row = _first(
        _table(client, "invoice_extractions")
        .select("*")
        .eq("extraction_id", eid)
        .limit(1)
        .execute()
    )
    if not row:
        raise HqReceiveError("not_found", "ไม่พบผลอ่านบิล")
    lines = _rows(
        _table(client, "invoice_extraction_lines")
        .select("*")
        .eq("extraction_id", eid)
        .order("line_no")
        .execute()
    )
    row["lines"] = lines
    _MEMORY_EXTRACTIONS[eid] = row
    return row


def save_discrepancies(
    items: list[dict[str, Any]],
    *,
    receipt_id: str | None = None,
    extraction_id: str | None = None,
    actor: str = "",
) -> list[dict[str, Any]]:
    saved: list[dict[str, Any]] = []
    for item in items or []:
        row = {
            "discrepancy_id": str(uuid.uuid4()),
            "receipt_id": receipt_id,
            "extraction_id": extraction_id,
            "iclow_id": item.get("iclow_id"),
            "bcode": item.get("bcode"),
            "kind": item.get("kind") or "other",
            "detail": item.get("detail") or {},
            "status": item.get("status") or "open",
            "created_by": actor,
            "created_at": _now(),
        }
        _MEMORY_DISCREPANCIES.insert(0, row)
        saved.append(row)

    if _use_memory() or not saved:
        return saved

    try:
        client = get_hq_receive_supabase_client()
        _table(client, "discrepancies").insert(saved).execute()
    except Exception:
        for row in saved:
            row["_storage"] = "memory"
    return saved


def list_discrepancies(*, status: str = "open", limit: int = 80) -> list[dict[str, Any]]:
    st = (status or "").strip().lower()
    rows = list(_MEMORY_DISCREPANCIES)
    if st:
        rows = [r for r in rows if str(r.get("status") or "").lower() == st]
    if _use_memory():
        return rows[:limit]
    try:
        client = get_hq_receive_supabase_client()
        q = _table(client, "discrepancies").select("*").order("created_at", desc=True).limit(limit)
        if st:
            q = q.eq("status", st)
        db_rows = _rows(q.execute())
        if db_rows:
            return db_rows
    except Exception:
        pass
    return rows[:limit]


def save_print_job(job: dict[str, Any]) -> dict[str, Any]:
    row = {
        "job_id": job.get("job_id") or str(uuid.uuid4()),
        "receipt_id": job.get("receipt_id"),
        "pimas_billno": job.get("pimas_billno"),
        "printer_model": job.get("printer_model"),
        "printer_host": job.get("printer_host"),
        "action": job.get("action") or "download",
        "copies": int(job.get("copies") or 0),
        "lines": job.get("lines") or [],
        "created_by": job.get("created_by"),
        "created_at": job.get("created_at") or _now(),
    }
    _MEMORY_PRINT_JOBS.insert(0, row)
    if _use_memory():
        row["_storage"] = "memory"
        return row
    try:
        client = get_hq_receive_supabase_client()
        inserted = _first(_table(client, "barcode_print_jobs").insert(row).execute())
        inserted["_storage"] = "supabase"
        return inserted
    except Exception:
        row["_storage"] = "memory"
        return row


def list_print_jobs(*, receipt_id: str | None = None, limit: int = 40) -> list[dict[str, Any]]:
    rid = (receipt_id or "").strip()
    rows = list(_MEMORY_PRINT_JOBS)
    if rid:
        rows = [r for r in rows if str(r.get("receipt_id") or "") == rid]
    if _use_memory():
        return rows[:limit]
    try:
        client = get_hq_receive_supabase_client()
        q = (
            _table(client, "barcode_print_jobs")
            .select("*")
            .order("created_at", desc=True)
            .limit(limit)
        )
        if rid:
            q = q.eq("receipt_id", rid)
        db_rows = _rows(q.execute())
        if db_rows:
            return db_rows
    except Exception:
        pass
    return rows[:limit]


def find_active_credit_note_for_source(
    source_pimas_billno: str, *, kind: str | None = None
) -> dict[str, Any] | None:
    source = str(source_pimas_billno or "").strip()
    if not source:
        return None
    want_kind = (kind or "").strip().lower() or None

    def _memory_match() -> dict[str, Any] | None:
        for row in _MEMORY_CREDIT_NOTES.values():
            if (
                str(row.get("source_pimas_billno") or "").strip() == source
                and str(row.get("status") or "") != "canceled"
                and (
                    want_kind is None
                    or str(row.get("kind") or "shortfall").strip().lower() == want_kind
                )
            ):
                return dict(row)
        return None

    if _use_memory():
        return _memory_match()
    try:
        client = get_hq_receive_supabase_client()
        q = (
            _table(client, "credit_notes")
            .select("*")
            .eq("source_pimas_billno", source)
            .neq("status", "canceled")
            .limit(1)
        )
        if want_kind:
            q = q.eq("kind", want_kind)
        row = _first(q.execute())
        return row or None
    except Exception:
        return _memory_match()


def save_credit_note(row: dict[str, Any]) -> dict[str, Any]:
    source = str(row.get("source_pimas_billno") or "").strip()
    kind = str(row.get("kind") or "shortfall").strip().lower() or "shortfall"
    if kind not in {"shortfall", "return"}:
        kind = "shortfall"
    # One active shortfall CN per source BN; returns may stack.
    if kind == "shortfall":
        existing = find_active_credit_note_for_source(source, kind="shortfall")
        if existing:
            raise HqReceiveError(
                "credit_note_duplicate",
                f"มีใบลดหนี้ {existing.get('cn_billno')} สำหรับบิล {source} อยู่แล้ว",
            )
    cid = str(row.get("credit_note_id") or uuid.uuid4())
    payload = {
        "credit_note_id": cid,
        "receipt_id": row.get("receipt_id"),
        "source_pimas_billno": source,
        "cn_billno": str(row.get("cn_billno") or "").strip(),
        "vendor_acctno": row.get("vendor_acctno") or "",
        "vendor_name": row.get("vendor_name"),
        "is_vat": bool(row.get("is_vat")),
        "status": row.get("status") or "awaiting_vendor_doc",
        "vendor_cn_no": row.get("vendor_cn_no"),
        "vendor_cn_date": row.get("vendor_cn_date"),
        "beforetax": float(row.get("beforetax") or 0),
        "tax": float(row.get("tax") or 0),
        "aftertax": float(row.get("aftertax") or 0),
        "lines": row.get("lines") or [],
        "kind": kind,
        "reason": (str(row.get("reason") or "").strip() or None),
        "reopen_po": bool(row.get("reopen_po")),
        "created_by": row.get("created_by"),
        "updated_by": row.get("updated_by") or row.get("created_by"),
        "created_at": row.get("created_at") or _now(),
        "updated_at": row.get("updated_at") or _now(),
        "completed_at": row.get("completed_at"),
    }
    if payload["status"] == "completed" and not payload.get("completed_at"):
        payload["completed_at"] = _now()
    _MEMORY_CREDIT_NOTES[cid] = payload
    if _use_memory():
        out = dict(payload)
        out["_storage"] = "memory"
        return out
    try:
        client = get_hq_receive_supabase_client()
        inserted = _first(_table(client, "credit_notes").insert(payload).execute())
        if not inserted:
            raise HqReceiveError(
                "credit_note_persist",
                "บันทึกใบลดหนี้ไม่สำเร็จ — ลองใหม่อีกครั้ง",
            )
        inserted["_storage"] = "supabase"
        _MEMORY_CREDIT_NOTES[cid] = inserted
        return inserted
    except HqReceiveError:
        raise
    except Exception as exc:
        # Unique violation → treat as duplicate.
        msg = str(exc).lower()
        if "duplicate" in msg or "unique" in msg:
            raise HqReceiveError(
                "credit_note_duplicate",
                f"มีใบลดหนี้สำหรับบิล {source} อยู่แล้ว",
            ) from exc
        # Do not silently keep CN only in process memory — restart would hide
        # รอจัดการ view/print controls even though PARTS9 already has the bill.
        raise HqReceiveError(
            "credit_note_persist",
            "บันทึกใบลดหนี้ลงระบบไม่สำเร็จ — ตรวจ schema/การเชื่อมต่อแล้วลองใหม่",
        ) from exc


def list_credit_notes(
    *, status: str = "", kind: str = "", receipt_id: str = "", limit: int = 80
) -> list[dict[str, Any]]:
    st = (status or "").strip().lower()
    want_kind = (kind or "").strip().lower()
    rid = str(receipt_id or "").strip()
    rows = sorted(
        _MEMORY_CREDIT_NOTES.values(),
        key=lambda r: r.get("updated_at") or "",
        reverse=True,
    )
    if st:
        rows = [r for r in rows if str(r.get("status") or "").lower() == st]
    if want_kind:
        rows = [
            r
            for r in rows
            if str(r.get("kind") or "shortfall").strip().lower() == want_kind
        ]
    if rid:
        rows = [r for r in rows if str(r.get("receipt_id") or "") == rid]
    if _use_memory():
        return [{**r, "_storage": "memory"} for r in rows[:limit]]
    try:
        client = get_hq_receive_supabase_client()
        q = (
            _table(client, "credit_notes")
            .select("*")
            .order("updated_at", desc=True)
            .limit(limit)
        )
        if st:
            q = q.eq("status", st)
        if want_kind:
            q = q.eq("kind", want_kind)
        if rid:
            q = q.eq("receipt_id", rid)
        db_rows = _rows(q.execute())
        if db_rows:
            return db_rows
    except Exception:
        pass
    return [{**r, "_storage": "memory"} for r in rows[:limit]]


def returned_qty_by_line(receipt_id: str) -> dict[int, float]:
    """Sum post-confirm return CN qtys per receipt line_no (shortfall CNs excluded)."""
    out: dict[int, float] = {}
    for cn in list_credit_notes(receipt_id=str(receipt_id or ""), kind="return", limit=200):
        if str(cn.get("status") or "") == "canceled":
            continue
        for ln in cn.get("lines") or []:
            try:
                no = int(ln.get("line_no") or 0)
            except (TypeError, ValueError):
                no = 0
            if no <= 0:
                continue
            out[no] = round(out.get(no, 0.0) + float(ln.get("qty") or 0), 4)
    return out


def get_credit_note(credit_note_id: str) -> dict[str, Any]:
    cid = str(credit_note_id or "").strip()
    # Supabase is the source of truth. A process-memory hit used to relabel the
    # row as memory-only, so cancel updated RAM and left overlay status unchanged.
    if not _use_memory():
        try:
            client = get_hq_receive_supabase_client()
            row = _first(
                _table(client, "credit_notes")
                .select("*")
                .eq("credit_note_id", cid)
                .limit(1)
                .execute()
            )
        except Exception:
            row = {}
        if row:
            row["_storage"] = "supabase"
            _MEMORY_CREDIT_NOTES[cid] = row
            return dict(row)
        if cid not in _MEMORY_CREDIT_NOTES:
            raise HqReceiveError("not_found", "ไม่พบใบลดหนี้")
    if cid in _MEMORY_CREDIT_NOTES:
        out = dict(_MEMORY_CREDIT_NOTES[cid])
        out.setdefault("_storage", "memory")
        return out
    raise HqReceiveError("not_found", "ไม่พบใบลดหนี้")


def credit_note_settles_claim(cn: dict[str, Any]) -> bool:
    """True when this CN closed a claim without a second stock cut."""
    cn_billno = str(cn.get("cn_billno") or "").strip()
    rid = str(cn.get("receipt_id") or "").strip()
    if not cn_billno or not rid:
        return False
    for claim in list_claims(receipt_id=rid, limit=200):
        for rec in claim.get("receives") or []:
            if not isinstance(rec, dict):
                continue
            if str(rec.get("kind") or "") != "credit_note":
                continue
            if str(rec.get("cn_billno") or "").strip() == cn_billno:
                return True
    return False


def return_cn_can_convert_to_claim(cn: dict[str, Any]) -> bool:
    """Overlay gate for เปลี่ยนเป็นเคลม. PARTS9 paid/period checks run on submit."""
    if str(cn.get("kind") or "").strip().lower() != "return":
        return False
    if str(cn.get("status") or "").strip().lower() == "canceled":
        return False
    if str(cn.get("vendor_cn_no") or "").strip():
        return False
    if not str(cn.get("receipt_id") or "").strip():
        return False
    if not (cn.get("lines") or []):
        return False
    if credit_note_settles_claim(cn):
        return False
    return True


def credit_note_can_cancel(cn: dict[str, Any]) -> bool:
    """Overlay gate for ยกเลิกใบลดหนี้. PARTS9 paid/noted/period checks run on submit."""
    if str(cn.get("status") or "").strip().lower() == "canceled":
        return False
    if str(cn.get("vendor_cn_no") or "").strip():
        return False
    if not str(cn.get("cn_billno") or "").strip():
        return False
    if credit_note_settles_claim(cn):
        return False
    return True


def cancel_credit_note(
    credit_note_id: str, *, actor: str, reason: str = ""
) -> dict[str, Any]:
    """Mark an overlay credit note canceled. Does not touch PARTS9 or delete the row."""
    row = get_credit_note(credit_note_id)
    if str(row.get("status") or "") == "canceled":
        raise HqReceiveError("cn_canceled", "ใบลดหนี้นี้ยกเลิกแล้ว")
    now = _now()
    patch = {
        "status": "canceled",
        "cancel_reason": (str(reason or "").strip() or None),
        "canceled_by": actor,
        "canceled_at": now,
        "updated_by": actor,
        "updated_at": now,
    }
    if _use_memory():
        row.update(patch)
        _MEMORY_CREDIT_NOTES[str(row["credit_note_id"])] = row
        out = dict(row)
        out["_storage"] = "memory"
        return out
    try:
        client = get_hq_receive_supabase_client()
        updated = _first(
            _table(client, "credit_notes")
            .update(patch)
            .eq("credit_note_id", row["credit_note_id"])
            .execute()
        )
        if not updated:
            raise HqReceiveError(
                "credit_note_persist",
                "ยกเลิกใบลดหนี้ในระบบไม่สำเร็จ — ห้ามกดซ้ำ ให้แจ้งไอที",
            )
        updated["_storage"] = "supabase"
        _MEMORY_CREDIT_NOTES[str(updated["credit_note_id"])] = updated
        return updated
    except HqReceiveError:
        raise
    except Exception as exc:
        raise HqReceiveError(
            "credit_note_persist",
            "ยกเลิกใบลดหนี้ในระบบไม่สำเร็จ — ห้ามกดซ้ำ ให้แจ้งไอที",
        ) from exc


def credit_note_can_edit_vendor_doc(cn: dict[str, Any]) -> bool:
    """Overlay gate for แก้เลขที่ใบลดหนี้. PARTS9 paid/noted/period checks run on submit."""
    return str(cn.get("status") or "").strip().lower() != "canceled" and bool(
        str(cn.get("vendor_cn_no") or "").strip()
    )


def assert_credit_note_awaits_vendor_doc(cn: dict[str, Any]) -> None:
    """Gate for the first fill of the vendor CN number."""
    if str(cn.get("status") or "") == "canceled":
        raise HqReceiveError("cn_canceled", "ใบลดหนี้นี้ยกเลิกแล้ว")
    if str(cn.get("status") or "") == "completed" and cn.get("vendor_cn_no"):
        raise HqReceiveError(
            "cn_already_completed",
            f"กรอกเลขที่เจ้าหนี้แล้ว ({cn.get('vendor_cn_no')}) — "
            'ถ้าเลขผิดให้กด "แก้เลขที่ใบลดหนี้"',
        )


def correct_credit_note_vendor_doc(
    credit_note_id: str, patch: dict[str, Any], *, actor: str
) -> dict[str, Any]:
    """Save a corrected vendor CN number/date. Raises when it is not stored."""
    row = get_credit_note(credit_note_id)
    patch = {**patch, "updated_by": actor, "updated_at": _now()}
    if _use_memory():
        row.update(patch)
        _MEMORY_CREDIT_NOTES[str(row["credit_note_id"])] = row
        return {**row, "_storage": "memory"}
    updated = _first(
        _table(get_hq_receive_supabase_client(), "credit_notes")
        .update(patch)
        .eq("credit_note_id", row["credit_note_id"])
        .execute()
    )
    if not updated:
        raise HqReceiveError("credit_note_persist", "บันทึกเลขที่ใบลดหนี้ไม่สำเร็จ")
    updated["_storage"] = "supabase"
    _MEMORY_CREDIT_NOTES[str(updated["credit_note_id"])] = updated
    return dict(updated)


def complete_credit_note(
    credit_note_id: str,
    *,
    vendor_cn_no: str,
    vendor_cn_date: str | None,
    actor: str,
) -> dict[str, Any]:
    row = get_credit_note(credit_note_id)
    assert_credit_note_awaits_vendor_doc(row)
    patch = {
        "vendor_cn_no": str(vendor_cn_no or "").strip(),
        "vendor_cn_date": vendor_cn_date,
        "status": "completed",
        "completed_at": _now(),
        "updated_by": actor,
        "updated_at": _now(),
    }
    row.update(patch)
    _MEMORY_CREDIT_NOTES[str(row["credit_note_id"])] = row
    if row.get("_storage") == "memory" or _use_memory():
        out = dict(row)
        out["_storage"] = "memory"
        return out
    try:
        client = get_hq_receive_supabase_client()
        updated = _first(
            _table(client, "credit_notes")
            .update(patch)
            .eq("credit_note_id", row["credit_note_id"])
            .execute()
        )
        updated["_storage"] = "supabase"
        _MEMORY_CREDIT_NOTES[str(updated["credit_note_id"])] = updated
        return updated
    except Exception:
        out = dict(row)
        out["_storage"] = "memory"
        return out


def retarget_source_pimas_billno(old_billno: str, new_billno: str) -> dict[str, int]:
    """Point claims / credit notes at a renamed purchase PARTS9 BILLNO.

    Best-effort overlay sync after amend renames ``PIMAS.BILLNO``. Returns counts
    of rows updated in memory/Supabase (0 when nothing matched).
    """
    old_bn = str(old_billno or "").strip()
    new_bn = str(new_billno or "").strip()
    if not old_bn or not new_bn or old_bn.upper() == new_bn.upper():
        return {"claims": 0, "credit_notes": 0}

    claims_n = 0
    for cid, row in list(_MEMORY_CLAIMS.items()):
        if str(row.get("source_pimas_billno") or "").strip() == old_bn:
            row = dict(row)
            row["source_pimas_billno"] = new_bn
            row["updated_at"] = _now()
            _MEMORY_CLAIMS[cid] = row
            claims_n += 1

    cn_n = 0
    for cid, row in list(_MEMORY_CREDIT_NOTES.items()):
        if str(row.get("source_pimas_billno") or "").strip() == old_bn:
            row = dict(row)
            row["source_pimas_billno"] = new_bn
            row["updated_at"] = _now()
            _MEMORY_CREDIT_NOTES[cid] = row
            cn_n += 1

    if _use_memory():
        return {"claims": claims_n, "credit_notes": cn_n}

    try:
        client = get_hq_receive_supabase_client()
        claim_res = (
            _table(client, "claims")
            .update({"source_pimas_billno": new_bn, "updated_at": _now()})
            .eq("source_pimas_billno", old_bn)
            .execute()
        )
        cn_res = (
            _table(client, "credit_notes")
            .update({"source_pimas_billno": new_bn, "updated_at": _now()})
            .eq("source_pimas_billno", old_bn)
            .execute()
        )
        # Prefer live counts when PostgREST returns rows; keep memory tallies as floor.
        if isinstance(claim_res.data, list):
            claims_n = max(claims_n, len(claim_res.data))
        if isinstance(cn_res.data, list):
            cn_n = max(cn_n, len(cn_res.data))
    except Exception:
        logger.exception(
            "retarget_source_pimas_billno failed %s → %s", old_bn, new_bn
        )
    return {"claims": claims_n, "credit_notes": cn_n}


def claim_line_open_qty(ln: dict[str, Any]) -> float:
    """Claimed qty still waiting: claimed − replacement received − credited."""
    return max(
        0.0,
        round(
            float(ln.get("qty_claimed") or 0)
            - float(ln.get("qty_received") or 0)
            - float(ln.get("qty_credited") or 0),
            4,
        ),
    )


def _claim_status_from_lines(lines: list[dict[str, Any]]) -> str:
    claimed = 0.0
    settled = 0.0
    for ln in lines or []:
        claimed += float(ln.get("qty_claimed") or 0)
        settled += float(ln.get("qty_received") or 0) + float(ln.get("qty_credited") or 0)
    tol = 1e-9
    if claimed <= tol:
        return "closed"
    if settled <= tol:
        return "open"
    if settled + tol >= claimed:
        return "closed"
    return "partial"


def save_claim(row: dict[str, Any]) -> dict[str, Any]:
    """Persist a new warranty claim + lines (memory or Supabase)."""
    cid = str(row.get("claim_id") or uuid.uuid4())
    lines_in = list(row.get("lines") or [])
    if not lines_in:
        raise HqReceiveError("claim_empty", "ไม่มีรายการเคลม")
    line_rows: list[dict[str, Any]] = []
    for ln in lines_in:
        try:
            line_no = int(ln.get("line_no") or 0)
        except (TypeError, ValueError):
            line_no = 0
        qty = float(ln.get("qty_claimed") or ln.get("qty") or 0)
        if line_no <= 0 or qty <= 0:
            continue
        line_rows.append(
            {
                "claim_line_id": str(ln.get("claim_line_id") or uuid.uuid4()),
                "claim_id": cid,
                "line_no": line_no,
                "bcode": str(ln.get("bcode") or "").strip(),
                "descr": ln.get("descr"),
                "ui": ln.get("ui"),
                "mtp": ln.get("mtp"),
                "qty_claimed": round(qty, 4),
                "qty_received": round(float(ln.get("qty_received") or 0), 4),
                "qty_credited": round(float(ln.get("qty_credited") or 0), 4),
                "unit_cost": float(ln.get("unit_cost") or ln.get("cost") or 0),
                "iclow_id": ln.get("iclow_id"),
            }
        )
    if not line_rows:
        raise HqReceiveError("claim_empty", "ไม่มีรายการเคลม")
    status = str(row.get("status") or _claim_status_from_lines(line_rows))
    payload = {
        "claim_id": cid,
        "receipt_id": row.get("receipt_id"),
        "source_pimas_billno": str(row.get("source_pimas_billno") or "").strip(),
        "wn_billno": str(row.get("wn_billno") or "").strip(),
        "vendor_acctno": row.get("vendor_acctno") or "",
        "vendor_name": row.get("vendor_name"),
        "is_vat": bool(row.get("is_vat")),
        "status": status,
        "reason": (str(row.get("reason") or "").strip() or None),
        "receives": list(row.get("receives") or []),
        "created_by": row.get("created_by"),
        "updated_by": row.get("updated_by") or row.get("created_by"),
        "created_at": row.get("created_at") or _now(),
        "updated_at": row.get("updated_at") or _now(),
        "closed_at": row.get("closed_at"),
    }
    if payload["status"] == "closed" and not payload.get("closed_at"):
        payload["closed_at"] = _now()
    full = {**payload, "lines": line_rows}
    _MEMORY_CLAIMS[cid] = full
    if _use_memory():
        out = dict(full)
        out["_storage"] = "memory"
        return out
    try:
        client = get_hq_receive_supabase_client()
        header = {k: v for k, v in payload.items()}
        inserted = _first(_table(client, "claims").insert(header).execute())
        if not inserted:
            raise HqReceiveError("claim_persist", "บันทึกเคลมไม่สำเร็จ — ลองใหม่อีกครั้ง")
        for lr in line_rows:
            _table(client, "claim_lines").insert(lr).execute()
        full = {**inserted, "lines": line_rows, "_storage": "supabase"}
        _MEMORY_CLAIMS[cid] = full
        return full
    except HqReceiveError:
        raise
    except Exception as exc:
        raise HqReceiveError(
            "claim_persist",
            "บันทึกเคลมลงระบบไม่สำเร็จ — ตรวจ schema/การเชื่อมต่อแล้วลองใหม่",
        ) from exc


def get_claim(claim_id: str) -> dict[str, Any]:
    cid = str(claim_id or "").strip()
    if cid in _MEMORY_CLAIMS:
        out = dict(_MEMORY_CLAIMS[cid])
        out.setdefault("_storage", "memory")
        return out
    if _use_memory():
        raise HqReceiveError("not_found", "ไม่พบรายการเคลม")
    client = get_hq_receive_supabase_client()
    row = _first(
        _table(client, "claims").select("*").eq("claim_id", cid).limit(1).execute()
    )
    if not row:
        raise HqReceiveError("not_found", "ไม่พบรายการเคลม")
    lines = _rows(
        _table(client, "claim_lines")
        .select("*")
        .eq("claim_id", cid)
        .order("line_no")
        .execute()
    )
    full = {**row, "lines": lines, "_storage": "supabase"}
    _MEMORY_CLAIMS[cid] = full
    return full


def find_claim_by_wn_billno(wn_billno: str) -> dict[str, Any] | None:
    """Non-canceled claim that already owns this PARTS9 WN billno (if any)."""
    want = str(wn_billno or "").strip()
    if not want:
        return None
    want_u = want.upper()
    for row in _MEMORY_CLAIMS.values():
        if str(row.get("wn_billno") or "").strip().upper() != want_u:
            continue
        if str(row.get("status") or "") != "canceled":
            return dict(row)
    if _use_memory():
        return None
    try:
        client = get_hq_receive_supabase_client()
        row = _first(
            _table(client, "claims")
            .select("*")
            .eq("wn_billno", want)
            .neq("status", "canceled")
            .limit(1)
            .execute()
        )
        if not row:
            return None
        cid = str(row.get("claim_id") or "")
        lines = _rows(
            _table(client, "claim_lines")
            .select("*")
            .eq("claim_id", cid)
            .order("line_no")
            .execute()
        )
        full = {**row, "lines": lines, "_storage": "supabase"}
        _MEMORY_CLAIMS[cid] = full
        return full
    except Exception:
        return None


def find_credit_note_by_cn_billno(cn_billno: str) -> dict[str, Any] | None:
    """Credit note that already owns this PARTS9 CN billno (if any)."""
    want = str(cn_billno or "").strip()
    if not want:
        return None
    want_u = want.upper()
    for row in _MEMORY_CREDIT_NOTES.values():
        if str(row.get("cn_billno") or "").strip().upper() != want_u:
            continue
        if str(row.get("status") or "") != "canceled":
            return dict(row)
    if _use_memory():
        return None
    try:
        client = get_hq_receive_supabase_client()
        row = _first(
            _table(client, "credit_notes")
            .select("*")
            .eq("cn_billno", want)
            .neq("status", "canceled")
            .limit(1)
            .execute()
        )
        return row or None
    except Exception:
        return None


def list_claims(
    *,
    status: str = "",
    receipt_id: str = "",
    limit: int = 80,
) -> list[dict[str, Any]]:
    st = (status or "").strip().lower()
    statuses = {s.strip() for s in st.split(",") if s.strip()} if st else set()
    # Convenience: status=open means open + partial (still expecting goods).
    if statuses == {"open"}:
        statuses = {"open", "partial"}
    rid = str(receipt_id or "").strip()
    rows = sorted(
        _MEMORY_CLAIMS.values(),
        key=lambda r: r.get("updated_at") or "",
        reverse=True,
    )
    if statuses:
        rows = [r for r in rows if str(r.get("status") or "").lower() in statuses]
    if rid:
        rows = [r for r in rows if str(r.get("receipt_id") or "") == rid]
    if _use_memory():
        return [{**r, "_storage": "memory"} for r in rows[:limit]]
    try:
        client = get_hq_receive_supabase_client()
        q = (
            _table(client, "claims")
            .select("*")
            .order("updated_at", desc=True)
            .limit(limit)
        )
        if rid:
            q = q.eq("receipt_id", rid)
        db_rows = _rows(q.execute())
        out: list[dict[str, Any]] = []
        for row in db_rows:
            if statuses and str(row.get("status") or "").lower() not in statuses:
                continue
            cid = str(row.get("claim_id") or "")
            lines = _rows(
                _table(client, "claim_lines")
                .select("*")
                .eq("claim_id", cid)
                .order("line_no")
                .execute()
            )
            full = {**row, "lines": lines, "_storage": "supabase"}
            _MEMORY_CLAIMS[cid] = full
            out.append(full)
        if out or db_rows:
            return out[:limit]
    except Exception:
        pass
    return [{**r, "_storage": "memory"} for r in rows[:limit]]


def claimed_qty_by_line(receipt_id: str) -> dict[int, float]:
    """Sum still-claimed qty per receipt line_no across non-canceled claims.

    Qty already settled by a credit note is excluded here because that credit
    note is counted in ``returned_qty_by_line``. Counting both would hide the
    remaining returnable units on the purchase bill.
    """
    out: dict[int, float] = {}
    for claim in list_claims(receipt_id=str(receipt_id or ""), limit=200):
        if str(claim.get("status") or "") == "canceled":
            continue
        for ln in claim.get("lines") or []:
            try:
                no = int(ln.get("line_no") or 0)
            except (TypeError, ValueError):
                no = 0
            if no <= 0:
                continue
            still = max(
                0.0,
                round(
                    float(ln.get("qty_claimed") or 0) - float(ln.get("qty_credited") or 0),
                    4,
                ),
            )
            out[no] = round(out.get(no, 0.0) + still, 4)
    return out


def claim_open_qty_by_line(receipt_id: str) -> dict[int, float]:
    """Open (claimed − received) qty per line for open/partial claims."""
    out: dict[int, float] = {}
    for claim in list_claims(receipt_id=str(receipt_id or ""), status="open", limit=200):
        if str(claim.get("status") or "") == "canceled":
            continue
        for ln in claim.get("lines") or []:
            try:
                no = int(ln.get("line_no") or 0)
            except (TypeError, ValueError):
                no = 0
            if no <= 0:
                continue
            open_qty = claim_line_open_qty(ln)
            if open_qty <= 0:
                continue
            out[no] = round(out.get(no, 0.0) + open_qty, 4)
    return out


def set_claim_receive_vendor_dn(
    claim_id: str,
    *,
    dn_billno: str,
    vendor_dn_no: str,
    vendor_dn_date: str | None,
    actor: str,
) -> dict[str, Any]:
    """Store vendor DN number/date on an existing claim receive entry."""
    claim = get_claim(claim_id)
    internal = str(dn_billno or "").strip()
    note = str(vendor_dn_no or "").strip()
    if not internal:
        raise HqReceiveError("missing_dn", "ไม่พบเลข KCDN")
    if not note:
        raise HqReceiveError("missing_vendor_dn", "กรอกเลขที่ใบรับของเคลมจากเจ้าหนี้")
    receives = list(claim.get("receives") or [])
    found = False
    for rec in receives:
        if not isinstance(rec, dict):
            continue
        if str(rec.get("dn_billno") or "").strip() != internal:
            continue
        if str(rec.get("vendor_dn_no") or "").strip():
            raise HqReceiveError("dn_already_completed", "กรอกเลขที่เจ้าหนี้ของใบรับเคลมแล้ว")
        rec["vendor_dn_no"] = note
        rec["vendor_dn_date"] = vendor_dn_date
        rec["vendor_dn_by"] = actor
        rec["vendor_dn_at"] = _now()
        found = True
        break
    if not found:
        raise HqReceiveError("dn_not_on_claim", f"เคลมนี้ไม่มีใบรับ {internal}")
    patch = {
        "receives": receives,
        "updated_by": actor,
        "updated_at": _now(),
    }
    claim.update(patch)
    _MEMORY_CLAIMS[str(claim["claim_id"])] = claim
    if claim.get("_storage") == "memory" or _use_memory():
        out = dict(claim)
        out["_storage"] = "memory"
        return out
    try:
        client = get_hq_receive_supabase_client()
        updated = _first(
            _table(client, "claims")
            .update(
                {
                    "receives": patch["receives"],
                    "updated_by": patch["updated_by"],
                    "updated_at": patch["updated_at"],
                }
            )
            .eq("claim_id", claim["claim_id"])
            .execute()
        )
        full = {**(updated or claim), "lines": claim.get("lines") or [], "_storage": "supabase"}
        _MEMORY_CLAIMS[str(full["claim_id"])] = full
        return full
    except Exception as exc:
        raise HqReceiveError(
            "claim_persist",
            "บันทึกเลขที่ใบรับเคลมเจ้าหนี้ไม่สำเร็จ — ตรวจ schema/การเชื่อมต่อแล้วลองใหม่",
        ) from exc


def link_claim_receive_receipt(
    claim_id: str,
    *,
    dn_billno: str,
    receipt_id: str,
    actor: str,
) -> dict[str, Any]:
    """Attach barcode/putaway overlay ``receipt_id`` to an existing receive round.

    Does not change qty_received, claim status, PARTS9, or stock — linkage only
    (for receives that predate claim-receive overlay receipts).
    """
    claim = get_claim(claim_id)
    internal = str(dn_billno or "").strip()
    rid = str(receipt_id or "").strip()
    if not internal:
        raise HqReceiveError("missing_dn", "ไม่พบเลข KCDN")
    if not rid:
        raise HqReceiveError("missing_receipt", "ไม่พบรายการรับของเคลมสำหรับพิมพ์บาร์โค้ด")
    receives = list(claim.get("receives") or [])
    found = False
    for rec in receives:
        if not isinstance(rec, dict):
            continue
        if str(rec.get("dn_billno") or "").strip() != internal:
            continue
        existing = str(rec.get("receipt_id") or "").strip()
        if existing and existing != rid:
            raise HqReceiveError(
                "receipt_already_linked",
                f"รอบรับ {internal} ผูกบาร์โค้ดไว้แล้ว",
            )
        rec["receipt_id"] = rid
        found = True
        break
    if not found:
        raise HqReceiveError("dn_not_on_claim", f"เคลมนี้ไม่มีใบรับ {internal}")
    patch = {
        "receives": receives,
        "updated_by": actor,
        "updated_at": _now(),
    }
    claim.update(patch)
    _MEMORY_CLAIMS[str(claim["claim_id"])] = claim
    if claim.get("_storage") == "memory" or _use_memory():
        out = dict(claim)
        out["_storage"] = "memory"
        return out
    try:
        client = get_hq_receive_supabase_client()
        updated = _first(
            _table(client, "claims")
            .update(
                {
                    "receives": patch["receives"],
                    "updated_by": patch["updated_by"],
                    "updated_at": patch["updated_at"],
                }
            )
            .eq("claim_id", claim["claim_id"])
            .execute()
        )
        full = {**(updated or claim), "lines": claim.get("lines") or [], "_storage": "supabase"}
        _MEMORY_CLAIMS[str(full["claim_id"])] = full
        return full
    except Exception as exc:
        raise HqReceiveError(
            "claim_persist",
            "ผูกบาร์โค้ดกับรอบรับของเคลมไม่สำเร็จ — ตรวจ schema/การเชื่อมต่อแล้วลองใหม่",
        ) from exc


def apply_claim_receive(
    claim_id: str,
    *,
    line_qtys: dict[int, float],
    dn_billno: str,
    actor: str,
    receipt_id: str | None = None,
) -> dict[str, Any]:
    """Increase qty_received on claim lines and append a receive audit entry.

    ``receipt_id`` (optional) links this round to the overlay receipt used for
    barcode print / putaway — print/reprint must not re-post stock or claim qty.
    """
    claim = get_claim(claim_id)
    if str(claim.get("status") or "") in {"canceled", "closed"}:
        raise HqReceiveError("claim_closed", "รายการเคลมนี้ปิดหรือยกเลิกแล้ว")
    lines = list(claim.get("lines") or [])
    by_no = {}
    for ln in lines:
        try:
            by_no[int(ln.get("line_no") or 0)] = ln
        except (TypeError, ValueError):
            continue
    for line_no, qty in (line_qtys or {}).items():
        ln = by_no.get(int(line_no))
        if not ln:
            raise HqReceiveError("claim_line", f"ไม่พบรายการเคลมที่ {line_no}")
        open_qty = claim_line_open_qty(ln)
        q = round(float(qty or 0), 4)
        if q <= 0:
            continue
        if q > open_qty + 1e-9:
            raise HqReceiveError(
                "claim_over",
                f"รหัส {ln.get('bcode')} รับของเคลมได้เหลือ {open_qty:g} (ขอรับ {q:g})",
            )
        ln["qty_received"] = round(float(ln.get("qty_received") or 0) + q, 4)

    status = _claim_status_from_lines(lines)
    receives = list(claim.get("receives") or [])
    entry: dict[str, Any] = {
        "dn_billno": str(dn_billno or "").strip(),
        "lines": [
            {"line_no": int(k), "qty": float(v)}
            for k, v in line_qtys.items()
            if float(v or 0) > 0
        ],
        "received_by": actor,
        "received_at": _now(),
    }
    rid = str(receipt_id or "").strip()
    if rid:
        entry["receipt_id"] = rid
    receives.append(entry)
    patch = {
        "status": status,
        "receives": receives,
        "updated_by": actor,
        "updated_at": _now(),
        "closed_at": _now() if status == "closed" else claim.get("closed_at"),
    }
    claim.update(patch)
    claim["lines"] = lines
    _MEMORY_CLAIMS[str(claim["claim_id"])] = claim
    if claim.get("_storage") == "memory" or _use_memory():
        out = dict(claim)
        out["_storage"] = "memory"
        return out
    try:
        client = get_hq_receive_supabase_client()
        header_patch = {
            "status": patch["status"],
            "receives": patch["receives"],
            "updated_by": patch["updated_by"],
            "updated_at": patch["updated_at"],
            "closed_at": patch["closed_at"],
        }
        updated = _first(
            _table(client, "claims")
            .update(header_patch)
            .eq("claim_id", claim["claim_id"])
            .execute()
        )
        for ln in lines:
            _table(client, "claim_lines").update(
                {"qty_received": ln["qty_received"]}
            ).eq("claim_line_id", ln["claim_line_id"]).execute()
        full = {**(updated or claim), "lines": lines, "_storage": "supabase"}
        _MEMORY_CLAIMS[str(full["claim_id"])] = full
        return full
    except Exception as exc:
        raise HqReceiveError(
            "claim_persist",
            "อัปเดตเคลมหลังรับของไม่สำเร็จ — ตรวจ schema/การเชื่อมต่อแล้วลองใหม่",
        ) from exc


def apply_claim_credit(
    claim_id: str,
    *,
    line_qtys: dict[int, float],
    cn_billno: str,
    actor: str,
) -> dict[str, Any]:
    """Increase qty_credited and close the claim when nothing remains open.

    Does not change qty_received. Stock already left on the KCWN bill.
    """
    claim = get_claim(claim_id)
    if str(claim.get("status") or "") in {"canceled", "closed"}:
        raise HqReceiveError("claim_closed", "รายการเคลมนี้ปิดหรือยกเลิกแล้ว")
    lines = list(claim.get("lines") or [])
    by_no = {}
    for ln in lines:
        try:
            by_no[int(ln.get("line_no") or 0)] = ln
        except (TypeError, ValueError):
            continue
    for line_no, qty in (line_qtys or {}).items():
        ln = by_no.get(int(line_no))
        if not ln:
            raise HqReceiveError("claim_line", f"ไม่พบรายการเคลมที่ {line_no}")
        open_qty = claim_line_open_qty(ln)
        q = round(float(qty or 0), 4)
        if q <= 0:
            continue
        if q > open_qty + 1e-9:
            raise HqReceiveError(
                "claim_over",
                f"รหัส {ln.get('bcode')} เปลี่ยนเป็นคืนสินค้าได้เหลือ {open_qty:g} (ขอ {q:g})",
            )
        ln["qty_credited"] = round(float(ln.get("qty_credited") or 0) + q, 4)

    status = _claim_status_from_lines(lines)
    receives = list(claim.get("receives") or [])
    receives.append(
        {
            "kind": "credit_note",
            "cn_billno": str(cn_billno or "").strip(),
            "lines": [
                {"line_no": int(k), "qty": float(v)}
                for k, v in line_qtys.items()
                if float(v or 0) > 0
            ],
            "credited_by": actor,
            "credited_at": _now(),
        }
    )
    patch = {
        "status": status,
        "receives": receives,
        "updated_by": actor,
        "updated_at": _now(),
        "closed_at": _now() if status == "closed" else claim.get("closed_at"),
    }
    claim.update(patch)
    claim["lines"] = lines
    _MEMORY_CLAIMS[str(claim["claim_id"])] = claim
    if claim.get("_storage") == "memory" or _use_memory():
        out = dict(claim)
        out["_storage"] = "memory"
        return out
    try:
        client = get_hq_receive_supabase_client()
        updated = _first(
            _table(client, "claims")
            .update(
                {
                    "status": patch["status"],
                    "receives": patch["receives"],
                    "updated_by": patch["updated_by"],
                    "updated_at": patch["updated_at"],
                    "closed_at": patch["closed_at"],
                }
            )
            .eq("claim_id", claim["claim_id"])
            .execute()
        )
        for ln in lines:
            _table(client, "claim_lines").update(
                {"qty_credited": float(ln.get("qty_credited") or 0)}
            ).eq("claim_line_id", ln["claim_line_id"]).execute()
        full = {**(updated or claim), "lines": lines, "_storage": "supabase"}
        _MEMORY_CLAIMS[str(full["claim_id"])] = full
        return full
    except Exception as exc:
        raise HqReceiveError(
            "claim_persist",
            "อัปเดตเคลมหลังออกใบลดหนี้ไม่สำเร็จ — ตรวจ schema/การเชื่อมต่อแล้วลองใหม่",
        ) from exc
