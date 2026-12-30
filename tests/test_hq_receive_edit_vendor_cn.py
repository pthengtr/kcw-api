"""Correcting a saved vendor credit-note number/date (KCCN, money and stock stay)."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
from types import SimpleNamespace

import pytest

from src.hq_receive import db, db_v2, service, vat_evidence
from src.hq_receive.guards import HqReceiveError
from src.hq_receive.ui import page
from src.hq_receive.writers import credit_note_pimas as writer
from tests.test_hq_receive_cn_remarks import _FakeConn, _Result

KCCN = "7KCCN6912-015"
OLD = "202609/00087"
NEW = "-202609/00087"
BILLDATE = datetime(2026, 12, 29)


class _Conn(_FakeConn):
    def execute(self, stmt, params=None):
        sql = " ".join(str(getattr(stmt, "text", stmt)).upper().split())
        if sql.startswith("UPDATE DBO.PIMAS SET BILLNO = :NEW_BN WHERE"):
            self.calls.append((sql, dict(params)))
            hit = (self.pimas["BILLNO"], self.pimas["ACCTNO"]) == (params["old_bn"], params["a"])
            if hit:
                self.pimas["BILLNO"] = params["new_bn"]
            return _Result(rowcount=int(hit))
        return super().execute(stmt, params)

    @property
    def writes(self):
        return [s for s, _ in self.calls if "UPDATE DBO." in " ".join(s.upper().split())]


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setattr(db, "_use_memory", lambda: True)
    monkeypatch.setattr(db_v2, "_use_memory", lambda: True)
    cfg = SimpleNamespace(
        write_enabled=True, hq_receive_require_supabase=False, hq_receive_period_lock_through=""
    )
    monkeypatch.setattr(service, "get_hq_receive_settings", lambda: cfg)
    monkeypatch.setattr(writer, "get_hq_receive_settings", lambda: cfg)
    monkeypatch.setattr(service, "_MARK_CONFIRMED_RETRY_DELAYS", (0, 0))
    monkeypatch.setattr(
        "src.hq_receive.writers.receive_amend.period_lock_date", lambda: None
    )
    rekeyed = []
    monkeypatch.setattr(
        vat_evidence, "_move_line_evidence", lambda **kw: rekeyed.append((kw["old"], kw["new"]))
    )
    db._MEMORY_CREDIT_NOTES.clear()
    db_v2._MEMORY_AMENDMENTS.clear()

    def wire(*, extra=None, **over):
        conn = _Conn(
            pimas={
                "BILLNO": OLD, "ACCTNO": "7PB", "REMARKS": f"{KCCN} 29/12/69",
                "BILLDATE": BILLDATE, "CANCELED": "N", "NOTENO": "", "PAID": "N",
                "BOOKNO": "5", "BILLTYPE": "2", **over,
            },
            extra=extra,
        )

        @contextmanager
        def begin():
            yield conn

        engine = SimpleNamespace(begin=begin)
        monkeypatch.setattr(writer, "writer_engine_for_branch", lambda _b: engine)
        monkeypatch.setattr(service, "writer_engine_for_branch", lambda _b: engine)
        return conn

    yield SimpleNamespace(wire=wire, cfg=cfg, rekeyed=rekeyed)
    db._MEMORY_CREDIT_NOTES.clear()
    db_v2._MEMORY_AMENDMENTS.clear()


def _cn(**over):
    return db.save_credit_note({
        "receipt_id": "r-1", "source_pimas_billno": "BILL-1", "cn_billno": KCCN,
        "vendor_acctno": "7PB", "is_vat": True, "status": "completed", "vendor_cn_no": OLD,
        "vendor_cn_date": "2026-09-29", "aftertax": -2568, "kind": "return", **over,
    })["credit_note_id"]


def _edit(cid, no=NEW, day=None):
    return service.change_vendor_credit_note(
        cid, vendor_cn_no=no, vendor_cn_date=day, actor="สมชาย"
    )


def _refused(code, *args, **kw):
    with pytest.raises(HqReceiveError) as e:
        _edit(*args, **kw)
    assert e.value.code == code
    return str(e.value)


def test_number_changes_everywhere_and_nothing_else(env):
    conn, cid = env.wire(), _cn()
    out = _edit(cid)

    saved = db.get_credit_note(cid)
    assert (saved["vendor_cn_no"], saved["cn_billno"], saved["status"]) == (NEW, KCCN, "completed")
    assert saved["vendor_cn_date"] == "2026-09-29" and saved["source_pimas_billno"] == "BILL-1"
    assert conn.pimas["BILLNO"] == NEW and conn.pimas["REMARKS"] == f"{KCCN} 29/12/69"
    assert conn.pidet_renames == [(OLD, NEW)] and len(conn.writes) == 2
    # Register date of a CN is PIMAS.BILLDATE, not the vendor's date.
    assert env.rekeyed == [
        (("ลดหนี้ซื้อ", OLD, "2026-12-29"), ("ลดหนี้ซื้อ", NEW, "2026-12-29"))
    ]
    (audit,) = db_v2.list_amendments("r-1")
    assert audit["amended_by"] == "สมชาย" and audit["pimas_billno"] == "BILL-1"
    assert [(c["field"], c["old"], c["new"]) for c in audit["changes"]] == [("vendor_cn_no", OLD, NEW)]
    assert KCCN in audit["changes"][0]["label"] and out["warnings"] == []


def test_date_only_change_leaves_parts9_alone_even_when_paid(env):
    conn, cid = env.wire(PAID="Y"), _cn()
    _edit(cid, OLD, "30/09/2569")
    assert db.get_credit_note(cid)["vendor_cn_date"] == "2026-09-30"
    assert conn.calls == [] and env.rekeyed == []


@pytest.mark.parametrize(
    ("code", "over"),
    [
        ("payable_paid", {"PAID": "Y"}),
        ("payable_noted", {"NOTENO": "PN-1"}),
        ("period_closed", {"POSTED1": "Y"}),
        ("cn_canceled", {"CANCELED": "Y"}),
        ("cn_shape", {"BOOKNO": "1", "BILLTYPE": "1"}),
        ("cn_mismatch", {"REMARKS": "7KCCN6912-099 29/12/69"}),
        ("cn_not_found", {"ACCTNO": "7CMT"}),
    ],
)
def test_refusals_write_nothing(env, code, over):
    conn, cid = env.wire(**over), _cn()
    _refused(code, cid)
    assert conn.writes == [] and db.get_credit_note(cid)["vendor_cn_no"] == OLD
    assert db_v2.list_amendments("r-1") == [] and env.rekeyed == []


def test_number_already_used_is_refused(env):
    conn = env.wire(extra=[{"BILLNO": NEW, "ACCTNO": "7CMT", "REMARKS": ""}])
    _refused("duplicate_vendor_cn", _cn())
    assert conn.writes == []


def test_overlay_gates(env):
    env.wire()
    cid = _cn()
    _refused("no_changes", cid, OLD)
    _refused("missing_vendor_cn", cid, "  ")
    _refused("bad_vendor_cn_date", cid, NEW, "3112-09-29")
    _refused("cn_no_vendor_doc", _cn(cn_billno="7KCCN6912-016", vendor_cn_no=None))
    _refused("cn_canceled", _cn(cn_billno="7KCCN6912-017", status="canceled"))


def test_failed_overlay_save_is_finished_by_repeating_the_edit(env, monkeypatch):
    conn, cid = env.wire(), _cn()
    real = db.correct_credit_note_vendor_doc

    def down(*_a, **_k):
        raise RuntimeError("supabase down")

    monkeypatch.setattr(db, "correct_credit_note_vendor_doc", down)
    assert NEW in _refused("cn_edit_save_failed", cid)
    assert conn.pimas["BILLNO"] == NEW and db.get_credit_note(cid)["vendor_cn_no"] == OLD
    assert len(db_v2.list_amendments("r-1")) == 1  # retries share one audit row

    monkeypatch.setattr(db, "correct_credit_note_vendor_doc", real)
    written = len(conn.writes)
    _edit(cid)
    assert db.get_credit_note(cid)["vendor_cn_no"] == NEW
    assert len(conn.writes) == written and len(env.rekeyed) == 1


def test_imported_cn_without_kccn_keeps_its_id_in_step(env):
    conn = env.wire(BILLNO="SR6910005", ACCTNO="7KMK", REMARKS="##0105534058501")
    cid = _cn(cn_billno="SR6910005", vendor_cn_no="SR6910005", vendor_acctno="7KMK")
    _edit(cid, "SR6910006")
    saved = db.get_credit_note(cid)
    assert (saved["cn_billno"], saved["vendor_cn_no"]) == ("SR6910006", "SR6910006")
    assert conn.pimas["REMARKS"] == "##0105534058501"


def test_dry_run_saves_nothing(env):
    conn, cid = env.wire(), _cn()
    env.cfg.write_enabled = False
    assert _edit(cid)["dry_run"] is True
    assert conn.calls == [] and db.get_credit_note(cid)["vendor_cn_no"] == OLD


def test_first_fill_on_a_filled_cn_does_not_touch_parts9(env):
    """A page left open used to rename PARTS9 first and only then be refused."""
    conn, cid = env.wire(), _cn()
    with pytest.raises(HqReceiveError) as e:
        service.fill_vendor_credit_note(cid, vendor_cn_no=NEW, vendor_cn_date=None, actor="t")
    assert e.value.code == "cn_already_completed"
    assert conn.calls == [] and conn.pimas["BILLNO"] == OLD


def test_purchase_evidence_key_uses_the_register_date():
    """vw_vat_register dates HQ purchases by vendor_bill_date, not the receive date."""
    receipt = {"vendor_bill_date": "2026-11-25", "receive_date": "2026-12-01"}
    assert vat_evidence._receipt_bill_date(receipt) == "2026-11-25"
    assert vat_evidence._receipt_bill_date({"receive_date": "2026-12-01"}) == "2026-12-01"


def test_supabase_miss_raises_instead_of_pretending(monkeypatch):
    class _Query:
        def __getattr__(self, _name):
            return lambda *_a, **_k: self

        def execute(self):
            return SimpleNamespace(data=[])

    monkeypatch.setattr(db, "_use_memory", lambda: False)
    monkeypatch.setattr(db, "get_credit_note", lambda _c: {"credit_note_id": "x"})
    monkeypatch.setattr(db, "get_hq_receive_supabase_client", lambda: _Query())
    monkeypatch.setattr(db, "_table", lambda client, _name: client)
    with pytest.raises(HqReceiveError):
        db.correct_credit_note_vendor_doc("x", {"vendor_cn_no": NEW}, actor="t")


def test_route_is_open_to_any_signed_in_user(monkeypatch):
    from app.routers import hq_receive as router

    seen = {}
    monkeypatch.setattr(router, "_require_api", lambda _r: ({"display_name": "พนักงาน"}, None))
    monkeypatch.setattr(router, "_actor", lambda i: i["display_name"])
    monkeypatch.setattr(
        router, "change_vendor_credit_note", lambda cid, **kw: seen.update(id=cid, **kw) or {"ok": 1}
    )
    body = router.EditVendorCnBody(vendor_cn_no=NEW)
    assert router.api_change_vendor_credit_note(None, "cn-1", body) == {"ok": 1}
    assert seen["actor"] == "พนักงาน" and seen["vendor_cn_date"] is None


def test_page_offers_the_edit_on_filled_credit_notes_only(env):
    html = page()
    assert "แก้เลขที่ใบลดหนี้" in html and "/vendor-doc/edit" in html
    assert db.credit_note_can_edit_vendor_doc({"status": "completed", "vendor_cn_no": OLD})
    assert not db.credit_note_can_edit_vendor_doc({"status": "awaiting_vendor_doc"})
    assert not db.credit_note_can_edit_vendor_doc({"status": "canceled", "vendor_cn_no": OLD})
