from datetime import date
from decimal import Decimal
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from src.companion.sales_source import SalesLine, SalesSourceError
from src.tiger_pay.reconciliation import (
    TigerLine,
    build_daily_reconciliation,
    reconcile,
)

DAY = date(2026, 12, 3)


def S(bid, amount, number=None):
    return SalesLine(bill_id=bid, bill_number=number or f"B{bid}", amount=Decimal(str(amount)))


def T(bid, amount, kind="device", number=None):
    return TigerLine(bill_id=bid, bill_number=number or f"B{bid}", amount=Decimal(str(amount)), kind=kind)


def run(sales, tiger, **kw):
    return reconcile(day=DAY, sales_source="parts9", sales=sales, tiger=tiger, **kw)


def amounts(result):
    return {ln["key"]: ln["amount"] for ln in result["lines"]}


def test_exact_match_is_green():
    r = run([S("1", 100), S("2", 250)], [T("1", 100), T("2", 250, "cloud_qr")])
    assert r["status"] == "matched" and r["tone"] == "green"
    assert amounts(r)["remaining"] == 0
    assert amounts(r)["diff_before"] == 0


def test_cash_floor_and_cn_ceil_are_rounding():
    r = run(
        [S("1", 224.70), S("2", -10.30)],
        [T("1", 224), T("2", -11, "cn_voucher")],
    )
    a = amounts(r)
    assert a["diff_before"] == -1.4  # -0.70 and -0.70
    assert a["rounding"] == -1.4
    assert a["remaining"] == 0
    assert r["status"] == "matched"


def test_external_transfer_explains_missing_tiger():
    ext = {"2": {"amount_match": True, "ai_status": "ok", "bill_amount": 500}}
    r = run([S("1", 100), S("2", 500)], [T("1", 100)], external=ext)
    a = amounts(r)
    assert a["diff_before"] == -500
    assert a["external_transfer"] == 500
    assert a["remaining"] == 0
    assert r["status"] == "matched"


def test_flagged_external_transfer_is_not_reported_matched():
    ext = {"2": {"amount_match": False, "ai_status": "ok", "bill_amount": 500}}
    r = run([S("2", 500)], [], external=ext)
    assert amounts(r)["remaining"] == 0
    assert r["status"] == "unverified" and r["tone"] == "gray"


def test_unreadable_slip_still_counts_in_external_transfer_total():
    ext = {"2": {"amount_match": False, "ai_status": "unreadable", "bill_amount": 17790}}
    r = run([S("2", 17790)], [], external=ext)
    assert amounts(r)["external_transfer"] == 17790
    assert amounts(r)["remaining"] == 0
    assert r["status"] == "unverified"


def test_admin_confirmed_unreadable_slip_can_match():
    ext = {
        "2": {
            "amount_match": False,
            "ai_status": "unreadable",
            "bill_amount": 17790,
            "admin_confirmed_at": "2026-12-17T13:00:00+00:00",
        }
    }
    r = run([S("2", 17790)], [], external=ext)
    assert amounts(r)["external_transfer"] == 17790
    assert amounts(r)["remaining"] == 0
    assert r["status"] == "matched"


def test_front_cash_only_by_configured_prefix():
    sales = [S("1", 100), S("9", 80, "CS001")]
    r = run(sales, [T("1", 100)], front_cash_bill_prefixes=("CS",))
    assert amounts(r)["front_cash"] == 80 and r["status"] == "matched"
    r = run(sales, [T("1", 100)])
    assert amounts(r)["front_cash"] == 0
    assert amounts(r)["remaining"] == -80
    assert r["status"] == "mismatch" and r["tone"] == "red"


def test_missing_tiger_tiger_only_and_amount_mismatch_remain():
    r = run([S("1", 100), S("2", 300)], [T("2", 250), T("3", 40)])
    a = amounts(r)
    assert a["remaining"] == -100 - 50 + 40
    groups = {b["bill_id"]: b["group"] for b in r["bills"]}
    assert groups == {"1": "missing_tiger", "2": "amount_mismatch", "3": "tiger_only"}
    rem = next(ln for ln in r["lines"] if ln["key"] == "remaining")
    assert sorted(rem["bill_ids"]) == ["1", "2", "3"]
    assert r["status"] == "mismatch"


def test_unreadable_sales_is_unverified_never_matched():
    r = run(None, [T("1", 100)], errors=["อ่านข้อมูล PARTS9 ไม่สำเร็จ"])
    a = amounts(r)
    assert r["status"] == "unverified"
    assert a["tiger_net"] == 100 and a["sales_net"] is None and a["remaining"] is None


def test_pending_or_empty_day_blocks_matched():
    r = run([S("1", 100)], [T("1", 100)], issues=["มี 1 รายการชำระ/คืนเงินที่ยังไม่เสร็จ"])
    assert r["status"] == "unverified"
    assert run([], [])["status"] == "unverified"


class _BadSource:
    name = "parts9"

    def fetch_day(self, day):
        raise SalesSourceError("down")


class _Source:
    name = "v2-test"

    def __init__(self, lines):
        self.lines = lines

    def fetch_day(self, day):
        return self.lines


def _tiger_patch(lines=(), issues=()):
    from src.tiger_pay.reconciliation import TigerDay

    return patch(
        "src.tiger_pay.reconciliation.fetch_tiger_day",
        return_value=TigerDay(lines=list(lines), issues=list(issues)),
    )


def test_build_uses_pluggable_source_and_survives_source_failure():
    with _tiger_patch([T("1", 100)]), patch(
        "src.tiger_pay.reconciliation.fetch_external_transfers", return_value={}
    ):
        ok = build_daily_reconciliation(None, DAY, sales_source=_Source([S("1", 100)]))
        bad = build_daily_reconciliation(None, DAY, sales_source=_BadSource())
    assert ok["status"] == "matched" and ok["sales_source"] == "v2-test"
    assert bad["status"] == "unverified" and bad["errors"] == ["down"]


def test_build_reports_tiger_failure_as_unverified():
    with patch(
        "src.tiger_pay.reconciliation.fetch_tiger_day", side_effect=RuntimeError("db")
    ), patch("src.tiger_pay.reconciliation.fetch_external_transfers", return_value={}):
        r = build_daily_reconciliation(None, DAY, sales_source=_Source([S("1", 100)]))
    assert r["status"] == "unverified"


def test_daily_reconciliation_endpoint():
    payload = {"day": "2026-12-03", "status": "matched", "lines": [], "bills": []}
    with patch("app.routers.companion._require_companion_user"), patch(
        "app.routers.companion.get_engine"
    ), patch(
        "app.routers.companion.build_daily_reconciliation", return_value=payload
    ) as build:
        client = TestClient(app)
        res = client.get("/companion/daily-reconciliation?day=2026-12-03")
        bad = client.get("/companion/daily-reconciliation?day=nope")
    assert res.status_code == 200 and res.json() == payload
    assert build.call_args.args[1] == date(2026, 12, 3)
    assert bad.status_code == 400
