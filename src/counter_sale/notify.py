"""Case-owner LINE push for backorder restock and special-order status."""

from __future__ import annotations

import logging
import os
from typing import Any, Literal

from src.bot.line_bot import (
    configured_line_channels,
    multicast_line_messages,
    outbound_line_channel,
    push_line_messages,
    use_line_channel,
)

log = logging.getLogger("kcw.counter_sale.notify")

CaseType = Literal["backorder", "special_order"]


def _channels():
    pref = (
        os.getenv("COUNTER_SALE_LINE_CHANNEL")
        or os.getenv("LINE_OUTBOUND_CHANNEL")
        or "new"
    ).strip().lower()
    channels = configured_line_channels()
    if not channels:
        return []
    if pref in {"all", "both", "*"}:
        pref = "new"
    chosen = outbound_line_channel(pref)
    return [chosen] if chosen else channels


def _deliver(ids: list[str], messages: list[dict]) -> int:
    if not ids or not messages:
        return 0
    channels = _channels()
    delivered = 0
    if not channels:
        try:
            multicast_line_messages(ids, messages)
            return len(ids)
        except Exception:
            log.exception("unbound multicast failed")
        for uid in ids:
            try:
                push_line_messages(uid, messages)
                delivered += 1
            except Exception:
                log.exception("push failed to %s", uid)
        return delivered

    for channel in channels:
        with use_line_channel(channel):
            if len(channels) == 1:
                try:
                    multicast_line_messages(ids, messages)
                    delivered += len(ids)
                    continue
                except Exception:
                    log.exception("multicast failed on %s", channel.name)
            for uid in ids:
                try:
                    push_line_messages(uid, messages)
                    delivered += 1
                except Exception:
                    log.exception("push failed on %s to %s", channel.name, uid)
    return delivered


def notify_case_owner(
    *,
    case_type: CaseType,
    owner_line_user_id: str,
    title: str,
    body: str,
    deep_link: str = "",
) -> int:
    uid = (owner_line_user_id or "").strip()
    if not uid or uid in {"lan", "tailscale"}:
        return 0
    text = f"{title}\n{body}".strip()
    if deep_link:
        text = f"{text}\n{deep_link}"
    messages = [{"type": "text", "text": text[:4000]}]
    return _deliver([uid], messages)


def notify_backorder_restock(hold: dict[str, Any], *, deep_link: str = "") -> int:
    owner = str(hold.get("owner_line_user_id") or "")
    bcode = str(hold.get("bcode") or "")
    qty = hold.get("qty")
    customer = str(hold.get("customer_name") or hold.get("acctname") or "")
    return notify_case_owner(
        case_type="backorder",
        owner_line_user_id=owner,
        title="รอสินค้า · ของถึงแล้ว",
        body=f"{bcode} × {qty:g} · {customer}".strip(" ·"),
        deep_link=deep_link,
    )


def notify_special_status(
    order: dict[str, Any],
    *,
    event: str,
    deep_link: str = "",
) -> int:
    owner = str(order.get("owner_line_user_id") or "")
    label = {
        "ordered": "สั่งพิเศษ · สั่งซัพพลายเออร์แล้ว",
        "arrived": "สั่งพิเศษ · ของถึงแล้ว",
        "awaiting_payment": "สั่งพิเศษ · รอชำระ",
        "eta": "สั่งพิเศษ · อัปเดต ETA",
    }.get(event, f"สั่งพิเศษ · {event}")
    soft = ""
    product = order.get("products") or {}
    if isinstance(product, dict):
        soft = str(product.get("sku") or product.get("descr") or "")
    customer = str(order.get("customer_name") or order.get("acctname") or "")
    return notify_case_owner(
        case_type="special_order",
        owner_line_user_id=owner,
        title=label,
        body=f"{soft} · {customer}".strip(" ·"),
        deep_link=deep_link,
    )


def notify_purchasing_no_po(hold: dict[str, Any]) -> int:
    """Optional one-shot to purchasing roster when hold has no open PO."""
    names = (os.getenv("COUNTER_SALE_PURCHASING_LINE_IDS") or "").strip()
    if not names:
        return 0
    ids = [x.strip() for x in names.split(",") if x.strip()]
    if not ids:
        return 0
    if hold.get("purchasing_notified_at"):
        return 0
    bcode = str(hold.get("bcode") or "")
    qty = hold.get("qty")
    text = f"รอสินค้า · ยังไม่มี PO\n{bcode} × {qty:g} — กรุณาเปิดรอสั่ง/สั่งซื้อ"
    return _deliver(ids, [{"type": "text", "text": text}])
