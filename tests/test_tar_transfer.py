from datetime import date
from decimal import Decimal

import os

import pytest
import requests

from src.expense_cash.approvers import PEUNG_LINE_USER_ID
from src.handlers.router import route_user_text
from src.handlers.tar_transfer import (
    handle_tar_confirm_postback,
    handle_tar_transfer_command,
    is_tar_confirm_postback,
)
from src.handlers.transfer_entry import is_transfer_command
from src.tar_transfer import push as tar_push
from src.tar_transfer.push import (
    already_sent,
    followup_names,
    mark_sent,
    push_names,
    push_recipient_ids,
    push_yesterday,
    run_tick,
)
from src.tar_transfer.tracking import daily_notice_text, reminder_text
from src.tar_transfer.summary import (
    command_date,
    format_tar_transfer_message,
    is_tar_transfer_command,
    load_tar_transfer,
    parse_user_date,
)


class _Result:
    def __init__(self, row):
        self._row = row

    def one(self):
        return self._row

    def fetchall(self):
        return self._row


class _Connection:
    def __init__(self, row):
        self._row = row
        self.params = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def execute(self, sql, params=None):
        self.params = params
        return _Result(self._row)


class _Engine:
    def __init__(self, row):
        self.connection = _Connection(row)

    def connect(self):
        return self.connection


def _row(*, latest=date(2026, 10, 30)):
    return (
        Decimal("146140"),
        4,
        Decimal("-3610"),
        2,
        Decimal("43713"),
        3,
        Decimal("-1690"),
        1,
        latest,
    )


def test_command_shapes():
    assert is_tar_transfer_command("โอนtar")
    assert is_tar_transfer_command("โอน TAR")
    assert is_tar_transfer_command("โอนtar 2026-10-30")
    assert not is_tar_transfer_command("โอน")
    assert not is_tar_transfer_command("โอนสินค้า")
    assert not is_transfer_command("โอนtar")
    assert is_transfer_command("โอน")


def test_date_formats():
    today = date(2026, 10, 31)
    assert command_date("โอนtar", today=today) == date(2026, 10, 30)
    assert parse_user_date("2026-10-30", today=today) == date(2026, 10, 30)
    assert parse_user_date("30/10/2026", today=today) == date(2026, 10, 30)
    assert parse_user_date("30/10/2569", today=today) == date(2026, 10, 30)
    assert parse_user_date("30/10/69", today=today) == date(2026, 10, 30)
    assert command_date("โอนtar 30-10-2026", today=today) == date(2026, 10, 30)
    with pytest.raises(ValueError):
        parse_user_date("เมื่อวาน", today=today)


def test_net_is_tar_plus_negative_cntar():
    engine = _Engine(_row())
    summary = load_tar_transfer(engine, date(2026, 10, 30))
    assert summary["ready"] is True
    assert summary["hq_net"] == Decimal("142530")
    assert summary["syp_net"] == Decimal("42023")
    assert engine.connection.params == {"d": date(2026, 10, 30)}
    text = format_tar_transfer_message(summary)
    assert "TAR-CNTAR: 142,530.00" in text
    assert "3TAR-3CNTAR: 42,023.00" in text


def test_missing_day_says_latest():
    engine = _Engine(
        (0, 0, 0, 0, 0, 0, 0, 0, date(2026, 10, 30))
    )
    summary = load_tar_transfer(engine, date(2026, 10, 31))
    assert summary["ready"] is False
    text = format_tar_transfer_message(summary)
    assert "2026-10-31" in text
    assert "ข้อมูลล่าสุดถึงวันที่ 2026-10-30" in text


def _pending_row(bill_date, branch, amount, **extra):
    row = {
        "bill_date": bill_date,
        "branch": branch,
        "amount": Decimal(str(amount)),
        "confirmed_at": None,
        "confirmed_by_line_user_id": None,
        "confirmed_by_name": None,
    }
    row.update(extra)
    return row


def _patch_store(monkeypatch, *, pending=None, day_rows=None):
    pending = list(pending or [])
    day_rows = list(day_rows if day_rows is not None else pending)
    monkeypatch.setattr("src.handlers.tar_transfer.store.ensure_day", lambda *a, **k: None)
    monkeypatch.setattr("src.handlers.tar_transfer.store.list_day", lambda engine, day: day_rows)
    monkeypatch.setattr("src.handlers.tar_transfer.store.list_pending", lambda engine: pending)
    monkeypatch.setattr(tar_push.store, "ensure_day", lambda *a, **k: None)
    monkeypatch.setattr(tar_push.store, "list_pending", lambda engine: pending)
    monkeypatch.setattr(tar_push.store, "notice_sent", lambda engine, day, kind: False)
    monkeypatch.setattr(tar_push.store, "mark_notice", lambda engine, day, kind: None)


def test_route_admin_command(monkeypatch):
    monkeypatch.setattr(
        "src.tar_transfer.summary.bangkok_today",
        lambda now=None: date(2026, 10, 31),
    )
    _patch_store(monkeypatch, pending=[], day_rows=[])
    engine = _Engine(_row())
    result = route_user_text(
        engine,
        "โอนtar",
        {"access_group": "admin", "line_user_id": "Uadmin"},
    )
    assert result["text"].startswith("โอน TAR วันที่ 2026-10-30")
    assert engine.connection.params == {"d": date(2026, 10, 30)}


def test_route_denies_other_users(monkeypatch):
    monkeypatch.setattr(
        "src.handlers.tar_transfer.push_recipient_ids",
        lambda engine: [],
    )
    monkeypatch.setattr(
        "src.handlers.tar_transfer.followup_recipient_ids",
        lambda engine: [],
    )
    result = handle_tar_transfer_command(
        _Engine(_row()),
        "โอนtar 2026-10-30",
        {"access_group": "user", "line_user_id": "Ustaff"},
    )
    assert result["text"] == "บัญชีนี้ไม่มีสิทธิ์ใช้คำสั่งนี้ครับ"


def test_default_push_names_is_peung_only(monkeypatch):
    monkeypatch.delenv("TAR_TRANSFER_PUSH_NAMES", raising=False)
    assert push_names() == ["peung"]


def test_push_recipient_matches_display_name(monkeypatch):
    monkeypatch.delenv("TAR_TRANSFER_PUSH_LINE_USER_ID", raising=False)
    monkeypatch.setenv("TAR_TRANSFER_PUSH_NAMES", "narumonwit")
    engine = _Engine(
        [
            ("Uother", "Nu"),
            ("Unaru", "Narumon Wit"),
        ]
    )
    assert push_recipient_ids(engine) == ["Unaru"]


def test_push_recipient_falls_back_to_peung_roster(monkeypatch):
    monkeypatch.delenv("TAR_TRANSFER_PUSH_LINE_USER_ID", raising=False)
    monkeypatch.delenv("TAR_TRANSFER_PUSH_NAMES", raising=False)
    engine = _Engine([("Uother", "Nu")])
    assert push_recipient_ids(engine) == [PEUNG_LINE_USER_ID]


def test_push_state_skips_same_day(tmp_path):
    path = tmp_path / "sent"
    day = date(2026, 10, 31)
    assert already_sent(day, path) is False
    mark_sent(day, path)
    assert already_sent(day, path) is True
    assert already_sent(date(2026, 10, 30), path) is False


def test_push_yesterday_waits_when_not_ready(monkeypatch, tmp_path):
    monkeypatch.setenv("TAR_TRANSFER_PUSH_STATE", str(tmp_path / "sent"))
    monkeypatch.setattr(tar_push, "get_engine", lambda: _Engine([]))
    monkeypatch.setattr(tar_push, "push_recipient_ids", lambda engine: ["Upeung"])
    monkeypatch.setattr(
        tar_push,
        "load_tar_transfer",
        lambda engine, day: {
            "date": day.isoformat(),
            "ready": False,
            "latest": "2026-11-26",
        },
    )
    sent = []
    monkeypatch.setattr(
        tar_push,
        "push_line_messages",
        lambda uid, messages: sent.append((uid, messages)),
    )
    result = push_yesterday(today=date(2026, 11, 28))
    assert "not ready" in result
    assert sent == []
    assert already_sent(date(2026, 11, 28)) is False


def test_push_yesterday_prefers_outbound_without_bind(monkeypatch, tmp_path):
    monkeypatch.setenv("TAR_TRANSFER_PUSH_STATE", str(tmp_path / "sent"))
    monkeypatch.setenv("TAR_TRANSFER_LINE_CHANNEL", "new")
    monkeypatch.delenv("LINE_OUTBOUND_CHANNEL", raising=False)
    monkeypatch.setattr(tar_push, "get_engine", lambda: _Engine([]))
    monkeypatch.setattr(tar_push, "push_recipient_ids", lambda engine: ["Upeung"])
    monkeypatch.setattr(
        tar_push,
        "load_tar_transfer",
        lambda engine, day: {
            "date": day.isoformat(),
            "ready": True,
            "hq_net": 1,
            "syp_net": 2,
        },
    )
    _patch_store(monkeypatch, pending=[], day_rows=[])
    monkeypatch.setattr(
        "src.tar_transfer.tracking.format_tar_transfer_message",
        lambda summary: "TAR msg",
    )

    class _Channel:
        name = "secondary"

    seen_outbound: list[str | None] = []
    sent = []

    def fake_push(uid, messages):
        seen_outbound.append(os.environ.get("LINE_OUTBOUND_CHANNEL"))
        sent.append((uid, messages[0]["text"]))

    monkeypatch.setattr(tar_push, "outbound_line_channel", lambda pref: _Channel())
    monkeypatch.setattr(tar_push, "push_line_messages", fake_push)

    result = push_yesterday(today=date(2026, 11, 28))
    assert result.startswith("pushed 2026-11-27 to 1 user(s)")
    assert seen_outbound == ["new"]
    assert os.environ.get("LINE_OUTBOUND_CHANNEL") is None
    assert sent == [("Upeung", "TAR msg")]
    assert already_sent(date(2026, 11, 28)) is True


def test_push_yesterday_soft_fails_on_quota_429(monkeypatch, tmp_path):
    monkeypatch.setenv("TAR_TRANSFER_PUSH_STATE", str(tmp_path / "sent"))
    monkeypatch.setattr(tar_push, "get_engine", lambda: _Engine([]))
    monkeypatch.setattr(tar_push, "push_recipient_ids", lambda engine: ["Upeung"])
    monkeypatch.setattr(
        tar_push,
        "load_tar_transfer",
        lambda engine, day: {
            "date": day.isoformat(),
            "ready": True,
            "hq_net": 1,
            "syp_net": 2,
        },
    )
    _patch_store(monkeypatch, pending=[], day_rows=[])
    monkeypatch.setattr(
        "src.tar_transfer.tracking.format_tar_transfer_message",
        lambda summary: "TAR msg",
    )

    class _Resp:
        status_code = 429

    def boom(uid, messages):
        raise requests.HTTPError("429", response=_Resp())

    monkeypatch.setattr(tar_push, "push_line_messages", boom)
    result = push_yesterday(today=date(2026, 11, 28))
    assert "quota 429" in result
    assert "will retry" in result
    assert already_sent(date(2026, 11, 28)) is False


def test_default_followup_name_is_nong(monkeypatch):
    monkeypatch.delenv("TAR_TRANSFER_FOLLOWUP_NAMES", raising=False)
    assert followup_names() == ["น้อง"]


def test_overdue_amounts_stay_separate_from_new_day():
    pending = [
        _pending_row(date(2026, 10, 29), "hq", "100.00"),
        _pending_row(date(2026, 10, 30), "syp", "42.00"),
    ]
    text = daily_notice_text(
        {
            "date": "2026-10-30",
            "ready": True,
            "hq_net": Decimal("10"),
            "syp_net": Decimal("42"),
        },
        pending,
        date(2026, 10, 30),
    )
    assert text.startswith("ยอดค้างโอน")
    assert "วันที่ 2026-10-29" in text
    assert "TAR-CNTAR: 100.00" in text
    assert "โอน TAR วันที่ 2026-10-30" in text
    assert "วันที่ 2026-10-30" not in text.split("โอน TAR วันที่")[0]


def test_reminder_lists_only_pending_items():
    text = reminder_text(
        [
            _pending_row(date(2026, 10, 30), "syp", "42.00"),
        ]
    )
    assert "ยังไม่ได้ยืนยันโอน TAR" in text
    assert "SYP 3TAR-3CNTAR: 42.00" in text
    assert "HQ" not in text


def test_push_includes_confirm_buttons(monkeypatch, tmp_path):
    monkeypatch.setenv("TAR_TRANSFER_PUSH_STATE", str(tmp_path / "sent"))
    monkeypatch.setattr(tar_push, "get_engine", lambda: _Engine([]))
    monkeypatch.setattr(tar_push, "push_recipient_ids", lambda engine: ["Upeung"])
    monkeypatch.setattr(
        tar_push,
        "load_tar_transfer",
        lambda engine, day: {
            "date": day.isoformat(),
            "ready": True,
            "hq_net": 1,
            "syp_net": 2,
        },
    )
    pending = [
        _pending_row(date(2026, 11, 27), "hq", 1),
        _pending_row(date(2026, 11, 27), "syp", 2),
    ]
    _patch_store(monkeypatch, pending=pending, day_rows=pending)
    sent = []
    monkeypatch.setattr(
        tar_push,
        "push_line_messages",
        lambda uid, messages: sent.append(messages),
    )
    monkeypatch.setattr(
        tar_push,
        "outbound_line_channel",
        lambda pref: type("C", (), {"name": "secondary"})(),
    )
    push_yesterday(today=date(2026, 11, 28))
    labels = [
        button["action"]["label"]
        for button in sent[0][1]["contents"]["footer"]["contents"]
    ]
    assert labels == ["ยืนยันโอน HQ แล้ว", "ยืนยันโอน SYP แล้ว"]


def test_remind_and_followup_hours(monkeypatch, tmp_path):
    monkeypatch.setenv("TAR_TRANSFER_PUSH_STATE", str(tmp_path / "sent"))
    mark_sent(date(2026, 11, 28), tmp_path / "sent")
    monkeypatch.setattr(tar_push, "get_engine", lambda: _Engine([]))
    monkeypatch.setattr(tar_push, "push_recipient_ids", lambda engine: ["Upeung"])
    monkeypatch.setattr(tar_push, "followup_recipient_ids", lambda engine: ["Unong"])
    monkeypatch.setattr(
        tar_push,
        "load_tar_transfer",
        lambda engine, day: {
            "date": day.isoformat(),
            "ready": True,
            "hq_net": 1,
            "syp_net": 2,
        },
    )
    pending = [_pending_row(date(2026, 11, 27), "hq", 1)]
    _patch_store(monkeypatch, pending=pending, day_rows=pending)
    sent = []
    monkeypatch.setattr(
        tar_push,
        "push_line_messages",
        lambda uid, messages: sent.append((uid, messages[0]["text"])),
    )

    from datetime import datetime
    from zoneinfo import ZoneInfo

    noon = datetime(2026, 11, 28, 12, 0, tzinfo=ZoneInfo("Asia/Bangkok"))
    result = run_tick(today=date(2026, 11, 28), now=noon)
    assert "reminded" in result
    assert sent[0][0] == "Upeung"
    assert "HQ TAR-CNTAR" in sent[0][1]
    assert "SYP" not in sent[0][1]

    sent.clear()
    afternoon = datetime(2026, 11, 28, 15, 0, tzinfo=ZoneInfo("Asia/Bangkok"))
    result = run_tick(today=date(2026, 11, 28), now=afternoon)
    assert "followup" in result
    assert ("Unong", sent[-1][1]) == sent[-1]
    assert "ช่วยติดตามการโอน TAR" in sent[-1][1]


def test_confirm_records_who_and_when(monkeypatch):
    monkeypatch.setattr(
        "src.handlers.tar_transfer.load_tar_transfer",
        lambda engine, day: {
            "date": day.isoformat(),
            "ready": True,
            "hq_net": Decimal("10"),
            "syp_net": Decimal("20"),
        },
    )
    saved = {}

    def fake_confirm(engine, bill_date, branch, *, line_user_id, display_name, confirmed_at):
        saved.update(
            {
                "bill_date": bill_date,
                "branch": branch,
                "line_user_id": line_user_id,
                "display_name": display_name,
                "confirmed_at": confirmed_at,
            }
        )
        return _pending_row(
            bill_date,
            branch,
            10,
            confirmed_at=confirmed_at,
            confirmed_by_line_user_id=line_user_id,
            confirmed_by_name=display_name,
        )

    monkeypatch.setattr("src.handlers.tar_transfer.store.ensure_day", lambda *a, **k: None)
    monkeypatch.setattr("src.handlers.tar_transfer.store.get_item", lambda *a, **k: None)
    monkeypatch.setattr("src.handlers.tar_transfer.store.confirm_item", fake_confirm)
    monkeypatch.setattr("src.handlers.tar_transfer.store.list_pending", lambda engine: [])
    monkeypatch.setattr(
        "src.handlers.tar_transfer.bangkok_now",
        lambda now=None: __import__("datetime").datetime(
            2026, 10, 31, 11, 5, tzinfo=__import__("zoneinfo").ZoneInfo("Asia/Bangkok")
        ),
    )

    assert is_tar_confirm_postback("tar_confirm:hq:2026-10-30")
    result = handle_tar_confirm_postback(
        _Engine(_row()),
        "tar_confirm:hq:2026-10-30",
        line_user_id="Upeung",
        access={"access_group": "admin", "display_name": "peung", "line_user_id": "Upeung"},
    )
    assert saved["branch"] == "hq"
    assert saved["display_name"] == "peung"
    assert saved["confirmed_at"].hour == 11
    assert "ผู้ยืนยัน: peung" in result["text"]
    assert "เวลา: 2026-10-31 11:05" in result["text"]
    assert "บันทึกยืนยันโอน HQ วันที่ 2026-10-30" in result["text"]
