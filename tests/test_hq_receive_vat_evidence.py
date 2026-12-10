"""VAT evidence rekey helpers used after HQ-receive amend."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.hq_receive import db, db_v2, vat_evidence


@pytest.fixture
def memory(monkeypatch):
    monkeypatch.setattr(db, "_use_memory", lambda: True)
    monkeypatch.setattr(db_v2, "_use_memory", lambda: True)
    from tests.test_hq_receive_amend import _settings

    _settings(monkeypatch, write_enabled=False)
    db._MEMORY.clear()
    db_v2._MEMORY_AMENDMENTS.clear()
    yield db
    db._MEMORY.clear()
    db_v2._MEMORY_AMENDMENTS.clear()


def test_vat_line_key_matches_kcw_v2_md5():
    # Same fixture as kcw-v2 src/lib/vat/register.test.ts
    assert (
        vat_evidence.vat_line_key(
            branch="HQ",
            side="purchase",
            sheet="เครดิต",
            bill_no="VT6901209",
            bill_date="2026-02-01",
        )
        == "59a01df93a42627402c8d96de0efa547"
    )


def test_purchase_sheet_from_pay_method_and_bookno():
    assert vat_evidence.purchase_vat_sheet_from_pay_method("cash") == "สด"
    assert vat_evidence.purchase_vat_sheet_from_pay_method("credit") == "เครดิต"
    assert vat_evidence.purchase_vat_sheet_from_bookno("1") == "เครดิต"
    assert vat_evidence.purchase_vat_sheet_from_bookno("2.0") == "สด"


def test_rekey_skips_when_identity_unchanged(monkeypatch):
    class _Boom:
        def schema(self, *_a, **_k):
            raise AssertionError("should not call supabase")

    monkeypatch.setattr(vat_evidence, "get_hq_receive_supabase_client", lambda: _Boom())
    old = {
        "pay_method": "credit",
        "receive_date": "2026-11-25",
        "tax": 10,
        "vat_mode": "inclusive",
    }
    assert (
        vat_evidence.rekey_vat_evidence_after_amend(
            old_receipt=old,
            new_receipt=dict(old),
            pimas_billno="B2611-0865",
        )
        is False
    )


def test_rekey_calls_rpc_when_cash_to_credit(monkeypatch):
    calls: list[dict] = []

    class _Rpc:
        def __init__(self, payload):
            self.payload = payload

        def execute(self):
            calls.append(self.payload)
            return SimpleNamespace(data=True)

    class _Schema:
        def rpc(self, name, payload):
            assert name == "rekey_vat_line_evidence"
            return _Rpc(payload)

    class _Client:
        def schema(self, name):
            assert name == "ops"
            return _Schema()

    monkeypatch.setattr(
        vat_evidence, "get_hq_receive_supabase_client", lambda: _Client()
    )

    old = {
        "pay_method": "cash",
        "receive_date": "2026-11-25",
        "tax": 10,
        "vat_mode": "inclusive",
    }
    new = {**old, "pay_method": "credit"}
    assert (
        vat_evidence.rekey_vat_evidence_after_amend(
            old_receipt=old,
            new_receipt=new,
            pimas_billno="B2611-0865",
        )
        is True
    )
    assert len(calls) == 1
    assert calls[0]["p_doc_type"] == "เครดิต"
    assert calls[0]["p_bill_no"] == "B2611-0865"
    assert calls[0]["p_from"] != calls[0]["p_to"]


def test_rekey_calls_rpc_when_bill_date_changes(monkeypatch):
    calls: list[dict] = []

    class _Rpc:
        def __init__(self, payload):
            self.payload = payload

        def execute(self):
            calls.append(self.payload)
            return SimpleNamespace(data=True)

    class _Schema:
        def rpc(self, _name, payload):
            return _Rpc(payload)

    class _Client:
        def schema(self, _name):
            return _Schema()

    monkeypatch.setattr(
        vat_evidence, "get_hq_receive_supabase_client", lambda: _Client()
    )
    old = {
        "pay_method": "credit",
        "receive_date": "2026-11-25",
        "tax": 10,
        "vat_mode": "inclusive",
    }
    new = {**old, "receive_date": "2026-11-26"}
    assert (
        vat_evidence.rekey_vat_evidence_after_amend(
            old_receipt=old,
            new_receipt=new,
            pimas_billno="B2611-0865",
        )
        is True
    )
    assert calls[0]["p_bill_date"] == "2026-11-26"


def test_rekey_swallows_supabase_errors(monkeypatch):
    class _Client:
        def schema(self, *_a, **_k):
            raise RuntimeError("supabase down")

    monkeypatch.setattr(
        vat_evidence, "get_hq_receive_supabase_client", lambda: _Client()
    )
    old = {
        "pay_method": "cash",
        "receive_date": "2026-11-25",
        "tax": 10,
        "vat_mode": "inclusive",
    }
    new = {**old, "receive_date": "2026-11-26"}
    assert (
        vat_evidence.rekey_vat_evidence_after_amend(
            old_receipt=old,
            new_receipt=new,
            pimas_billno="B2611-0865",
        )
        is False
    )


def test_amend_receipt_triggers_vat_rekey(memory, monkeypatch):
    from src.hq_receive import service
    from tests.test_hq_receive_amend import _confirmed, _edit_payload, _enabled

    _enabled(monkeypatch)
    confirmed = _confirmed(memory)
    rekey_calls: list[dict] = []

    monkeypatch.setattr(
        "src.hq_receive.vat_evidence.rekey_vat_evidence_after_amend",
        lambda **kwargs: rekey_calls.append(kwargs) or True,
    )
    monkeypatch.setattr(
        service,
        "amend_vendor_receive",
        lambda *_a, **_k: {
            "status": "amended",
            "dry_run": False,
            "pimas_billno": confirmed["pimas_billno"],
            "aftertax": float(confirmed["net"]),
            "old_aftertax": float(confirmed["net"]),
            "beforetax": float(confirmed["subtotal"]),
            "tax": float(confirmed["vat"]),
            "stock_changes": [],
            "cost_changes": [],
            "po_changes": [],
            "warnings": [],
            "lines": confirmed["lines"],
        },
    )

    payload = _edit_payload(
        confirmed,
        pay_method="cash",
        receive_date="2026-12-02",
        reason="เปลี่ยนเป็นสดและแก้วันที่",
    )
    out = service.amend_receipt(confirmed["receipt_id"], payload, actor="tester")
    assert out["dry_run"] is False
    assert len(rekey_calls) == 1
    assert rekey_calls[0]["pimas_billno"] == confirmed["pimas_billno"]
    assert rekey_calls[0]["new_receipt"]["pay_method"] == "cash"
    assert str(rekey_calls[0]["new_receipt"]["receive_date"])[:10] == "2026-12-02"
