"""KCWN / 7KCWN claim detail + print sheet (read-only, return-slip layout)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.hq_receive import db, db_v2, service
from src.hq_receive.sheets.claim import (
    claim_cost_summary,
    document_title,
    reason_text,
    render_claim_sheet,
)
from src.hq_receive.ui import page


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
    db._MEMORY_CLAIMS.clear()
    yield db
    db._MEMORY.clear()
    db._MEMORY_CLAIMS.clear()


def _claim(**overrides):
    row = {
        "claim_id": "cl-print-1",
        "receipt_id": "r-print-1",
        "source_pimas_billno": "BN691200001",
        "wn_billno": "7KCWN6912-001",
        "vendor_acctno": "V001",
        "vendor_name": "บริษัททดสอบ",
        "is_vat": True,
        "status": "open",
        "reason": "สินค้าชำรุดเคลม",
        "lines": [
            {
                "line_no": 10,
                "bcode": "ABC",
                "descr": "ลูกปืน",
                "qty_claimed": 2,
                "qty_received": 0,
                "unit_cost": 500,
                "ui": "ชิ้น",
            }
        ],
        "created_by": "tester",
        "created_at": "2026-12-08T10:00:00+07:00",
    }
    row.update(overrides)
    return row


def test_document_title_and_reason():
    assert document_title({}) == "ใบส่งเคลมสินค้า"
    assert reason_text(_claim()) == "สินค้าชำรุดเคลม"
    assert reason_text({"reason": ""}) == "เคลมสินค้า"


def test_cost_summary_reference_only():
    s = claim_cost_summary(_claim())
    assert float(s["cost_before"]) == 1000
    assert float(s["cost_tax"]) == 70
    assert float(s["cost_after"]) == 1070


def test_render_sheet_claim_fields():
    html = render_claim_sheet(
        _claim(),
        source_receipt={
            "pimas_billno": "BN691200001",
            "vendor_bill_date": "2026-12-01",
        },
    )
    assert "ใบส่งเคลมสินค้า" in html
    assert "ใบส่งคืนสินค้า" not in html
    assert "เหตุผลการเคลม" in html
    assert "สินค้าชำรุดเคลม" in html
    assert "เจ้าหนี้" in html
    assert "บริษัททดสอบ" in html
    assert "7KCWN6912-001" in html
    assert "BN691200001" in html
    assert "ABC" in html
    assert "tester" not in html
    assert "window.print" in html
    assert "ผู้ออกเอกสาร" in html
    assert "ผู้ส่งเคลม" in html
    assert "ผู้รับเคลม" in html
    assert "ผู้ส่งคืนสินค้า" not in html
    assert "ผู้รับคืนสินค้า" not in html
    assert "วิธีส่งคืนสินค้า" not in html
    assert "ยอดเจ้าหนี้ (ไม่กระทบ)" in html
    # Unmapped created_by → blank for handwriting (not LINE profile).
    assert '<span>ชื่อ</span><span class="line"></span>' in html
    assert "8 ธ.ค. 2569" in html


def test_render_sheet_uses_legal_name_not_line_profile():
    html = render_claim_sheet(_claim(created_by="อุ๋มอิ๋ม💕"))
    assert "อุ๋มอิ๋ม" not in html
    assert "💕" not in html
    assert '<span>ชื่อ</span><span class="line">ญดาพร นิมวรรณ์</span>' in html


def test_render_sheet_autoprint_optional():
    with_print = render_claim_sheet(_claim(), autoprint=True)
    preview = render_claim_sheet(_claim(), autoprint=False)
    assert "window.print" in with_print
    assert "window.print" not in preview
    assert "ใบส่งเคลมสินค้า" in preview


def test_detail_and_print_are_read_only(memory, monkeypatch):
    saved = db.save_claim(_claim(claim_id="cl-ro-1"))
    cid = saved["claim_id"]
    detail = service.claim_detail_payload(cid)
    assert detail["document_title"] == "ใบส่งเคลมสินค้า"
    assert detail["claim"]["wn_billno"] == "7KCWN6912-001"
    assert "/print/claim/" in detail["print_path"]

    monkeypatch.setattr(
        service,
        "receive_claim_goods",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not write")),
    )
    monkeypatch.setattr(
        service,
        "fill_vendor_claim_dn",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not write")),
    )
    html = service.print_claim_html(cid)
    assert "7KCWN6912-001" in html
    again = db.get_claim(cid)
    assert again["status"] == "open"
    assert float(again["lines"][0]["qty_received"]) == 0


def test_print_uses_pimas_sale_when_created_by_is_support_backfill(memory, monkeypatch):
    saved = db.save_claim(
        _claim(claim_id="cl-bf-1", wn_billno="7KCWN6912-002", created_by="support-backfill")
    )
    monkeypatch.setattr(
        "src.hq_receive.writers.credit_note_pimas.fetch_pimas_sale",
        lambda billno: "เมย์" if billno == "7KCWN6912-002" else "",
    )
    html = service.print_claim_html(saved["claim_id"])
    assert "support-backfill" not in html
    assert "เมย์" not in html
    assert "ปิยะนุช นันตาบุตร" in html
    again = db.get_claim(saved["claim_id"])
    assert again["created_by"] == "support-backfill"


def test_ui_queue_and_history_have_claim_view_print_controls():
    html = page(user_name="tester", write_enabled=True)
    for needle in (
        "data-claim-view",
        "data-claim-print",
        "ดูรายละเอียด",
        "/print/claim/",
        "openClaimDocModal",
        "claimPrintUrl",
        "wireClaimViewPrint",
        "เอกสารใบส่งเคลมสินค้า",
        "renderReturnHistory",
    ):
        assert needle in html
    # Queue action HTML: view only — print lives on the detail modal / history.
    queue_btns = html.split("function queueActionButtonsHtml", 1)[1].split(
        "function queueExpandPanelHtml", 1
    )[0]
    assert "data-claim-view" in queue_btns
    assert "data-claim-print" not in queue_btns
    assert "wireClaimViewPrint" in html.split("function wireQueueRowActions", 1)[1].split(
        "async function loadHistory", 1
    )[0]
    hist_js = html.split("function renderReturnHistory", 1)[1].split(
        "function retUnitCost", 1
    )[0]
    assert "data-claim-view" in hist_js
    assert "data-claim-print" in hist_js
    assert "พิมพ์เอกสาร" in hist_js
