"""PARTS9 BILLNO can repeat across creditors — search and adopt must keep them apart."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from src.hq_receive import db, db_v2, legacy_adopt
from src.hq_receive.guards import HqReceiveError
from src.hq_receive.legacy_adopt import adopt_legacy_pimas
from tests.test_hq_receive_unlock import memory  # noqa: F401


def _header(**over):
    row = {
        "ID": "1",
        "BILLNO": "0130",
        "ACCTNO": "7KTC",
        "ACCTNAME": "KTC",
        "NOTENO": "7KTC 11/69",
        "BOOKNO": "1",
        "JOURMODE": "1",
        "CASHED": "N",
        "CANCELED": "N",
        "PAID": "Y",
        "BILLTYPE": "1",
        "BILLDATE": "2026-11-19",
        "BEFORETAX": 8300.0,
        "TAX": 581.0,
        "AFTERTAX": 8881.0,
        "DISCOUNT": 0.0,
        "VAT": 7.0,
        "PO": "HP6911-3692",
        "RE": "เมย์",
        "SALE": "เมย์",
        "REMARKS": "23/11/69##0123564001149",
    }
    row.update(over)
    return row


BM_0130 = _header(
    ID="115",
    ACCTNO="BM",
    ACCTNAME="BM รถไถ",
    NOTENO="",
    JOURMODE="2",
    BILLDATE="2016-01-08",
    BEFORETAX=3700.0,
    TAX=0.0,
    AFTERTAX=3700.0,
    VAT=0.0,
    PO="",
    REMARKS="",
)
KTC_0130 = _header()

LINES = {
    ("BM", "0130"): [
        {"LINE": 10, "BCODE": "12050504", "DETAIL": "bm", "QTY": 2, "UI": "ชิ้น", "MTP": 1, "PRICE": 300, "AMOUNT": 600, "CANCELED": "N"},
        {"LINE": 20, "BCODE": "12050126", "DETAIL": "bm", "QTY": 200, "UI": "ชิ้น", "MTP": 1, "PRICE": 10, "AMOUNT": 2000, "CANCELED": "N"},
        {"LINE": 30, "BCODE": "12050505", "DETAIL": "bm", "QTY": 1, "UI": "ชิ้น", "MTP": 1, "PRICE": 1100, "AMOUNT": 1100, "CANCELED": "N"},
    ],
    ("7KTC", "0130"): [
        {"LINE": 10, "BCODE": "12053432", "DETAIL": "ktc", "QTY": 2, "UI": "ชิ้น", "MTP": 1, "PRICE": 3500, "AMOUNT": 7000, "CANCELED": "N"},
        {"LINE": 20, "BCODE": "30050802", "DETAIL": "ktc", "QTY": 2, "UI": "ชิ้น", "MTP": 1, "PRICE": 650, "AMOUNT": 1300, "CANCELED": "N"},
    ],
}


class _Parts9:
    def __init__(self, headers, lines):
        self.headers = headers
        self.lines = lines
        self.updates: list[dict] = []
        self.pidet_sql: list[str] = []

    def execute(self, statement, params=None):
        sql = str(statement)
        params = params or {}
        if "UPDATE dbo.PIMAS" in sql and "REMARKS" in sql:
            self.updates.append(params)
            matched = [
                h
                for h in self.headers
                if h["BILLNO"] == params.get("bn") and h["ACCTNO"] == params.get("acct")
            ]
            return SimpleNamespace(rowcount=len(matched))
        if "FROM dbo.PIMAS" in sql:
            rows = [h for h in self.headers if h["BILLNO"] == params.get("bn")]
            acct = str(params.get("acct") or "").strip()
            if acct:
                rows = [h for h in rows if h["ACCTNO"] == acct]
            return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: rows, first=lambda: rows[0] if rows else None))
        if "FROM dbo.PIDET" in sql:
            self.pidet_sql.append(sql)
            bn = str(params.get("bn") or "")
            accts = {str(v).strip() for k, v in params.items() if str(k).startswith("pa")}
            rows = []
            for (acct, bill), items in self.lines.items():
                if bill != bn:
                    continue
                if accts and acct not in accts:
                    continue
                rows.extend(items)
            return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: rows))
        raise AssertionError(sql)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _engine(parts: _Parts9):
    return SimpleNamespace(connect=lambda: parts, begin=lambda: parts)


def _seed_bm(memory):
    rid = memory.create_receipt(
        {
            "status": "confirmed",
            "vendor_acctno": "BM",
            "vendor_name": "BM รถไถ",
            "vendor_billno": "0130",
            "pimas_billno": "0130",
            "kcw_billno": "KBN691200926",
            "vendor_bill_date": "2016-01-08",
            "receive_date": "2016-01-08",
            "net": 3700.0,
            "vat": 0.0,
            "lines": [],
        }
    )["receipt_id"]
    return rid


def test_search_keeps_other_creditor_when_same_billno_imported(memory, monkeypatch):
    _seed_bm(memory)
    rows = [
        {**BM_0130, "ACCTNAME": "BM"},
        {**KTC_0130, "ACCTNAME": "KTC"},
        {
            **_header(BILLNO="KTC-002", ACCTNO="7KTC", NOTENO="7KTC 11/69", AFTERTAX=100, BILLDATE="2026-12-09"),
        },
    ]

    class _Cursor:
        fast_executemany = False

        def executemany(self, *a, **k):
            return None

        def close(self):
            return None

    class _Conn:
        connection = SimpleNamespace(driver_connection=SimpleNamespace(cursor=lambda: _Cursor()))

        def execute(self, statement, params=None):
            sql_s = str(statement)
            if "CREATE TABLE" in sql_s.upper() or "DROP TABLE" in sql_s.upper():
                return SimpleNamespace(rowcount=0)
            keys = legacy_adopt._overlay_purchase_vendor_keys()
            needle = str((params or {}).get("q") or "").strip("%").upper()
            visible = []
            for r in rows:
                acct = str(r["ACCTNO"]).upper()
                bn = str(r["BILLNO"]).upper()
                if needle and needle not in bn and needle not in acct:
                    continue
                if (acct, bn) in keys:
                    continue
                visible.append(r)
            if "NOT EXISTS" in sql_s.upper():
                assert "ov_acctno" in sql_s
                assert "LIKE 'BN%'" in sql_s
            if "COUNT(*)" in sql_s.upper():
                return SimpleNamespace(scalar=lambda: len(visible))
            return SimpleNamespace(mappings=lambda: SimpleNamespace(all=lambda: visible))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(
        legacy_adopt,
        "writer_engine_for_branch",
        lambda branch: SimpleNamespace(connect=lambda: _Conn(), begin=lambda: _Conn()),
    )
    found = legacy_adopt.search_legacy_pimas(q="0130", page_size=30)
    billnos = [(b["vendor_acctno"], b["pimas_billno"], b["net"]) for b in found["bills"]]
    assert ("7KTC", "0130", 8881.0) in billnos
    assert ("BM", "0130", 3700.0) not in billnos
    # Shared pay-note NOTENO on the visible 7KTC bill must not hide the sibling invoice.
    siblings = legacy_adopt.search_legacy_pimas(q="KTC-002", page_size=30)
    assert [b["pimas_billno"] for b in siblings["bills"]] == ["KTC-002"]


def test_adopt_7ktc_0130_does_not_touch_bm_0130(memory, monkeypatch):
    bm_id = _seed_bm(memory)
    before = dict(memory.get_receipt(bm_id))
    parts = _Parts9([BM_0130, KTC_0130], LINES)
    monkeypatch.setattr(legacy_adopt, "writer_engine_for_branch", lambda branch: _engine(parts))
    monkeypatch.setattr(db_v2, "max_kcw_bn_seq", lambda prefix: 926)

    out = adopt_legacy_pimas("0130", actor="admin", vendor_acctno="7KTC")

    receipt = out["receipt"]
    assert receipt["vendor_acctno"] == "7KTC"
    assert receipt["vendor_billno"] == "0130"
    assert receipt["pimas_billno"] == "0130"
    assert float(receipt["net"]) == pytest.approx(8881.0)
    assert [ln["bcode"] for ln in receipt["lines"]] == ["12053432", "30050802"]
    assert parts.updates and parts.updates[0]["acct"] == "7KTC"
    assert parts.updates[0]["bn"] == "0130"
    assert "PAID" not in str(parts.updates[0])
    assert any("ACCTNO" in sql for sql in parts.pidet_sql)
    after = memory.get_receipt(bm_id)
    assert after["kcw_billno"] == "KBN691200926"
    assert after["vendor_acctno"] == "BM"
    assert float(after["net"]) == pytest.approx(3700.0)
    assert after["status"] == before["status"]
    # Same creditor + bill stays blocked.
    with pytest.raises(HqReceiveError) as ei:
        adopt_legacy_pimas("0130", actor="admin", vendor_acctno="BM")
    assert ei.value.code == "already_adopted"
    assert ei.value.extra.get("kcw_billno") == "KBN691200926"


@pytest.mark.parametrize("cashed,expected", [("N", "credit"), ("Y", "cash")])
def test_adopted_bill_pay_method_shows_in_history(memory, monkeypatch, cashed, expected):
    parts = _Parts9([_header(CASHED=cashed)], LINES)
    monkeypatch.setattr(legacy_adopt, "writer_engine_for_branch", lambda branch: _engine(parts))
    monkeypatch.setattr(db_v2, "max_kcw_bn_seq", lambda prefix: 926)

    rid = adopt_legacy_pimas("0130", actor="admin", vendor_acctno="7KTC")["receipt"]["receipt_id"]
    assert db.list_history_page()["receipts"][0]["pay_method"] == expected

    # A later overlay edit survives a retry against the stale PARTS9 copy.
    edited = "cash" if expected == "credit" else "credit"
    db._MEMORY[rid]["pay_method"] = edited
    with pytest.raises(HqReceiveError):
        adopt_legacy_pimas("0130", actor="admin", vendor_acctno="7KTC")
    assert db.list_history_page()["receipts"][0]["pay_method"] == edited


def test_adopt_without_creditor_refuses_shared_billno(memory, monkeypatch):
    parts = _Parts9([BM_0130, KTC_0130], LINES)
    monkeypatch.setattr(legacy_adopt, "writer_engine_for_branch", lambda branch: _engine(parts))
    with pytest.raises(HqReceiveError) as ei:
        adopt_legacy_pimas("0130", actor="admin")
    assert ei.value.code == "ambiguous_billno"
    assert parts.updates == []
    assert db._MEMORY == {}


def test_vat_pair_still_counts_as_already_imported(memory, monkeypatch):
    db_v2.set_vendor_po_groups_for_tests({"7KCY": "KCY", "KCY": "KCY"})
    try:
        memory.create_receipt(
            {
                "status": "confirmed",
                "vendor_acctno": "7KCY",
                "vendor_billno": "KS26120169",
                "pimas_billno": "KS26120169",
                "kcw_billno": "KBN691200355",
                "lines": [],
            }
        )
        keys = legacy_adopt._overlay_purchase_vendor_keys()
        assert ("KCY", "KS26120169") in keys
        assert ("7KCY", "KS26120169") in keys
        header = _header(
            BILLNO="KS26120169",
            ACCTNO="KCY",
            AFTERTAX=2700.0,
            BEFORETAX=2700.0,
            TAX=0.0,
            JOURMODE="2",
            PO="HP6912-F1FA",
        )
        found = legacy_adopt._find_overlay_purchase(header)
        assert found is not None
        assert found["kcw_billno"] == "KBN691200355"
    finally:
        db_v2.set_vendor_po_groups_for_tests(None)


def test_unrelated_creditor_same_short_billno_is_not_hidden(memory):
    memory.create_receipt(
        {
            "status": "confirmed",
            "vendor_acctno": "P.T",
            "vendor_billno": "12",
            "pimas_billno": "BN691200376",
            "kcw_billno": "KBN691200376",
            "lines": [],
        }
    )
    keys = legacy_adopt._overlay_purchase_vendor_keys()
    assert ("P.T", "12") in keys
    assert ("SMA", "12") not in keys
