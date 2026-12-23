"""Post-confirm warranty claim: KCWN/7KCWN out, KCDN/7KCDN in, overlay open qty."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest

from src.hq_receive import db, db_v2, service
from src.hq_receive.docno import dn_prefix, format_dn, format_wn, wn_prefix
from src.hq_receive.guards import HqReceiveError
from src.hq_receive.ui import page
from src.hq_receive.writers.claim_pimas import plan_claim_receive, plan_goods_claim

BILLNO = "BN69121999"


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
    from src.hq_receive.writers import claim_pimas as cl
    from src.hq_receive.writers import credit_note_pimas as cn

    monkeypatch.setattr(cl, "get_hq_receive_settings", lambda: cfg)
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
        "vendor_acctno": "7SSY",
        "vendor_name": "เอสเอสवाई",
        "vendor_billno": "INV-CLM-1",
        "vendor_bill_date": "2026-12-08",
        "receive_date": "2026-12-08",
        "vat_mode": "inclusive",
        "doc_type": "tax_invoice",
        "tax": 19.95,
        "bill_net": 305.0,
        "lines": [
            {
                "bcode": "21024441",
                "descr": "แบตเตอรี่",
                "ui": "หน่วย",
                "bill_qty": 2,
                "received_qty": 2,
                "entry_mode": "total",
                "line_total": 305.0,
                "unit_cost_4dp": 142.5234,
                "iclow_id": 101,
                "po_docno": "PO-C1",
            },
            {
                "bcode": "OTHER2",
                "descr": "อื่น",
                "ui": "ชิ้น",
                "bill_qty": 1,
                "received_qty": 1,
                "entry_mode": "price",
                "bill_price": 107.0,
                "unit_cost_4dp": 100.0,
            },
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


def test_docno_wn_dn_prefixes():
    assert wn_prefix(is_vat=False, when=date(2026, 11, 7)) == "KCWN6911-"
    assert wn_prefix(is_vat=True, when=date(2026, 11, 7)) == "7KCWN6911-"
    assert format_wn(3, is_vat=False, when=date(2026, 11, 7)) == "KCWN6911-003"
    assert dn_prefix(is_vat=True, when=date(2026, 12, 1)) == "7KCDN6912-"
    assert format_dn(4, is_vat=False, when=date(2026, 12, 1)) == "KCDN6912-004"


def test_plan_goods_claim_zero_ap_and_cost():
    receipt = {"vendor_acctno": "7SSY", "vendor_name": "V", "tax": 7, "lines": []}
    lines = [
        {
            "line_no": 10,
            "bcode": "21024441",
            "descr": "แบต",
            "qty": 1,
            "cost": 142.5234,
            "amount": 0.0,
            "ui": "หน่วย",
        }
    ]
    plan = plan_goods_claim(
        receipt, source_billno=BILLNO, lines=lines, reason="น้ำมันรั่ว"
    )
    assert plan["kind"] == "claim"
    assert plan["beforetax"] == 0.0
    assert plan["aftertax"] == 0.0
    assert plan["bookno"] == "3"
    assert plan["billtype"] == "2"
    assert plan["qty_sign"] == -1
    assert plan["prefix"].startswith("7KCWN")
    assert "เคลม" in plan["remark_detail"]
    with pytest.raises(HqReceiveError) as e:
        plan_goods_claim(receipt, source_billno=BILLNO, lines=lines, reason="  ")
    assert e.value.code == "claim_reason"


def test_history_detail_claimable(memory):
    old = _confirmed(memory)
    detail = service.history_detail_payload(old["receipt_id"])
    assert detail["can_claim"] is True
    by_bcode = {ln["bcode"]: ln for ln in detail["lines"]}
    assert by_bcode["21024441"]["claimable_qty"] == 2
    assert by_bcode["21024441"]["claimed_qty"] == 0
    assert by_bcode["21024441"]["claim_open_qty"] == 0


def test_claim_goods_dry_run_and_guards(memory):
    old = _confirmed(memory)
    rid = old["receipt_id"]
    line_no = next(ln["line_no"] for ln in old["lines"] if ln["bcode"] == "21024441")
    out = service.claim_goods(
        rid,
        {"lines": [{"line_no": line_no, "qty": 1}], "reason": "น้ำมันรั่ว"},
        actor="tester",
    )
    assert out["write"]["dry_run"] is True
    assert out["write"]["claim"]["kind"] == "claim"
    assert out["write"]["claim"]["aftertax"] == 0.0
    with pytest.raises(HqReceiveError) as e:
        service.claim_goods(
            rid,
            {"lines": [{"line_no": line_no, "qty": 99}], "reason": "มากเกินไป"},
            actor="tester",
        )
    assert e.value.code == "claim_over"


def test_claim_and_return_share_availability(memory, monkeypatch):
    """Claimed qty reduces returnable; return qty reduces claimable."""
    old = _confirmed(memory)
    rid = old["receipt_id"]
    line_no = next(ln["line_no"] for ln in old["lines"] if ln["bcode"] == "21024441")

    # Simulate a persisted claim without PARTS9 write.
    monkeypatch.setattr(
        service,
        "post_goods_claim",
        lambda receipt, lines, reason, operator: {
            "status": "claimed",
            "dry_run": False,
            "wn_billno": "7KCWN6912-001",
            "claim": {
                "kind": "claim",
                "is_vat": True,
                "wn_billno": "7KCWN6912-001",
                "lines": lines,
                "beforetax": 0,
                "tax": 0,
                "aftertax": 0,
            },
            "source_pimas_billno": BILLNO,
            "write_enabled": True,
        },
    )
    out = service.claim_goods(
        rid,
        {"lines": [{"line_no": line_no, "qty": 1}], "reason": "ชำรุด"},
        actor="tester",
    )
    assert out["claim"]["wn_billno"] == "7KCWN6912-001"
    detail = service.history_detail_payload(rid)
    by = {ln["bcode"]: ln for ln in detail["lines"]}
    assert by["21024441"]["claimed_qty"] == 1
    assert by["21024441"]["claim_open_qty"] == 1
    assert by["21024441"]["returnable_qty"] == 1
    assert detail["can_return"] is True

    with pytest.raises(HqReceiveError) as e:
        service.return_goods(
            rid,
            {
                "lines": [{"line_no": line_no, "qty": 2}],
                "reason": "คืนเกินหลังเคลม",
            },
            actor="tester",
        )
    assert e.value.code == "return_over"


def test_receive_claim_same_sku_and_close(memory, monkeypatch):
    old = _confirmed(memory)
    rid = old["receipt_id"]
    line_no = next(ln["line_no"] for ln in old["lines"] if ln["bcode"] == "21024441")
    monkeypatch.setattr(
        service,
        "post_goods_claim",
        lambda receipt, lines, reason, operator: {
            "status": "claimed",
            "dry_run": False,
            "wn_billno": "7KCWN6912-002",
            "claim": {
                "kind": "claim",
                "is_vat": True,
                "wn_billno": "7KCWN6912-002",
                "lines": lines,
            },
            "source_pimas_billno": BILLNO,
            "write_enabled": True,
        },
    )
    claimed = service.claim_goods(
        rid,
        {"lines": [{"line_no": line_no, "qty": 2}], "reason": "ชำรุด"},
        actor="tester",
    )
    cid = claimed["claim"]["claim_id"]

    monkeypatch.setattr(
        service,
        "post_claim_receive",
        lambda claim, lines, operator: {
            "status": "received",
            "dry_run": False,
            "dn_billno": "7KCDN6912-001",
            "receive": {"kind": "claim_receive", "dn_billno": "7KCDN6912-001", "lines": lines},
            "wn_billno": "7KCWN6912-002",
            "write_enabled": True,
        },
    )
    with pytest.raises(HqReceiveError) as e:
        service.receive_claim_goods(
            cid,
            {"lines": [{"line_no": line_no, "qty": 1, "bcode": "WRONG"}]},
            actor="tester",
        )
    assert e.value.code == "claim_sku"

    out = service.receive_claim_goods(
        cid,
        {"lines": [{"line_no": line_no, "qty": 2, "bcode": "21024441"}]},
        actor="tester",
    )
    assert out["dn_billno"] == "7KCDN6912-001"
    assert out["claim"]["status"] == "closed"
    assert float(out["claim"]["lines"][0]["qty_received"]) == 2
    assert out["receipt_id"]
    assert out["sticker_lines"] == [
        {"bcode": "21024441", "qty": 2, "descr": "แบตเตอรี่"}
    ]
    assert out["claim"]["receives"][0]["receipt_id"] == out["receipt_id"]
    putaway_rcpt = memory.get_receipt(out["receipt_id"])
    assert putaway_rcpt["doc_type"] == "claim_receive"
    assert putaway_rcpt["status"] == "confirmed"
    assert putaway_rcpt["pimas_billno"] == "7KCDN6912-001"

    detail = service.history_detail_payload(rid)
    by = {ln["bcode"]: ln for ln in detail["lines"]}
    assert by["21024441"]["claim_open_qty"] == 0
    assert by["21024441"]["claimed_qty"] == 2
    assert by["21024441"]["returnable_qty"] == 0
    # OTHER2 still claimable on the bill
    assert by["OTHER2"]["returnable_qty"] == 1
    assert detail["can_claim"] is True


def test_fill_vendor_claim_dn_overlay(memory, monkeypatch):
    old = _confirmed(memory)
    rid = old["receipt_id"]
    line_no = next(ln["line_no"] for ln in old["lines"] if ln["bcode"] == "21024441")
    monkeypatch.setattr(
        service,
        "post_goods_claim",
        lambda receipt, lines, reason, operator: {
            "status": "claimed",
            "dry_run": False,
            "wn_billno": "7KCWN6912-009",
            "claim": {"kind": "claim", "is_vat": True, "lines": lines},
            "source_pimas_billno": BILLNO,
            "write_enabled": True,
        },
    )
    claimed = service.claim_goods(
        rid,
        {"lines": [{"line_no": line_no, "qty": 1}], "reason": "ชำรุด"},
        actor="tester",
    )
    cid = claimed["claim"]["claim_id"]
    monkeypatch.setattr(
        service,
        "post_claim_receive",
        lambda claim, lines, operator: {
            "status": "received",
            "dry_run": False,
            "dn_billno": "7KCDN6912-009",
            "receive": {"kind": "claim_receive", "dn_billno": "7KCDN6912-009", "lines": lines},
            "wn_billno": "7KCWN6912-009",
            "write_enabled": True,
        },
    )
    recv = service.receive_claim_goods(
        cid,
        {"lines": [{"line_no": line_no, "qty": 1, "bcode": "21024441"}]},
        actor="tester",
    )
    putaway_rid = recv["receipt_id"]
    stamped: dict[str, Any] = {}

    def _fake_stamp(conn, **kwargs):
        stamped.update(kwargs)
        return "DN-VENDOR-88"

    monkeypatch.setattr(service, "stamp_vendor_dn_doc", _fake_stamp)
    cfg = SimpleNamespace(
        write_enabled=True,
        hq_receive_require_supabase=False,
        hq_receive_period_lock_through="",
    )
    monkeypatch.setattr(service, "get_hq_receive_settings", lambda: cfg)

    class _Begin:
        def __enter__(self):
            return object()

        def __exit__(self, *args):
            return False

    class _Eng:
        def begin(self):
            return _Begin()

    monkeypatch.setattr(service, "writer_engine_for_branch", lambda *_a, **_k: _Eng())

    out = service.fill_vendor_claim_dn(
        cid,
        dn_billno="7KCDN6912-009",
        vendor_dn_no="DN-VENDOR-88",
        vendor_dn_date="2026-12-15",
        actor="tester",
    )
    assert out["pimas_billno"] == "DN-VENDOR-88"
    assert out["claim"]["receives"][0]["vendor_dn_no"] == "DN-VENDOR-88"
    assert out["receipt_id"] == putaway_rid
    assert stamped["dn_billno"] == "7KCDN6912-009"
    assert stamped["vendor_acctno"] == "7SSY"
    labeled = memory.get_receipt(putaway_rid)
    assert labeled["vendor_billno"] == "DN-VENDOR-88"
    assert labeled["pimas_billno"] == "DN-VENDOR-88"
    assert labeled["kcw_billno"] == "7KCDN6912-009"
    with pytest.raises(HqReceiveError) as e:
        service.fill_vendor_claim_dn(
            cid,
            dn_billno="7KCDN6912-009",
            vendor_dn_no="AGAIN",
            vendor_dn_date=None,
            actor="tester",
        )
    assert e.value.code == "dn_already_completed"


def test_plan_claim_receive_zero_ap():
    lines = [{"line_no": 10, "bcode": "21024441", "qty": 1, "cost": 100.0}]
    vat_claim = {
        "vendor_acctno": "7SSY",
        "vendor_name": "V",
        "is_vat": True,
        "source_pimas_billno": BILLNO,
        "wn_billno": "7KCWN6912-001",
        "reason": "ชำรุด",
    }
    plan = plan_claim_receive(vat_claim, lines=lines)
    assert plan["kind"] == "claim_receive"
    assert plan["beforetax"] == 0.0
    assert plan["bookno"] == "3"  # VAT 7KCDN → สมุด 3
    assert plan["billtype"] == "3"
    assert plan["qty_sign"] == 1
    assert plan["prefix"].startswith("7KCDN")

    nonvat_claim = {
        **vat_claim,
        "is_vat": False,
        "wn_billno": "KCWN6912-001",
    }
    plan_nv = plan_claim_receive(nonvat_claim, lines=lines)
    assert plan_nv["bookno"] == "6"  # Non-VAT KCDN → สมุด 6
    assert plan_nv["prefix"].startswith("KCDN")
    assert not plan_nv["prefix"].startswith("7KCDN")


def test_claim_receive_partial_creates_putaway_receipt_per_round(memory, monkeypatch):
    """Each claim-receive round gets its own barcode/putaway receipt with that round's qty."""
    old = _confirmed(memory)
    rid = old["receipt_id"]
    line_no = next(ln["line_no"] for ln in old["lines"] if ln["bcode"] == "21024441")
    monkeypatch.setattr(
        service,
        "post_goods_claim",
        lambda receipt, lines, reason, operator: {
            "status": "claimed",
            "dry_run": False,
            "wn_billno": "7KCWN6912-010",
            "claim": {"kind": "claim", "is_vat": True, "lines": lines},
            "source_pimas_billno": BILLNO,
            "write_enabled": True,
        },
    )
    claimed = service.claim_goods(
        rid,
        {"lines": [{"line_no": line_no, "qty": 2}], "reason": "ชำรุด"},
        actor="tester",
    )
    cid = claimed["claim"]["claim_id"]
    dns = {"n": 0}

    def _post(claim, lines, operator):
        dns["n"] += 1
        dn = f"7KCDN6912-01{dns['n']}"
        return {
            "status": "received",
            "dry_run": False,
            "dn_billno": dn,
            "receive": {"kind": "claim_receive", "dn_billno": dn, "lines": lines},
            "wn_billno": "7KCWN6912-010",
            "write_enabled": True,
        }

    monkeypatch.setattr(service, "post_claim_receive", _post)
    first = service.receive_claim_goods(
        cid,
        {"lines": [{"line_no": line_no, "qty": 1, "bcode": "21024441"}]},
        actor="tester",
    )
    assert first["sticker_lines"][0]["qty"] == 1
    assert first["claim"]["status"] == "partial"
    second = service.receive_claim_goods(
        cid,
        {"lines": [{"line_no": line_no, "qty": 1, "bcode": "21024441"}]},
        actor="tester",
    )
    assert second["sticker_lines"][0]["qty"] == 1
    assert second["claim"]["status"] == "closed"
    assert first["receipt_id"] != second["receipt_id"]
    assert len(second["claim"]["receives"]) == 2

    detail = service.history_detail_payload(first["receipt_id"])
    assert detail["is_claim_receive"] is True
    assert detail["can_unlock"] is False
    assert detail["can_return"] is False
    assert detail["can_claim"] is False
    assert detail["status_label"] == "รับของเคลม"

    from src.hq_receive import putaway

    stages = {
        r["receipt_id"]: r["stage"]
        for r in putaway.queue_payload().get("receipts") or []
    }
    assert stages.get(first["receipt_id"]) == "waiting_print"
    assert stages.get(second["receipt_id"]) == "waiting_print"
    pending = {
        r["receipt_id"] for r in service.sticker_pending_payload().get("receipts") or []
    }
    assert first["receipt_id"] in pending and second["receipt_id"] in pending

    with pytest.raises(HqReceiveError) as e:
        service.unlock_receipt(first["receipt_id"], actor="admin", reason="x")
    assert e.value.code == "claim_receive_locked"


def test_ensure_barcode_for_legacy_claim_receive_without_receipt(memory, monkeypatch):
    """Pre-deploy claim receives (no receipt_id) can still open barcode/putaway via ensure."""
    old = _confirmed(memory)
    rid = old["receipt_id"]
    line_no = next(ln["line_no"] for ln in old["lines"] if ln["bcode"] == "21024441")
    monkeypatch.setattr(
        service,
        "post_goods_claim",
        lambda receipt, lines, reason, operator: {
            "status": "claimed",
            "dry_run": False,
            "wn_billno": "7KCWN6912-020",
            "claim": {"kind": "claim", "is_vat": True, "lines": lines},
            "source_pimas_billno": BILLNO,
            "write_enabled": True,
        },
    )
    claimed = service.claim_goods(
        rid,
        {"lines": [{"line_no": line_no, "qty": 1}], "reason": "ชำรุด"},
        actor="tester",
    )
    cid = claimed["claim"]["claim_id"]
    # Simulate legacy receive: qty already applied, no overlay receipt_id.
    legacy = memory.apply_claim_receive(
        cid,
        line_qtys={line_no: 1.0},
        dn_billno="7KCDN6912-020",
        actor="tester",
        receipt_id=None,
    )
    assert legacy["status"] == "closed"
    assert not (legacy["receives"][0] or {}).get("receipt_id")
    qty_before = float(legacy["lines"][0]["qty_received"])

    out = service.ensure_claim_receive_barcode_receipt(
        cid, dn_billno="7KCDN6912-020", actor="tester"
    )
    assert out["created"] is True
    assert out["receipt_id"]
    assert out["sticker_lines"] == [
        {"bcode": "21024441", "qty": 1, "descr": "แบตเตอรี่"}
    ]
    assert out["claim"]["receives"][0]["receipt_id"] == out["receipt_id"]
    assert float(out["claim"]["lines"][0]["qty_received"]) == qty_before
    putaway_rcpt = memory.get_receipt(out["receipt_id"])
    assert putaway_rcpt["doc_type"] == "claim_receive"
    assert putaway_rcpt["status"] == "confirmed"

    again = service.ensure_claim_receive_barcode_receipt(
        cid, dn_billno="7KCDN6912-020", actor="tester"
    )
    assert again["created"] is False
    assert again["receipt_id"] == out["receipt_id"]


def test_ui_mentions_claim_controls():
    html = page(user_name="tester", write_enabled=False, can_unlock=False)
    assert "retModeClaim" in html
    assert "claimRecvDlg" in html
    assert "claimRecvPrintBc" in html
    assert "openClaimReceiveStickers" in html
    assert "ensure-barcode" in html
    assert "พิมพ์บาร์โค้ด" in html
    assert "คืน / เคลม" in html
    assert 'data-qkind="credit_note"' in html
    assert 'data-qkind="claim_open"' in html
    assert 'data-qkind="claim_dn"' in html
    assert "รอเลข DN" in html
    assert "vendor-dn" in html
    assert "data-claim-view" in html
    assert "data-claim-print" in html
    assert "data-claim-bc" in html
    assert "data-claim-dn" in html
    assert "/print/claim/" in html
    assert "openClaimDocModal" in html
    assert "claimCreditDlg" in html
    assert "เปลี่ยนเป็นคืนสินค้า" in html
    assert "/credit-note" in html


def _persist_claim(memory, monkeypatch, *, qty: float, wn: str) -> tuple[dict, int, str]:
    old = _confirmed(memory)
    rid = old["receipt_id"]
    line_no = next(ln["line_no"] for ln in old["lines"] if ln["bcode"] == "21024441")
    monkeypatch.setattr(
        service,
        "post_goods_claim",
        lambda receipt, lines, reason, operator: {
            "status": "claimed",
            "dry_run": False,
            "wn_billno": wn,
            "claim": {
                "kind": "claim",
                "is_vat": True,
                "wn_billno": wn,
                "lines": lines,
            },
            "source_pimas_billno": BILLNO,
            "write_enabled": True,
        },
    )
    claimed = service.claim_goods(
        rid,
        {"lines": [{"line_no": line_no, "qty": qty}], "reason": "ชำรุด"},
        actor="tester",
    )
    return old, line_no, claimed["claim"]["claim_id"]


def test_claim_credit_note_closes_without_freeing_qty(memory, monkeypatch):
    old, line_no, cid = _persist_claim(
        memory, monkeypatch, qty=1, wn="7KCWN6912-030"
    )
    rid = old["receipt_id"]
    posted = {}

    def _post(receipt, lines, reason, wn_billno, operator):
        posted["lines"] = lines
        posted["wn"] = wn_billno
        posted["skip"] = True
        return {
            "status": "credited",
            "dry_run": False,
            "cn_billno": "7KCCN6912-030",
            "credit_note": {
                "kind": "return",
                "is_vat": True,
                "cn_billno": "7KCCN6912-030",
                "status": "awaiting_vendor_doc",
                "beforetax": -142.52,
                "tax": -9.98,
                "aftertax": -152.5,
                "lines": lines,
                "skip_stock": True,
            },
            "source_pimas_billno": BILLNO,
            "skip_stock": True,
            "write_enabled": True,
        }

    monkeypatch.setattr(service, "post_claim_credit_note", _post)
    out = service.credit_claim_goods(
        cid,
        {"lines": [{"line_no": line_no, "qty": 1}], "reason": "บริษัทออกใบลดหนี้"},
        actor="tester",
    )
    assert out["cn_billno"] == "7KCCN6912-030"
    assert out["claim"]["status"] == "closed"
    assert float(out["claim"]["lines"][0]["qty_credited"]) == 1
    assert float(out["claim"]["lines"][0]["qty_received"]) == 0
    assert posted["wn"] == "7KCWN6912-030"
    assert float(posted["lines"][0]["qty"]) == 1
    assert float(posted["lines"][0]["amount"]) > 0
    # Purchase cost, not the claim's possibly blank PARTS9 price.
    assert float(posted["lines"][0]["cost"]) > 0

    detail = service.history_detail_payload(rid)
    by = {ln["bcode"]: ln for ln in detail["lines"]}
    assert by["21024441"]["claim_open_qty"] == 0
    assert by["21024441"]["claimed_qty"] == 0
    assert by["21024441"]["returned_qty"] == 1
    assert by["21024441"]["returnable_qty"] == 1

    with pytest.raises(HqReceiveError) as e:
        service.credit_claim_goods(cid, {"reason": "ซ้ำ"}, actor="tester")
    assert e.value.code == "claim_closed"
    with pytest.raises(HqReceiveError) as e:
        service.receive_claim_goods(
            cid, {"lines": [{"line_no": line_no, "qty": 1}]}, actor="tester"
        )
    assert e.value.code == "claim_closed"


def test_claim_credit_partial_then_receive_rest(memory, monkeypatch):
    old, line_no, cid = _persist_claim(
        memory, monkeypatch, qty=2, wn="7KCWN6912-031"
    )
    monkeypatch.setattr(
        service,
        "post_claim_credit_note",
        lambda receipt, lines, reason, wn_billno, operator: {
            "status": "credited",
            "dry_run": False,
            "cn_billno": "7KCCN6912-031",
            "credit_note": {
                "is_vat": True,
                "status": "awaiting_vendor_doc",
                "beforetax": -1,
                "tax": 0,
                "aftertax": -1,
                "lines": lines,
            },
            "source_pimas_billno": BILLNO,
            "write_enabled": True,
        },
    )
    out = service.credit_claim_goods(
        cid,
        {"lines": [{"line_no": line_no, "qty": 1}], "reason": "ลดหนี้บางส่วน"},
        actor="tester",
    )
    assert out["claim"]["status"] == "partial"
    assert float(out["claim"]["lines"][0]["qty_credited"]) == 1
    detail = service.history_detail_payload(old["receipt_id"])
    by = {ln["bcode"]: ln for ln in detail["lines"]}
    assert by["21024441"]["claim_open_qty"] == 1

    monkeypatch.setattr(
        service,
        "post_claim_receive",
        lambda claim, lines, operator: {
            "status": "received",
            "dry_run": False,
            "dn_billno": "7KCDN6912-031",
            "receive": {"kind": "claim_receive", "lines": lines},
            "write_enabled": True,
        },
    )
    recv = service.receive_claim_goods(
        cid,
        {"lines": [{"line_no": line_no, "qty": 1, "bcode": "21024441"}]},
        actor="tester",
    )
    assert recv["claim"]["status"] == "closed"
    assert float(recv["claim"]["lines"][0]["qty_received"]) == 1
    assert float(recv["claim"]["lines"][0]["qty_credited"]) == 1


def test_claim_credit_dry_run_leaves_claim_open(memory, monkeypatch):
    _old, line_no, cid = _persist_claim(
        memory, monkeypatch, qty=1, wn="7KCWN6912-032"
    )
    out = service.credit_claim_goods(
        cid,
        {"lines": [{"line_no": line_no, "qty": 1}], "reason": "ใบลดหนี้"},
        actor="tester",
    )
    assert out["write"]["dry_run"] is True
    assert out["write"]["credit_note"]["skip_stock"] is True
    claim = memory.get_claim(cid)
    assert claim["status"] == "open"
    assert float(claim["lines"][0].get("qty_credited") or 0) == 0
