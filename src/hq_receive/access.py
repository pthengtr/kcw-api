"""LINE access gates for HQ-receive privileged actions (unlock / adopt)."""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)

_UNLOCK_GROUPS = frozenset({"admin", "exec"})
_SYNTHETIC_UIDS = frozenset({"tailscale", "lan"})


def _access_group(line_user_id: str | None) -> str:
    uid = (line_user_id or "").strip()
    if not uid or uid in _SYNTHETIC_UIDS:
        return ""
    try:
        from src.access.helper import get_line_access
        from src.db.engine import get_engine

        access = get_line_access(get_engine(), uid)
    except Exception:
        log.exception("hq-receive access lookup failed")
        return ""
    return ((access or {}).get("access_group") or "").strip().lower()


def can_unlock_receipt(line_user_id: str | None) -> bool:
    """True for LINE access_group admin or exec — unlock confirmed → editing."""
    return _access_group(line_user_id) in _UNLOCK_GROUPS


def can_adopt_legacy_bill(line_user_id: str | None) -> bool:
    """True for LINE access_group admin or exec — import Kacc9 PIMAS into overlay."""
    return _access_group(line_user_id) in _UNLOCK_GROUPS
