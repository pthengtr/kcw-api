"""One-bill fix for paid bill KBN691201046: import its credit note; split the free item only on request."""

from __future__ import annotations

import copy
from datetime import datetime
from types import SimpleNamespace
from typing import Any

import pytest

from scripts import remediate_kbn691201046_free_line as fix
from src.hq_receive import config, db, db_v2, legacy_adopt
from src.transfer.writers import _engine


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
        self.cns = [{"BILLNO": "-202512/00062", "TAX": -392.0, "AFTERTAX": -5992.0, "VOUCNO2": "P6903-088", "QTY": -2.0}]
        self.vendor_cn_bills: list[dict[str, Any]] = []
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
        elif "IN (:full, :short)" in sql:
            rows = self.vendor_cn_bills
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
        lambda p: p.cns[0].update(TAX=0.0),
        lambda p: p.vendor_cn_bills.append({"BILLNO": "-202608/00103"}),  # keyed as a second return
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


class FakeEngine:
    def __init__(self, conn: Any) -> None:
        self.conn = conn

    def connect(self) -> Any:
        return self

    begin = connect

    def __enter__(self) -> Any:
        return self.conn

    def __exit__(self, *exc: Any) -> None:
        return None


class FakeCreditNoteTable:
    """Supabase update of hq_receive.credit_notes, kept in the same store the overlay reads."""

    def update(self, patch: dict[str, Any]) -> Any:
        self.patch = patch
        return self

    def eq(self, key: str, value: str) -> Any:
        self.rows = [r for r in db._MEMORY_CREDIT_NOTES.values() if r[key] == value]
        return self

    def execute(self) -> Any:
        for row in self.rows:
            row.update(self.patch)
        return SimpleNamespace(data=copy.deepcopy(self.rows))


@pytest.fixture
def live(monkeypatch):
    """Whole script against fake PARTS9 and the in-memory overlay."""
    p9 = FakeParts9()
    monkeypatch.setattr(fix, "load_dotenv", lambda *a, **k: None)
    monkeypatch.setattr(config, "get_hq_receive_settings", lambda: SimpleNamespace(write_enabled=True))
    for mod, name in (
        (_engine, "reader_engine_for_branch"),
        (_engine, "writer_engine_for_branch"),
        (legacy_adopt, "writer_engine_for_branch"),
    ):
        monkeypatch.setattr(mod, name, lambda branch: FakeEngine(p9))
    for mod in (db, db_v2):
        monkeypatch.setattr(mod, "_use_memory", lambda: True)
    # Both refuse the in-memory overlay, which is right outside tests.
    monkeypatch.setattr(db_v2, "_require_supabase_active", lambda **k: None)
    monkeypatch.setattr(db_v2, "assert_amendment_log_ready", lambda: None)
    monkeypatch.setattr(db_v2, "_MEMORY", {fix.RECEIPT_ID: _receipt()})
    monkeypatch.setattr(db_v2, "_MEMORY_AMENDMENTS", [])
    monkeypatch.setattr(db, "_MEMORY_CREDIT_NOTES", {})
    monkeypatch.setattr(db, "get_hq_receive_supabase_client", lambda: None)
    monkeypatch.setattr(db, "_table", lambda client, name: FakeCreditNoteTable())
    monkeypatch.setattr(db, "get_receipt", lambda rid: copy.deepcopy(db_v2._MEMORY[rid]))
    # Credit note as it is in PARTS9.
    monkeypatch.setattr(legacy_adopt, "_fetch_pimas_header", lambda conn, bn, acctno="": {
        "BILLNO": bn, "ACCTNO": "7PB", "ACCTNAME": "เดชณรงค์", "BILLTYPE": "2", "BOOKNO": "5", "JOURMODE": "1",
        "BILLDATE": datetime(2025, 12, 24), "BEFORETAX": -5600.0, "TAX": -392.0, "AFTERTAX": -5992.0, "VAT": 7,
        "PO": fix.BILLNO, "REMARKS": "12/01/2569##0275555000306",
    })
    monkeypatch.setattr(legacy_adopt, "_fetch_pidet_rows", lambda conn, bn, acctno="", billdate=None: (
        [{"line_no": 10, "bcode": fix.BCODE, "qty": -2.0, "cost": 2800.0, "unit_cost": 2800.0, "amount": -5600.0}],
        "คืนเนื่องจาก รั่ว",
    ))
    return p9


APPLY = ["--apply", "--approved-by", "acc"]
SPLIT = ["--split-bill", *APPLY]


def test_default_imports_credit_note_and_leaves_the_purchase_bill_alone(live):
    head, lines, product = dict(live.head), copy.deepcopy(live.lines), dict(live.product)
    assert fix.main(APPLY) == 0
    assert live.writes == []
    assert (live.head, live.lines, live.product) == (head, lines, product)
    saved = db_v2._MEMORY[fix.RECEIPT_ID]
    assert saved["status"] == "confirmed"
    assert [(ln["qty"], ln["cost"], ln["amount"]) for ln in saved["lines"]] == [(11, 2545.4545, 28000)]
    assert db_v2._MEMORY_AMENDMENTS == []
    # The credit keeps the vendor's price, and those 2 pcs can no longer be returned again.
    (cn,) = db._MEMORY_CREDIT_NOTES.values()
    assert (cn["aftertax"], cn["lines"][0]["cost"]) == (-5992.0, 2800.0)
    assert db.returned_qty_by_line(fix.RECEIPT_ID) == {10: 2.0}

    assert fix.main(APPLY) == 0  # a second run changes nothing
    assert len(db._MEMORY_CREDIT_NOTES) == 1 and live.writes == []


def _assert_linked_once() -> None:
    (cn,) = db._MEMORY_CREDIT_NOTES.values()
    assert (cn["cn_billno"], cn["vendor_cn_no"], cn["vendor_cn_date"]) == (
        "-202512/00062", "IS-202608/00103", "2026-08-31",
    )
    assert (cn["status"], cn["tax"], cn["aftertax"], cn["updated_by"]) == ("completed", -392.0, -5992.0, "acc")
    assert cn["reason"].startswith("คืนเนื่องจาก รั่ว | ") and cn["reason"].count("IS-202608/00103") == 1
    assert db.returned_qty_by_line(fix.RECEIPT_ID) == {10: 2.0}


def test_vendor_credit_note_is_linked_to_the_existing_return(live):
    product, cns = dict(live.product), copy.deepcopy(live.cns)
    for _ in range(2):  # a second run changes nothing
        assert fix.main(APPLY) == 0
        _assert_linked_once()
    assert live.writes == [] and (live.product, live.cns) == (product, cns)


def test_credit_note_imported_earlier_is_only_linked(live):
    fix.import_credit_note(approved_by="earlier")
    db_v2._MEMORY[fix.RECEIPT_ID]["status"] = "confirmed"
    assert fix.main(APPLY) == 0
    _assert_linked_once()
    assert live.writes == []


def test_link_that_is_not_saved_is_reported_and_can_be_rerun(live, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(FakeCreditNoteTable, "execute", lambda self: SimpleNamespace(data=[]))
        with pytest.raises(fix.Refused, match="was not saved"):
            fix.main(APPLY)
    assert fix.main(APPLY) == 0
    _assert_linked_once()


def test_refuses_to_replace_another_vendor_number(live):
    fix.import_credit_note(approved_by="earlier")
    (cn,) = db._MEMORY_CREDIT_NOTES.values()
    cn["vendor_cn_no"] = "IS-202609/00001"
    with pytest.raises(fix.Refused, match="another vendor number"):
        fix.main(APPLY)
    assert cn["vendor_cn_no"] == "IS-202609/00001"


def test_default_refuses_a_half_saved_split(live):
    fix.split_parts9(live)
    db_v2._MEMORY[fix.RECEIPT_ID]["status"] = "confirming"
    with pytest.raises(fix.Refused, match="--split-bill"):
        fix.main(APPLY)
    assert db._MEMORY_CREDIT_NOTES == {}
    assert fix.main(SPLIT) == 0
    assert db_v2._MEMORY[fix.RECEIPT_ID]["status"] == "confirmed"


@pytest.mark.parametrize("args", [[], ["--split-bill"]])
def test_preview_writes_nothing(live, args):
    assert fix.main(args) == 0
    assert live.writes == []
    assert db_v2._MEMORY[fix.RECEIPT_ID]["status"] == "editing"
    assert db._MEMORY_CREDIT_NOTES == {} and db_v2._MEMORY_AMENDMENTS == []


def test_split_imports_credit_note_on_the_paid_line_without_cutting_stock(live):
    product, cns = dict(live.product), copy.deepcopy(live.cns)
    assert fix.main(SPLIT) == 0
    (cn,) = db._MEMORY_CREDIT_NOTES.values()
    assert (cn["receipt_id"], cn["cn_billno"], cn["status"]) == (fix.RECEIPT_ID, fix.CN_BILLNO, "completed")
    assert (cn["beforetax"], cn["tax"], cn["aftertax"]) == (-5600.0, -392.0, -5992.0)
    assert [(ln["line_no"], ln["qty"], ln["cost"]) for ln in cn["lines"]] == [(10, 2.0, 2800.0)]
    assert db.returned_qty_by_line(fix.RECEIPT_ID) == {10: 2.0}
    assert (live.product, live.cns) == (product, cns)
    assert len(live.writes) == 3  # the split only

    assert fix.main(SPLIT) == 0  # a second run changes nothing
    assert len(live.writes) == 3
    assert len(db._MEMORY_CREDIT_NOTES) == 1 and len(db_v2._MEMORY_AMENDMENTS) == 1


def test_rerun_after_failed_import_only_imports(live, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(db, "save_credit_note", lambda row: (_ for _ in ()).throw(RuntimeError("supabase down")))
        with pytest.raises(RuntimeError):
            fix.main(SPLIT)
    assert db_v2._MEMORY[fix.RECEIPT_ID]["status"] == "confirmed"
    assert fix.main(SPLIT) == 0
    assert len(live.writes) == 3
    assert len(db._MEMORY_CREDIT_NOTES) == 1 and len(db_v2._MEMORY_AMENDMENTS) == 1
