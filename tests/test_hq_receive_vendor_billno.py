"""Correcting only the vendor bill number of a received bill (KBN stays, CN follows)."""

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


@pytest.mark.parametrize(
    "pimas,code",
    [({"PAID": "Y"}, "payable_paid"), ({"NOTENO": "BN-001"}, "payable_noted"),
     ({"POSTED1": "Y"}, "period_closed"), ({"CANCELED": "Y"}, "pimas_canceled")],
)
def test_refused_bill_keeps_number_and_status(memory, monkeypatch, bill, pimas, code):  # noqa: F811
    conn = _wire(monkeypatch, bill, **pimas)
    with pytest.raises(HqReceiveError) as e:
        service.change_vendor_billno(bill["receipt_id"], NEW, actor="t")
    assert e.value.code == code
    saved = memory.get_receipt(bill["receipt_id"])
    assert saved["status"] == "confirmed" and saved["pimas_billno"] == OLD
    assert not [s for s, _ in conn.log if s.startswith("UPDATE")]


def test_refuses_duplicate_same_empty_tax_matched_and_draft(memory, monkeypatch, bill):  # noqa: F811
    _wire(monkeypatch, bill)
    rid = bill["receipt_id"]

    def code(no):
        with pytest.raises(HqReceiveError) as e:
            service.change_vendor_billno(rid, no, actor="t")
        return e.value.code

    assert code(OLD) == "no_changes"
    assert code("  ") == "missing_vendor_billno"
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
        assert "FROM dbo.PIDET d" in sql and params["new_bn"] == "D-O-261200999"


def test_any_user_may_call_it_without_unlock_rights(monkeypatch):
    from app.routers import hq_receive as router

    monkeypatch.setattr(router, "_require_api", lambda r: (SimpleNamespace(line_user_id="Ustaff"), None))
    monkeypatch.setattr(router, "_actor", lambda i: "พนักงาน")
    monkeypatch.setattr(router, "can_unlock_receipt", lambda u: False)
    seen = {}
    monkeypatch.setattr(
        router, "change_vendor_billno",
        lambda rid, no, *, actor, reason: seen.update(rid=rid, no=no, actor=actor) or {"ok": True},
    )
    out = router.api_change_vendor_billno(None, "r1", router.VendorBillnoBody(vendor_billno=NEW))
    assert out == {"ok": True} and seen == {"rid": "r1", "no": NEW, "actor": "พนักงาน"}


def test_detail_offers_the_button_with_a_credit_note(memory, bill):  # noqa: F811
    _credit_note(bill)
    assert service.history_detail_payload(bill["receipt_id"])["can_edit_billno"] is True
    html = page()
    assert 'id="hdBillno"' in html and "/vendor-billno" in html
