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


def test_pidet_price_uses_bill_price_not_costlast():
    """Native COSTSET1 ≈ PIDET.PRICE = keyed bill unit (not blended COSTLAST)."""
    from src.hq_receive.calc import resolve_bill_unit_price
    from src.hq_receive.writers.receive_pimas import _pidet_ui_mtp_price

    ui, mtp, price = _pidet_ui_mtp_price(
        {"ui": "ถัง", "bill_price": 5100.0, "cost": 4766.3551, "mtp": 1},
        {"UI1": "ถัง", "MTP2": 1},
    )
    assert ui == "ถัง"
    assert mtp == 1
    assert price == 5100.0

    # Pack: PRICE stays per pack UI; COSTSET1 later divides by MTP.
    _, mtp2, price2 = _pidet_ui_mtp_price(
        {"ui": "ลัง", "bill_price": 500.0, "cost": 50.0, "mtp": 10},
        {"UI1": "หน่วย", "UI2": "ลัง", "MTP2": 10},
    )
    assert mtp2 == 10
    assert price2 == 500.0

    # Overlay shape (no bill_price column): derive from entry_total_inc_vat.
    ticket = {
        "ui": "ถัง",
        "bill_qty": 2,
        "entry_total_inc_vat": 10200.0,
        "discount": 0,
        "cost": 4766.3551,
        "mtp": 1,
    }
    assert resolve_bill_unit_price(ticket) == 5100.0
    _, _, price_entry = _pidet_ui_mtp_price(ticket, {"UI1": "ถัง", "MTP2": 1})
    assert price_entry == 5100.0

    # Legacy without bill_price or entry total falls back to cost × MTP.
    _, _, price3 = _pidet_ui_mtp_price(
        {"ui": "ลัง", "cost": 50.0, "mtp": 10},
        {"UI1": "หน่วย", "UI2": "ลัง", "MTP2": 10},
    )
    assert price3 == 500.0
