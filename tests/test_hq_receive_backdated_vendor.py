"""A bill keyed after its date must not take over the product's creditor."""

from contextlib import contextmanager
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from src.hq_receive.writers import receive_pimas

TODAY = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
BILL_DAY = TODAY - timedelta(days=30)
EARLIER = BILL_DAY - timedelta(days=5)
LATER = BILL_DAY + timedelta(days=5)


class _Res:
    rowcount = 1

    def __init__(self, row=None):
        self._row = row

    def mappings(self):
        return self

    def first(self):
        return self._row


class _Conn:
    """One product; ``prior`` is the latest purchase until this bill's PIDET row lands."""

    def __init__(self, vendor, prior):
        self.icmas = {"UI1": "ชิ้น", "UI2": "", "MTP2": 1, "QTYOH2": 3.0, "COSTLAST": 9.0, "VENDOR": vendor}
        self.prior = prior
        self.own = None

    def execute(self, stmt, params=None):
        sql, params = " ".join(str(stmt).split()), dict(params or {})
        if "latest_billno" in sql:
            rows = [r for r in (self.prior, self.own) if r]
            return _Res(max(rows, key=lambda r: r["billdate"]) if rows else None)
        if "FROM dbo.ICMAS" in sql:
            return _Res(dict(self.icmas))
        if "INSERT INTO dbo.PIDET" in sql:
            self.own = {"latest_billno": params["billno"], "jourmode": "2",
                        "acctno": params["acctno"], "billdate": params["billdate"]}
        if "UPDATE dbo.ICMAS" in sql:
            self.icmas["QTYOH2"] = params.get("qty", self.icmas["QTYOH2"])
            if "vendor" in params:
                assert "VENDOR = COALESCE(:vendor, VENDOR)" in sql
                self.icmas["VENDOR"] = params["vendor"] or self.icmas["VENDOR"]
        return _Res()


def _confirm(monkeypatch, conn, day):
    @contextmanager
    def begin():
        yield conn

    monkeypatch.setattr(
        receive_pimas, "get_hq_receive_settings", lambda: SimpleNamespace(write_enabled=True)
    )
    monkeypatch.setattr(
        receive_pimas, "writer_engine_for_branch", lambda b: SimpleNamespace(begin=begin)
    )
    line = {"bcode": "A1", "qty": 1, "bill_qty": 1, "received_qty": 1, "cost": 10.0, "amount": 10.0, "status": "ok"}
    free = {**line, "cost": 0.0, "amount": 0.0}
    return receive_pimas.post_vendor_receive(
        {
            "vendor_acctno": "MINE", "vendor_name": "Mine", "vendor_billno": "INV-1",
            "vendor_bill_date": f"{day:%Y-%m-%d}", "receive_date": f"{day:%Y-%m-%d}",
            "vat_mode": "non_vat", "doc_type": "delivery_note", "bill_net": 10.0,
            "lines": [line, free],
        },
        operator="tester",
    )


def _prior(day, acctno="PREV"):
    return {"latest_billno": "P-1", "jourmode": "1", "acctno": acctno, "billdate": day}


@pytest.mark.parametrize(
    "day, vendor, prior, expected",
    [
        # A later purchase owns the creditor, whether or not someone changed it since.
        (BILL_DAY, "PREV", _prior(LATER), "PREV"),
        (BILL_DAY, "CHOSEN", _prior(LATER), "CHOSEN"),
        # Keyed late but still the latest purchase: only a deliberate change is kept.
        (BILL_DAY, "PREV", _prior(EARLIER), "MINE"),
        (BILL_DAY, "CHOSEN", _prior(EARLIER), "CHOSEN"),
        (BILL_DAY, "", _prior(EARLIER), "MINE"),
        (BILL_DAY, "CHOSEN", None, "MINE"),
        # Today's bill follows the last-purchase rule, also after another bill today.
        (TODAY, "CHOSEN", _prior(EARLIER), "MINE"),
        (TODAY, "PREV", _prior(TODAY), "MINE"),
    ],
)
def test_confirm_creditor_on_product(monkeypatch, day, vendor, prior, expected):
    conn = _Conn(vendor, prior)
    out = _confirm(monkeypatch, conn, day)
    assert conn.icmas["VENDOR"] == expected
    assert conn.icmas["QTYOH2"] == 5.0  # stock is received either way
    assert [w for w in out["warnings"] if "A1 คงเป็น" in w] == (
        [] if expected == "MINE" else [receive_pimas.kept_vendor_warning("A1", expected)]
    )
