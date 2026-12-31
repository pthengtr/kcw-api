"""Soft-unlock confirmed bills + admin/exec gate + legacy adopt helpers."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from src.hq_receive import access, db, db_v2, service
from src.hq_receive.guards import HqReceiveError
from src.hq_receive.legacy_adopt import adopt_legacy_pimas


@pytest.fixture
def memory(monkeypatch):
    monkeypatch.setattr(db, "_use_memory", lambda: True)
    monkeypatch.setattr(db_v2, "_use_memory", lambda: True)
    cfg = SimpleNamespace(
        write_enabled=False,
        hq_receive_require_supabase=False,
        hq_receive_period_lock_through="",
    )
    monkeypatch.setattr(service, "get_hq_receive_settings", lambda: cfg)
    monkeypatch.setattr(db_v2, "get_hq_receive_settings", lambda: cfg)
    db._MEMORY.clear()
    db._MEMORY_CLAIMS.clear()
    db._MEMORY_CREDIT_NOTES.clear()
    db_v2._MEMORY.clear()
    db_v2._MEMORY_AMENDMENTS.clear()
    yield db
    db._MEMORY.clear()
    db._MEMORY_CLAIMS.clear()
    db._MEMORY_CREDIT_NOTES.clear()
    db_v2._MEMORY.clear()
    db_v2._MEMORY_AMENDMENTS.clear()


def _payload(**over: Any) -> dict[str, Any]:
    base = {
        "vendor_acctno": "V1",
        "vendor_name": "Vendor One",
        "vendor_billno": "INV-1",
        "vendor_bill_date": "2026-12-01",
        "receive_date": "2026-12-01",
        "vat_mode": "inclusive",
        "doc_type": "tax_invoice",
        "bill_net": 107.0,
        "lines": [
            {
                "bcode": "A1",
                "descr": "alpha",
                "ui": "ชิ้น",
                "bill_qty": 1,
                "received_qty": 1,
                "entry_mode": "price",
                "bill_price": 107,
            },
        ],
    }
    base.update(over)
    return base


def _confirmed(memory) -> dict[str, Any]:
    rid = service.create_draft(_payload(), actor="tester")["receipt_id"]
    memory.mark_confirmed(
        rid, kcw_billno="BN691200099", pimas_billno="BN691200099", actor="tester", dry_run=False
    )
    return memory.get_receipt(rid)


def test_access_admin_exec_only(monkeypatch):
    groups = {"Uadmin": "admin", "Uexec": " EXEC ", "Ustaff": "staff"}

    def fake_access(engine, uid):
        return {"access_group": groups.get(uid, "")}

    monkeypatch.setattr("src.access.helper.get_line_access", fake_access)
    monkeypatch.setattr("src.db.engine.get_engine", lambda: object())
    assert access.can_unlock_receipt("Uadmin") is True
    assert access.can_unlock_receipt("Uexec") is True
    assert access.can_unlock_receipt("Ustaff") is False
    assert access.can_unlock_receipt("tailscale") is True
    assert access.can_unlock_receipt("lan") is False
    assert access.can_adopt_legacy_bill("Uadmin") is True
    assert access.can_adopt_legacy_bill("tailscale") is True
    assert access.can_adopt_legacy_bill("lan") is False
    assert access.can_adopt_legacy_bill("Ustaff") is False
    assert access.can_cancel_credit_note("Uadmin") is True
    assert access.can_cancel_credit_note("Ustaff") is False


def test_unlock_lock_roundtrip(memory):
    old = _confirmed(memory)
    rid = old["receipt_id"]
    out = service.unlock_receipt(rid, actor="boss", reason="คีย์ผิด")
    assert out["unlocked"] is True
    row = memory.get_receipt(rid)
    assert row["status"] == "editing"
    assert row["unlocked_by"] == "boss"
    assert row["unlock_reason"] == "คีย์ผิด"
    assert row["pimas_billno"] == "BN691200099"
    assert row["confirmed_at"]
    locked = service.lock_receipt(rid, actor="boss")
    assert locked["locked"] is True
    assert memory.get_receipt(rid)["status"] == "confirmed"


def test_unlock_idempotent_when_already_editing(memory):
    """Re-click unlock while editing must not fail — resume key-in instead."""
    old = _confirmed(memory)
    rid = old["receipt_id"]
    service.unlock_receipt(rid, actor="boss", reason="ครั้งแรก")
    again = service.unlock_receipt(rid, actor="boss", reason="ครั้งสอง")
    assert again["unlocked"] is True
    row = memory.get_receipt(rid)
    assert row["status"] == "editing"
    assert row["unlock_reason"] == "ครั้งสอง"


def test_unlock_maps_status_check_violation(monkeypatch):
    """Missing 'editing' in hq_receive_receipts_status_check → migration_missing."""
    rid = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    monkeypatch.setattr(db_v2, "_use_memory", lambda: False)
    monkeypatch.setattr(db, "_use_memory", lambda: False)
    monkeypatch.setattr(db_v2, "_require_supabase_active", lambda **_k: None)

    class FakeAPIError(Exception):
        code = "23514"
        message = 'new row for relation "receipts" violates check constraint "hq_receive_receipts_status_check"'
        details = "Failing row contains (… editing …)"

    class FakeQuery:
        def __init__(self, mode: str):
            self.mode = mode

        def select(self, *_a, **_k):
            self.mode = "select"
            return self

        def update(self, *_a, **_k):
            self.mode = "update"
            return self

        def eq(self, *_a, **_k):
            return self

        def limit(self, *_a, **_k):
            return self

        def execute(self):
            if self.mode == "update":
                raise FakeAPIError()
            return SimpleNamespace(
                data=[
                    {
                        "receipt_id": rid,
                        "status": "confirmed",
                        "pimas_billno": "BN691200099",
                    }
                ]
            )

    monkeypatch.setattr(db_v2, "get_hq_receive_supabase_client", lambda: object())
    monkeypatch.setattr(db_v2, "_table", lambda *_a, **_k: FakeQuery("select"))
    with pytest.raises(HqReceiveError) as e:
        db_v2.unlock_receipt(rid, actor="boss", reason="x")
    assert e.value.code == "migration_missing"


def test_confirm_refuses_editing(memory):
    old = _confirmed(memory)
    rid = old["receipt_id"]
    service.unlock_receipt(rid, actor="boss", reason="x")
    with pytest.raises(HqReceiveError) as e:
        service.confirm_receipt(rid, actor="t")
    assert e.value.code == "use_amend"


def test_cancel_refuses_editing(memory):
    old = _confirmed(memory)
    rid = old["receipt_id"]
    service.unlock_receipt(rid, actor="boss", reason="x")
    with pytest.raises(HqReceiveError) as e:
        service.cancel_receipt(rid, actor="t")
    assert e.value.code == "not_cancelable"


def test_history_detail_flags(memory):
    old = _confirmed(memory)
    detail = service.history_detail_payload(old["receipt_id"])
    assert detail["can_unlock"] is True
    assert detail["can_amend"] is False
    assert detail["can_resume_edit"] is False
    service.unlock_receipt(old["receipt_id"], actor="boss", reason="x")
    detail = service.history_detail_payload(old["receipt_id"])
    assert detail["can_unlock"] is False
    assert detail["can_resume_edit"] is True
    assert detail["can_lock"] is True
    assert detail["unlock_reason"] == "x"


def test_save_draft_while_editing(memory):
    old = _confirmed(memory)
    rid = old["receipt_id"]
    service.unlock_receipt(rid, actor="boss", reason="x")
    saved = service.save_draft(
        rid,
        {
            "vendor_acctno": "V1",
            "vendor_billno": "INV-1",
            "vendor_bill_date": "2026-12-01",
            "receive_date": "2026-12-01",
            "vat_mode": "inclusive",
            "doc_type": "tax_invoice",
            "bill_net": 214.0,
            "lines": [
                {
                    "bcode": "A1",
                    "descr": "alpha",
                    "ui": "ชิ้น",
                    "bill_qty": 2,
                    "received_qty": 2,
                    "entry_mode": "price",
                    "bill_price": 107,
                },
            ],
        },
        actor="staff",
    )
    assert saved["status"] == "editing"
    assert float(saved["net"]) == pytest.approx(214.0)


def test_search_legacy_skips_overlaid_newest_window(monkeypatch):
    """Newest PARTS9 rows are often already in overlay — exclude them in SQL pages."""
    import re

    from src.hq_receive import legacy_adopt

    overlaid = {f"NEW{i}" for i in range(40)}
    rows = [
        {
            "BILLNO": f"NEW{i}",
            "ACCTNO": "V1",
            "ACCTNAME": "A",
            "NOTENO": "",
            "BOOKNO": "1",
            "JOURMODE": "2",
            "CASHED": "N",
            "PAID": "N",
            "BILLDATE": "2026-12-10",
            "BEFORETAX": 1,
            "TAX": 0,
            "AFTERTAX": 1,
            "DISCOUNT": 0,
            "PO": "",
            "RE": "",
            "SALE": "",
        }
        for i in range(40)
    ] + [
        {
            # Legacy BN* shape: invoice in NOTENO, BILLNO is internal.
            "BILLNO": "BN691200001",
            "ACCTNO": "7VP",
            "ACCTNAME": "Old",
            "NOTENO": "INV-9",
            "BOOKNO": "1",
            "JOURMODE": "2",
            "CASHED": "N",
            "PAID": "N",
            "BILLDATE": "2026-12-01",
            "BEFORETAX": 10,
            "TAX": 0,
            "AFTERTAX": 10,
            "DISCOUNT": 0,
            "PO": "",
            "RE": "",
            "SALE": "",
        }
    ]

    class _Cursor:
        fast_executemany = False

        def executemany(self, *a, **k):
            return None

        def close(self):
            return None

    class _Conn:
        # Mimic SQLAlchemy Connection.connection.driver_connection for temp-table inserts.
        connection = SimpleNamespace(driver_connection=SimpleNamespace(cursor=lambda: _Cursor()))

        def execute(self, statement, params=None):
            sql_s = str(statement)
            if "CREATE TABLE" in sql_s.upper() or "DROP TABLE" in sql_s.upper():
                return SimpleNamespace(rowcount=0)
            visible = [
                r
                for r in rows
                if ("V1", str(r["BILLNO"]).upper())
                not in {("V1", bn) for bn in overlaid}
            ]
            if "COUNT(*)" in sql_s.replace(" ", "").upper() or "COUNT(*)" in sql_s.upper():
                return SimpleNamespace(scalar=lambda: len(visible))
            off = int((params or {}).get("off") or 0)
            lim = int((params or {}).get("lim") or 5)
            m = re.search(r"OFFSET\s+:off\s+ROWS\s+FETCH\s+NEXT\s+:lim\s+ROWS", sql_s, re.I)
            page_rows = visible[off : off + lim] if m or "OFFSET" in sql_s.upper() else visible
            return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: page_rows))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(
        legacy_adopt,
        "_overlay_adopted_vendor_keys",
        lambda **k: {("V1", bn) for bn in overlaid},
    )
    monkeypatch.setattr(
        legacy_adopt,
        "writer_engine_for_branch",
        lambda branch: SimpleNamespace(connect=lambda: _Conn(), begin=lambda: _Conn()),
    )
    found = legacy_adopt.search_legacy_pimas(limit=5)
    assert found["total"] == 1
    assert [b["pimas_billno"] for b in found["bills"]] == ["BN691200001"]
    assert found["bills"][0]["vendor_billno"] == "INV-9"


def test_search_keeps_siblings_sharing_pay_note_noteno(monkeypatch):
    """Shared ใบวางบิล NOTENO must not hide other invoices after one is adopted."""
    from src.hq_receive import legacy_adopt

    # First bill already in overlay (vendor invoice = BILLNO). Shared pay-note
    # stamp must not exclude siblings for 7KTC / 7CMT / CRRK / 7STATE-style rows.
    overlaid = {"KTC-001", "PN-7STATE-01"}
    shared = "PN-7STATE-01"
    rows = [
        {
            "BILLNO": "KTC-001",
            "ACCTNO": "7KTC",
            "ACCTNAME": "KTC",
            "NOTENO": shared,
            "BOOKNO": "1",
            "JOURMODE": "1",
            "CASHED": "N",
            "PAID": "N",
            "BILLTYPE": "1",
            "BILLDATE": "2026-12-10",
            "BEFORETAX": 100,
            "TAX": 7,
            "AFTERTAX": 107,
            "DISCOUNT": 0,
            "PO": "",
            "RE": "",
            "SALE": "",
        },
        {
            "BILLNO": "KTC-002",
            "ACCTNO": "7KTC",
            "ACCTNAME": "KTC",
            "NOTENO": shared,
            "BOOKNO": "1",
            "JOURMODE": "1",
            "CASHED": "N",
            "PAID": "N",
            "BILLTYPE": "1",
            "BILLDATE": "2026-12-09",
            "BEFORETAX": 200,
            "TAX": 14,
            "AFTERTAX": 214,
            "DISCOUNT": 0,
            "PO": "",
            "RE": "",
            "SALE": "",
        },
        {
            "BILLNO": "CMT-010",
            "ACCTNO": "7CMT",
            "ACCTNAME": "CMT",
            "NOTENO": shared,
            "BOOKNO": "1",
            "JOURMODE": "1",
            "CASHED": "N",
            "PAID": "N",
            "BILLTYPE": "1",
            "BILLDATE": "2026-12-08",
            "BEFORETAX": 50,
            "TAX": 3.5,
            "AFTERTAX": 53.5,
            "DISCOUNT": 0,
            "PO": "",
            "RE": "",
            "SALE": "",
        },
        {
            "BILLNO": "CRRK-7",
            "ACCTNO": "CRRK",
            "ACCTNAME": "CRRK",
            "NOTENO": shared,
            "BOOKNO": "1",
            "JOURMODE": "2",
            "CASHED": "N",
            "PAID": "N",
            "BILLTYPE": "1",
            "BILLDATE": "2026-12-07",
            "BEFORETAX": 80,
            "TAX": 0,
            "AFTERTAX": 80,
            "DISCOUNT": 0,
            "PO": "",
            "RE": "",
            "SALE": "",
        },
        {
            "BILLNO": "STATE-3",
            "ACCTNO": "7STATE",
            "ACCTNAME": "STATE",
            "NOTENO": shared,
            "BOOKNO": "1",
            "JOURMODE": "1",
            "CASHED": "N",
            "PAID": "N",
            "BILLTYPE": "1",
            "BILLDATE": "2026-12-06",
            "BEFORETAX": 90,
            "TAX": 6.3,
            "AFTERTAX": 96.3,
            "DISCOUNT": 0,
            "PO": "",
            "RE": "",
            "SALE": "",
        },
    ]

    class _Cursor:
        fast_executemany = False

        def executemany(self, *a, **k):
            return None

        def close(self):
            return None

    class _Conn:
        connection = SimpleNamespace(driver_connection=SimpleNamespace(cursor=lambda: _Cursor()))

        def execute(self, statement, params=None):
            sql_s = str(statement)
            if "CREATE TABLE" in sql_s.upper() or "DROP TABLE" in sql_s.upper():
                return SimpleNamespace(rowcount=0)
            # Mirror SQL: hide when this creditor's BILLNO is already imported.
            # Shared pay-note NOTENO must not hide a sibling invoice.
            visible = []
            for r in rows:
                bn = str(r["BILLNO"]).upper()
                acct = str(r.get("ACCTNO") or "").strip().upper()
                note = str(r.get("NOTENO") or "").strip().upper()
                if (acct, bn) in overlaid or bn in overlaid:
                    continue
                if bn.startswith("BN") and note and ((acct, note) in overlaid or note in overlaid):
                    continue
                visible.append(r)
            if "NOT EXISTS" in sql_s.upper():
                assert "LIKE 'BN%'" in sql_s
                assert "ov_acctno" in sql_s
            if "COUNT(*)" in sql_s.replace(" ", "").upper() or "COUNT(*)" in sql_s.upper():
                return SimpleNamespace(scalar=lambda: len(visible))
            off = int((params or {}).get("off") or 0)
            lim = int((params or {}).get("lim") or 30)
            page_rows = visible[off : off + lim]
            return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: page_rows))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(
        legacy_adopt,
        "_overlay_adopted_vendor_keys",
        lambda **k: {
            (acct, bn)
            for bn in overlaid
            for acct in ("7KTC", "7CMT", "CRRK", "7STATE")
        },
    )
    monkeypatch.setattr(
        legacy_adopt,
        "writer_engine_for_branch",
        lambda branch: SimpleNamespace(connect=lambda: _Conn(), begin=lambda: _Conn()),
    )
    found = legacy_adopt.search_legacy_pimas(page_size=30)
    billnos = [b["pimas_billno"] for b in found["bills"]]
    assert "KTC-001" not in billnos  # already adopted
    assert billnos == ["KTC-002", "CMT-010", "CRRK-7", "STATE-3"]
    assert found["total"] == 4
    by_bn = {b["pimas_billno"]: b for b in found["bills"]}
    assert by_bn["KTC-002"]["vendor_billno"] == "KTC-002"
    assert by_bn["CMT-010"]["vendor_billno"] == "CMT-010"
    assert by_bn["CRRK-7"]["vendor_billno"] == "CRRK-7"
    assert by_bn["STATE-3"]["vendor_billno"] == "STATE-3"


def test_adopt_maps_pimas_pidet(memory, monkeypatch):
    header = {
        "BILLNO": "V69120999",
        "ACCTNO": "7VP",
        "ACCTNAME": "Vendor",
        "NOTENO": "INV-LEGACY-1",
        "BOOKNO": "1",
        "JOURMODE": "2",
        "CASHED": "N",
        "CANCELED": "N",
        "BILLTYPE": "1",
        "BILLDATE": "2026-12-01",
        "BEFORETAX": 100.0,
        "TAX": 0.0,
        "AFTERTAX": 100.0,
        "DISCOUNT": 0.0,
        "VAT": 0.0,
        "PO": "HP6912-1",
        "RE": "เมย์",
        "SALE": "เมย์",
    }
    lines = [
        {
            "LINE": 10,
            "BCODE": "15011657",
            "DETAIL": "item",
            "QTY": 2.0,
            "UI": "ชิ้น",
            "MTP": 1.0,
            "PRICE": 50.0,
            "AMOUNT": 100.0,
            "CANCELED": "N",
        }
    ]

    stamped: list[dict] = []

    class _Conn:
        def execute(self, *a, **k):
            sql = str(a[0]) if a else ""
            params = a[1] if len(a) > 1 and isinstance(a[1], dict) else {}
            if "UPDATE dbo.PIMAS" in sql and "REMARKS" in sql:
                stamped.append(params)
                return SimpleNamespace(rowcount=1)
            if "FROM dbo.PIMAS" in sql:
                return SimpleNamespace(
                    mappings=lambda: SimpleNamespace(
                        first=lambda: header, all=lambda: [header]
                    )
                )
            if "FROM dbo.PIDET" in sql:
                return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: lines))
            raise AssertionError(sql)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class _Engine:
        def connect(self):
            return _Conn()

        def begin(self):
            return _Conn()

    monkeypatch.setattr(
        "src.hq_receive.legacy_adopt.writer_engine_for_branch",
        lambda branch: _Engine(),
    )
    monkeypatch.setattr("src.hq_receive.legacy_adopt._overlay_pimas_keys", lambda: set())
    monkeypatch.setattr(
        "src.hq_receive.legacy_adopt._find_overlay_by_pimas",
        lambda bn, acctno="": None,
    )
    monkeypatch.setattr("src.hq_receive.legacy_adopt._find_overlay_by_kcw", lambda bn: None)
    monkeypatch.setattr(db_v2, "max_kcw_bn_seq", lambda prefix: 0)

    out = adopt_legacy_pimas("V69120999", actor="admin")
    receipt = out["receipt"]
    assert receipt["status"] == "confirmed"
    assert receipt["pimas_billno"] == "V69120999"
    # New-shape: BILLNO is the invoice; pay-note NOTENO must not become vendor_billno.
    assert receipt["vendor_billno"] == "V69120999"
    assert str(receipt["kcw_billno"]).startswith("KBN")
    assert receipt["vendor_acctno"] == "7VP"
    assert receipt["vat_mode"] == "non_vat"
    assert len(receipt["lines"]) == 1
    assert receipt["lines"][0]["bcode"] == "15011657"
    assert stamped and stamped[0]["bn"] == "V69120999"
    assert str(stamped[0]["remarks"]).startswith(str(receipt["kcw_billno"]))
    assert out.get("reused_kcw_from_remarks") is False


def test_adopt_siblings_sharing_pay_note_noteno(memory, monkeypatch):
    """Two PARTS9 bills with the same ใบวางบิล NOTENO adopt as distinct vendor bills."""
    shared = "PN-7KTC-99"
    headers = {
        "KTC-A1": {
            "BILLNO": "KTC-A1",
            "ACCTNO": "7KTC",
            "ACCTNAME": "KTC",
            "NOTENO": shared,
            "BOOKNO": "1",
            "JOURMODE": "2",
            "CASHED": "N",
            "CANCELED": "N",
            "BILLTYPE": "1",
            "BILLDATE": "2026-12-01",
            "BEFORETAX": 100.0,
            "TAX": 0.0,
            "AFTERTAX": 100.0,
            "DISCOUNT": 0.0,
            "VAT": 0.0,
            "PO": "",
            "RE": "a",
            "SALE": "a",
            "REMARKS": "",
        },
        "KTC-A2": {
            "BILLNO": "KTC-A2",
            "ACCTNO": "7KTC",
            "ACCTNAME": "KTC",
            "NOTENO": shared,
            "BOOKNO": "1",
            "JOURMODE": "2",
            "CASHED": "N",
            "CANCELED": "N",
            "BILLTYPE": "1",
            "BILLDATE": "2026-12-02",
            "BEFORETAX": 50.0,
            "TAX": 0.0,
            "AFTERTAX": 50.0,
            "DISCOUNT": 0.0,
            "VAT": 0.0,
            "PO": "",
            "RE": "a",
            "SALE": "a",
            "REMARKS": "",
        },
    }
    lines = [
        {
            "LINE": 10,
            "BCODE": "15011657",
            "DETAIL": "item",
            "QTY": 1.0,
            "UI": "ชิ้น",
            "MTP": 1.0,
            "PRICE": 100.0,
            "AMOUNT": 100.0,
            "CANCELED": "N",
        }
    ]
    current: dict[str, Any] = {"bn": ""}

    class _Conn:
        def execute(self, *a, **k):
            sql = str(a[0]) if a else ""
            params = a[1] if len(a) > 1 and isinstance(a[1], dict) else {}
            if "UPDATE dbo.PIMAS" in sql and "REMARKS" in sql:
                return SimpleNamespace(rowcount=1)
            if "FROM dbo.PIMAS" in sql:
                bn = str(params.get("bn") or current["bn"])
                return SimpleNamespace(
                    mappings=lambda: SimpleNamespace(
                        first=lambda: headers[bn], all=lambda: [headers[bn]]
                    )
                )
            if "FROM dbo.PIDET" in sql:
                return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: lines))
            raise AssertionError(sql)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class _Engine:
        def connect(self):
            return _Conn()

        def begin(self):
            return _Conn()

    monkeypatch.setattr(
        "src.hq_receive.legacy_adopt.writer_engine_for_branch",
        lambda branch: _Engine(),
    )
    monkeypatch.setattr("src.hq_receive.legacy_adopt._overlay_pimas_keys", lambda: set())
    monkeypatch.setattr("src.hq_receive.legacy_adopt._find_overlay_by_kcw", lambda bn: None)

    def _max_seq(prefix: str) -> int:
        n = 0
        for r in db._MEMORY.values():
            kcw = str(r.get("kcw_billno") or "")
            if kcw.startswith(prefix):
                try:
                    n = max(n, int(kcw[len(prefix) :]))
                except ValueError:
                    pass
        return n

    monkeypatch.setattr(db_v2, "max_kcw_bn_seq", _max_seq)

    current["bn"] = "KTC-A1"
    first = adopt_legacy_pimas("KTC-A1", actor="admin")
    assert first["receipt"]["vendor_billno"] == "KTC-A1"
    assert first["receipt"]["pimas_billno"] == "KTC-A1"

    current["bn"] = "KTC-A2"
    second = adopt_legacy_pimas("KTC-A2", actor="admin")
    assert second["receipt"]["vendor_billno"] == "KTC-A2"
    assert second["receipt"]["pimas_billno"] == "KTC-A2"
    # Distinct overlay rows — no false duplicate on shared pay-note NOTENO.
    assert first["receipt"]["receipt_id"] != second["receipt"]["receipt_id"]
    assert first["receipt"]["kcw_billno"] != second["receipt"]["kcw_billno"]
    assert sum(1 for r in db._MEMORY.values() if r.get("vendor_acctno") == "7KTC") == 2


def test_adopt_reuses_kbn_from_remarks(memory, monkeypatch):
    header = {
        "BILLNO": "V69120998",
        "ACCTNO": "7VP",
        "ACCTNAME": "Vendor",
        "NOTENO": "",
        "BOOKNO": "1",
        "JOURMODE": "2",
        "CASHED": "N",
        "CANCELED": "N",
        "BILLTYPE": "1",
        "BILLDATE": "2026-12-01",
        "BEFORETAX": 50.0,
        "TAX": 0.0,
        "AFTERTAX": 50.0,
        "DISCOUNT": 0.0,
        "VAT": 0.0,
        "PO": "",
        "RE": "เมย์",
        "SALE": "เมย์",
        "REMARKS": "KBN691200777 01/12/69",
    }
    lines = [
        {
            "LINE": 10,
            "BCODE": "15011657",
            "DETAIL": "item",
            "QTY": 1.0,
            "UI": "ชิ้น",
            "MTP": 1.0,
            "PRICE": 50.0,
            "AMOUNT": 50.0,
            "CANCELED": "N",
        }
    ]
    stamped: list[dict] = []

    class _Conn:
        def execute(self, *a, **k):
            sql = str(a[0]) if a else ""
            params = a[1] if len(a) > 1 and isinstance(a[1], dict) else {}
            if "UPDATE dbo.PIMAS" in sql and "REMARKS" in sql:
                stamped.append(params)
                return SimpleNamespace(rowcount=1)
            if "FROM dbo.PIMAS" in sql:
                return SimpleNamespace(
                    mappings=lambda: SimpleNamespace(
                        first=lambda: header, all=lambda: [header]
                    )
                )
            if "FROM dbo.PIDET" in sql:
                return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: lines))
            raise AssertionError(sql)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class _Engine:
        def connect(self):
            return _Conn()

        def begin(self):
            return _Conn()

    monkeypatch.setattr(
        "src.hq_receive.legacy_adopt.writer_engine_for_branch",
        lambda branch: _Engine(),
    )
    monkeypatch.setattr(
        "src.hq_receive.legacy_adopt._find_overlay_by_pimas",
        lambda bn, acctno="": None,
    )
    monkeypatch.setattr("src.hq_receive.legacy_adopt._find_overlay_by_kcw", lambda bn: None)

    out = adopt_legacy_pimas("V69120998", actor="admin")
    assert out["kcw_billno"] == "KBN691200777"
    assert out["reused_kcw_from_remarks"] is True
    assert out["receipt"]["kcw_billno"] == "KBN691200777"
    assert stamped and stamped[0]["remarks"].startswith("KBN691200777")


def test_overlay_purchase_keys_include_vendor_billno(memory):
    """Legacy BN* overlay must still hide PARTS9 rows renamed to the vendor invoice."""
    from src.hq_receive.legacy_adopt import _add_overlay_purchase_keys, _overlay_pimas_keys

    rid = service.create_draft(
        _payload(vendor_acctno="7SRI", vendor_billno="0IS69120103"),
        actor="tester",
    )["receipt_id"]
    memory.mark_confirmed(
        rid,
        kcw_billno="KBN691200310",
        pimas_billno="BN691200310",
        actor="tester",
        dry_run=False,
    )
    keys = _overlay_pimas_keys()
    assert "BN691200310" in keys
    assert "0IS69120103" in keys
    assert "KBN691200310" in keys

    only: set[str] = set()
    _add_overlay_purchase_keys(
        only,
        {
            "status": "confirmed",
            "pimas_billno": "BN1",
            "vendor_billno": "INV1",
            "kcw_billno": "KBN1",
        },
    )
    assert only == {"BN1", "INV1", "KBN1"}


def test_adopt_refuses_when_vendor_bill_already_confirmed(memory, monkeypatch):
    """PARTS9 BILLNO renamed to vendor invoice; overlay still has legacy BN* pimas_billno.

    Re-import must not hit the vendor unique index — return already_adopted with receipt link.
    """
    rid = service.create_draft(
        _payload(
            vendor_acctno="7SRI",
            vendor_name="ศิรเทพ",
            vendor_billno="0IS69120103",
        ),
        actor="tester",
    )["receipt_id"]
    memory.mark_confirmed(
        rid,
        kcw_billno="KBN691200310",
        pimas_billno="BN691200310",
        actor="tester",
        dry_run=False,
    )
    row = memory.get_receipt(rid)
    short_id = row["short_id"]

    header = {
        "BILLNO": "0IS69120103",  # PARTS9 identity after rename (was BN691200310)
        "ACCTNO": "7SRI",
        "ACCTNAME": "ศิรเทพ",
        "NOTENO": "",
        "BOOKNO": "1",
        "JOURMODE": "1",
        "CASHED": "N",
        "CANCELED": "N",
        "BILLTYPE": "1",
        "BILLDATE": "2026-12-03",
        "BEFORETAX": 2504.67,
        "TAX": 175.33,
        "AFTERTAX": 2680.0,
        "DISCOUNT": 0.0,
        "VAT": 175.33,
        "PO": "",
        "RE": "อุ๋มอิ๋ม",
        "SALE": "อุ๋มอิ๋ม",
        "REMARKS": "KBN691200310 04/12/69",
    }
    lines = [
        {
            "LINE": 10,
            "BCODE": "03011808",
            "DETAIL": "ไส้กรอง",
            "QTY": 36.0,
            "UI": "ชิ้น",
            "MTP": 1.0,
            "PRICE": 62.3053,
            "AMOUNT": 2242.99,
            "CANCELED": "N",
        }
    ]

    class _Conn:
        def execute(self, *a, **k):
            sql = str(a[0]) if a else ""
            if "FROM dbo.PIMAS" in sql:
                return SimpleNamespace(
                    mappings=lambda: SimpleNamespace(
                        first=lambda: header, all=lambda: [header]
                    )
                )
            if "FROM dbo.PIDET" in sql:
                return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: lines))
            raise AssertionError(sql)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class _Engine:
        def connect(self):
            return _Conn()

        def begin(self):
            return _Conn()

    monkeypatch.setattr(
        "src.hq_receive.legacy_adopt.writer_engine_for_branch",
        lambda branch: _Engine(),
    )

    with pytest.raises(HqReceiveError) as ei:
        adopt_legacy_pimas("0IS69120103", actor="admin")
    assert ei.value.code == "already_adopted"
    assert short_id in ei.value.message
    assert "รับเข้าแล้ว" in ei.value.message
    assert ei.value.extra.get("receipt_id") == rid
    assert ei.value.extra.get("status") == "confirmed"
    assert ei.value.extra.get("status_label") == "รับเข้าแล้ว"
    assert ei.value.extra.get("vendor_billno") == "0IS69120103"
    # Must not have created a second receipt.
    assert sum(1 for r in db._MEMORY.values() if r.get("vendor_billno") == "0IS69120103") == 1


def test_resolve_search_kind_infers_claim_return():
    from src.hq_receive.legacy_adopt import classify_legacy_kind, resolve_search_kind

    assert resolve_search_kind("KWCN6912-001") == "claim"
    assert resolve_search_kind("KCWN6912-001") == "claim"
    assert resolve_search_kind("7KCCN6912-002") == "return"
    assert resolve_search_kind("INV", "all") == "all"
    assert resolve_search_kind("") == "purchase"
    assert classify_legacy_kind({"BILLTYPE": "2", "BOOKNO": "3", "BILLNO": "KWCN6912-001"}) == "claim"
    assert classify_legacy_kind({"BILLTYPE": "2", "BOOKNO": "5", "BILLNO": "KCCN6912-001"}) == "return"
    assert classify_legacy_kind({"BILLTYPE": "1", "BOOKNO": "1", "BILLNO": "V1"}) == "purchase"


def test_normalize_legacy_kwcn_docno():
    from src.hq_receive.legacy_text import normalize_return_claim_docno

    assert normalize_return_claim_docno("kwcn6912-001") == "KWCN6912-001"
    assert normalize_return_claim_docno("7KWCN6912-001") == "7KWCN6912-001"


def _engine_with_header_lines(header: dict, lines: list[dict], stamped: list | None = None):
    stamped = stamped if stamped is not None else []

    class _Conn:
        def execute(self, *a, **k):
            sql = str(a[0]) if a else ""
            params = a[1] if len(a) > 1 and isinstance(a[1], dict) else {}
            if "UPDATE dbo.PIMAS" in sql and "REMARKS" in sql:
                stamped.append(params)
                return SimpleNamespace(rowcount=1)
            if "FROM dbo.PIMAS" in sql:
                return SimpleNamespace(
                    mappings=lambda: SimpleNamespace(
                        first=lambda: header, all=lambda: [header]
                    )
                )
            if "FROM dbo.PIDET" in sql:
                return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: lines))
            raise AssertionError(sql)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class _Engine:
        def connect(self):
            return _Conn()

        def begin(self):
            return _Conn()

    return _Engine(), stamped


def test_adopt_legacy_claim_kwcn_no_stock_rewrite(memory, monkeypatch):
    """KWCN claim from PARTS9 → overlay claim; keeps bill nos; no PARTS9 write."""
    source_receipt = db.create_receipt(
        {
            **_payload(),
            "status": "confirmed",
            "pimas_billno": "V69120001",
            "kcw_billno": "KBN691200001",
            "lines": [
                {
                    "line_no": 10,
                    "bcode": "15011657",
                    "descr": "item",
                    "ui": "ชิ้น",
                    "bill_qty": 2,
                    "received_qty": 2,
                    "qty": 2,
                    "cost": 50.0,
                    "amount": 100.0,
                    "status": "ok",
                }
            ],
        }
    )
    header = {
        "BILLNO": "KWCN6912-001",
        "ACCTNO": "V1",
        "ACCTNAME": "Vendor One",
        "NOTENO": "",
        "BOOKNO": "3",
        "JOURMODE": "2",
        "CASHED": "N",
        "CANCELED": "N",
        "BILLTYPE": "2",
        "BILLDATE": "2026-12-11",
        "BEFORETAX": 0.0,
        "TAX": 0.0,
        "AFTERTAX": 0.0,
        "DISCOUNT": 0.0,
        "VAT": 0.0,
        "PO": "V69120001",
        "RE": "เมย์",
        "SALE": "เมย์",
        "REMARKS": "",
    }
    lines = [
        {
            "LINE": 10,
            "BCODE": "15011657",
            "DETAIL": "item",
            "QTY": -2.0,
            "UI": "ชิ้น",
            "MTP": 1.0,
            "PRICE": 50.0,
            "AMOUNT": 0.0,
            "CANCELED": "N",
        },
        {
            "LINE": 20,
            "BCODE": None,
            "DETAIL": "เคลม — ของเสีย",
            "QTY": None,
            "UI": None,
            "MTP": 1.0,
            "PRICE": None,
            "AMOUNT": 0.0,
            "CANCELED": "N",
        },
    ]
    engine, stamped = _engine_with_header_lines(header, lines)
    monkeypatch.setattr(
        "src.hq_receive.legacy_adopt.writer_engine_for_branch",
        lambda branch: engine,
    )

    out = adopt_legacy_pimas("KWCN6912-001", actor="admin")
    assert out["kind"] == "claim"
    assert out["wn_billno"] == "KWCN6912-001"
    assert out["source_pimas_billno"] == "V69120001"
    assert out["stock_touched"] is False
    assert out["ap_touched"] is False
    assert stamped == []  # claim adopt must not rewrite PARTS9
    claim = out["claim"]
    assert claim["wn_billno"] == "KWCN6912-001"
    assert claim["receipt_id"] == source_receipt["receipt_id"]
    assert claim["status"] == "open"
    assert claim["reason"] == "เคลม — ของเสีย"
    assert len(claim["lines"]) == 1
    assert claim["lines"][0]["qty_claimed"] == pytest.approx(2.0)
    assert claim["lines"][0]["line_no"] == 10

    with pytest.raises(HqReceiveError) as ei:
        adopt_legacy_pimas("KWCN6912-001", actor="admin")
    assert ei.value.code == "already_adopted"


def test_adopt_legacy_claim_requires_source_receipt(memory, monkeypatch):
    header = {
        "BILLNO": "KCWN6912-009",
        "ACCTNO": "V1",
        "ACCTNAME": "Vendor",
        "NOTENO": "",
        "BOOKNO": "3",
        "JOURMODE": "2",
        "CASHED": "N",
        "CANCELED": "N",
        "BILLTYPE": "2",
        "BILLDATE": "2026-12-11",
        "BEFORETAX": 0.0,
        "TAX": 0.0,
        "AFTERTAX": 0.0,
        "DISCOUNT": 0.0,
        "VAT": 0.0,
        "PO": "MISSING-BN",
        "RE": "",
        "SALE": "",
        "REMARKS": "",
    }
    lines = [
        {
            "LINE": 10,
            "BCODE": "A1",
            "DETAIL": "x",
            "QTY": -1.0,
            "UI": "ชิ้น",
            "MTP": 1.0,
            "PRICE": 10.0,
            "AMOUNT": 0.0,
            "CANCELED": "N",
        }
    ]
    engine, _ = _engine_with_header_lines(header, lines)
    monkeypatch.setattr(
        "src.hq_receive.legacy_adopt.writer_engine_for_branch",
        lambda branch: engine,
    )
    with pytest.raises(HqReceiveError) as ei:
        adopt_legacy_pimas("KCWN6912-009", actor="admin")
    assert ei.value.code == "source_not_adopted"


def test_overlay_pimas_select_uses_receipt_columns_not_tax():
    """Regression: selecting receipts.tax made PostgREST Query Error → source_not_adopted."""
    from src.hq_receive import legacy_adopt

    cols = {c.strip() for c in legacy_adopt._OVERLAY_PIMAS_SELECT.split(",")}
    assert "tax" not in cols
    assert "vat" in cols
    assert "pimas_billno" in cols
    assert "receipt_id" in cols


def test_find_overlay_by_pimas_supabase_path(monkeypatch):
    """Supabase lookup must succeed for already-imported purchase (claim PO link)."""
    from src.hq_receive import legacy_adopt

    captured: list[str] = []
    overlay = {
        "receipt_id": "adb18c6d-09c6-4b50-92ad-7b2a2d75e36e",
        "short_id": "ADB18C6D",
        "status": "confirmed",
        "pimas_billno": "IC6918701",
        "kcw_billno": "KBN691200666",
        "vendor_acctno": "CRRF",
        "vendor_name": "Vendor",
        "vat": 0.0,
        "doc_type": "tax_invoice",
        "vat_mode": "inclusive",
    }

    class _Query:
        def __init__(self):
            self._eq = None

        def select(self, cols):
            captured.append(cols)
            return self

        def eq(self, col, val):
            self._eq = (col, val)
            return self

        def ilike(self, col, val):
            self._eq = ("ilike", col, val)
            return self

        def limit(self, n):
            return self

        def execute(self):
            if self._eq == ("pimas_billno", "IC6918701"):
                return SimpleNamespace(data=[overlay])
            return SimpleNamespace(data=[])

    monkeypatch.setattr(db, "_use_memory", lambda: False)
    monkeypatch.setattr(db_v2, "_use_memory", lambda: False)
    db._MEMORY.clear()
    db_v2._MEMORY.clear()
    monkeypatch.setattr(db, "get_hq_receive_supabase_client", lambda: object())
    monkeypatch.setattr(db, "_table", lambda client, name: _Query())

    found = legacy_adopt._find_overlay_by_pimas("IC6918701")
    assert found is not None
    assert found["pimas_billno"] == "IC6918701"
    assert found["status"] == "confirmed"
    assert captured
    assert all("tax" not in cols.split(",") for cols in captured)
    # Require-source path used by claim adopt
    receipt = legacy_adopt._require_source_receipt(
        "IC6918701", child_billno="KWCN6912-001"
    )
    assert receipt["pimas_billno"] == "IC6918701"


def test_adopt_legacy_return_cn(memory, monkeypatch):
    source_receipt = db.create_receipt(
        {
            **_payload(),
            "status": "confirmed",
            "pimas_billno": "V69120088",
            "kcw_billno": "KBN691200088",
            "lines": [
                {
                    "line_no": 10,
                    "bcode": "15011657",
                    "descr": "item",
                    "ui": "ชิ้น",
                    "bill_qty": 3,
                    "received_qty": 3,
                    "qty": 3,
                    "cost": 100.0,
                    "amount": 300.0,
                    "status": "ok",
                }
            ],
        }
    )
    header = {
        "BILLNO": "KCCN6912-003",
        "ACCTNO": "V1",
        "ACCTNAME": "Vendor One",
        "NOTENO": "",
        "BOOKNO": "5",
        "JOURMODE": "2",
        "CASHED": "N",
        "CANCELED": "N",
        "BILLTYPE": "2",
        "BILLDATE": "2026-12-11",
        "BEFORETAX": -100.0,
        "TAX": 0.0,
        "AFTERTAX": -100.0,
        "DISCOUNT": 0.0,
        "VAT": 0.0,
        "PO": "V69120088",
        "RE": "เมย์",
        "SALE": "เมย์",
        "REMARKS": "KCCN6912-003 11/12/69",
    }
    lines = [
        {
            "LINE": 10,
            "BCODE": "15011657",
            "DETAIL": "item",
            "QTY": -1.0,
            "UI": "ชิ้น",
            "MTP": 1.0,
            "PRICE": 100.0,
            "AMOUNT": -100.0,
            "CANCELED": "N",
        },
        {
            "LINE": 20,
            "BCODE": None,
            "DETAIL": "คืนสินค้า — ผิดรุ่น",
            "QTY": None,
            "UI": None,
            "MTP": 1.0,
            "PRICE": None,
            "AMOUNT": 0.0,
            "CANCELED": "N",
        },
    ]
    engine, stamped = _engine_with_header_lines(header, lines)
    monkeypatch.setattr(
        "src.hq_receive.legacy_adopt.writer_engine_for_branch",
        lambda branch: engine,
    )

    out = adopt_legacy_pimas("KCCN6912-003", actor="admin")
    assert out["kind"] == "return"
    assert out["cn_billno"] == "KCCN6912-003"
    assert out["source_pimas_billno"] == "V69120088"
    assert out["stock_touched"] is False
    assert stamped == []
    cn = out["credit_note"]
    assert cn["kind"] == "return"
    assert cn["cn_billno"] == "KCCN6912-003"
    assert cn["receipt_id"] == source_receipt["receipt_id"]
    assert cn["status"] == "completed"  # non-VAT
    assert float(cn["aftertax"]) == pytest.approx(-100.0)
    assert cn["reason"] == "คืนสินค้า — ผิดรุ่น"
    assert len(cn["lines"]) == 1
    assert float(cn["lines"][0]["qty"]) == pytest.approx(1.0)

    with pytest.raises(HqReceiveError) as ei:
        adopt_legacy_pimas("KCCN6912-003", actor="admin")
    assert ei.value.code == "already_adopted"


def test_paid_bill_right_is_line_admin_exec_only(monkeypatch):
    groups = {"Uadmin": "admin", "Uexec": "exec", "Ustaff": "staff"}
    monkeypatch.setattr("src.access.helper.get_line_access", lambda _e, uid: {"access_group": groups.get(uid, "")})
    monkeypatch.setattr("src.db.engine.get_engine", lambda: object())
    assert access.can_amend_paid_bill("Uadmin") and access.can_amend_paid_bill("Uexec")
    # Tailscale may unlock, but it names no person, so it may not save a paid bill.
    assert access.can_unlock_receipt("tailscale") and not access.can_amend_paid_bill("tailscale")
    assert not any(access.can_amend_paid_bill(u) for u in ("Ustaff", "lan", "", None))
