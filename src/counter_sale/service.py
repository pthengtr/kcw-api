"""Orchestration for counter-sale APIs."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from src.counter_sale import db
from src.counter_sale.access import can_unlock_below_cost
from src.counter_sale.books import books_payload
from src.counter_sale.calc import VatMode, calc_cart
from src.counter_sale.config import get_counter_sale_settings
from src.counter_sale.errors import CounterSaleError
from src.counter_sale.notify import (
    notify_backorder_restock,
    notify_purchasing_no_po,
    notify_special_status,
)
from src.counter_sale.parts9 import get_customer, lookup_product, search_customers, search_products
from src.counter_sale.units import apply_pack_fields, stock_units
from src.counter_sale.writers.simas_sale import post_sale

log = logging.getLogger("kcw.counter_sale.service")


def meta_payload(branch: str, *, sale_kind: str, write_enabled: bool, can_unlock: bool) -> dict:
    settings = get_counter_sale_settings()
    return {
        "branch": branch.upper(),
        "sale_kind": sale_kind,
        "write_enabled": write_enabled,
        "can_unlock_below_cost": can_unlock,
        "can_override_price": can_unlock,  # same elevated gate
        "books": books_payload(branch, sale_kind),  # type: ignore[arg-type]
        "catchall_bcode": settings.catchall_bcode,
        "companion_url": (settings.companion_public_base_url or "").rstrip("/"),
        "receive_notes_url": (settings.receive_notes_public_base_url or "").rstrip("/"),
        "hq_po_url": (settings.hq_po_public_base_url or "").rstrip("/"),
    }


def scrub_unauthorized_price_overrides(
    lines: list[dict[str, Any]],
    *,
    allow_override: bool,
) -> list[dict[str, Any]]:
    """Non-elevated staff may only use PARTS9 PRICE1–5 tiers, not typed overrides."""
    if allow_override:
        return lines
    out: list[dict[str, Any]] = []
    for raw in lines:
        row = dict(raw)
        if row.get("price") is not None and str(row.get("price")).strip() != "":
            row["price"] = None
        out.append(row)
    return out


def enrich_lines(branch: str, lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for raw in lines:
        row = dict(raw)
        bcode = str(row.get("bcode") or "").strip()
        product: dict[str, Any] | None = None
        need_lookup = bool(bcode) and (
            not row.get("prices")
            or not row.get("isvat")
            or not row.get("ui1")
            or (row.get("ui2") is None and row.get("mtp2") is None)
        )
        if need_lookup:
            product = lookup_product(branch, bcode)
        if product:
            row.setdefault("detail", product.get("descr"))
            row.setdefault("ui", product.get("ui") or product.get("ui1"))
            row.setdefault("ui1", product.get("ui1") or product.get("ui"))
            if product.get("ui2") is not None:
                row.setdefault("ui2", product.get("ui2"))
            if product.get("mtp2") is not None:
                row.setdefault("mtp2", product.get("mtp2"))
            if not row.get("prices"):
                row["prices"] = product.get("prices") or {}
            row.setdefault("costlast", product.get("costlast"))
            row.setdefault("costnet", product.get("costnet"))
            row.setdefault("fifo_unit", product.get("fifo_unit"))
            row.setdefault("qtyoh2", product.get("qtyoh2"))
            row.setdefault("isvat", product.get("isvat") or "N")
        apply_pack_fields(row, product)
        out.append(row)
    return out


def calc_payload(
    branch: str,
    *,
    vat_mode: VatMode,
    atprice: int,
    lines: list[dict[str, Any]],
    unlocked_line_ids: list[str] | None = None,
    allow_price_override: bool = False,
) -> dict[str, Any]:
    scrubbed = scrub_unauthorized_price_overrides(lines, allow_override=allow_price_override)
    enriched = enrich_lines(branch, scrubbed)
    return calc_cart(
        enriched,
        vat_mode=vat_mode,
        atprice=atprice,
        below_cost_unlocked=set(unlocked_line_ids or []),
    )


def _post_lines_from_calc(calc: dict[str, Any]) -> list[dict[str, Any]]:
    post_lines: list[dict[str, Any]] = []
    for L in calc.get("lines") or []:
        post_lines.append(
            {
                "bcode": L["bcode"],
                "qty": L["qty"],
                "price": L["price"],
                # Authoritative line net from calc (may ≠ qty×2-dp price after Ex-VAT strip).
                "amount": L["amount"],
                "detail": L.get("detail"),
                "ui": L.get("ui"),
                "mtp": L.get("mtp"),
                "use_pack": L.get("use_pack"),
                "remark": L.get("remark"),
            }
        )
    return post_lines


def _dry_run_plan(
    branch: str,
    *,
    sale_kind: str,
    vat_mode: VatMode,
    bookno: str | None,
    prefix: str | None,
    acctno: str,
    acctname: str,
    calc: dict[str, Any],
    post_lines: list[dict[str, Any]],
) -> dict[str, Any]:
    from src.counter_sale.books import get_book
    from src.counter_sale.calc import normalize_vat_mode

    vat_kind = normalize_vat_mode(vat_mode)
    book = get_book(
        branch,
        sale_kind=sale_kind,  # type: ignore[arg-type]
        vat_kind=vat_kind,  # type: ignore[arg-type]
        bookno=bookno,
        prefix=prefix,
    )
    totals = calc.get("totals") or {}
    preview_lines: list[dict[str, Any]] = []
    for L in calc.get("lines") or []:
        mtp = float(L.get("mtp") or 1) or 1.0
        qty = float(L.get("qty") or 0)
        preview_lines.append(
            {
                "bcode": L.get("bcode"),
                "detail": L.get("detail"),
                "qty": qty,
                "ui": L.get("ui"),
                "mtp": mtp,
                "use_pack": bool(L.get("use_pack")),
                "stock_qty": float(L.get("stock_qty") or stock_units(qty, mtp)),
                "price": L.get("price"),
                "amount": L.get("amount"),
            }
        )
    return {
        "dry_run": True,
        "status": "dry_run",
        "billno": None,
        "message": "COUNTER_SALE_WRITE_ENABLED ยังปิด — ยังไม่เขียน PARTS9 (Dry Run)",
        "branch": branch.upper(),
        "sale_kind": sale_kind,
        "vat_kind": vat_kind,
        "bookno": book.bookno if book else bookno,
        "prefix": book.prefix if book else prefix,
        "acctno": acctno or ("000" if sale_kind == "cash" else ""),
        "acctname": acctname or ("เงินสด" if sale_kind == "cash" else ""),
        "beforetax": totals.get("beforetax"),
        "tax": totals.get("tax"),
        "aftertax": totals.get("aftertax"),
        "lines": preview_lines,
        "line_count": len(preview_lines),
        "write_enabled": False,
        "payload_lines": post_lines,
    }


def post_payload(
    branch: str,
    *,
    sale_kind: str,
    vat_mode: VatMode,
    bookno: str | None,
    prefix: str | None,
    acctno: str,
    acctname: str,
    operator: str,
    lines: list[dict[str, Any]],
    atprice: int = 1,
    unlocked_line_ids: list[str] | None = None,
    idempotency_key: str = "",
    draft_id: str = "",
    remarks: str = "",
    allow_oversell: bool = False,
    write_enabled: bool = False,
    allow_price_override: bool = False,
) -> dict[str, Any]:
    if draft_id and idempotency_key and write_enabled:
        claimed = db.claim_draft_idempotency(draft_id, idempotency_key)
        if claimed and claimed.get("posted_billno"):
            return {
                "billno": claimed["posted_billno"],
                "idempotent": True,
                "draft_id": draft_id,
            }

    if sale_kind == "credit":
        acct = (acctno or "").strip()
        if not acct:
            raise CounterSaleError("customer", "เลือกลูกหนี้ก่อนขายเชื่อ")
        cust = get_customer(branch, acct)
        if not cust:
            raise CounterSaleError("customer", f"ไม่พบลูกหนี้ {acct}")
        if cust.get("credit_blocked"):
            raise CounterSaleError(
                "credit_blocked",
                "ลูกหนี้นี้งดให้เครดิต — ไม่สามารถขายเชื่อได้",
                details={
                    "acctno": cust.get("acctno"),
                    "acctname": cust.get("acctname"),
                },
            )

    calc = calc_payload(
        branch,
        vat_mode=vat_mode,
        atprice=atprice,
        lines=lines,
        unlocked_line_ids=unlocked_line_ids,
        allow_price_override=allow_price_override,
    )
    if calc.get("blocked"):
        raise CounterSaleError(
            "below_cost",
            calc.get("block_message") or "ราคาต่ำกว่าทุน",
            details={"lines": [L for L in calc["lines"] if L.get("below_cost_blocked")]},
        )

    post_lines = _post_lines_from_calc(calc)

    if not write_enabled:
        return _dry_run_plan(
            branch,
            sale_kind=sale_kind,
            vat_mode=vat_mode,
            bookno=bookno,
            prefix=prefix,
            acctno=acctno,
            acctname=acctname,
            calc=calc,
            post_lines=post_lines,
        )

    result = post_sale(
        branch=branch,
        sale_kind=sale_kind,
        vat_mode=vat_mode,
        bookno=bookno,
        prefix=prefix,
        acctno=acctno or ("000" if sale_kind == "cash" else ""),
        acctname=acctname or ("เงินสด" if sale_kind == "cash" else ""),
        operator=operator,
        lines=post_lines,
        remarks=remarks,
        allow_oversell=allow_oversell,
        totals=calc.get("totals"),
    )
    result["dry_run"] = False

    if draft_id:
        try:
            db.save_draft(
                {
                    "id": draft_id,
                    "branch": branch.upper(),
                    "sale_kind": sale_kind,
                    "status": "posted",
                    "idempotency_key": idempotency_key or None,
                    "posted_billno": result["billno"],
                    "payload": {"lines": post_lines, "totals": calc.get("totals")},
                }
            )
        except Exception:
            log.exception("draft claim save failed")

    settings = get_counter_sale_settings()
    if sale_kind == "cash" and settings.companion_public_base_url:
        result["companion_url"] = settings.companion_public_base_url.rstrip("/") + "/companion/"
    if sale_kind == "credit" and settings.receive_notes_public_base_url:
        result["receive_notes_url"] = (
            settings.receive_notes_public_base_url.rstrip("/") + "/receive-notes/"
        )
    return result


def unlock_below_cost(
    *,
    line_user_id: str,
    draft_id: str,
    line_id: str,
    reason: str,
) -> dict[str, Any]:
    if not can_unlock_below_cost(line_user_id):
        raise CounterSaleError("forbidden", "ต้องเป็นแอดมิน/ผู้บริหารจึงปลดบล็อกราคาต่ำกว่าทุนได้")
    if not (reason or "").strip():
        raise CounterSaleError("reason", "ระบุเหตุผลในการปลดบล็อก")
    draft = db.get_draft(draft_id) or {
        "id": draft_id or str(uuid.uuid4()),
        "status": "open",
        "unlocked_lines": [],
    }
    unlocked = list(draft.get("unlocked_lines") or [])
    unlocked.append(
        {
            "line_id": line_id,
            "reason": reason.strip(),
            "by": line_user_id,
        }
    )
    draft["unlocked_lines"] = unlocked
    db.save_draft(draft)
    return {"ok": True, "draft_id": draft["id"], "unlocked_lines": unlocked}


# ---- special order ----------------------------------------------------------

def create_special_order(payload: dict[str, Any], *, owner: str) -> dict[str, Any]:
    product_id = payload.get("product_id")
    if not product_id and payload.get("descr"):
        product = db.upsert_soft_product(
            {
                "descr": payload.get("descr"),
                "supplier_hint": payload.get("supplier"),
                "last_quote": payload.get("price"),
                "photos": payload.get("photos") or [],
            }
        )
        product_id = product["id"]
    row = {
        "branch": str(payload.get("branch") or "HQ").upper(),
        "product_id": product_id,
        "acctno": payload.get("acctno"),
        "customer_name": payload.get("customer_name") or payload.get("acctname"),
        "qty": payload.get("qty") or 1,
        "price": payload.get("price"),
        "vat_intent": payload.get("vat_intent") or "non_vat",
        "supplier": payload.get("supplier"),
        "po_ref": payload.get("po_ref"),
        "eta": payload.get("eta"),
        "deposit": payload.get("deposit") or 0,
        "notes": payload.get("notes"),
        "owner_line_user_id": owner,
        "status": payload.get("status") or "pending",
        "sale_kind": payload.get("sale_kind") or "cash",
    }
    return db.upsert_special_order(row)


def update_special_status(order_id: str, status: str, *, deep_link: str = "") -> dict[str, Any]:
    order = db.get_special_order(order_id)
    if not order:
        raise CounterSaleError("not_found", "ไม่พบรายการสั่งพิเศษ")
    order["status"] = status
    saved = db.upsert_special_order(order)
    event = {
        "ordered": "ordered",
        "arrived": "arrived",
        "awaiting_payment": "awaiting_payment",
    }.get(status)
    if event:
        notify_special_status(saved, event=event, deep_link=deep_link)
    return saved


def post_special_sale(
    order_id: str,
    *,
    operator: str,
    write_enabled: bool,
) -> dict[str, Any]:
    settings = get_counter_sale_settings()
    catchall = settings.catchall_bcode
    if not catchall:
        raise CounterSaleError("catchall", "ยังไม่ได้ตั้ง COUNTER_SALE_CATCHALL_BCODE")
    order = db.get_special_order(order_id)
    if not order:
        raise CounterSaleError("not_found", "ไม่พบรายการสั่งพิเศษ")
    product = order.get("products") or db.get_soft_product(str(order.get("product_id") or ""))
    soft_sku = ""
    soft_descr = ""
    if isinstance(product, dict):
        soft_sku = str(product.get("sku") or "")
        soft_descr = str(product.get("descr") or "")
    remark = f"{soft_sku} {soft_descr}".strip()[:60]
    vat_mode: VatMode = "non_vat"
    intent = str(order.get("vat_intent") or "").strip().lower()
    if intent in {"inclusive", "exclusive", "vat"}:
        vat_mode = "vat"
    sale_kind = str(order.get("sale_kind") or "cash")
    if not write_enabled:
        raise CounterSaleError("write_disabled", "ยังไม่เปิด COUNTER_SALE_WRITE_ENABLED")
    result = post_payload(
        str(order.get("branch") or "HQ"),
        sale_kind=sale_kind,
        vat_mode=vat_mode,
        bookno=None,
        prefix=None,
        acctno=str(order.get("acctno") or ("000" if sale_kind == "cash" else "")),
        acctname=str(order.get("customer_name") or ""),
        operator=operator,
        lines=[
            {
                "bcode": catchall,
                "qty": float(order.get("qty") or 1),
                "price": float(order.get("price") or 0),
                "detail": soft_descr or soft_sku or "สั่งพิเศษ",
                "remark": remark,
            }
        ],
        remarks=soft_sku[:30],
        write_enabled=True,
        allow_oversell=True,
    )
    order["status"] = "closed"
    order["posted_billno"] = result.get("billno")
    db.upsert_special_order(order)
    result["soft_sku"] = soft_sku
    return result


# ---- backorder --------------------------------------------------------------

def create_hold(payload: dict[str, Any], *, owner: str) -> dict[str, Any]:
    bcode = str(payload.get("bcode") or "").strip()
    if not bcode:
        raise CounterSaleError("bcode", "ต้องระบุรหัสสินค้า")
    branch = str(payload.get("branch") or "HQ").upper()
    product = lookup_product(branch, bcode)
    if not product:
        raise CounterSaleError("product", f"ไม่พบ {bcode} ในแคตตาล็อก")

    po_ref = payload.get("po_ref")
    iclow_id = payload.get("iclow_id")
    # Best-effort: ensure HQ ICLOW waiting when no PO (purchasing trigger).
    if branch == "HQ" and not po_ref:
        try:
            from src.transfer.writers._engine import writer_engine_for_branch
            from src.transfer.writers.iclow_low import ensure_hq_low_stock_iclow
            from datetime import date

            eng = writer_engine_for_branch("HQ")
            with eng.begin() as conn:
                ensure_hq_low_stock_iclow(
                    conn,
                    bcode=bcode,
                    qtyoh=float(product.get("qtyoh2") or 0),
                    on=date.today(),
                )
        except Exception:
            log.exception("ensure ICLOW for backorder failed")

    row = {
        "branch": branch,
        "bcode": bcode,
        "descr": product.get("descr"),
        "qty": float(payload.get("qty") or 1),
        "price": payload.get("price") or product.get("price1"),
        "acctno": payload.get("acctno"),
        "customer_name": payload.get("customer_name") or payload.get("acctname"),
        "fulfill": payload.get("fulfill") or "pickup",
        "notes": payload.get("notes"),
        "owner_line_user_id": owner,
        "source": payload.get("source") or "manual",
        "po_ref": po_ref,
        "iclow_id": iclow_id,
        "eta": payload.get("eta"),
        "deposit": payload.get("deposit") or 0,
        "status": "waiting",
    }
    hold = db.upsert_hold(row)
    if not po_ref:
        try:
            if notify_purchasing_no_po(hold):
                hold["purchasing_notified_at"] = hold.get("updated_at")
                db.upsert_hold(hold)
        except Exception:
            log.exception("purchasing notify failed")
    return hold


def mark_hold_arrived(hold_id: str, *, deep_link: str = "") -> dict[str, Any]:
    hold = db.get_hold(hold_id)
    if not hold:
        raise CounterSaleError("not_found", "ไม่พบรายการรอสินค้า")
    if hold.get("restock_notified_at") and hold.get("status") == "ready":
        return hold
    hold["status"] = "ready"
    db.upsert_hold(hold)
    notify_backorder_restock(hold, deep_link=deep_link)
    db.mark_hold_restock_notified(hold_id)
    return db.get_hold(hold_id) or hold


__all__ = [
    "meta_payload",
    "calc_payload",
    "post_payload",
    "scrub_unauthorized_price_overrides",
    "unlock_below_cost",
    "search_customers",
    "search_products",
    "lookup_product",
    "get_customer",
    "create_special_order",
    "update_special_status",
    "post_special_sale",
    "create_hold",
    "mark_hold_arrived",
]
