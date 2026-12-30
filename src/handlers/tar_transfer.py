from datetime import date

from src.access.helper import can_execute
from src.tar_transfer import store
from src.tar_transfer.push import followup_recipient_ids, push_recipient_ids
from src.tar_transfer.summary import (
    command_date,
    format_tar_transfer_message,
    is_tar_transfer_command,
    load_tar_transfer,
)
from src.tar_transfer.tracking import (
    POSTBACK_PREFIX,
    already_confirmed_reply,
    bangkok_now,
    confirm_reply,
    daily_notice_text,
    notice_messages,
    status_line,
)

__all__ = [
    "COMMAND",
    "handle_tar_confirm_postback",
    "handle_tar_transfer_command",
    "is_tar_confirm_postback",
    "is_tar_transfer_command",
]

COMMAND = "โอนtar"
_DENIED = "บัญชีนี้ไม่มีสิทธิ์ใช้คำสั่งนี้ครับ"


def is_tar_confirm_postback(data: str) -> bool:
    return (data or "").startswith(POSTBACK_PREFIX)


def can_manage_tar(engine, access: dict | None) -> bool:
    group = (access or {}).get("access_group") or ""
    line_user_id = (access or {}).get("line_user_id") or ""
    if can_execute(group, COMMAND):
        return True
    if not line_user_id:
        return False
    allowed = set(push_recipient_ids(engine)) | set(followup_recipient_ids(engine))
    return line_user_id in allowed


def _confirmer_name(access: dict | None, line_user_id: str) -> str:
    access = access or {}
    return (
        (access.get("display_name") or "").strip()
        or (access.get("line_display_name") or "").strip()
        or line_user_id
    )


def _ensure_summary_day(engine, target: date, summary: dict) -> list[dict]:
    if summary.get("ready"):
        store.ensure_day(engine, target, summary["hq_net"], summary["syp_net"])
    return store.list_day(engine, target)


def handle_tar_transfer_command(engine, user_text: str, access: dict | None) -> dict:
    if not can_manage_tar(engine, access):
        return {"type": "text", "text": _DENIED}

    try:
        target = command_date(user_text)
    except ValueError as exc:
        return {"type": "text", "text": str(exc)}

    summary = load_tar_transfer(engine, target)
    if not summary.get("ready"):
        return {"type": "text", "text": format_tar_transfer_message(summary)}

    rows = _ensure_summary_day(engine, target, summary)
    pending = store.list_pending(engine)
    parts = (user_text or "").strip().split()
    explicit_date = bool(parts) and parts[-1].casefold() not in {"tar", "โอนtar"}
    status = "\n".join(status_line(row) for row in rows)
    if explicit_date:
        text = format_tar_transfer_message(summary)
        if status:
            text = text + "\n" + status
        button_rows = [row for row in rows if not row.get("confirmed_at")]
    else:
        text = daily_notice_text(summary, pending, target)
        if status:
            text = text + "\n" + status
        button_rows = [row for row in pending if row["bill_date"] <= target]

    messages = notice_messages(text, button_rows)
    if len(messages) == 1:
        return {"type": "text", "text": messages[0]["text"]}
    return {"type": "messages", "messages": messages}


def handle_tar_confirm_postback(
    engine,
    data: str,
    *,
    line_user_id: str,
    access: dict | None = None,
) -> dict:
    access_row = dict(access or {})
    if line_user_id and not access_row.get("line_user_id"):
        access_row["line_user_id"] = line_user_id
    if not can_manage_tar(engine, access_row):
        return {"type": "text", "text": _DENIED}

    parts = (data or "").split(":")
    if len(parts) != 3 or parts[0] != "tar_confirm":
        return {"type": "text", "text": "โพสต์แบ็กไม่ถูกต้องครับ"}
    branch = parts[1]
    try:
        bill_date = date.fromisoformat(parts[2])
    except ValueError:
        return {"type": "text", "text": "โพสต์แบ็กไม่ถูกต้องครับ"}
    if branch not in {"hq", "syp"}:
        return {"type": "text", "text": "โพสต์แบ็กไม่ถูกต้องครับ"}

    summary = load_tar_transfer(engine, bill_date)
    if summary.get("ready"):
        store.ensure_day(engine, bill_date, summary["hq_net"], summary["syp_net"])

    existing = store.get_item(engine, bill_date, branch)
    if existing and existing.get("confirmed_at"):
        return {"type": "text", "text": already_confirmed_reply(existing)}

    row = store.confirm_item(
        engine,
        bill_date,
        branch,
        line_user_id=line_user_id,
        display_name=_confirmer_name(access_row, line_user_id),
        confirmed_at=bangkok_now(),
    )
    if not row:
        return {"type": "text", "text": "ยังไม่มีรายการโอน TAR ของวันนี้ให้ยืนยันครับ"}
    if row.get("confirmed_by_line_user_id") != line_user_id:
        return {"type": "text", "text": already_confirmed_reply(row)}
    pending = store.list_pending(engine)
    messages = notice_messages(confirm_reply(row, pending), pending)
    if len(messages) == 1:
        return {"type": "text", "text": messages[0]["text"]}
    return {"type": "messages", "messages": messages}
