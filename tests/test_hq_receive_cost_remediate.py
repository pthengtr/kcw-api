"""Unit tests for hq-receive ICMAS cost catch-up dry-run classifier."""

from datetime import date, datetime

from src.hq_receive.cost_remediate import classify_cost_row


def test_ticket_22010026_plans_net_and_date_costset1_review():
    row = classify_cost_row(
        bcode="22010026",
        billno="69-M26173",
        billdate=datetime(2026, 12, 18),
        unit_cost=4766.3551,
        has_vat=True,
        remarks="KBN691200781 18/12/69",
        costlast=4766.3551,
        costnet=4850.01,
        costset1=4850.0,
        datelast=datetime(2026, 8, 25),
        bill_price=5100.0,
    )
    assert row["action"] == "fix_net_date"
    assert row["costnet_new"] == 5100.0
    assert row["datelast_new"] == date(2026, 12, 18)
    assert row["costset1_action"] == "review"
    assert row["costset1_new"] == 5100.0


def test_skips_when_costlast_diverged():
    row = classify_cost_row(
        bcode="22010026",
        billno="69-M26173",
        billdate=datetime(2026, 12, 18),
        unit_cost=4766.3551,
        has_vat=True,
        remarks="KBN691200781 18/12/69",
        costlast=9999.0,
        costnet=4850.01,
        costset1=4850.0,
        datelast=datetime(2026, 8, 25),
    )
    assert row["action"] == "skip_manual_or_newer_cost"


def test_already_ok_net_date():
    row = classify_cost_row(
        bcode="X",
        billno="B1",
        billdate=date(2026, 12, 18),
        unit_cost=100.0,
        has_vat=True,
        remarks="KBN1",
        costlast=100.0,
        costnet=107.0,
        costset1=107.0,
        datelast=date(2026, 12, 18),
    )
    assert row["action"] == "ok_net_date"
    assert row["costset1_action"] == "ok"
