"""Overlay-only VAT ↔ รอใบกำกับภาษี (doc_type) — no unlock/amend / PARTS9."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from src.hq_receive import db, db_v2, service
from src.hq_receive.guards import HqReceiveError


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
    db_v2._MEMORY_TAX_ALLOC.clear()
    yield db
    db._MEMORY.clear()
    db_v2._MEMORY_TAX_ALLOC.clear()


def _payload(**over: Any) -> dict[str, Any]:
    base = {
        "vendor_acctno": "7KCY",
        "vendor_name": "KCY",
        "vendor_billno": "GR26120033",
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


def _confirmed(memory, **over: Any) -> dict[str, Any]:
    rid = service.create_draft(_payload(**over), actor="tester")["receipt_id"]
    memory.mark_confirmed(
        rid, kcw_billno="KBN691299001", pimas_billno="GR26120033", actor="tester", dry_run=False
    )
    return memory.get_receipt(rid)


def test_history_display_status_waiting_tax(memory):
    row = _confirmed(memory, doc_type="delivery_note")
    assert db.history_display_status(row) == "รอใบกำกับภาษี"
    row["doc_type"] = "tax_invoice"
    assert db.history_display_status(row) == "รับเข้าแล้ว"


def test_change_tax_invoice_to_pending_and_back(memory):
    old = _confirmed(memory)
    rid = old["receipt_id"]
    detail = service.history_detail_payload(rid)
    assert detail["can_to_pending_tax"] is True
    assert detail["can_to_tax_invoice"] is False
    assert detail["status_label"] == "รับเข้าแล้ว"

    out = service.change_receipt_doc_type(rid, doc_type="delivery_note", actor="staff")
    assert out["changed"] is True
    assert out["doc_type"] == "delivery_note"
    assert out["status_label"] == "รอใบกำกับภาษี"
    assert memory.get_receipt(rid)["doc_type"] == "delivery_note"
    assert memory.get_receipt(rid)["net"] == old["net"]
    assert memory.get_receipt(rid)["vat"] == old["vat"]
    assert memory.get_receipt(rid)["pimas_billno"] == old["pimas_billno"]

    detail2 = service.history_detail_payload(rid)
    assert detail2["can_to_pending_tax"] is False
    assert detail2["can_to_tax_invoice"] is True
    assert detail2["status_label"] == "รอใบกำกับภาษี"

    back = service.change_receipt_doc_type(rid, doc_type="tax_invoice", actor="staff")
    assert back["changed"] is True
    assert back["doc_type"] == "tax_invoice"
    assert memory.get_receipt(rid)["doc_type"] == "tax_invoice"


def test_cannot_revert_after_tax_match(memory):
    old = _confirmed(memory, doc_type="delivery_note")
    rid = old["receipt_id"]
    db_v2._MEMORY_TAX_ALLOC.append(
        {
            "alloc_id": "a1",
            "tax_doc_id": "t1",
            "receipt_id": rid,
            "allocated_net": 50.0,
            "allocated_base": 0,
            "allocated_vat": 0,
        }
    )
    detail = service.history_detail_payload(rid)
    assert detail["can_to_tax_invoice"] is False
    assert detail["tax_invoice_matched"] is True
    with pytest.raises(HqReceiveError) as ei:
        service.change_receipt_doc_type(rid, doc_type="tax_invoice", actor="staff")
    assert ei.value.code == "tax_invoice_matched"


def test_non_vat_cannot_become_pending(memory):
    old = _confirmed(memory, doc_type="non_vat", vat_mode="non_vat", bill_net=100.0)
    with pytest.raises(HqReceiveError) as ei:
        service.change_receipt_doc_type(old["receipt_id"], doc_type="delivery_note", actor="staff")
    assert ei.value.code == "non_vat_locked"


def test_history_search_finds_waiting_tax(memory):
    _confirmed(memory, doc_type="delivery_note", vendor_billno="GR26120125")
    _confirmed(memory, doc_type="tax_invoice", vendor_billno="OTHER")
    page = db.list_history_page(page=1, page_size=30, q="รอใบกำกับ")
    assert page["total"] >= 1
    assert all(r["doc_type"] == "delivery_note" for r in page["receipts"])


def test_ui_has_doc_type_toggle_controls():
    from src.hq_receive.ui import _HTML

    assert 'id="hdToPendingTax"' in _HTML
    assert 'id="hdToTaxInvoice"' in _HTML
    assert "changeHistDocType" in _HTML
    assert "histDisplayStatus" in _HTML
    assert "รอใบกำกับภาษี" in _HTML
    assert "/doc-type" in _HTML
