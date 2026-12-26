"""Admin cancel of an HQ purchase credit note from รอจัดการ."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from src.hq_receive import access, db, db_v2, service
from src.hq_receive.guards import HqReceiveError
from src.hq_receive.ui import page
from src.hq_receive.writers.credit_note_pimas import return_po_restore_action

BILLNO = "BN6912082"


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
    from src.hq_receive.writers import credit_note_pimas as cn

    monkeypatch.setattr(cn, "get_hq_receive_settings", lambda: cfg)
    db._MEMORY.clear()
    db._MEMORY_CREDIT_NOTES.clear()
    db._MEMORY_CLAIMS.clear()
    yield db
    db._MEMORY.clear()
    db._MEMORY_CREDIT_NOTES.clear()
    db._MEMORY_CLAIMS.clear()


def _payload(**over: Any) -> dict[str, Any]:
    base = {
        "vendor_acctno": "7SKT",
        "vendor_name": "ห้างหุ้นส่วนจำกัด เอส.เค.ที. แมชชีนทูลส์ (สนญ.)",
        "vendor_billno": "6912-082",
        "vendor_bill_date": "2026-12-25",
        "receive_date": "2026-12-25",
        "vat_mode": "inclusive",
        "doc_type": "tax_invoice",
        "tax": 67.54,
        "bill_net": 1032.46,
        "lines": [
            {
                "bcode": "14014823",
                "descr": "เกย์วัดลมรถใหญ่",
                "ui": "หน่วย",
                "bill_qty": 2,
                "received_qty": 2,
                "entry_mode": "total",
                "line_total": 1032.46,
            }
        ],
    }
    base.update(over)
    return base


def _confirmed(memory) -> dict[str, Any]:
    rid = service.create_draft(_payload(), actor="tester")["receipt_id"]
    memory.mark_confirmed(
        rid, kcw_billno=BILLNO, pimas_billno=BILLNO, actor="tester", dry_run=False
    )
    return memory.get_receipt(rid)


def _return_cn(memory, **over: Any) -> dict[str, Any]:
    receipt = _confirmed(memory)
    row = {
        "receipt_id": receipt["receipt_id"],
        "source_pimas_billno": BILLNO,
        "cn_billno": "7KCCN6912-011",
        "vendor_acctno": "7SKT",
        "vendor_name": receipt.get("vendor_name"),
        "is_vat": True,
        "status": "awaiting_vendor_doc",
        "kind": "return",
        "reason": "คืน เนื่องจากของมาผิด",
        "aftertax": -1032.46,
        "lines": [
            {
                "line_no": receipt["lines"][0]["line_no"],
                "bcode": "14014823",
                "qty": 2,
                "received_qty": 2,
                "bill_qty": 2,
                "iclow_id": None,
            }
        ],
        "created_by": "tester",
    }
    row.update(over)
    return db.save_credit_note(row)


def test_access_cancel_admin_exec_only(monkeypatch):
    groups = {"Uadmin": "admin", "Uexec": " EXEC ", "Ustaff": "staff"}

    def fake_access(engine, uid):
        return {"access_group": groups.get(uid, "")}

    monkeypatch.setattr("src.access.helper.get_line_access", fake_access)
    monkeypatch.setattr("src.db.engine.get_engine", lambda: object())
    assert access.can_cancel_credit_note("Uadmin") is True
    assert access.can_cancel_credit_note("Uexec") is True
    assert access.can_cancel_credit_note("Ustaff") is False
    assert access.can_cancel_credit_note("tailscale") is True
    assert access.can_cancel_credit_note("lan") is False


def test_ui_has_cancel_credit_note_button():
    html = page(user_name="tester", write_enabled=True, can_unlock=True)
    assert "ยกเลิกใบลดหนี้" in html
    assert "data-cn-cancel" in html
    assert "/cancel" in html
    assert "cnCancelDlg" in html
    assert "cnCancelReason" in html
    staff = page(user_name="tester", write_enabled=True, can_unlock=False)
    assert "CAN_UNLOCK" in staff


def test_queue_exposes_cancel_flag(memory):
    from src.hq_receive import doctax

    cn = _return_cn(memory)
    out = doctax.queue_payload(status="open", kind="credit_note")
    row = next(i for i in out["queue"] if i["id"] == cn["credit_note_id"])
    assert row["payload"]["can_cancel"] is True
    assert row["payload"]["cn_billno"] == "7KCCN6912-011"


def test_cancel_requires_reason_and_blank_vendor_doc(memory):
    cn = _return_cn(memory)
    with pytest.raises(HqReceiveError) as e:
        service.cancel_credit_note(cn["credit_note_id"], {}, actor="boss")
    assert e.value.code == "cn_cancel_reason"
    filled = _return_cn(
        memory,
        credit_note_id="cn-vendor",
        cn_billno="7KCCN6912-099",
        vendor_cn_no="CN-VENDOR",
        status="completed",
    )
    with pytest.raises(HqReceiveError) as e:
        service.cancel_credit_note(
            filled["credit_note_id"], {"reason": "ของมาถูกแล้ว"}, actor="boss"
        )
    assert e.value.code == "cn_vendor_doc"


def test_dry_run_does_not_cancel_overlay(memory):
    cn = _return_cn(memory)
    out = service.cancel_credit_note(
        cn["credit_note_id"],
        {"reason": "บริษัทส่งของถูกมาแล้ว ต้องแก้บิลซื้อเดิม"},
        actor="boss",
    )
    assert out["write"]["dry_run"] is True
    assert db.get_credit_note(cn["credit_note_id"])["status"] == "awaiting_vendor_doc"
    assert db.find_active_credit_note_for_source(BILLNO)["cn_billno"] == "7KCCN6912-011"


def test_cancel_keeps_history_and_unblocks_amend(memory, monkeypatch):
    cn = _return_cn(memory)
    cfg = SimpleNamespace(
        write_enabled=True,
        hq_receive_require_supabase=False,
        hq_receive_period_lock_through="",
    )
    monkeypatch.setattr(service, "get_hq_receive_settings", lambda: cfg)
    posted = {}

    def fake_cancel(**kwargs):
        posted.update(kwargs)
        return {
            "status": "canceled",
            "dry_run": False,
            "cn_billno": kwargs["cn_billno"],
            "write_enabled": True,
        }

    monkeypatch.setattr(service, "cancel_posted_credit_note", fake_cancel)
    reason = "บริษัทส่งของถูกมาแล้ว ต้องแก้บิลซื้อเดิม"
    out = service.cancel_credit_note(
        cn["credit_note_id"], {"reason": reason}, actor="boss"
    )
    saved = db.get_credit_note(cn["credit_note_id"])
    assert out["can_amend_source"] is True
    assert saved["status"] == "canceled"
    assert saved["cancel_reason"] == reason
    assert saved["canceled_by"] == "boss"
    assert saved["cn_billno"] == "7KCCN6912-011"
    assert posted["cn_billno"] == "7KCCN6912-011"
    assert posted["reverse_po"] is True
    assert db.find_active_credit_note_for_source(BILLNO) is None
    detail = service.history_detail_payload(cn["receipt_id"])
    hist = next(r for r in detail["returns"] if r["cn_billno"] == "7KCCN6912-011")
    assert hist["status"] == "canceled"
    assert hist["cancel_reason"] == reason
    with pytest.raises(HqReceiveError) as e:
        service.cancel_credit_note(
            cn["credit_note_id"], {"reason": reason}, actor="boss"
        )
    assert e.value.code == "cn_canceled"


def test_return_po_restore_action():
    closed = {"RECEIVED": "Y", "RCVDNO": "BN6912082", "CANCELED": "N", "QTY": 0}
    reopened = {"RECEIVED": "N", "RCVDNO": "", "CANCELED": "N", "QTY": 2}
    full = {
        "iclow_id": 77,
        "qty": 2,
        "received_qty": 2,
        "bill_qty": 2,
    }
    partial = {
        "iclow_id": 77,
        "qty": 1,
        "received_qty": 1,
        "bill_qty": 2,
    }
    assert (
        return_po_restore_action(
            full, closed, reopen_po=False, source_billno=BILLNO
        )
        is None
    )
    assert (
        return_po_restore_action(
            full, reopened, reopen_po=False, source_billno=BILLNO
        )
        == "reclose"
    )
    assert (
        return_po_restore_action(
            full, reopened, reopen_po=True, source_billno=BILLNO
        )
        == "reclose"
    )
    assert (
        return_po_restore_action(
            partial, reopened, reopen_po=True, source_billno=BILLNO
        )
        == "subtract"
    )
    assert (
        return_po_restore_action(
            {"qty": 2, "received_qty": 2, "bill_qty": 2},
            reopened,
            reopen_po=True,
            source_billno=BILLNO,
        )
        is None
    )


class _Resp:
    def __init__(self, data):
        self.data = data


class _CreditNoteQuery:
    def __init__(self, store: dict[str, dict]):
        self.store = store
        self._filters: dict[str, object] = {}
        self._neq: dict[str, object] = {}
        self._patch: dict | None = None

    def select(self, *_a, **_k):
        return self

    def update(self, patch):
        self._patch = dict(patch)
        return self

    def eq(self, key, value):
        self._filters[key] = value
        return self

    def neq(self, key, value):
        self._neq[key] = value
        return self

    def limit(self, *_a, **_k):
        return self

    def execute(self):
        rows = []
        for row in self.store.values():
            if any(row.get(k) != v for k, v in self._filters.items()):
                continue
            if any(row.get(k) == v for k, v in self._neq.items()):
                continue
            rows.append(row)
        if self._patch is not None:
            for row in rows:
                row.update(self._patch)
        return _Resp([dict(r) for r in rows])


def test_cancel_writes_supabase_after_credit_note_was_cached(memory, monkeypatch):
    """Opening the CN caches it; cancel must still persist overlay status."""
    cn = _return_cn(memory)
    cid = cn["credit_note_id"]
    store = {cid: {k: v for k, v in cn.items() if k != "_storage"}}
    store[cid]["status"] = "awaiting_vendor_doc"
    monkeypatch.setattr(db, "_use_memory", lambda: False)
    monkeypatch.setattr(db, "get_hq_receive_supabase_client", lambda: object())
    monkeypatch.setattr(db, "_table", lambda *_a, **_k: _CreditNoteQuery(store))

    loaded = db.get_credit_note(cid)
    assert loaded["_storage"] == "supabase"
    # Stale RAM must not hide the Supabase row or skip the overlay write.
    db._MEMORY_CREDIT_NOTES[cid] = {**store[cid], "status": "canceled", "_storage": "memory"}
    again = db.get_credit_note(cid)
    assert again["status"] == "awaiting_vendor_doc"
    assert again["_storage"] == "supabase"

    saved = db.cancel_credit_note(cid, actor="boss", reason="ของถูกมาแล้ว")
    assert saved["status"] == "canceled"
    assert store[cid]["status"] == "canceled"
    assert store[cid]["cancel_reason"] == "ของถูกมาแล้ว"
    assert db.find_active_credit_note_for_source(BILLNO) is None


def test_retry_after_parts9_cancel_does_not_touch_stock_or_po():
    from src.hq_receive.writers.credit_note_pimas import cancel_return_credit_note

    class _Result:
        def __init__(self, row=None):
            self._row = row
            self.rowcount = 0

        def mappings(self):
            return self

        def first(self):
            return self._row

        def all(self):
            return []

    class _Conn:
        def __init__(self):
            self.sql: list[str] = []

        def execute(self, stmt, params=None):
            sql = str(stmt)
            self.sql.append(sql)
            if "FROM dbo.PIMAS" in sql:
                return _Result(
                    {
                        "BILLNO": "7KCCN6912-011",
                        "ACCTNO": "7SKT",
                        "BOOKNO": "5",
                        "BILLTYPE": "2",
                        "CANCELED": "Y",
                        "PAID": "N",
                        "NOTENO": "",
                    }
                )
            raise AssertionError(f"retry must not write PARTS9: {sql}")

    conn = _Conn()
    row = cancel_return_credit_note(
        conn,
        cn_billno="7KCCN6912-011",
        vendor_acctno="7SKT",
        lines=[{"iclow_id": 77, "qty": 2, "received_qty": 2, "bill_qty": 2}],
        source_billno="6912-082",
        action="cancel",
        reverse_po=True,
        reopen_po=True,
    )
    assert row["already_canceled"] is True
    assert len(conn.sql) == 1


def test_overlay_sync_after_parts9_already_canceled(memory, monkeypatch):
    cn = _return_cn(memory)
    cfg = SimpleNamespace(
        write_enabled=True,
        hq_receive_require_supabase=False,
        hq_receive_period_lock_through="",
    )
    monkeypatch.setattr(service, "get_hq_receive_settings", lambda: cfg)

    def fake_cancel(**kwargs):
        return {
            "status": "canceled",
            "dry_run": False,
            "cn_billno": kwargs["cn_billno"],
            "pimas": {"already_canceled": True, "CANCELED": "Y"},
            "write_enabled": True,
        }

    monkeypatch.setattr(service, "cancel_posted_credit_note", fake_cancel)
    out = service.cancel_credit_note(
        cn["credit_note_id"],
        {"reason": "ระบบเก่าถูกยกเลิกแล้ว ขอบันทึกสถานะ"},
        actor="boss",
    )
    assert out["credit_note"]["status"] == "canceled"
    assert out["can_amend_source"] is True
    assert any("ไม่คืนสต็อกหรือยอดเจ้าหนี้ซ้ำ" in w for w in out["warnings"])
    assert db.find_active_credit_note_for_source(BILLNO) is None
