"""Elevated gates for below-cost unlock and cancel."""

from __future__ import annotations

from src.access.helper import get_line_access
from src.handlers.branch_tool_links import ELEVATED_ACCESS_GROUPS, is_elevated_access


def can_unlock_below_cost(line_user_id: str) -> bool:
    uid = (line_user_id or "").strip()
    if not uid or uid in {"lan", "tailscale"}:
        return False
    access = get_line_access(uid)
    return is_elevated_access(access)


def can_cancel_bill(line_user_id: str) -> bool:
    return can_unlock_below_cost(line_user_id)


def access_group(line_user_id: str) -> str:
    uid = (line_user_id or "").strip()
    if not uid:
        return ""
    access = get_line_access(uid) or {}
    return str(access.get("access_group") or "").strip().lower()


__all__ = [
    "ELEVATED_ACCESS_GROUPS",
    "can_cancel_bill",
    "can_unlock_below_cost",
    "access_group",
    "is_elevated_access",
]
