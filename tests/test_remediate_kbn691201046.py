"""One-bill fix: split the free item out of paid bill KBN691201046 with no money or stock movement."""

from __future__ import annotations

import copy
from datetime import datetime
from types import SimpleNamespace
from typing import Any

import pytest

from scripts import remediate_kbn691201046_free_line as fix
from src.hq_receive import db, db_v2


class FakeParts9:
    """Holds the bill and rebuilds QTYOH2 on PIDET writes like the live trigger."""

    def __init__(self) -> None:
        self.head = {
            "BILLDATE": datetime(2025, 11, 27), "BEFORETAX": 28000.0, "TAX": 1960.0, "AFTERTAX": 29960.0,
            "DUEAMT": 29960.0, "CASHAMT": 0.0, "CHKAMT": 0.0, "LINES": 1, "PAID": "Y",
            "NOTENO": "-202512/00270", "VOUCNO2": "P6903-088", "CANCELED": "N",
            "POSTED1": "N", "POSTED2": "N", "DONE": "N",
        }
        self.lines = [{"LINE": 10, "BCODE": "30052792", "QTY": 11.0, "AMOUNT": 28000.0, "CANCELED": "N"}]
        self.cns = [{"BILLNO": "-202512/00062", "AFTERTAX": -5992.0, "VOUCNO2": "P6903-088", "QTY": -2.0}]
        self.product = {"QTYOH2": 0.0, "COSTLAST": 2800.0, "COSTNET": 2996.0, "COSTSET1": 2800.0}
        self.other_qty = -11.0
        self.writes: list[str] = []

    def ledger(self) -> float:
        return self.other_qty + sum(ln["QTY"] for ln in self.lines)

    def execute(self, stmt: Any, params: Any = None) -> Any:
        sql = " ".join(str(stmt).split())
        if sql.startswith(("UPDATE", "INSERT")):
            self.writes.append(sql)
            if sql.startswith("UPDATE dbo.PIMAS"):
                self.head["LINES"] = 2
            elif sql.startswith("UPDATE dbo.PIDET"):
                self.lines[0]["QTY"] = 10.0
            else:
                self.lines.append({**self.lines[0], "LINE": 20, "QTY": 1.0, "AMOUNT": 0.0})
            if "dbo.PIDET" in sql:
                self.product["QTYOH2"] = self.ledger()
            return SimpleNamespace(rowcount=1)
        if "SIDET" in sql:
            rows = [{"QTY": self.ledger()}]
        elif "FROM dbo.PIMAS m" in sql:
            rows = self.cns
        elif "FROM dbo.PIMAS" in sql:
            rows = [self.head]
        elif "FROM dbo.PIDET" in sql:
            rows = self.lines
        else:
            rows = [self.product]
        rows = copy.deepcopy(rows)
        return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: rows))


def _receipt() -> dict[str, Any]:
    return {
        "receipt_id": fix.RECEIPT_ID, "kcw_billno": fix.KBN, "pimas_billno": fix.BILLNO,
        "vendor_acctno": "7PB", "status": "editing", "vat_mode": "inclusive", "doc_type": "tax_invoice",
        "subtotal": 28000, "discount": 0, "vat": 1960, "net": 29960, "bill_net": 29960, "net_adjust": 0,
        "header_discount_type": "baht", "header_discount_value": 0,
        "lines": [{
            "line_no": 10, "bcode": "30052792", "descr": "กระบอกช่วยยก", "ui": "หน่วย", "qty": 11,
            "bill_qty": 11, "received_qty": 11, "free_qty": 0, "cost": 2545.4545, "unit_cost_4dp": 2545.4545,
            "discount": 0, "amount": 28000, "line_base_2dp": 28000, "status": "ok",
        }],
    }


def test_split_changes_only_the_two_lines_and_line_count():
    p9 = FakeParts9()
    head, product, cns = dict(p9.head), dict(p9.product), copy.deepcopy(p9.cns)
    fix.split_parts9(p9)
    assert [(ln["LINE"], ln["QTY"], ln["AMOUNT"]) for ln in p9.lines] == [(10, 10.0, 28000.0), (20, 1.0, 0.0)]
    assert p9.head == {**head, "LINES": 2}
    assert (p9.product, p9.cns) == (product, cns)
    assert not any("ICMAS" in w or "ICLOW" in w or "PVMAS" in w for w in p9.writes)


def test_second_run_writes_nothing():
    p9 = FakeParts9()
    fix.split_parts9(p9)
    p9.writes.clear()
    fix.split_parts9(p9)
    assert p9.writes == []


@pytest.mark.parametrize(
    "change",
    [
        lambda p: p.head.update(AFTERTAX=29000.0),
        lambda p: p.head.update(VOUCNO2="P6903-999"),
        lambda p: p.head.update(PAID="N"),
        lambda p: p.head.update(CANCELED="Y"),
        lambda p: p.head.update(POSTED1="Y"),
        lambda p: p.lines[0].update(QTY=12.0),
        lambda p: p.lines.append({**p.lines[0], "LINE": 20, "CANCELED": "Y"}),
        lambda p: p.cns.clear(),
        lambda p: p.cns[0].update(QTY=-3.0),
        lambda p: p.cns.append({**p.cns[0], "BILLNO": "-202601/00001"}),
        lambda p: p.product.update(QTYOH2=5.0),  # stale on-hand: the trigger would move stock
    ],
)
def test_refuses_before_writing_when_live_data_differs(change):
    p9 = FakeParts9()
    change(p9)
    with pytest.raises(fix.Refused):
        fix.split_parts9(p9)
    assert p9.writes == []


def test_stock_movement_during_the_write_is_rejected():
    p9 = FakeParts9()
    ledger = p9.ledger
    p9.ledger = lambda: ledger() + (1 if p9.writes else 0)  # type: ignore[method-assign]
    with pytest.raises(fix.Refused, match="stock or product cost moved"):
        fix.split_parts9(p9)


def test_overlay_is_split_with_history_and_same_totals(monkeypatch):
    monkeypatch.setattr(db, "_use_memory", lambda: True)
    monkeypatch.setattr(db_v2, "_use_memory", lambda: True)
    monkeypatch.setattr(db_v2, "_MEMORY_AMENDMENTS", [])
    receipt = _receipt()
    monkeypatch.setitem(db_v2._MEMORY, fix.RECEIPT_ID, copy.deepcopy(receipt))
    for _ in range(2):  # a retry must not add a second history row
        fix.save_overlay(receipt, fix.overlay_lines(receipt), approved_by="acc")
    saved = db_v2._MEMORY[fix.RECEIPT_ID]
    assert (saved["status"], saved["net"], saved["vat"]) == ("confirmed", 29960, 1960)
    assert [(ln["line_no"], ln["received_qty"], ln["cost"], ln["amount"]) for ln in saved["lines"]] == [
        (10, 10.0, 2800.0, 28000.0), (20, 1.0, 0.0, 0.0),
    ]
    (history,) = db_v2._MEMORY_AMENDMENTS
    assert history["amended_by"] == "acc"
    assert history["before"]["lines"][0]["bill_qty"] == 11
    assert [ln["bill_qty"] for ln in history["after"]["lines"]] == [10.0, 1.0]


def test_apply_needs_a_named_approver():
    with pytest.raises(SystemExit) as e:
        fix.main(["--apply"])
    assert e.value.code == 2
