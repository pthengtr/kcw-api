"""Editing a confirmed HQ receipt: same PARTS9 bill, differences only."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
from types import SimpleNamespace
from typing import Any

import pytest

from src.hq_receive import db, db_v2, service
from src.hq_receive.guards import HqReceiveError
from src.hq_receive.rules import assert_confirmable
from src.hq_receive.ui import page
from src.hq_receive.writers import receive_amend
from src.hq_receive.writers.receive_amend import (
    assert_amend_scope,
    assert_not_period_locked,
    assert_pimas_amendable,
    plan_amend,
    stock_by_bcode,
)
from src.hq_receive.writers.receive_pimas import plan_receive

BILLNO = "BN691200001"


@pytest.fixture
def memory(monkeypatch):
    # Hermetic: the dev shell may carry live Supabase / PARTS9 settings — never use them.
    monkeypatch.setattr(db, "_use_memory", lambda: True)
    monkeypatch.setattr(db_v2, "_use_memory", lambda: True)
    _settings(monkeypatch, write_enabled=False)
    db._MEMORY.clear()
    db_v2._MEMORY_AMENDMENTS.clear()
    monkeypatch.setattr(service, "_MARK_CONFIRMED_RETRY_DELAYS", (0, 0))
    monkeypatch.setattr(
        service,
        "resolve_apmas_vendor",
        lambda a: {"acctno": str(a).strip(), "name": f"Vendor {str(a).strip()}"},
    )
    monkeypatch.setattr(
        receive_amend,
        "resolve_apmas_vendor",
        lambda a: {"acctno": str(a).strip(), "name": f"Vendor {str(a).strip()}"},
    )
    yield db
    db._MEMORY.clear()
    db_v2._MEMORY_AMENDMENTS.clear()


def _payload(**over: Any) -> dict[str, Any]:
    base = {
        "vendor_acctno": "V1",
        "vendor_name": "Vendor One",
        "vendor_billno": "INV-1",
        "vendor_bill_date": "2026-12-01",
        "receive_date": "2026-12-01",
        "vat_mode": "inclusive",
        "doc_type": "tax_invoice",
        "bill_net": 267.5,
        "lines": [
            {"bcode": "A1", "descr": "alpha", "ui": "ชิ้น", "bill_qty": 2, "received_qty": 2,
             "entry_mode": "price", "bill_price": 107},
            {"bcode": "B2", "descr": "beta", "ui": "ชิ้น", "bill_qty": 5, "received_qty": 5,
             "entry_mode": "price", "bill_price": 10.7, "iclow_id": 55, "po_docno": "PO1"},
        ],
    }
    base.update(over)
    return base


def _confirmed(memory) -> dict[str, Any]:
    rid = service.create_draft(_payload(), actor="tester")["receipt_id"]
    memory.mark_confirmed(rid, kcw_billno=BILLNO, pimas_billno=BILLNO, actor="tester", dry_run=False)
    return memory.get_receipt(rid)


def _unlocked(memory, *, reason: str = "ปลดล็อกทดสอบ") -> dict[str, Any]:
    """Confirmed then soft-unlocked — required before amend_receipt."""
    old = _confirmed(memory)
    return db_v2.unlock_receipt(old["receipt_id"], actor="tester", reason=reason)


def _edit_payload(old: dict[str, Any], **over: Any) -> dict[str, Any]:
    """What the key-in page posts back after loading the confirmed bill."""
    lines = []
    for ln in old["lines"]:
        lines.append({
            "line_no": ln["line_no"], "iclow_id": ln.get("iclow_id"), "bcode": ln["bcode"],
            "descr": ln["descr"], "ui": ln["ui"], "bill_qty": ln["bill_qty"],
            "received_qty": ln["received_qty"], "po_docno": ln.get("po_docno"),
            "entry_mode": "total", "line_total": ln["entry_total_inc_vat"],
            "line_discount_type": "baht", "line_discount_value": 0,
        })
    payload = {
        "vendor_acctno": old["vendor_acctno"], "vendor_billno": old["vendor_billno"],
        "vendor_bill_date": old["vendor_bill_date"], "receive_date": old["receive_date"],
        "vat_mode": "inclusive", "doc_type": "tax_invoice", "bill_net": float(old["net"]),
        "pay_method": "credit", "reason": "คีย์ราคาผิด", "lines": lines,
    }
    payload.update(over)
    return payload


def _settings(monkeypatch, *, write_enabled: bool):
    cfg = SimpleNamespace(write_enabled=write_enabled, hq_receive_require_supabase=False,
                          hq_receive_period_lock_through="")
    monkeypatch.setattr(service, "get_hq_receive_settings", lambda: cfg)
    monkeypatch.setattr(db_v2, "get_hq_receive_settings", lambda: cfg)
    monkeypatch.setattr(receive_amend, "get_hq_receive_settings", lambda: cfg)


def _enabled(monkeypatch):
    """Live-write mode with the in-memory store standing in for Supabase."""
    _settings(monkeypatch, write_enabled=True)
    monkeypatch.setattr(db_v2, "_require_supabase_active", lambda **kw: True)


# ---------------------------------------------------------------- pure rules


def test_line_no_survives_normalisation_and_diff_has_no_false_positives(memory):
    old = _confirmed(memory)
    assert [ln["line_no"] for ln in old["lines"]] == [10, 20]
    payload = _edit_payload(old)
    same = service._normalize_lines(payload["lines"], "inclusive")
    assert [ln["line_no"] for ln in same] == [10, 20]
    service._totals(same, {**payload, **service._header_body(payload, actor="t")})
    assert service.amendment_changes(old, {**old, "lines": same}) == []


def test_amendment_changes_lists_header_and_line_edits(memory):
    old = _confirmed(memory)
    payload = _edit_payload(old, vendor_billno="INV-2")
    payload["lines"][0]["line_total"] = 250.0
    payload["lines"] = payload["lines"][:1] + [
        {"bcode": "C3", "bill_qty": 1, "received_qty": 1, "entry_mode": "total", "line_total": 10.0}
    ]
    lines = service._normalize_lines(payload["lines"], "inclusive")
    lines[1]["line_no"] = None
    changes = service.amendment_changes(
        old, {**old, "vendor_billno": "INV-2", "lines": lines}
    )
    keys = {(c["scope"], c.get("action"), c.get("field")) for c in changes}
    assert ("header", None, "vendor_billno") in keys
    assert ("line", "changed", "line_total") in keys
    assert ("line", "added", None) in keys
    assert ("line", "removed", None) in keys


def test_scope_allows_po_line_edits_and_reports_po_changes(memory):
    old = _confirmed(memory)
    old_lines = assert_confirmable(old)
    new_ok = [dict(ln, entry_total_inc_vat=999.0) for ln in old_lines]
    assert_amend_scope(old_lines, new_ok)  # money only → fine
    assert receive_amend.po_changes(old_lines, new_ok) == []

    more = [dict(ln, received_qty=6, bill_qty=6, qty=6) if ln.get("iclow_id") else dict(ln) for ln in old_lines]
    assert_amend_scope(old_lines, more)
    ((c,),) = [receive_amend.po_changes(old_lines, more)]
    assert (c["iclow_id"], c["old_qty"], c["new_qty"]) == (55, 5.0, 6.0)

    dropped = [dict(ln) for ln in old_lines if not ln.get("iclow_id")]
    assert_amend_scope(old_lines, dropped)
    ((c,),) = [receive_amend.po_changes(old_lines, dropped)]
    assert c["removed"] is True and c["new_qty"] == 0.0

    dup = old_lines + [dict(old_lines[1])]
    with pytest.raises(HqReceiveError) as e:
        assert_amend_scope(old_lines, dup)
    assert e.value.code == "amend_po_duplicate"


def test_scope_blocks_credit_note_lines():
    line = {"bcode": "A", "bill_qty": 10, "received_qty": 9, "qty": 10, "variance_action": "credit_note"}
    with pytest.raises(HqReceiveError) as e:
        assert_amend_scope([line], [line])
    assert e.value.code == "amend_credit_note"


def test_stock_by_bcode_uses_received_incl_free_once():
    lines = [
        {"bcode": "A", "bill_qty": 23, "free_qty": 1, "received_qty": 24, "qty": 23},
        {"bcode": "A", "bill_qty": 1, "received_qty": 1, "qty": 1},
        {"bcode": "B", "bill_qty": 2, "received_qty": 2, "qty": 2},
    ]
    assert stock_by_bcode(lines) == {"A": 25.0, "B": 2.0}


@pytest.mark.parametrize(
    "patch,code",
    [
        ({"CANCELED": "Y"}, "pimas_canceled"),
        ({"PAID": "Y"}, "payable_paid"),
        ({"VOUCNO2": "PV001"}, "payable_paid"),
        ({"CHKAMT": 5}, "payable_paid"),
        ({"NOTENO": "PN-77"}, "payable_noted"),
        ({"POSTED1": "Y"}, "period_closed"),
        ({"DONE": "Y"}, "period_closed"),
        ({"ACCTNO": "OTHER"}, "pimas_out_of_sync"),
    ],
)
def test_pimas_guards_paid_noted_closed(patch, code):
    row = {"CANCELED": "N", "ACCTNO": "V1", "PAID": "N", "VOUCNO2": "", "CASHAMT": 0,
           "CHKAMT": 0, "NOTENO": "INV-1", "POSTED1": "N", "POSTED2": "N", "DONE": "N"}
    assert_pimas_amendable(row, old_noteno="INV-1", acctno="V1")
    with pytest.raises(HqReceiveError) as e:
        assert_pimas_amendable({**row, **patch}, old_noteno="INV-1", acctno="V1")
    assert e.value.code == code


def test_pimas_amendable_allows_empty_noteno_when_vendor_invoice_in_supabase():
    """New HQ-receive posts leave NOTENO null; vendor invoice is BILLNO / overlay."""
    row = {
        "CANCELED": "N",
        "ACCTNO": "V1",
        "PAID": "N",
        "VOUCNO2": "",
        "CASHAMT": 0,
        "CHKAMT": 0,
        "NOTENO": "",
        "POSTED1": "N",
        "POSTED2": "N",
        "DONE": "N",
    }
    assert_pimas_amendable(row, old_noteno="INV-1", acctno="V1")


def test_amend_renames_truncated_vendor_billno_identity(memory, monkeypatch):
    """New-shape: PARTS9 BILLNO is the trunc vendor — rename in place (no cancel)."""
    _enabled(monkeypatch)
    old = _confirmed(memory)
    old = {
        **old,
        "pimas_billno": "INV-1",
        "kcw_billno": BILLNO,
        "vendor_billno": "INV-1",
    }
    memory._MEMORY[old["receipt_id"]] = old
    conn = _conn_for(old, BILLNO="INV-1", NOTENO="")
    conn.iclow[55]["RCVDNO"] = "INV-1"
    _wire_writer(monkeypatch, conn)
    new = {**_amended(old, lambda ls: ls), "vendor_billno": "IV261200066"}
    out = receive_amend.amend_vendor_receive(old, new, operator="t")
    assert out["status"] == "amended"
    assert out["vendor_billno_renamed"] is True
    assert out["old_pimas_billno"] == "INV-1"
    assert out["pimas_billno"] == "IV261200066"
    assert conn.pimas["BILLNO"] == "IV261200066"
    assert conn.iclow[55]["RCVDNO"] == "IV261200066"
    assert conn.pidet_renames == [("INV-1", "IV261200066")]
    # Billno-only edit: no stock / PO consumption churn.
    assert out["stock_changes"] == []
    assert out["po_changes"] == []
    assert not conn.sql("UPDATE dbo.ICMAS SET")


def test_amend_vendor_only_updates_pimas_acctno(memory, monkeypatch):
    """Wrong AP code: move unpaid bill 7TYI→7TYI2 without stock/PO churn."""
    _enabled(monkeypatch)
    old = _confirmed(memory)
    old = {
        **old,
        "pimas_billno": "INV-1",
        "kcw_billno": BILLNO,
        "vendor_billno": "INV-1",
        "vendor_acctno": "7TYI",
        "vendor_name": "TYI HQ",
    }
    memory._MEMORY[old["receipt_id"]] = old
    conn = _conn_for(old, BILLNO="INV-1", NOTENO="", ACCTNO="7TYI")
    conn.apmas = {"7TYI2": "TYI Branch 2"}
    _wire_writer(monkeypatch, conn)
    new = {
        **_amended(old, lambda ls: ls),
        "vendor_acctno": "7TYI2",
        "vendor_name": "TYI Branch 2",
    }
    out = receive_amend.amend_vendor_receive(old, new, operator="t")
    assert out["status"] == "amended"
    assert out["stock_changes"] == []
    assert out["po_changes"] == []
    assert conn.pimas["ACCTNO"] == "7TYI2"
    assert conn.pimas["ACCTNAME"] == "TYI Branch 2"
    ((upd_sql, p),) = conn.sql("UPDATE dbo.PIMAS SET JOURMODE")
    assert "ACCTNO = :acctno" in upd_sql
    assert p["acctno"] == "7TYI2"
    pidet_updates = conn.sql("UPDATE dbo.PIDET SET JOURMODE")
    assert pidet_updates
    assert all(params.get("acctno") == "7TYI2" for _, params in pidet_updates)


def _waiting(iclow_id, bcode, vendor, **over):
    return {"ID": iclow_id, "BCODE": bcode, "VENDOR": vendor, "QTY": 1.0, "ORDERED": "N",
            "RECEIVED": "N", "CANCELED": "N", "RCVDNO": "", **over}


def _amend_creditor(memory, monkeypatch, *, vendor="V1", newer=None, rows=(), **line_over):
    """Move the bill V1→V2 with A1's product file on ``vendor``."""
    _enabled(monkeypatch)
    old = _confirmed(memory)
    conn = _conn_for(old)
    conn.icmas["A1"]["VENDOR"] = vendor
    conn.icmas["B2"]["VENDOR"] = "V1"
    conn.newer_bill = newer or {}
    conn.iclow.update({r["ID"]: r for r in rows})
    _wire_writer(monkeypatch, conn)
    new = {**_new_receipt(old, **line_over), "vendor_acctno": "V2", "vendor_name": "Vendor V2"}
    return conn, receive_amend.amend_vendor_receive(old, new, operator="t")


def test_creditor_change_moves_product_file_and_waiting_rows_only(memory, monkeypatch):
    monkeypatch.setattr(receive_amend.vendor_tax, "load_tax_identity", lambda *a, **k: {})
    conn, out = _amend_creditor(memory, monkeypatch, rows=[
        _waiting(90, "A1", "V1"),
        _waiting(91, "A1", "V1", ORDERED="Y"),
        _waiting(92, "A1", "V3"),
        _waiting(93, "C3", "V1"),
    ])
    assert [conn.icmas[b]["VENDOR"] for b in ("A1", "B2")] == ["V2", "V2"]
    assert {i: conn.iclow[i]["VENDOR"] for i in (90, 91, 92, 93)} == {
        90: "V2", 91: "V1", 92: "V3", 93: "V1"
    }
    assert out["vendor_changes"] == [
        {"bcode": "A1", "old_vendor": "V1", "new_vendor": "V2", "waiting_rows": 1},
        {"bcode": "B2", "old_vendor": "V1", "new_vendor": "V2", "waiting_rows": 0},
    ]
    assert out["stock_changes"] == [] and out["po_changes"] == [] and out["warnings"] == []


@pytest.mark.parametrize("line_over", [{}, {"line_total": 250.0}])
@pytest.mark.parametrize("case", [{"vendor": "V9"}, {"newer": {"A1": "INV-LATER"}}])
def test_creditor_change_keeps_later_or_deliberate_vendor(memory, monkeypatch, case, line_over):
    """Also when the same edit moves the cost, which used to stamp VENDOR by itself."""
    conn, out = _amend_creditor(
        memory, monkeypatch, rows=[_waiting(90, "A1", "V1")], **case, **line_over
    )
    assert conn.icmas["A1"]["VENDOR"] == case.get("vendor", "V1")
    assert conn.iclow[90]["VENDOR"] == "V1"
    assert conn.icmas["B2"]["VENDOR"] == "V2"
    assert [c["bcode"] for c in out["vendor_changes"]] == ["B2"]
    assert any("เจ้าหนี้ในแฟ้มสินค้า A1" in w for w in out["warnings"])


def test_creditor_change_fixes_waiting_row_when_product_already_corrected(memory, monkeypatch):
    conn, out = _amend_creditor(memory, monkeypatch, vendor="V2", rows=[_waiting(90, "A1", "V1")])
    assert conn.icmas["A1"]["VENDOR"] == "V2"
    assert conn.iclow[90]["VENDOR"] == "V2"
    assert out["vendor_changes"][0]["waiting_rows"] == 1


def test_amend_heals_stale_bn_after_parts9_vendor_rename(memory, monkeypatch):
    """Ticket 7SRI / KBN691200310: overlay pimas_billno still BN* after PARTS9 → vendor.

    Amend must find the row by vendor BILLNO (or REMARKS KBN), heal overlay identity,
    and rewrite money in place — no second stock / AP / tax post.
    """
    _enabled(monkeypatch)
    old = _confirmed(memory)
    old = {
        **old,
        "pimas_billno": "BN691200310",
        "kcw_billno": "KBN691200310",
        "vendor_billno": "0IS69120103",
        "vendor_acctno": "7SRI",
    }
    memory._MEMORY[old["receipt_id"]] = old
    conn = _conn_for(
        old,
        BILLNO="0IS69120103",
        NOTENO="",
        ACCTNO="7SRI",
        REMARKS="KBN691200310 04/12/69",
    )
    conn.iclow[55]["RCVDNO"] = "0IS69120103"
    _wire_writer(monkeypatch, conn)

    new = _new_receipt(old, line_total=250.0)
    new["vendor_billno"] = "0IS69120103"
    out = receive_amend.amend_vendor_receive(old, new, operator="t")
    assert out["status"] == "amended"
    assert out["pimas_billno_healed"] is True
    assert out["vendor_billno_renamed"] is False
    assert out["old_pimas_billno"] == "BN691200310"
    assert out["pimas_billno"] == "0IS69120103"
    assert out["kcw_billno"] == "KBN691200310"
    assert conn.pimas["BILLNO"] == "0IS69120103"
    # No BILLNO rename on PARTS9 (already vendor invoice).
    assert getattr(conn, "pidet_renames", []) == []
    assert out["po_changes"] == []
    assert out["stock_changes"] == []


def test_amend_catchup_when_parts9_already_has_target_net(memory, monkeypatch):
    """7SRI / OIS69120103 reopen: PARTS9 already exclusive net; overlay still inclusive.

    Overlay 2,680 (incl) → amend to 2,867.60 (excl). PARTS9 AFTERTAX already 2,867.60.
    Allow catch-up in place; still refuse when PARTS9 matches neither old nor new.
    """
    _enabled(monkeypatch)
    rid = service.create_draft(
        {
            "vendor_acctno": "7SRI",
            "vendor_name": "ศิรเทพ",
            "vendor_billno": "0IS69120103",
            "vendor_bill_date": "2026-12-03",
            "receive_date": "2026-12-03",
            "vat_mode": "inclusive",
            "doc_type": "tax_invoice",
            "bill_net": 2680.0,
            "lines": [
                {
                    "bcode": "A1",
                    "descr": "filter",
                    "ui": "ชิ้น",
                    "bill_qty": 36,
                    "received_qty": 36,
                    "entry_mode": "total",
                    "line_total": 2680.0,
                },
            ],
        },
        actor="tester",
    )["receipt_id"]
    memory.mark_confirmed(
        rid,
        kcw_billno="KBN691200310",
        pimas_billno="0IS69120103",
        actor="tester",
        dry_run=False,
    )
    old = memory.get_receipt(rid)
    assert float(old["net"]) == pytest.approx(2680.0)

    # Same line totals under exclusive → 2680 + 7% = 2867.60
    payload = {
        "vendor_acctno": "7SRI",
        "vendor_billno": "0IS69120103",
        "vendor_bill_date": "2026-12-03",
        "receive_date": "2026-12-03",
        "vat_mode": "exclusive",
        "doc_type": "tax_invoice",
        "bill_net": 2867.60,
        "pay_method": "credit",
        "reason": "แก้รูปแบบ VAT จากรวมเป็นไม่รวม",
        "lines": [
            {
                "line_no": old["lines"][0]["line_no"],
                "bcode": "A1",
                "descr": "filter",
                "ui": "ชิ้น",
                "bill_qty": 36,
                "received_qty": 36,
                "entry_mode": "total",
                "line_total": 2680.0,
                "line_discount_type": "baht",
                "line_discount_value": 0,
            },
        ],
    }
    lines = service._normalize_lines(payload["lines"], "exclusive")
    head = service._header_body(payload, actor="t")
    totals = service._totals(lines, {**payload, **head})
    new = {
        **old,
        **head,
        "lines": lines,
        **{k: totals[k] for k in ("subtotal", "discount", "vat", "net", "rounding_adj", "net_adjust")},
    }
    assert float(new["net"]) == pytest.approx(2867.60)

    # PARTS9 already at the corrected exclusive net (overlay still 2680).
    conn = _conn_for(old, BILLNO="0IS69120103", NOTENO="", ACCTNO="7SRI", AFTERTAX=2867.60)
    conn.iclow.clear()
    _wire_writer(monkeypatch, conn)
    out = receive_amend.amend_vendor_receive(old, new, operator="t")
    assert out["status"] == "amended"
    assert out["aftertax"] == pytest.approx(2867.60)
    assert out["old_aftertax"] == pytest.approx(2680.0)
    assert out["stock_changes"] == []
    assert not conn.sql("INSERT INTO dbo.PIMAS")
    ((_, p),) = conn.sql("UPDATE dbo.PIMAS SET JOURMODE")
    assert p["aftertax"] == pytest.approx(2867.60)

    # Still refuse when PARTS9 matches neither overlay nor the amended target.
    conn_bad = _conn_for(old, BILLNO="0IS69120103", NOTENO="", ACCTNO="7SRI", AFTERTAX=999.0)
    conn_bad.iclow.clear()
    _wire_writer(monkeypatch, conn_bad)
    with pytest.raises(HqReceiveError) as e:
        receive_amend.amend_vendor_receive(old, new, operator="t")
    assert e.value.code == "pimas_out_of_sync"
    assert "ไม่ตรงกับยอดที่กำลังบันทึก" in e.value.message
    assert not conn_bad.sql("UPDATE dbo.PIMAS SET JOURMODE")


def test_amend_renames_when_vendor_invoice_starts_with_bn(memory, monkeypatch):
    """Real supplier invoices that start with BN are still new-shape (KBN ≠ PARTS9)."""
    _enabled(monkeypatch)
    old = _confirmed(memory)
    old = {
        **old,
        "pimas_billno": "BN691299999",
        "kcw_billno": "KBN691200001",
        "vendor_billno": "BN691299999",
    }
    memory._MEMORY[old["receipt_id"]] = old
    conn = _conn_for(old, BILLNO="BN691299999", NOTENO="")
    conn.iclow[55]["RCVDNO"] = "BN691299999"
    _wire_writer(monkeypatch, conn)
    new = {**_amended(old, lambda ls: ls), "vendor_billno": "BN691288888"}
    out = receive_amend.amend_vendor_receive(old, new, operator="t")
    assert out["pimas_billno"] == "BN691288888"
    assert out["vendor_billno_renamed"] is True
    assert conn.pimas["BILLNO"] == "BN691288888"
    assert conn.iclow[55]["RCVDNO"] == "BN691288888"
    assert out["kcw_billno"] == "KBN691200001"


def test_amend_renames_vendor_billno_keeping_internal_space(memory, monkeypatch):
    """Ticket shape: A233432 → 'A 233432' (space kept; PARTS9 BILLNO renamed in place)."""
    _enabled(monkeypatch)
    old = _confirmed(memory)
    old = {
        **old,
        "pimas_billno": "A233432",
        "kcw_billno": "KBN691200662",
        "vendor_billno": "A233432",
    }
    memory._MEMORY[old["receipt_id"]] = old
    conn = _conn_for(old, BILLNO="A233432", NOTENO="")
    conn.iclow[55]["RCVDNO"] = "A233432"
    _wire_writer(monkeypatch, conn)
    new = {**_amended(old, lambda ls: ls), "vendor_billno": "A 233432"}
    out = receive_amend.amend_vendor_receive(old, new, operator="t")
    assert out["vendor_billno_renamed"] is True
    assert out["old_pimas_billno"] == "A233432"
    assert out["pimas_billno"] == "A 233432"
    assert conn.pimas["BILLNO"] == "A 233432"
    assert conn.iclow[55]["RCVDNO"] == "A 233432"
    assert out["stock_changes"] == []
    assert out["po_changes"] == []


def test_amend_refuses_duplicate_vendor_billno_on_rename(memory, monkeypatch):
    _enabled(monkeypatch)
    old = _confirmed(memory)
    old = {
        **old,
        "pimas_billno": "INV-1",
        "kcw_billno": BILLNO,
        "vendor_billno": "INV-1",
    }
    memory._MEMORY[old["receipt_id"]] = old
    conn = _conn_for(old, BILLNO="INV-1", NOTENO="")
    _wire_writer(monkeypatch, conn)

    def clash_execute(stmt, params=None):
        sql = " ".join(str(stmt).split())
        params = dict(params or {})
        conn.log.append((sql, params))
        if (
            "FROM dbo.PIMAS" in sql
            and "AS BILLNO" in sql
            and "<> :bn" not in sql
            and "AS PAID" not in sql
            and params.get("b") == "IV261200066"
        ):
            return _Res([{"BILLNO": "IV261200066"}])
        if "FROM dbo.PIMAS" in sql and "AS PAID" in sql:
            return _Res([conn.pimas])
        if "FROM dbo.PIDET" in sql:
            return _Res(conn.pidet)
        if "FROM dbo.PIMAS" in sql and "<> :bn" in sql:
            return _Res([])
        if "FROM dbo.ICMAS" in sql:
            return _Res([dict(conn.icmas[params["bcode"]])])
        return _Res([], rowcount=1)

    conn.execute = clash_execute
    new = {**_amended(old, lambda ls: ls), "vendor_billno": "IV261200066"}
    with pytest.raises(HqReceiveError) as e:
        receive_amend.amend_vendor_receive(old, new, operator="t")
    assert e.value.code == "duplicate_vendor_bill"


def test_service_amend_vendor_billno_only_persists_and_audits(memory, monkeypatch):
    from src.hq_receive.legacy_text import clean_vendor_billno

    _enabled(monkeypatch)
    old = _unlocked(memory)
    rid = old["receipt_id"]
    # Simulate new-shape overlay (PARTS9 key = trunc vendor; KBN separate).
    memory._MEMORY[rid].update(
        pimas_billno="INV-1", kcw_billno=BILLNO, vendor_billno="INV-1"
    )
    old = memory.get_receipt(rid)
    payload = _edit_payload(old, vendor_billno="IV261200066", reason="แก้เลขบิลเจ้าหนี้")

    def fake_amend(o, n, *, operator, **_kw):
        assert clean_vendor_billno(n.get("vendor_billno")) == "IV261200066"
        return {
            "dry_run": False,
            "status": "amended",
            "pimas_billno": "IV261200066",
            "old_pimas_billno": "INV-1",
            "vendor_billno_renamed": True,
            "aftertax": float(o["net"]),
            "old_aftertax": float(o["net"]),
            "beforetax": float(o.get("subtotal") or 0),
            "tax": float(o.get("vat") or 0),
            "warnings": [],
            "stock_changes": [],
            "cost_changes": [],
            "po_changes": [],
        }

    monkeypatch.setattr(service, "amend_vendor_receive", fake_amend)
    retargeted = []
    monkeypatch.setattr(
        db, "retarget_source_pimas_billno",
        lambda a, b: retargeted.append((a, b)) or {"claims": 0, "credit_notes": 0},
    )
    out = service.amend_receipt(rid, payload, actor="สมชาย")
    saved = memory.get_receipt(rid)
    assert saved["vendor_billno"] == "IV261200066"
    assert saved["pimas_billno"] == "IV261200066"
    assert saved["kcw_billno"] == BILLNO
    assert saved["status"] == "confirmed"
    (audit,) = db_v2.list_amendments(rid)
    assert any(c.get("field") == "vendor_billno" for c in audit["changes"])
    assert audit["before"]["header"]["vendor_billno"] == "INV-1"
    assert audit["after"]["header"]["vendor_billno"] == "IV261200066"
    assert audit["parts9"]["vendor_billno_renamed"] is True
    assert retargeted == [("INV-1", "IV261200066")]
    assert out["dry_run"] is False


def test_period_lock_setting(monkeypatch):
    live = SimpleNamespace(hq_receive_period_lock_through="2026-11-30")
    monkeypatch.setattr(receive_amend, "get_hq_receive_settings", lambda: live)
    assert_not_period_locked("2026-12-01")
    with pytest.raises(HqReceiveError) as e:
        assert_not_period_locked("2026-12-01", "2026-11-30")
    assert e.value.code == "period_closed"


def _new_receipt(old, *, lines_patch=None, **line_over):
    payload = _edit_payload(old)
    payload["lines"][0].update(line_over)
    for patch in lines_patch or []:
        payload["lines"].append(patch)
    net = sum(float(l["line_total"]) for l in payload["lines"])
    payload["bill_net"] = round(net, 2)
    lines = service._normalize_lines(payload["lines"], "inclusive")
    head = service._header_body(payload, actor="t")
    totals = service._totals(lines, {**payload, **head})
    return {**old, **head, "lines": lines, "po_docnos": ["PO1"],
            **{k: totals[k] for k in ("subtotal", "discount", "vat", "net", "rounding_adj", "net_adjust")}}


def test_plan_amend_reports_stock_and_cost_delta(memory):
    old = _confirmed(memory)
    plan = plan_amend(old, _new_receipt(old, bill_qty=3, received_qty=3, line_total=330.0))
    assert [(c["bcode"], c["delta"]) for c in plan["stock_changes"]] == [("A1", 1.0)]
    assert [c["bcode"] for c in plan["cost_changes"]] == ["A1"]
    assert plan["aftertax"] == pytest.approx(383.5)


# ----------------------------------------------------- PARTS9 writer (fake SQL)


class _Res:
    def __init__(self, rows=None, rowcount=1):
        self._rows = rows or []
        self.rowcount = rowcount

    def mappings(self):
        return self

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return list(self._rows)


class FakeConn:
    """KSS stand-in. ``pidet_trigger`` mimics trg_PIDET_sync_icmas_qtyoh2: every PIDET
    insert / update / cancel moves ICMAS.QTYOH2 by the ledger change, inside the statement."""

    def __init__(self, *, pimas, pidet, icmas, iclow=None, pidet_trigger=False):
        self.pimas, self.pidet, self.icmas = pimas, pidet, icmas
        self.iclow: dict[int, dict] = iclow or {}
        self.pidet_trigger = pidet_trigger
        self.log: list[tuple[str, dict]] = []

    def _ledger(self, bcode, qty):
        if self.pidet_trigger and bcode in self.icmas:
            self.icmas[bcode]["QTYOH2"] = round(self.icmas[bcode]["QTYOH2"] + qty, 4)

    def _pidet_write(self, sql, params):
        rows = {int(r["LINE"]): r for r in self.pidet}
        row = rows.get(int(params.get("line") or 0))
        if sql.startswith("INSERT INTO dbo.PIDET"):
            self.pidet.append({"LINE": params["line"], "BCODE": params["bcode"],
                               "QTY": params["qty"], "CANCELED": "N"})
            self._ledger(params["bcode"], params["qty"])
            return _Res([], rowcount=1)
        if row is None:
            return _Res([], rowcount=0)
        if row["CANCELED"] != "Y":
            self._ledger(row["BCODE"], -row["QTY"])
        if "SET CANCELED = 'Y'" in sql:
            row["CANCELED"] = "Y"
        else:
            row.update(BCODE=params["bcode"], QTY=params["qty"], CANCELED="N")
            self._ledger(row["BCODE"], row["QTY"])
        return _Res([], rowcount=1)

    def _iclow(self, sql, params):
        row = self.iclow.get(int(params.get("iclow_id") or 0))
        if row is None:
            return _Res([], rowcount=0)
        is_open = row["RECEIVED"] != "Y" and row["CANCELED"] != "Y"
        if sql.startswith("SELECT"):
            if "AS RCVDNO" in sql or is_open:
                return _Res([dict(row)])
            return _Res([])
        if "SET RECEIVED = 'N'" in sql:
            if row["RECEIVED"] != "Y" or row["RCVDNO"] != params["bn"]:
                return _Res([], rowcount=0)
            row.update(RECEIVED="N", RCVDNO="")
        elif not is_open:
            return _Res([], rowcount=0)
        elif "SET RECEIVED = 'Y'" in sql:
            row.update(RECEIVED="Y", RCVDNO=params["rcvdno"])
        elif "SET QTY" in sql:
            row["QTY"] = params["qty"]
        return _Res([], rowcount=1)

    def execute(self, stmt, params=None):
        sql = " ".join(str(stmt).split())
        params = dict(params or {})
        self.log.append((sql, params))
        if "dbo.ICLOW" in sql and "iclow_id" in params:
            return self._iclow(sql, params)
        if "UPDATE dbo.ICLOW" in sql and "SET VENDOR" in sql:
            assert all(f"COALESCE({c},'')))) <> 'Y'" in sql for c in ("ORDERED", "RECEIVED", "CANCELED"))
            hit = [
                r for r in self.iclow.values()
                if r.get("BCODE") == params["bcode"] and r.get("VENDOR") == params["old_vendor"]
                and "Y" not in (r.get("ORDERED"), r["RECEIVED"], r["CANCELED"])
            ]
            for row in hit:
                row["VENDOR"] = params["vendor"]
            return _Res([], rowcount=len(hit))
        if "UPDATE dbo.ICLOW" in sql and "SET RCVDNO" in sql:
            old_rcvd = params.get("old_rcvd")
            new_rcvd = params.get("new_rcvd")
            n = 0
            for row in self.iclow.values():
                if row.get("RECEIVED") == "Y" and row.get("RCVDNO") == old_rcvd:
                    row["RCVDNO"] = new_rcvd
                    n += 1
            return _Res([], rowcount=n)
        if "FROM dbo.PIMAS" in sql and "AS PAID" in sql:
            if not self.pimas:
                return _Res([])
            cur = str(self.pimas.get("BILLNO") or "").strip()
            if "REMARKS" in sql and "LIKE" in sql:
                pfx = str(params.get("pfx") or "").rstrip("%")
                remarks = str(self.pimas.get("REMARKS") or "")
                if pfx and remarks.upper().startswith(pfx.upper()):
                    if params.get("a") and str(self.pimas.get("ACCTNO") or "").strip() != params["a"]:
                        return _Res([])
                    return _Res([self.pimas])
                return _Res([])
            want = str(params.get("bn") or "").strip()
            if want and cur != want:
                return _Res([])
            if params.get("a") and str(self.pimas.get("ACCTNO") or "").strip() != params["a"]:
                return _Res([])
            return _Res([self.pimas])
        if "FROM dbo.PIDET" in sql and "latest_billno" not in sql:
            want = str(params.get("bn") or "").strip()
            if want and want != str(self.pimas.get("BILLNO") or "").strip():
                return _Res([])
            return _Res(self.pidet)
        if "FROM dbo.PIMAS" in sql and "<> :bn" in sql:
            return _Res([])
        # Global BILLNO clash check used by purchase rename (no <> :bn).
        if (
            "FROM dbo.PIMAS" in sql
            and "AS BILLNO" in sql
            and "<> :bn" not in sql
            and "AS PAID" not in sql
            and params.get("b")
        ):
            want = str(params.get("b") or "").strip()
            if want and str(self.pimas.get("BILLNO") or "").strip() == want:
                if str(self.pimas.get("CANCELED") or "N").upper() != "Y":
                    return _Res([{"BILLNO": want}])
            return _Res([])
        if "latest_billno" in sql:
            bcode = str(params.get("bcode") or "").strip()
            active = [
                r for r in self.pidet
                if str(r.get("BCODE") or "").strip() == bcode and str(r.get("CANCELED") or "N") != "Y"
            ]
            if not active:
                return _Res([])
            return _Res([{
                "latest_billno": getattr(self, "newer_bill", {}).get(bcode)
                or str(self.pimas.get("BILLNO") or "").strip(),
                "billdate": getattr(self, "newer_date", None),
                "jourmode": str(self.pimas.get("JOURMODE") or "1"),
            }])
        if "jm0_billno" in sql:
            return _Res([])
        if "FROM dbo.ICMAS" in sql:
            return _Res([dict(self.icmas[params["bcode"]])])
        if "FROM dbo.APMAS" in sql:
            want = str(params.get("a") or "").strip()
            names = getattr(self, "apmas", None) or {}
            if want in names:
                return _Res([{"ACCTNO": want, "ACCTNAME": names[want]}])
            # Default: any code exists as "Vendor <acct>".
            if want:
                return _Res([{"ACCTNO": want, "ACCTNAME": f"Vendor {want}"}])
            return _Res([])
        if sql.startswith("UPDATE dbo.PIDET") and "SET BILLNO" in sql:
            old_bn = params.get("old_bn")
            new_bn = params.get("new_bn")
            n = 0
            for row in self.pidet:
                # FakeConn PIDET rows do not store BILLNO; treat all as this bill.
                _ = old_bn
                n += 1
            self.pidet_renames = getattr(self, "pidet_renames", [])
            self.pidet_renames.append((old_bn, new_bn))
            return _Res([], rowcount=n)
        if sql.startswith(("UPDATE dbo.PIDET", "INSERT INTO dbo.PIDET")):
            return self._pidet_write(sql, params)
        if sql.startswith("UPDATE dbo.PIMAS") and "SET PO =" in sql:
            self.po_retargets = getattr(self, "po_retargets", [])
            self.po_retargets.append((params.get("old_bn"), params.get("new_bn")))
            return _Res([], rowcount=0)
        if sql.startswith("UPDATE dbo.PIMAS") and "SET BILLNO" in sql and "JOURMODE" not in sql:
            self.pimas["BILLNO"] = params.get("new_bn")
            return _Res([], rowcount=1)
        if sql.startswith("UPDATE dbo.PIMAS") and "SET JOURMODE" in sql:
            if "acctno" in params:
                self.pimas["ACCTNO"] = params["acctno"]
            if "acctname" in params:
                self.pimas["ACCTNAME"] = params["acctname"]
            return _Res([], rowcount=1)
        if sql.startswith("UPDATE dbo.ICMAS SET") and params.get("bcode") in self.icmas:
            if "qty" in params:
                self.icmas[params["bcode"]]["QTYOH2"] = params["qty"]
            if "cost" in params:
                self.icmas[params["bcode"]]["COSTLAST"] = params["cost"]
            if "costnet" in params:
                self.icmas[params["bcode"]]["COSTNET"] = params["costnet"]
            if "costset1" in params:
                self.icmas[params["bcode"]]["COSTSET1"] = params["costset1"]
            if "datelast" in params:
                self.icmas[params["bcode"]]["DATELAST"] = params["datelast"]
            if "vendor" in params:
                self.icmas[params["bcode"]]["VENDOR"] = params["vendor"]
            if "isvat" in params:
                self.icmas[params["bcode"]]["ISVAT"] = params["isvat"]
        return _Res([], rowcount=1)

    def sql(self, needle):
        return [(s, p) for s, p in self.log if needle in s]


def _wire_writer(monkeypatch, conn):
    @contextmanager
    def begin():
        yield conn

    monkeypatch.setattr(receive_amend, "writer_engine_for_branch", lambda b: SimpleNamespace(begin=begin))
    monkeypatch.setattr(receive_amend, "_fetch_icmas_row", lambda c, b: {"PCODE": "P", "MCODE": "M", "UI1": "pc"})


def _conn_for(old, iclow=None, pidet_trigger=False, **pimas_over):
    plan = plan_receive(old)
    pimas = {"BILLNO": BILLNO, "BILLDATE": None, "ACCTNO": "V1", "NOTENO": "INV-1",
             "AFTERTAX": plan["aftertax"], "PAID": "N", "VOUCNO2": "",
             "CASHAMT": 0, "CHKAMT": 0, "CANCELED": "N", "POSTED1": "N", "POSTED2": "N", "DONE": "N"}
    pimas.update(pimas_over)
    pidet = [
        {"LINE": 10 * i, "BCODE": ln["bcode"], "QTY": ln["qty"], "CANCELED": "N"}
        for i, ln in enumerate(plan["lines"], start=1)
    ]
    icmas = {"C3": {"QTYOH2": 1.0, "COSTLAST": 0.0, "ISVAT": "Y"}}
    for ln in plan["lines"]:
        bcode = str(ln.get("bcode") or "").strip()
        if bcode:
            icmas[bcode] = {
                "QTYOH2": 10.0 if bcode == "A1" else 50.0,
                "COSTLAST": ln["cost"],
                "ISVAT": "Y",
            }
    icmas.setdefault("A1", {"QTYOH2": 10.0, "COSTLAST": 0.0, "ISVAT": "Y"})
    icmas.setdefault("B2", {"QTYOH2": 50.0, "COSTLAST": 0.0, "ISVAT": "Y"})
    icmas.setdefault("C3", {"QTYOH2": 1.0, "COSTLAST": 0.0, "ISVAT": "Y"})
    # Default: the confirm fully received PO line 55 (open 5) and stamped it with this BN.
    if iclow is None:
        iclow = {55: {"ID": 55, "QTY": 5.0, "RECEIVED": "Y", "CANCELED": "N", "RCVDNO": BILLNO}}
    return FakeConn(pimas=pimas, pidet=pidet, icmas=icmas, iclow=iclow, pidet_trigger=pidet_trigger)


def _amended(old, lines_payload):
    payload = _edit_payload(old)
    payload["lines"] = lines_payload(payload["lines"])
    payload["bill_net"] = round(sum(float(l["line_total"]) for l in payload["lines"]), 2)
    lines = service._normalize_lines(payload["lines"], "inclusive")
    head = service._header_body(payload, actor="t")
    totals = service._totals(lines, {**payload, **head})
    return {**old, **head, "lines": lines,
            **{k: totals[k] for k in ("subtotal", "discount", "vat", "net", "rounding_adj", "net_adjust")}}


def test_amend_removing_stamped_po_line_reopens_po_and_returns_stock(memory, monkeypatch):
    _enabled(monkeypatch)
    old = _confirmed(memory)
    conn = _conn_for(old)
    _wire_writer(monkeypatch, conn)
    new = _amended(old, lambda ls: ls[:1])
    out = receive_amend.amend_vendor_receive(old, new, operator="t")

    assert conn.iclow[55]["RECEIVED"] == "N" and not conn.iclow[55]["RCVDNO"]
    assert conn.iclow[55]["QTY"] == 5.0  # whole PO line is ค้างรับ again
    assert {c["bcode"]: c["delta"] for c in out["stock_changes"]} == {"B2": -5.0}
    assert out["aftertax"] == pytest.approx(214.0)
    ((_, p),) = conn.sql("UPDATE dbo.PIMAS SET JOURMODE")
    assert p["lines"] == 1
    ((_, c),) = conn.sql("UPDATE dbo.PIDET SET CANCELED = 'Y'")
    assert c["line"] == 20
    assert [x["iclow_id"] for x in out["po_changes"]] == [55]


def test_amend_reducing_partially_received_po_line_returns_open_qty(memory, monkeypatch):
    _enabled(monkeypatch)
    old = _confirmed(memory)
    # The confirm only reduced ICLOW (open was 8 → 3 left, not stamped).
    conn = _conn_for(old, iclow={55: {"ID": 55, "QTY": 3.0, "RECEIVED": "N", "CANCELED": "N", "RCVDNO": ""}})
    _wire_writer(monkeypatch, conn)

    def fewer(ls):
        ls[1].update(bill_qty=2, received_qty=2, line_total=21.4)
        return ls

    out = receive_amend.amend_vendor_receive(old, _amended(old, fewer), operator="t")
    # 3 + 5 back = 8 open, then 2 consumed again = 6 ค้างรับ
    assert conn.iclow[55]["QTY"] == pytest.approx(6.0)
    assert conn.iclow[55]["RECEIVED"] == "N"
    assert {c["bcode"]: c["delta"] for c in out["stock_changes"]} == {"B2": -3.0}


def test_amend_swap_po_line_for_correct_product(memory, monkeypatch):
    _enabled(monkeypatch)
    old = _confirmed(memory)
    conn = _conn_for(old)
    conn.iclow[77] = {"ID": 77, "QTY": 5.0, "RECEIVED": "N", "CANCELED": "N", "RCVDNO": ""}
    _wire_writer(monkeypatch, conn)

    def swap(ls):
        ls[1] = {"iclow_id": 77, "po_docno": "PO2", "bcode": "C3", "descr": "gamma", "bill_qty": 5,
                 "received_qty": 5, "entry_mode": "total", "line_total": 53.5}
        return ls

    out = receive_amend.amend_vendor_receive(old, _amended(old, swap), operator="t")
    assert conn.iclow[55]["RECEIVED"] == "N"  # wrong product's PO is ค้างรับ again
    assert conn.iclow[77]["RECEIVED"] == "Y" and conn.iclow[77]["RCVDNO"] == BILLNO
    assert {c["bcode"]: c["delta"] for c in out["stock_changes"]} == {"B2": -5.0, "C3": 5.0}


def _swap_b2_to_c3(ls):
    ls[1] = {"bcode": "C3", "descr": "gamma", "bill_qty": 5, "received_qty": 5,
             "entry_mode": "total", "line_total": 53.5}
    return ls


def test_amend_wrong_code_swap_with_pidet_trigger_applies_stock_once(memory, monkeypatch):
    """BN691200353: wrong code's on-hand is exactly what this bill added (rest sold)."""
    _enabled(monkeypatch)
    old = _confirmed(memory)
    conn = _conn_for(old, pidet_trigger=True)
    conn.icmas["B2"]["QTYOH2"] = 5.0
    _wire_writer(monkeypatch, conn)
    out = receive_amend.amend_vendor_receive(old, _amended(old, _swap_b2_to_c3), operator="t")
    assert conn.icmas["B2"]["QTYOH2"] == 0.0
    assert conn.icmas["C3"]["QTYOH2"] == 6.0
    assert {c["bcode"]: (c["qtyoh2_before"], c["qtyoh2_after"]) for c in out["stock_changes"]} == {
        "B2": (5.0, 0.0), "C3": (1.0, 6.0)
    }


@pytest.mark.parametrize("pidet_trigger", [False, True])
def test_amend_qty_increase_adds_stock_once(memory, monkeypatch, pidet_trigger):
    _enabled(monkeypatch)
    old = _confirmed(memory)
    conn = _conn_for(old, pidet_trigger=pidet_trigger)
    _wire_writer(monkeypatch, conn)
    new = _new_receipt(old, bill_qty=3, received_qty=3, line_total=321.0)
    receive_amend.amend_vendor_receive(old, new, operator="t")
    assert conn.icmas["A1"]["QTYOH2"] == 11.0


def test_amend_still_refuses_stock_sold_since_with_pidet_trigger(memory, monkeypatch):
    _enabled(monkeypatch)
    old = _confirmed(memory)
    conn = _conn_for(old, pidet_trigger=True)
    conn.icmas["B2"]["QTYOH2"] = 4.0  # one of the five already sold
    _wire_writer(monkeypatch, conn)
    with pytest.raises(HqReceiveError) as e:
        receive_amend.amend_vendor_receive(old, _amended(old, _swap_b2_to_c3), operator="t")
    assert e.value.code == "stock_insufficient"
    assert "สต็อกคงเหลือ 4.00" in e.value.message


def test_amend_refuses_po_line_closed_by_another_bill(memory, monkeypatch):
    _enabled(monkeypatch)
    old = _confirmed(memory)
    for row in ({"ID": 55, "QTY": 3.0, "RECEIVED": "Y", "CANCELED": "N", "RCVDNO": "BN691200099"},
                {"ID": 55, "QTY": 3.0, "RECEIVED": "N", "CANCELED": "Y", "RCVDNO": ""}):
        conn = _conn_for(old, iclow={55: row})
        _wire_writer(monkeypatch, conn)
        with pytest.raises(HqReceiveError) as e:
            receive_amend.amend_vendor_receive(old, _amended(old, lambda ls: ls[:1]), operator="t")
        assert e.value.code == "iclow_conflict"


def test_amend_writes_difference_only(memory, monkeypatch):
    _enabled(monkeypatch)
    old = _confirmed(memory)
    conn = _conn_for(old)
    _wire_writer(monkeypatch, conn)
    new = _new_receipt(old, bill_qty=3, received_qty=3, line_total=330.0)
    out = receive_amend.amend_vendor_receive(old, new, operator="tester")

    assert out["status"] == "amended"
    assert out["pimas_billno"] == BILLNO
    # same BILLNO is rewritten, never inserted again (no second AP invoice)
    assert not conn.sql("INSERT INTO dbo.PIMAS")
    ((upd_sql, p),) = conn.sql("UPDATE dbo.PIMAS SET JOURMODE")
    assert p["bn"] == BILLNO and p["aftertax"] == pytest.approx(383.5) and p["dueamt"] == pytest.approx(383.5)
    assert "NOTENO" not in upd_sql and "noteno" not in p
    assert not conn.sql("NOTEDATE")
    # REMARKS keeps overlay KBN/BN (same id as confirm), not date-only.
    kcw = str(old.get("kcw_billno") or BILLNO)
    assert str(p.get("remarks") or "").startswith(kcw)
    # PIDET rows updated in place by LINE (no duplicate rows)
    pidet_updates = conn.sql("UPDATE dbo.PIDET SET JOURMODE")
    assert len(pidet_updates) == 2
    assert not conn.sql("INSERT INTO dbo.PIDET")
    # Supp No. (PIDET.ACCTNO) stays stamped from the bill creditor.
    assert all(p["acctno"] == "V1" for _, p in pidet_updates)
    assert "ACCTNO = :acctno" in pidet_updates[0][0]
    # stock moves by the +1 difference only: 10 + 1, not 10 + 3
    ((_, sp),) = [x for x in conn.sql("UPDATE dbo.ICMAS SET") if x[1]["bcode"] == "A1"]
    assert sp["qty"] == pytest.approx(11.0)
    assert not [x for x in conn.sql("UPDATE dbo.ICMAS SET") if x[1]["bcode"] == "B2"]
    assert out["stock_changes"][0]["delta"] == 1.0
    # PO ค้างรับ untouched
    assert not conn.sql("UPDATE dbo.ICLOW SET QTY")
    assert not conn.sql("UPDATE dbo.ICLOW SET RECEIVED")


def test_amend_stamps_product_isvat_when_this_bill_is_latest(memory, monkeypatch):
    """VAT bill left ICMAS.ISVAT N (pre-fix confirm). Amend while latest restamps Y."""
    _enabled(monkeypatch)
    old = _confirmed(memory)
    conn = _conn_for(old)
    conn.icmas["A1"]["ISVAT"] = "N"
    conn.icmas["B2"]["ISVAT"] = "N"
    _wire_writer(monkeypatch, conn)
    receive_amend.amend_vendor_receive(old, _new_receipt(old, line_total=250.0), operator="tester")
    assert conn.icmas["A1"]["ISVAT"] == "Y"
    assert conn.icmas["B2"]["ISVAT"] == "Y"


def test_amend_cost_edit_never_restamps_the_product_creditor(memory, monkeypatch):
    """A price edit on an old bill used to pull the product back to that bill's creditor."""
    _enabled(monkeypatch)
    old = _confirmed(memory)
    conn = _conn_for(old)
    conn.icmas["A1"]["VENDOR"] = "OTHER"
    _wire_writer(monkeypatch, conn)
    receive_amend.amend_vendor_receive(old, _new_receipt(old, line_total=250.0), operator="tester")
    cost_updates = conn.sql("COSTLAST = :cost")
    assert cost_updates and not any("VENDOR" in sql for sql, _ in cost_updates)
    assert conn.icmas["A1"]["VENDOR"] == "OTHER"


@pytest.mark.parametrize("kept, vendor", [(None, "V1"), ("LATER", "LATER")])
def test_amend_added_product_follows_the_confirm_creditor_rule(memory, monkeypatch, kept, vendor):
    _enabled(monkeypatch)
    old = _confirmed(memory)
    conn = _conn_for(old)
    conn.icmas["C3"]["VENDOR"] = "LATER"
    _wire_writer(monkeypatch, conn)
    asked = []

    def keep(_conn, bcode, *, billdate):
        assert not conn.sql("UPDATE dbo.PIDET")  # read before this bill's own rows change
        asked.append((bcode, f"{billdate:%Y-%m-%d}"))
        return kept

    monkeypatch.setattr(receive_amend, "kept_product_vendor", keep)
    added = {"bcode": "C3", "descr": "gamma", "ui": "pc", "bill_qty": 1, "received_qty": 1,
             "entry_mode": "total", "line_total": 107.0}
    out = receive_amend.amend_vendor_receive(old, _new_receipt(old, lines_patch=[added]), operator="t")
    assert asked == [("C3", "2026-12-01")]
    assert conn.icmas["C3"]["VENDOR"] == vendor
    assert any("เจ้าหนี้ในแฟ้มสินค้า C3 คงเป็น LATER" in w for w in out["warnings"]) is (kept is not None)


def test_amend_cost_only_follows_when_bill_set_costlast(memory, monkeypatch):
    _enabled(monkeypatch)
    old = _confirmed(memory)
    conn = _conn_for(old)
    conn.icmas["A1"]["COSTLAST"] = 999.0  # another bill updated the cost since
    conn.icmas["A1"]["VENDOR"] = "OTHER"
    _wire_writer(monkeypatch, conn)
    out = receive_amend.amend_vendor_receive(old, _new_receipt(old, line_total=250.0), operator="tester")
    assert any("A1" in w and "ถูกอัปเดตโดยบิลอื่น" in w for w in out["warnings"])
    assert not [x for x in conn.sql("UPDATE dbo.ICMAS SET") if "COSTLAST" in x[0]]
    assert not [x for x in conn.sql("UPDATE dbo.ICMAS SET") if "VENDOR" in x[0]]
    assert conn.icmas["A1"]["VENDOR"] == "OTHER"


def test_amend_replaces_line_without_delete(memory, monkeypatch):
    _enabled(monkeypatch)
    old = _confirmed(memory)
    conn = _conn_for(old)
    _wire_writer(monkeypatch, conn)
    payload = _edit_payload(old)
    payload["lines"][0] = {"bcode": "C3", "descr": "gamma", "bill_qty": 1, "received_qty": 1,
                           "entry_mode": "total", "line_total": 214.0}
    payload["bill_net"] = 214.0 + 53.5
    lines = service._normalize_lines(payload["lines"], "inclusive")
    head = service._header_body(payload, actor="t")
    totals = service._totals(lines, {**payload, **head})
    new = {**old, **head, "lines": lines,
           **{k: totals[k] for k in ("subtotal", "discount", "vat", "net", "rounding_adj", "net_adjust")}}
    out = receive_amend.amend_vendor_receive(old, new, operator="tester")
    deltas = {c["bcode"]: c["delta"] for c in out["stock_changes"]}
    assert deltas == {"A1": -2.0, "C3": 1.0}
    assert not conn.sql("DELETE")


def test_amend_surplus_pidet_rows_are_soft_canceled(memory, monkeypatch):
    _enabled(monkeypatch)
    old = _confirmed(memory)
    conn = _conn_for(old)
    _wire_writer(monkeypatch, conn)
    # hold A1 → it leaves the posted lines, so PIDET LINE 20 becomes surplus
    payload = _edit_payload(old)
    payload["lines"][0]["status"] = "hold"
    payload["bill_net"] = 53.5
    lines = service._normalize_lines(payload["lines"], "inclusive")
    head = service._header_body(payload, actor="t")
    totals = service._totals(lines, {**payload, **head})
    new = {**old, **head, "lines": lines,
           **{k: totals[k] for k in ("subtotal", "discount", "vat", "net", "rounding_adj", "net_adjust")}}
    receive_amend.amend_vendor_receive(old, new, operator="t")
    ((sql, p),) = conn.sql("UPDATE dbo.PIDET SET CANCELED = 'Y'")
    assert p["line"] == 20 and not conn.sql("DELETE")


def test_amend_blocked_when_paid_or_posted_or_out_of_sync(memory, monkeypatch):
    _enabled(monkeypatch)
    old = _confirmed(memory)
    new = _new_receipt(old, line_total=250.0)
    for over, code in (({"PAID": "Y"}, "payable_paid"), ({"NOTENO": "PN-1"}, "payable_noted"),
                       ({"POSTED2": "Y"}, "period_closed"), ({"AFTERTAX": 1.0}, "pimas_out_of_sync")):
        conn = _conn_for(old, **over)
        _wire_writer(monkeypatch, conn)
        with pytest.raises(HqReceiveError) as e:
            receive_amend.amend_vendor_receive(old, new, operator="t")
        assert e.value.code == code
        assert not conn.sql("UPDATE dbo.PIMAS SET JOURMODE")
        assert not conn.sql("UPDATE dbo.ICMAS")
    conn = _conn_for(old)
    conn.pidet.pop()  # PARTS9 lost a row the new system still has
    _wire_writer(monkeypatch, conn)
    with pytest.raises(HqReceiveError) as e:
        receive_amend.amend_vendor_receive(old, new, operator="t")
    assert e.value.code == "pidet_out_of_sync"


def test_amend_refuses_to_push_stock_negative(memory, monkeypatch):
    _enabled(monkeypatch)
    old = _confirmed(memory)
    conn = _conn_for(old)
    conn.icmas["A1"]["QTYOH2"] = 0.5  # most of it already sold
    _wire_writer(monkeypatch, conn)
    new = _new_receipt(old, bill_qty=1, received_qty=1, line_total=107.0)
    with pytest.raises(HqReceiveError) as e:
        receive_amend.amend_vendor_receive(old, new, operator="t")
    assert e.value.code == "stock_insufficient"


def test_amend_dry_run_does_not_touch_parts9(memory, monkeypatch):
    old = _confirmed(memory)
    new = _new_receipt(old, line_total=250.0)

    def no_engine(branch):
        raise AssertionError("PARTS9 touched")

    monkeypatch.setattr(receive_amend, "writer_engine_for_branch", no_engine)
    out = receive_amend.amend_vendor_receive(old, new, operator="t")
    assert out["dry_run"] is True and out["status"] == "dry_run"


# ------------------------------------------------------------------ service


def test_service_amend_keeps_space_in_vendor_billno_dry_run(memory):
    """Unlock → amend A233432 → 'A 233432' is a real change (spaces preserved)."""
    old = _unlocked(memory)
    rid = old["receipt_id"]
    memory._MEMORY[rid].update(
        pimas_billno="A233432", kcw_billno="KBN691200662", vendor_billno="A233432"
    )
    old = memory.get_receipt(rid)
    payload = _edit_payload(old, vendor_billno="A 233432", reason="แก้เลขที่")
    out = service.amend_receipt(rid, payload, actor="t")
    assert out["dry_run"] is True
    assert any(
        c.get("field") == "vendor_billno" and c.get("old") == "A233432" and c.get("new") == "A 233432"
        for c in out["changes"]
    )
    assert memory.get_receipt(rid)["status"] == "editing"


def test_service_amend_keeps_leading_hyphen_in_vendor_billno_dry_run(memory):
    """7PB-style: leading '-' is part of the invoice no (13 chars) — must not no-op."""
    old = _unlocked(memory)
    rid = old["receipt_id"]
    memory._MEMORY[rid].update(
        pimas_billno="202612/01807",
        kcw_billno="KBN691200718",
        vendor_billno="202612/01807",
    )
    old = memory.get_receipt(rid)
    payload = _edit_payload(old, vendor_billno="-202612/01807", reason="แก้เลขบิลเจ้าหนี้")
    out = service.amend_receipt(rid, payload, actor="t")
    assert out["dry_run"] is True
    assert any(
        c.get("field") == "vendor_billno"
        and c.get("old") == "202612/01807"
        and c.get("new") == "-202612/01807"
        for c in out["changes"]
    )
    assert memory.get_receipt(rid)["status"] == "editing"


def test_service_rejects_unconfirmed_missing_reason_and_noop(memory):
    draft = service.create_draft(_payload(), actor="t")
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(draft["receipt_id"], {"reason": "x"}, actor="t")
    assert e.value.code == "not_amendable"

    confirmed = _confirmed(memory)
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(confirmed["receipt_id"], _edit_payload(confirmed), actor="t")
    assert e.value.code == "not_amendable"  # must unlock first
    assert "ปลดล็อก" in e.value.message

    old = _unlocked(memory)
    rid = old["receipt_id"]
    # Clear unlock_reason so empty reason is not filled from unlock.
    db._MEMORY[rid]["unlock_reason"] = ""
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(rid, _edit_payload(old, reason=""), actor="t")
    assert e.value.code == "missing_reason"
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(rid, _edit_payload(old), actor="t")
    assert e.value.code == "no_changes"


def test_service_vendor_only_amend_dry_run(memory):
    old = _unlocked(memory)
    out = service.amend_receipt(
        old["receipt_id"],
        _edit_payload(old, vendor_acctno="V9", reason="คีย์เจ้าหนี้ผิด"),
        actor="t",
    )
    assert out["dry_run"] is True
    assert out["write"]["stock_changes"] == []
    assert out["write"]["po_changes"] == []
    assert any(
        c.get("field") == "vendor_acctno" and c.get("old") == "V1" and c.get("new") == "V9"
        for c in out["changes"]
    )
    # Overlay untouched until live write.
    assert memory.get_receipt(old["receipt_id"])["vendor_acctno"] == "V1"


def test_service_vendor_change_refuses_unknown_and_duplicate(memory, monkeypatch):
    old = _unlocked(memory)
    rid = old["receipt_id"]

    def boom(acct):
        raise HqReceiveError("vendor_not_found", f"ไม่พบรหัสเจ้าหนี้ {acct}")

    monkeypatch.setattr(service, "resolve_apmas_vendor", boom)
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(rid, _edit_payload(old, vendor_acctno="NOPE"), actor="t")
    assert e.value.code == "vendor_not_found"

    monkeypatch.setattr(
        service,
        "resolve_apmas_vendor",
        lambda a: {"acctno": str(a).strip(), "name": f"Vendor {a}"},
    )
    # Another confirmed receipt already owns INV-1 under V9.
    other = service.create_draft(_payload(vendor_acctno="V9", vendor_billno="INV-1"), actor="t")
    memory.mark_confirmed(
        other["receipt_id"], kcw_billno="BN691200099", pimas_billno="BN691200099",
        actor="t", dry_run=False,
    )
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(rid, _edit_payload(old, vendor_acctno="V9"), actor="t")
    assert e.value.code == "duplicate_vendor_bill"


def test_service_allows_removing_po_line_in_dry_run(memory):
    old = _unlocked(memory)
    payload = _edit_payload(old)
    payload["lines"] = payload["lines"][:1]  # B2 (PO line) keyed by mistake
    payload["bill_net"] = 214.0
    out = service.amend_receipt(old["receipt_id"], payload, actor="t")
    assert out["dry_run"] is True
    assert out["write"]["po_changes"] == [
        {"iclow_id": 55, "bcode": "B2", "po_docno": "PO1", "old_qty": 5.0, "new_qty": 0.0,
         "removed": True, "added": False}
    ]
    assert ("line", "removed") in {(c["scope"], c.get("action")) for c in out["changes"]}


def test_service_blocks_credit_note_tax_doc_and_putaway(memory, monkeypatch):
    old = _unlocked(memory)
    rid = old["receipt_id"]
    ok = _edit_payload(old)
    ok["lines"][0]["line_total"] = 250.0
    ok["bill_net"] = 303.5
    monkeypatch.setattr(db, "find_active_credit_note_for_source", lambda b: {"cn_billno": "KCCN1"})
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(rid, ok, actor="t")
    assert e.value.code == "amend_credit_note"
    monkeypatch.setattr(db, "find_active_credit_note_for_source", lambda b: None)
    monkeypatch.setattr(db_v2, "list_tax_allocations", lambda **kw: [{"id": 1}])
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(rid, ok, actor="t")
    assert e.value.code == "amend_tax_matched"
    monkeypatch.setattr(db_v2, "list_tax_allocations", lambda **kw: [])
    monkeypatch.setattr(db_v2, "list_putaway", lambda **kw: [{"line_no": 10, "qty_stored": 2}])
    low = _edit_payload(old)
    low["lines"][0].update(bill_qty=1, received_qty=1, line_total=107.0)
    low["bill_net"] = 107.0 + 53.5
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(rid, low, actor="t")
    assert e.value.code == "amend_putaway"


def test_service_dry_run_changes_nothing(memory):
    old = _unlocked(memory)
    payload = _edit_payload(old)
    payload["lines"][0]["line_total"] = 250.0
    payload["bill_net"] = 303.5
    out = service.amend_receipt(old["receipt_id"], payload, actor="t")
    assert out["dry_run"] is True
    assert memory.get_receipt(old["receipt_id"])["net"] == old["net"]
    assert db_v2.list_amendments(old["receipt_id"]) == []


def test_service_amend_persists_receipt_and_audit(memory, monkeypatch):
    _enabled(monkeypatch)
    old = _unlocked(memory)
    rid = old["receipt_id"]
    payload = _edit_payload(old, vendor_billno="INV-9")
    payload["lines"][0].update(bill_qty=3, received_qty=3, line_total=330.0)
    payload["bill_net"] = 383.5
    seen: dict[str, Any] = {}

    def fake_amend(o, n, *, operator, **_kw):
        seen["status_during"] = memory.get_receipt(rid)["status"]
        seen["operator"] = operator
        return {"dry_run": False, "status": "amended", "pimas_billno": BILLNO, "aftertax": 383.5,
                "old_aftertax": 267.5, "beforetax": 350.0, "tax": 24.5, "warnings": [],
                "stock_changes": [{"bcode": "A1", "delta": 1.0}],
                "cost_changes": [{"bcode": "A1", "old_cost": 100.0, "new_cost": 100.3738}]}

    monkeypatch.setattr(service, "amend_vendor_receive", fake_amend)
    out = service.amend_receipt(rid, payload, actor="สมชาย")
    assert seen == {"status_during": "confirming", "operator": "สมชาย"}  # claimed while writing
    saved = memory.get_receipt(rid)
    assert saved["status"] == "confirmed"
    assert saved["pimas_billno"] == BILLNO and saved["kcw_billno"] == BILLNO  # same bill
    assert saved["vendor_billno"] == "INV-9"
    assert saved["net"] == pytest.approx(383.5)
    assert [ln["line_no"] for ln in saved["lines"]] == [10, 20]  # putaway keys preserved
    (audit,) = db_v2.list_amendments(rid)
    assert audit["amended_by"] == "สมชาย" and audit["reason"] == "คีย์ราคาผิด"
    assert audit["amended_at"]
    assert audit["sticker_increase"] is True
    assert {c.get("field") for c in audit["changes"]} >= {"vendor_billno", "bill_qty", "net"}
    assert audit["before"]["header"]["net"] == pytest.approx(267.5)
    assert audit["after"]["header"]["net"] == pytest.approx(383.5)
    assert out["sticker_changes"] == [{"bcode": "A1", "old_qty": 2.0, "new_qty": 3.0}]
    assert any("ทุน A1" in w for w in out["warnings"])
    detail = service.history_detail_payload(rid)
    assert detail["can_amend"] is False
    assert detail["can_unlock"] is True and len(detail["amendments"]) == 1


def test_service_live_write_refuses_receipt_not_in_supabase(memory, monkeypatch):
    _settings(monkeypatch, write_enabled=True)
    # Unlock itself requires supabase when write_enabled; stay on confirmed and show
    # amend refuses without unlock (not_amendable) before supabase claim.
    old = _confirmed(memory)
    payload = _edit_payload(old)
    payload["lines"][0]["line_total"] = 250.0
    payload["bill_net"] = 303.5
    called = []
    monkeypatch.setattr(service, "amend_vendor_receive", lambda *a, **k: called.append(1))
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(old["receipt_id"], payload, actor="t")
    assert e.value.code == "not_amendable"
    assert called == []


def test_service_failed_parts9_write_releases_claim_and_keeps_data(memory, monkeypatch):
    _enabled(monkeypatch)
    old = _unlocked(memory)
    rid = old["receipt_id"]
    payload = _edit_payload(old)
    payload["lines"][0]["line_total"] = 250.0
    payload["bill_net"] = 303.5

    def boom(o, n, *, operator, **_kw):
        raise HqReceiveError("payable_paid", "บิลนี้ชำระเจ้าหนี้แล้ว")

    monkeypatch.setattr(service, "amend_vendor_receive", boom)
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(rid, payload, actor="t")
    assert e.value.code == "payable_paid"
    assert memory.get_receipt(rid)["status"] == "editing"
    assert memory.get_receipt(rid)["net"] == old["net"]
    assert db_v2.list_amendments(rid) == []


def test_service_supabase_failure_after_parts9_keeps_claim(memory, monkeypatch):
    _enabled(monkeypatch)
    old = _unlocked(memory)
    rid = old["receipt_id"]
    payload = _edit_payload(old)
    payload["lines"][0]["line_total"] = 250.0
    payload["bill_net"] = 303.5
    monkeypatch.setattr(service, "amend_vendor_receive", lambda o, n, *, operator, **_kw: {
        "dry_run": False, "pimas_billno": BILLNO, "aftertax": 303.5, "old_aftertax": 267.5})

    def down(*a, **k):
        raise RuntimeError("down")

    monkeypatch.setattr(db_v2, "amend_receipt", down)
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(rid, payload, actor="t")
    assert e.value.code == "amend_saved_supabase_failed"
    assert BILLNO in e.value.message and "ห้าม" in e.value.message
    assert memory.get_receipt(rid)["status"] == "confirming"  # blocked until IT syncs
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(rid, payload, actor="t")
    assert e.value.code == "not_amendable"
    # Must not pretend the bill merely needs unlock (confirming ≠ confirmed).
    assert "ปลดล็อก" not in e.value.message or "ค้าง" in e.value.message
    assert "กำลังบันทึกการแก้ไข" in e.value.message


def test_barcode_queue_asks_for_reprint_after_qty_increase(monkeypatch):
    from src.hq_receive import putaway

    jobs = [{"created_at": "2026-12-01T10:00:00+00:00"}]
    monkeypatch.setattr(putaway.db, "list_print_jobs", lambda **kw: jobs)
    assert putaway._has_current_print_job("r", {}) is True
    assert putaway._has_current_print_job("r", {"r": "2026-12-02T09:00:00+00:00"}) is False
    jobs.append({"created_at": "2026-12-02T11:00:00+00:00"})
    assert putaway._has_current_print_job("r", {"r": "2026-12-02T09:00:00+00:00"}) is True


def test_ui_has_edit_bill_flow():
    html = page(user_name="x", write_enabled=False, can_unlock=True)
    for needle in (
        'id="hdUnlock"', 'id="btnAmend"', 'id="amendReason"', "/amend", "resumeEditing",
        "unlockThenEdit", 'id="hdAmendLog"', "amendSaving", "amend-log", "<details>",
        "Array.isArray(a.changes)",
        'id="legacyAdoptPanel"', "/legacy-bills",
        'id="historySubtabs"', "setHistorySub", 'id="legacyPager"',
        "amendOriginalVendor",
        "ยอดเจ้าหนี้/ภาษีซื้อจะย้ายไปรหัสใหม่",
        "เปลี่ยนเจ้าหนี้เป็น",
    ):
        assert needle in html
    assert "เปลี่ยนเจ้าหนี้ไม่ได้" not in html


def test_save_amendment_retry_keeps_single_history_row(memory, monkeypatch):
    """Partial Supabase failure + retry must not create duplicate ประวัติ rows."""
    _enabled(monkeypatch)
    old = _unlocked(memory)
    rid = old["receipt_id"]
    payload = _edit_payload(old)
    payload["lines"][0]["line_total"] = 250.0
    payload["bill_net"] = 303.5
    monkeypatch.setattr(service, "amend_vendor_receive", lambda o, n, *, operator, **_kw: {
        "dry_run": False, "pimas_billno": BILLNO, "aftertax": 303.5, "old_aftertax": 267.5,
        "beforetax": 280.0, "tax": 23.5, "warnings": [], "stock_changes": [], "cost_changes": [],
        "po_changes": [],
    })
    calls = {"n": 0}
    real = db_v2.amend_receipt

    def flaky(receipt_id, *, body, lines, audit, actor):
        calls["n"] += 1
        out = real(receipt_id, body=body, lines=lines, audit=audit, actor=actor)
        if calls["n"] < 3:
            raise RuntimeError("transient")
        return out

    monkeypatch.setattr(db_v2, "amend_receipt", flaky)
    out = service.amend_receipt(rid, payload, actor="t")
    assert out["dry_run"] is False
    assert calls["n"] == 3
    assert len(db_v2.list_amendments(rid)) == 1


def test_po_consumption_converts_pack_ui_to_primary_units():
    """1 ลัง × MTP 10 must consume 10 of ICLOW.QTY (หน่วย), not leave 9 open."""
    line = {
        "iclow_id": 265539, "bcode": "21050343", "ui": "ลัง", "mtp": 10,
        "bill_qty": 1, "received_qty": 1, "free_qty": 0, "po_docno": "HP6912-0462",
    }
    consumed = receive_amend.po_consumption([line])
    assert consumed[265539][0] == 10.0
    old = [dict(line, ui="หน่วย", mtp=1, bill_qty=10, received_qty=10)]
    # Same primary qty after unit switch → no PO delta (avoids under-cutting ค้างรับ).
    assert receive_amend.po_changes(old, [line]) == []
    fewer = [dict(line, bill_qty=1, received_qty=1, mtp=5, ui="ลัง")]
    ((c,),) = [receive_amend.po_changes(old, fewer)]
    assert (c["old_qty"], c["new_qty"]) == (10.0, 5.0)


def test_router_exposes_amend_endpoint():
    from app.routers import hq_receive as router

    paths = {(r.path, tuple(sorted(r.methods))) for r in router.router.routes if hasattr(r, "methods")}
    assert ("/hq-receive/api/receipts/{receipt_id}/amend", ("POST",)) in paths
    assert ("/hq-receive/api/receipts/{receipt_id}/unlock", ("POST",)) in paths
    assert ("/hq-receive/api/receipts/{receipt_id}/lock", ("POST",)) in paths
    assert ("/hq-receive/api/legacy-bills", ("GET",)) in paths
    assert ("/hq-receive/api/legacy-bills/adopt", ("POST",)) in paths
    assert ("/hq-receive/api/receipts/{receipt_id}/putaway/undo", ("POST",)) in paths


# ---------------------------------------------------------------- undo putaway before amend


@pytest.fixture
def putaway_memory(memory):
    db_v2._MEMORY_PUTAWAY.clear()
    yield memory
    db_v2._MEMORY_PUTAWAY.clear()


def _store(rid: str, line_no: int, bcode: str, qty: float) -> None:
    db_v2.save_putaway({"receipt_id": rid, "line_no": line_no, "bcode": bcode,
                        "qty_stored": qty, "location1": "ป-3-22", "stored_by": "staff"})


def _swap_b2_for_c3(old: dict[str, Any]) -> dict[str, Any]:
    payload = _edit_payload(old, reason="รับผิดรหัส")
    payload["lines"][1] = {"bcode": "C3", "descr": "gamma", "ui": "ชิ้น", "bill_qty": 5,
                           "received_qty": 5, "entry_mode": "total", "line_total": 53.5,
                           "line_discount_type": "baht", "line_discount_value": 0}
    return payload


def test_wrong_code_on_stored_line_is_blocked_with_line_details(putaway_memory):
    old = _unlocked(putaway_memory)
    _store(old["receipt_id"], 20, "B2", 5)
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(old["receipt_id"], _swap_b2_for_c3(old), actor="t")
    assert e.value.code == "amend_putaway"
    assert e.value.extra["putaway_lines"] == [{"line_no": 20, "bcode": "B2", "stored_qty": 5.0}]


def test_keeping_line_no_but_changing_bcode_counts_as_removing_the_stored_line(putaway_memory):
    old = _unlocked(putaway_memory)
    _store(old["receipt_id"], 20, "B2", 5)
    payload = _edit_payload(old, reason="รับผิดรหัส")
    payload["lines"][1].update(bcode="C3", descr="gamma", iclow_id=None, po_docno=None)
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(old["receipt_id"], payload, actor="t")
    assert e.value.code == "amend_putaway"


def test_undo_putaway_unblocks_amend_and_keeps_audit(putaway_memory):
    from src.hq_receive import putaway

    old = _unlocked(putaway_memory)
    rid = old["receipt_id"]
    _store(rid, 10, "A1", 2)
    _store(rid, 20, "B2", 5)
    out = putaway.undo_putaway(receipt_id=rid, line_nos=[20], reason="แก้ไขบิล: รับผิดรหัส", undone_by="sup")
    assert out["undone"] == [{"line_no": 20, "bcode": "B2", "qty": 5.0}]
    assert [lg["line_no"] for lg in db_v2.list_putaway(receipt_id=rid)] == [10]
    undone = [lg for lg in db_v2.list_putaway(receipt_id=rid, include_undone=True) if lg.get("undone_at")]
    assert [(lg["line_no"], lg["undone_by"], lg["undo_reason"]) for lg in undone] == [
        (20, "sup", "แก้ไขบิล: รับผิดรหัส")
    ]
    res = service.amend_receipt(rid, _swap_b2_for_c3(old), actor="t")  # dry run: guards passed
    assert res["dry_run"] is True
    assert {c["bcode"]: c["delta"] for c in res["write"]["stock_changes"]} == {"B2": -5.0, "C3": 5.0}
    detail = service.history_detail_payload(rid)
    assert {ln["line_no"]: ln["store_status"] for ln in detail["lines"]} == {10: "done", 20: "waiting"}


def test_undo_putaway_guards(putaway_memory):
    from src.hq_receive import putaway

    old = _confirmed(putaway_memory)
    rid = old["receipt_id"]
    _store(rid, 10, "A1", 2)
    for kwargs, code in (
        ({"line_nos": [10], "reason": " "}, "reason_required"),
        ({"line_nos": [], "reason": "x"}, "bad_line"),
        ({"line_nos": [99], "reason": "x"}, "not_found"),
        ({"line_nos": [20], "reason": "x"}, "not_stored"),
    ):
        with pytest.raises(HqReceiveError) as e:
            putaway.undo_putaway(receipt_id=rid, **kwargs)
        assert e.value.code == code
    putaway_memory._MEMORY[rid]["status"] = "confirming"
    with pytest.raises(HqReceiveError) as e:
        putaway.undo_putaway(receipt_id=rid, line_nos=[10], reason="x")
    assert e.value.code == "not_confirmed"


def test_undone_request_id_is_not_written_twice(putaway_memory, monkeypatch):
    from src.hq_receive import putaway

    old = _confirmed(putaway_memory)
    rid = old["receipt_id"]
    monkeypatch.setattr(putaway, "_current_locations", lambda codes: {})
    req = "6f1c2f0e-8d7a-4c1b-9f55-0d6a1e2b3c4d"
    first = putaway.confirm_store_batch(receipt_id=rid, items=[{"line_no": 20, "qty_stored": 5, "request_id": req}])
    assert first[0]["ok"] is True
    putaway.undo_putaway(receipt_id=rid, line_nos=[20], reason="x")
    retry = putaway.confirm_store_batch(receipt_id=rid, items=[{"line_no": 20, "qty_stored": 5, "request_id": req}])
    assert retry[0].get("duplicate") is True
    assert db_v2.list_putaway(receipt_id=rid) == []


def test_amend_putaway_error_carries_lines_to_the_ui(putaway_memory):
    from app.routers.hq_receive import _err

    exc = HqReceiveError("amend_putaway", "msg", extra={"putaway_lines": [{"line_no": 30}]})
    body = _err(exc).body.decode()
    assert '"putaway_lines":[{"line_no":30}]' in body and '"error":"amend_putaway"' in body
    html = page(user_name="x", write_enabled=False)
    assert "undoPutawayForAmend" in html and "/putaway/undo" in html


def test_missing_column_name_parses_pgrst204():
    msg = "Could not find the 'mtp' column of 'lines' in the schema cache"
    assert db_v2._missing_column_name({"message": msg, "code": "PGRST204"}) == "mtp"
    assert db_v2._missing_column_name(RuntimeError(msg)) == "mtp"
    assert db_v2._missing_column_name(RuntimeError("other")) is None


def test_write_line_rows_strips_missing_column_and_retries():
    calls: list[list[str]] = []

    def write(rows):
        keys = sorted(rows[0])
        calls.append(keys)
        if "mtp" in rows[0]:
            raise RuntimeError(
                "{'message': \"Could not find the 'mtp' column of 'lines' in the schema cache\", "
                "'code': 'PGRST204'}"
            )

    db_v2.write_line_rows_tolerating_missing_columns(
        lambda: [{"bcode": "A1", "mtp": 10, "qty": 1}],
        write,
    )
    assert calls[0] == ["bcode", "mtp", "qty"]
    assert calls[1] == ["bcode", "qty"]


def test_replace_receipt_lines_updates_in_place_without_wipe(monkeypatch):
    """Regression: wipe-then-insert emptied BN691200321 when mtp insert failed."""
    existing = [{"line_id": "L10", "line_no": 10}, {"line_id": "L20", "line_no": 20}]
    ops: list[tuple] = []

    class _Chain:
        def __init__(self):
            self._mode = "select"
            self._eq: dict[str, Any] = {}
            self._payload: Any = None

        def select(self, *_a, **_k):
            self._mode = "select"
            return self

        def eq(self, k, v):
            self._eq[k] = v
            return self

        def order(self, *_a, **_k):
            return self

        def update(self, payload):
            self._mode = "update"
            self._payload = dict(payload)
            return self

        def insert(self, rows):
            self._mode = "insert"
            self._payload = rows
            return self

        def delete(self):
            self._mode = "delete"
            return self

        def execute(self):
            if self._mode == "select":
                ops.append(("select", None))
                return SimpleNamespace(data=existing)
            if self._mode == "update":
                ops.append(("update", self._eq.get("line_id"), self._payload))
            elif self._mode == "insert":
                ops.append(("insert", self._payload))
            elif self._mode == "delete":
                ops.append(("delete", dict(self._eq)))
            return SimpleNamespace(data=[{"ok": True}])

    monkeypatch.setattr(db_v2, "_table", lambda _client, _name: _Chain())
    monkeypatch.setattr(db_v2, "_rows", lambda res: list(getattr(res, "data", None) or []))

    db_v2.replace_receipt_lines(
        object(),
        "r1",
        [
            {"receipt_id": "r1", "line_no": 10, "bcode": "A1", "qty": 1, "mtp": 10},
            {"receipt_id": "r1", "line_no": 30, "bcode": "B2", "qty": 2},
        ],
    )
    assert ops[0][0] == "select"
    assert ("update", "L10", {"bcode": "A1", "qty": 1, "mtp": 10}) in ops
    assert any(o[0] == "insert" and o[1][0]["line_no"] == 30 for o in ops)
    assert ("delete", {"line_id": "L20"}) in ops
    assert not any(o[0] == "delete" and "receipt_id" in (o[1] or {}) for o in ops)


def test_replace_receipt_lines_keeps_existing_when_new_insert_fails(monkeypatch):
    existing = [{"line_id": "L10", "line_no": 10}]
    updated: list[dict[str, Any]] = []

    class _Chain:
        def __init__(self):
            self._mode = "select"
            self._eq: dict[str, Any] = {}
            self._payload: Any = None

        def select(self, *_a, **_k):
            self._mode = "select"
            return self

        def eq(self, k, v):
            self._eq[k] = v
            return self

        def order(self, *_a, **_k):
            return self

        def update(self, payload):
            self._mode = "update"
            self._payload = dict(payload)
            return self

        def insert(self, rows):
            self._mode = "insert"
            self._payload = rows
            return self

        def delete(self):
            self._mode = "delete"
            return self

        def execute(self):
            if self._mode == "select":
                return SimpleNamespace(data=existing)
            if self._mode == "update":
                updated.append(self._payload)
                return SimpleNamespace(data=[{"ok": True}])
            if self._mode == "insert":
                raise RuntimeError("insert boom")
            raise AssertionError(f"unexpected delete after insert failure: {self._eq}")

    monkeypatch.setattr(db_v2, "_table", lambda _client, _name: _Chain())
    monkeypatch.setattr(db_v2, "_rows", lambda res: list(getattr(res, "data", None) or []))

    with pytest.raises(RuntimeError, match="insert boom"):
        db_v2.replace_receipt_lines(
            object(),
            "r1",
            [
                {"receipt_id": "r1", "line_no": 10, "bcode": "A1", "qty": 9},
                {"receipt_id": "r1", "line_no": 30, "bcode": "B2", "qty": 1},
            ],
        )
    assert updated == [{"bcode": "A1", "qty": 9}]  # line 10 kept/updated; never wiped


def test_amend_receipt_reuses_amendment_id_from_audit(memory):
    old = _unlocked(memory)
    rid = old["receipt_id"]
    aid = "11111111-1111-1111-1111-111111111111"
    body = {
        "vendor_billno": "INV-2",
        "vendor_bill_date": "2026-12-01",
        "receive_date": "2026-12-01",
        "pay_method": "credit",
        "vat_mode": "inclusive",
        "doc_type": "tax_invoice",
        "subtotal": 250.0,
        "discount": 0.0,
        "vat": 17.5,
        "net": 267.5,
        "bill_net": 267.5,
    }
    lines = list(old["lines"])
    audit = {
        "amendment_id": aid,
        "reason": "x",
        "pimas_billno": BILLNO,
        "changes": [],
        "before": {},
        "after": {},
    }
    db_v2.claim_amend(rid, actor="t")
    db_v2.amend_receipt(rid, body=body, lines=lines, audit=audit, actor="t")
    db_v2.unlock_receipt(rid, actor="t", reason="retry")
    db_v2.claim_amend(rid, actor="t")
    db_v2.amend_receipt(rid, body=body, lines=lines, audit=audit, actor="t")
    audits = [a for a in db_v2._MEMORY_AMENDMENTS if a.get("receipt_id") == rid]
    assert len(audits) == 1
    assert audits[0]["amendment_id"] == aid


def test_normalize_amendment_changes_accepts_list_and_overlay_object():
    listed = [{"scope": "header", "field": "net", "label": "ยอดสุทธิ", "old": 1, "new": 2}]
    assert db_v2.normalize_amendment_changes(listed) == listed
    assert db_v2.normalize_amendment_changes(None) == []
    assert db_v2.normalize_amendment_changes({}) == []

    # Support overlay rows stored a single object (not the normal amend diff list).
    out = db_v2.normalize_amendment_changes(
        {
            "kind": "overlay_only_reconcile",
            "net_before": 1128.84,
            "net_after": 3624.08,
            "line_10_bcode": "22050286",
            "line_10_amount_before": 212,
            "line_10_amount_after": 2544,
            "parts9_aftertax": 3624.08,
        }
    )
    assert isinstance(out, list) and out
    by_field = {c["field"]: c for c in out}
    assert by_field["net"]["old"] == 1128.84 and by_field["net"]["new"] == 3624.08
    assert by_field["line_total"]["bcode"] == "22050286"
    assert by_field["line_total"]["old"] == 212 and by_field["line_total"]["new"] == 2544
    assert by_field["parts9_aftertax"]["new"] == 3624.08


def test_history_detail_amendments_always_expose_changes_as_list(memory):
    old = _confirmed(memory)
    rid = old["receipt_id"]
    db_v2._MEMORY_AMENDMENTS.insert(
        0,
        {
            "amendment_id": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            "receipt_id": rid,
            "pimas_billno": BILLNO,
            "amended_by": "support",
            "amended_at": "2026-12-12T10:09:08+00:00",
            "reason": "overlay reconcile",
            "changes": {
                "kind": "overlay_only_reconcile",
                "net_before": 1128.84,
                "net_after": 3624.08,
                "line_10_bcode": "22050286",
                "line_10_amount_before": 212,
                "line_10_amount_after": 2544,
            },
            "before": {},
            "after": {},
            "parts9": {},
            "sticker_increase": False,
        },
    )
    detail = service.history_detail_payload(rid)
    (amend,) = detail["amendments"]
    assert isinstance(amend["changes"], list)
    assert {c.get("field") for c in amend["changes"]} >= {"net", "line_total"}

    # Unamended bills still open with an empty amendments list.
    plain_rid = service.create_draft(
        {**_payload(), "vendor_billno": "INV-plain"}, actor="tester"
    )["receipt_id"]
    memory.mark_confirmed(
        plain_rid, kcw_billno="BN691200099", pimas_billno="BN691200099",
        actor="tester", dry_run=False,
    )
    plain = service.history_detail_payload(plain_rid)
    assert plain["amendments"] == []


# ---------------------------------------------------------------- ใบส่งของ → บิล VAT


def _jm0_row(billno, po, remarks, bcode="A1"):
    return {"BILLNO": billno, "BILLDATE": datetime(2026, 12, 20), "BEFORETAX": 250.0, "TAX": 17.5,
            "AFTERTAX": 267.5, "PO": po, "REMARKS": remarks, "BCODE": bcode, "QTY": 2.0}


class _TaxConn(FakeConn):
    """PARTS9 that also holds tax invoices (JOURMODE 0)."""

    jm0: list = []

    def execute(self, stmt, params=None):
        if "LIKE 'JM0 GR%'" in str(stmt):
            return _Res(list(self.jm0))
        return super().execute(stmt, params)


@pytest.fixture
def note_to_vat(memory, monkeypatch):
    """An unlocked bill without VAT, and PARTS9 invoices that may already claim its VAT."""
    from src.hq_receive.writers import tax_invoice_pimas

    monkeypatch.setattr(db_v2, "_MEMORY_TAX_DOCS", {})
    monkeypatch.setattr(db_v2, "_MEMORY_TAX_ALLOC", [])

    def build(jm0, *, doc_type="delivery_note", seen_by_check=None):
        _settings(monkeypatch, write_enabled=False)
        vat_mode = "non_vat" if doc_type == "non_vat" else "inclusive"
        rid = service.create_draft(_payload(doc_type=doc_type, vat_mode=vat_mode), actor="t")["receipt_id"]
        memory.mark_confirmed(rid, kcw_billno=BILLNO, pimas_billno=BILLNO, actor="t", dry_run=False)
        old = db_v2.unlock_receipt(rid, actor="t", reason="ทดสอบ")
        conn = _conn_for(old)
        conn.__class__ = _TaxConn
        conn.jm0 = jm0
        _wire_writer(monkeypatch, conn)
        _enabled(monkeypatch)
        monkeypatch.setattr(db_v2, "tax_overlay_in_memory", lambda: True)
        checked = jm0 if seen_by_check is None else seen_by_check
        monkeypatch.setattr(
            tax_invoice_pimas, "find_vendor_jm0",
            lambda **kw: tax_invoice_pimas._vendor_jm0(
                SimpleNamespace(execute=lambda *_a: _Res(list(checked))), **kw),
        )
        return old, conn

    return build


def _link(billno, *receipt_ids):
    doc = db_v2.save_tax_invoice_doc({"vendor_acctno": "V1", "tax_inv_no": billno})
    db_v2.save_tax_allocations(
        [{"tax_doc_id": doc["tax_doc_id"], "receipt_id": r, "allocated_net": 100} for r in receipt_ids]
    )


def _as_vat_bill(old):
    payload = _edit_payload(old, bill_net=267.5)
    for ln, total in zip(payload["lines"], (214.0, 53.5)):
        ln["line_total"] = total
    return payload


def _pimas_writes(conn):
    return conn.sql("UPDATE dbo.PIMAS") + conn.sql("UPDATE dbo.PIDET") + conn.sql("INSERT INTO")


@pytest.mark.parametrize("doc_type", ["delivery_note", "non_vat"])  # non_vat: the two-step way round
@pytest.mark.parametrize(
    "row, linked",
    [
        (_jm0_row("TX-1", BILLNO, f"JM0 GR {BILLNO}"), []),  # nothing reached Supabase
        (_jm0_row("TX-1", "GR-OTHER", "JM0 GR GR-OTHER +1"), ["other"]),  # stored for one of two
    ],
)
def test_note_with_unfinished_tax_invoice_cannot_become_vat(note_to_vat, memory, doc_type, row, linked):
    old, conn = note_to_vat([row], doc_type=doc_type)
    if linked:
        _link("TX-1", *linked)
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(old["receipt_id"], _as_vat_bill(old), actor="t")
    assert e.value.code == "amend_tax_unlinked" and "TX-1" in e.value.message
    assert _pimas_writes(conn) == []
    assert memory.get_receipt(old["receipt_id"])["status"] == "editing"


def test_tax_invoice_posted_during_the_edit_is_caught_in_the_transaction(note_to_vat, memory):
    old, conn = note_to_vat([_jm0_row("TX-1", BILLNO, f"JM0 GR {BILLNO}")], seen_by_check=[])
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(old["receipt_id"], _as_vat_bill(old), actor="t")
    assert e.value.code == "amend_tax_concurrent" and "TX-1" in e.value.message
    assert _pimas_writes(conn) == []
    assert memory.get_receipt(old["receipt_id"])["status"] == "editing"


def test_unreadable_match_state_refuses_the_change(note_to_vat, monkeypatch):
    old, conn = note_to_vat([_jm0_row("TX-1", BILLNO, f"JM0 GR {BILLNO}")])

    def down(*_a):
        raise HqReceiveError("tax_overlay_failed", "down")

    monkeypatch.setattr(db_v2, "list_vendor_tax_docs", down)
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(old["receipt_id"], _as_vat_bill(old), actor="t")
    assert e.value.code == "tax_overlay_failed" and _pimas_writes(conn) == []


@pytest.mark.parametrize("jm0", [[], [_jm0_row("TX-9", "GR-X", "JM0 GR GR-X +1")]])
def test_note_without_own_tax_invoice_still_becomes_vat(note_to_vat, memory, jm0):
    """TX-9 shares a product code but is fully matched to two other notes."""
    old, conn = note_to_vat(jm0)
    if jm0:
        _link("TX-9", "other-1", "other-2")
    out = service.amend_receipt(old["receipt_id"], _as_vat_bill(old), actor="t")
    assert out["dry_run"] is False
    (_, header), = conn.sql("SET JOURMODE = :jourmode, JOURDATE = :billdate, BILLDATE = :billdate, BOOKNO")
    assert header["jourmode"] == "1" and header["tax"] == 17.5
    assert memory.get_receipt(old["receipt_id"])["doc_type"] == "tax_invoice"


def test_other_edits_of_a_note_do_not_run_the_vat_check(note_to_vat):
    old, conn = note_to_vat([_jm0_row("TX-1", BILLNO, f"JM0 GR {BILLNO}")])
    payload = _edit_payload(old, doc_type="delivery_note", bill_net=267.5, notes="แก้หมายเหตุ")
    assert service.amend_receipt(old["receipt_id"], payload, actor="t")["dry_run"] is False


# ---------------------------------------------------------------- paid bills (money-neutral only)


def _paid_oil_bill(memory, **conn_over):
    """B2611-0866: 156 pcs, net 68,657.92, paid by P6912-004, keyed as one line."""
    payload = _payload(
        vendor_billno="B2611-0866", receive_date="2026-11-25", vendor_bill_date="2026-11-25",
        bill_net=68657.92,
        lines=[{"bcode": "A1", "descr": "oil", "ui": "กล.", "bill_qty": 156, "received_qty": 156,
                "entry_mode": "total", "line_total": 68657.92}],
    )
    rid = service.create_draft(payload, actor="t")["receipt_id"]
    memory.mark_confirmed(rid, kcw_billno="KBN691200906", pimas_billno="B2611-0866", actor="t", dry_run=False)
    old = db_v2.unlock_receipt(rid, actor="t", reason="แยกของแถม")
    over = {"BILLNO": "B2611-0866", "BILLDATE": datetime(2026, 11, 25), "JOURMODE": "1",
            "BEFORETAX": 64166.28, "TAX": 4491.64, "PAID": "Y", "VOUCNO2": "P6912-004",
            "NOTENO": "7STATE11/69", **conn_over}
    return old, _conn_for(old, iclow={}, pidet_trigger=True, **over)


def _split_free(old, **over):
    """What staff key: แยก VAT, 150 @ 455.08 less 6%, plus 6 free on their own line."""
    no = old["lines"][0]["line_no"]
    payload = {
        "vendor_acctno": "V1", "vendor_billno": "B2611-0866", "vendor_bill_date": "2026-11-25",
        "receive_date": "2026-11-25", "vat_mode": "exclusive", "doc_type": "tax_invoice",
        "pay_method": "credit", "bill_net": 68657.92, "reason": "แยกของแถม",
        "lines": [
            {"line_no": no, "bcode": "A1", "descr": "oil", "ui": "กล.", "bill_qty": 150, "received_qty": 150,
             "entry_mode": "price", "bill_price": 455.08, "line_discount_type": "pct", "line_discount_value": 6},
            {"bcode": "A1", "descr": "oil", "ui": "กล.", "bill_qty": 6, "received_qty": 6,
             "entry_mode": "price", "bill_price": 0},
        ],
    }
    payload.update(over)
    return payload


def test_admin_splits_free_goods_on_a_paid_bill(memory, monkeypatch):
    _enabled(monkeypatch)
    old, conn = _paid_oil_bill(memory)
    # December bought the same oil at the same unit cost: that purchase owns the product cost.
    conn.newer_bill, conn.newer_date = {"A1": "B2612-1062"}, datetime(2026, 12, 23)
    cost_before = conn.icmas["A1"]["COSTLAST"]
    _wire_writer(monkeypatch, conn)
    out = service.amend_receipt(old["receipt_id"], _split_free(old), actor="Cartoon", allow_paid=True)

    assert [(r["LINE"], r["QTY"], r["CANCELED"]) for r in conn.pidet] == [(10, 150, "N"), (20, 6, "N")]
    amounts = [p["amount"] for s, p in conn.log if "dbo.PIDET" in s and "amount" in p]
    assert amounts == [pytest.approx(64166.28), 0]
    ((sql, p),) = conn.sql("UPDATE dbo.PIMAS")
    assert sql.startswith("UPDATE dbo.PIMAS SET LINES = :lines, DISCOUNT = :discount WHERE")
    assert p["lines"] == 2
    assert conn.icmas["A1"]["QTYOH2"] == 10.0  # 156 before, 156 after
    assert conn.icmas["A1"]["COSTLAST"] == cost_before
    assert not [s for s, _ in conn.sql("UPDATE dbo.ICMAS") if "COSTLAST" in s or "DATELAST" in s]
    assert any("P6912-004" in w for w in out["warnings"])
    assert any("ใหม่กว่า (B2612-1062)" in w for w in out["warnings"])
    assert not any("ตรวจผลกระทบ" in w for w in out["warnings"])  # no cost was changed
    saved = memory.get_receipt(old["receipt_id"])
    assert saved["status"] == "confirmed" and saved["net"] == pytest.approx(68657.92)
    (audit,) = db_v2.list_amendments(old["receipt_id"])
    assert audit["amended_by"] == "Cartoon"
    assert audit["parts9"]["paid_bill"] == {"voucno": "P6912-004", "noteno": "7STATE11/69"}


def test_paid_bill_needs_admin_at_save_even_after_unlock(memory, monkeypatch):
    _enabled(monkeypatch)
    old, conn = _paid_oil_bill(memory)
    _wire_writer(monkeypatch, conn)
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(old["receipt_id"], _split_free(old), actor="staff")
    assert e.value.code == "payable_paid"
    assert not conn.sql("UPDATE dbo.") and not conn.sql("INSERT INTO")
    assert memory.get_receipt(old["receipt_id"])["status"] == "editing"


def _more_free(p):
    p["lines"][1].update(bill_qty=7, received_qty=7)


def _other_price(p):
    p["lines"][0]["bill_price"] = 455.18
    p["bill_net"] = None


@pytest.mark.parametrize("change, label", [
    (_other_price, "ยอดสุทธิ"),
    (_more_free, "จำนวนรวม A1"),
    (lambda p: p.update(vendor_acctno="V2"), "เจ้าหนี้"),
    (lambda p: p.update(vendor_billno="B2611-0867"), "เลขที่บิล"),
    (lambda p: p.update(receive_date="2026-11-26"), "วันที่รับ"),
    (lambda p: p.update(vendor_bill_date="2026-11-26"), "วันที่บิล"),
    (lambda p: p.update(pay_method="cash"), "วิธีชำระ"),
    (lambda p: p.update(doc_type="delivery_note"), "ประเภทเอกสาร"),
])
def test_paid_bill_refuses_anything_that_moves_money_or_identity(memory, monkeypatch, change, label):
    _enabled(monkeypatch)
    old, conn = _paid_oil_bill(memory)
    _wire_writer(monkeypatch, conn)
    payload = _split_free(old)
    change(payload)
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(old["receipt_id"], payload, actor="Cartoon", allow_paid=True)
    assert e.value.code == "paid_edit_not_neutral" and label in e.value.message
    assert not conn.sql("UPDATE dbo.") and not conn.sql("INSERT INTO")


def test_paid_bill_total_is_checked_against_parts9_not_the_overlay(memory, monkeypatch):
    _enabled(monkeypatch)
    old, conn = _paid_oil_bill(memory, BEFORETAX=64166.27, TAX=4491.65)
    _wire_writer(monkeypatch, conn)
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(old["receipt_id"], _split_free(old), actor="Cartoon", allow_paid=True)
    assert e.value.code == "paid_edit_not_neutral" and "VAT" in e.value.message


@pytest.mark.parametrize("over, code", [({"POSTED1": "Y"}, "period_closed"), ({"DONE": "Y"}, "period_closed"),
                                        ({"PAID": "N", "VOUCNO2": ""}, "payable_noted")])
def test_admin_right_does_not_open_posted_or_noted_bills(memory, monkeypatch, over, code):
    _enabled(monkeypatch)
    old, conn = _paid_oil_bill(memory, **over)
    _wire_writer(monkeypatch, conn)
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(old["receipt_id"], _split_free(old), actor="Cartoon", allow_paid=True)
    assert e.value.code == code


@pytest.mark.parametrize("newer, moved", [(datetime(2026, 12, 23), False), (datetime(2026, 12, 1), True)])
def test_unpaid_edit_leaves_cost_to_a_later_purchase_at_the_same_price(memory, monkeypatch, newer, moved):
    _enabled(monkeypatch)
    old = _confirmed(memory)  # received 2026-12-01
    conn = _conn_for(old)
    conn.newer_date = newer
    _wire_writer(monkeypatch, conn)
    receive_amend.amend_vendor_receive(old, _new_receipt(old, line_total=250.0), operator="t")
    assert bool(conn.sql("COSTLAST = :cost")) is moved


def test_router_passes_the_savers_paid_right(monkeypatch):
    from app.routers import hq_receive as router

    seen = {}
    monkeypatch.setattr(router, "_require_api", lambda r: (SimpleNamespace(line_user_id="U1", display_name="x"), None))
    monkeypatch.setattr(router, "can_amend_paid_bill", lambda uid: uid == "U1")
    monkeypatch.setattr(router, "amend_receipt", lambda rid, body, **kw: seen.update(kw) or {})
    router.api_amend(None, "r1", router.AmendBody())
    assert seen == {"actor": "x", "allow_paid": True}


# ------------------------------------------- stamp-only paid bill: correct pay method


def _stamp_paid_bill(memory, *, pay_method="cash", **conn_over):
    """Kacc9 cash stamp: PAID/CASHAMT set, no voucher. Example: 7NSTG IV 69120113."""
    payload = _payload(pay_method=pay_method, vendor_billno="IV 69120113")
    rid = service.create_draft(payload, actor="t")["receipt_id"]
    memory.mark_confirmed(
        rid, kcw_billno="KBN691201302", pimas_billno="IV 69120113", actor="t", dry_run=False
    )
    old = db_v2.unlock_receipt(rid, actor="t", reason="แก้การชำระ")
    plan = plan_receive(old)
    over = {
        "BILLNO": "IV 69120113",
        "BILLDATE": datetime(2026, 12, 1),
        "JOURMODE": "1",
        "BEFORETAX": plan["beforetax"],
        "TAX": plan["tax"],
        "AFTERTAX": plan["aftertax"],
        "PAID": "Y",
        "VOUCNO2": "",
        "CASHAMT": plan["aftertax"],
        "CHKAMT": 0,
        "NOTENO": "",
        **conn_over,
    }
    return old, _conn_for(old, **over)


def test_admin_corrects_a_cash_stamp_to_credit(memory, monkeypatch):
    _enabled(monkeypatch)
    old, conn = _stamp_paid_bill(memory)
    _wire_writer(monkeypatch, conn)
    out = service.amend_receipt(
        old["receipt_id"],
        _edit_payload(old, pay_method="credit", reason="คีย์ชำระสดผิด"),
        actor="Cartoon",
        allow_paid=True,
    )
    assert out["dry_run"] is False
    ((_, header),) = conn.sql("SET JOURMODE = :jourmode, JOURDATE = :billdate, BILLDATE = :billdate, BOOKNO")
    assert header["bookno"] == receive_amend.BOOKNO_CREDIT
    assert header["cashed"] == "N"
    assert header["dueamt"] == pytest.approx(float(old["net"]))
    ((_, cleared),) = conn.sql("SET PAID = 'N'")
    assert cleared["bn"] == "IV 69120113"
    assert memory.get_receipt(old["receipt_id"])["pay_method"] == "credit"
    assert any("ล้างสถานะชำระ" in w for w in out["warnings"])
    (audit,) = db_v2.list_amendments(old["receipt_id"])
    assert audit["parts9"]["paid_bill"] is None
    assert audit["parts9"]["payment_stamp_cleared"]["from"] == "cash"
    assert audit["parts9"]["payment_stamp_cleared"]["to"] == "credit"
    assert audit["parts9"]["payment_stamp_cleared"]["cashamt"] == pytest.approx(float(old["net"]))


def test_admin_corrects_a_cheque_stamp_to_cash_shape(memory, monkeypatch):
    _enabled(monkeypatch)
    old, conn = _stamp_paid_bill(memory, pay_method="credit", CASHAMT=0, CHKAMT=267.5, PAID="Y")
    _wire_writer(monkeypatch, conn)
    service.amend_receipt(
        old["receipt_id"],
        _edit_payload(old, pay_method="cash", reason="คีย์ลงบัญชีผิด"),
        actor="Cartoon",
        allow_paid=True,
    )
    ((_, header),) = conn.sql("SET JOURMODE = :jourmode, JOURDATE = :billdate, BILLDATE = :billdate, BOOKNO")
    assert header["bookno"] == receive_amend.BOOKNO_CASH
    assert header["cashed"] == "Y" and header["dueamt"] == 0
    assert conn.sql("SET PAID = 'N'")
    (listed,) = service.history_payload()["receipts"]
    assert listed["pay_method"] == "cash"


def test_staff_cannot_correct_a_cash_stamp(memory, monkeypatch):
    _enabled(monkeypatch)
    old, conn = _stamp_paid_bill(memory)
    _wire_writer(monkeypatch, conn)
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(
            old["receipt_id"],
            _edit_payload(old, pay_method="credit", reason="คีย์ชำระสดผิด"),
            actor="staff",
        )
    assert e.value.code == "payable_paid"
    assert not conn.sql("UPDATE dbo.")


def test_stamp_correction_still_refuses_a_money_change(memory, monkeypatch):
    _enabled(monkeypatch)
    old, conn = _stamp_paid_bill(memory)
    _wire_writer(monkeypatch, conn)
    payload = _edit_payload(old, pay_method="credit", reason="คีย์ชำระสดผิด")
    payload["lines"][0]["line_total"] = 200
    payload["bill_net"] = None
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(old["receipt_id"], payload, actor="Cartoon", allow_paid=True)
    assert e.value.code == "paid_edit_not_neutral" and "ยอดสุทธิ" in e.value.message
    assert not conn.sql("UPDATE dbo.")


def test_stamp_correction_refuses_a_pay_note(memory, monkeypatch):
    _enabled(monkeypatch)
    old, conn = _stamp_paid_bill(memory, NOTENO="PN-77")
    _wire_writer(monkeypatch, conn)
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(
            old["receipt_id"],
            _edit_payload(old, pay_method="credit", reason="คีย์ชำระสดผิด"),
            actor="Cartoon",
            allow_paid=True,
        )
    assert e.value.code == "payable_noted"
    assert not conn.sql("UPDATE dbo.")


def test_stamp_paid_line_edit_keeps_the_stamp_when_pay_method_stays(memory, monkeypatch):
    _enabled(monkeypatch)
    old, conn = _stamp_paid_bill(memory)
    _wire_writer(monkeypatch, conn)
    service.amend_receipt(
        old["receipt_id"],
        _edit_payload(old, pay_method="cash", reason="แก้หมายเหตุ", notes="ตรวจแล้ว"),
        actor="Cartoon",
        allow_paid=True,
    )
    ((sql, _),) = conn.sql("UPDATE dbo.PIMAS")
    assert sql.startswith("UPDATE dbo.PIMAS SET LINES = :lines, DISCOUNT = :discount WHERE")
    assert not conn.sql("SET PAID = 'N'")


def test_voucher_paid_bill_still_refuses_a_pay_method_change(memory, monkeypatch):
    _enabled(monkeypatch)
    old, conn = _stamp_paid_bill(memory, VOUCNO2="P6912-004", CASHAMT=0, PAID="Y")
    _wire_writer(monkeypatch, conn)
    with pytest.raises(HqReceiveError) as e:
        service.amend_receipt(
            old["receipt_id"],
            _edit_payload(old, pay_method="credit", reason="คีย์ชำระสดผิด"),
            actor="Cartoon",
            allow_paid=True,
        )
    assert e.value.code == "paid_edit_not_neutral" and "วิธีชำระ" in e.value.message
    assert not conn.sql("UPDATE dbo.")


def test_unpaid_cash_bill_can_change_pay_method_without_the_paid_right(memory, monkeypatch):
    _enabled(monkeypatch)
    payload = _payload(pay_method="cash")
    rid = service.create_draft(payload, actor="t")["receipt_id"]
    memory.mark_confirmed(rid, kcw_billno=BILLNO, pimas_billno=BILLNO, actor="t", dry_run=False)
    old = db_v2.unlock_receipt(rid, actor="t", reason="แก้การชำระ")
    conn = _conn_for(old)
    _wire_writer(monkeypatch, conn)
    service.amend_receipt(
        old["receipt_id"],
        _edit_payload(old, pay_method="credit", reason="คีย์ชำระสดผิด"),
        actor="staff",
    )
    ((_, header),) = conn.sql("SET JOURMODE = :jourmode, JOURDATE = :billdate, BILLDATE = :billdate, BOOKNO")
    assert header["bookno"] == receive_amend.BOOKNO_CREDIT and header["cashed"] == "N"
    assert not conn.sql("SET PAID = 'N'")
    assert memory.get_receipt(old["receipt_id"])["pay_method"] == "credit"
