"""LINE access gates for HQ-receive privileged actions (unlock / adopt)."""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)

_UNLOCK_GROUPS = frozenset({"admin", "exec"})
# lan stays non-elevated; Tailscale CGNAT sessions may unlock/adopt (remote ops).
_SYNTHETIC_UIDS = frozenset({"tailscale", "lan"})
_TAILSCALE_UID = "tailscale"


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


def _is_elevated(line_user_id: str | None) -> bool:
    uid = (line_user_id or "").strip()
    if uid == _TAILSCALE_UID:
        return True
    return _access_group(line_user_id) in _UNLOCK_GROUPS


def can_unlock_receipt(line_user_id: str | None) -> bool:
    """True for LINE admin/exec or Tailscale — unlock confirmed → editing."""
    return _is_elevated(line_user_id)


def can_amend_paid_bill(line_user_id: str | None) -> bool:
    """True for LINE admin/exec only — save an edit of a bill that is already paid.

    Tailscale is excluded: that session is shared, so the history would not name a person.
    """
    return _access_group(line_user_id) in _UNLOCK_GROUPS


def can_adopt_legacy_bill(line_user_id: str | None) -> bool:
    """True for LINE admin/exec or Tailscale — import Kacc9 PIMAS into overlay."""
    return _is_elevated(line_user_id)


def can_cancel_credit_note(line_user_id: str | None) -> bool:
    """True for LINE admin/exec or Tailscale — cancel an unpaid HQ credit note."""
    return _is_elevated(line_user_id)
