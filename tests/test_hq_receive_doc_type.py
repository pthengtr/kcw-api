"""Delivery-note / tax-invoice doc_type display — no post-confirm overlay flip."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from src.hq_receive import db, db_v2, service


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


def test_detail_has_no_doc_type_flip_flags(memory):
    tax = _confirmed(memory, doc_type="tax_invoice")
    detail = service.history_detail_payload(tax["receipt_id"])
    assert "can_to_pending_tax" not in detail
    assert "can_to_tax_invoice" not in detail
    assert detail["tax_invoice_matched"] is False

    do = _confirmed(memory, doc_type="delivery_note", vendor_billno="GR26120099")
    detail_do = service.history_detail_payload(do["receipt_id"])
    assert "can_to_pending_tax" not in detail_do
    assert "can_to_tax_invoice" not in detail_do
    assert detail_do["tax_invoice_matched"] is False

    db_v2._MEMORY_TAX_ALLOC.append(
        {
            "alloc_id": "a1",
            "tax_doc_id": "t1",
            "receipt_id": do["receipt_id"],
            "allocated_net": 50.0,
            "allocated_base": 0,
            "allocated_vat": 0,
        }
    )
    matched = service.history_detail_payload(do["receipt_id"])
    assert matched["tax_invoice_matched"] is True


def test_change_receipt_doc_type_removed():
    assert not hasattr(service, "change_receipt_doc_type")
    assert not hasattr(db, "patch_receipt_doc_type")


def test_history_search_finds_waiting_tax(memory):
    _confirmed(memory, doc_type="delivery_note", vendor_billno="GR26120125")
    _confirmed(memory, doc_type="tax_invoice", vendor_billno="OTHER")
    page = db.list_history_page(page=1, page_size=30, q="รอใบกำกับ")
    assert page["total"] >= 1
    assert all(r["doc_type"] == "delivery_note" for r in page["receipts"])


def test_ui_has_no_doc_type_toggle_controls():
    from src.hq_receive.ui import _HTML

    assert 'id="hdToPendingTax"' not in _HTML
    assert 'id="hdToTaxInvoice"' not in _HTML
    assert "changeHistDocType" not in _HTML
    assert "/doc-type" not in _HTML
    assert "histDisplayStatus" in _HTML
    assert "รอใบกำกับภาษี" in _HTML
    assert "จับคู่ใบกำกับได้ที่แท็บรอจัดการ" in _HTML
