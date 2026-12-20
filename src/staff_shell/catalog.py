"""Single catalog for LINE Flex menu + in-app service launcher."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any


# Phase A: open to every known access_group used in ops.line_access.
OPEN_GROUPS = frozenset({"admin", "exec", "staff", "user", "guest", "cash_approver"})

# Display order for LINE Flex + Web launcher category sections (id → Thai title).
MENU_CATEGORIES: tuple[tuple[str, str], ...] = (
    ("products", "สินค้าและสต็อก"),
    ("procurement", "จัดซื้อ"),
    ("sales", "ขาย"),
    ("accounting", "การเงิน"),
)

# Preferred service order within each category (and overall card / waffle flow).
_CATEGORY_SERVICE_ORDER: dict[str, tuple[str, ...]] = {
    "products": ("parts9-explorer", "stock-check", "transfer", "product-image"),
    "procurement": ("hq-po", "hq-transport", "hq-receive", "hq-putaway"),
    "sales": (
        "sale-cash",
        "sale-credit",
        "sale-special",
        "sale-backorder",
        "online-sale",
    ),
    "accounting": ("companion", "receive-notes", "pay-notes"),
}

HELP_SERVICE_ID = "help"


def _port(env_key: str, default: int) -> int:
    raw = (os.getenv(env_key) or "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class ServiceDef:
    id: str
    label: str
    line_command: str
    app: str
    path: str
    port: int
    hosts: frozenset[str]
    web: bool = True
    icon: str = "app"
    category: str = "products"


# Web services shown in the waffle launcher (and also in LINE menu).
WEB_SERVICES: tuple[ServiceDef, ...] = (
    ServiceDef(
        id="stock-check",
        label="เช็คสต็อก",
        line_command="เช็คสต็อก",
        app="stock-check",
        path="/stock-check/",
        port=_port("STOCK_CHECK_LISTEN_PORT", 8787),
        hosts=frozenset({"HQ", "SYP"}),
        icon="stock",
        category="products",
    ),
    ServiceDef(
        id="companion",
        label="ไทเกอร์เพย์",
        line_command="ไทเกอร์",
        app="companion",
        path="/companion/",
        port=_port("COMPANION_LISTEN_PORT", 8000),
        hosts=frozenset({"HQ"}),
        icon="pay",
        category="accounting",
    ),
    ServiceDef(
        id="parts9-explorer",
        label="ค้นหา",
        line_command="ค้นหา",
        app="parts9-explorer",
        path="/parts9/",
        port=_port("PARTS9_EXPLORER_LISTEN_PORT", 8788),
        hosts=frozenset({"HQ", "SYP"}),
        icon="search",
        category="products",
    ),
    ServiceDef(
        id="transfer",
        label="โอนสินค้า",
        line_command="โอนสินค้า",
        app="kcw-transfer",
        path="/transfer/",
        port=_port("TRANSFER_LISTEN_PORT", 8792),
        hosts=frozenset({"HQ", "SYP"}),
        icon="transfer",
        category="products",
    ),
    ServiceDef(
        id="hq-po",
        label="สั่งซื้อ",
        line_command="สั่งซื้อ",
        app="kcw-hq-po",
        path="/hq-po/",
        port=_port("HQ_PO_LISTEN_PORT", 8793),
        hosts=frozenset({"HQ"}),
        icon="po",
        category="procurement",
    ),
    ServiceDef(
        id="hq-receive",
        label="คีย์สินค้าเข้า",
        line_command="รับสินค้า",
        app="kcw-hq-receive",
        path="/hq-receive/",
        port=_port("HQ_RECEIVE_LISTEN_PORT", 8795),
        hosts=frozenset({"HQ"}),
        icon="receive",
        category="procurement",
    ),
    ServiceDef(
        id="hq-transport",
        label="รับของขนส่ง",
        line_command="รับของจากขนส่ง",
        app="kcw-hq-receive",
        path="/hq-transport/",
        port=_port("HQ_RECEIVE_LISTEN_PORT", 8795),
        hosts=frozenset({"HQ"}),
        icon="truck",
        category="procurement",
    ),
    ServiceDef(
        id="hq-putaway",
        label="จัดเก็บสินค้า",
        line_command="จัดเก็บสินค้า",
        app="kcw-hq-receive",
        path="/hq-putaway/",
        port=_port("HQ_RECEIVE_LISTEN_PORT", 8795),
        hosts=frozenset({"HQ"}),
        icon="shelves",
        category="procurement",
    ),
    ServiceDef(
        id="sale-cash",
        label="ขายสด",
        line_command="ขายสด",
        app="kcw-counter-sale",
        path="/sale-cash/",
        port=_port("COUNTER_SALE_LISTEN_PORT", 8798),
        hosts=frozenset({"HQ", "SYP"}),
        icon="hand-coins",
        category="sales",
    ),
    ServiceDef(
        id="sale-credit",
        label="ขายเชื่อ",
        line_command="ขายเชื่อ",
        app="kcw-counter-sale",
        path="/sale-credit/",
        port=_port("COUNTER_SALE_LISTEN_PORT", 8798),
        hosts=frozenset({"HQ", "SYP"}),
        icon="file-text",
        category="sales",
    ),
    ServiceDef(
        id="sale-special",
        label="สั่งพิเศษ",
        line_command="สั่งพิเศษ",
        app="kcw-counter-sale",
        path="/sale-special/",
        port=_port("COUNTER_SALE_LISTEN_PORT", 8798),
        hosts=frozenset({"HQ", "SYP"}),
        icon="package-plus",
        category="sales",
    ),
    ServiceDef(
        id="sale-backorder",
        label="รอสินค้า",
        line_command="รอสินค้า",
        app="kcw-counter-sale",
        path="/sale-backorder/",
        port=_port("COUNTER_SALE_LISTEN_PORT", 8798),
        hosts=frozenset({"HQ", "SYP"}),
        icon="clock",
        category="sales",
    ),
    ServiceDef(
        id="online-sale",
        label="ขายออนไลน์",
        line_command="ขายออนไลน์",
        app="kcw-online-sale",
        path="/online-sale/",
        port=_port("ONLINE_SALE_LISTEN_PORT", 8796),
        hosts=frozenset({"HQ"}),
        icon="cart",
        category="sales",
    ),
    ServiceDef(
        id="pay-notes",
        label="ชำระเจ้าหนี้",
        line_command="ชำระเจ้าหนี้",
        app="pay-notes",
        path="/pay-notes/",
        port=_port("PAY_NOTES_LISTEN_PORT", 8791),
        hosts=frozenset({"HQ"}),
        icon="notes",
        category="accounting",
    ),
    ServiceDef(
        id="receive-notes",
        label="รับชำระลูกหนี้",
        line_command="รับชำระลูกหนี้",
        app="receive-notes",
        path="/receive-notes/",
        port=_port("RECEIVE_NOTES_LISTEN_PORT", 8797),
        hosts=frozenset({"HQ", "SYP"}),
        icon="ar",
        category="accounting",
    ),
)

# Chat-only / help entries for LINE Flex (not in waffle).
_LINE_ONLY: tuple[ServiceDef, ...] = (
    ServiceDef(
        id="product-image",
        label="จัดการรูปสินค้า",
        line_command="รูป",
        app="",
        path="",
        port=0,
        hosts=frozenset({"HQ", "SYP"}),
        web=False,
        icon="image",
        category="products",
    ),
    ServiceDef(
        id=HELP_SERVICE_ID,
        label="วิธีใช้งาน",
        line_command="help",
        app="",
        path="",
        port=0,
        hosts=frozenset({"HQ", "SYP"}),
        web=False,
        icon="help",
        category="help",
    ),
)

SERVICE_PERMISSIONS: dict[str, frozenset[str]] = {
    svc.id: OPEN_GROUPS for svc in WEB_SERVICES
}


def get_service(service_id: str) -> ServiceDef | None:
    sid = (service_id or "").strip()
    for svc in WEB_SERVICES:
        if svc.id == sid:
            return svc
    return None


def get_service_by_app(app: str) -> ServiceDef | None:
    claim = (app or "").strip()
    for svc in WEB_SERVICES:
        if svc.app == claim:
            return svc
    return None


def can_access_service(
    service_id: str,
    *,
    access_group: str | None,
    is_allowed: bool = True,
) -> bool:
    """Phase A: any allowed LINE user may use every catalogued web service."""
    if not is_allowed:
        return False
    svc = get_service(service_id)
    if not svc:
        return False
    allowed = SERVICE_PERMISSIONS.get(service_id, OPEN_GROUPS)
    group = (access_group or "guest").strip().lower() or "guest"
    # Unknown groups still pass while the map stays open.
    return group in allowed or allowed >= OPEN_GROUPS


def filter_web_services(
    *,
    site: str,
    access_group: str | None = None,
    is_allowed: bool = True,
) -> list[ServiceDef]:
    """Web waffle order matches LINE category order (``MENU_CATEGORIES``)."""
    site_u = (site or "").strip().upper() or "HQ"
    allowed: dict[str, ServiceDef] = {}
    for svc in WEB_SERVICES:
        if site_u not in svc.hosts:
            continue
        if not can_access_service(
            svc.id, access_group=access_group, is_allowed=is_allowed
        ):
            continue
        allowed[svc.id] = svc

    out: list[ServiceDef] = []
    seen: set[str] = set()
    for cid, _title in MENU_CATEGORIES:
        order = _CATEGORY_SERVICE_ORDER.get(cid) or ()
        for sid in order:
            svc = allowed.get(sid)
            if svc is None or sid in seen:
                continue
            out.append(svc)
            seen.add(sid)
        for svc in WEB_SERVICES:
            if (
                svc.category == cid
                and svc.id in allowed
                and svc.id not in seen
            ):
                out.append(svc)
                seen.add(svc.id)
    for svc in WEB_SERVICES:
        if svc.id in allowed and svc.id not in seen:
            out.append(svc)
            seen.add(svc.id)
    return out


def all_line_menu_services() -> tuple[ServiceDef, ...]:
    """Web + chat-only entries shown on the LINE Flex services card."""
    return WEB_SERVICES + _LINE_ONLY


def line_menu_entries() -> list[tuple[str, str]]:
    """(label, message) pairs for the LINE Flex services card."""
    return [(svc.label, svc.line_command) for svc in all_line_menu_services()]


def line_menu_help_service() -> ServiceDef | None:
    """Footer help entry (shown under categories, not inside a grid section)."""
    for svc in all_line_menu_services():
        if svc.id == HELP_SERVICE_ID:
            return svc
    return None


def line_menu_sections() -> list[tuple[str, list[ServiceDef]]]:
    """Category title → services, for a compact categorized Flex layout.

    New services only need a ``category`` on ``ServiceDef`` (or ``_LINE_ONLY``)
    that matches ``MENU_CATEGORIES``; empty categories are omitted. Help is
    excluded here and rendered via ``line_menu_help_service``.
    """
    by_id = {svc.id: svc for svc in all_line_menu_services()}
    sections: list[tuple[str, list[ServiceDef]]] = []
    for cid, title in MENU_CATEGORIES:
        order = _CATEGORY_SERVICE_ORDER.get(cid) or ()
        items = [by_id[sid] for sid in order if sid in by_id]
        # Any extra services tagged with this category append after the known order.
        known = set(order)
        extras = [
            svc
            for svc in all_line_menu_services()
            if svc.category == cid and svc.id not in known and svc.id != HELP_SERVICE_ID
        ]
        items.extend(extras)
        if items:
            sections.append((title, items))
    return sections


def _normalize_cmd(text: str) -> str:
    t = (text or "").strip().lower()
    return re.sub(r"\s+", "", t)


_LINE_CMD_TO_SERVICE_ID: dict[str, str] = {
    _normalize_cmd(svc.line_command): svc.id for svc in all_line_menu_services()
}


def resolve_line_menu_service_id(text: str) -> str | None:
    """Map a LINE message (menu tap or typed command) to a catalog service id."""
    return _LINE_CMD_TO_SERVICE_ID.get(_normalize_cmd(text))


# In-app launcher labels that differ from the LINE menu label (empty = use svc.label).
_SHELL_LABELS: dict[str, str] = {}


def service_public_dict(svc: ServiceDef, *, current: bool = False) -> dict[str, Any]:
    return {
        "id": svc.id,
        "label": _SHELL_LABELS.get(svc.id, svc.label),
        "path": svc.path,
        "port": svc.port,
        "icon": svc.icon,
        "current": current,
    }
