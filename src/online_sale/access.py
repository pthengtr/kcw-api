"""LINE access gate for online-sale privileged actions."""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)

_CANCEL_CNTAD_GROUPS = frozenset({"admin", "exec"})
# LAN / Tailscale sessions are not a person, so the audit row could not name one.
_SYNTHETIC_UIDS = frozenset({"lan", "tailscale", "unknown"})


def can_cancel_cntad(line_user_id: str | None) -> bool:
    """True only for a LINE user whose access_group is admin or exec."""
    uid = (line_user_id or "").strip()
    if not uid or uid in _SYNTHETIC_UIDS:
        return False
    try:
        from src.access.helper import get_line_access
        from src.db.engine import get_engine

        access = get_line_access(get_engine(), uid)
    except Exception:
        log.exception("online-sale access lookup failed")
        return False
    group = ((access or {}).get("access_group") or "").strip().lower()
    return group in _CANCEL_CNTAD_GROUPS
