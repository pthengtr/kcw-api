"""Correcting vendor bill number and date of a received bill (KBN stays, CN follows)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.hq_receive import db, db_v2, service, vat_evidence
from src.hq_receive.guards import HqReceiveError
from src.hq_receive.ui import page
from src.hq_receive.writers import receive_amend
from tests.test_hq_receive_amend import (  # noqa: F401 - ``memory`` is a fixture
    _confirmed,
    _conn_for,
    _enabled,
    _wire_writer,
    memory,
)

KBN = "KBN691200750"
OLD = "202612/02092"
NEW = "-202612/02092"


@pytest.fixture
def bill(memory, monkeypatch):  # noqa: F811
    """New-shape bill (PARTS9 BILLNO = vendor number) with one PO line stamped by it."""
    _enabled(monkeypatch)
    rekeyed = []
    monkeypatch.setattr(
        vat_evidence, "rekey_vat_evidence_after_amend",
        lambda **kw: rekeyed.append((kw["old_pimas_billno"], kw["pimas_billno"])),
    )
    monkeypatch.setattr(memory, "test_rekeyed", rekeyed, raising=False)
    db._MEMORY_CREDIT_NOTES.clear()
    rid = _confirmed(memory)["receipt_id"]
    memory._MEMORY[rid].update(
        kcw_billno=KBN, pimas_billno=OLD, vendor_billno=OLD, doc_no=OLD,
        header_discounts=[{"type": "baht", "value": 0}, {"type": "pct", "value": 0}],
    )
    yield memory.get_receipt(rid)
    db._MEMORY_CREDIT_NOTES.clear()


def _iclow(rcvdno, **over):
    return {"QTY": 5.0, "RECEIVED": "Y", "CANCELED": "N", "RCVDNO": rcvdno, **over}


def _wire(monkeypatch, bill, *, iclow=None, **pimas):
    conn = _conn_for(
        bill, iclow=iclow or {55: _iclow(OLD, ID=55)},
        **{"BILLNO": bill["pimas_billno"], "NOTENO": "", **pimas},
    )
    _wire_writer(monkeypatch, conn)
    return conn


def _credit_note(bill, kind="return"):
    return db.save_credit_note({
        "receipt_id": bill["receipt_id"], "source_pimas_billno": bill["pimas_billno"],
        "cn_billno": "7KCCN6912-003", "vendor_acctno": "V1", "kind": kind, "aftertax": -10,
    })


@pytest.mark.parametrize("kind", ["return", "shortfall"])
@pytest.mark.parametrize("status", ["confirmed", "editing"])
def test_bill_with_credit_note_gets_new_number_and_cn_follows(memory, monkeypatch, bill, status, kind):  # noqa: F811
    rid = bill["receipt_id"]
    memory._MEMORY[rid]["status"] = status
    cn = _credit_note(bill, kind)
    conn = _wire(monkeypatch, bill)
    before_lines = memory.get_receipt(rid)["lines"]

    out = service.change_vendor_billno(rid, NEW, actor="สมชาย")

    saved = memory.get_receipt(rid)
    assert (saved["vendor_billno"], saved["pimas_billno"], saved["doc_no"]) == (NEW, NEW, NEW)
    assert saved["kcw_billno"] == KBN and saved["status"] == "confirmed"
    assert saved["lines"] == before_lines and len(saved["header_discounts"]) == 2
    assert conn.pimas["BILLNO"] == NEW and conn.po_retargets == [(OLD, NEW)]
    assert db.get_credit_note(cn["credit_note_id"])["source_pimas_billno"] == NEW
    assert out["warnings"] == [] and memory.test_rekeyed == [(OLD, NEW)]
    # Nothing but the number is written: no header money, stock or cost.
    writes = [s for s, _ in conn.log if s.startswith(("UPDATE", "INSERT"))]
    assert len(writes) == 4 and not any("ICMAS" in s or "AFTERTAX" in s for s in writes)
    (audit,) = db_v2.list_amendments(rid)
    assert audit["amended_by"] == "สมชาย"
    assert [(c["field"], c["old"], c["new"]) for c in audit["changes"]] == [("vendor_billno", OLD, NEW)]
    assert saved["vendor_bill_date"] == bill["vendor_bill_date"]
    assert saved["receive_date"] == bill["receive_date"]


@pytest.mark.parametrize(
    "pimas",
    [
        {"PAID": "Y", "VOUCNO2": "PV6901001", "CHKAMT": 267.5},
        {"NOTENO": "BN-001", "NOTEDATE": "2026-12-10"},
        {"PAID": "Y", "NOTENO": "PN-77", "VOUCNO2": "PV6901888"},
    ],
)
def test_billed_or_paid_bill_corrects_number_and_date_without_touching_payment(
    memory, monkeypatch, bill, pimas
):  # noqa: F811
    rid = bill["receipt_id"]
    memory._MEMORY[rid].update(
        vendor_acctno="7FT", kcw_billno="KBN691201275",
        vendor_billno="-100261106328", pimas_billno="-100261106328", doc_no="-100261106328",
        vendor_bill_date="2026-11-20", doc_date="2026-11-20", receive_date="2026-12-01",
        extraction_id="photo-keep",
    )
    bill = memory.get_receipt(rid)
    conn = _wire(
        monkeypatch, bill,
        iclow={55: _iclow("-100261106328", ID=55)},
        BILLNO="-100261106328", BILLDATE=None, ACCTNO="7FT", **pimas,
    )
    before = {k: conn.pimas.get(k) for k in ("PAID", "NOTENO", "NOTEDATE", "VOUCNO2", "CHKAMT", "CASHAMT", "AFTERTAX")}
    money = (bill["net"], bill["vat"], bill["subtotal"])
    lines = bill["lines"]

    out = service.change_vendor_billno(
        rid, "22-100261100992", actor="สมชาย", vendor_bill_date="22/11/2569",
    )

    saved = memory.get_receipt(rid)
    stored = "-100261100992"  # last 13 of 22-100261100992
    assert (saved["vendor_billno"], saved["pimas_billno"], saved["doc_no"]) == (stored, stored, stored)
    assert saved["vendor_bill_date"] == "2026-11-22" and saved["doc_date"] == "2026-11-22"
    assert saved["receive_date"] == "2026-12-01" and saved["kcw_billno"] == "KBN691201275"
    assert saved["extraction_id"] == "photo-keep"
    assert (saved["net"], saved["vat"], saved["subtotal"]) == money and saved["lines"] == lines
    assert conn.pimas["BILLNO"] == stored
    assert {k: conn.pimas.get(k) for k in before} == before
    assert not any("PAID" in s or "VOUCNO2" in s or "NOTENO" in s or "BILLDATE" in s
                   for s, _ in conn.log if s.startswith("UPDATE"))
    assert out["warnings"] == [] and memory.test_rekeyed == [("-100261106328", stored)]
    (audit,) = db_v2.list_amendments(rid)
    fields = {(c["field"], c["old"], c["new"]) for c in audit["changes"]}
    assert ("vendor_billno", "-100261106328", stored) in fields
    assert ("vendor_bill_date", "2026-11-20", "2026-11-22") in fields
    assert ("receive_date", "2026-12-01", "2026-12-01") not in fields


def test_date_only_keeps_parts9_billno_and_payment(memory, monkeypatch, bill):  # noqa: F811
    rid = bill["receipt_id"]
    memory._MEMORY[rid]["vendor_bill_date"] = "2026-11-20"
    memory._MEMORY[rid]["doc_date"] = "2026-11-20"
    bill = memory.get_receipt(rid)
    conn = _wire(monkeypatch, bill, PAID="Y", NOTENO="PN-77", VOUCNO2="PV1")
    service.change_vendor_billno(rid, OLD, actor="t", vendor_bill_date="2026-11-22")
    saved = memory.get_receipt(rid)
    assert saved["vendor_billno"] == OLD and saved["pimas_billno"] == OLD
    assert saved["vendor_bill_date"] == "2026-11-22"
    assert saved["receive_date"] == bill["receive_date"]
    assert conn.pimas["BILLNO"] == OLD and conn.pimas["PAID"] == "Y"
    assert conn.pimas["NOTENO"] == "PN-77" and conn.pimas["VOUCNO2"] == "PV1"
    assert not [s for s, _ in conn.log if s.startswith("UPDATE")]
    assert memory.test_rekeyed == [(OLD, OLD)]


@pytest.mark.parametrize(
    "pimas,code",
    [({"POSTED1": "Y"}, "period_closed"), ({"CANCELED": "Y"}, "pimas_canceled")],
)
def test_refused_bill_keeps_number_and_status(memory, monkeypatch, bill, pimas, code):  # noqa: F811
    conn = _wire(monkeypatch, bill, **pimas)
    with pytest.raises(HqReceiveError) as e:
        service.change_vendor_billno(bill["receipt_id"], NEW, actor="t")
    assert e.value.code == code
    saved = memory.get_receipt(bill["receipt_id"])
    assert saved["status"] == "confirmed" and saved["pimas_billno"] == OLD
    assert not [s for s, _ in conn.log if s.startswith("UPDATE")]


def test_closed_period_refuses_new_vendor_bill_date(memory, monkeypatch, bill):  # noqa: F811
    conn = _wire(monkeypatch, bill, PAID="Y")
    monkeypatch.setattr(receive_amend, "period_lock_date", lambda: __import__("datetime").date(2026, 11, 30))
    with pytest.raises(HqReceiveError) as e:
        service.change_vendor_billno(
            bill["receipt_id"], NEW, actor="t", vendor_bill_date="2026-11-22",
        )
    assert e.value.code == "period_closed"
    assert memory.get_receipt(bill["receipt_id"])["pimas_billno"] == OLD
    assert not [s for s, _ in conn.log if s.startswith("UPDATE")]


def test_refuses_duplicate_same_empty_tax_matched_and_draft(memory, monkeypatch, bill):  # noqa: F811
    _wire(monkeypatch, bill)
    rid = bill["receipt_id"]

    def code(no):
        with pytest.raises(HqReceiveError) as e:
            service.change_vendor_billno(rid, no, actor="t")
        return e.value.code

    assert code(OLD) == "no_changes"
    with pytest.raises(HqReceiveError) as e:
        service.change_vendor_billno(rid, OLD, actor="t", vendor_bill_date=bill["vendor_bill_date"])
    assert e.value.code == "no_changes"
    assert code("  ") == "missing_vendor_billno"
    with pytest.raises(HqReceiveError) as e:
        service.change_vendor_billno(rid, NEW, actor="t", vendor_bill_date="32/11/2569")
    assert e.value.code == "bad_vendor_bill_date"
    with monkeypatch.context() as m:
        m.setattr(db_v2, "find_duplicate_vendor_bill", lambda a, b: {"receipt_id": "other"})
        assert code(NEW) == "duplicate_vendor_bill"
    with monkeypatch.context() as m:
        m.setattr(db_v2, "list_tax_allocations", lambda **kw: [{"id": 1}])
        assert code(NEW) == "amend_tax_matched"
    memory._MEMORY[rid]["status"] = "draft"
    assert code(NEW) == "not_amendable"


def test_legacy_bn_bill_is_sent_to_unlock(memory, monkeypatch, bill):  # noqa: F811
    memory._MEMORY[bill["receipt_id"]].update(kcw_billno="BN691200001", pimas_billno="BN691200001")
    bill = memory.get_receipt(bill["receipt_id"])
    _wire(monkeypatch, bill)
    with pytest.raises(HqReceiveError) as e:
        service.change_vendor_billno(bill["receipt_id"], NEW, actor="t")
    assert e.value.code == "legacy_bill_shape"


@pytest.mark.parametrize("known_po_line", [True, False])
def test_truncated_stamp_rename_is_limited_to_this_bill(memory, monkeypatch, bill, known_po_line):  # noqa: F811
    """D-O-261200111 and D-O-261200113 share the left-12 RCVDNO stamp."""
    conn = _wire(monkeypatch, bill)
    lines = bill["lines"] if known_po_line else [{**ln, "iclow_id": None} for ln in bill["lines"]]
    receive_amend._rename_purchase_billno(
        conn, old_billno="D-O-261200111", new_billno="D-O-261200999", acctno="V1", lines=lines
    )
    ((sql, params),) = conn.sql("UPDATE dbo.ICLOW")
    assert params["old_rcvd"] == "D-O-26120011"
    if known_po_line:
        assert "CONVERT(bigint, ID) IN (55)" in sql
    else:
        assert "FROM dbo.PIDET d" in sql and params["own_bn"] == "D-O-261200999"
        assert "VENDOR" in sql


def test_any_user_may_call_it_without_unlock_rights(monkeypatch):
    from app.routers import hq_receive as router

    monkeypatch.setattr(router, "_require_api", lambda r: (SimpleNamespace(line_user_id="Ustaff"), None))
    monkeypatch.setattr(router, "_actor", lambda i: "พนักงาน")
    monkeypatch.setattr(router, "can_unlock_receipt", lambda u: False)
    seen = {}
    monkeypatch.setattr(
        router, "change_vendor_billno",
        lambda rid, no, *, actor, reason, vendor_bill_date="": seen.update(
            rid=rid, no=no, actor=actor, date=vendor_bill_date
        ) or {"ok": True},
    )
    out = router.api_change_vendor_billno(
        None, "r1", router.VendorBillnoBody(vendor_billno=NEW, vendor_bill_date="2026-11-22")
    )
    assert out == {"ok": True} and seen == {
        "rid": "r1", "no": NEW, "actor": "พนักงาน", "date": "2026-11-22"
    }


def test_detail_offers_the_button_with_a_credit_note(memory, bill):  # noqa: F811
    _credit_note(bill)
    assert service.history_detail_payload(bill["receipt_id"])["can_edit_billno"] is True
    html = page()
    assert 'id="hdBillno"' in html and "แก้ไขข้อมูลเอกสาร" in html and "/vendor-billno" in html
    assert "วันที่บิลเจ้าหนี้" in html
