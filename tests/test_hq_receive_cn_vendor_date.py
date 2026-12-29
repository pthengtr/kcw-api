"""Vendor credit-note dates: พ.ศ. keyed years must store as ค.ศ., same as tax invoices."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.hq_receive import db, db_v2, service
from src.hq_receive.guards import HqReceiveError
from src.hq_receive.rules import normalize_keyed_ce_date
from src.hq_receive.sheets.credit_note import render_credit_note_sheet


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
    db._MEMORY.clear()
    db._MEMORY_CREDIT_NOTES.clear()
    yield db
    db._MEMORY.clear()
    db._MEMORY_CREDIT_NOTES.clear()


def _awaiting(**overrides):
    row = {
        "credit_note_id": "cn-date-1",
        "receipt_id": "r-date-1",
        "source_pimas_billno": "BN691200015",
        "cn_billno": "7KCCN6912-015",
        "vendor_acctno": "7PB",
        "vendor_name": "บริษัททดสอบ",
        "is_vat": True,
        "status": "awaiting_vendor_doc",
        "beforetax": -2400,
        "tax": -168,
        "aftertax": -2568,
        "kind": "shortfall",
        "lines": [
            {
                "line_no": 10,
                "bcode": "ABC",
                "descr": "ลูกปืน",
                "qty": 2,
                "cost": 1200,
                "amount": 2400,
                "ui": "ชิ้น",
            }
        ],
        "created_by": "tester",
        "created_at": "2026-12-29T14:16:00+07:00",
    }
    row.update(overrides)
    return row


def test_normalize_buddhist_year_matches_tax_invoice_rule():
    assert (
        normalize_keyed_ce_date(
            "2569-09-29", error_code="bad_vendor_cn_date", error_label="วันที่ใบลดหนี้"
        )
        == "2026-09-29"
    )
    assert (
        normalize_keyed_ce_date(
            "2026-09-29", error_code="bad_vendor_cn_date", error_label="วันที่ใบลดหนี้"
        )
        == "2026-09-29"
    )
    assert (
        normalize_keyed_ce_date(
            None, error_code="bad_vendor_cn_date", error_label="วันที่ใบลดหนี้"
        )
        is None
    )


def test_normalize_dmy_buddhist_and_ce_years():
    assert (
        normalize_keyed_ce_date(
            "29/09/2569", error_code="bad_vendor_cn_date", error_label="วันที่ใบลดหนี้"
        )
        == "2026-09-29"
    )
    assert (
        normalize_keyed_ce_date(
            "29/09/2026", error_code="bad_vendor_cn_date", error_label="วันที่ใบลดหนี้"
        )
        == "2026-09-29"
    )


@pytest.mark.parametrize("bad", ["0069-09-29", "2026-13-01", "2079-12-31", "3112-09-29"])
def test_impossible_vendor_cn_date_is_refused(bad):
    with pytest.raises(HqReceiveError) as ei:
        normalize_keyed_ce_date(
            bad, error_code="bad_vendor_cn_date", error_label="วันที่ใบลดหนี้"
        )
    assert ei.value.code == "bad_vendor_cn_date"


def test_fill_vendor_cn_converts_buddhist_year_before_save(memory):
    saved = db.save_credit_note(_awaiting())
    out = service.fill_vendor_credit_note(
        saved["credit_note_id"],
        vendor_cn_no="-202609/00087",
        vendor_cn_date="2569-09-29",
        actor="tester",
    )
    cn = out["credit_note"]
    assert cn["vendor_cn_date"] == "2026-09-29"
    assert cn["vendor_cn_no"] == "-202609/00087"
    assert float(cn["beforetax"]) == -2400
    assert float(cn["tax"]) == -168
    assert float(cn["aftertax"]) == -2568
    html = render_credit_note_sheet(cn)
    assert "วันที่ใบลดหนี้เจ้าหนี้" in html
    assert "29 ก.ย. 2569" in html
    assert "3112" not in html


def test_fill_vendor_cn_keeps_ce_date(memory):
    saved = db.save_credit_note(_awaiting(credit_note_id="cn-date-2", source_pimas_billno="BN2"))
    out = service.fill_vendor_credit_note(
        saved["credit_note_id"],
        vendor_cn_no="CN-CE-1",
        vendor_cn_date="2026-09-29",
        actor="tester",
    )
    assert out["credit_note"]["vendor_cn_date"] == "2026-09-29"


def test_fill_vendor_cn_refuses_bad_date_without_completing(memory):
    saved = db.save_credit_note(_awaiting(credit_note_id="cn-date-3", source_pimas_billno="BN3"))
    with pytest.raises(HqReceiveError) as ei:
        service.fill_vendor_credit_note(
            saved["credit_note_id"],
            vendor_cn_no="CN-BAD",
            vendor_cn_date="3112-09-29",
            actor="tester",
        )
    assert ei.value.code == "bad_vendor_cn_date"
    again = db.get_credit_note(saved["credit_note_id"])
    assert again["status"] == "awaiting_vendor_doc"
    assert not again.get("vendor_cn_no")
