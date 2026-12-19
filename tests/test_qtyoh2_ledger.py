"""Unit tests for QTYOH2 ledger sync (no live PARTS9)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from src.db.qtyoh2_ledger import (
    Qtyoh2SyncResult,
    _READ_SQL,
    qtyoh2_sync_on_read_enabled,
    sync_qtyoh2_from_ledger,
    sync_qtyoh2_from_ledger_many,
)


def test_read_sql_excludes_jourmode_zero_on_purchases_and_sales():
    sql = _READ_SQL.text.upper()
    assert sql.count("<> N'0'") == 2


def test_flag_defaults_on(monkeypatch):
    monkeypatch.delenv("QTYOH2_SYNC_ON_READ", raising=False)
    assert qtyoh2_sync_on_read_enabled() is True


def test_flag_off(monkeypatch):
    monkeypatch.setenv("QTYOH2_SYNC_ON_READ", "0")
    assert qtyoh2_sync_on_read_enabled() is False
    result = sync_qtyoh2_from_ledger("12051563", engine=MagicMock())
    assert result.skipped and result.reason == "flag_off"


def test_sync_updates_when_ledger_differs(monkeypatch):
    monkeypatch.setenv("QTYOH2_SYNC_ON_READ", "1")

    read_row = {
        "icmas_id": 42,
        "beg": 183.0,
        "old_qtyoh2": 200.0,
        "pi_units": 22277.0,
        "si_units": 22245.0,  # → new 215
    }

    conn = MagicMock()
    conn.execute.side_effect = [
        MagicMock(mappings=lambda: MagicMock(first=lambda: read_row)),
        SimpleNamespace(rowcount=1),
    ]
    engine = MagicMock()
    engine.begin.return_value.__enter__.return_value = conn
    engine.begin.return_value.__exit__.return_value = None

    result = sync_qtyoh2_from_ledger("12051563", engine=engine)
    assert result == Qtyoh2SyncResult(
        bcode="12051563",
        old_qtyoh2=200.0,
        new_qtyoh2=215.0,
        updated=True,
        skipped=False,
        reason="updated",
    )
    assert conn.execute.call_count == 2


def test_sync_unchanged_skips_update(monkeypatch):
    monkeypatch.setenv("QTYOH2_SYNC_ON_READ", "1")
    read_row = {
        "icmas_id": 1,
        "beg": 10.0,
        "old_qtyoh2": 15.0,
        "pi_units": 20.0,
        "si_units": 15.0,
    }
    conn = MagicMock()
    conn.execute.return_value.mappings.return_value.first.return_value = read_row
    engine = MagicMock()
    engine.begin.return_value.__enter__.return_value = conn
    engine.begin.return_value.__exit__.return_value = None

    result = sync_qtyoh2_from_ledger("x", engine=engine)
    assert result.updated is False
    assert result.new_qtyoh2 == 15.0
    assert conn.execute.call_count == 1


def _mapped(rows):
    result = MagicMock()
    result.mappings.return_value.all.return_value = rows
    return result


def test_batch_dedupes(monkeypatch):
    monkeypatch.setenv("QTYOH2_SYNC_ON_READ", "1")
    conn = MagicMock()
    conn.execute.side_effect = [
        _mapped(
            [
                {"icmas_id": 1, "bcode": "a", "beg": 0.0, "old_qtyoh2": 0.0},
                {"icmas_id": 2, "bcode": "b", "beg": 1.0, "old_qtyoh2": 1.0},
            ]
        ),
        _mapped([]),
        _mapped([]),
    ]
    engine = MagicMock()
    engine.begin.return_value.__enter__.return_value = conn
    engine.begin.return_value.__exit__.return_value = None

    results = sync_qtyoh2_from_ledger_many(["a", "a", "b"], engine=engine)
    assert [r.bcode for r in results] == ["a", "b"]
    assert [r.updated for r in results] == [False, False]
    assert conn.execute.call_count == 3


def test_batch_updates_only_the_row_whose_ledger_differs(monkeypatch):
    monkeypatch.setenv("QTYOH2_SYNC_ON_READ", "1")
    conn = MagicMock()
    # Diffs re-verify via _sync_one (correlated ledger read) before write.
    conn.execute.side_effect = [
        _mapped(
            [
                {"icmas_id": 1, "bcode": "a", "beg": 10.0, "old_qtyoh2": 15.0},
                {"icmas_id": 9, "bcode": "a", "beg": 0.0, "old_qtyoh2": 0.0},
                {"icmas_id": 2, "bcode": "b", "beg": 0.0, "old_qtyoh2": 1.0},
            ]
        ),
        _mapped([{"bcode": "a", "units": 20.0}, {"bcode": "b", "units": 4.0}]),
        _mapped([{"bcode": "a", "units": 15.0}, {"bcode": "b", "units": 1.0}]),
        MagicMock(
            mappings=lambda: MagicMock(
                first=lambda: {
                    "icmas_id": 2,
                    "beg": 0.0,
                    "old_qtyoh2": 1.0,
                    "pi_units": 4.0,
                    "si_units": 1.0,
                }
            )
        ),
        SimpleNamespace(rowcount=1),
    ]
    engine = MagicMock()
    engine.begin.return_value.__enter__.return_value = conn
    engine.begin.return_value.__exit__.return_value = None

    results = sync_qtyoh2_from_ledger_many(["a", "b"], engine=engine)
    assert [(r.bcode, r.new_qtyoh2, r.updated) for r in results] == [
        ("a", 15.0, False),
        ("b", 3.0, True),
    ]
    update = conn.execute.call_args_list[-1]
    assert update.args[1] == {"icmas_id": 2, "new_qtyoh2": 3.0, "old_qtyoh2": 1.0}


def test_batch_chunk_failure_retries_in_fresh_transactions(monkeypatch):
    monkeypatch.setenv("QTYOH2_SYNC_ON_READ", "1")
    import src.db.qtyoh2_ledger as ledger

    calls: list[str] = []

    def boom(_conn, _chunk):
        raise RuntimeError("Transaction (Process ID 1) was deadlocked on lock resources")

    def solo(code, *, engine):
        calls.append(code)
        return Qtyoh2SyncResult(
            bcode=code,
            old_qtyoh2=None,
            new_qtyoh2=None,
            updated=False,
            skipped=True,
            reason="error:deadlock",
        )

    monkeypatch.setattr(ledger, "_sync_chunk", boom)
    monkeypatch.setattr(ledger, "sync_qtyoh2_from_ledger", solo)
    engine = MagicMock()
    engine.begin.return_value.__enter__.return_value = MagicMock()
    engine.begin.return_value.__exit__.return_value = None

    results = sync_qtyoh2_from_ledger_many(["x", "y"], engine=engine)
    assert calls == ["x", "y"]
    assert all(r.skipped and "deadlock" in r.reason for r in results)


def test_write_skips_when_qtyoh2_moved_concurrently(monkeypatch):
    monkeypatch.setenv("QTYOH2_SYNC_ON_READ", "1")
    read_row = {
        "icmas_id": 7,
        "beg": 0.0,
        "old_qtyoh2": 10.0,
        "pi_units": 5.0,
        "si_units": 3.0,  # would write 2
    }
    conn = MagicMock()
    conn.execute.side_effect = [
        MagicMock(mappings=lambda: MagicMock(first=lambda: read_row)),
        SimpleNamespace(rowcount=0),  # CAS miss — receive already moved stock
    ]
    engine = MagicMock()
    engine.begin.return_value.__enter__.return_value = conn
    engine.begin.return_value.__exit__.return_value = None

    result = sync_qtyoh2_from_ledger("30051110", engine=engine)
    assert result.updated is False
    assert result.skipped is True
    assert result.reason == "concurrent_change"
