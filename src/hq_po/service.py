"""Confirm and cancel. Supabase holds the PO. ICLOW holds the ordered line."""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

logger = logging.getLogger(__name__)

from src.hq_po.config import get_hq_po_settings
from src.hq_po.db import (
    active_blocks_for_bcodes,
    block_product_vendor,
    clear_product_vendor_block,
    delete_waiting_drafts,
    find_original_share_link,
    get_hq_po_supabase_client,
    get_order,
    get_order_by_docno,
    insert_order,
    insert_waiting_action_audit,
    list_orders,
    list_waiting_action_audit,
    mark_line_canceled,
    mark_order_canceled,
    open_lines_for_iclow,
    reopen_stamp_failed_order,
    release_marks_for,
    upsert_extra_waiting_draft,
    upsert_release_mark,
    upsert_waiting_draft,
    waiting_drafts_for,
)
from src.hq_po.docno import make_docno, make_short_id
from src.hq_po.guards import (
    HqPoError,
    can_stamp_row,
    chosen_pack,
    plan_cancel,
    plan_confirm,
    plan_created,
    receive_view,
    release_badge,
    skip_already_open,
)
from src.hq_po.iclow_read import (
    fetch_bcode_suppliers,
    fetch_hold_rows,
    fetch_iclow_by_ids,
    fetch_incoming_lines,
    fetch_incoming_qty,
    fetch_live_vendors,
    thumb_url,
    fetch_ordered_product_rows,
    fetch_to_order_rows,
    fetch_sheet_products,
    fetch_unordered_bcodes,
    fetch_vendor_names,
    search_products,
    search_vendors,
    supplier_choices,
)
from src.hq_po.insight import (
    ai_recommendation,
    build_insight_only_item,
    clean_propose_meta,
    insight_only_lines,
    load_insight_policies,
    load_insight_policies_for,
    load_insight_policies_for_supplier,
)
from src.hq_po.stock import location_text
from src.hq_po.stamp import (
    cancel_created,
    cancel_incoming,
    cancel_waiting as cancel_waiting_iclow,
    dismiss_waiting as dismiss_waiting_iclow,
    insert_ordered_lines,
    mark_no_reorder as mark_no_reorder_icmas,
    release_to_waiting,
    revert_ordered,
    stamp_ordered,
    update_qtymin as update_qtymin_icmas,
)
from src.hq_po.suggest import (
    attach_catalog,
    build_insight_only,
    build_suggest,
    describe_holds,
    draft_stale_reasons,
    suppliers_for_bcode,
)


def suggest_payload() -> dict[str, Any]:
    settings = get_hq_po_settings()
    payload = build_suggest()
    payload["stamp_enabled"] = settings.stamp_enabled
    return payload


def insight_only_payload(*, force: bool = False) -> dict[str, Any]:
    return build_insight_only(force=force)


def _preflight_source(raw: dict[str, Any]) -> str:
    """Classify the confirm line so preflight uses the right order rules."""
    source = str(raw.get("source") or "").strip().lower()
    if source in ("insight", "iclow", "catalog", "peer", "history"):
        return source
    if raw.get("iclow_id") not in (None, "", 0, "0"):
        return "iclow"
    return "catalog"


def preflight_confirm_lines(lines: list[dict[str, Any]]) -> dict[str, Any]:
    """Re-read live stock + ค้างรับ before the staff confirms.

    Rules differ by line source so AI criteria are not forced onto L/O waits
    or manual adds. Missing / stale AI policy is never treated as stock covered.
    """
    from src.hq_po.stock import fetch_dual_stock, refresh_qtyoh2
    from src.transfer.insight import is_fresh

    requested: list[dict[str, Any]] = []
    codes: list[str] = []
    seen: set[str] = set()
    for raw in lines or []:
        bcode = str(raw.get("bcode") or "").strip()
        if not bcode:
            try:
                iclow_id = int(raw.get("iclow_id") or 0)
            except (TypeError, ValueError):
                iclow_id = 0
            if iclow_id > 0:
                live = fetch_iclow_by_ids([iclow_id]).get(iclow_id) or {}
                bcode = str(live.get("bcode") or "").strip()
        if not bcode:
            continue
        try:
            qty = float(raw.get("qty") or 0)
        except (TypeError, ValueError):
            qty = 0.0
        source = _preflight_source(raw)
        requested.append(
            {
                "bcode": bcode,
                "qty": qty,
                "iclow_id": raw.get("iclow_id"),
                "source": source,
            }
        )
        if bcode not in seen:
            seen.add(bcode)
            codes.append(bcode)
    if not codes:
        return {"items": [], "stock_ok": True}

    refresh_qtyoh2(codes)
    try:
        incoming = fetch_incoming_qty()
    except Exception:
        logger.warning("hq po preflight incoming read failed", exc_info=True)
        incoming = {}
    hq, syp, ok = fetch_dual_stock(codes, refresh=True)
    if not ok:
        return {
            "items": [],
            "stock_ok": False,
            "message": "อ่านสต็อกไม่สำเร็จ — ตรวจ PARTS9 ก่อนยืนยันสั่งซื้อ",
        }
    ai_codes = sorted(
        {row["bcode"] for row in requested if row["source"] == "insight"}
    )
    policies = load_insight_policies_for(ai_codes) if ai_codes else {}
    items: list[dict[str, Any]] = []
    for row in requested:
        bcode = row["bcode"]
        asked = float(row["qty"] or 0)
        source = row["source"]
        hq_meta = hq.get(bcode) or {}
        syp_meta = syp.get(bcode) or {}
        hq_qty = float(hq_meta.get("qtyoh2") or 0)
        syp_qty = float(syp_meta.get("qtyoh2") or 0)
        held = float(incoming.get(bcode) or 0)
        company = hq_qty + syp_qty
        try:
            L = float(hq_meta.get("qtymin") or 0)
        except (TypeError, ValueError):
            L = 0.0
        advice = None
        recommend: float | None = None
        reasons: list[str] = []

        if source == "insight":
            policy = policies.get(bcode)
            policy_live = bool(policy) and is_fresh(policy.get("generated_at"))
            if policy_live:
                mtp = hq_meta.get("mtp2") or syp_meta.get("mtp2")
                advice = ai_recommendation(
                    policy,
                    live_company=company,
                    mtp2=float(mtp) if mtp not in (None, "") else None,
                    incoming=held,
                )
                if advice:
                    recommend = float(advice["ai_qty"])
                    if asked > 0 and abs(recommend - asked) > 1e-6:
                        reasons.append("recommend_changed")
                elif asked > 0:
                    reasons.append("stock_covered")
            if held > 0:
                reasons.append("has_incoming")
        elif source in ("catalog", "peer", "history"):
            # Manual add: show live stock, warn only on duplicate-risk ค้างรับ.
            if held > 0:
                reasons.append("has_incoming")
        else:
            # รอสั่งปกติ (iclow): HQ ≤ L still qualifies — warn only when HQ > L
            # or an open ค้างรับ could cause a duplicate order.
            if L > 0 and hq_qty > L:
                reasons.append("above_l")
            if held > 0:
                reasons.append("has_incoming")

        items.append(
            {
                "bcode": bcode,
                "iclow_id": row.get("iclow_id"),
                "source": source,
                "requested_qty": asked,
                "recommend_qty": recommend if recommend and recommend > 0 else None,
                "hq_qtyoh2": hq_qty,
                "syp_qtyoh2": syp_qty,
                "hq_qtymin": L if L > 0 else None,
                "company_qtyoh2": company,
                "incoming_qty": held,
                "reason": (advice or {}).get("reason") if advice else "",
                "changed": bool(reasons),
                "change_reasons": reasons,
            }
        )
    return {"items": items, "stock_ok": True}


def _incoming_item(row: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
    vendor = str(row.get("vendor") or "").strip()
    return {
        "iclow_id": row.get("iclow_id"),
        "vendor": vendor,
        "vendor_name": names.get(vendor) or "",
        "bcode": row.get("bcode") or "",
        "descr": row.get("descr") or "",
        "qty": row.get("qty") or 0,
        "ui": row.get("ui") or "",
        "docno": row.get("docno") or "",
        "docdate": row.get("docdate") or "",
        "photo": thumb_url(str(row.get("bcode") or "")),
    }


def incoming_payload() -> dict[str, Any]:
    """ค้างรับ from PARTS9 ICLOW, including lines the old PO screen ordered."""
    try:
        rows = fetch_incoming_lines()
    except Exception as exc:
        raise HqPoError("vendor_mismatch", "อ่านค้างรับไม่ได้") from exc
    try:
        names = fetch_vendor_names([row.get("vendor") or "" for row in rows])
    except Exception:
        names = {}
    items = [_incoming_item(row, names) for row in rows]
    from src.hq_po.suggest import attach_catalog
    from src.hq_po.vendor_link import annotate_markable

    attach_catalog(items)
    annotate_markable(items, vendor_of=lambda row: row.get("vendor"))
    return {"items": items}


def product_insight_payload(bcode: str, site: str = "hq") -> dict[str, Any]:
    """Explorer product insight for one site. HQ and SYP are separate reads."""
    code = str(bcode or "").strip()
    if not code:
        raise HqPoError("missing", "ไม่มีรหัสสินค้า")
    site_l = "syp" if str(site or "").strip().lower() == "syp" else "hq"
    try:
        from src.parts9_explorer.insights import lookup_insight

        insight = lookup_insight(site_l, code)
    except Exception as exc:
        raise HqPoError("vendor_mismatch", "อ่าน insight ไม่ได้") from exc
    if not isinstance(insight, dict):
        insight = {"status": "no_movement", "bcode": code, "site": site_l}
    insight["bcode"] = code
    insight["site"] = site_l
    insight["photo"] = thumb_url(code)
    return insight


def product_purchase_history_payload(
    bcode: str, *, site: str = "hq", months: int = 0
) -> dict[str, Any]:
    from src.hq_po.trade_history import purchase_history

    return purchase_history(bcode, site=site, months=months)


def product_sales_history_payload(
    bcode: str, *, site: str = "hq", months: int = 0
) -> dict[str, Any]:
    from src.hq_po.trade_history import sales_history

    return sales_history(bcode, site=site, months=months)


def product_bill_detail_payload(
    *,
    kind: str,
    billno: str,
    site: str = "hq",
    bcode: str = "",
) -> dict[str, Any]:
    from src.hq_po.trade_history import bill_detail

    return bill_detail(kind=kind, billno=billno, site=site, bcode=bcode)


def release_incoming(iclow_id: int, kind: str) -> dict[str, Any]:
    """Cancel one ค้างรับ line and send it back to รอสั่ง with a status."""
    settings = get_hq_po_settings()
    if not settings.stamp_enabled:
        raise HqPoError(
            "stamp_disabled",
            "ยังไม่เปิด HQ_PO_ICLOW_STAMP_ENABLED จึงยังไม่ยกเลิกค้างรับ",
        )
    badge = release_badge(kind, "")
    if not badge:
        raise HqPoError("missing", "เลือกได้แค่เปลี่ยนเจ้าหรือสั่งย้ำเจ้าเดิม")
    try:
        iclow_n = int(iclow_id)
    except (TypeError, ValueError):
        raise HqPoError("missing", "ไม่พบแถว ICLOW") from None
    live = fetch_iclow_by_ids([iclow_n]).get(iclow_n)
    if not live:
        raise HqPoError("missing", f"ไม่พบ ICLOW {iclow_n}")
    if str(live.get("received") or "").strip().upper() == "Y":
        raise HqPoError("already_received", "รับของแล้ว ยกเลิกค้างรับไม่ได้")
    if str(live.get("canceled") or "").strip().upper() == "Y":
        raise HqPoError("missing", "รายการนี้ถูกยกเลิกแล้ว")
    if str(live.get("ordered") or "").strip().upper() != "Y":
        raise HqPoError("missing", "รายการนี้ไม่ได้อยู่ในค้างรับ")
    vendor = str(live.get("vendor") or "").strip()
    try:
        name = fetch_vendor_names([vendor]).get(vendor) or ""
    except Exception:
        name = ""
    client = get_hq_po_supabase_client()
    held = open_lines_for_iclow(client, [iclow_n]).get(iclow_n) or {}
    if held.get("line_id") and held.get("order_id"):
        mark_line_canceled(
            client,
            str(held["order_id"]),
            str(held["line_id"]),
            reason=badge["kind"],
        )
    release_to_waiting(iclow_n)
    upsert_release_mark(
        client,
        {
            "iclow_id": iclow_n,
            "bcode": str(live.get("bcode") or "").strip(),
            "kind": badge["kind"],
            "previous_vendor": vendor,
            "previous_vendor_name": name or None,
            "previous_docno": str(live.get("docno") or "").strip() or None,
        },
    )
    shown = release_badge(badge["kind"], vendor) or badge
    return {"iclow_id": iclow_n, "bcode": live.get("bcode") or "", "release": shown}


def drop_incoming(iclow_id: int) -> dict[str, Any]:
    """Take one ค้างรับ line off the list. It does not return to รอสั่ง."""
    settings = get_hq_po_settings()
    if not settings.stamp_enabled:
        raise HqPoError(
            "stamp_disabled",
            "ยังไม่เปิด HQ_PO_ICLOW_STAMP_ENABLED จึงยังไม่นำออกจากค้างรับ",
        )
    try:
        iclow_n = int(iclow_id)
    except (TypeError, ValueError):
        raise HqPoError("missing", "ไม่พบแถว ICLOW") from None
    live = fetch_iclow_by_ids([iclow_n]).get(iclow_n)
    if not live:
        raise HqPoError("missing", f"ไม่พบ ICLOW {iclow_n}")
    if str(live.get("received") or "").strip().upper() == "Y":
        raise HqPoError("already_received", "รับของแล้ว นำออกจากค้างรับไม่ได้")
    if str(live.get("canceled") or "").strip().upper() == "Y":
        raise HqPoError("missing", "รายการนี้ถูกยกเลิกแล้ว")
    if str(live.get("ordered") or "").strip().upper() != "Y":
        raise HqPoError("missing", "รายการนี้ไม่ได้อยู่ในค้างรับ")
    client = get_hq_po_supabase_client()
    held = open_lines_for_iclow(client, [iclow_n]).get(iclow_n) or {}
    if held.get("line_id") and held.get("order_id"):
        mark_line_canceled(
            client,
            str(held["order_id"]),
            str(held["line_id"]),
            reason="dropped",
        )
    cancel_incoming(iclow_n)
    return {"iclow_id": iclow_n, "bcode": live.get("bcode") or ""}


def _actor_bits(actor: dict[str, Any] | None) -> tuple[str | None, str | None]:
    if not isinstance(actor, dict):
        return None, None
    uid = str(actor.get("line_user_id") or "").strip() or None
    name = str(actor.get("display_name") or "").strip() or None
    return uid, name


def _record_waiting_audit(
    *,
    action: str,
    bcode: str,
    iclow_id: int | None = None,
    actor: dict[str, Any] | None = None,
    source: str = "hq-po",
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
) -> None:
    """Best-effort audit write. Never raises to callers."""
    code = str(bcode or "").strip()
    if not code:
        return
    line_user_id, display_name = _actor_bits(actor)
    try:
        insert_waiting_action_audit(
            get_hq_po_supabase_client(),
            action=action,
            bcode=code,
            iclow_id=iclow_id,
            line_user_id=line_user_id,
            display_name=display_name,
            source=source,
            before=before or {},
            after=after or {},
        )
    except Exception:
        logger.warning(
            "hq po waiting audit failed action=%s bcode=%s",
            action,
            code,
            exc_info=True,
        )


def dismiss_waiting_line(
    iclow_id: int,
    *,
    actor: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Set low stock to -1 and drop the product's open รอสั่ง ICLOW rows."""
    settings = get_hq_po_settings()
    if not settings.stamp_enabled:
        raise HqPoError(
            "stamp_disabled",
            "ยังไม่เปิด HQ_PO_ICLOW_STAMP_ENABLED จึงยังไม่นำออกจากรอสั่ง",
        )
    result = dismiss_waiting_iclow(iclow_id)
    try:
        client = get_hq_po_supabase_client()
        bcode = str(result.get("bcode") or "").strip()
        if bcode:
            delete_waiting_drafts(client, bcodes=[bcode])
        else:
            delete_waiting_drafts(client, iclow_ids=[int(result.get("iclow_id") or iclow_id)])
    except Exception:
        pass
    bcode = str(result.get("bcode") or "").strip()
    _record_waiting_audit(
        action="dismiss_waiting",
        bcode=bcode,
        iclow_id=int(result.get("iclow_id") or iclow_id),
        actor=actor,
        before={
            "qtymin": result.get("qtymin_before"),
            "canceled": "N",
        },
        after={
            "qtymin": result.get("qtymin"),
            "canceled": "Y",
            "iclow_canceled": result.get("iclow_canceled"),
        },
    )
    return result


def cancel_waiting_line(
    iclow_id: int,
    *,
    actor: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Cancel one รอสั่ง ICLOW row. Leaves QTYMIN alone for later low-stock passes."""
    settings = get_hq_po_settings()
    if not settings.stamp_enabled:
        raise HqPoError(
            "stamp_disabled",
            "ยังไม่เปิด HQ_PO_ICLOW_STAMP_ENABLED จึงยังไม่ยกเลิกรายการรอสั่ง",
        )
    result = cancel_waiting_iclow(iclow_id)
    try:
        delete_waiting_drafts(
            get_hq_po_supabase_client(),
            iclow_ids=[int(result.get("iclow_id") or iclow_id)],
        )
    except Exception:
        pass
    _record_waiting_audit(
        action="cancel_waiting",
        bcode=str(result.get("bcode") or "").strip(),
        iclow_id=int(result.get("iclow_id") or iclow_id),
        actor=actor,
        before={"canceled": "N"},
        after={"canceled": "Y"},
    )
    return result


def _draft_qty(value: Any) -> float:
    try:
        qty = float(value)
    except (TypeError, ValueError):
        raise HqPoError("bad_qty", "จำนวนไม่ถูกต้อง") from None
    if qty <= 0:
        raise HqPoError("bad_qty", "จำนวนต้องมากกว่า 0")
    return qty


def _draft_qtymin(value: Any) -> float | None:
    """Optional Low Stock override. None = leave PARTS9 L alone."""
    if value is None or value == "":
        return None
    try:
        qtymin = float(value)
    except (TypeError, ValueError):
        raise HqPoError("missing", "สต็อกต่ำ (L) ต้องเป็นตัวเลข") from None
    if qtymin != qtymin or qtymin <= 0:
        raise HqPoError("missing", "สต็อกต่ำ (L) ต้องมากกว่า 0")
    return qtymin


def _draft_base_vendor(raw: str) -> str:
    """Snapshot the APMAS account settle would show, so refresh is not 'stale'."""
    code = str(raw or "").strip()
    if not code:
        return ""
    try:
        from src.hq_po.vendor_link import _codes_to_check, resolve_vendor

        live = fetch_live_vendors(_codes_to_check([code]))
        resolved = resolve_vendor(code, set(live))
        if resolved["status"] in ("linked", "trail"):
            return str(resolved["acctno"] or "").strip()
    except Exception:
        pass
    return code


def save_waiting_draft(
    iclow_id: int,
    *,
    qty: Any,
    vendor: str = "",
    vendor_name: str | None = None,
    ui: str | None = None,
    qtymin: Any = None,
    updated_by: str | None = None,
) -> dict[str, Any]:
    """Autosave qty / vendor / optional L for one waiting line. Shared by every staff session."""
    try:
        iclow_n = int(iclow_id)
    except (TypeError, ValueError):
        raise HqPoError("missing", "ไม่พบแถว ICLOW") from None
    if iclow_n <= 0:
        raise HqPoError("missing", "ไม่พบแถว ICLOW")
    live = fetch_iclow_by_ids([iclow_n]).get(iclow_n)
    if not live:
        raise HqPoError("missing", f"ไม่พบ ICLOW {iclow_n}")
    if str(live.get("canceled") or "").strip().upper() == "Y":
        raise HqPoError("missing", "รายการนี้ถูกยกเลิกแล้ว")
    if str(live.get("ordered") or "").strip().upper() == "Y":
        raise HqPoError("already_ordered", "รายการนี้อยู่ในค้างรับ ไม่ใช่รายการรอสั่ง")
    bcode = str(live.get("bcode") or "").strip()
    if not bcode:
        raise HqPoError("missing", "แถวนี้ไม่มีรหัสสินค้า")
    qty_n = _draft_qty(qty)
    qtymin_n = _draft_qtymin(qtymin)
    vendor_acct = str(vendor or "").strip()
    unit = str(ui or "").strip() or None
    name = str(vendor_name or "").strip() or None
    live_vendor = str(live.get("vendor") or "").strip()
    base_vendor = _draft_base_vendor(live_vendor)
    client = get_hq_po_supabase_client()
    payload = {
        "iclow_id": iclow_n,
        "bcode": bcode,
        "qty": qty_n,
        "ui": unit,
        "vendor_acctno": vendor_acct,
        "vendor_name": name,
        "qtymin": qtymin_n,
        "base_qty": live.get("qty"),
        "base_vendor": base_vendor,
        "base_descr": str(live.get("descr") or "").strip() or None,
        "updated_by": (updated_by or "")[:120] or None,
    }
    try:
        stored = upsert_waiting_draft(client, payload)
    except Exception as exc:
        detail = str(exc).lower()
        if qtymin_n is not None and "qtymin" in detail:
            payload = dict(payload)
            payload.pop("qtymin", None)
            stored = upsert_waiting_draft(client, payload)
        else:
            raise
    item = {
        "iclow_id": iclow_n,
        "bcode": bcode,
        "qty": live.get("qty"),
        "vendor": base_vendor or live_vendor,
        "vendor_raw": live_vendor if live_vendor and live_vendor != base_vendor else None,
        "descr": live.get("descr") or "",
    }
    reasons = draft_stale_reasons(item, stored)
    return {
        "iclow_id": iclow_n,
        "bcode": bcode,
        "draft": {
            "saved": True,
            "qty": qty_n,
            "ui": unit,
            "vendor": vendor_acct,
            "vendor_name": name,
            "qtymin": qtymin_n,
            "updated_at": stored.get("updated_at"),
            "updated_by": stored.get("updated_by"),
            "stale": bool(reasons),
            "stale_reasons": reasons,
        },
    }


def check_waiting_drafts(iclow_ids: list[int]) -> dict[str, Any]:
    """Re-read live ICLOW and report which drafts are stale before confirm."""
    ids: list[int] = []
    seen: set[int] = set()
    for raw in iclow_ids or []:
        try:
            iclow_id = int(raw)
        except (TypeError, ValueError):
            continue
        if iclow_id > 0 and iclow_id not in seen:
            seen.add(iclow_id)
            ids.append(iclow_id)
    if not ids:
        return {"items": []}
    client = get_hq_po_supabase_client()
    drafts = waiting_drafts_for(client, ids)
    live = fetch_iclow_by_ids(ids)
    out: list[dict[str, Any]] = []
    for iclow_id in ids:
        draft = drafts.get(iclow_id)
        row = live.get(iclow_id)
        if not draft or not row:
            continue
        item = {
            "iclow_id": iclow_id,
            "bcode": row.get("bcode") or draft.get("bcode") or "",
            "qty": row.get("qty"),
            "vendor": str(row.get("vendor") or "").strip(),
            "descr": row.get("descr") or "",
        }
        reasons = draft_stale_reasons(item, draft)
        out.append(
            {
                "iclow_id": iclow_id,
                "bcode": item["bcode"],
                "stale": bool(reasons),
                "stale_reasons": reasons,
                "live_qty": row.get("qty"),
                "base_qty": draft.get("base_qty"),
                "live_vendor": item["vendor"],
                "base_vendor": draft.get("base_vendor"),
                "live_descr": item["descr"],
                "base_descr": draft.get("base_descr"),
                "draft_qty": draft.get("qty"),
                "draft_vendor": draft.get("vendor_acctno"),
            }
        )
    return {"items": out}


_EXTRA_DRAFT_SOURCES = frozenset({"catalog", "peer", "history"})


def save_extra_waiting_draft(
    bcode: str,
    *,
    qty: Any,
    vendor: str = "",
    vendor_name: str | None = None,
    ui: str | None = None,
    source: str | None = None,
    qtymin: Any = None,
    updated_by: str | None = None,
) -> dict[str, Any]:
    """Autosave a catalog / peer / history line that has no ICLOW id yet."""
    code = str(bcode or "").strip()
    if not code or not any(ch.isdigit() for ch in code):
        raise HqPoError("missing", "ไม่มีรหัสสินค้า")
    qty_n = _draft_qty(qty)
    qtymin_n = _draft_qtymin(qtymin)
    vendor_acct = str(vendor or "").strip()
    if not vendor_acct:
        raise HqPoError("vendor_mismatch", "เลือกเจ้าหนี้ก่อนบันทึก")
    unit = str(ui or "").strip() or None
    name = str(vendor_name or "").strip() or None
    origin = str(source or "catalog").strip().lower() or "catalog"
    if origin not in _EXTRA_DRAFT_SOURCES:
        origin = "catalog"
    # One shared row per bcode — refuse to mirror a product already on รอสั่ง ICLOW.
    try:
        live_waiting = fetch_unordered_bcodes([code])
    except Exception:
        live_waiting = set()
    if code in live_waiting:
        raise HqPoError("duplicate", f"{code} อยู่ในรายการรอสั่งแล้ว")
    client = get_hq_po_supabase_client()
    try:
        stored = upsert_extra_waiting_draft(
            client,
            {
                "bcode": code,
                "qty": qty_n,
                "ui": unit,
                "vendor_acctno": vendor_acct,
                "vendor_name": name,
                "qtymin": qtymin_n,
                "source": origin,
                "updated_by": (updated_by or "")[:120] or None,
            },
        )
    except HqPoError:
        raise
    except Exception as exc:
        detail = str(exc)
        lowered = detail.lower()
        if "waiting_extra_drafts" in lowered and (
            "does not exist" in lowered or "42p01" in lowered or "pgrst205" in lowered
        ):
            raise HqPoError(
                "supabase_missing",
                "ยังไม่ได้สร้างตาราง Draft สินค้าเพิ่ม — ติดต่อแอดมิน",
            ) from exc
        # qtymin column may lag a deploy; retry without it so qty/vendor still save.
        if qtymin_n is not None and "qtymin" in lowered:
            stored = upsert_extra_waiting_draft(
                client,
                {
                    "bcode": code,
                    "qty": qty_n,
                    "ui": unit,
                    "vendor_acctno": vendor_acct,
                    "vendor_name": name,
                    "source": origin,
                    "updated_by": (updated_by or "")[:120] or None,
                },
            )
        else:
            raise HqPoError("supabase_write", detail or "บันทึก Draft ไม่สำเร็จ") from exc
    return {
        "bcode": code,
        "draft": {
            "saved": True,
            "qty": qty_n,
            "ui": unit,
            "vendor": vendor_acct,
            "vendor_name": name,
            "qtymin": qtymin_n,
            "source": origin,
            "updated_at": stored.get("updated_at"),
            "updated_by": stored.get("updated_by"),
            "stale": False,
            "stale_reasons": [],
        },
    }


def delete_extra_waiting_draft(bcode: str) -> dict[str, Any]:
    """Staff intentionally removed a catalog/peer draft line."""
    code = str(bcode or "").strip()
    if not code:
        raise HqPoError("missing", "ไม่มีรหัสสินค้า")
    try:
        delete_waiting_drafts(get_hq_po_supabase_client(), bcodes=[code])
    except Exception as exc:
        raise HqPoError("supabase_write", str(exc)) from exc
    return {"bcode": code, "deleted": True}


def update_product_qtymin(
    bcode: str,
    qtymin: Any,
    *,
    site: str = "hq",
    actor: dict[str, Any] | None = None,
    source: str = "hq-po",
) -> dict[str, Any]:
    """Set ICMAS.QTYMIN (L) on ``site``: positive reorder point, or -1 for ไม่สั่งเพิ่ม."""
    settings = get_hq_po_settings()
    if not settings.stamp_enabled:
        raise HqPoError(
            "stamp_disabled",
            "ยังไม่เปิด HQ_PO_ICLOW_STAMP_ENABLED จึงยังแก้สต็อกต่ำไม่ได้",
        )
    result = update_qtymin_icmas(bcode, qtymin, site=site)
    _record_waiting_audit(
        action="edit_qtymin",
        bcode=str(result.get("bcode") or bcode or "").strip(),
        actor=actor,
        source=source,
        before={"qtymin": result.get("qtymin_before"), "site": site},
        after={"qtymin": result.get("qtymin"), "site": site},
    )
    return result


def waiting_audit_payload(bcode: str, *, limit: int = 100) -> dict[str, Any]:
    """Admin search: waiting-action history for one product code."""
    code = str(bcode or "").strip()
    if not code:
        raise HqPoError("missing", "ไม่มีรหัสสินค้า")
    try:
        rows = list_waiting_action_audit(
            get_hq_po_supabase_client(),
            bcode=code,
            limit=limit,
        )
    except Exception as exc:
        raise HqPoError("supabase_missing", str(exc)) from exc
    return {"bcode": code, "rows": rows}


def track_search_payload(
    *,
    q: str = "",
    bcode: str = "",
    vendor: str = "",
    docno: str = "",
    status: str = "",
    date_from: str = "",
    date_to: str = "",
    limit: int | None = None,
    page: int = 1,
    page_size: int | None = None,
    refresh: bool | str = False,
) -> dict[str, Any]:
    """Full PO lifecycle search for the ประวัติ tab (read-only)."""
    from src.hq_po.track_history import track_search_payload as _search

    return _search(
        q=q,
        bcode=bcode,
        vendor=vendor,
        docno=docno,
        status=status,
        date_from=date_from,
        date_to=date_to,
        limit=limit,
        page=page,
        page_size=page_size,
        refresh=refresh,
    )


def track_detail_payload(iclow_id: int, *, include_audit: bool = False) -> dict[str, Any]:
    """One ICLOW track row + timeline (admin may include waiting-action audit)."""
    from src.hq_po.track_history import track_detail_payload as _detail

    return _detail(iclow_id, include_audit=include_audit)

def _apply_confirm_qtymin(
    lines: list[dict[str, Any]],
    *,
    actor: dict[str, Any] | None = None,
) -> None:
    """Write drafted L overrides to PARTS9 after the PO is already stored.

    Qty and L are independent: a missing/invalid qtymin leaves ICMAS alone.
    Failures are logged and skipped so a PARTS9 L write cannot undo a confirmed PO.
    """
    seen: set[str] = set()
    for line in lines or []:
        code = str(line.get("bcode") or "").strip()
        if not code or code in seen:
            continue
        raw = line.get("qtymin")
        if raw is None or raw == "":
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        if value != value or value <= 0:
            continue
        seen.add(code)
        try:
            result = update_qtymin_icmas(code, value)
            _record_waiting_audit(
                action="edit_qtymin",
                bcode=code,
                actor=actor,
                source="hq-po",
                before={"qtymin": result.get("qtymin_before"), "via": "confirm"},
                after={"qtymin": result.get("qtymin"), "via": "confirm"},
            )
        except Exception:
            logger.warning("hq po confirm qtymin update failed for %s", code, exc_info=True)


def _retire_original_codes(lines: list[dict[str, Any]]) -> list[str]:
    """Original bcodes marked ไม่สั่งซ้ำ when ordering a substitute."""
    out: list[str] = []
    seen: set[str] = set()
    for line in lines or []:
        meta = line.get("propose_meta") if isinstance(line.get("propose_meta"), dict) else {}
        code = str(line.get("retire_original") or meta.get("retire_original") or "").strip()
        ordered = str(line.get("bcode") or "").strip()
        if not code or code in seen or code == ordered:
            continue
        seen.add(code)
        out.append(code)
    return out


def _apply_confirm_retire_original(
    codes: list[str],
    *,
    actor: dict[str, Any] | None = None,
) -> None:
    """Set original-code L = -1 after a substitute PO is stored.

    Waiting ICLOW rows for the original stay put — staff clear them separately.
    Failures are logged and skipped so an L write cannot undo a confirmed PO.
    """
    for code in codes or []:
        try:
            result = mark_no_reorder_icmas(code)
            _record_waiting_audit(
                action="edit_qtymin",
                bcode=str(result.get("bcode") or code).strip(),
                actor=actor,
                source="hq-po",
                before={"qtymin": result.get("qtymin_before"), "via": "retire_original"},
                after={"qtymin": result.get("qtymin"), "via": "retire_original"},
            )
        except Exception:
            logger.warning(
                "hq po confirm retire-original failed for %s", code, exc_info=True
            )


def vendor_search_payload(query: str) -> dict[str, Any]:
    try:
        rows = search_vendors(query)
    except Exception as exc:
        raise HqPoError("vendor_mismatch", "หาเจ้าหนี้ไม่ได้") from exc
    return {"vendors": rows}


def _history_qtymin(hq: dict[str, Any] | None) -> float | None:
    if hq is None or hq.get("qtymin") is None:
        return None
    try:
        return float(hq.get("qtymin"))
    except (TypeError, ValueError):
        return None


def _history_item(
    row: dict[str, Any],
    *,
    acct: str,
    name: str,
    product: dict[str, Any],
    hq: dict[str, Any] | None,
    syp: dict[str, Any] | None,
    parts9: float | None,
) -> dict[str, Any]:
    hq_qty = float((hq or {}).get("qtyoh2") or 0) if hq is not None else None
    syp_qty = float((syp or {}).get("qtyoh2") or 0) if syp is not None else None
    company = None if hq_qty is None or syp_qty is None else hq_qty + syp_qty
    try:
        mtp2 = float(product.get("mtp2") or (hq or {}).get("mtp2") or 1)
    except (TypeError, ValueError):
        mtp2 = 1.0
    qty = parts9 if parts9 and parts9 > 0 else 1.0
    return {
        "iclow_id": None,
        "vendor": acct,
        "vendor_name": name or None,
        "bcode": row["bcode"],
        "descr": str(product.get("descr") or (hq or {}).get("descr") or "").strip(),
        "mcode": str(product.get("mcode") or "").strip(),
        "model": str(product.get("model") or "").strip(),
        "brand": str(product.get("brand") or "").strip(),
        "pcode": str(product.get("pcode") or "").strip(),
        "qty": qty,
        "ui": str(product.get("ui") or "").strip(),
        "ui1": str(product.get("ui") or "").strip(),
        "ui2": str(product.get("ui2") or "").strip(),
        "mtp2": mtp2 if mtp2 > 0 else 1.0,
        "source": "history",
        "confirmable": True,
        "hq_qtyoh2": hq_qty,
        "syp_qtyoh2": syp_qty,
        "company_qtyoh2": company,
        "hq_location": location_text(hq),
        "syp_location": location_text(syp),
        "last_date": row.get("last_date") or "",
        "bills": row.get("bills") or 0,
        "parts9_qty": parts9,
        "hq_qtymin": _history_qtymin(hq),
        "propose_meta": {"iclow_origin": "history"},
    }


def vendor_ordered_payload(acctno: str) -> dict[str, Any]:
    acct = str(acctno or "").strip()
    if not acct:
        raise HqPoError("missing", "ไม่มีรหัสเจ้าหนี้")
    try:
        name = fetch_vendor_names([acct]).get(acct) or ""
        rows = fetch_ordered_product_rows(acct)
    except Exception as exc:
        raise HqPoError("vendor_mismatch", "อ่านสินค้าที่เคยสั่งไม่ได้") from exc
    if not rows:
        return {"vendor": acct, "vendor_name": name, "items": []}
    codes = [row["bcode"] for row in rows]
    try:
        products = fetch_sheet_products(codes)
    except Exception:
        products = {}
    try:
        waiting = fetch_unordered_bcodes(codes)
    except Exception:
        waiting = set()
    from src.hq_po.stock import fetch_dual_stock, fetch_parts9_qty

    hq, syp, ok = fetch_dual_stock(codes, refresh=True)
    try:
        parts9 = fetch_parts9_qty(codes)
    except Exception:
        parts9 = {}
    items = []
    for row in rows:
        bcode = row["bcode"]
        if bcode in waiting:
            continue
        product = products.get(bcode) or {}
        items.append(
            _history_item(
                row,
                acct=acct,
                name=name,
                product=product,
                hq=hq.get(bcode) if ok else None,
                syp=syp.get(bcode) if ok else None,
                parts9=parts9.get(bcode),
            )
        )
    return {"vendor": acct, "vendor_name": name, "items": items}


def vendor_insight_payload(acctno: str) -> dict[str, Any]:
    """AI lines for one vendor. This does not scan every insight product."""
    acct = str(acctno or "").strip()
    if not acct:
        raise HqPoError("missing", "ไม่มีรหัสเจ้าหนี้")
    try:
        name = fetch_vendor_names([acct]).get(acct) or ""
    except Exception:
        name = ""
    try:
        policies = load_insight_policies_for_supplier(acct, name)
    except Exception as exc:
        raise HqPoError("vendor_mismatch", "อ่านคำแนะนำ AI ของเจ้าหนี้ไม่ได้") from exc
    if not policies:
        return {"vendor": acct, "vendor_name": name, "items": []}
    try:
        waiting_rows = fetch_to_order_rows()
    except Exception:
        waiting_rows = []
    iclow_bcodes = {str(row.get("bcode") or "").strip() for row in waiting_rows if row.get("bcode")}
    try:
        incoming = fetch_incoming_qty()
    except Exception:
        incoming = {}
    from src.hq_po.stock import fetch_dual_stock, fetch_parts9_qty

    codes = [bcode for bcode in policies if bcode not in iclow_bcodes]
    # Rebuild before the list is ranked. A stored QTYOH2 left behind by a
    # purchase would otherwise recommend an order part9 does not have.
    hq, syp, ok = fetch_dual_stock(codes, refresh=True) if codes else ({}, {}, True)
    lines = (
        insight_only_lines(
            policies,
            iclow_bcodes=iclow_bcodes,
            hq_icmas=hq,
            syp_icmas=syp,
            incoming=incoming,
        )
        if ok
        else []
    )
    for line in lines:
        line["vendor"] = acct
        line["vendor_name"] = name or None
        try:
            qty = float(line.get("qty") or 0)
        except (TypeError, ValueError):
            qty = 0
        if acct and qty > 0:
            line["confirmable"] = True
    try:
        parts9 = fetch_parts9_qty([str(line.get("bcode") or "") for line in lines])
    except Exception:
        parts9 = {}
    for line in lines:
        qty = parts9.get(str(line.get("bcode") or "").strip())
        if qty:
            line["parts9_qty"] = qty
    attach_catalog(lines)
    return {"vendor": acct, "vendor_name": name, "items": lines}


def _money(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if number != number or number <= 0:
        return None
    return round(number, 2)


def _on_hand(meta: dict[str, Any] | None) -> float | None:
    if meta is None:
        return None
    try:
        return float(meta.get("qtyoh2") or 0)
    except (TypeError, ValueError):
        return None


def lookup_holds(bcodes: list[str]) -> dict[str, dict[str, Any]]:
    """Visible รอสั่ง flag, or the PO numbers that keep the product off that list."""
    rows = fetch_hold_rows(bcodes)
    ids: list[int] = []
    for row in rows:
        try:
            iclow_id = int(row.get("iclow_id") or 0)
        except (TypeError, ValueError):
            iclow_id = 0
        if iclow_id > 0:
            ids.append(iclow_id)
    held: dict[int, dict[str, Any]] = {}
    if ids:
        try:
            held = open_lines_for_iclow(get_hq_po_supabase_client(), ids)
        except Exception:
            held = {}
    return describe_holds(rows, held)


def _raise_if_held(bcode: str, holds: dict[str, dict[str, Any]], unordered: set[str]) -> None:
    info = holds.get(bcode)
    blocked = _hold_block(bcode, info)
    if blocked:
        raise blocked
    if info is not None and not info.get("waiting"):
        raise HqPoError("already_on_iclow", f"{bcode} ไม่อยู่ในรายการรอสั่ง")
    if info is None and bcode in unordered:
        raise HqPoError("already_on_iclow", f"{bcode} มีในรายการรอสั่งแล้ว ให้สั่งจากแถวนั้น")


def _hold_block(bcode: str, info: dict[str, Any] | None) -> HqPoError | None:
    if not info:
        return None
    if info.get("waiting"):
        return HqPoError("already_on_iclow", f"{bcode} มีในรายการรอสั่งแล้ว ให้สั่งจากแถวนั้น")
    docs = []
    for doc in info.get("docs") or []:
        if isinstance(doc, dict):
            text = str(doc.get("docno") or "").strip()
        else:
            text = str(doc).strip()
        if text:
            docs.append(text)
    if not docs:
        return None
    return HqPoError(
        "already_on_iclow",
        f"{bcode} อยู่ในใบ {' และ '.join(docs)} แล้ว จึงไม่ขึ้นในรายการรอสั่ง",
    )


def product_search_payload(query: str) -> dict[str, Any]:
    """ICMAS products that can be added even when they are not on the waiting list."""
    try:
        rows = search_products(query)
    except Exception as exc:
        raise HqPoError("missing", "หาสินค้าไม่ได้") from exc
    if not rows:
        return {"products": []}
    codes = [row["bcode"] for row in rows]
    try:
        history, catalog = fetch_bcode_suppliers(codes)
    except Exception:
        history, catalog = {}, {}
    try:
        holds = lookup_holds(codes)
    except Exception:
        try:
            found = fetch_unordered_bcodes(codes)
        except Exception:
            found = set()
        holds = {bcode: {"waiting": True, "docs": []} for bcode in found}
    from src.hq_po.stock import fetch_dual_stock

    hq, syp, ok = fetch_dual_stock(codes, refresh=True)
    products: list[dict[str, Any]] = []
    for row in rows:
        bcode = row["bcode"]
        hist = history.get(bcode) or []
        def _bills(item: dict[str, Any]) -> int:
            try:
                return int(item.get("bills") or 0)
            except (TypeError, ValueError):
                return 0

        latest = max(hist, key=lambda item: (str(item.get("last_date") or ""), _bills(item)), default=None)
        card = catalog.get(bcode) or {}
        last_vendor = str((latest or {}).get("acctno") or "").strip()
        last_name = str((latest or {}).get("name") or "").strip()
        vendor = last_vendor or str(card.get("acctno") or row.get("vendor") or "").strip()
        vendor_name = last_name or str(card.get("name") or "").strip()
        hq_meta = hq.get(bcode) if ok else None
        hq_qty = _on_hand(hq_meta) if ok else _on_hand({"qtyoh2": row.get("qtyoh2")})
        syp_qty = _on_hand(syp.get(bcode)) if ok else None
        company = None if hq_qty is None or syp_qty is None else hq_qty + syp_qty
        hq_qtymin = _history_qtymin(hq_meta)
        try:
            mtp2 = float(row.get("mtp2") or 1)
        except (TypeError, ValueError):
            mtp2 = 1.0
        products.append(
            {
                "bcode": bcode,
                "descr": row.get("descr") or "",
                "model": row.get("model") or "",
                "brand": row.get("brand") or "",
                "pcode": row.get("pcode") or "",
                "mcode": row.get("mcode") or "",
                "ui": row.get("ui") or "",
                "ui1": row.get("ui") or "",
                "ui2": row.get("ui2") or "",
                "location1": row.get("location1") or "",
                "mtp2": mtp2 if mtp2 > 0 else 1.0,
                "price": _money(row.get("price1")),
                "cost": _money(row.get("costlast")) or _money(row.get("costnet")),
                "vendor": vendor,
                "vendor_name": vendor_name,
                "last_vendor": last_vendor,
                "last_vendor_name": last_name,
                "last_date": str((latest or {}).get("last_date") or "")[:10],
                "hq_qtyoh2": hq_qty,
                "syp_qtyoh2": syp_qty,
                "company_qtyoh2": company,
                "hq_location": location_text(hq_meta) if ok else "",
                "syp_location": location_text(syp.get(bcode)) if ok else "",
                "hq_qtymin": hq_qtymin,
                "waiting": bool((holds.get(bcode) or {}).get("waiting")),
                "hold_docs": list((holds.get(bcode) or {}).get("docs") or []),
            }
        )
    return {"products": products}


def suppliers_payload(bcode: str, *, current: str = "", current_name: str = "") -> dict[str, Any]:
    code = str(bcode or "").strip()
    if not code:
        raise HqPoError("missing", "ไม่มีรหัสสินค้า")
    try:
        rows = suppliers_for_bcode(code, current=current, current_name=current_name)
    except Exception as exc:
        raise HqPoError("vendor_mismatch", "ตรวจเจ้าหนี้ทางเลือกไม่ได้") from exc
    blocked: set[str] = set()
    try:
        pairs = active_blocks_for_bcodes(get_hq_po_supabase_client(), [code])
        blocked = {acct for product, acct in pairs if product == code}
    except Exception:
        blocked = set()
    for row in rows:
        row["unavailable"] = str(row.get("acctno") or "").strip() in blocked
    return {"suppliers": rows}


def peers_payload(bcode: str) -> dict[str, Any]:
    from src.hq_po.peers import load_peers

    return load_peers(bcode)


def _vendor_name(acctno: str, hinted: str | None) -> str | None:
    name = (hinted or "").strip()
    if name:
        return name
    if not acctno:
        return None
    return fetch_vendor_names([acctno]).get(acctno)


def _split_lines(lines: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    existing: list[dict[str, Any]] = []
    created: list[dict[str, Any]] = []
    for line in lines:
        try:
            iclow_id = int(line.get("iclow_id"))
        except (TypeError, ValueError):
            iclow_id = 0
        if iclow_id > 0:
            existing.append(line)
        else:
            created.append(line)
    return existing, created


def _resolve_created(bcodes: list[str]) -> dict[str, dict[str, Any]]:
    """Fresh AI qty for products that are not already waiting on ICLOW."""
    from src.hq_po.stock import fetch_dual_stock, fetch_parts9_qty, refresh_qtyoh2

    codes = []
    seen: set[str] = set()
    for raw in bcodes:
        bcode = str(raw or "").strip()
        if bcode and bcode not in seen:
            seen.add(bcode)
            codes.append(bcode)
    if not codes:
        return {}
    refresh_qtyoh2(codes)
    try:
        holds = lookup_holds(codes)
    except Exception:
        holds = {}
    unordered = fetch_unordered_bcodes(codes)
    incoming = fetch_incoming_qty()
    try:
        parts9 = fetch_parts9_qty(codes)
    except Exception:
        parts9 = {}
    policies = load_insight_policies()
    hq, syp, ok = fetch_dual_stock(codes)
    if not ok:
        raise HqPoError("stock_unavailable", "อ่านสต็อกเพื่อสั่ง AI ไม่สำเร็จ")
    out: dict[str, dict[str, Any]] = {}
    for bcode in codes:
        _raise_if_held(bcode, holds, unordered)
        policy = policies.get(bcode)
        if not policy:
            raise HqPoError("not_confirmable", f"{bcode} ไม่มีคำแนะนำ AI")
        hq_meta = hq.get(bcode) or {"qtyoh2": 0, "blocked": False, "mtp2": 1}
        syp_meta = syp.get(bcode) or {"qtyoh2": 0, "blocked": False, "mtp2": 1}
        if bcode not in hq and bcode not in syp:
            raise HqPoError("missing", f"ไม่พบสินค้า {bcode}")
        if hq_meta.get("blocked"):
            raise HqPoError("not_confirmable", f"{bcode} ไม่สั่งเพิ่ม")
        hq_qty = float(hq_meta.get("qtyoh2") or 0)
        syp_qty = float(syp_meta.get("qtyoh2") or 0)
        mtp = hq_meta.get("mtp2") or syp_meta.get("mtp2")
        advice = None
        if policy:
            advice = ai_recommendation(
                policy,
                live_company=hq_qty + syp_qty,
                mtp2=float(mtp) if mtp not in (None, "") else None,
                incoming=float(incoming.get(bcode) or 0),
            )
        if advice and policy:
            item = build_insight_only_item(policy, advice, hq_meta=hq_meta, syp_meta=syp_meta)
        else:
            vendor = str((policy or {}).get("last_supplier") or "").strip()
            item = {
                "iclow_id": None,
                "vendor": vendor,
                "bcode": bcode,
                "descr": (hq_meta.get("descr") or syp_meta.get("descr") or "").strip(),
                "mcode": (hq_meta.get("mcode") or syp_meta.get("mcode") or "").strip(),
                "qty": 0,
                "ui": (hq_meta.get("ui1") or syp_meta.get("ui1") or "").strip(),
                "source": "insight",
                "propose_meta": {"source": "insight"},
            }
        if not str(item.get("vendor") or "").strip():
            raise HqPoError("vendor_mismatch", f"{bcode} ไม่มีเจ้าหนี้")
        meta = dict(item.get("propose_meta") or {})
        meta["iclow_origin"] = "created"
        if parts9.get(bcode):
            meta["parts9_qty"] = parts9[bcode]
        item["propose_meta"] = meta
        out[bcode] = item
    return out


def _created_flag(line: dict[str, Any]) -> bool:
    meta = line.get("propose_meta")
    return isinstance(meta, dict) and meta.get("iclow_origin") == "created"


def _peer_flag(line: dict[str, Any]) -> bool:
    meta = line.get("propose_meta")
    return isinstance(meta, dict) and meta.get("iclow_origin") in ("peer", "history", "catalog")


def _live_accounts(acctnos: list[str]) -> dict[str, str]:
    codes = []
    seen: set[str] = set()
    for raw in acctnos:
        code = str(raw or "").strip()
        if code and code not in seen:
            seen.add(code)
            codes.append(code)
    if not codes:
        return {}
    try:
        return fetch_live_vendors(codes)
    except Exception as exc:
        raise HqPoError("vendor_mismatch", "ตรวจเจ้าหนี้ใหม่ไม่ได้") from exc


def _line_bcode(raw: dict[str, Any], live_by_id: dict[int, dict[str, Any]]) -> str:
    try:
        iclow_id = int(raw.get("iclow_id"))
    except (TypeError, ValueError):
        iclow_id = 0
    if iclow_id > 0:
        return str((live_by_id.get(iclow_id) or {}).get("bcode") or "").strip()
    return str(raw.get("bcode") or "").strip()


def _apply_units(
    lines: list[dict[str, Any]],
    *,
    products: dict[str, dict[str, Any]],
    live_by_id: dict[int, dict[str, Any]] | None = None,
) -> None:
    """Keep a chosen UI1/UI2. Drop a unit that is not a pack on that product."""
    live_by_id = live_by_id or {}
    for raw in lines:
        product = products.get(_line_bcode(raw, live_by_id)) or {}
        pack = chosen_pack(raw.get("ui"), product)
        if pack is None:
            raw.pop("ui", None)
            raw.pop("mtp", None)
            continue
        raw["ui"], raw["mtp"] = pack


def _assert_supplier_choices(
    lines: list[dict[str, Any]],
    *,
    live_by_id: dict[int, dict[str, Any]],
    resolved: dict[str, dict[str, Any]],
) -> None:
    """A switched vendor must be a past supplier, the catalog vendor, or a live APMAS account."""
    changed: list[tuple[str, str]] = []
    for raw in lines:
        asked = str(raw.get("vendor") or "").strip()
        if not asked:
            continue
        try:
            iclow_id = int(raw.get("iclow_id"))
        except (TypeError, ValueError):
            iclow_id = 0
        if iclow_id > 0:
            live = live_by_id.get(iclow_id) or {}
            current = str(live.get("vendor") or "").strip()
            bcode = str(live.get("bcode") or "").strip()
        else:
            bcode = str(raw.get("bcode") or "").strip()
            current = str((resolved.get(bcode) or {}).get("vendor") or "").strip()
        if bcode and asked != current:
            changed.append((bcode, asked))
    if not changed:
        return
    try:
        history, catalog = fetch_bcode_suppliers([bcode for bcode, _ in changed])
    except Exception as exc:
        raise HqPoError("vendor_mismatch", "ตรวจเจ้าหนี้ทางเลือกไม่ได้") from exc
    unknown: list[tuple[str, str]] = []
    for bcode, asked in changed:
        known = {str(row.get("acctno") or "").strip() for row in history.get(bcode) or []}
        cat = str((catalog.get(bcode) or {}).get("acctno") or "").strip()
        if cat:
            known.add(cat)
        if asked not in known:
            unknown.append((bcode, asked))
    if not unknown:
        return
    live = _live_accounts([asked for _, asked in unknown])
    for bcode, asked in unknown:
        if asked not in live:
            raise HqPoError("vendor_mismatch", f"{bcode} ไม่เคยรับจาก {asked}")


def _assert_orderable_vendors(lines: list[dict[str, Any]]) -> None:
    """Every ordered line uses a live APMAS account that still supplies the product."""
    if not lines:
        return
    live = _live_accounts([str(line.get("vendor") or "") for line in lines])
    bcodes = [str(line.get("bcode") or "").strip() for line in lines]
    try:
        blocked = active_blocks_for_bcodes(get_hq_po_supabase_client(), bcodes)
    except Exception as exc:
        raise HqPoError("vendor_mismatch", "ตรวจเจ้าหนี้ที่ไม่มีสินค้าไม่ได้") from exc
    for line in lines:
        vendor = str(line.get("vendor") or "").strip()
        bcode = str(line.get("bcode") or "").strip() or "รายการ"
        if not vendor or vendor not in live:
            raise HqPoError("vendor_mismatch", f"{bcode} ต้องเลือกเจ้าหนี้จาก APMAS")
        if (bcode, vendor) in blocked:
            raise HqPoError("vendor_unavailable", f"{bcode} ไม่มีสินค้ากับ {vendor}")


def _resolve_peer(lines: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """A replacement code ordered as its own line. It does not need an AI policy."""
    codes = []
    seen: set[str] = set()
    for raw in lines:
        bcode = str(raw.get("bcode") or "").strip()
        if bcode and bcode not in seen:
            seen.add(bcode)
            codes.append(bcode)
    if not codes:
        return {}
    try:
        holds = lookup_holds(codes)
    except Exception:
        holds = {}
    unordered = fetch_unordered_bcodes(codes)
    try:
        products = fetch_sheet_products(codes)
    except Exception as exc:
        raise HqPoError("missing", "อ่านสินค้าแทนไม่สำเร็จ") from exc
    try:
        history, catalog = fetch_bcode_suppliers(codes)
    except Exception as exc:
        raise HqPoError("vendor_mismatch", "ตรวจเจ้าหนี้ของสินค้าแทนไม่ได้") from exc
    out: dict[str, dict[str, Any]] = {}
    fresh: list[tuple[str, str]] = []
    for raw in lines:
        bcode = str(raw.get("bcode") or "").strip()
        if not bcode or bcode in out:
            continue
        _raise_if_held(bcode, holds, unordered)
        product = products.get(bcode) or {}
        if not product:
            raise HqPoError("missing", f"ไม่พบสินค้า {bcode}")
        asked = str(raw.get("vendor") or "").strip()
        card = catalog.get(bcode) or {}
        choices = supplier_choices(
            history.get(bcode) or [],
            catalog=str(card.get("acctno") or ""),
            catalog_name=str(card.get("name") or ""),
        )
        known = {str(row.get("acctno") or "").strip() for row in choices}
        if not asked:
            raise HqPoError("vendor_mismatch", f"{bcode} ไม่มีเจ้าหนี้ที่สั่งได้")
        if asked not in known:
            fresh.append((bcode, asked))
        pack = chosen_pack(raw.get("ui"), product)
        ui = pack[0] if pack else str(product.get("ui") or "").strip()
        origin = "catalog" if _peer_flag(raw) and (raw.get("propose_meta") or {}).get("iclow_origin") == "catalog" else "peer"
        out[bcode] = {
            "iclow_id": None,
            "vendor": asked,
            "bcode": bcode,
            "descr": str(product.get("descr") or "").strip(),
            "mcode": str(product.get("mcode") or "").strip(),
            "qty": 0,
            "ui": ui or None,
            "source": origin,
            "propose_meta": {"iclow_origin": "created", "peer": origin != "catalog", "catalog": origin == "catalog"},
        }
    if fresh:
        live = _live_accounts([asked for _, asked in fresh])
        for bcode, asked in fresh:
            if asked not in live:
                raise HqPoError("vendor_mismatch", f"{bcode} ไม่มีเจ้าหนี้ที่สั่งได้")
    return out


def confirm_order(
    *,
    vendor: str,
    vendor_name: str | None,
    lines: list[dict[str, Any]],
    ordered_by: str | None,
    actor: dict[str, Any] | None = None,
) -> dict[str, Any]:
    settings = get_hq_po_settings()
    if not settings.stamp_enabled:
        raise HqPoError(
            "stamp_disabled",
            "ยังไม่เปิด HQ_PO_ICLOW_STAMP_ENABLED จึงยังไม่บันทึกใบสั่งซื้อ",
        )
    retire_originals = _retire_original_codes(lines)
    existing, created = _split_lines(lines)
    peers = [line for line in created if _peer_flag(line)]
    ai_lines = [line for line in created if not _peer_flag(line)]
    planned: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    client = get_hq_po_supabase_client()
    if existing:
        ids = [int(line["iclow_id"]) for line in existing]
        live = fetch_iclow_by_ids(ids)
        opened = open_lines_for_iclow(client, ids)
        existing, skipped = skip_already_open(existing, live, opened)
        _release_returned_lines(client, existing, live, opened)
        if existing:
            ids = [int(line["iclow_id"]) for line in existing]
            try:
                products = fetch_sheet_products(
                    [str((live.get(iclow_id) or {}).get("bcode") or "") for iclow_id in ids]
                )
            except Exception:
                products = {}
            _apply_units(existing, products=products, live_by_id=live)
            _assert_supplier_choices(existing, live_by_id=live, resolved={})
            planned.extend(plan_confirm(existing, live, vendor=vendor))
    if ai_lines:
        resolved = _resolve_created([str(line.get("bcode") or "") for line in ai_lines])
        _assert_supplier_choices(ai_lines, live_by_id={}, resolved=resolved)
        planned.extend(plan_created(ai_lines, resolved, vendor=vendor))
    if peers:
        resolved_peers = _resolve_peer(peers)
        _assert_supplier_choices(peers, live_by_id={}, resolved=resolved_peers)
        planned.extend(plan_created(peers, resolved_peers, vendor=vendor))
    if not planned:
        if skipped:
            raise HqPoError(
                "already_ordered",
                "มีรายการที่อยู่ในใบสั่งซื้อแล้ว: " + ", ".join(row["message"] for row in skipped),
            )
        raise HqPoError("empty", "ยังไม่ได้เลือกรายการ")
    _assert_orderable_vendors(planned)
    to_stamp = [line for line in planned if not _created_flag(line)]
    to_insert = [line for line in planned if _created_flag(line)]
    if to_insert:
        from src.hq_po.stock import refresh_qtyoh2

        refresh_qtyoh2([str(line.get("bcode") or "") for line in to_insert])
    for line in to_stamp:
        line["propose_meta"] = clean_propose_meta(line.get("propose_meta"))
    acct = (vendor or "").strip()
    name = _vendor_name(acct, vendor_name)
    last_error: Exception | None = None
    for _ in range(3):
        short_id = make_short_id()
        docno = make_docno(short_id, date.today())
        # Stamp / insert ICLOW first. Writing Supabase before that left canceled
        # phantom POs (stamp_failed) while every line stayed on รอสั่ง.
        stamped = False
        inserted: list[dict[str, Any]] = []
        try:
            if to_stamp:
                stamp_ordered(to_stamp, docno=docno)
                stamped = True
            if to_insert:
                inserted = insert_ordered_lines(to_insert, docno=docno)
            stored_lines = to_stamp + inserted
            order = insert_order(
                client,
                short_id=short_id,
                docno=docno,
                vendor_acctno=acct,
                vendor_name=name,
                ordered_by=ordered_by,
                lines=stored_lines,
            )
        except Exception as exc:
            if stamped:
                try:
                    revert_ordered(to_stamp, docno=docno)
                except Exception:
                    pass
            if inserted:
                try:
                    cancel_created(inserted, docno=docno)
                except Exception:
                    pass
            if isinstance(exc, HqPoError):
                raise
            message = str(exc).lower()
            if "hq_po_lines_open_iclow" in message:
                raise HqPoError(
                    "already_ordered",
                    "มีรายการที่อยู่ในใบสั่งซื้อแล้ว: "
                    + ", ".join(
                        str(line.get("bcode") or line.get("iclow_id") or "")
                        for line in (to_stamp + inserted)
                    ),
                ) from exc
            if "duplicate" in message or "unique" in message or "23505" in message:
                last_error = exc
                continue
            raise HqPoError("supabase_write", str(exc)) from exc
        ordered_ids: list[int] = []
        ordered_bcodes: list[str] = []
        seen_bcodes: set[str] = set()
        for line in stored_lines:
            try:
                ordered_ids.append(int(line.get("iclow_id")))
            except (TypeError, ValueError):
                pass
            code = str(line.get("bcode") or "").strip()
            if code and code not in seen_bcodes:
                seen_bcodes.add(code)
                ordered_bcodes.append(code)
        if ordered_ids or ordered_bcodes:
            try:
                delete_waiting_drafts(
                    client,
                    iclow_ids=ordered_ids or None,
                    bcodes=ordered_bcodes or None,
                )
            except Exception:
                pass
        _apply_confirm_qtymin(planned, actor=actor)
        _apply_confirm_retire_original(retire_originals, actor=actor)
        order["vendor_name"] = name
        order["skipped"] = skipped
        return order
    raise HqPoError("docno_collision", f"ออกเลขที่ใบซ้ำ: {last_error}")


def _attach_receive(orders: list[dict[str, Any]]) -> list[dict[str, Any]]:
    ids: list[int] = []
    for order in orders:
        for line in order.get("lines") or []:
            try:
                ids.append(int(line.get("iclow_id")))
            except (TypeError, ValueError):
                continue
    try:
        live = fetch_iclow_by_ids(ids)
    except Exception:
        live = {}
    rcvdnos = [
        str(row.get("rcvdno") or "").strip()
        for row in live.values()
        if str(row.get("received") or "").upper() == "Y" and str(row.get("rcvdno") or "").strip()
    ]
    pimas: dict[str, dict[str, Any]] = {}
    if rcvdnos:
        try:
            from src.ops.pi import resolve_pimas_batch

            pimas = resolve_pimas_batch(rcvdnos)
        except Exception:
            pimas = {}
    for order in orders:
        received_n = 0
        open_n = 0
        for line in order.get("lines") or []:
            try:
                iclow_id = int(line.get("iclow_id"))
            except (TypeError, ValueError):
                iclow_id = 0
            row = live.get(iclow_id)
            rcvdno = str((row or {}).get("rcvdno") or "").strip()
            view = receive_view(row, pimas.get(rcvdno))
            line["receive"] = view
            if view.get("received"):
                received_n += 1
            elif not view.get("unknown"):
                open_n += 1
        order["received_count"] = received_n
        order["open_count"] = open_n
        if received_n and not open_n:
            order["receive_label"] = "รับแล้ว"
        elif received_n:
            order["receive_label"] = "รับบางส่วน"
        else:
            order["receive_label"] = "ค้างรับ"
    lines = [line for order in orders for line in (order.get("lines") or [])]
    attach_catalog(lines)
    for line in lines:
        if not line.get("photo"):
            line["photo"] = thumb_url(str(line.get("bcode") or ""))
    from src.hq_po.vendor_link import annotate_markable

    def _line_vendor(line: dict[str, Any]) -> str:
        try:
            iclow_id = int(line.get("iclow_id") or 0)
        except (TypeError, ValueError):
            iclow_id = 0
        row = live.get(iclow_id) or {}
        return str(row.get("vendor") or "")

    annotate_markable(lines, vendor_of=_line_vendor)
    return orders


def _release_returned_lines(
    client: Any,
    lines: list[dict[str, Any]],
    live: dict[int, dict[str, Any]],
    opened: dict[int, dict[str, Any]],
) -> None:
    """ORDERED=X is back on รอสั่ง. Drop the old open HQ line so it can be ordered again."""
    for line in lines:
        try:
            iclow_id = int(line.get("iclow_id"))
        except (TypeError, ValueError):
            continue
        row = live.get(iclow_id) or {}
        if str(row.get("ordered") or "").strip().upper() != "X":
            continue
        hit = opened.get(iclow_id) or {}
        order_id = str(hit.get("order_id") or "").strip()
        line_id = str(hit.get("line_id") or "").strip()
        if not order_id or not line_id:
            continue
        mark_line_canceled(client, order_id, line_id, reason="returned_to_waiting")


def get_open_order(order_id: str) -> dict[str, Any]:
    client = get_hq_po_supabase_client()
    order = get_order(client, order_id)
    if not order:
        raise HqPoError("missing", "ไม่พบใบสั่งซื้อ")
    attached = _attach_receive([order])
    return attached[0] if attached else order


def list_open_orders() -> list[dict[str, Any]]:
    client = get_hq_po_supabase_client()
    return _attach_receive(list_orders(client))


def original_order_groups(order: dict[str, Any]) -> list[dict[str, Any]]:
    """Sheet groups from the saved PO, including lines canceled after issue."""
    lines: list[dict[str, Any]] = []
    for line in order.get("lines") or []:
        try:
            qty = float(line.get("qty") or 0)
        except (TypeError, ValueError):
            qty = 0.0
        if qty <= 0:
            continue
        lines.append(
            {
                "bcode": str(line.get("bcode") or "").strip(),
                "descr": str(line.get("descr") or "").strip(),
                "qty": qty,
                "ui": str(line.get("ui") or "").strip(),
            }
        )
    if not lines:
        raise HqPoError("empty", "ไม่มีรายการสำหรับใบสั่งซื้อต้นฉบับ")
    return [
        {
            "vendor": str(order.get("vendor_acctno") or "").strip(),
            "vendor_name": str(order.get("vendor_name") or "").strip(),
            "docno": str(order.get("docno") or "").strip(),
            "docdate": str(order.get("ordered_at") or "").strip(),
            "lines": lines,
        }
    ]


def issue_original_po_share(
    docno: str,
    *,
    variant: str = "simple",
    created_by: str | None = None,
) -> dict[str, Any]:
    """Mint a fresh share URL from the original PO PDF.

    Prefer the earliest stored snapshot (even if the old public link expired).
    Never rebuild that PDF from current catalog prices or remaining open lines.
    Read-only: does not change PO status, stock, or ค้างรับ.
    """
    from src.hq_po.pdf import build_sheet_pdf, stash_sheet_pdf

    key = (docno or "").strip()
    if not key:
        raise HqPoError("missing", "ไม่มีเลขที่ใบสั่งซื้อ")
    client = get_hq_po_supabase_client()
    order = get_order_by_docno(client, key)
    if not order:
        raise HqPoError("missing", "ไม่พบใบสั่งซื้อ")
    wanted = "full" if str(variant or "").strip().lower() == "full" else "simple"
    stored = find_original_share_link(
        client,
        doc_kind="hq_po",
        site="HQ",
        docno=key,
        variant=wanted,
    )
    source = "stored"
    if stored and stored.get("pdf"):
        pdf = stored["pdf"]
        filename = str(stored.get("filename") or f"{key}.pdf")
        wanted = str(stored.get("variant") or wanted) or wanted
    else:
        source = "reconstructed"
        pdf, filename = build_sheet_pdf(original_order_groups(order), wanted)
    token = stash_sheet_pdf(
        pdf,
        filename,
        doc_kind="hq_po",
        site="HQ",
        variant=wanted,
        docno=key,
        created_by=created_by,
    )
    return {
        "docno": key,
        "order_id": order.get("order_id"),
        "vendor_acctno": str(order.get("vendor_acctno") or "").strip(),
        "vendor_name": str(order.get("vendor_name") or "").strip(),
        "ordered_at": order.get("ordered_at"),
        "filename": filename,
        "variant": wanted,
        "source": source,
        "token": token,
        "expires_in_seconds": 604800,
    }


def restore_stamp_failed_order(order_id: str) -> dict[str, Any]:
    """Bring back a PO that confirm canceled after stamp_failed.

    Stamps every ICLOW row that still can be ordered, reopens those Supabase
    lines, and leaves vanished / unstampable lines canceled on the same docno.
    """
    settings = get_hq_po_settings()
    if not settings.stamp_enabled:
        raise HqPoError(
            "stamp_disabled",
            "ยังไม่เปิด HQ_PO_ICLOW_STAMP_ENABLED จึงยังไม่กู้คืนใบสั่งซื้อ",
        )
    wanted = str(order_id or "").strip()
    if not wanted:
        raise HqPoError("missing", "ไม่มีใบสั่งซื้อ")
    client = get_hq_po_supabase_client()
    order = get_order(client, wanted)
    if (
        not order
        or order.get("status") != "canceled"
        or str(order.get("cancel_reason") or "") != "stamp_failed"
    ):
        raise HqPoError("missing", "ไม่พบใบสั่งซื้อที่ยกเลิกจาก stamp_failed")
    docno = str(order.get("docno") or "").strip()
    if not docno:
        raise HqPoError("bad_docno", "ไม่มีเลขที่ใบสั่งซื้อ")
    vendor = str(order.get("vendor_acctno") or "").strip()
    if not vendor:
        raise HqPoError("vendor_mismatch", "ใบนี้ไม่มีเจ้าหนี้")
    canceled_lines = [line for line in (order.get("lines") or []) if line.get("canceled_at")]
    if not canceled_lines:
        raise HqPoError("empty", "ใบนี้ไม่มีรายการให้กู้คืน")
    ids: list[int] = []
    for line in canceled_lines:
        try:
            ids.append(int(line["iclow_id"]))
        except (TypeError, ValueError):
            continue
    live = fetch_iclow_by_ids(ids) if ids else {}
    opened = open_lines_for_iclow(client, ids) if ids else {}
    to_stamp: list[dict[str, Any]] = []
    reopen_ids: list[str] = []
    skipped: list[dict[str, Any]] = []
    for line in canceled_lines:
        try:
            iclow_id = int(line["iclow_id"])
        except (TypeError, ValueError):
            skipped.append(
                {
                    "line_id": line.get("line_id"),
                    "bcode": line.get("bcode"),
                    "message": "รายการนี้ไม่มีแถว ICLOW",
                }
            )
            continue
        bcode = str(line.get("bcode") or iclow_id).strip()
        row = live.get(iclow_id)
        if not row:
            skipped.append(
                {
                    "line_id": line.get("line_id"),
                    "iclow_id": iclow_id,
                    "bcode": bcode,
                    "message": f"ไม่พบ ICLOW {bcode}",
                }
            )
            continue
        hit = opened.get(iclow_id) or {}
        if hit and str(hit.get("order_id") or "") != wanted:
            skipped.append(
                {
                    "line_id": line.get("line_id"),
                    "iclow_id": iclow_id,
                    "bcode": bcode,
                    "message": f"{bcode} อยู่ในใบ {hit.get('docno') or ''} แล้ว".strip(),
                }
            )
            continue
        blocked = can_stamp_row(row)
        if blocked:
            skipped.append(
                {
                    "line_id": line.get("line_id"),
                    "iclow_id": iclow_id,
                    "bcode": bcode,
                    "message": f"{bcode} กู้คืนไม่ได้ ({blocked})",
                }
            )
            continue
        try:
            qty = float(line.get("qty"))
        except (TypeError, ValueError):
            qty = 0.0
        if qty <= 0:
            skipped.append(
                {
                    "line_id": line.get("line_id"),
                    "iclow_id": iclow_id,
                    "bcode": bcode,
                    "message": f"{bcode} จำนวนไม่ถูกต้อง",
                }
            )
            continue
        to_stamp.append(
            {
                "iclow_id": iclow_id,
                "bcode": bcode,
                "qty": qty,
                "ui": line.get("ui") or row.get("ui"),
                "vendor": vendor,
            }
        )
        reopen_ids.append(str(line.get("line_id") or ""))
    reopen_ids = [line_id for line_id in reopen_ids if line_id]
    if not to_stamp or not reopen_ids:
        raise HqPoError(
            "empty",
            "กู้คืนไม่ได้: "
            + ", ".join(str(row.get("message") or "") for row in skipped if row.get("message")),
        )
    stamped = False
    try:
        stamp_ordered(to_stamp, docno=docno)
        stamped = True
        reopen_stamp_failed_order(client, wanted, line_ids=reopen_ids)
    except Exception:
        if stamped:
            try:
                revert_ordered(to_stamp, docno=docno)
            except Exception:
                pass
        raise
    ordered_ids = [int(line["iclow_id"]) for line in to_stamp]
    try:
        delete_waiting_drafts(client, iclow_ids=ordered_ids)
    except Exception:
        pass
    restored = get_open_order(wanted)
    restored["restored_line_ids"] = reopen_ids
    restored["skipped"] = skipped
    return restored


def cancel_order(order_id: str, *, reason: str | None = None) -> dict[str, Any]:
    settings = get_hq_po_settings()
    if not settings.stamp_enabled:
        raise HqPoError(
            "stamp_disabled",
            "ยังไม่เปิด HQ_PO_ICLOW_STAMP_ENABLED จึงยังไม่ยกเลิกบน ICLOW",
        )
    client = get_hq_po_supabase_client()
    order = get_order(client, order_id)
    if not order or order.get("status") != "ordered":
        raise HqPoError("missing", "ไม่พบใบสั่งซื้อที่ยังเปิดอยู่")
    lines = [line for line in (order.get("lines") or []) if not line.get("canceled_at")]
    if not lines:
        raise HqPoError("empty", "ใบนี้ไม่มีรายการ")
    live = fetch_iclow_by_ids([int(line["iclow_id"]) for line in lines])
    live_rows = []
    for line in lines:
        row = live.get(int(line["iclow_id"]))
        if not row:
            raise HqPoError("missing", f"ไม่พบ ICLOW {line['iclow_id']}")
        live_rows.append(row)
    docno = str(order.get("docno") or "")
    plan_cancel(live_rows, docno)
    pending = [
        line
        for line in lines
        if str(live.get(int(line["iclow_id"]), {}).get("docno") or "").strip() == docno
    ]
    created = [line for line in pending if _created_flag(line)]
    stamped = [line for line in pending if not _created_flag(line)]
    if stamped:
        revert_ordered(stamped, docno=docno)
    if created:
        cancel_created(created, docno=docno)
    mark_order_canceled(client, order_id, reason=reason or "canceled")
    return get_order(client, order_id) or {"order_id": order_id, "status": "canceled"}


def cancel_order_line(order_id: str, line_id: str, *, reason: str | None = None) -> dict[str, Any]:
    """Return one line to รอสั่ง. This does not mark the vendor as out of stock."""
    settings = get_hq_po_settings()
    if not settings.stamp_enabled:
        raise HqPoError(
            "stamp_disabled",
            "ยังไม่เปิด HQ_PO_ICLOW_STAMP_ENABLED จึงยังไม่ยกเลิกบน ICLOW",
        )
    wanted = str(line_id or "").strip()
    if not wanted:
        raise HqPoError("missing", "ไม่มีรายการให้ยกเลิก")
    client = get_hq_po_supabase_client()
    order = get_order(client, order_id)
    if not order or order.get("status") != "ordered":
        raise HqPoError("missing", "ไม่พบใบสั่งซื้อที่ยังเปิดอยู่")
    line = next(
        (
            row
            for row in (order.get("lines") or [])
            if str(row.get("line_id") or "") == wanted and not row.get("canceled_at")
        ),
        None,
    )
    if not line:
        raise HqPoError("missing", "ไม่พบรายการนี้ในใบสั่งซื้อ")
    try:
        iclow_id = int(line["iclow_id"])
    except (TypeError, ValueError):
        raise HqPoError("missing", "รายการนี้ไม่มีแถว ICLOW") from None
    live = fetch_iclow_by_ids([iclow_id])
    row = live.get(iclow_id)
    if not row:
        raise HqPoError("missing", f"ไม่พบ ICLOW {iclow_id}")
    docno = str(order.get("docno") or "")
    plan_cancel([row], docno)
    # A line the vendor cannot fill goes back to the waiting list, including a
    # row this app inserted. Whole-order cancel still retires those inserted rows.
    revert_ordered([line], docno=docno)
    mark_line_canceled(client, order_id, wanted, reason=reason or "line_canceled")
    return get_order(client, order_id) or {"order_id": order_id, "status": "ordered"}


def _resolved_account(row: dict[str, Any]) -> tuple[str, str]:
    """(acctno, raw) for a live ICLOW vendor. Unknown codes raise."""
    from src.hq_po.vendor_link import _codes_to_check, resolve_vendor

    raw = str(row.get("vendor") or "").strip()
    bcode = str(row.get("bcode") or "").strip()
    if not bcode:
        raise HqPoError("missing", "แถวนี้ไม่มีรหัสสินค้า")
    resolved = resolve_vendor(raw, set(_live_accounts(_codes_to_check([raw]))))
    if resolved["status"] == "unknown":
        raise HqPoError("vendor_mismatch", f"{bcode} รหัสเจ้าหนี้ไม่อยู่ใน APMAS")
    return resolved["acctno"], raw


def mark_product_unavailable(iclow_id: int, *, marked_by: str | None = None) -> dict[str, Any]:
    """Tag the product as not available from its vendor and, if ordered, send it back."""
    settings = get_hq_po_settings()
    if not settings.stamp_enabled:
        raise HqPoError(
            "stamp_disabled",
            "ยังไม่เปิด HQ_PO_ICLOW_STAMP_ENABLED จึงยังไม่ทำเครื่องหมาย",
        )
    try:
        iclow_n = int(iclow_id)
    except (TypeError, ValueError):
        raise HqPoError("missing", "ไม่พบแถว ICLOW") from None
    live = fetch_iclow_by_ids([iclow_n]).get(iclow_n)
    if not live:
        raise HqPoError("missing", f"ไม่พบ ICLOW {iclow_n}")
    if str(live.get("received") or "").strip().upper() == "Y":
        raise HqPoError("already_received", "รับของแล้ว ทำเครื่องหมายไม่ได้")
    if str(live.get("canceled") or "").strip().upper() == "Y":
        raise HqPoError("missing", "รายการนี้ถูกยกเลิกแล้ว")
    acct, raw = _resolved_account(live)
    bcode = str(live.get("bcode") or "").strip()
    client = get_hq_po_supabase_client()
    block_product_vendor(
        client,
        bcode=bcode,
        acctno=acct,
        reason="vendor_unavailable",
        marked_by=marked_by,
    )
    ordered = str(live.get("ordered") or "").strip().upper() == "Y"
    if ordered:
        held = open_lines_for_iclow(client, [iclow_n]).get(iclow_n) or {}
        if held.get("line_id") and held.get("order_id"):
            cancel_order_line(
                str(held["order_id"]),
                str(held["line_id"]),
                reason="vendor_unavailable",
            )
        else:
            from src.hq_po.stamp import release_to_waiting

            release_to_waiting(iclow_n)
    if acct != raw:
        from src.hq_po.stamp import rewrite_waiting_vendor

        rewrite_waiting_vendor(iclow_n, acct)
    name = ""
    try:
        name = fetch_vendor_names([acct]).get(acct) or ""
    except Exception:
        name = ""
    return {
        "iclow_id": iclow_n,
        "bcode": bcode,
        "vendor": acct,
        "vendor_name": name or None,
        "vendor_blocked": True,
    }


def clear_named_block(bcode: str, acctno: str) -> dict[str, Any]:
    """The vendor has this product again. Used when the line has no ICLOW row."""
    settings = get_hq_po_settings()
    if not settings.stamp_enabled:
        raise HqPoError(
            "stamp_disabled",
            "ยังไม่เปิด HQ_PO_ICLOW_STAMP_ENABLED จึงยังไม่เอาเครื่องหมายออก",
        )
    product = str(bcode or "").strip()
    acct = str(acctno or "").strip()
    if not product or not acct:
        raise HqPoError("missing", "ไม่มีสินค้าหรือเจ้าหนี้ให้เอาเครื่องหมายออก")
    if acct not in _live_accounts([acct]):
        raise HqPoError("vendor_mismatch", f"{product} รหัสเจ้าหนี้ไม่อยู่ใน APMAS")
    clear_product_vendor_block(get_hq_po_supabase_client(), bcode=product, acctno=acct)
    return {"bcode": product, "vendor": acct, "vendor_blocked": False}


def clear_product_unavailable(iclow_id: int) -> dict[str, Any]:
    """The vendor has this product again. The line can be ordered from them."""
    settings = get_hq_po_settings()
    if not settings.stamp_enabled:
        raise HqPoError(
            "stamp_disabled",
            "ยังไม่เปิด HQ_PO_ICLOW_STAMP_ENABLED จึงยังไม่เอาเครื่องหมายออก",
        )
    try:
        iclow_n = int(iclow_id)
    except (TypeError, ValueError):
        raise HqPoError("missing", "ไม่พบแถว ICLOW") from None
    live = fetch_iclow_by_ids([iclow_n]).get(iclow_n)
    if not live:
        raise HqPoError("missing", f"ไม่พบ ICLOW {iclow_n}")
    acct, _raw = _resolved_account(live)
    bcode = str(live.get("bcode") or "").strip()
    clear_product_vendor_block(get_hq_po_supabase_client(), bcode=bcode, acctno=acct)
    return {"iclow_id": iclow_n, "bcode": bcode, "vendor": acct, "vendor_blocked": False}
