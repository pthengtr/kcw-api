"""LINE copy and confirm buttons for daily TAR transfers."""

from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from src.tar_transfer.summary import format_money, format_tar_transfer_message

BANGKOK = ZoneInfo("Asia/Bangkok")

BRANCH_LABEL = {
    "hq": "HQ",
    "syp": "SYP",
}
BRANCH_AMOUNT_LABEL = {
    "hq": "TAR-CNTAR",
    "syp": "3TAR-3CNTAR",
}
POSTBACK_PREFIX = "tar_confirm:"


def bangkok_now(now: datetime | None = None) -> datetime:
    current = now or datetime.now(BANGKOK)
    if current.tzinfo is None:
        return current.replace(tzinfo=BANGKOK)
    return current.astimezone(BANGKOK)


def format_confirmed_at(value: datetime | None) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime):
        return bangkok_now(value).strftime("%Y-%m-%d %H:%M")
    return str(value)


def branch_label(branch: str) -> str:
    return BRANCH_LABEL.get(branch, branch.upper())


def amount_label(branch: str) -> str:
    return BRANCH_AMOUNT_LABEL.get(branch, branch)


def status_line(row: dict) -> str:
    label = f"{branch_label(row['branch'])} {amount_label(row['branch'])}"
    money = format_money(row["amount"])
    if row.get("confirmed_at"):
        who = (row.get("confirmed_by_name") or "").strip() or "ไม่ทราบชื่อ"
        when = format_confirmed_at(row.get("confirmed_at"))
        return f"{label}: {money} ยืนยันแล้ว โดย {who} {when}"
    return f"{label}: {money} ยังไม่ยืนยัน"


def format_overdue_block(rows: list[dict]) -> str:
    pending = [row for row in rows if not row.get("confirmed_at")]
    if not pending:
        return ""
    lines = ["ยอดค้างโอน"]
    current: date | None = None
    for row in pending:
        bill_date = row["bill_date"]
        if bill_date != current:
            current = bill_date
            lines.append(f"วันที่ {bill_date.isoformat()}")
        lines.append(
            f"{amount_label(row['branch'])}: {format_money(row['amount'])} "
            f"({branch_label(row['branch'])} ยังไม่ยืนยัน)"
        )
    return "\n".join(lines)


def format_pending_block(rows: list[dict], *, title: str) -> str:
    pending = [row for row in rows if not row.get("confirmed_at")]
    if not pending:
        return ""
    lines = [title]
    current: date | None = None
    for row in pending:
        bill_date = row["bill_date"]
        if bill_date != current:
            current = bill_date
            lines.append(f"วันที่ {bill_date.isoformat()}")
        lines.append(
            f"- {branch_label(row['branch'])} {amount_label(row['branch'])}: "
            f"{format_money(row['amount'])}"
        )
    return "\n".join(lines)


def confirm_button_label(row: dict, *, multi_day: bool) -> str:
    branch = branch_label(row["branch"])
    if multi_day:
        stamp = row["bill_date"].strftime("%d/%m")
        return f"{branch} {stamp} แล้ว"
    return f"ยืนยันโอน {branch} แล้ว"


def confirm_flex(rows: list[dict]) -> dict | None:
    pending = [row for row in rows if not row.get("confirmed_at")]
    if not pending:
        return None
    dates = {row["bill_date"] for row in pending}
    multi_day = len(dates) > 1
    buttons = []
    for row in pending:
        label = confirm_button_label(row, multi_day=multi_day)
        buttons.append(
            {
                "type": "button",
                "style": "primary",
                "height": "sm",
                "color": "#166534",
                "action": {
                    "type": "postback",
                    "label": label[:20],
                    "data": (
                        f"{POSTBACK_PREFIX}{row['branch']}:"
                        f"{row['bill_date'].isoformat()}"
                    ),
                    "displayText": label[:20],
                },
            }
        )
    return {
        "type": "flex",
        "altText": "ยืนยันโอน TAR",
        "contents": {
            "type": "bubble",
            "size": "kilo",
            "body": {
                "type": "box",
                "layout": "vertical",
                "spacing": "sm",
                "paddingAll": "12px",
                "contents": [
                    {
                        "type": "text",
                        "text": "กดยืนยันเมื่อโอนแล้ว",
                        "weight": "bold",
                        "size": "sm",
                        "wrap": True,
                    }
                ],
            },
            "footer": {
                "type": "box",
                "layout": "vertical",
                "spacing": "sm",
                "paddingAll": "12px",
                "contents": buttons,
            },
        },
    }


def notice_messages(text: str, rows: list[dict]) -> list[dict]:
    messages = [{"type": "text", "text": (text or "")[:5000]}]
    flex = confirm_flex(rows)
    if flex:
        messages.append(flex)
    return messages


def daily_notice_text(summary: dict, pending: list[dict], report_day: date) -> str:
    overdue = [
        row
        for row in pending
        if row["bill_date"] < report_day and not row.get("confirmed_at")
    ]
    parts = []
    overdue_text = format_overdue_block(overdue)
    if overdue_text:
        parts.append(overdue_text)
    parts.append(format_tar_transfer_message(summary))
    return "\n\n".join(parts)


def reminder_text(pending: list[dict]) -> str:
    return format_pending_block(pending, title="ยังไม่ได้ยืนยันโอน TAR")


def followup_text(pending: list[dict]) -> str:
    body = format_pending_block(pending, title="ช่วยติดตามการโอน TAR")
    if not body:
        return ""
    return body + "\nยังไม่มีการยืนยันครบ กรุณาช่วยติดตาม"


def confirm_reply(row: dict, pending: list[dict]) -> str:
    branch = branch_label(row["branch"])
    day = row["bill_date"].isoformat()
    who = (row.get("confirmed_by_name") or "").strip() or "ไม่ทราบชื่อ"
    when = format_confirmed_at(row.get("confirmed_at"))
    lines = [
        f"บันทึกยืนยันโอน {branch} วันที่ {day} แล้ว",
        f"ยอด: {format_money(row['amount'])}",
        f"ผู้ยืนยัน: {who}",
        f"เวลา: {when}",
    ]
    leftover = format_pending_block(pending, title="ยังค้างยืนยัน")
    if leftover:
        lines.append("")
        lines.append(leftover)
    else:
        lines.append("ยืนยันครบทุกรายการแล้ว")
    return "\n".join(lines)


def already_confirmed_reply(row: dict) -> str:
    branch = branch_label(row["branch"])
    day = row["bill_date"].isoformat()
    who = (row.get("confirmed_by_name") or "").strip() or "ไม่ทราบชื่อ"
    when = format_confirmed_at(row.get("confirmed_at"))
    return (
        f"{branch} วันที่ {day} ยืนยันแล้ว\n"
        f"ผู้ยืนยัน: {who}\n"
        f"เวลา: {when}"
    )
