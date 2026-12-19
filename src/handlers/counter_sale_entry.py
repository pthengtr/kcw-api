from __future__ import annotations

import os
import re

from src.bot.branch_link_buttons import branch_uri_buttons
from src.handlers.branch_tool_links import (
    collect_branch_tool_links,
    is_elevated_access,
)
from src.jobs.heartbeat import get_all_worker_status
from src.jobs.hq_worker import filter_worker_status_rows
from src.staff_shell.auth import entry_link_ttl_seconds
from src.counter_sale import APP
from src.counter_sale.config import get_counter_sale_settings
from src.transfer.net import rewrite_base_port

COUNTER_SALE_PORT = int(os.getenv("COUNTER_SALE_LISTEN_PORT", "8798"))

COMMANDS = {
    "ขายสด": "/sale-cash/",
    "ขายเชื่อ": "/sale-credit/",
    "สั่งพิเศษ": "/sale-special/",
    "รอสินค้า": "/sale-backorder/",
    "ขายหน้าร้าน": "/sale-cash/",
    "backorder": "/sale-backorder/",
}


def _normalize_cmd(text: str) -> str:
    t = (text or "").strip().lower()
    return re.sub(r"\s+", "", t)


_NORM = {_normalize_cmd(k): v for k, v in COMMANDS.items()}


def is_counter_sale_command(text: str) -> bool:
    return _normalize_cmd(text) in _NORM


def counter_sale_path(text: str) -> str:
    return _NORM.get(_normalize_cmd(text), "/sale-cash/")


def _rewrite_worker_urls(workers: list[dict]) -> list[dict]:
    env_lan = (os.getenv("COUNTER_SALE_PUBLIC_BASE_URL") or "").strip()
    env_ts = (os.getenv("COUNTER_SALE_TAILSCALE_BASE_URL") or "").strip()
    out = []
    for worker in workers:
        row = dict(worker)
        lan = rewrite_base_port(row.get("explorer_public_base_url"), COUNTER_SALE_PORT) or ""
        ts = rewrite_base_port(row.get("explorer_tailscale_base_url"), COUNTER_SALE_PORT) or ""
        if env_lan:
            lan = env_lan
        if env_ts:
            ts = env_ts
        row["counter_sale_public_base_url"] = lan
        row["counter_sale_tailscale_base_url"] = ts
        out.append(row)
    return out


def handle_counter_sale_command(
    engine,
    *,
    line_user_id: str,
    display_name: str | None = None,
    access: dict | None = None,
    path: str = "/sale-cash/",
    title: str = "ขายสด",
) -> dict:
    settings = get_counter_sale_settings()
    secret = settings.token_secret
    if not secret:
        return {"type": "text", "text": "ยังไม่ได้ตั้ง STOCK_CHECK_TOKEN_SECRET บนเซิร์ฟเวอร์ครับ"}

    elevated = is_elevated_access(access)
    workers = _rewrite_worker_urls(
        filter_worker_status_rows(get_all_worker_status(engine, offline_after_seconds=60))
    )
    links = collect_branch_tool_links(
        workers,
        line_user_id=line_user_id,
        display_name=display_name,
        secret=secret,
        ttl_seconds=entry_link_ttl_seconds(settings.stock_check_token_ttl_seconds),
        path=path,
        lan_url_key="counter_sale_public_base_url",
        tailscale_url_key="counter_sale_tailscale_base_url",
        include_tailscale=elevated,
        mint_app=APP,
        branches={"HQ", "SYP"},
    )
    if not links:
        return {
            "type": "text",
            "text": "ยังไม่พบเซิร์ฟเวอร์ขายหน้าร้านครับ (รอ heartbeat จาก HQ/SYP)",
        }
    from src.handlers.branch_tool_links import elevated_wifi_hint

    return branch_uri_buttons(
        title=title,
        alt_text=f"{title} — กดเปิด",
        links=links,
        wifi_hint=elevated_wifi_hint(elevated, allow_tailscale_copy=True),
    )
