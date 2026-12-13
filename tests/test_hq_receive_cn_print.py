"""KCCN / 7KCCN detail + print sheet (read-only, CNTAD-like creditor layout)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.hq_receive import db, db_v2, service
from src.hq_receive.guards import HqReceiveError
from src.hq_receive.sheets.credit_note import (
    credit_note_summary,
    document_issuer_name,
    document_title,
    is_internal_document,
    is_system_document_actor,
    render_credit_note_sheet,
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
    db._MEMORY_CREDIT_NOTES.clear()
    yield db
    db._MEMORY.clear()
    db._MEMORY_CREDIT_NOTES.clear()


def _cn(**overrides):
    row = {
        "credit_note_id": "cn-print-1",
        "receipt_id": "r-print-1",
        "source_pimas_billno": "BN691200001",
        "cn_billno": "7KCCN6912-001",
        "vendor_acctno": "V001",
        "vendor_name": "บริษัททดสอบ",
        "is_vat": True,
        "status": "awaiting_vendor_doc",
        "beforetax": -1000,
        "tax": -70,
        "aftertax": -1070,
        "kind": "return",
        "reason": "สินค้าชำรุด",
        "lines": [
            {
                "line_no": 10,
                "bcode": "ABC",
                "descr": "ลูกปืน",
                "qty": 2,
                "cost": 500,
                "amount": 1000,
                "ui": "ชิ้น",
            }
        ],
        "created_by": "tester",
        "created_at": "2026-12-08T10:00:00+07:00",
    }
    row.update(overrides)
    return row


def test_document_titles_by_kind():
    assert document_title({"kind": "return"}) == "ใบส่งคืนสินค้า / ใบลดหนี้"
    assert document_title({"kind": "shortfall"}) == "ใบแจ้งลดหนี้"
    assert document_title({}) == "ใบแจ้งลดหนี้"


def test_document_issuer_hides_system_actors_prefers_sale():
    assert is_system_document_actor("support-backfill")
    assert is_system_document_actor("support-remediate")
    assert not is_system_document_actor("เมย์")
    assert document_issuer_name({"created_by": "support-backfill"}) == ""
    # Nick / SALE / LINE display → employee first–last only (no nick, no emoji).
    assert document_issuer_name({"created_by": "support-backfill", "sale": "เมย์"}) == (
        "ปิยะนุช นันตาบุตร"
    )
    assert document_issuer_name({"created_by": "อุ๋มอิ๋ม💕"}) == "ญดาพร นิมวรรณ์"
    # Unmapped overlay actor blanks — do not attribute SALE of someone else.
    assert document_issuer_name({"created_by": "tester", "sale": "เมย์"}) == ""
    assert document_issuer_name({"created_by": "tester"}) == ""
    # Snapshotted issuer_label with nick still prints legal name only.
    assert document_issuer_name({"issuer_label": "ปิยะนุช นันตาบุตร (เมย์)"}) == (
        "ปิยะนุช นันตาบุตร"
    )


def test_internal_document_only_for_awaiting_7kccn():
    assert is_internal_document(_cn()) is True
    assert is_internal_document(_cn(status="completed")) is False
    assert is_internal_document(_cn(cn_billno="KCCN6912-001", is_vat=False, status="completed")) is False


def test_summary_return_uses_source_receipt():
    cn = _cn(kind="return", beforetax=-200, tax=-14, aftertax=-214)
    receipt = {"beforetax": 1000, "net": 1070, "vat": 70}
    s = credit_note_summary(cn, source_receipt=receipt)
    assert float(s["original_before"]) == 1000
    assert float(s["correct_before"]) == 800
    assert float(s["credit_before"]) == 200
    assert float(s["credit_after"]) == 214


def test_summary_shortfall_adds_cn_onto_posted_bn():
    cn = _cn(kind="shortfall", beforetax=-100, tax=-7, aftertax=-107)
    receipt = {"subtotal": 900, "net": 963, "vat": 63}
    s = credit_note_summary(cn, source_receipt=receipt)
    assert float(s["correct_before"]) == 900
    assert float(s["original_before"]) == 1000
    assert float(s["credit_before"]) == 100


def test_render_sheet_return_internal_and_creditor_fields():
    html = render_credit_note_sheet(
        _cn(),
        source_receipt={
            "pimas_billno": "BN691200001",
            "vendor_bill_date": "2026-12-01",
            "beforetax": 5000,
            "net": 5350,
            "vat": 350,
        },
    )
    assert "ใบส่งคืนสินค้า / ใบลดหนี้" in html
    assert "เอกสารภายใน — รอเอกสารจากเจ้าหนี้" in html
    assert "เจ้าหนี้" in html
    assert "บริษัททดสอบ" in html
    assert "7KCCN6912-001" in html
    assert "BN691200001" in html
    assert "สินค้าชำรุด" in html
    assert "ABC" in html
    # Unmapped created_by → blank name line (handwrite), not LINE profile text.
    assert "tester" not in html
    assert "window.print" in html
    # Return footer: method + cert + three wet-sign roles.
    assert "วิธีส่งคืนสินค้า" in html
    assert "ขนส่ง (ระบุชื่อขนส่ง)" in html
    assert "เซลล์มารับเอง" in html
    assert "วันที่ส่งคืน" in html
    assert "ได้รับสินค้าคืนถูกต้องและครบถ้วน" in html
    assert "ผู้ออกเอกสาร" in html
    assert "ผู้ส่งคืนสินค้า" in html
    assert "ผู้รับคืนสินค้า" in html
    assert "ผู้อนุมัติเอกสาร" not in html
    assert "ผู้รับเอกสาร" not in html
    # Issuer name blank when unmapped; document date still auto-filled.
    assert '<span>ชื่อ</span><span class="line"></span>' in html
    assert "8 ธ.ค. 2569" in html  # created_at → thai date on ผู้ออกเอกสาร


def test_render_sheet_return_method_marks_carrier_when_set():
    html = render_credit_note_sheet(
        _cn(
            return_method="carrier",
            carrier_name="Kerry",
            return_date="2026-12-09",
        )
    )
    assert "☑ ขนส่ง (ระบุชื่อขนส่ง)" in html
    assert "Kerry" in html
    assert "☐ เซลล์มารับเอง" in html
    assert "9 ธ.ค. 2569" in html


def test_render_sheet_blanks_support_backfill_unless_sale():
    blank = render_credit_note_sheet(_cn(created_by="support-backfill"))
    assert "support-backfill" not in blank
    # First signature (ผู้ออกเอกสาร) has an empty name line.
    assert '<span>ชื่อ</span><span class="line"></span>' in blank

    with_sale = render_credit_note_sheet(
        _cn(created_by="support-backfill", sale="เมย์")
    )
    assert "support-backfill" not in with_sale
    assert "เมย์" not in with_sale
    assert '<span>ชื่อ</span><span class="line">ปิยะนุช นันตาบุตร</span>' in with_sale


def test_render_sheet_uses_legal_name_from_line_display():
    html = render_credit_note_sheet(_cn(created_by="อุ๋มอิ๋ม💕"))
    assert "อุ๋มอิ๋ม" not in html
    assert "💕" not in html
    assert '<span>ชื่อ</span><span class="line">ญดาพร นิมวรรณ์</span>' in html


def test_render_sheet_shortfall_title_no_internal_when_completed():
    html = render_credit_note_sheet(
        _cn(
            kind="shortfall",
            status="completed",
            cn_billno="KCCN6912-009",
            is_vat=False,
            beforetax=-50,
            tax=0,
            aftertax=-50,
            reason="",
        )
    )
    assert "ใบแจ้งลดหนี้" in html
    assert "เอกสารภายใน" not in html
    assert "สินค้ามาไม่ครบตามบิล" in html
    # Shortfall keeps the older approval/recipient labels (no return method footer).
    assert "วิธีส่งคืนสินค้า" not in html
    assert "ผู้อนุมัติเอกสาร" in html
    assert "ผู้รับเอกสาร" in html
    assert "ผู้ส่งคืนสินค้า" not in html


def test_detail_and_print_are_read_only(memory, monkeypatch):
    saved = db.save_credit_note(_cn(credit_note_id="cn-ro-1"))
    cid = saved["credit_note_id"]
    detail = service.credit_note_detail_payload(cid)
    assert detail["document_title"] == "ใบส่งคืนสินค้า / ใบลดหนี้"
    assert detail["internal_document"] is True
    assert detail["credit_note"]["cn_billno"] == "7KCCN6912-001"
    assert "/print/credit-note/" in detail["print_path"]

    # Print must not call vendor-doc stamping / completion.
    monkeypatch.setattr(
        service,
        "fill_vendor_credit_note",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not write")),
    )
    html = service.print_credit_note_html(cid)
    assert "7KCCN6912-001" in html
    # Status unchanged after print.
    again = db.get_credit_note(cid)
    assert again["status"] == "awaiting_vendor_doc"


def test_print_uses_pimas_sale_when_created_by_is_support_backfill(memory, monkeypatch):
    saved = db.save_credit_note(
        _cn(credit_note_id="cn-bf-1", cn_billno="7KCCN6912-002", created_by="support-backfill")
    )
    monkeypatch.setattr(
        "src.hq_receive.writers.credit_note_pimas.fetch_pimas_sale",
        lambda billno: "เมย์" if billno == "7KCCN6912-002" else "",
    )
    html = service.print_credit_note_html(saved["credit_note_id"])
    assert "support-backfill" not in html
    assert "เมย์" not in html
    assert "ปิยะนุช นันตาบุตร" in html
    # Audit history on the overlay row stays unchanged.
    again = db.get_credit_note(saved["credit_note_id"])
    assert again["created_by"] == "support-backfill"


def test_ui_queue_has_cn_view_and_print_controls():
    html = page(user_name="tester", write_enabled=True)
    for needle in (
        "data-cn-view",
        "ดูรายละเอียด",
        "/print/credit-note/",
        "openCnDocModal",
        "cnDocDlg",
        "cnDocPrint",
        "autoprint=0",
        "renderReturnHistory",
    ):
        assert needle in html
    # Queue (รอจัดการ): view only — print is only on the detail modal.
    assert 'id="cnDocPrint"' in html
    assert html.count("data-cn-view") >= 3
    queue_js = html.split("function wireQueueRowActions", 1)[1].split("async function loadHistory", 1)[0]
    assert "data-cn-print" not in queue_js
    assert "พิมพ์เอกสาร" not in queue_js
    # Inline/side detail helpers were replaced by the full-sheet modal.
    assert "toggleCnDetail" not in html
    assert "renderCnDetailHtml" not in html


def test_render_sheet_autoprint_optional():
    with_print = render_credit_note_sheet(_cn(), autoprint=True)
    preview = render_credit_note_sheet(_cn(), autoprint=False)
    assert "window.print" in with_print
    assert "window.print" not in preview
    assert "ใบส่งคืนสินค้า / ใบลดหนี้" in preview


def test_save_credit_note_raises_when_supabase_insert_fails(memory, monkeypatch):
    """Persistence must not silently fall back to process memory (queue would empty on restart)."""
    monkeypatch.setattr(db, "_use_memory", lambda: False)

    class _Boom:
        def insert(self, *_a, **_k):
            raise RuntimeError("column kind does not exist")

        def execute(self):
            raise RuntimeError("column kind does not exist")

    monkeypatch.setattr(db, "get_hq_receive_supabase_client", lambda: object())
    monkeypatch.setattr(db, "_table", lambda *_a, **_k: _Boom())
    with pytest.raises(HqReceiveError) as ei:
        db.save_credit_note(_cn(credit_note_id="cn-persist-fail"))
    assert ei.value.code == "credit_note_persist"
