# ---------------------------------------------------------------------------
# v0.4 additions: atomic confirm (with memory fallback), PO ledger, tax docs,
# follow_ups, putaway, prefs, transport rounds.
# Kept in this module so existing imports keep working.
# ---------------------------------------------------------------------------
from __future__ import annotations

import logging
import re
import uuid as _uuid
from typing import Any

from src.hq_receive.config import get_hq_receive_settings
from src.hq_receive.db import (
    _MEMORY,
    _first,
    _now,
    _rows,
    _table,
    _use_memory,
    get_hq_receive_supabase_client,
)
from src.hq_receive.guards import HqReceiveError

logger = logging.getLogger(__name__)


def _require_supabase_active(*, receipt_id: str | None = None) -> bool:
    settings = get_hq_receive_settings()
    if getattr(settings, "hq_receive_require_supabase", False) or getattr(
        settings, "write_enabled", False
    ):
        if _use_memory():
            raise HqReceiveError(
                "supabase_required",
                "Supabase ไม่พร้อมใช้งาน — ยกเลิกการยืนยันเพื่อกันข้อมูลหาย",
            )
        if receipt_id and receipt_id in _MEMORY:
            raise HqReceiveError(
                "supabase_required",
                "บิลนี้ยังไม่ได้บันทึกลงฐานข้อมูลใหม่ (Supabase) — ยกเลิกการยืนยันเพื่อกันประวัติหาย",
            )
        return True
    return False


def claim_confirm(receipt_id: str, *, actor: str, token: str | None = None) -> dict[str, Any]:
    """Atomically claim a draft for confirmation. Raises already_confirmed if taken.

    Production: UPDATE ... WHERE status IN ('draft','dry_run') (optimistic lock).
    Memory: in-process dict guarded by status check (best-effort, dry-run/tests only).
    """
    rid = str(receipt_id or "").strip()
    _require_supabase_active(receipt_id=rid)
    if rid in _MEMORY or _use_memory():
        row = _MEMORY.get(rid)
        if not row:
            raise HqReceiveError("not_found", "ไม่พบใบรับสินค้า")
        if row.get("status") == "canceled":
            raise HqReceiveError("already_canceled", "บิลนี้ถูกยกเลิกแล้ว ยืนยันรับเข้าไม่ได้")
        if row.get("status") not in {"draft", "dry_run"}:
            raise HqReceiveError("already_confirmed", "ใบรับนี้ยืนยันแล้วหรือกำลังยืนยัน")
        row["status"] = "confirming"
        row["updated_by"] = actor
        row["updated_at"] = _now()
        _MEMORY[rid] = row
        return dict(row)
    client = get_hq_receive_supabase_client()
    # Optimistic claim: only drafts transition.
    updated = _first(
        _table(client, "receipts")
        .update({"status": "confirming", "updated_by": actor, "updated_at": _now()})
        .eq("receipt_id", rid)
        .in_("status", ["draft", "dry_run"])
        .execute()
    )
    if not updated:
        existing = _first(
            _table(client, "receipts").select("*").eq("receipt_id", rid).limit(1).execute()
        )
        if not existing:
            raise HqReceiveError("not_found", "ไม่พบใบรับสินค้า")
        if existing.get("status") == "canceled":
            raise HqReceiveError("already_canceled", "บิลนี้ถูกยกเลิกแล้ว ยืนยันรับเข้าไม่ได้")
        raise HqReceiveError("already_confirmed", "ใบรับนี้ยืนยันแล้วหรือกำลังยืนยัน")
    updated["lines"] = _rows(
        _table(client, "lines").select("*").eq("receipt_id", rid).order("line_no").execute()
    )
    return updated


def release_claim(receipt_id: str, *, actor: str) -> bool:
    """Return a 'confirming' receipt to 'draft' (after failed post).

    Returns True when the row is draft afterwards (including already-draft).
    """
    rid = str(receipt_id or "").strip()
    if rid in _MEMORY:
        row = _MEMORY.get(rid)
        if not row:
            return False
        if row.get("status") == "confirming":
            row["status"] = "draft"
            row["updated_by"] = actor
            row["updated_at"] = _now()
            _MEMORY[rid] = row
        return str(row.get("status") or "") == "draft"
    try:
        client = get_hq_receive_supabase_client()
        _table(client, "receipts").update(
            {"status": "draft", "updated_by": actor, "updated_at": _now()}
        ).eq("receipt_id", rid).eq("status", "confirming").execute()
        row = _first(
            _table(client, "receipts").select("status").eq("receipt_id", rid).limit(1).execute()
        )
        return bool(row) and str(row.get("status") or "") == "draft"
    except Exception:
        return False


def find_duplicate_vendor_bill(vendor_acctno: str, vendor_billno: str) -> dict[str, Any] | None:
    """Return an already-confirmed receipt for the same vendor doc, if any."""
    acct = (vendor_acctno or "").strip()
    doc = (vendor_billno or "").strip()
    if not acct or not doc:
        return None
    for row in _MEMORY.values():
        if (
            str(row.get("vendor_acctno") or "").strip() == acct
            and str(row.get("vendor_billno") or "").strip() == doc
            and str(row.get("status") or "") in {"confirmed", "confirming", "editing"}
        ):
            return dict(row)
    if _use_memory():
        return None
    try:
        client = get_hq_receive_supabase_client()
        rows = _rows(
            _table(client, "receipts")
            .select(
                "receipt_id,short_id,status,vendor_acctno,vendor_billno,"
                "pimas_billno,kcw_billno,doc_type"
            )
            .eq("vendor_acctno", acct)
            .eq("vendor_billno", doc)
            .limit(5)
            .execute()
        )
        for r in rows:
            if str(r.get("status") or "") in {"confirmed", "confirming", "editing"}:
                return r
    except Exception:
        pass
    return None


def max_kcw_bn_seq(prefix: str) -> int:
    """Highest numeric tail for ``kcw_billno`` (and legacy ``pimas_billno``) under ``prefix``.

    Used when allocating the next Supabase-only ``KBN…`` id. New posts no longer
    seed from PARTS9; scanning ``pimas_billno`` remains harmless for older rows.
    """
    pfx = str(prefix or "").strip()
    if not pfx:
        return 0

    def _seq(value: object) -> int:
        last = str(value or "").strip()
        if last.startswith(pfx):
            tail = last[len(pfx) :]
            if tail.isdigit():
                return int(tail)
        return 0

    best = 0
    for row in _MEMORY.values():
        best = max(
            best,
            _seq(row.get("kcw_billno")),
            _seq(row.get("pimas_billno")),
        )
    if _use_memory():
        return best
    try:
        client = get_hq_receive_supabase_client()
        for col in ("kcw_billno", "pimas_billno"):
            rows = _rows(
                _table(client, "receipts")
                .select(col)
                .like(col, f"{pfx}%")
                .order(col, desc=True)
                .limit(5)
                .execute()
            )
            for r in rows:
                best = max(best, _seq(r.get(col)))
    except Exception:
        pass
    return best


def vendor_billnos_for_pimas(billnos: list[str]) -> dict[str, str]:
    """Map ``PIMAS.BILLNO`` → Supabase ``receipts.vendor_billno`` for HQ-receive bills.

    Best-effort: empty dict when Supabase is down or memory mode is active.
    Keys are PARTS9 ``BILLNO`` values (truncated vendor invoice, or legacy ``BN*``).
    """
    keys = sorted({str(b or "").strip() for b in billnos if str(b or "").strip()})
    if not keys:
        return {}
    out: dict[str, str] = {}
    for rid, row in _MEMORY.items():
        bn = str(row.get("pimas_billno") or "").strip()
        vb = str(row.get("vendor_billno") or "").strip()
        if bn in keys and vb and str(row.get("status") or "") in {
            "confirmed",
            "confirming",
            "editing",
        }:
            out[bn] = vb
    if _use_memory():
        return out
    try:
        client = get_hq_receive_supabase_client()
        # PostgREST ``in`` is fine for history page sizes (<< 100).
        rows = _rows(
            _table(client, "receipts")
            .select("pimas_billno,vendor_billno,status")
            .in_("pimas_billno", keys)
            .in_("status", ["confirmed", "confirming", "editing"])
            .execute()
        )
        for r in rows:
            bn = str(r.get("pimas_billno") or "").strip()
            vb = str(r.get("vendor_billno") or "").strip()
            if bn and vb:
                out[bn] = vb
    except Exception:
        pass
    return out


# ---- PO line ledger (ordered orig qty preserved) ----
_MEMORY_PO_LEDGER: dict[int, dict[str, Any]] = {}


def get_po_ledger(iclow_id: int) -> dict[str, Any] | None:
    if _use_memory():
        row = _MEMORY_PO_LEDGER.get(iclow_id)
        return dict(row) if row else None
    try:
        client = get_hq_receive_supabase_client()
        row = _first(_table(client, "po_line_ledger").select("*").eq("iclow_id", iclow_id).limit(1).execute())
        if row:
            _MEMORY_PO_LEDGER[iclow_id] = row
            return dict(row)
        return None
    except Exception:
        row = _MEMORY_PO_LEDGER.get(iclow_id)
        return dict(row) if row else None


def upsert_po_ledger(payload: dict[str, Any]) -> dict[str, Any]:
    iclow_id = int(payload.get("iclow_id"))
    row = {
        "iclow_id": iclow_id,
        "po_docno": payload.get("po_docno"),
        "bcode": payload.get("bcode"),
        "vendor_acctno": payload.get("vendor_acctno"),
        "ordered_orig_qty": float(payload.get("ordered_orig_qty") or 0),
        "received_cum_qty": float(payload.get("received_cum_qty") or 0),
        "canceled_qty": float(payload.get("canceled_qty") or 0),
        "closed_reason": payload.get("closed_reason"),
        "closed_by": payload.get("closed_by"),
        "closed_at": payload.get("closed_at") or _now(),
        "updated_at": _now(),
    }
    _MEMORY_PO_LEDGER[iclow_id] = row
    if _use_memory():
        return dict(row)
    try:
        client = get_hq_receive_supabase_client()
        inserted = _first(_table(client, "po_line_ledger").upsert(row).execute())
        if inserted:
            _MEMORY_PO_LEDGER[iclow_id] = inserted
            return dict(inserted)
    except Exception:
        pass
    return dict(row)


def list_po_ledger_open() -> list[dict[str, Any]]:
    if _use_memory():
        return [dict(v) for v in _MEMORY_PO_LEDGER.values()]
    try:
        client = get_hq_receive_supabase_client()
        return _rows(_table(client, "po_line_ledger").select("*").order("updated_at", desc=True).limit(200).execute())
    except Exception:
        return [dict(v) for v in _MEMORY_PO_LEDGER.values()]


# ---- Vendor + sticker prefs ----
_MEMORY_VENDOR_PREFS: dict[str, dict[str, Any]] = {}
_MEMORY_STICKER_PREFS: dict[str, dict[str, Any]] = {}


def get_vendor_pref(acctno: str) -> dict[str, Any] | None:
    key = (acctno or "").strip()
    if _use_memory():
        row = _MEMORY_VENDOR_PREFS.get(key)
        return dict(row) if row else None
    try:
        client = get_hq_receive_supabase_client()
        row = _first(_table(client, "vendor_prefs").select("*").eq("vendor_acctno", key).limit(1).execute())
        if row:
            _MEMORY_VENDOR_PREFS[key] = row
            return dict(row)
        return None
    except Exception:
        row = _MEMORY_VENDOR_PREFS.get(key)
        return dict(row) if row else None


def save_vendor_pref(payload: dict[str, Any]) -> dict[str, Any]:
    acct = str(payload.get("vendor_acctno") or "").strip()
    if not acct:
        raise HqReceiveError("missing_vendor", "ยังไม่ได้เลือกเจ้าหนี้")
    row = {
        "vendor_acctno": acct,
        "default_vat_mode": payload.get("default_vat_mode") or "inclusive",
        "default_credit_days": payload.get("default_credit_days"),
        "updated_by": payload.get("updated_by"),
        "updated_at": _now(),
    }
    _MEMORY_VENDOR_PREFS[acct] = row
    if _use_memory():
        return dict(row)
    try:
        client = get_hq_receive_supabase_client()
        inserted = _first(_table(client, "vendor_prefs").upsert(row).execute())
        if inserted:
            _MEMORY_VENDOR_PREFS[acct] = inserted
            return dict(inserted)
    except Exception:
        pass
    return dict(row)


# ---- Vendor PO share groups (lookup pool only; bill ACCTNO stays selected) ----
_MEMORY_VENDOR_PO_GROUPS: dict[str, str] = {}  # acctno -> group_key
_VENDOR_PO_GROUPS_OVERRIDE = False


def set_vendor_po_groups_for_tests(mapping: dict[str, str] | None) -> None:
    """Replace in-memory vendor→group_key map (tests / dry-run).

    Pass ``None`` to clear the override and resume normal Supabase/memory reads.
    """
    global _VENDOR_PO_GROUPS_OVERRIDE
    _MEMORY_VENDOR_PO_GROUPS.clear()
    if mapping is None:
        _VENDOR_PO_GROUPS_OVERRIDE = False
        return
    _VENDOR_PO_GROUPS_OVERRIDE = True
    for acct, group in mapping.items():
        key = str(acct or "").strip().upper()
        gk = str(group or "").strip()
        if key and gk:
            _MEMORY_VENDOR_PO_GROUPS[key] = gk


def list_vendor_po_groups() -> dict[str, str]:
    """Return vendor_acctno → group_key (uppercase acct keys)."""
    if _use_memory() or _VENDOR_PO_GROUPS_OVERRIDE:
        return dict(_MEMORY_VENDOR_PO_GROUPS)
    try:
        client = get_hq_receive_supabase_client()
        rows = _rows(
            _table(client, "vendor_po_groups")
            .select("vendor_acctno,group_key")
            .execute()
        )
        out: dict[str, str] = {}
        for row in rows:
            acct = str(row.get("vendor_acctno") or "").strip().upper()
            group = str(row.get("group_key") or "").strip()
            if acct and group:
                out[acct] = group
        if out:
            _MEMORY_VENDOR_PO_GROUPS.clear()
            _MEMORY_VENDOR_PO_GROUPS.update(out)
        return out
    except Exception:
        return dict(_MEMORY_VENDOR_PO_GROUPS)


def po_vendor_pool(acctno: str, groups: dict[str, str] | None = None) -> list[str]:
    """Vendors whose open ICLOW/PO may be pulled when billing ``acctno``.

    Always includes ``acctno`` itself. Siblings come only from explicit
    ``hq_receive.vendor_po_groups`` rows sharing the same ``group_key``.
    Pass ``groups`` to reuse one lookup while indexing many overlay bills.
    """
    key = (acctno or "").strip().upper()
    if not key:
        return []
    if groups is None:
        groups = list_vendor_po_groups()
    group = groups.get(key)
    if not group:
        return [key]
    members = sorted({a for a, gk in groups.items() if gk == group} | {key})
    return members


def get_sticker_pref(bcode: str) -> dict[str, Any] | None:
    key = (bcode or "").strip()
    if _use_memory():
        row = _MEMORY_STICKER_PREFS.get(key)
        return dict(row) if row else None
    try:
        client = get_hq_receive_supabase_client()
        row = _first(_table(client, "sticker_prefs").select("*").eq("bcode", key).limit(1).execute())
        if row:
            _MEMORY_STICKER_PREFS[key] = row
            return dict(row)
        return None
    except Exception:
        row = _MEMORY_STICKER_PREFS.get(key)
        return dict(row) if row else None


def save_sticker_pref(payload: dict[str, Any]) -> dict[str, Any]:
    bcode = str(payload.get("bcode") or "").strip()
    if not bcode:
        raise HqReceiveError("missing_bcode", "ไม่มีรหัสสินค้า")
    size = str(payload.get("label_size") or payload.get("size") or "").lower()
    if size not in {"small", "large", "none"}:
        raise HqReceiveError("bad_size", "เลือกขนาดสติ๊กเกอร์: small | large | none")
    row = {
        "bcode": bcode,
        "label_size": size,
        "updated_by": payload.get("updated_by"),
        "updated_at": _now(),
    }
    _MEMORY_STICKER_PREFS[bcode] = row
    if _use_memory():
        return dict(row)
    try:
        client = get_hq_receive_supabase_client()
        inserted = _first(_table(client, "sticker_prefs").upsert(row).execute())
        if inserted:
            _MEMORY_STICKER_PREFS[bcode] = inserted
            return dict(inserted)
    except Exception:
        pass
    return dict(row)


def list_sticker_prefs() -> list[dict[str, Any]]:
    if _use_memory():
        return [dict(v) for v in _MEMORY_STICKER_PREFS.values()]
    try:
        client = get_hq_receive_supabase_client()
        return _rows(_table(client, "sticker_prefs").select("*").order("updated_at", desc=True).limit(500).execute())
    except Exception:
        return [dict(v) for v in _MEMORY_STICKER_PREFS.values()]


# ---- Tax invoice docs (DO -> TI matching) ----
_MEMORY_TAX_DOCS: dict[str, dict[str, Any]] = {}
_MEMORY_TAX_ALLOC: list[dict[str, Any]] = []


def tax_overlay_in_memory() -> bool:
    """True when tax matches may live in process memory (dry-run / tests only).

    With PARTS9 writes on, an unreachable Supabase raises instead: a match kept in
    memory is lost on restart while PARTS9 already claimed the VAT.
    """
    return not _require_supabase_active() and _use_memory()


def _tax_overlay_error(exc: Exception) -> HqReceiveError:
    logger.error("tax match overlay failed: %s", exc)
    return HqReceiveError(
        "tax_overlay_failed", "อ่าน/บันทึกการจับคู่ใบกำกับในฐานข้อมูลใหม่ (Supabase) ไม่สำเร็จ"
    )


def save_tax_invoice_doc(payload: dict[str, Any]) -> dict[str, Any]:
    """Insert the invoice header. Raises when it was not stored."""
    tid = str(payload.get("tax_doc_id") or _uuid.uuid4())
    row = {
        "tax_doc_id": tid,
        "vendor_acctno": payload.get("vendor_acctno") or "",
        "tax_inv_no": payload.get("tax_inv_no") or "",
        "tax_inv_date": payload.get("tax_inv_date"),
        "received_date": payload.get("received_date"),
        "tax_month": payload.get("tax_month"),
        "doc_base": float(payload.get("doc_base") or 0),
        "doc_vat": float(payload.get("doc_vat") or 0),
        "doc_net": float(payload.get("doc_net") or 0),
        "proof_paths": payload.get("proof_paths") or [],
        "status": payload.get("status") or "matched",
        "created_by": payload.get("created_by"),
        "created_at": payload.get("created_at") or _now(),
        "updated_at": _now(),
    }
    duplicate = HqReceiveError(
        "tax_doc_duplicate", f"ใบกำกับภาษี {row['tax_inv_no']} มีในระบบแล้ว"
    )
    if tax_overlay_in_memory():
        for r in _MEMORY_TAX_DOCS.values():
            if (
                str(r.get("vendor_acctno") or "") == row["vendor_acctno"]
                and str(r.get("tax_inv_no") or "") == row["tax_inv_no"]
                and str(r.get("status") or "") != "canceled"
            ):
                raise duplicate
        _MEMORY_TAX_DOCS[tid] = row
        return dict(row)
    try:
        client = get_hq_receive_supabase_client()
        inserted = _first(_table(client, "tax_invoice_docs").insert(row).execute())
    except Exception as exc:
        if "duplicate" in str(exc).lower() or "unique" in str(exc).lower():
            raise duplicate from exc
        raise _tax_overlay_error(exc) from exc
    return inserted or dict(row)


def list_vendor_tax_docs(vendor_acctno: str) -> list[dict[str, Any]]:
    """Every live tax invoice of one vendor. Raises when Supabase cannot answer."""
    if tax_overlay_in_memory():
        return [
            dict(r)
            for r in _MEMORY_TAX_DOCS.values()
            if str(r.get("vendor_acctno") or "") == vendor_acctno
            and str(r.get("status") or "") != "canceled"
        ]
    page_size = 1000
    out: list[dict[str, Any]] = []
    try:
        client = get_hq_receive_supabase_client()
        while True:
            page = _rows(
                _table(client, "tax_invoice_docs")
                .select("*")
                .eq("vendor_acctno", vendor_acctno)
                .neq("status", "canceled")
                .order("tax_doc_id")
                .range(len(out), len(out) + page_size - 1)
                .execute()
            )
            out.extend(page)
            if len(page) < page_size:
                return out
    except Exception as exc:
        raise _tax_overlay_error(exc) from exc


def list_tax_invoice_docs(*, vendor_acctno: str = "", limit: int = 80) -> list[dict[str, Any]]:
    rows = sorted(_MEMORY_TAX_DOCS.values(), key=lambda r: r.get("created_at") or "", reverse=True)
    if vendor_acctno:
        rows = [r for r in rows if str(r.get("vendor_acctno") or "") == vendor_acctno]
    if _use_memory():
        return [dict(r) for r in rows[:limit]]
    try:
        client = get_hq_receive_supabase_client()
        q = _table(client, "tax_invoice_docs").select("*").order("created_at", desc=True).limit(limit)
        if vendor_acctno:
            q = q.eq("vendor_acctno", vendor_acctno)
        return _rows(q.execute())
    except Exception:
        return [dict(r) for r in rows[:limit]]


def save_tax_allocations(payloads: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Insert all allocations of one invoice in one statement: all stored, or raises."""
    rows = [
        {
            "alloc_id": str(p.get("alloc_id") or _uuid.uuid4()),
            "tax_doc_id": p.get("tax_doc_id"),
            "receipt_id": p.get("receipt_id"),
            "allocated_base": float(p.get("allocated_base") or 0),
            "allocated_vat": float(p.get("allocated_vat") or 0),
            "allocated_net": float(p.get("allocated_net") or 0),
            "line_allocations": list(p.get("line_allocations") or []),
            "created_by": p.get("created_by"),
            "created_at": _now(),
        }
        for p in payloads
    ]
    if tax_overlay_in_memory():
        _MEMORY_TAX_ALLOC.extend(rows)
        return [dict(r) for r in rows]
    try:
        client = get_hq_receive_supabase_client()
        inserted = _rows(_table(client, "tax_invoice_allocations").insert(rows).execute())
    except Exception as exc:
        raise _tax_overlay_error(exc) from exc
    return inserted or rows


def list_tax_allocations_checked(column: str, values: list[str]) -> list[dict[str, Any]]:
    """Allocations by ``receipt_id`` / ``tax_doc_id``. Raises when Supabase cannot answer.

    Saving a match needs this: an empty answer caused by an outage looks like an
    unmatched delivery note.
    """
    from src.hq_receive.db import _chunked

    want = list(dict.fromkeys(str(v) for v in values if str(v or "").strip()))
    if tax_overlay_in_memory():
        return [dict(r) for r in _MEMORY_TAX_ALLOC if str(r.get(column) or "") in want]
    out: list[dict[str, Any]] = []
    try:
        client = get_hq_receive_supabase_client()
        for chunk in _chunked(want):
            out.extend(
                _rows(
                    _table(client, "tax_invoice_allocations")
                    .select("*")
                    .in_(column, chunk)
                    .execute()
                )
            )
    except Exception as exc:
        raise _tax_overlay_error(exc) from exc
    return out


def list_tax_allocations(*, tax_doc_id: str = "", receipt_id: str = "") -> list[dict[str, Any]]:
    rows = list(_MEMORY_TAX_ALLOC)
    if tax_doc_id:
        rows = [r for r in rows if str(r.get("tax_doc_id") or "") == tax_doc_id]
    if receipt_id:
        rows = [r for r in rows if str(r.get("receipt_id") or "") == receipt_id]
    if _use_memory():
        return [dict(r) for r in rows]
    try:
        client = get_hq_receive_supabase_client()
        q = _table(client, "tax_invoice_allocations").select("*").order("created_at", desc=True)
        if tax_doc_id:
            q = q.eq("tax_doc_id", tax_doc_id)
        if receipt_id:
            q = q.eq("receipt_id", receipt_id)
        return _rows(q.execute())
    except Exception:
        return [dict(r) for r in rows]


def list_tax_allocations_for_receipts(receipt_ids: list[str]) -> list[dict[str, Any]]:
    """Tax allocations for many DO receipts in one (chunked) query."""
    from src.hq_receive.db import _chunked

    ids = [str(r).strip() for r in receipt_ids if str(r or "").strip()]
    if not ids:
        return []
    want = set(dict.fromkeys(ids))
    mem = [dict(r) for r in _MEMORY_TAX_ALLOC if str(r.get("receipt_id") or "") in want]
    if _use_memory():
        return mem
    try:
        client = get_hq_receive_supabase_client()
        rows: list[dict[str, Any]] = []
        for chunk in _chunked(list(want)):
            rows.extend(
                _rows(
                    _table(client, "tax_invoice_allocations")
                    .select("*")
                    .in_("receipt_id", chunk)
                    .order("created_at", desc=True)
                    .execute()
                )
            )
        return rows or mem
    except Exception:
        return mem


# ---- Follow-ups (unified รอจัดการ queue) ----
_MEMORY_FOLLOWUPS: dict[str, dict[str, Any]] = {}


def save_follow_up(payload: dict[str, Any], *, strict: bool = False) -> dict[str, Any]:
    """Store a follow-up. ``strict``: raise when not stored; the same id is kept once."""
    fid = str(payload.get("id") or _uuid.uuid4())
    row = {
        "id": fid,
        "kind": payload.get("kind") or "other",
        "receipt_id": payload.get("receipt_id"),
        "line_no": payload.get("line_no"),
        "credit_note_id": payload.get("credit_note_id"),
        "status": payload.get("status") or "open",
        "payload": payload.get("payload") or {},
        "resolved_by": payload.get("resolved_by"),
        "resolved_at": payload.get("resolved_at"),
        "created_by": payload.get("created_by"),
        "created_at": payload.get("created_at") or _now(),
        "updated_at": _now(),
    }
    if strict and not tax_overlay_in_memory():
        try:
            client = get_hq_receive_supabase_client()
            _table(client, "follow_ups").upsert(row, ignore_duplicates=True).execute()
        except Exception as exc:
            raise _tax_overlay_error(exc) from exc
        return dict(row)
    _MEMORY_FOLLOWUPS[fid] = row
    if _use_memory():
        return dict(row)
    try:
        client = get_hq_receive_supabase_client()
        inserted = _first(_table(client, "follow_ups").insert(row).execute())
        if inserted:
            _MEMORY_FOLLOWUPS[fid] = inserted
            return dict(inserted)
    except Exception:
        pass
    return dict(row)


def list_follow_ups(*, status: str = "", kind: str = "", limit: int = 100) -> list[dict[str, Any]]:
    rows = sorted(_MEMORY_FOLLOWUPS.values(), key=lambda r: r.get("created_at") or "", reverse=True)
    if status:
        rows = [r for r in rows if str(r.get("status") or "") == status]
    if kind:
        rows = [r for r in rows if str(r.get("kind") or "") == kind]
    if _use_memory():
        return [dict(r) for r in rows[:limit]]
    try:
        client = get_hq_receive_supabase_client()
        q = _table(client, "follow_ups").select("*").order("created_at", desc=True).limit(limit)
        if status:
            q = q.eq("status", status)
        if kind:
            q = q.eq("kind", kind)
        return _rows(q.execute())
    except Exception:
        return [dict(r) for r in rows[:limit]]


def resolve_follow_up(fid: str, *, actor: str) -> dict[str, Any]:
    key = str(fid or "").strip()
    if _use_memory():
        row = _MEMORY_FOLLOWUPS.get(key)
        if not row:
            raise HqReceiveError("not_found", "ไม่พบรายการรอจัดการ")
        if str(row.get("status") or "") == "resolved":
            return dict(row)
        row.update({"status": "resolved", "resolved_by": actor, "resolved_at": _now(), "updated_at": _now()})
        return dict(row)

    client = get_hq_receive_supabase_client()
    existing = _first(_table(client, "follow_ups").select("*").eq("id", key).limit(1).execute())
    if not existing:
        row = _MEMORY_FOLLOWUPS.get(key)
        if not row:
            raise HqReceiveError("not_found", "ไม่พบรายการรอจัดการ")
        existing = row
    if str(existing.get("status") or "") == "resolved":
        return dict(existing)
    patch = {"status": "resolved", "resolved_by": actor, "resolved_at": _now(), "updated_at": _now()}
    updated = _first(_table(client, "follow_ups").update(patch).eq("id", key).execute())
    if updated:
        _MEMORY_FOLLOWUPS[key] = updated
        return dict(updated)
    existing.update(patch)
    _MEMORY_FOLLOWUPS[key] = existing
    return dict(existing)


# ---- Putaway ----
_MEMORY_PUTAWAY: list[dict[str, Any]] = []


def save_putaway(payload: dict[str, Any]) -> dict[str, Any]:
    row = {
        "log_id": str(payload.get("log_id") or _uuid.uuid4()),
        "receipt_id": payload.get("receipt_id"),
        "line_no": payload.get("line_no"),
        "bcode": payload.get("bcode"),
        "qty_stored": float(payload.get("qty_stored") or 0),
        "location1": payload.get("location1"),
        "stored_by": payload.get("stored_by"),
        "stored_at": payload.get("stored_at") or _now(),
        "note": payload.get("note"),
        "created_at": _now(),
    }
    _MEMORY_PUTAWAY.insert(0, row)
    if _use_memory():
        return dict(row)
    try:
        client = get_hq_receive_supabase_client()
        inserted = _first(_table(client, "putaway_logs").insert(row).execute())
        if inserted:
            return dict(inserted)
    except Exception:
        pass
    return dict(row)


def list_putaway(*, receipt_id: str = "", include_undone: bool = False) -> list[dict[str, Any]]:
    """Putaway logs, newest first; undone logs are skipped unless ``include_undone``."""
    rows = list(_MEMORY_PUTAWAY)
    if receipt_id:
        rows = [r for r in rows if str(r.get("receipt_id") or "") == receipt_id]
    if not include_undone:
        rows = [r for r in rows if not r.get("undone_at")]
    if _use_memory():
        return [dict(r) for r in rows]
    try:
        client = get_hq_receive_supabase_client()
        q = _table(client, "putaway_logs").select("*").order("stored_at", desc=True).limit(500)
        if receipt_id:
            q = q.eq("receipt_id", receipt_id)
        if not include_undone:
            q = q.is_("undone_at", "null")
        return _rows(q.execute())
    except Exception:
        return [dict(r) for r in rows]


def list_putaway_for_receipts(
    receipt_ids: list[str], *, include_undone: bool = False
) -> list[dict[str, Any]]:
    """Putaway logs for many receipts in one (chunked) query."""
    from src.hq_receive.db import _chunked

    ids = [str(r).strip() for r in receipt_ids if str(r or "").strip()]
    if not ids:
        return []
    want = set(dict.fromkeys(ids))
    mem = [dict(r) for r in _MEMORY_PUTAWAY if str(r.get("receipt_id") or "") in want]
    if not include_undone:
        mem = [r for r in mem if not r.get("undone_at")]
    if _use_memory():
        return mem
    try:
        client = get_hq_receive_supabase_client()
        rows: list[dict[str, Any]] = []
        for chunk in _chunked(list(want)):
            q = (
                _table(client, "putaway_logs")
                .select("*")
                .in_("receipt_id", chunk)
                .order("stored_at", desc=True)
            )
            if not include_undone:
                q = q.is_("undone_at", "null")
            rows.extend(_rows(q.execute()))
        return rows or mem
    except Exception:
        return mem


def undo_putaway_logs(
    *, receipt_id: str, line_nos: list[int], undone_by: str, reason: str
) -> list[dict[str, Any]]:
    """Mark the active putaway logs of these lines as undone; returns the rows it marked.

    Fails loudly (no memory fallback) so a confirmed bill never looks un-stored by accident.
    """
    rid = str(receipt_id or "").strip()
    nos = sorted({int(n) for n in line_nos})
    patch = {"undone_at": _now(), "undone_by": undone_by or None, "undo_reason": reason}
    if _use_memory():
        marked: list[dict[str, Any]] = []
        for row in _MEMORY_PUTAWAY:
            if (
                str(row.get("receipt_id") or "") == rid
                and int(row.get("line_no") or 0) in nos
                and not row.get("undone_at")
            ):
                row.update(patch)
                marked.append(dict(row))
        return marked
    client = get_hq_receive_supabase_client()
    res = (
        _table(client, "putaway_logs")
        .update(patch)
        .eq("receipt_id", rid)
        .in_("line_no", nos)
        .is_("undone_at", "null")
        .execute()
    )
    return _rows(res)


# ---- Putaway closures: close the print/store backlog of a receipt without logs ----
_MEMORY_PUTAWAY_CLOSURES: dict[str, dict[str, Any]] = {}


def list_putaway_closures() -> dict[str, dict[str, Any]]:
    """Closures keyed by receipt_id (best effort; empty when the table is unreachable)."""
    if _use_memory():
        return {k: dict(v) for k, v in _MEMORY_PUTAWAY_CLOSURES.items()}
    try:
        client = get_hq_receive_supabase_client()
        rows = _rows(_table(client, "putaway_closures").select("*").limit(1000).execute())
        return {str(r.get("receipt_id")): dict(r) for r in rows}
    except Exception:  # noqa: BLE001 - closures only hide finished backlog; never break the queue
        return {k: dict(v) for k, v in _MEMORY_PUTAWAY_CLOSURES.items()}


def close_putaway(*, receipt_id: str, reason: str, closed_by: str = "") -> dict[str, Any]:
    """Mark a receipt's barcode-print + putaway backlog as closed (no putaway/print rows written)."""
    rid = str(receipt_id or "").strip()
    row = {
        "receipt_id": rid,
        "reason": reason,
        "closed_by": closed_by or None,
        "closed_at": _now(),
    }
    _MEMORY_PUTAWAY_CLOSURES[rid] = row
    if _use_memory():
        return dict(row)
    client = get_hq_receive_supabase_client()
    saved = _first(_table(client, "putaway_closures").upsert(row, on_conflict="receipt_id").execute())
    return dict(saved or row)


# ---- Transport rounds (Service 1) ----
_MEMORY_ROUNDS: dict[str, dict[str, Any]] = {}
_MEMORY_ROUND_PHOTOS: list[dict[str, Any]] = []
_MEMORY_ROUND_EVENTS: list[dict[str, Any]] = []


def create_transport_round(payload: dict[str, Any]) -> dict[str, Any]:
    rid = str(payload.get("round_id") or _uuid.uuid4())
    row = {
        "round_id": rid,
        "branch": payload.get("branch") or "HQ",
        "box_count": payload.get("box_count"),
        "quantities": payload.get("quantities"),
        "note": payload.get("note"),
        "received_by": payload.get("received_by"),
        "received_by_id": payload.get("received_by_id"),
        "received_at": payload.get("received_at") or _now(),
        "status": payload.get("status") or "open",
        "created_at": _now(),
        "updated_at": _now(),
    }
    _MEMORY_ROUNDS[rid] = row
    if _use_memory():
        return dict(row)
    try:
        client = get_hq_receive_supabase_client()
        inserted = _first(_table(client, "transport_rounds").insert(row).execute())
        if inserted:
            _MEMORY_ROUNDS[rid] = inserted
            return dict(inserted)
    except Exception:
        pass
    return dict(row)


def get_transport_round(round_id: str) -> dict[str, Any]:
    rid = str(round_id or "").strip()
    if _use_memory():
        row = _MEMORY_ROUNDS.get(rid)
        if not row:
            raise HqReceiveError("not_found", "ไม่พบรอบรับของ")
        photos = [dict(p) for p in _MEMORY_ROUND_PHOTOS if str(p.get("round_id") or "") == rid]
        out = dict(row)
        out["photos"] = photos
        out["events"] = [dict(e) for e in _MEMORY_ROUND_EVENTS if str(e.get("round_id") or "") == rid]
        return out
    client = get_hq_receive_supabase_client()
    row = _first(_table(client, "transport_rounds").select("*").eq("round_id", rid).limit(1).execute())
    if not row:
        raise HqReceiveError("not_found", "ไม่พบรอบรับของ")
    row["photos"] = _rows(_table(client, "transport_round_photos").select("*").eq("round_id", rid).order("created_at").execute())
    try:
        row["events"] = _rows(
            _table(client, "transport_round_events").select("*").eq("round_id", rid).order("created_at").execute()
        )
    except Exception:
        row["events"] = []
    _MEMORY_ROUNDS[rid] = {k: v for k, v in row.items() if k not in ("photos", "events")}
    return dict(row)


def list_transport_rounds(*, search: str = "", limit: int = 50) -> list[dict[str, Any]]:
    rows = sorted(_MEMORY_ROUNDS.values(), key=lambda r: r.get("received_at") or "", reverse=True)
    needle = (search or "").strip().lower()
    def _match(r: dict[str, Any]) -> bool:
        hay = " ".join(str(r.get(k) or "") for k in ("round_id", "received_by", "note")).lower()
        return needle in hay

    if needle:
        rows = [r for r in rows if _match(r)]
    if _use_memory():
        out = [dict(r) for r in rows[:limit]]
        for r in out:
            r["photo_count"] = sum(1 for p in _MEMORY_ROUND_PHOTOS if p.get("round_id") == r.get("round_id"))
        return out
    try:
        client = get_hq_receive_supabase_client()
        q = _table(client, "transport_rounds").select("*").order("received_at", desc=True)
        # Search is applied in Python, so widen the window when searching.
        db_rows = _rows(q.limit(1000 if needle else limit).execute())
        if needle:
            db_rows = [r for r in db_rows if _match(r)][:limit]
        ids = [str(r.get("round_id")) for r in db_rows if r.get("round_id")]
        counts: dict[str, int] = {}
        if ids:
            for p in _rows(_table(client, "transport_round_photos").select("round_id").in_("round_id", ids).execute()):
                counts[str(p.get("round_id"))] = counts.get(str(p.get("round_id")), 0) + 1
        for r in db_rows:
            r["photo_count"] = counts.get(str(r.get("round_id")), 0)
        return db_rows
    except Exception:
        out = [dict(r) for r in rows[:limit]]
        for r in out:
            r["photo_count"] = sum(1 for p in _MEMORY_ROUND_PHOTOS if p.get("round_id") == r.get("round_id"))
        return out


def add_transport_photo(payload: dict[str, Any]) -> dict[str, Any]:
    row = {
        "photo_id": str(payload.get("photo_id") or _uuid.uuid4()),
        "round_id": payload.get("round_id"),
        "storage_path": payload.get("storage_path"),
        "mime": payload.get("mime"),
        "sha256": payload.get("sha256"),
        "size_bytes": payload.get("size_bytes"),
        "created_at": _now(),
    }
    _MEMORY_ROUND_PHOTOS.append(row)
    if _use_memory():
        return dict(row)
    try:
        client = get_hq_receive_supabase_client()
        inserted = _first(_table(client, "transport_round_photos").insert(row).execute())
        if inserted:
            return dict(inserted)
    except Exception:
        pass
    return dict(row)


# ---- Transport rounds: strict writes (no silent fallback) ----
# The legacy helpers above swallow DB errors. The receive flow must only report
# success when data really persisted, so these raise ``HqReceiveError``.

def find_transport_round(round_id: str) -> dict[str, Any] | None:
    try:
        return get_transport_round(round_id)
    except HqReceiveError as exc:
        if exc.code == "not_found":
            return None
        raise
    except Exception as exc:
        raise HqReceiveError("db_failed", f"อ่านข้อมูลรอบรับของไม่สำเร็จ: {exc}") from exc


def insert_transport_round_strict(row: dict[str, Any]) -> dict[str, Any]:
    now = _now()
    data = {**row, "created_at": row.get("created_at") or now, "updated_at": now}
    if _use_memory():
        _MEMORY_ROUNDS[str(data["round_id"])] = dict(data)
        return dict(data)
    try:
        client = get_hq_receive_supabase_client()
        inserted = _first(_table(client, "transport_rounds").insert(data).execute())
    except Exception as exc:
        raise HqReceiveError("db_failed", f"บันทึกรอบรับของไม่สำเร็จ: {exc}") from exc
    if not inserted:
        raise HqReceiveError("db_failed", "บันทึกรอบรับของไม่สำเร็จ")
    return dict(inserted)


def update_transport_round_strict(round_id: str, values: dict[str, Any]) -> dict[str, Any]:
    data = {**values, "updated_at": _now()}
    if _use_memory():
        row = _MEMORY_ROUNDS.get(round_id)
        if not row:
            raise HqReceiveError("not_found", "ไม่พบรอบรับของ")
        row.update(data)
        return dict(row)
    try:
        client = get_hq_receive_supabase_client()
        updated = _first(_table(client, "transport_rounds").update(data).eq("round_id", round_id).execute())
    except Exception as exc:
        raise HqReceiveError("db_failed", f"แก้ไขรอบรับของไม่สำเร็จ: {exc}") from exc
    if not updated:
        raise HqReceiveError("not_found", "ไม่พบรอบรับของ")
    return dict(updated)


def delete_transport_round_strict(round_id: str) -> None:
    """Roll back a half-saved round (cascades to photos/events)."""
    if _use_memory():
        _MEMORY_ROUNDS.pop(round_id, None)
        _MEMORY_ROUND_PHOTOS[:] = [p for p in _MEMORY_ROUND_PHOTOS if p.get("round_id") != round_id]
        _MEMORY_ROUND_EVENTS[:] = [e for e in _MEMORY_ROUND_EVENTS if e.get("round_id") != round_id]
        return
    try:
        client = get_hq_receive_supabase_client()
        _table(client, "transport_rounds").delete().eq("round_id", round_id).execute()
    except Exception:
        pass


def insert_transport_photos_strict(photos: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not photos:
        return []
    now = _now()
    rows = [
        {
            "photo_id": str(p.get("photo_id") or _uuid.uuid4()),
            "round_id": p.get("round_id"),
            "storage_path": p.get("storage_path"),
            "mime": p.get("mime"),
            "sha256": p.get("sha256"),
            "size_bytes": p.get("size_bytes"),
            "created_at": now,
        }
        for p in photos
    ]
    if _use_memory():
        _MEMORY_ROUND_PHOTOS.extend(rows)
        return [dict(r) for r in rows]
    try:
        client = get_hq_receive_supabase_client()
        inserted = _rows(_table(client, "transport_round_photos").insert(rows).execute())
    except Exception as exc:
        raise HqReceiveError("db_failed", f"บันทึกรูปไม่สำเร็จ: {exc}") from exc
    if len(inserted) != len(rows):
        raise HqReceiveError("db_failed", "บันทึกรูปไม่ครบ")
    return inserted


def add_transport_event_strict(round_id: str, *, action: str, actor: str, actor_id: str = "",
                               changes: dict[str, Any] | None = None) -> dict[str, Any]:
    row = {
        "event_id": str(_uuid.uuid4()),
        "round_id": round_id,
        "action": action,
        "actor": (actor or "")[:80],
        "actor_id": (actor_id or "")[:80],
        "changes": changes or {},
        "created_at": _now(),
    }
    if _use_memory():
        _MEMORY_ROUND_EVENTS.append(row)
        return dict(row)
    try:
        client = get_hq_receive_supabase_client()
        inserted = _first(_table(client, "transport_round_events").insert(row).execute())
    except Exception as exc:
        raise HqReceiveError("db_failed", f"บันทึกประวัติการแก้ไขไม่สำเร็จ: {exc}") from exc
    return dict(inserted or row)


def delete_transport_event(event_id: str) -> None:
    if _use_memory():
        _MEMORY_ROUND_EVENTS[:] = [e for e in _MEMORY_ROUND_EVENTS if e.get("event_id") != event_id]
        return
    try:
        client = get_hq_receive_supabase_client()
        _table(client, "transport_round_events").delete().eq("event_id", event_id).execute()
    except Exception:
        pass


# ---- Amend a confirmed receipt (edit history in hq_receive.receipt_amendments) ----
_MEMORY_AMENDMENTS: list[dict[str, Any]] = []

_AMEND_RECEIPT_KEYS = (
    "vendor_acctno",
    "vendor_name",
    "vendor_billno",
    "vendor_bill_date",
    "receive_date",
    "pay_method",
    "po_docnos",
    "subtotal",
    "discount",
    "vat",
    "net",
    "notes",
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
    # When amend renames PARTS9 BILLNO (trunc vendor invoice), persist the new key.
    "pimas_billno",
)


def assert_amendment_log_ready() -> None:
    """Fail *before* PARTS9 is touched when the edit-history table is not available."""
    if _use_memory():
        return
    try:
        client = get_hq_receive_supabase_client()
        _table(client, "receipt_amendments").select("amendment_id").limit(1).execute()
    except Exception as exc:
        raise HqReceiveError(
            "migration_missing",
            "ยังไม่ได้ติดตั้งตารางประวัติการแก้ไขบิล (hq_receive.receipt_amendments) — "
            "ยังไม่แก้ไขบิล กรุณาแจ้งทีมไอที",
        ) from exc


def _receipt_with_lines(row: dict[str, Any], *, rid: str) -> dict[str, Any]:
    """Attach line rows for memory or Supabase receipt payloads."""
    out = dict(row)
    if rid in _MEMORY or _use_memory():
        out["lines"] = list(row.get("lines") or [])
        return out
    client = get_hq_receive_supabase_client()
    out["lines"] = _rows(
        _table(client, "lines").select("*").eq("receipt_id", rid).order("line_no").execute()
    )
    return out


def unlock_receipt(
    receipt_id: str,
    *,
    actor: str,
    reason: str = "",
) -> dict[str, Any]:
    """Atomically move confirmed → editing (soft unlock for key-in amend).

    Idempotent when already ``editing`` so admin/exec can re-open key-in without
    getting ``not_unlockable`` after a prior unlock (or a stuck unlock UI).
    """
    rid = str(receipt_id or "").strip()
    _require_supabase_active(receipt_id=rid)
    reason_s = (reason or "").strip()[:200]
    patch = {
        "status": "editing",
        "unlocked_at": _now(),
        "unlocked_by": (actor or "")[:80],
        "unlock_reason": reason_s or None,
        "updated_by": actor,
        "updated_at": _now(),
    }
    if rid in _MEMORY or _use_memory():
        row = _MEMORY.get(rid)
        if not row:
            raise HqReceiveError("not_found", "ไม่พบใบรับสินค้า")
        status = str(row.get("status") or "")
        if status == "editing":
            # Already unlocked — refresh reason if provided, keep editing.
            if reason_s:
                row["unlock_reason"] = reason_s
                row["unlocked_by"] = (actor or "")[:80]
                row["unlocked_at"] = row.get("unlocked_at") or _now()
                row["updated_by"] = actor
                row["updated_at"] = _now()
                _MEMORY[rid] = row
            return _receipt_with_lines(row, rid=rid)
        if status != "confirmed":
            raise HqReceiveError(
                "not_unlockable",
                _unlock_status_message(status),
            )
        if not str(row.get("pimas_billno") or "").strip():
            raise HqReceiveError("missing_billno", "บิลนี้ไม่มีเลขที่บิลในระบบเก่า — ปลดล็อกไม่ได้")
        row.update(patch)
        _MEMORY[rid] = row
        return dict(row)
    client = get_hq_receive_supabase_client()
    existing = _first(
        _table(client, "receipts").select("*").eq("receipt_id", rid).limit(1).execute()
    )
    if not existing:
        raise HqReceiveError("not_found", "ไม่พบใบรับสินค้า")
    status = str(existing.get("status") or "")
    if status == "editing":
        if reason_s:
            refreshed = _first(
                _table(client, "receipts")
                .update(
                    {
                        "unlock_reason": reason_s,
                        "unlocked_by": (actor or "")[:80],
                        "updated_by": actor,
                        "updated_at": _now(),
                    }
                )
                .eq("receipt_id", rid)
                .eq("status", "editing")
                .execute()
            )
            if refreshed:
                existing = refreshed
        return _receipt_with_lines(existing, rid=rid)
    if status != "confirmed":
        raise HqReceiveError(
            "not_unlockable",
            _unlock_status_message(status),
        )
    if not str(existing.get("pimas_billno") or "").strip():
        raise HqReceiveError("missing_billno", "บิลนี้ไม่มีเลขที่บิลในระบบเก่า — ปลดล็อกไม่ได้")
    try:
        updated = _first(
            _table(client, "receipts")
            .update(patch)
            .eq("receipt_id", rid)
            .eq("status", "confirmed")
            .execute()
        )
    except Exception as exc:
        # Live DB historically omitted 'editing' from hq_receive_receipts_status_check
        # (23514). Surface that as migration_missing instead of an opaque 500.
        msg = str(getattr(exc, "message", None) or exc)
        details = str(getattr(exc, "details", None) or "")
        code = str(getattr(exc, "code", None) or "")
        blob = f"{code} {msg} {details}".lower()
        if "23514" in blob or "hq_receive_receipts_status_check" in blob:
            raise HqReceiveError(
                "migration_missing",
                "ฐานข้อมูลยังไม่อนุญาตสถานะปลดล็อกแก้ไข (editing) — "
                "แจ้งทีมไอทีให้ apply migration hq_receive_status_editing",
            ) from exc
        raise
    if not updated:
        # Race: another session unlocked or claimed — re-read and allow editing.
        again = _first(
            _table(client, "receipts").select("*").eq("receipt_id", rid).limit(1).execute()
        )
        if again and str(again.get("status") or "") == "editing":
            return _receipt_with_lines(again, rid=rid)
        raise HqReceiveError("not_unlockable", "บิลนี้กำลังถูกแก้ไขอยู่ — ลองใหม่ภายหลัง")
    return _receipt_with_lines(updated, rid=rid)


def _unlock_status_message(status: str) -> str:
    if status == "confirming":
        return (
            "บิลนี้กำลังบันทึกการแก้ไขอยู่ หรือค้างสถานะหลังบันทึกไม่สำเร็จ — "
            "รอสักครู่แล้วลองใหม่ หรือแจ้งทีมไอที (ห้ามรับเข้าซ้ำ)"
        )
    if status == "canceled":
        return "บิลนี้ถูกยกเลิกแล้ว — ปลดล็อกไม่ได้"
    if status == "draft":
        return "บิลร่างแก้ได้ในหน้าคีย์สินค้า โดยไม่ต้องปลดล็อก"
    return "ปลดล็อกได้เฉพาะบิลที่ยืนยันรับเข้าแล้ว"


def lock_receipt(receipt_id: str, *, actor: str) -> dict[str, Any]:
    """Abandon soft unlock: editing → confirmed without PARTS9 writes."""
    rid = str(receipt_id or "").strip()
    _require_supabase_active(receipt_id=rid)
    patch = {
        "status": "confirmed",
        "updated_by": actor,
        "updated_at": _now(),
    }
    if rid in _MEMORY or _use_memory():
        row = _MEMORY.get(rid)
        if not row:
            raise HqReceiveError("not_found", "ไม่พบใบรับสินค้า")
        if row.get("status") != "editing":
            raise HqReceiveError("not_editing", "บิลนี้ไม่ได้ปลดล็อกแก้ไขอยู่")
        row.update(patch)
        _MEMORY[rid] = row
        return dict(row)
    client = get_hq_receive_supabase_client()
    updated = _first(
        _table(client, "receipts")
        .update(patch)
        .eq("receipt_id", rid)
        .eq("status", "editing")
        .execute()
    )
    if not updated:
        existing = _first(
            _table(client, "receipts").select("status").eq("receipt_id", rid).limit(1).execute()
        )
        if not existing:
            raise HqReceiveError("not_found", "ไม่พบใบรับสินค้า")
        raise HqReceiveError("not_editing", "บิลนี้ไม่ได้ปลดล็อกแก้ไขอยู่")
    updated["lines"] = _rows(
        _table(client, "lines").select("*").eq("receipt_id", rid).order("line_no").execute()
    )
    return updated


def amend_refused_message(status: str, *, has_confirmed_at: bool = False) -> str:
    """Human message when amend is refused because overlay status is not ``editing``."""
    if status == "confirmed":
        return (
            "แก้ไขบิลได้เมื่อปลดล็อกแล้วเท่านั้น — ให้ admin/exec ปลดล็อกก่อน "
            "(บิลร่างให้แก้ในหน้าคีย์สินค้า)"
        )
    if status == "confirming" and has_confirmed_at:
        return (
            "บิลนี้กำลังบันทึกการแก้ไขอยู่ หรือค้างหลังบันทึกไม่สำเร็จ — "
            "รอสักครู่แล้วลองใหม่ หรือแจ้งทีมไอที (ห้ามรับเข้า/ปลดล็อกซ้ำตอนนี้)"
        )
    if status == "confirming":
        return "บิลนี้กำลังยืนยันรับเข้าอยู่ — รอให้เสร็จก่อนแล้วค่อยแก้ไข"
    if status == "canceled":
        return "บิลนี้ถูกยกเลิกแล้ว แก้ไขไม่ได้"
    if status == "draft":
        return "บิลร่างให้แก้ในหน้าคีย์สินค้า แล้วกดยืนยันรับเข้า (ไม่ใช้บันทึกการแก้ไข)"
    return (
        "แก้ไขบิลได้เมื่อปลดล็อกแล้วเท่านั้น — ให้ admin/exec ปลดล็อกก่อน "
        "(บิลร่างให้แก้ในหน้าคีย์สินค้า)"
    )


def claim_amend(
    receipt_id: str, *, actor: str, from_status: str = "editing"
) -> dict[str, Any]:
    """Atomically move editing → confirming so two edits cannot overlap.

    Soft-unlock (confirmed → editing) is required first; direct amend from confirmed is refused.
    A bill-number-only edit needs no unlock and claims from the status it read.
    """
    rid = str(receipt_id or "").strip()
    _require_supabase_active(receipt_id=rid)
    if rid in _MEMORY or _use_memory():
        row = _MEMORY.get(rid)
        if not row:
            raise HqReceiveError("not_found", "ไม่พบใบรับสินค้า")
        if row.get("status") != from_status:
            raise HqReceiveError(
                "not_amendable",
                amend_refused_message(
                    str(row.get("status") or ""),
                    has_confirmed_at=bool(row.get("confirmed_at")),
                ),
            )
        row["status"] = "confirming"
        row["updated_by"] = actor
        row["updated_at"] = _now()
        _MEMORY[rid] = row
        return dict(row)
    client = get_hq_receive_supabase_client()
    updated = _first(
        _table(client, "receipts")
        .update({"status": "confirming", "updated_by": actor, "updated_at": _now()})
        .eq("receipt_id", rid)
        .eq("status", from_status)
        .execute()
    )
    if not updated:
        existing = _first(
            _table(client, "receipts")
            .select("status,confirmed_at")
            .eq("receipt_id", rid)
            .limit(1)
            .execute()
        )
        st = str((existing or {}).get("status") or "")
        raise HqReceiveError(
            "not_amendable",
            amend_refused_message(
                st, has_confirmed_at=bool((existing or {}).get("confirmed_at"))
            ),
        )
    return updated


def release_amend_claim(receipt_id: str, *, actor: str, to_status: str = "editing") -> None:
    """Back to the claimed-from status after an edit that failed *before* PARTS9 changed."""
    import logging

    rid = str(receipt_id or "").strip()
    if rid in _MEMORY or _use_memory():
        row = _MEMORY.get(rid)
        if row and row.get("status") == "confirming":
            row["status"] = to_status
            row["updated_by"] = actor
            row["updated_at"] = _now()
        return
    try:
        client = get_hq_receive_supabase_client()
        _table(client, "receipts").update(
            {"status": to_status, "updated_by": actor, "updated_at": _now()}
        ).eq("receipt_id", rid).eq("status", "confirming").execute()
    except Exception:
        logger.exception(
            "release_amend_claim failed for receipt %s — may stay confirming", rid
        )


def _missing_column_name(exc: BaseException) -> str | None:
    """Parse PostgREST PGRST204 'Could not find the X column' (schema not migrated yet)."""
    msg = ""
    code = ""
    if isinstance(exc, dict):
        msg = str(exc.get("message") or "")
        code = str(exc.get("code") or "")
    else:
        msg = str(getattr(exc, "message", "") or exc)
        code = str(getattr(exc, "code", "") or "")
        # postgrest.APIError often stringifies as dict repr
        if "PGRST204" in msg and not code:
            code = "PGRST204"
    if code and code != "PGRST204" and "PGRST204" not in msg:
        return None
    # Could not find the 'mtp' column of 'lines' in the schema cache
    m = re.search(r"Could not find the '([^']+)' column", msg)
    return m.group(1) if m else None


def _strip_line_column(rows: list[dict[str, Any]], column: str) -> list[dict[str, Any]]:
    return [{k: v for k, v in row.items() if k != column} for row in rows]


def write_line_rows_tolerating_missing_columns(mutate_rows, do_write) -> None:
    """Retry ``do_write(rows)`` after stripping columns PostgREST says are missing."""
    rows = mutate_rows()
    dropped: set[str] = set()
    while True:
        try:
            do_write(rows)
            return
        except Exception as exc:  # noqa: BLE001 - schema drift before migration
            col = _missing_column_name(exc)
            if not col or col in dropped:
                raise
            dropped.add(col)
            rows = _strip_line_column(rows, col)


def replace_receipt_lines(client: Any, receipt_id: str, line_rows: list[dict[str, Any]]) -> None:
    """Replace overlay lines without wipe-then-insert.

    Updates matching ``line_no`` in place, inserts new numbers, then deletes orphans.
    If a write fails mid-way, previously kept lines remain — the bill never goes empty
    just because an optional column (e.g. ``mtp``) is missing from the schema cache.
    """
    rid = str(receipt_id or "").strip()
    existing = _rows(
        _table(client, "lines")
        .select("line_id,line_no")
        .eq("receipt_id", rid)
        .order("line_no", desc=False)
        .execute()
    )
    by_no: dict[int, dict[str, Any]] = {}
    for row in existing:
        try:
            by_no[int(row.get("line_no"))] = row
        except (TypeError, ValueError):
            continue

    keep_ids: set[str] = set()
    to_insert: list[dict[str, Any]] = []
    for row in line_rows:
        try:
            no = int(row.get("line_no"))
        except (TypeError, ValueError):
            continue
        old = by_no.get(no)
        if old and old.get("line_id"):
            line_id = str(old["line_id"])
            patch = {
                k: v
                for k, v in row.items()
                if k not in {"receipt_id", "line_id", "line_no", "created_at"}
            }

            def _update(rows: list[dict[str, Any]], *, _lid=line_id) -> None:
                body = rows[0] if rows else {}
                _table(client, "lines").update(body).eq("line_id", _lid).execute()

            write_line_rows_tolerating_missing_columns(lambda p=patch: [dict(p)], _update)
            keep_ids.add(line_id)
        else:
            to_insert.append(dict(row))

    if to_insert:

        def _insert(rows: list[dict[str, Any]]) -> None:
            if rows:
                _table(client, "lines").insert(rows).execute()

        write_line_rows_tolerating_missing_columns(lambda: [dict(r) for r in to_insert], _insert)

    for row in existing:
        lid = str(row.get("line_id") or "")
        if lid and lid not in keep_ids:
            _table(client, "lines").delete().eq("line_id", lid).execute()


def _amendment_row(receipt_id: str, audit: dict[str, Any], actor: str) -> dict[str, Any]:
    return {
        "amendment_id": str(audit.get("amendment_id") or "").strip() or str(_uuid.uuid4()),
        "receipt_id": receipt_id,
        "pimas_billno": audit.get("pimas_billno"),
        "amended_by": (actor or "")[:80],
        "amended_at": audit.get("amended_at") or _now(),
        "reason": audit.get("reason"),
        "changes": normalize_amendment_changes(audit.get("changes")),
        "before": audit.get("before") or {},
        "after": audit.get("after") or {},
        "parts9": audit.get("parts9") or {},
        "sticker_increase": bool(audit.get("sticker_increase")),
    }


def _remember_amendment(row_audit: dict[str, Any]) -> None:
    for i, prev in enumerate(_MEMORY_AMENDMENTS):
        if prev.get("amendment_id") == row_audit["amendment_id"]:
            _MEMORY_AMENDMENTS[i] = row_audit
            return
    _MEMORY_AMENDMENTS.insert(0, row_audit)


def record_amendment(receipt_id: str, audit: dict[str, Any], *, actor: str) -> None:
    """Add a ประวัติการแก้ไข row without touching the receipt (its credit note was edited)."""
    row_audit = _amendment_row(receipt_id, audit, actor)
    if _use_memory():
        _remember_amendment(row_audit)
        return
    _table(get_hq_receive_supabase_client(), "receipt_amendments").upsert(
        row_audit, on_conflict="amendment_id"
    ).execute()


def amend_receipt(
    receipt_id: str,
    *,
    body: dict[str, Any],
    lines: list[dict[str, Any]] | None,
    audit: dict[str, Any],
    actor: str,
) -> dict[str, Any]:
    """Persist an amendment on a receipt held in the amend claim (status confirming).

    ``lines=None`` is a header-only edit: line rows and header discounts are left untouched.

    The audit row (before/after snapshot) is written first so the history exists even if a
    later step fails. ``amendment_id`` must be stable across retries of the same edit so
    Supabase/memory does not grow duplicate ประวัติการแก้ไข rows. Existing ``line_no``
    values are kept so putaway logs stay attached.

    Line rows are updated in place (not delete-all then insert) so a PostgREST schema
    error cannot wipe the product list after PARTS9 already committed.
    """
    from src.hq_receive.db import _line_row

    rid = str(receipt_id or "").strip()
    row_audit = _amendment_row(rid, audit, actor)
    header_only = lines is None
    used = {int(ln.get("line_no")) for ln in lines or [] if ln.get("line_no")}
    next_no = (max(used) if used else 0) + 10
    line_rows: list[dict[str, Any]] = []
    seen: set[int] = set()
    for ln in lines or []:
        no = int(ln.get("line_no") or 0)
        if not no or no in seen:
            no = next_no
            next_no += 10
        seen.add(no)
        line_rows.append(_line_row(rid, no, ln))
    line_rows.sort(key=lambda r: r["line_no"])
    patch = {k: body[k] for k in _AMEND_RECEIPT_KEYS if k in body}
    # Successful amend ends unlock: back to confirmed; keep unlock_* for audit trail.
    patch.update({"status": "confirmed", "updated_by": actor, "updated_at": _now()})

    if rid in _MEMORY or _use_memory():
        row = _MEMORY.get(rid)
        if not row:
            raise HqReceiveError("not_found", "ไม่พบใบรับสินค้า")
        _remember_amendment(row_audit)
        row.update(patch)
        if not header_only:
            if body.get("header_discounts") or row.get("header_discounts"):
                row["header_discounts"] = body.get("header_discounts")
            row["lines"] = line_rows
        _MEMORY[rid] = row
        out = dict(row)
        out["_storage"] = "memory"
        return out

    client = get_hq_receive_supabase_client()
    try:
        # Upsert by amendment_id: retries after a partial failure must not insert a
        # second ประวัติ row for the same logical edit.
        _table(client, "receipt_amendments").upsert(
            row_audit, on_conflict="amendment_id"
        ).execute()
        existing = _first(
            _table(client, "receipts").select("*").eq("receipt_id", rid).limit(1).execute()
        )
        if not header_only and (body.get("header_discounts") or existing.get("header_discounts")):
            patch["header_discounts"] = body.get("header_discounts")
        updated = _first(_table(client, "receipts").update(patch).eq("receipt_id", rid).execute())
        if not updated:
            raise HqReceiveError("supabase_write_failed", "ไม่พบใบรับสินค้าในฐานข้อมูลใหม่ระหว่างบันทึกการแก้ไข")
        if not header_only:
            replace_receipt_lines(client, rid, line_rows)
    except HqReceiveError:
        raise
    except Exception as exc:
        raise HqReceiveError("supabase_write_failed", f"บันทึกการแก้ไขลงฐานข้อมูลใหม่ไม่สำเร็จ: {exc}") from exc
    if not header_only:
        updated["lines"] = line_rows
    updated["_storage"] = "supabase"
    return updated


def normalize_amendment_changes(raw: Any) -> list[dict[str, Any]]:
    """Ensure amendment ``changes`` is always a list of diff dicts for the history UI.

    Normal amends store a list. Support overlays sometimes stored a single JSON object
    (e.g. ``{"kind":"overlay_only_reconcile","net_before":…}``); the detail page calls
    ``changes.slice``, so a non-list crashes bill detail.
    """
    if isinstance(raw, list):
        return [c for c in raw if isinstance(c, dict)]
    if not isinstance(raw, dict) or not raw:
        return []

    out: list[dict[str, Any]] = []
    used: set[str] = set()

    if "net_before" in raw or "net_after" in raw:
        out.append(
            {
                "scope": "header",
                "field": "net",
                "label": "ยอดสุทธิ",
                "old": raw.get("net_before"),
                "new": raw.get("net_after"),
            }
        )
        used.update({"net_before", "net_after"})

    for key, value in list(raw.items()):
        m = re.match(r"^(line_(\d+))_amount_before$", str(key))
        if not m:
            continue
        prefix, line_no = m.group(1), int(m.group(2))
        after_key = f"{prefix}_amount_after"
        bcode_key = f"{prefix}_bcode"
        out.append(
            {
                "scope": "line",
                "action": "changed",
                "line_no": line_no,
                "bcode": str(raw.get(bcode_key) or ""),
                "field": "line_total",
                "label": "มูลค่ารายการ",
                "old": value,
                "new": raw.get(after_key),
            }
        )
        used.update({key, after_key, bcode_key})

    for key, value in raw.items():
        k = str(key)
        if k in used or k == "kind":
            continue
        if k.endswith("_before") or k.endswith("_after") or k.endswith("_bcode"):
            continue
        out.append(
            {
                "scope": "header",
                "field": k,
                "label": k,
                "old": None,
                "new": value,
            }
        )

    if not out and raw.get("kind") is not None:
        out.append(
            {
                "scope": "header",
                "field": "kind",
                "label": "ประเภท",
                "old": None,
                "new": raw.get("kind"),
            }
        )
    return out


def _amendment_row_for_api(row: dict[str, Any]) -> dict[str, Any]:
    out = dict(row)
    out["changes"] = normalize_amendment_changes(out.get("changes"))
    return out


def list_amendments(receipt_id: str, *, limit: int = 50) -> list[dict[str, Any]]:
    rid = str(receipt_id or "").strip()
    mem = [
        _amendment_row_for_api(r)
        for r in _MEMORY_AMENDMENTS
        if str(r.get("receipt_id") or "") == rid
    ]
    if _use_memory():
        return mem[:limit]
    try:
        client = get_hq_receive_supabase_client()
        return [
            _amendment_row_for_api(r)
            for r in _rows(
                _table(client, "receipt_amendments")
                .select("*")
                .eq("receipt_id", rid)
                .order("amended_at", desc=True)
                .limit(limit)
                .execute()
            )
        ]
    except Exception:  # noqa: BLE001 - history display only
        return mem[:limit]


def sticker_increase_map() -> dict[str, str]:
    """receipt_id → latest edit time that raised the printable qty (one query; best effort)."""
    out: dict[str, str] = {}

    def keep(rows: list[dict[str, Any]]) -> None:
        for r in rows:
            rid = str(r.get("receipt_id") or "")
            at = str(r.get("amended_at") or "")
            if rid and at and r.get("sticker_increase") and at > out.get(rid, ""):
                out[rid] = at

    keep(_MEMORY_AMENDMENTS)
    if _use_memory():
        return out
    try:
        client = get_hq_receive_supabase_client()
        keep(
            _rows(
                _table(client, "receipt_amendments")
                .select("receipt_id,amended_at,sticker_increase")
                .eq("sticker_increase", True)
                .limit(1000)
                .execute()
            )
        )
    except Exception:  # noqa: BLE001 - advisory: without it the queue behaves as before
        pass
    return out
