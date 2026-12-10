"""LINE access gates for receive-notes privileged actions."""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)

_CANCEL_RECEIPT_GROUPS = frozenset({"admin", "exec"})


def _access_group(line_user_id: str | None) -> str:
    uid = (line_user_id or "").strip()
    if not uid or uid == "tailscale":
        return ""
    try:
        from src.access.helper import get_line_access
        from src.db.engine import get_engine

        access = get_line_access(get_engine(), uid)
    except Exception:
        log.exception("receive-notes access lookup failed")
        return ""
    return ((access or {}).get("access_group") or "").strip().lower()


def can_cancel_receive_receipt(line_user_id: str | None) -> bool:
    """True for LINE access_group admin or exec — cancel receipt → pending note."""
    return _access_group(line_user_id) in _CANCEL_RECEIPT_GROUPS
