"""Elevated gates for below-cost unlock and cancel."""

from __future__ import annotations

import logging

from src.access.helper import get_line_access
from src.handlers.branch_tool_links import ELEVATED_ACCESS_GROUPS, is_elevated_access

log = logging.getLogger(__name__)

_SYNTHETIC_UIDS = frozenset({"lan", "tailscale"})


def can_unlock_below_cost(line_user_id: str) -> bool:
    uid = (line_user_id or "").strip()
    if not uid or uid in _SYNTHETIC_UIDS:
        return False
    try:
        from src.db.engine import get_engine

        access = get_line_access(get_engine(), uid)
    except Exception:
        log.exception("counter-sale access lookup failed")
        return False
    return is_elevated_access(access)


def can_override_price(line_user_id: str) -> bool:
    """Custom typed unit price — same elevated gate as below-cost unlock."""
    return can_unlock_below_cost(line_user_id)


def can_cancel_bill(line_user_id: str) -> bool:
    return can_unlock_below_cost(line_user_id)


def access_group(line_user_id: str) -> str:
    uid = (line_user_id or "").strip()
    if not uid or uid in _SYNTHETIC_UIDS:
        return ""
    try:
        from src.db.engine import get_engine

        access = get_line_access(get_engine(), uid) or {}
    except Exception:
        log.exception("counter-sale access_group lookup failed")
        return ""
    return str(access.get("access_group") or "").strip().lower()


__all__ = [
    "ELEVATED_ACCESS_GROUPS",
    "can_cancel_bill",
    "can_override_price",
    "can_unlock_below_cost",
    "access_group",
    "is_elevated_access",
]
