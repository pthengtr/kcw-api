"""Post-confirm goods return: KCCN/7KCCN referencing BN, multi-return guards."""

from __future__ import annotations

import re
from types import SimpleNamespace
from typing import Any

import pytest

from src.hq_receive import db, db_v2, service
from src.hq_receive.guards import HqReceiveError
from src.hq_receive.ui import page
from src.hq_receive.writers.credit_note_pimas import (
    plan_return_credit_note,
    post_claim_credit_note,
    receipt_is_vat,
)

BILLNO = "BN69121840"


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
        "vendor_acctno": "V69121840",
        "vendor_name": "บริษัทวิภูพานิช",
        "vendor_billno": "INV-RET-1",
        "vendor_bill_date": "2026-12-08",
        "receive_date": "2026-12-08",
        "vat_mode": "inclusive",
        "doc_type": "tax_invoice",
        "tax": 19.95,
        "bill_net": 305.0,
        "lines": [
            {
                "bcode": "6810JRLLU",
                "descr": "ลูกปืน 6810 JRLLU NTN",
                "ui": "ตลับ",
                "bill_qty": 1,
                "received_qty": 1,
                "entry_mode": "total",
                "line_total": 305.0,
                "iclow_id": 99,
                "po_docno": "PO-V1",
            },
            {
                "bcode": "OTHER1",
                "descr": "อื่น",
                "ui": "ชิ้น",
                "bill_qty": 2,
                "received_qty": 2,
                "entry_mode": "price",
                "bill_price": 107.0,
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


def test_plan_return_credit_note_vat_and_reason():
    receipt = {
        "vendor_acctno": "V1",
        "vendor_name": "V",
        "tax": 7,
        "lines": [],
    }
    lines = [
        {
            "line_no": 10,
            "bcode": "6810JRLLU",
            "descr": "ลูกปืน 6810 JRLLU NTN",
            "qty": 1,
            "cost": 285.0467,
            "amount": 285.05,
            "ui": "ตลับ",
        }
    ]
    plan = plan_return_credit_note(
        receipt,
        source_billno=BILLNO,
        lines=lines,
        reason="บริษัทส่งสินค้ามาซ้ำ",
    )
    assert plan["kind"] == "return"
    assert plan["is_vat"] is True
    assert plan["status"] == "awaiting_vendor_doc"
    assert plan["prefix"].startswith("7KCCN")
    assert plan["aftertax"] == -305.0  # 285.05 + 19.95
    assert "คืนสินค้า" in plan["remark_detail"]
    assert plan["reason"] == "บริษัทส่งสินค้ามาซ้ำ"
    with pytest.raises(HqReceiveError) as e:
        plan_return_credit_note(receipt, source_billno=BILLNO, lines=lines, reason="  ")
    assert e.value.code == "return_reason"


def test_history_detail_exposes_returnable(memory):
    old = _confirmed(memory)
    detail = service.history_detail_payload(old["receipt_id"])
    assert detail["can_return"] is True
    by_bcode = {ln["bcode"]: ln for ln in detail["lines"]}
    assert by_bcode["6810JRLLU"]["returnable_qty"] == 1
    assert by_bcode["6810JRLLU"]["returned_qty"] == 0
    assert by_bcode["OTHER1"]["returnable_qty"] == 2


def test_return_goods_dry_run_and_over_return_guard(memory):
    old = _confirmed(memory)
    rid = old["receipt_id"]
    line_no = next(ln["line_no"] for ln in old["lines"] if ln["bcode"] == "6810JRLLU")
    out = service.return_goods(
        rid,
        {
            "lines": [{"line_no": line_no, "qty": 1}],
            "reason": "บริษัทส่งสินค้ามาซ้ำ",
            "reopen_po": False,
        },
        actor="tester",
    )
    assert out["write"]["dry_run"] is True
    assert out["write"]["credit_note"]["kind"] == "return"
    assert abs(float(out["write"]["credit_note"]["aftertax"]) + 305.0) < 0.02
    with pytest.raises(HqReceiveError) as e:
        service.return_goods(
            rid,
            {"lines": [{"line_no": line_no, "qty": 2}], "reason": "เกิน"},
            actor="tester",
        )
    assert e.value.code == "return_over"


def test_return_price_is_locked_to_the_purchase_line(memory):
    old = _confirmed(memory)
    rid = old["receipt_id"]
    line = next(ln for ln in old["lines"] if ln["bcode"] == "6810JRLLU")
    line_no = line["line_no"]
    bill_cost = float(line["unit_cost_4dp"])
    for bad in (2800, 0, bill_cost - 1, float("nan")):
        with pytest.raises(HqReceiveError) as e:
            service.return_goods(
                rid,
                {"lines": [{"line_no": line_no, "qty": 1, "cost": bad}], "reason": "แก้ราคา"},
                actor="tester",
            )
        assert e.value.code == "return_price_locked"
    # A page opened before the lock still sends the unchanged bill cost.
    for sel in ({"line_no": line_no, "qty": 1}, {"line_no": line_no, "qty": 1, "cost": bill_cost}):
        out = service.return_goods(rid, {"lines": [sel], "reason": "คืน"}, actor="tester")
        plan = out["write"]["credit_note"]
        assert plan["beforetax"] == pytest.approx(-285.05)
        assert plan["lines"][0]["cost"] == pytest.approx(bill_cost)


def test_multi_return_tracks_qty_without_duplicate_shortfall_block(memory):
    old = _confirmed(memory)
    rid = old["receipt_id"]
    line_no = next(ln["line_no"] for ln in old["lines"] if ln["bcode"] == "OTHER1")
    # Simulate a prior live return CN saved in overlay (stock already cut).
    db.save_credit_note(
        {
            "receipt_id": rid,
            "source_pimas_billno": BILLNO,
            "cn_billno": "7KCCN6912-001",
            "vendor_acctno": "V69121840",
            "is_vat": True,
            "status": "awaiting_vendor_doc",
            "beforetax": -100,
            "tax": -7,
            "aftertax": -107,
            "kind": "return",
            "reason": "รอบแรก",
            "lines": [{"line_no": line_no, "bcode": "OTHER1", "qty": 1, "amount": 100}],
            "created_by": "t",
        }
    )
    # Second return CN for same BN is allowed (shortfall unique only).
    db.save_credit_note(
        {
            "receipt_id": rid,
            "source_pimas_billno": BILLNO,
            "cn_billno": "7KCCN6912-002",
            "vendor_acctno": "V69121840",
            "is_vat": True,
            "status": "completed",
            "beforetax": -100,
            "tax": -7,
            "aftertax": -107,
            "kind": "return",
            "reason": "รอบสอง",
            "lines": [{"line_no": line_no, "bcode": "OTHER1", "qty": 1, "amount": 100}],
            "created_by": "t",
        }
    )
    detail = service.history_detail_payload(rid)
    other = next(ln for ln in detail["lines"] if ln["bcode"] == "OTHER1")
    assert other["returned_qty"] == 2
    assert other["returnable_qty"] == 0
    assert detail["can_return"] is True  # bearing still returnable
    with pytest.raises(HqReceiveError) as e:
        service.return_goods(
            rid,
            {"lines": [{"line_no": line_no, "qty": 1}], "reason": "เกินแล้ว"},
            actor="t",
        )
    assert e.value.code == "return_over"
    # Shortfall still unique per BN.
    db.save_credit_note(
        {
            "receipt_id": rid,
            "source_pimas_billno": BILLNO,
            "cn_billno": "7KCCN6912-010",
            "vendor_acctno": "V69121840",
            "is_vat": True,
            "status": "awaiting_vendor_doc",
            "kind": "shortfall",
            "lines": [{"bcode": "X", "qty": 1, "amount": 1}],
            "created_by": "t",
        }
    )
    with pytest.raises(HqReceiveError) as e:
        db.save_credit_note(
            {
                "receipt_id": rid,
                "source_pimas_billno": BILLNO,
                "cn_billno": "7KCCN6912-011",
                "vendor_acctno": "V69121840",
                "kind": "shortfall",
                "lines": [],
                "created_by": "t",
            }
        )
    assert e.value.code == "credit_note_duplicate"


def test_return_surfaces_in_wait_queue(memory):
    from src.hq_receive import doctax

    db.save_credit_note(
        {
            "receipt_id": "r1",
            "source_pimas_billno": BILLNO,
            "cn_billno": "7KCCN6912-099",
            "vendor_acctno": "V69121840",
            "vendor_name": "บริษัทวิภูพานิช",
            "is_vat": True,
            "status": "awaiting_vendor_doc",
            "aftertax": -305,
            "kind": "return",
            "reason": "บริษัทส่งสินค้ามาซ้ำ",
            "lines": [{"line_no": 10, "bcode": "6810JRLLU", "qty": 1}],
            "created_by": "t",
        }
    )
    out = doctax.queue_payload(status="open")
    kinds = [(i["kind"], i["payload"].get("cn_billno")) for i in out["queue"] if i["kind"] == "credit_note"]
    assert ("credit_note", "7KCCN6912-099") in kinds


def test_claim_credit_plan_skips_stock(memory):
    receipt = {
        "vendor_acctno": "7SCG",
        "vendor_name": "SCG",
        "tax": 7,
        "pimas_billno": "SA2510-02471",
    }
    lines = [
        {
            "line_no": 10,
            "bcode": "11052161",
            "descr": "ไดชาร์ท",
            "qty": 1,
            "cost": 1588.79,
            "amount": 1588.79,
        }
    ]
    out = post_claim_credit_note(
        receipt,
        lines=lines,
        reason="บริษัทออกใบลดหนี้",
        wn_billno="7KCWN6910-002",
        operator="tester",
    )
    assert out["dry_run"] is True
    assert out["skip_stock"] is True
    plan = out["credit_note"]
    assert plan["skip_stock"] is True
    assert plan["kind"] == "return"
    assert plan["beforetax"] == pytest.approx(-1588.79)
    assert "7KCWN6910-002" in plan["remark_detail"]
    assert plan["status"] == "awaiting_vendor_doc"


def test_ui_has_return_controls():
    html = page(user_name="tester", write_enabled=True)
    for needle in (
        'id="hdReturn"',
        'id="returnDlg"',
        'id="retReason"',
        'id="retReopenPo"',
        "/return",
        "คืนสินค้า",
        "ราคาจากบิลซื้อ",
        "data-ret-price",
        "เปิดยอดค้างรับ PO",
        "เปลี่ยนเป็นเคลม",
        "returnClaimDlg",
        "/claim",
    ):
        assert needle in html
    # Price is shown, never typed or sent.
    assert "return_price" not in html
    assert not re.search(r"<input[^>]*data-ret-price", html)
    assert "CAN_UNLOCK && cn.can_cancel" in html


def _saved_return(memory, *, cn_billno: str = "7KCCN6912-077", **over: Any) -> tuple[dict, dict]:
    old = _confirmed(memory)
    line_no = next(ln["line_no"] for ln in old["lines"] if ln["bcode"] == "6810JRLLU")
    row = {
        "receipt_id": old["receipt_id"],
        "source_pimas_billno": BILLNO,
        "cn_billno": cn_billno,
        "vendor_acctno": "V69121840",
        "vendor_name": "บริษัทวิภูพานิช",
        "is_vat": True,
        "status": "awaiting_vendor_doc",
        "beforetax": -285.05,
        "tax": -19.95,
        "aftertax": -305,
        "kind": "return",
        "reason": "เคลม เนื่องจากรั่ว",
        "lines": [
            {
                "line_no": line_no,
                "bcode": "6810JRLLU",
                "descr": "ลูกปืน",
                "qty": 1,
                "cost": 285.0467,
                "unit_cost_4dp": 285.0467,
                "amount": 285.05,
                "received_qty": 1,
                "bill_qty": 1,
                "iclow_id": 99,
            }
        ],
        "created_by": "t",
    }
    row.update(over)
    return old, db.save_credit_note(row)


def test_return_to_claim_dry_run_leaves_return(memory, monkeypatch):
    from src.hq_receive.writers import claim_pimas as cl

    monkeypatch.setattr(
        cl,
        "get_hq_receive_settings",
        lambda: SimpleNamespace(write_enabled=False),
    )
    old, cn = _saved_return(memory)
    out = service.convert_return_to_claim(cn["credit_note_id"], {}, actor="tester")
    assert out["write"]["dry_run"] is True
    assert memory.get_credit_note(cn["credit_note_id"])["status"] == "awaiting_vendor_doc"
    detail = service.history_detail_payload(old["receipt_id"])
    assert detail["returns"][0]["can_convert_to_claim"] is True
    bearing = next(ln for ln in detail["lines"] if ln["bcode"] == "6810JRLLU")
    assert bearing["returned_qty"] == 1
    assert bearing["claimed_qty"] == 0


def test_return_to_claim_cancels_cn_and_opens_claim(memory, monkeypatch):
    old, cn = _saved_return(memory, cn_billno="7KCCN6912-078")
    rid = old["receipt_id"]

    def _convert(receipt, cn_billno, lines, reason, operator, vendor_acctno=""):
        assert cn_billno == "7KCCN6912-078"
        assert reason == "เคลม เนื่องจากรั่ว"
        assert float(lines[0]["qty"]) == 1
        return {
            "status": "claimed",
            "dry_run": False,
            "wn_billno": "7KCWN6912-078",
            "claim": {"kind": "claim", "is_vat": True, "lines": lines},
            "source_pimas_billno": BILLNO,
            "write_enabled": True,
        }

    monkeypatch.setattr(service, "convert_return_credit_to_claim", _convert)
    out = service.convert_return_to_claim(cn["credit_note_id"], {}, actor="tester")
    assert out["wn_billno"] == "7KCWN6912-078"
    assert memory.get_credit_note(cn["credit_note_id"])["status"] == "canceled"
    assert out["claim"]["status"] == "open"
    assert out["claim"]["reason"] == "เคลม เนื่องจากรั่ว"
    detail = service.history_detail_payload(rid)
    assert len(detail["returns"]) == 1
    assert detail["returns"][0]["status"] == "canceled"
    assert detail["returns"][0]["cn_billno"] == "7KCCN6912-078"
    bearing = next(ln for ln in detail["lines"] if ln["bcode"] == "6810JRLLU")
    assert bearing["returned_qty"] == 0
    assert bearing["claimed_qty"] == 1
    assert bearing["claim_open_qty"] == 1
    assert bearing["returnable_qty"] == 0


def test_return_to_claim_refuses_vendor_doc_shortfall_and_settlement(memory):
    old, cn = _saved_return(memory, cn_billno="7KCCN6912-079")
    memory.complete_credit_note(
        cn["credit_note_id"],
        vendor_cn_no="CN-VENDOR-1",
        vendor_cn_date="2026-12-23",
        actor="tester",
    )
    with pytest.raises(HqReceiveError) as e:
        service.convert_return_to_claim(cn["credit_note_id"], {}, actor="tester")
    assert e.value.code == "cn_vendor_doc"

    short = db.save_credit_note(
        {
            "receipt_id": old["receipt_id"],
            "source_pimas_billno": BILLNO,
            "cn_billno": "7KCCN6912-080",
            "vendor_acctno": "V69121840",
            "is_vat": True,
            "status": "awaiting_vendor_doc",
            "kind": "shortfall",
            "lines": [{"line_no": 10, "bcode": "6810JRLLU", "qty": 1}],
            "created_by": "t",
        }
    )
    with pytest.raises(HqReceiveError) as e:
        service.convert_return_to_claim(short["credit_note_id"], {}, actor="tester")
    assert e.value.code == "cn_not_return"

    _old2, settled = _saved_return(memory, cn_billno="7KCCN6912-081")
    db.save_claim(
        {
            "receipt_id": settled["receipt_id"],
            "source_pimas_billno": BILLNO,
            "wn_billno": "7KCWN6912-081",
            "vendor_acctno": "V69121840",
            "is_vat": True,
            "status": "closed",
            "reason": "ชำรุด",
            "lines": [
                {
                    "line_no": settled["lines"][0]["line_no"],
                    "bcode": "6810JRLLU",
                    "qty": 1,
                    "qty_credited": 1,
                }
            ],
            "receives": [
                {
                    "kind": "credit_note",
                    "cn_billno": "7KCCN6912-081",
                    "lines": [{"line_no": settled["lines"][0]["line_no"], "qty": 1}],
                }
            ],
            "created_by": "t",
        }
    )
    with pytest.raises(HqReceiveError) as e:
        service.convert_return_to_claim(settled["credit_note_id"], {}, actor="tester")
    assert e.value.code == "cn_claim_settlement"
    assert db.return_cn_can_convert_to_claim(settled) is False


def test_return_cn_cancel_guards():
    from datetime import datetime

    from src.hq_receive.writers.credit_note_pimas import (
        assert_return_credit_note_cancelable,
    )

    base = {
        "BILLNO": "7KCCN6912-007",
        "BILLDATE": datetime(2026, 12, 23),
        "BOOKNO": "5",
        "BILLTYPE": "2",
        "CANCELED": "N",
        "PAID": "N",
        "NOTENO": "",
        "VOUCNO2": "",
        "CASHAMT": 0,
        "CHKAMT": 0,
        "POSTED1": "N",
        "POSTED2": "N",
        "DONE": "N",
    }
    assert_return_credit_note_cancelable(base, cn_billno="7KCCN6912-007")
    with pytest.raises(HqReceiveError) as e:
        assert_return_credit_note_cancelable({**base, "PAID": "Y"}, cn_billno="7KCCN6912-007")
    assert e.value.code == "payable_paid"
    with pytest.raises(HqReceiveError) as e:
        assert_return_credit_note_cancelable(
            {**base, "NOTENO": "P6812-001"}, cn_billno="7KCCN6912-007"
        )
    assert e.value.code == "payable_noted"
    with pytest.raises(HqReceiveError) as e:
        assert_return_credit_note_cancelable(
            {**base, "BILLNO": "CN-VENDOR"}, cn_billno="7KCCN6912-007"
        )
    assert e.value.code == "cn_vendor_doc"


def test_receipt_is_vat_helpers():
    assert receipt_is_vat({"tax": 19.95}) is True
    assert receipt_is_vat({"vat_mode": "non_vat", "tax": 0}) is False
