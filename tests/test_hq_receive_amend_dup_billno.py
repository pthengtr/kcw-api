"""Amend and vendor-doc edits must keep creditors apart when PARTS9 BILLNO repeats."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
from types import SimpleNamespace

import pytest

from src.hq_receive import db, db_v2, service
from src.hq_receive.guards import HqReceiveError
from src.hq_receive.writers import receive_amend
from src.hq_receive.writers.receive_amend import (
    _lock_amend_pimas_header,
    amend_vendor_receive,
    rename_vendor_receive,
)
from tests.test_hq_receive_amend import _enabled, memory  # noqa: F401


def _head(**over):
    row = {
        "BILLNO": "0133",
        "BILLDATE": datetime(2026, 11, 20),
        "ACCTNO": "7KTC",
        "NOTENO": "7KTC 11/69",
        "BEFORETAX": 31000.0,
        "TAX": 2170.0,
        "AFTERTAX": 33170.0,
        "JOURMODE": "1",
        "PAID": "Y",
        "VOUCNO2": "P6912-027",
        "CASHAMT": 0.0,
        "CHKAMT": 0.0,
        "CANCELED": "N",
        "POSTED1": "N",
        "POSTED2": "N",
        "DONE": "N",
        "REMARKS": "KBN691201324 20/11/69",
        "LINES": 1,
        "DISCOUNT": 0.0,
    }
    row.update(over)
    return row


BM_0133 = _head(
    BILLDATE=datetime(2021, 2, 5),
    ACCTNO="BM",
    NOTENO="",
    BEFORETAX=9430.0,
    TAX=0.0,
    AFTERTAX=9430.0,
    JOURMODE="2",
    VOUCNO2="KCPN6403-049",
    REMARKS="",
    LINES=4,
)
KTC_0133 = _head()
BM_0130 = _head(
    BILLNO="0130",
    BILLDATE=datetime(2016, 1, 8),
    ACCTNO="BM",
    NOTENO="",
    BEFORETAX=3700.0,
    TAX=0.0,
    AFTERTAX=3700.0,
    JOURMODE="2",
    VOUCNO2="KCPN15-000175",
    REMARKS="",
    LINES=3,
)
KTC_0130 = _head(
    BILLNO="0130",
    BILLDATE=datetime(2026, 11, 19),
    AFTERTAX=8881.0,
    BEFORETAX=8300.0,
    TAX=581.0,
    REMARKS="KBN691201323 19/11/69",
    LINES=2,
)


class _Res:
    def __init__(self, rows=None, rowcount=1):
        self._rows = list(rows or [])
        self.rowcount = rowcount

    def mappings(self):
        return self

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return list(self._rows)


class DupConn:
    """Two creditors, same BILLNO. BM is stored first, matching UPDLOCK TOP 1 order."""

    def __init__(self, headers, pidet, iclow=None):
        self.headers = [dict(h) for h in headers]
        self.pidet = [dict(r) for r in pidet]
        self.iclow = {int(k): dict(v) for k, v in (iclow or {}).items()}
        self.log: list[tuple[str, dict]] = []
        self.writes: list[tuple[str, dict]] = []

    def header(self, acct, billno):
        for row in self.headers:
            if row["ACCTNO"] == acct and row["BILLNO"] == billno:
                return row
        raise AssertionError((acct, billno))

    def _match_head(self, sql, params):
        rows = list(self.headers)
        if params.get("bn"):
            rows = [r for r in rows if r["BILLNO"] == params["bn"]]
        if params.get("a"):
            rows = [r for r in rows if r["ACCTNO"] == params["a"]]
        if params.get("pfx"):
            pfx = str(params["pfx"]).rstrip("%")
            rows = [r for r in rows if str(r.get("REMARKS") or "").startswith(pfx)]
        if "CANCELED" in sql and "<> 'Y'" in sql:
            rows = [r for r in rows if str(r.get("CANCELED") or "N").upper() != "Y"]
        return rows

    def _match_pidet(self, params):
        rows = list(self.pidet)
        bn = params.get("bn") or params.get("billno") or params.get("old_bn")
        if bn:
            rows = [r for r in rows if r["BILLNO"] == bn]
        accts = {str(v).strip() for k, v in params.items() if str(k).startswith("pa")}
        if accts:
            rows = [
                r for r in rows
                if str(r.get("ACCTNO") or "").strip() in accts or not str(r.get("ACCTNO") or "").strip()
            ]
        if params.get("bd"):
            rows = [r for r in rows if str(r.get("BILLDATE") or "")[:10] == str(params["bd"])[:10]]
        if params.get("line") is not None and "LINE" in str(params):
            pass
        return rows

    def execute(self, stmt, params=None):
        sql = " ".join(str(stmt).split())
        params = dict(params or {})
        self.log.append((sql, params))
        if sql.startswith(("UPDATE", "INSERT")):
            self.writes.append((sql, params))
        if "FROM dbo.PIMAS" in sql and "UPDATE" not in sql:
            if params.get("b") and "AS BILLNO" in sql and "AS PAID" not in sql:
                hit = [
                    r for r in self.headers
                    if r["BILLNO"] == params["b"] and str(r.get("CANCELED") or "N").upper() != "Y"
                ]
                return _Res(hit[:1])
            return _Res(self._match_head(sql, params))
        if "FROM dbo.PIDET" in sql and "UPDATE" not in sql:
            return _Res(self._match_pidet(params))
        if sql.startswith("UPDATE dbo.PIDET") and "SET BILLNO" in sql:
            n = 0
            for row in self._match_pidet(params):
                row["BILLNO"] = params["new_bn"]
                n += 1
            return _Res([], rowcount=n)
        if sql.startswith("UPDATE dbo.PIDET"):
            bn = params.get("billno")
            line = int(params.get("line") or 0)
            hit = [
                r for r in self.pidet
                if r["BILLNO"] == bn and int(r["LINE"]) == line
                and (
                    not any(str(k).startswith("pa") for k in params)
                    or r["ACCTNO"] in {str(v) for k, v in params.items() if str(k).startswith("pa")}
                    or not r.get("ACCTNO")
                )
            ]
            if params.get("bd"):
                hit = [r for r in hit if str(r.get("BILLDATE") or "")[:10] == str(params["bd"])[:10]]
            for row in hit:
                if "CANCELED = 'Y'" in sql:
                    row["CANCELED"] = "Y"
                else:
                    row.update(
                        BCODE=params.get("bcode", row["BCODE"]),
                        QTY=params.get("qty", row["QTY"]),
                        DETAIL=params.get("detail", row.get("DETAIL")),
                        ACCTNO=params.get("acctno", row.get("ACCTNO")),
                        CANCELED="N",
                    )
            return _Res([], rowcount=len(hit))
        if sql.startswith("UPDATE dbo.PIMAS") and "SET BILLNO" in sql:
            hit = [
                r for r in self.headers
                if r["BILLNO"] == params.get("old_bn")
                and (not params.get("a") or r["ACCTNO"] == params["a"])
            ]
            if params.get("bd"):
                hit = [r for r in hit if str(r["BILLDATE"])[:10] == str(params["bd"])[:10]]
            for row in hit:
                row["BILLNO"] = params["new_bn"]
            return _Res([], rowcount=len(hit))
        if sql.startswith("UPDATE dbo.PIMAS") and "SET PO" in sql:
            return _Res([], rowcount=0)
        if sql.startswith("UPDATE dbo.PIMAS"):
            hit = [
                r for r in self.headers
                if r["BILLNO"] == params.get("bn")
                and (not params.get("a") or r["ACCTNO"] == params["a"])
            ]
            if params.get("bd"):
                hit = [r for r in hit if str(r["BILLDATE"])[:10] == str(params["bd"])[:10]]
            for row in hit:
                if "LINES" in params:
                    row["LINES"] = params["LINES"] if "LINES" in params else params.get("lines")
                if "lines" in params:
                    row["LINES"] = params["lines"]
                if "discount" in params:
                    row["DISCOUNT"] = params["discount"]
                if "remarks" in params:
                    row["REMARKS"] = params["remarks"]
                if "aftertax" in params:
                    row["AFTERTAX"] = params["aftertax"]
            return _Res([], rowcount=len(hit))
        if "FROM dbo.ICMAS" in sql:
            return _Res([{"QTYOH2": 20.0, "COSTLAST": 1.0, "ISVAT": "Y", "VENDOR": "7KTC"}])
        if sql.startswith("UPDATE dbo.ICMAS"):
            return _Res([], rowcount=1)
        if "latest_billno" in sql or "jm0_billno" in sql:
            return _Res([])
        if "dbo.ICLOW" in sql:
            if sql.startswith("SELECT"):
                row = self.iclow.get(int(params.get("iclow_id") or 0))
                return _Res([dict(row)] if row else [])
            if "SET RCVDNO" in sql:
                n = 0
                for row in self.iclow.values():
                    if row.get("RCVDNO") != params.get("old_rcvd"):
                        continue
                    if "ID) IN" in sql and str(row["ID"]) not in sql:
                        continue
                    row["RCVDNO"] = params["new_rcvd"]
                    n += 1
                return _Res([], rowcount=n)
            return _Res([], rowcount=1)
        if "FROM dbo.APMAS" in sql:
            return _Res([{"ACCTNO": params.get("a"), "ACCTNAME": "Vendor"}])
        raise AssertionError(sql)


def _lines_0133():
    return [
        {"BILLNO": "0133", "ACCTNO": "BM", "BILLDATE": "2021-02-05", "LINE": 10,
         "BCODE": "30050795", "QTY": 1.0, "CANCELED": "N", "DETAIL": "bm"},
        {"BILLNO": "0133", "ACCTNO": "BM", "BILLDATE": "2021-02-05", "LINE": 20,
         "BCODE": "12051966", "QTY": 1.0, "CANCELED": "N", "DETAIL": "bm"},
        {"BILLNO": "0133", "ACCTNO": "BM", "BILLDATE": "2021-02-05", "LINE": 30,
         "BCODE": "15013482", "QTY": 2.0, "CANCELED": "N", "DETAIL": "bm"},
        {"BILLNO": "0133", "ACCTNO": "BM", "BILLDATE": "2021-02-05", "LINE": 40,
         "BCODE": "12051152", "QTY": 1.0, "CANCELED": "N", "DETAIL": "bm"},
        {"BILLNO": "0133", "ACCTNO": "7KTC", "BILLDATE": "2026-11-20", "LINE": 10,
         "BCODE": "12053309", "QTY": 11.0, "CANCELED": "N", "DETAIL": "ktc"},
    ]


def _lines_0130():
    return [
        {"BILLNO": "0130", "ACCTNO": "BM", "BILLDATE": "2016-01-08", "LINE": 10,
         "BCODE": "12050504", "QTY": 2.0, "CANCELED": "N"},
        {"BILLNO": "0130", "ACCTNO": "BM", "BILLDATE": "2016-01-08", "LINE": 20,
         "BCODE": "12050126", "QTY": 200.0, "CANCELED": "N"},
        {"BILLNO": "0130", "ACCTNO": "BM", "BILLDATE": "2016-01-08", "LINE": 30,
         "BCODE": "12050505", "QTY": 1.0, "CANCELED": "N"},
        {"BILLNO": "0130", "ACCTNO": "7KTC", "BILLDATE": "2026-11-19", "LINE": 10,
         "BCODE": "12053432", "QTY": 2.0, "CANCELED": "N"},
        {"BILLNO": "0130", "ACCTNO": "7KTC", "BILLDATE": "2026-11-19", "LINE": 20,
         "BCODE": "30050802", "QTY": 2.0, "CANCELED": "N"},
    ]


def _wire(monkeypatch, conn):
    @contextmanager
    def begin():
        yield conn

    monkeypatch.setattr(receive_amend, "writer_engine_for_branch", lambda b: SimpleNamespace(begin=begin))
    monkeypatch.setattr(
        receive_amend, "_fetch_icmas_row",
        lambda c, b: {"PCODE": "P", "MCODE": "M", "UI1": "ชิ้น"},
    )


def _receipt(acct, billno, kcw, day, net, lines, **over):
    body = {
        "vendor_acctno": acct,
        "vendor_name": acct,
        "vendor_billno": billno,
        "vendor_bill_date": day,
        "receive_date": day,
        "pimas_billno": billno,
        "kcw_billno": kcw,
        "vat_mode": "inclusive",
        "doc_type": "tax_invoice",
        "pay_method": "credit",
        "bill_net": net,
        "net": net,
        "lines": lines,
    }
    body.update(over)
    return body


def _ktc_0133_lines():
    return [{
        "line_no": 10, "bcode": "12053309", "descr": "ktc", "ui": "ชิ้น",
        "bill_qty": 11, "received_qty": 11, "qty": 11, "cost": 3015.4545,
        "amount": 33170.0, "bill_price": 3015.4545,
    }]


def test_lock_picks_7ktc_when_bm_shares_billno():
    conn = DupConn([BM_0133, KTC_0133], _lines_0133())
    head = _lock_amend_pimas_header(
        conn,
        overlay_billno="0133",
        vendor_billno="0133",
        kcw_billno="KBN691201324",
        acctno="7KTC",
        billdate="2026-11-20",
    )
    assert head["ACCTNO"] == "7KTC"
    assert float(head["AFTERTAX"]) == pytest.approx(33170.0)
    assert head["VOUCNO2"] == "P6912-027"
    lock_sql = [sql for sql, _ in conn.log if "FROM dbo.PIMAS" in sql]
    assert lock_sql and all("ACCTNO" in sql for sql in lock_sql)


def test_lock_still_finds_bm_and_refuses_a_mismatched_creditor():
    conn = DupConn([BM_0133, KTC_0133], _lines_0133())
    head = _lock_amend_pimas_header(
        conn, overlay_billno="0133", vendor_billno="0133",
        kcw_billno="KBN691200927", acctno="BM", billdate="2021-02-05",
    )
    assert head["ACCTNO"] == "BM" and float(head["AFTERTAX"]) == pytest.approx(9430.0)
    with pytest.raises(HqReceiveError) as ei:
        receive_amend.assert_pimas_vendor_doc_editable(head, acctno="7KTC")
    assert ei.value.code == "pimas_out_of_sync"


def test_rename_7ktc_0133_leaves_bm_0133_paid_stamp(memory, monkeypatch):
    _enabled(monkeypatch)
    conn = DupConn(
        [BM_0133, KTC_0133],
        _lines_0133(),
        iclow={244422: {"ID": 244422, "BCODE": "12053309", "VENDOR": "7KTC",
                        "RCVDNO": "0133", "RECEIVED": "Y", "CANCELED": "N", "QTY": 11.0}},
    )
    _wire(monkeypatch, conn)
    receipt = _receipt(
        "7KTC", "0133", "KBN691201324", "2026-11-20", 33170.0,
        [{**_ktc_0133_lines()[0], "iclow_id": 244422}],
    )
    out = rename_vendor_receive(receipt, "0133A", vendor_bill_date="2026-11-21")
    assert out["status"] == "renamed"
    assert conn.header("7KTC", "0133A")["VOUCNO2"] == "P6912-027"
    assert conn.header("7KTC", "0133A")["PAID"] == "Y"
    assert conn.header("7KTC", "0133A")["NOTENO"] == "7KTC 11/69"
    bm = conn.header("BM", "0133")
    assert bm["BILLNO"] == "0133" and bm["VOUCNO2"] == "KCPN6403-049"
    assert bm["AFTERTAX"] == pytest.approx(9430.0) and bm["REMARKS"] == ""
    assert [r["BILLNO"] for r in conn.pidet if r["ACCTNO"] == "BM"] == ["0133"] * 4
    assert [r["BILLNO"] for r in conn.pidet if r["ACCTNO"] == "7KTC"] == ["0133A"]
    assert conn.iclow[244422]["RCVDNO"] == "0133A"


def test_paid_amend_7ktc_0130_does_not_touch_bm(memory, monkeypatch):
    _enabled(monkeypatch)
    conn = DupConn([BM_0130, KTC_0130], _lines_0130())
    _wire(monkeypatch, conn)
    lines = [
        {"line_no": 10, "bcode": "12053432", "descr": "แยกของแถม", "ui": "ชิ้น",
         "bill_qty": 2, "received_qty": 2, "qty": 2, "entry_mode": "total",
         "line_total": 7490.0, "entry_total_inc_vat": 7490.0},
        {"line_no": 20, "bcode": "30050802", "descr": "ktc", "ui": "ชิ้น",
         "bill_qty": 2, "received_qty": 2, "qty": 2, "entry_mode": "total",
         "line_total": 1391.0, "entry_total_inc_vat": 1391.0},
    ]
    old = _receipt("7KTC", "0130", "KBN691201323", "2026-11-19", 8881.0, lines)
    new = {**old, "lines": [dict(lines[0], descr="แยกของแถมแล้ว"), dict(lines[1])]}
    out = amend_vendor_receive(old, new, operator="t", allow_paid=True)
    assert out["status"] == "amended"
    assert out["paid_bill"]["voucno"] == "P6912-027"
    bm = conn.header("BM", "0130")
    assert bm["AFTERTAX"] == pytest.approx(3700.0)
    assert bm["VOUCNO2"] == "KCPN15-000175" and bm["LINES"] == 3
    ktc = conn.header("7KTC", "0130")
    assert ktc["AFTERTAX"] == pytest.approx(8881.0)
    assert ktc["VOUCNO2"] == "P6912-027" and ktc["PAID"] == "Y"
    assert ktc["NOTENO"] == "7KTC 11/69"
    bm_lines = [r for r in conn.pidet if r["ACCTNO"] == "BM"]
    assert [r["BCODE"] for r in bm_lines] == ["12050504", "12050126", "12050505"]
    assert [r["QTY"] for r in bm_lines] == [2.0, 200.0, 1.0]
    assert all(float(h["AFTERTAX"]) in {3700.0, 8881.0} for h in conn.headers)
    # Every PARTS9 write named this creditor.
    for sql, params in conn.writes:
        if "dbo.PIMAS" in sql or "dbo.PIDET" in sql:
            assert params.get("a") or any(str(k).startswith("pa") for k in params)


def test_amend_refuses_when_parts9_creditor_really_differs(memory, monkeypatch):
    _enabled(monkeypatch)
    wrong = dict(KTC_0133, ACCTNO="OTHER")
    conn = DupConn([BM_0133, wrong], _lines_0133())
    _wire(monkeypatch, conn)
    old = _receipt("7KTC", "0133", "KBN691201324", "2026-11-20", 33170.0, _ktc_0133_lines())
    with pytest.raises(HqReceiveError) as ei:
        amend_vendor_receive(old, old, operator="t", allow_paid=True)
    assert ei.value.code == "pimas_missing"
    assert conn.writes == []
    assert conn.header("BM", "0133")["AFTERTAX"] == pytest.approx(9430.0)


def test_history_keeps_each_creditors_own_lines(memory):
    specs = [
        ("7KTC", "0133", "KBN691201324", 33170.0, "2026-11-20", [("12053309", 11.0)]),
        ("7KTC", "0130", "KBN691201323", 8881.0, "2026-11-19", [("12053432", 2.0), ("30050802", 2.0)]),
        ("BM", "0133", "KBN691200927", 9430.0, "2021-02-05",
         [("30050795", 1.0), ("12051966", 1.0), ("15013482", 2.0), ("12051152", 1.0)]),
        ("BM", "0130", "KBN691200926", 3700.0, "2016-01-08",
         [("12050504", 2.0), ("12050126", 200.0), ("12050505", 1.0)]),
        ("7KTC", "CA2026110003", "KBN691200898", 2782.0, "2026-11-09", [("12050001", 1.0)]),
        ("7KTC", "CA2026110014", "KBN691200928", 3852.0, "2026-11-23", [("12050002", 1.0)]),
    ]
    ids = {}
    for acct, billno, kcw, net, day, lines in specs:
        rid = memory.create_receipt({
            "status": "confirmed",
            "vendor_acctno": acct,
            "vendor_billno": billno,
            "pimas_billno": billno,
            "kcw_billno": kcw,
            "receive_date": day,
            "vendor_bill_date": day,
            "net": net,
            "lines": [
                {"line_no": 10 * i, "bcode": bcode, "qty": qty, "bill_qty": qty,
                 "received_qty": qty, "descr": bcode, "ui": "ชิ้น"}
                for i, (bcode, qty) in enumerate(lines, start=1)
            ],
        })["receipt_id"]
        ids[kcw] = rid
    for acct, billno, kcw, net, day, lines in specs:
        detail = service.history_detail_payload(ids[kcw])
        receipt = detail["receipt"]
        assert receipt["kcw_billno"] == kcw
        assert receipt["vendor_acctno"] == acct
        assert receipt["vendor_billno"] == billno
        assert float(receipt["net"]) == pytest.approx(net)
        got = [(ln["bcode"], float(ln["qty"])) for ln in detail["lines"]]
        assert got == lines


def test_noteno_pay_stamp_still_blocks_unpaid_amend():
    row = {
        "CANCELED": "N", "ACCTNO": "7KTC", "PAID": "N", "VOUCNO2": "",
        "CASHAMT": 0, "CHKAMT": 0, "NOTENO": "7KTC 11/69",
        "POSTED1": "N", "POSTED2": "N", "DONE": "N",
    }
    receive_amend.assert_pimas_amendable(row, old_noteno="7KTC 11/69", acctno="7KTC")
    with pytest.raises(HqReceiveError) as ei:
        receive_amend.assert_pimas_amendable(row, old_noteno="0133", acctno="7KTC")
    assert ei.value.code == "payable_noted"
