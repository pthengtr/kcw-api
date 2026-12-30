"""Push yesterday's TAR net to Peung (auto LINE notice).

Runs on a systemd timer (default hourly 10:00–18:00 Asia/Bangkok). The
state file prevents duplicate daily sends; a failed push leaves the day
unmarked so the next tick retries.

After the 10:00 notice, the same tick reminds pending HQ/SYP confirms at
12:00 and asks น้อง to follow up at 15:00.

Recipient: TAR_TRANSFER_PUSH_LINE_USER_ID if set, otherwise an allowed
ops.line_access row whose display name matches TAR_TRANSFER_PUSH_NAMES
(default peung). Falls back to the known Peung LINE id roster.

Follow-up: TAR_TRANSFER_FOLLOWUP_LINE_USER_ID or TAR_TRANSFER_FOLLOWUP_NAMES
(default น้อง).

Channel: prefers the outbound/"new" OA (bot v2) when dual channels are
configured — TAR_TRANSFER_LINE_CHANNEL or LINE_OUTBOUND_CHANNEL, else "new".
"""

from __future__ import annotations

import argparse
import os
from datetime import date, datetime, timedelta
from pathlib import Path

import requests
from dotenv import load_dotenv
from sqlalchemy import text

load_dotenv()

from src.bot.line_bot import (  # noqa: E402
    outbound_line_channel,
    push_line_messages,
)
from src.db import get_engine  # noqa: E402
from src.expense_cash.approvers import PEUNG_LINE_USER_ID  # noqa: E402
from src.tar_transfer import store  # noqa: E402
from src.tar_transfer.summary import (  # noqa: E402
    bangkok_today,
    load_tar_transfer,
)
from src.tar_transfer.tracking import (  # noqa: E402
    bangkok_now,
    daily_notice_text,
    followup_text,
    notice_messages,
    reminder_text,
)

DEFAULT_PUSH_NAMES = "peung"
DEFAULT_FOLLOWUP_NAMES = "น้อง"
NONG_LINE_USER_ID = "Uf56b1698e5845d76f02ea45f40db8192"
REMIND_HOUR = 12
FOLLOWUP_HOUR = 15


def _split_names(raw: str) -> list[str]:
    names = []
    for part in raw.split(","):
        name = "".join(part.split()).casefold()
        if name:
            names.append(name)
    return names


def push_names() -> list[str]:
    raw = os.getenv("TAR_TRANSFER_PUSH_NAMES", DEFAULT_PUSH_NAMES)
    return _split_names(raw)


def followup_names() -> list[str]:
    raw = os.getenv("TAR_TRANSFER_FOLLOWUP_NAMES", DEFAULT_FOLLOWUP_NAMES)
    return _split_names(raw)


def explicit_push_user_ids() -> list[str]:
    raw = os.getenv("TAR_TRANSFER_PUSH_LINE_USER_ID", "")
    return [part.strip() for part in raw.split(",") if part.strip()]


def explicit_followup_user_ids() -> list[str]:
    raw = os.getenv("TAR_TRANSFER_FOLLOWUP_LINE_USER_ID", "")
    return [part.strip() for part in raw.split(",") if part.strip()]


def name_tokens(display_name: str) -> set[str]:
    """Compact form plus each word, so 'phu' matches 'PHU Nattapon W.'."""
    raw = display_name or ""
    compact = "".join(raw.split()).casefold()
    tokens = {compact} if compact else set()
    for word in raw.replace(".", " ").split():
        cleaned = "".join(ch for ch in word.casefold() if ch.isalnum())
        if cleaned:
            tokens.add(cleaned)
    return tokens


def line_user_ids_for_names(engine, names: list[str]) -> list[str]:
    wanted = []
    for part in names:
        token = "".join(part.split()).casefold()
        if token and token not in wanted:
            wanted.append(token)
    if not wanted:
        return []
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                select line_user_id, display_name
                from ops.line_access
                where is_allowed
                """
            )
        ).fetchall()
    found = []
    for line_user_id, display_name in rows:
        tokens = name_tokens(display_name or "")
        if any(token in tokens for token in wanted) and line_user_id not in found:
            found.append(line_user_id)
    return found


def push_recipient_ids(engine) -> list[str]:
    explicit = explicit_push_user_ids()
    if explicit:
        return explicit
    names = push_names()
    found = line_user_ids_for_names(engine, names)
    if found:
        return found
    # Peung is the only intended auto recipient; keep delivery working even
    # when display_name matching misses the ops.line_access row.
    if "peung" in names:
        return [PEUNG_LINE_USER_ID]
    return []


def followup_recipient_ids(engine) -> list[str]:
    explicit = explicit_followup_user_ids()
    if explicit:
        return explicit
    names = followup_names()
    found = line_user_ids_for_names(engine, names)
    if found:
        return found
    if "น้อง" in names:
        return [NONG_LINE_USER_ID]
    return []


def outbound_preference() -> str:
    return (
        os.getenv("TAR_TRANSFER_LINE_CHANNEL")
        or os.getenv("LINE_OUTBOUND_CHANNEL")
        or "new"
    ).strip() or "new"


def state_path() -> Path:
    raw = (os.getenv("TAR_TRANSFER_PUSH_STATE") or "").strip()
    if raw:
        return Path(raw)
    return Path.home() / ".local/state/kcw-api/tar-transfer-push-date"


def already_sent(day: date, path: Path | None = None) -> bool:
    file = path or state_path()
    try:
        return file.read_text(encoding="utf-8").strip() == day.isoformat()
    except OSError:
        return False


def mark_sent(day: date, path: Path | None = None) -> None:
    file = path or state_path()
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(day.isoformat() + "\n", encoding="utf-8")


def _push_messages(recipients: list[str], messages: list[dict]) -> str | None:
    """Push messages. Returns a retry note on quota 429, otherwise None."""
    pref = outbound_preference()
    previous_outbound = os.environ.get("LINE_OUTBOUND_CHANNEL")
    os.environ["LINE_OUTBOUND_CHANNEL"] = pref
    try:
        try:
            for line_user_id in recipients:
                push_line_messages(line_user_id, messages)
        except requests.HTTPError as exc:
            resp = getattr(exc, "response", None)
            if resp is not None and resp.status_code == 429:
                return (
                    "quota 429; "
                    "set LINE_CHANNEL_SECRET_2 + LINE_CHANNEL_ACCESS_TOKEN_2 "
                    "for bot v2 (or wait for monthly reset); will retry"
                )
            raise
    finally:
        if previous_outbound is None:
            os.environ.pop("LINE_OUTBOUND_CHANNEL", None)
        else:
            os.environ["LINE_OUTBOUND_CHANNEL"] = previous_outbound
    return None


def push_yesterday(*, force: bool = False, today: date | None = None) -> str:
    send_day = today or bangkok_today()
    if not force and already_sent(send_day):
        return f"already sent {send_day.isoformat()}"

    engine = get_engine()
    recipients = push_recipient_ids(engine)
    if not recipients:
        names = ", ".join(push_names()) or "(none)"
        raise SystemExit(
            "No LINE recipient. Set TAR_TRANSFER_PUSH_LINE_USER_ID "
            f"or match an allowed display name ({names})."
        )

    report_day = send_day - timedelta(days=1)
    summary = load_tar_transfer(engine, report_day)
    if not summary.get("ready") and not force:
        # Leave unmarked so the next timer tick retries once fin_* lands.
        latest = summary.get("latest") or "none"
        return (
            f"not ready {report_day.isoformat()} "
            f"(latest={latest}); will retry"
        )

    if summary.get("ready"):
        store.ensure_day(engine, report_day, summary["hq_net"], summary["syp_net"])

    pending = store.list_pending(engine)
    message = daily_notice_text(summary, pending, report_day)
    button_rows = [
        row
        for row in pending
        if row["bill_date"] <= report_day
    ]
    messages = notice_messages(message, button_rows)
    quota = _push_messages(recipients, messages)
    if quota:
        return f"{quota} for {report_day.isoformat()}"

    mark_sent(send_day)
    channel = outbound_line_channel(outbound_preference())
    channel_name = channel.name if channel else "default"
    return (
        f"pushed {report_day.isoformat()} to {len(recipients)} user(s) "
        f"via {channel_name}"
    )


def _seed_if_ready(engine, send_day: date) -> None:
    report_day = send_day - timedelta(days=1)
    summary = load_tar_transfer(engine, report_day)
    if summary.get("ready"):
        store.ensure_day(engine, report_day, summary["hq_net"], summary["syp_net"])


def remind_pending(*, today: date | None = None) -> str:
    send_day = today or bangkok_today()
    engine = get_engine()
    if store.notice_sent(engine, send_day, "remind"):
        return f"remind already sent {send_day.isoformat()}"
    _seed_if_ready(engine, send_day)
    pending = store.list_pending(engine)
    if not pending:
        return f"remind skip {send_day.isoformat()} (none pending)"

    recipients = push_recipient_ids(engine)
    if not recipients:
        return "remind skip (no recipient)"

    text = reminder_text(pending)
    quota = _push_messages(recipients, notice_messages(text, pending))
    if quota:
        return f"remind {quota}"
    store.mark_notice(engine, send_day, "remind")
    return f"reminded {len(pending)} pending item(s) to {len(recipients)} user(s)"


def followup_pending(*, today: date | None = None) -> str:
    send_day = today or bangkok_today()
    engine = get_engine()
    if store.notice_sent(engine, send_day, "followup"):
        return f"followup already sent {send_day.isoformat()}"
    _seed_if_ready(engine, send_day)
    pending = store.list_pending(engine)
    if not pending:
        return f"followup skip {send_day.isoformat()} (none pending)"

    recipients = followup_recipient_ids(engine)
    if not recipients:
        names = ", ".join(followup_names()) or "(none)"
        return f"followup skip (no recipient for {names})"

    text = followup_text(pending)
    quota = _push_messages(recipients, notice_messages(text, pending))
    if quota:
        return f"followup {quota}"
    store.mark_notice(engine, send_day, "followup")
    return f"followup {len(pending)} pending item(s) to {len(recipients)} user(s)"


def run_tick(
    *,
    force: bool = False,
    today: date | None = None,
    now: datetime | None = None,
) -> str:
    current = bangkok_now(now)
    send_day = today or current.date()
    notes = [push_yesterday(force=force, today=send_day)]
    if current.hour >= REMIND_HOUR:
        notes.append(remind_pending(today=send_day))
    if current.hour >= FOLLOWUP_HOUR:
        notes.append(followup_pending(today=send_day))
    return "; ".join(notes)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Push yesterday's TAR net to LINE")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Send again even if today already pushed / data not ready",
    )
    args = parser.parse_args(argv)
    print(run_tick(force=args.force))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
