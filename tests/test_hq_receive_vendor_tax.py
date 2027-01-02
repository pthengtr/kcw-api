"""Vendor TAX ID survives every HQ-receive write to PIMAS."""

from __future__ import annotations

import re
from contextlib import nullcontext
from datetime import datetime
from types import SimpleNamespace

import pytest

from src.hq_receive import db_v2, legacy_adopt, vendor_tax as vt
from src.hq_receive.invoice_ai import _normalize_structured
from src.hq_receive.legacy_text import (
    classify_remarks_stamp,
    format_pimas_remarks,
    normalize_tax_id,
    parse_internal_docno_from_remarks,
    parse_tax_id_from_remarks,
)
from src.hq_receive.writers import claim_pimas, credit_note_pimas, receive_amend, receive_pimas
from tests import test_hq_receive_amend as am
from tests import test_hq_receive_backdated_vendor as bd
from tests import test_hq_receive_cn_remarks as cnr
from tests import test_hq_receive_gr_jm0 as jm
from tests import test_hq_receive_legacy_dup_billno as dup
from tests.test_hq_receive_amend import memory  # noqa: F401
from tests.test_hq_receive_unlock import memory as adopt_memory  # noqa: F401

SMY, KTC, CNH, CMT = "0105528034221", "0123564001149", "0105565088525", "0205498000047"


def _ap(acct, name, tid, addr="202 หมู่ 4 ชลบุรี"):
    return {"ACCTNO": acct, "ACCTNAME": name, "ADDR1": addr, "ADDR2": "", "MOBILE": tid}


REG = {
    "7SMY": _ap("7SMY", "บริษัท ส.มิตรอะไหล่ยาง (1985) จำกัด (สำนักงานใหญ่)", SMY),
    "7KTC": _ap("7KTC", "ห้างหุ้นส่วนจำกัด รุ่งเรืองทรัพย์ทวี กลการ (สนญ.)", KTC),
    "7CNH": _ap("7CNH", "บริษัท เอ็นพี เครื่องจักรกลการเกษตร จำกัด (สำนักงานใหญ่)", CNH),
    "7CMT": _ap("7CMT", "บริษัท ชลบุรีเมืองทอง จำกัด (สำนักงานใหญ่)", CMT),
    "7CMT1": _ap("7CMT1", "บริษัท ชลบุรีเมืองทอง จำกัด (สาขาที่ 00003)", CMT),
    "CMT": _ap("CMT", "ชลบุรีเมืองทอง", ""),
    "V2": _ap("V2", "บริษัท วีทู จำกัด (สำนักงานใหญ่)", CNH),
}


def _party(acct):
    r = REG[acct]
    return {"legal_name": r["ACCTNAME"], "tax_payer_id": r["MOBILE"], "address": r["ADDR1"]}


@pytest.fixture(autouse=True)
def registry(monkeypatch):
    monkeypatch.setattr(vt, "party_tax_rows", lambda a=None: {a: _party(a)} if a in REG else {})


class _Conn(cnr._FakeConn):
    def __init__(self, bills=(), **kw):
        super().__init__(**kw)
        self.bills = list(bills)
        self.inserted: list[dict] = []

    def execute(self, stmt, params=None):
        p = dict(params or {})
        if "tax_src" in p:
            return cnr._Result(
                [b for b in self.bills if (b["BILLNO"], b["ACCTNO"]) == (p["tax_src"], p["tax_acct"])]
            )
        if "tax_acct" in p:
            row = REG.get(p["tax_acct"])
            return cnr._Result([row] if row else [])
        if "INSERT INTO dbo.PIMAS" in str(stmt):
            cols, vals = re.search(r"\((.*?)\) VALUES \((.*)\)", str(stmt), re.S).groups()
            assert len(cols.split(",")) == len(vals.split(","))
            self.inserted.append(p)
            return cnr._Result(rowcount=1)
        return super().execute(stmt, params)


def _report_tax_id(remarks):  # curated_kcw.fn_vat_tax_id
    digits = re.sub(r"[^0-9]", "", remarks.split("#")[-1])
    return digits if len(digits) == 13 else None


@pytest.mark.parametrize("doc", ["KBN691200001", "BN691200001", "7KCCN6912-001", "KCDN6912-001"])
def test_remarks_fits_and_both_readers_work(doc):
    out = format_pimas_remarks(doc, "2026-12-01", tax_id=SMY)
    assert out == f"{doc}##{SMY}" and len(out) <= 30
    assert parse_internal_docno_from_remarks(out) == doc
    assert _report_tax_id(out) == parse_tax_id_from_remarks(out) == SMY


def test_existing_tax_id_wins_and_odd_remarks_stay():
    assert format_pimas_remarks("KBN700100001", tax_id=SMY, current=f"18/11/69##{CMT}") == f"KBN700100001##{CMT}"
    odd = "##0205559009731|CX183.76"
    assert format_pimas_remarks("KBN700100001", current=odd) == odd
    assert classify_remarks_stamp(kcw_billno="KBN700100001", current_remarks=odd) == "conflict"
    assert normalize_tax_id("0-1055-28034-22-1") == SMY
    assert normalize_tax_id("105528034221") == normalize_tax_id("0" * 13) == ""


@pytest.mark.parametrize(
    "name,code",
    [("ก (สำนักงานใหญ่)", "00000"), ("ก(สนญ.)", "00000"), ("X (Head Office)", "00000"), ("X(HO)", "00000"),
     ("ก (สาขาที่ 00000)", "00000"), ("ก (สาขาที่ 2)", "00002"), ("ก (สาขา 00032)ระยอง", "00032"),
     ("ก สาขาระยอง", ""), ("ร้าน ชัยมอเตอร์", ""), ("", "")],
)
def test_branch(name, code):
    assert vt.parse_branch(name) == code


def test_resolve_head_office_and_branch():
    hq = vt.load_tax_identity(_Conn(), "7CMT")
    br = vt.load_tax_identity(_Conn(), "7CMT1")
    assert hq["status"] == "ok" and hq["tax_id"] == br["tax_id"] == CMT
    assert (hq["branch_code"], hq["branch_label"]) == ("00000", "สำนักงานใหญ่")
    assert (br["branch_code"], br["branch_label"]) == ("00003", "สาขาที่ 00003")
    assert hq["legal_name"] == br["legal_name"] == "บริษัท ชลบุรีเมืองทอง จำกัด"


def test_vat_pair_code_is_not_borrowed():
    out = vt.load_tax_identity(_Conn(), "CMT")
    assert out["tax_id"] == "" and "tax_id_missing" in out["issues"]


def test_conflicts_are_not_guessed():
    a, p = REG["7SMY"], _party("7SMY")
    out = vt.resolve_tax_identity("7SMY", a, {**p, "tax_payer_id": KTC})
    assert out["tax_id"] == "" and "registry_tax_id_conflict" in out["issues"]
    out = vt.resolve_tax_identity("7SMY", a, p, invoice={"vendor_tax_id": KTC})
    assert out["tax_id"] == "" and "invoice_tax_id_conflict" in out["issues"]
    out = vt.resolve_tax_identity("7SMY", a, p, invoice={"vendor_tax_id": SMY, "vendor_branch": "สาขาที่ 00001"})
    assert out["tax_id"] == SMY and out["issues"] == ["invoice_branch_conflict"]
    out = vt.resolve_tax_identity("7SMY", a, None, party_unavailable=True)
    assert out["tax_id"] == "" and vt.tax_warnings(out)
    out = vt.resolve_tax_identity("7SMY", {**a, "MOBILE": ""}, _party("7KTC"))
    assert out["tax_id"] == "" and "registry_name_conflict" in out["issues"]


def test_ocr_keeps_leading_zero():
    assert _normalize_structured({"vendor_tax_id": SMY})["vendor_tax_id"] == SMY


def _receive(monkeypatch, acct, bill):
    class C(bd._Conn):
        def execute(self, stmt, params=None):
            if "tax_acct" in (params or {}):
                return bd._Res(REG.get(params["tax_acct"]))
            if "INSERT INTO dbo.PIMAS" in str(stmt):
                self.head = params
            return super().execute(stmt, params)

    conn = C(acct, None)
    monkeypatch.setattr(receive_pimas, "get_hq_receive_settings", lambda: SimpleNamespace(write_enabled=True))
    monkeypatch.setattr(receive_pimas, "writer_engine_for_branch",
                        lambda b: SimpleNamespace(begin=lambda: nullcontext(conn)))
    monkeypatch.setattr(receive_pimas, "_next_bn", lambda c, w: "KBN691201320")
    out = receive_pimas.post_vendor_receive(
        {"vendor_acctno": acct, "vendor_name": "x", "vendor_billno": bill, "vat_mode": "exclusive",
         "doc_type": "tax_invoice", "vendor_bill_date": "2026-11-09", "receive_date": "2026-11-09",
         "lines": [{"bcode": "A1", "qty": 1, "bill_qty": 1, "received_qty": 1, "cost": 100.0,
                    "amount": 100.0, "status": "ok"}]},
        operator="tester",
    )
    return conn.head, out


@pytest.mark.parametrize("acct,bill,tid", [
    ("7SMY", "OV69080275", SMY), ("7KTC", "CA2026110003", KTC),
    ("7CNH", "T-20261100040", CNH), ("7CMT", "69003258", CMT),
])
def test_new_bill_snapshots_registry(monkeypatch, acct, bill, tid):
    head, out = _receive(monkeypatch, acct, bill)
    assert head["remarks"] == f"KBN691201320##{tid}"
    assert head["acctname"] == REG[acct]["ACCTNAME"] and head["addr1"] == REG[acct]["ADDR1"]
    assert out["tax_identity"]["tax_id"] == tid


def test_same_billno_other_creditor_and_missing_registry(monkeypatch):
    assert _receive(monkeypatch, "7SMY", "0130")[0]["remarks"].endswith(SMY)
    assert _receive(monkeypatch, "7KTC", "0130")[0]["remarks"].endswith(KTC)
    head, out = _receive(monkeypatch, "7NONE", "0130")
    assert "#" not in head["remarks"] and "addr1" not in head
    assert any("7NONE" in w for w in out["warnings"])


def test_adopt_keeps_tax_id_of_that_creditor(adopt_memory, monkeypatch):  # noqa: F811
    other = dup._header(ID="2", ACCTNO="7CMT", REMARKS=f"18/11/69##{CMT}")
    parts = dup._Parts9([other, dup.KTC_0130], dup.LINES)
    monkeypatch.setattr(legacy_adopt, "writer_engine_for_branch", lambda b: dup._engine(parts))
    monkeypatch.setattr(db_v2, "max_kcw_bn_seq", lambda prefix: 926)
    monkeypatch.setattr(legacy_adopt.vendor_tax, "load_tax_identity", lambda c, a, **k: {"tax_id": SMY})
    out = legacy_adopt.adopt_legacy_pimas("0130", actor="admin", vendor_acctno="7KTC")
    assert parts.updates[0]["acct"] == "7KTC"
    assert parts.updates[0]["remarks"] == f"{out['kcw_billno']}##{KTC}"
    assert "tax_id_conflict" in out["tax_identity"]["issues"] and out["warnings"]


def _amend(memory, monkeypatch, remarks, **change):  # noqa: F811
    am._enabled(monkeypatch)
    old = am._confirmed(memory)
    conn = am._conn_for(old, REMARKS=remarks, ACCTNAME="Old (สำนักงานใหญ่)", ADDR1="old addr")
    am._wire_writer(monkeypatch, conn)
    monkeypatch.setattr(vt, "load_tax_identity",
                        lambda c, a, **k: vt.resolve_tax_identity(a, REG["V2"], _party("V2")))
    out = receive_amend.amend_vendor_receive(old, {**am._amended(old, lambda ls: ls[:1]), **change}, operator="t")
    ((sql, p),) = conn.sql("UPDATE dbo.PIMAS SET JOURMODE")
    return sql, p, out


def test_amend_keeps_snapshot(memory, monkeypatch):  # noqa: F811
    sql, p, _ = _amend(memory, monkeypatch, f"{am.BILLNO}##{SMY}")
    assert p["remarks"] == f"{am.BILLNO}##{SMY}" and "ADDR1" not in sql and "ACCTNAME" not in sql


def test_amend_does_not_backfill(memory, monkeypatch):  # noqa: F811
    _, p, out = _amend(memory, monkeypatch, f"{am.BILLNO} 01/12/69")
    assert "#" not in p["remarks"] and any("TAX ID" in w for w in out["warnings"])


def test_amend_creditor_change_audits_old_snapshot(memory, monkeypatch):  # noqa: F811
    _, p, out = _amend(memory, monkeypatch, f"{am.BILLNO}##{SMY}", vendor_acctno="V2", vendor_name="V2")
    assert p["remarks"] == f"{am.BILLNO}##{CNH}" and p["addr1"] == REG["V2"]["ADDR1"]
    assert out["tax_snapshot_before"]["tax_id"] == SMY


def _plan(acct):
    return {"vendor_acctno": acct, "vendor_name": "V", "is_vat": True, "beforetax": -100.0, "tax": -7.0,
            "aftertax": -107.0, "source_pimas_billno": "0130",
            "lines": [{"bcode": "A1", "qty": 1, "cost": 100.0, "amount": 100.0, "descr": "x"}]}


def test_cn_and_claim_inherit_own_source(monkeypatch):
    for mod in (credit_note_pimas, claim_pimas):
        monkeypatch.setattr(mod, "_fetch_icmas_row", lambda *a, **k: {"UI1": "ชิ้น", "QTYOH2": 10})
    monkeypatch.setattr(claim_pimas, "_locked_qtyoh2", lambda *a, **k: 10.0)
    monkeypatch.setattr(credit_note_pimas, "next_cn_billno", lambda *a, **k: "7KCCN6912-009")
    bills = [{"BILLNO": "0130", "ACCTNO": "7SMY", "ACCTNAME": "S", "REMARKS": f"##{SMY}"},
             {"BILLNO": "0130", "ACCTNO": "7KTC", "ACCTNAME": "K (สาขาที่ 00001)", "ADDR1": "old",
              "REMARKS": f"##{CMT}"}]
    conn = _Conn(bills)
    kw = {"operator": "t", "billdate": datetime(2026, 12, 12), "billtime": "10:00"}
    credit_note_pimas.insert_credit_note(conn, _plan("7KTC"), **kw)
    claim_pimas.insert_zero_money_stock_bill(conn, _plan("7KTC"), allocate_billno=lambda *a, **k: "7KCWN6912-001", **kw)
    assert [h["remarks"] for h in conn.inserted] == [f"7KCCN6912-009##{CMT}", f"7KCWN6912-001##{CMT}"]
    assert conn.inserted[0]["addr1"] == "old"


def test_vendor_cn_number_keeps_tax_id():
    conn = _Conn(pimas={"BILLNO": "7KCCN6912-001", "ACCTNO": "7SMY", "REMARKS": f"7KCCN6912-001##{SMY}",
                        "BILLDATE": datetime(2026, 12, 12), "CANCELED": "N"})
    credit_note_pimas.stamp_vendor_cn_doc(conn, cn_billno="7KCCN6912-001", vendor_cn_no="CN-1",
                                          vendor_cn_date="2026-12-15", vendor_acctno="7SMY")
    assert conn.pimas["REMARKS"] == f"7KCCN6912-001##{SMY}"


def test_jm0_carries_tax_id_and_keeps_duplicate_guard(monkeypatch):
    monkeypatch.setattr(vt, "load_tax_identity",
                        lambda c, a, **k: vt.resolve_tax_identity(a, REG["7SMY"], _party("7SMY")))
    log, post = jm._post_with_fake_parts9(monkeypatch, [])
    post()
    head = next(p for s, p in log if "INSERT INTO dbo.PIMAS" in s)
    assert head["remarks"] == f"JM0 GR +1##{SMY}"
    _, again = jm._post_with_fake_parts9(monkeypatch, [], [jm._jm0_row("OTHER", "GR9", head["remarks"], "A1", 1.0)])
    with pytest.raises(Exception) as e:
        again()
    assert e.value.code == "tax_inv_concurrent"


def test_survey_and_backfill_scripts():
    from scripts import stamp_kbn_into_pimas_remarks as stamp
    from scripts import survey_pimas_tax_id as survey

    bill = {"ACCTNO": "7CMT", "BILLNO": "69003258", "ACCTNAME": REG["7CMT"]["ACCTNAME"],
            "REMARKS": "KBN700100001 17/11/69"}
    ident = vt.resolve_tax_identity("7CMT", REG["7CMT"], _party("7CMT"))
    assert survey.classify(bill, ident, {CMT})["proposed_remarks"] == f"KBN700100001##{CMT}"
    assert survey.classify(bill, ident, {SMY})["case"] == "review"
    row = stamp.classify_overlay_vs_pimas(
        {"kcw_billno": "KBN700100001", "pimas_billno": "69003258"},
        {"BILLTYPE": "1", "REMARKS": f"18/11/69##{CMT}"})
    assert row["target_remarks"] == f"KBN700100001##{CMT}"
