"""Same item keyed twice on a bill: 10 @ x + 1 free, or 5 @ x + 1 at half price."""

from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace
from typing import Any

import pytest

from src.hq_receive import db, db_v2, service
from src.hq_receive.guards import HqReceiveError
from src.hq_receive.ui import page
from src.hq_receive.writers import credit_note_pimas, receive_amend, receive_pimas

BILLNO = "INV-FREE-1"


@pytest.fixture
def memory(monkeypatch):
    monkeypatch.setattr(db, "_use_memory", lambda: True)
    monkeypatch.setattr(db_v2, "_use_memory", lambda: True)
    cfg = SimpleNamespace(
        write_enabled=False, hq_receive_require_supabase=False, hq_receive_period_lock_through=""
    )
    monkeypatch.setattr(service, "get_hq_receive_settings", lambda: cfg)
    monkeypatch.setattr(db_v2, "get_hq_receive_settings", lambda: cfg)
    monkeypatch.setattr(credit_note_pimas, "get_hq_receive_settings", lambda: cfg)
    stores = (db._MEMORY, db._MEMORY_CREDIT_NOTES, db._MEMORY_CLAIMS)
    for s in stores:
        s.clear()
    yield db
    for s in stores:
        s.clear()


def _line(qty: float, price: float, **over: Any) -> dict[str, Any]:
    return {
        "bcode": "A1", "descr": "part", "ui": "ชิ้น", "bill_qty": qty, "received_qty": qty,
        "entry_mode": "price", "bill_price": price, **over,
    }


def _confirmed(memory, lines: list[dict[str, Any]], net: float) -> dict[str, Any]:
    rid = service.create_draft(
        {
            "vendor_acctno": "V1", "vendor_name": "Vendor", "vendor_billno": BILLNO,
            "vendor_bill_date": "2026-12-08", "receive_date": "2026-12-08",
            "vat_mode": "non_vat", "doc_type": "receipt", "bill_net": net, "lines": lines,
        },
        actor="tester",
    )["receipt_id"]
    memory.mark_confirmed(rid, kcw_billno="KBN1", pimas_billno=BILLNO, actor="tester", dry_run=False)
    return memory.get_receipt(rid)


def _return(receipt, picks: list[tuple[int, float]]) -> dict[str, Any]:
    out = service.return_goods(
        receipt["receipt_id"],
        {"lines": [{"line_no": n, "qty": q} for n, q in picks], "reason": "คืน"},
        actor="tester",
    )
    return out["write"]["credit_note"]


def test_ten_plus_one_free_keeps_two_lines_and_credits_each_at_its_own_price(memory):
    old = _confirmed(memory, [_line(10, 100.0, iclow_id=5), _line(1, 0.0)], 1000.0)
    paid, free = old["lines"]
    assert (paid["unit_cost_4dp"], free["unit_cost_4dp"]) == (100.0, 0.0)
    assert (paid["qty"], free["qty"]) == (10, 1)

    assert _return(old, [(paid["line_no"], 1)])["beforetax"] == -100.0
    both = _return(old, [(paid["line_no"], 10), (free["line_no"], 1)])
    assert both["beforetax"] == -1000.0
    assert [ln["amount"] for ln in both["lines"]] == [1000.0, 0.0]
    with pytest.raises(HqReceiveError) as e:
        _return(old, [(free["line_no"], 1)])
    assert e.value.code == "return_free_only"


def test_sixth_at_half_price_credits_half_price(memory):
    old = _confirmed(memory, [_line(5, 100.0), _line(1, 100.0, line_discount_type="pct", line_discount_value=50)], 550.0)
    paid, half = old["lines"]
    assert _return(old, [(half["line_no"], 1)])["beforetax"] == -50.0
    assert _return(old, [(paid["line_no"], 1)])["beforetax"] == -100.0


def test_pack_line_credits_the_full_pack_price(memory):
    """Unit cost is per piece, return qty is in ลัง — one ลัง of 10 credits 10 pieces."""
    old = _confirmed(memory, [_line(4, 1000.0, ui="ลัง", mtp=10)], 4000.0)
    line = old["lines"][0]
    assert line["unit_cost_4dp"] == 100.0
    plan = _return(old, [(line["line_no"], 1)])
    assert plan["beforetax"] == -1000.0
    assert plan["lines"][0]["price"] == 1000.0


@pytest.mark.parametrize("order", [(0, 1), (1, 0)])
@pytest.mark.parametrize("extra_cost", [0.0, 50.0])
def test_confirm_stamps_product_cost_from_the_full_price_line(monkeypatch, order, extra_cost):
    icmas = {"UI1": "ชิ้น", "UI2": "", "MTP2": 1, "QTYOH2": 3.0, "COSTLAST": 90.0, "ISVAT": "N"}
    inserts: list[dict[str, Any]] = []

    class _Res:
        rowcount = 1

        def __init__(self, row=None):
            self._row = row

        def mappings(self):
            return self

        def first(self):
            return self._row

    class _Conn:
        def execute(self, stmt, params=None):
            sql, params = " ".join(str(stmt).split()), dict(params or {})
            if "FROM dbo.APMAS" in sql:
                return _Res({"ACCTNAME": "Vendor"})
            if "FROM dbo.ICMAS" in sql and "SELECT" in sql:
                return _Res(dict(icmas))
            if "INSERT INTO dbo.PIDET" in sql:
                inserts.append(params)
            if "UPDATE dbo.ICMAS" in sql:
                icmas["QTYOH2"] = params.get("qty", icmas["QTYOH2"])
                icmas["COSTLAST"] = params.get("cost", icmas["COSTLAST"])
            return _Res()

    @contextmanager
    def begin():
        yield _Conn()

    monkeypatch.setattr(
        receive_pimas, "get_hq_receive_settings", lambda: SimpleNamespace(write_enabled=True)
    )
    monkeypatch.setattr(
        receive_pimas, "writer_engine_for_branch", lambda b: SimpleNamespace(begin=begin)
    )
    rows = [
        {"bcode": "A1", "qty": 10, "bill_qty": 10, "received_qty": 10, "cost": 100.0, "amount": 1000.0, "status": "ok"},
        {"bcode": "A1", "qty": 1, "bill_qty": 1, "received_qty": 1, "cost": extra_cost, "amount": extra_cost, "status": "ok"},
    ]
    receive_pimas.post_vendor_receive(
        {
            "vendor_acctno": "V1", "vendor_name": "Vendor", "vendor_billno": BILLNO,
            "vendor_bill_date": "2026-12-01", "receive_date": "2026-12-01", "vat_mode": "non_vat",
            "doc_type": "delivery_note", "bill_net": 1000.0 + extra_cost,
            "lines": [rows[i] for i in order],
        },
        operator="tester",
    )
    assert icmas["COSTLAST"] == 100.0
    assert icmas["QTYOH2"] == 14.0
    assert sorted((p["qty"], p["amount"]) for p in inserts) == [(1, extra_cost), (10, 1000.0)]


def test_amend_uses_the_same_cost_line():
    paid, free = {"bcode": "A1", "qty": 10, "cost": 100.0}, {"bcode": "A1", "qty": 1, "cost": 0.0}
    assert receive_amend._cost_by_bcode([paid]) == receive_amend._cost_by_bcode([paid, free]) == {"A1": 100.0}
    assert receive_amend._cost_by_bcode([free, paid]) == {"A1": 100.0}


def test_ui_has_promo_line_button():
    html = page(user_name="tester", write_enabled=True)
    assert "+ แถม/ราคาพิเศษ" in html
    assert "addPromoLine" in html
