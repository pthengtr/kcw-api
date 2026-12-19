"""Delivery-note GR (JOURMODE=2) + tax invoice JOURMODE=0 match."""
from __future__ import annotations

from unittest.mock import patch

import pytest

from src.hq_receive.guards import HqReceiveError
from src.hq_receive.writers.receive_pimas import is_delivery_note, plan_receive, _is_vat


def _do_receipt(**overrides):
    base = {
        "doc_type": "delivery_note",
        "vat_mode": "inclusive",
        "vendor_acctno": "7SKW",
        "vendor_name": "สงวนวงศ์",
        "vendor_billno": "GRDS6912/149",
        "bill_net": 4740.0,
        "pay_method": "credit",
        "lines": [
            {
                "line_no": 10,
                "bcode": "12050470",
                "descr": "ชุดกรอง",
                "bill_qty": 5,
                "received_qty": 5,
                "qty": 5,
                "entry_total_inc_vat": 2400.0,
                "status": "ok",
            },
            {
                "line_no": 20,
                "bcode": "12052365",
                "descr": "เพลา",
                "bill_qty": 1,
                "received_qty": 1,
                "qty": 1,
                "entry_total_inc_vat": 540.0,
                "status": "ok",
            },
            {
                "line_no": 30,
                "bcode": "12053375",
                "descr": "คันเร่ง",
                "bill_qty": 4,
                "received_qty": 4,
                "qty": 4,
                "entry_total_inc_vat": 1800.0,
                "status": "ok",
            },
        ],
    }
    base.update(overrides)
    return base


def test_delivery_note_forces_non_vat_for_parts9():
    assert is_delivery_note({"doc_type": "delivery_note"}) is True
    assert _is_vat(310.09, {"doc_type": "delivery_note", "vat_mode": "inclusive"}) is False
    assert _is_vat(310.09, {"doc_type": "tax_invoice", "vat_mode": "inclusive"}) is True


def test_plan_receive_delivery_note_is_gr_shape():
    plan = plan_receive(_do_receipt())
    assert plan["is_delivery_note_gr"] is True
    assert plan["tax"] == 0.0
    assert abs(plan["beforetax"] - plan["aftertax"]) < 0.01
    # Overlay still knows expected VAT from inclusive key-in.
    assert plan["overlay_tax"] > 0
    assert abs(plan["overlay_aftertax"] - 4740.0) < 0.05


def test_plan_receive_tax_invoice_still_vat():
    r = _do_receipt(doc_type="tax_invoice")
    plan = plan_receive(r)
    assert plan.get("is_delivery_note_gr") is False
    assert plan["tax"] > 0
    assert abs(plan["aftertax"] - 4740.0) < 0.05


def test_create_tax_invoice_posts_jm0_and_stores_line_allocations():
    from src.hq_receive import doctax

    rid = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    receipt = {
        "receipt_id": rid,
        "status": "confirmed",
        "doc_type": "delivery_note",
        "vendor_acctno": "7SKW",
        "vendor_name": "สงวนวงศ์",
        "pimas_billno": "GRDS6912/149",
        "vendor_billno": "GRDS6912/149",
        "net": 4740.0,
        "lines": [
            {
                "line_no": 10,
                "bcode": "12050470",
                "descr": "ชุดกรอง",
                "received_qty": 5,
                "qty": 5,
                "cost": 448.5981,
                "unit_cost_4dp": 448.5981,
                "amount": 2242.99,
                "ui": "ชุด",
                "mtp": 1,
            },
            {
                "line_no": 20,
                "bcode": "12052365",
                "descr": "เพลา",
                "received_qty": 1,
                "qty": 1,
                "cost": 504.6729,
                "unit_cost_4dp": 504.6729,
                "amount": 504.67,
                "ui": "หน่วย",
                "mtp": 1,
            },
        ],
    }

    posted = {}

    def fake_post(plan, *, operator):
        posted["plan"] = plan
        posted["operator"] = operator
        return {
            **plan,
            "status": "posted",
            "pimas_billno": plan["tax_inv_no"],
            "jourmode": "0",
        }

    with patch.object(doctax.db, "get_receipts_batch", return_value={rid: receipt}), \
         patch.object(doctax.db_v2, "list_tax_allocations_for_receipts", return_value=[]), \
         patch.object(doctax.db_v2, "list_tax_allocations", return_value=[]), \
         patch.object(doctax.db_v2, "save_tax_invoice_doc", side_effect=lambda p: {**p, "tax_doc_id": "td1"}), \
         patch.object(doctax.db_v2, "save_tax_allocation") as save_alloc, \
         patch.object(doctax.db_v2, "save_follow_up") as save_fu, \
         patch(
             "src.hq_receive.writers.tax_invoice_pimas.post_tax_invoice_jm0",
             side_effect=fake_post,
         ), \
         patch(
             "src.hq_receive.writers.tax_invoice_pimas.plan_tax_invoice_jm0",
             side_effect=lambda **kw: {
                 "tax_inv_no": kw["tax_inv_no"],
                 "vendor_acctno": kw["vendor_acctno"],
                 "vendor_name": kw["vendor_name"],
                 "tax_inv_date": kw["tax_inv_date"],
                 "beforetax": kw["doc_base"],
                 "tax": kw["doc_vat"],
                 "aftertax": kw["doc_net"],
                 "source_gr_billno": kw["source_gr_billno"],
                 "lines": kw["lines"],
             },
         ):
        out = doctax.create_tax_invoice(
            vendor_acctno="7SKW",
            tax_inv_no="IV-PARTIAL-8",
            tax_inv_date="2026-12-18",
            received_date="2026-12-18",
            doc_base=2000.0,
            doc_vat=140.0,
            doc_net=2140.0,
            receipt_ids=[rid],
            actor="tester",
            line_allocations=[{"receipt_id": rid, "line_no": 10, "qty": 4}],
        )

    assert out["parts9"]["jourmode"] == "0"
    assert posted["plan"]["source_gr_billno"] == "GRDS6912/149"
    assert len(posted["plan"]["lines"]) == 1
    assert posted["plan"]["lines"][0]["bcode"] == "12050470"
    assert posted["plan"]["lines"][0]["qty"] == 4
    assert save_alloc.called
    alloc_payload = save_alloc.call_args[0][0]
    assert alloc_payload["line_allocations"][0]["qty"] == 4
    # Partial vs full DO remaining → variance follow-up
    assert save_fu.called or out.get("variance") is True


def test_tax_qty_overflow_refused():
    from src.hq_receive import doctax

    rid = "bbbbbbbb-bbbb-cccc-dddd-eeeeeeeeeeee"
    receipt = {
        "receipt_id": rid,
        "status": "confirmed",
        "doc_type": "delivery_note",
        "vendor_acctno": "7SKW",
        "pimas_billno": "GRDS6912/149",
        "net": 100.0,
        "lines": [
            {
                "line_no": 10,
                "bcode": "12050470",
                "received_qty": 5,
                "qty": 5,
                "cost": 10,
                "amount": 50,
            }
        ],
    }
    with patch.object(doctax.db, "get_receipts_batch", return_value={rid: receipt}), \
         patch.object(doctax.db_v2, "list_tax_allocations", return_value=[]):
        with pytest.raises(HqReceiveError) as ei:
            doctax.create_tax_invoice(
                vendor_acctno="7SKW",
                tax_inv_no="X1",
                tax_inv_date=None,
                received_date=None,
                doc_base=100,
                doc_vat=7,
                doc_net=107,
                receipt_ids=[rid],
                line_allocations=[{"receipt_id": rid, "line_no": 10, "qty": 9}],
            )
    assert ei.value.code == "tax_qty_overflow"


def test_docs_mention_gr_jm0_contract():
    from pathlib import Path

    doc = Path("/home/hqadmin/projects/kcw-api/docs/hq-receive-gr-jm0.md").read_text()
    assert "JOURMODE" in doc and "`2`" in doc
    assert "JOURMODE=0" in doc or "`0`" in doc
    assert "GRDS6912/149" in doc
