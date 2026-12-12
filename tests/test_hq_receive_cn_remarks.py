"""KCCN/KCWN/KCDN REMARKS stamp + vendor CN renames BILLNO (not NOTENO)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

import pytest

from src.hq_receive.guards import HqReceiveError
from src.hq_receive.legacy_text import format_pimas_remarks
from src.hq_receive.writers import claim_pimas as cl
from src.hq_receive.writers import credit_note_pimas as cn


class _Result:
    def __init__(self, rows: list[dict[str, Any]] | None = None, rowcount: int = 0):
        self._rows = rows or []
        self.rowcount = rowcount

    def mappings(self):
        return self

    def first(self):
        return self._rows[0] if self._rows else None

    def all(self):
        return list(self._rows)


class _FakeConn:
    """Minimal conn that records SQL + params for CN/claim writer checks."""

    def __init__(self, *, pimas: dict[str, Any] | None = None, extra: list[dict[str, Any]] | None = None):
        self.pimas = dict(pimas or {})
        self.extra = list(extra or [])
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.pidet_renames: list[tuple[str, str]] = []

    def execute(self, stmt, params=None):
        sql = str(getattr(stmt, "text", stmt) if not isinstance(stmt, str) else stmt)
        p = dict(params or {})
        self.calls.append((sql, p))
        sql_u = " ".join(sql.upper().split())

        if "FROM DBO.PIMAS" in sql_u and "UPDLOCK" in sql_u and "BILLNO" in sql_u and "REMARKS" in sql_u:
            # Sequence scan (BILLNO or REMARKS like prefix)
            if "OR LTRIM(RTRIM(COALESCE(REMARKS" in sql_u:
                pfx = str(p.get("pfx") or "").rstrip("%")
                rows = []
                for row in [self.pimas, *self.extra]:
                    if not row:
                        continue
                    bn = str(row.get("BILLNO") or "")
                    rm = str(row.get("REMARKS") or "")
                    if bn.startswith(pfx) or rm.startswith(pfx):
                        rows.append(row)
                return _Result(rows)

        if "FROM DBO.PIMAS" in sql_u and "WHERE LTRIM(RTRIM(BILLNO)) = :B" in sql_u:
            bn = str(p.get("b") or "")
            acct = str(p.get("a") or "").strip()

            def _match(row: dict[str, Any] | None) -> bool:
                if not row or str(row.get("BILLNO") or "") != bn:
                    return False
                if acct and str(row.get("ACCTNO") or "").strip() != acct:
                    return False
                return True

            if _match(self.pimas):
                return _Result([self.pimas], rowcount=1)
            for row in self.extra:
                if _match(row):
                    return _Result([row], rowcount=1)
            return _Result([])

        if "FROM DBO.PIMAS" in sql_u and "REMARKS" in sql_u and "LIKE :PFX" in sql_u:
            pfx = str(p.get("pfx") or "").rstrip("%")
            acct = str(p.get("a") or "").strip()
            for row in [self.pimas, *self.extra]:
                if not row or not str(row.get("REMARKS") or "").startswith(pfx):
                    continue
                if acct and str(row.get("ACCTNO") or "").strip() != acct:
                    continue
                return _Result([row], rowcount=1)
            return _Result([])

        if "UPDATE DBO.PIDET" in sql_u and "SET BILLNO" in sql_u:
            self.pidet_renames.append((p.get("old_bn"), p.get("new_bn")))
            return _Result(rowcount=1)

        if "UPDATE DBO.PIMAS" in sql_u:
            if "SET BILLNO" in sql_u:
                if str(self.pimas.get("BILLNO") or "") != str(p.get("old_bn") or ""):
                    return _Result(rowcount=0)
                if "a" in p and str(self.pimas.get("ACCTNO") or "").strip() != str(p.get("a") or "").strip():
                    return _Result(rowcount=0)
                self.pimas["BILLNO"] = p["new_bn"]
                self.pimas["REMARKS"] = p["remarks"]
                return _Result(rowcount=1)
            if "SET REMARKS" in sql_u:
                self.pimas["REMARKS"] = p["remarks"]
                return _Result(rowcount=1)

        if "FROM DBO.APMAS" in sql_u:
            return _Result([{"ACCTNAME": "V"}])

        if "FROM DBO.ICMAS" in sql_u:
            return _Result([])

        return _Result([])


def test_stamp_vendor_cn_renames_billno_keeps_remarks_leaves_noteno():
    internal = "7KCCN6912-001"
    conn = _FakeConn(
        pimas={
            "BILLNO": internal,
            "ACCTNO": "7V",
            "REMARKS": format_pimas_remarks(internal, date(2026, 12, 12)),
            "BILLDATE": datetime(2026, 12, 12),
            "CANCELED": "N",
            "NOTENO": None,
        }
    )
    out = cn.stamp_vendor_cn_doc(
        conn,
        cn_billno=internal,
        vendor_cn_no="CN-VENDOR-991",
        vendor_cn_date="2026-12-15",
        vendor_acctno="7V",
    )
    assert out == "CN-VENDOR-991"
    assert conn.pimas["BILLNO"] == "CN-VENDOR-991"
    assert conn.pimas["REMARKS"].startswith("7KCCN6912-001 ")
    assert conn.pimas.get("NOTENO") in (None, "")
    assert conn.pidet_renames == [(internal, "CN-VENDOR-991")]
    # No SQL may set NOTENO / NOTEDATE.
    for sql, _params in conn.calls:
        assert "NOTENO" not in sql.upper() or "COALESCE(NOTENO" in sql.upper()
        # SELECT may mention NOTENO historically; our UPDATE must not.
        if "UPDATE" in sql.upper():
            assert "NOTENO" not in sql.upper()
            assert "NOTEDATE" not in sql.upper()


def test_stamp_vendor_dn_renames_billno():
    internal = "KCDN6912-004"
    conn = _FakeConn(
        pimas={
            "BILLNO": internal,
            "ACCTNO": "7SSY",
            "REMARKS": format_pimas_remarks(internal, date(2026, 12, 12)),
            "BILLDATE": datetime(2026, 12, 12),
            "CANCELED": "N",
        }
    )
    out = cn.stamp_vendor_dn_doc(
        conn,
        dn_billno=internal,
        vendor_dn_no="DN-VENDOR-77",
        vendor_dn_date="2026-12-15",
        vendor_acctno="7SSY",
    )
    assert out == "DN-VENDOR-77"
    assert conn.pimas["BILLNO"] == "DN-VENDOR-77"
    assert conn.pimas["REMARKS"].startswith("KCDN6912-004 ")
    assert conn.pidet_renames == [(internal, "DN-VENDOR-77")]


def test_stamp_vendor_cn_refuses_duplicate_target():
    internal = "KCCN6912-002"
    conn = _FakeConn(
        pimas={
            "BILLNO": internal,
            "ACCTNO": "V1",
            "REMARKS": format_pimas_remarks(internal, date(2026, 12, 1)),
            "BILLDATE": datetime(2026, 12, 1),
            "CANCELED": "N",
        },
        extra=[{"BILLNO": "VENDOR-CN-1", "ACCTNO": "X", "REMARKS": "", "CANCELED": "N"}],
    )
    with pytest.raises(HqReceiveError) as e:
        cn.stamp_vendor_cn_doc(
            conn,
            cn_billno=internal,
            vendor_cn_no="VENDOR-CN-1",
            vendor_cn_date=None,
            vendor_acctno="V1",
        )
    assert e.value.code == "duplicate_vendor_cn"


def test_next_cn_billno_counts_remarks_after_rename():
    """Renamed BILLNO must not free its sequence slot (track via REMARKS)."""
    conn = _FakeConn(
        pimas={
            "BILLNO": "VENDOR-CN-OLD",
            "REMARKS": "KCCN6912-005 12/12/69",
            "CANCELED": "N",
        }
    )
    nxt = cn.next_cn_billno(conn, is_vat=False, when=date(2026, 12, 12))
    assert nxt == "KCCN6912-006"


def test_next_wn_billno_counts_remarks():
    conn = _FakeConn(
        pimas={
            "BILLNO": "VENDOR-DN-1",
            "REMARKS": "7KCWN6912-003 01/12/69",
            "CANCELED": "N",
        }
    )
    nxt = cl.next_wn_billno(conn, is_vat=True, when=date(2026, 12, 1))
    assert nxt == "7KCWN6912-004"


def test_insert_credit_note_remarks_use_internal_id(monkeypatch):
    captured: dict[str, Any] = {}

    class _Conn(_FakeConn):
        def execute(self, stmt, params=None):
            sql = str(getattr(stmt, "text", stmt) if not isinstance(stmt, str) else stmt)
            p = dict(params or {})
            if "INSERT INTO DBO.PIMAS" in " ".join(sql.upper().split()):
                captured.update(p)
                return _Result(rowcount=1)
            if "INSERT INTO DBO.PIDET" in " ".join(sql.upper().split()):
                return _Result(rowcount=1)
            if "UPDATE DBO.ICMAS" in " ".join(sql.upper().split()):
                return _Result(rowcount=1)
            return super().execute(stmt, params)

    monkeypatch.setattr(cn, "next_cn_billno", lambda *_a, **_k: "7KCCN6912-009")
    monkeypatch.setattr(
        cn,
        "_fetch_icmas_row",
        lambda *_a, **_k: {"UI1": "ชิ้น", "QTYOH2": 10, "PCODE": None, "MCODE": None, "LOCATION1": ""},
    )

    plan = {
        "vendor_acctno": "7V",
        "vendor_name": "Vendor",
        "is_vat": True,
        "beforetax": -100.0,
        "tax": -7.0,
        "aftertax": -107.0,
        "source_pimas_billno": "INV-1",
        "lines": [{"bcode": "A1", "qty": 1, "cost": 100.0, "amount": 100.0, "descr": "x"}],
    }
    billdate = datetime(2026, 12, 12, 10, 0, 0)
    out = cn.insert_credit_note(
        _Conn(),
        plan,
        operator="tester",
        billdate=billdate,
        billtime="10:00",
    )
    assert out == "7KCCN6912-009"
    assert captured["billno"] == "7KCCN6912-009"
    assert captured["remarks"] == "7KCCN6912-009 12/12/69"
    assert captured.get("noteno") is None or "NOTENO" not in str(captured)
