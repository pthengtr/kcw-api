"""Supabase overlays: drafts, special_order, backorder."""

from __future__ import annotations

import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Any

log = logging.getLogger("kcw.counter_sale.db")


def _client():
    url = (os.getenv("SUPABASE_URL") or "").strip()
    key = (os.getenv("SUPABASE_SERVICE_ROLE_KEY") or "").strip()
    if not url or not key:
        return None
    try:
        from supabase import create_client

        return create_client(url, key)
    except Exception:
        log.exception("supabase client failed")
        return None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---- drafts -----------------------------------------------------------------

def save_draft(row: dict[str, Any]) -> dict[str, Any]:
    client = _client()
    if client is None:
        raise RuntimeError("Supabase not configured")
    payload = dict(row)
    payload.setdefault("id", str(uuid.uuid4()))
    payload["updated_at"] = _now()
    if "created_at" not in payload:
        payload["created_at"] = payload["updated_at"]
    client.schema("counter_sale").table("drafts").upsert(payload).execute()
    return payload


def get_draft(draft_id: str) -> dict[str, Any] | None:
    client = _client()
    if client is None:
        return None
    res = (
        client.schema("counter_sale")
        .table("drafts")
        .select("*")
        .eq("id", draft_id)
        .limit(1)
        .execute()
    )
    rows = res.data or []
    return rows[0] if rows else None


def claim_draft_idempotency(draft_id: str, idem_key: str) -> dict[str, Any] | None:
    """Return existing posted result if same idempotency key already claimed."""
    draft = get_draft(draft_id)
    if not draft:
        return None
    if draft.get("idempotency_key") == idem_key and draft.get("status") == "posted":
        return draft
    if draft.get("status") == "posted":
        raise RuntimeError("draft already posted with a different key")
    return None


# ---- special_order ----------------------------------------------------------

def list_soft_products(*, active_only: bool = True, limit: int = 200) -> list[dict[str, Any]]:
    client = _client()
    if client is None:
        return []
    q = client.schema("special_order").table("products").select("*").order("updated_at", desc=True).limit(limit)
    if active_only:
        q = q.eq("status", "active")
    return list((q.execute().data) or [])


def upsert_soft_product(row: dict[str, Any]) -> dict[str, Any]:
    client = _client()
    if client is None:
        raise RuntimeError("Supabase not configured")
    payload = dict(row)
    if not payload.get("id"):
        payload["id"] = str(uuid.uuid4())
    if not payload.get("sku"):
        payload["sku"] = _next_soft_sku(client)
    payload["updated_at"] = _now()
    payload.setdefault("created_at", payload["updated_at"])
    payload.setdefault("status", "active")
    client.schema("special_order").table("products").upsert(payload).execute()
    return payload


def _next_soft_sku(client) -> str:
    res = (
        client.schema("special_order")
        .table("products")
        .select("sku")
        .like("sku", "SP-%")
        .order("sku", desc=True)
        .limit(1)
        .execute()
    )
    rows = res.data or []
    seq = 1
    if rows:
        raw = str(rows[0].get("sku") or "")
        try:
            seq = int(raw.split("-", 1)[1]) + 1
        except Exception:
            seq = 1
    return f"SP-{seq:06d}"


def get_soft_product(product_id: str) -> dict[str, Any] | None:
    client = _client()
    if client is None:
        return None
    res = (
        client.schema("special_order")
        .table("products")
        .select("*")
        .eq("id", product_id)
        .limit(1)
        .execute()
    )
    rows = res.data or []
    return rows[0] if rows else None


def promote_soft_product(product_id: str, bcode: str, *, promoted_by: str) -> dict[str, Any]:
    row = get_soft_product(product_id)
    if not row:
        raise RuntimeError("soft product not found")
    payload = {
        **row,
        "promoted_bcode": (bcode or "").strip(),
        "status": "promoted",
        "promoted_at": _now(),
        "promoted_by": promoted_by,
        "updated_at": _now(),
    }
    return upsert_soft_product(payload)


def list_special_orders(
    *,
    branch: str | None = None,
    status: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    client = _client()
    if client is None:
        return []
    q = (
        client.schema("special_order")
        .table("orders")
        .select("*, products:product_id(*)")
        .order("updated_at", desc=True)
        .limit(limit)
    )
    if branch:
        q = q.eq("branch", branch.upper())
    if status:
        q = q.eq("status", status)
    return list((q.execute().data) or [])


def upsert_special_order(row: dict[str, Any]) -> dict[str, Any]:
    client = _client()
    if client is None:
        raise RuntimeError("Supabase not configured")
    payload = dict(row)
    payload.setdefault("id", str(uuid.uuid4()))
    payload.setdefault("status", "pending")
    payload["updated_at"] = _now()
    payload.setdefault("created_at", payload["updated_at"])
    client.schema("special_order").table("orders").upsert(payload).execute()
    return payload


def get_special_order(order_id: str) -> dict[str, Any] | None:
    client = _client()
    if client is None:
        return None
    res = (
        client.schema("special_order")
        .table("orders")
        .select("*, products:product_id(*)")
        .eq("id", order_id)
        .limit(1)
        .execute()
    )
    rows = res.data or []
    return rows[0] if rows else None


# ---- backorder --------------------------------------------------------------

def list_holds(
    *,
    branch: str | None = None,
    bcode: str | None = None,
    status: str | None = None,
    limit: int = 100,
) -> list[dict[str, Any]]:
    client = _client()
    if client is None:
        return []
    q = (
        client.schema("backorder")
        .table("holds")
        .select("*")
        .order("updated_at", desc=True)
        .limit(limit)
    )
    if branch:
        q = q.eq("branch", branch.upper())
    if bcode:
        q = q.eq("bcode", bcode.strip())
    if status:
        q = q.eq("status", status)
    else:
        q = q.neq("status", "closed").neq("status", "canceled")
    return list((q.execute().data) or [])


def open_hold_count_for_bcode(bcode: str, *, branch: str | None = None) -> int:
    rows = list_holds(branch=branch, bcode=bcode, limit=500)
    return len([r for r in rows if r.get("status") not in {"closed", "canceled"}])


def upsert_hold(row: dict[str, Any]) -> dict[str, Any]:
    client = _client()
    if client is None:
        raise RuntimeError("Supabase not configured")
    payload = dict(row)
    payload.setdefault("id", str(uuid.uuid4()))
    payload.setdefault("status", "waiting")
    payload["updated_at"] = _now()
    payload.setdefault("created_at", payload["updated_at"])
    client.schema("backorder").table("holds").upsert(payload).execute()
    return payload


def get_hold(hold_id: str) -> dict[str, Any] | None:
    client = _client()
    if client is None:
        return None
    res = (
        client.schema("backorder")
        .table("holds")
        .select("*")
        .eq("id", hold_id)
        .limit(1)
        .execute()
    )
    rows = res.data or []
    return rows[0] if rows else None


def mark_hold_restock_notified(hold_id: str) -> None:
    hold = get_hold(hold_id)
    if not hold:
        return
    hold["restock_notified_at"] = _now()
    hold["status"] = "ready"
    hold["updated_at"] = _now()
    upsert_hold(hold)
