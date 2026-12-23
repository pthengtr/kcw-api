from decimal import Decimal

from src.tiger_pay.cash_inventory import build_daily_report
from src.tiger_pay.cash_withdraw import (
    normalize_withdraw,
    reversed_success_payment_nos,
    uncounted_cash_in,
    withdraw_denoms,
)


TODAY_WITHDRAW = {
    "id": 11964,
    "transactionNo": "TX2612230040",
    "type": "withdraw",
    "amount": 738,
    "status": "success",
    "refNo": "PA2612230016",
    "note": "ส่งเงินผิดบิลค่ะ",
    "username": "16002",
    "createdAt": "2026-12-23T09:41:53",
    "updatedAt": "2026-12-23T09:42:08",
    "dispenseAmount": 738,
    "dispense500": 1,
    "dispense100": 2,
    "dispense20": 1,
    "dispense5": 3,
    "dispense2": 1,
    "dispense1": 1,
    "banknote500": 1,
    "banknote100": 2,
    "banknote20": 1,
    "coin5": 3,
    "coin2": 1,
    "coin1": 1,
}


def test_withdraw_denoms_prefer_dispensed_pieces():
    assert withdraw_denoms(TODAY_WITHDRAW) == {
        "500": 1,
        "100": 2,
        "20": 1,
        "5": 3,
        "2": 1,
        "1": 1,
    }


def test_normalize_withdraw_keeps_bangkok_time_and_ref():
    row = normalize_withdraw(TODAY_WITHDRAW, shop_code="1")
    assert row is not None
    assert row["transaction_no"] == "TX2612230040"
    assert row["ref_no"] == "PA2612230016"
    assert row["amount"] == Decimal("738")
    assert row["tiger_created_at"].isoformat().startswith("2026-12-23T09:41:53")
    assert normalize_withdraw({"type": "pay_in", "id": 1, "transactionNo": "TX1"}, shop_code="1") is None


def test_reversed_cash_stays_in_machine_totals_but_leaves_billed():
    txns = [
        {
            "payment_no": "PA2612230016",
            "payment_type": "cash",
            "status": "success",
            "amount": "738.00",
            "total_pay": "2000.00",
            "change_amount": "1262.00",
            "payload": {
                "payment": {
                    "cashList": [{"value": 1000, "amount": 2}],
                    "change": {
                        "cashList": [
                            {"value": 1000, "amount": 1},
                            {"value": 100, "amount": 2},
                            {"value": 50, "amount": 1},
                            {"value": 10, "amount": 1},
                            {"value": 2, "amount": 1},
                        ]
                    },
                }
            },
        }
    ]
    withdrawals = [
        {
            "status": "success",
            "amount": 738,
            "ref_no": "PA2612230016",
            "payload": TODAY_WITHDRAW,
        }
    ]
    assert reversed_success_payment_nos(txns, withdrawals) == {"PA2612230016"}
    base = build_daily_report(
        txns,
        vouchers=[],
        opening_items=[],
        closing_items=[],
        external_transfers=[{"status": "recorded", "bill_amount": 738.30, "amount_match": True, "ai_status": "ok"}],
    )
    report = build_daily_report(
        txns,
        vouchers=[],
        opening_items=[],
        closing_items=[],
        external_transfers=[{"status": "recorded", "bill_amount": 738.30, "amount_match": True, "ai_status": "ok"}],
        withdrawals=withdrawals,
    )
    assert base["billed"] == 738.0 + 738.30
    assert report["billed"] == 738.30
    assert report["cash_in"] == 2000.0
    assert report["change_out"] == 1262.0
    assert report["withdraw_out"] == 738.0
    assert report["cash_net"] == 0.0
    assert report["reversed_cash_count"] == 1
    assert report["denom_out"]["500"] == 1
    assert report["denom_out"]["100"] == 4
    assert report["denom_out"]["5"] == 3


def test_cancelled_cash_returned_by_withdraw_does_not_change_cash_net():
    txns = [
        {
            "payment_no": "PA2612200044",
            "payment_type": "cash",
            "status": "cancel",
            "amount": "140.00",
            "total_pay": "100.00",
            "change_amount": "0.00",
            "payload": {"payment": {"cashList": [{"value": 100, "amount": 1}]}},
        }
    ]
    withdrawals = [
        {
            "status": "success",
            "amount": 100,
            "ref_no": "PA2612200044",
            "payload": {"amount": 100, "banknote100": 1, "dispense100": 1, "dispenseAmount": 100},
        }
    ]
    assert uncounted_cash_in(txns, withdrawals) == Decimal("100")
    base = build_daily_report(txns, vouchers=[], opening_items=[], closing_items=[])
    report = build_daily_report(
        txns, vouchers=[], opening_items=[], closing_items=[], withdrawals=withdrawals
    )
    assert base["cash_in"] == 0.0
    assert base["cash_net"] == 0.0
    assert report["cash_in"] == 100.0
    assert report["withdraw_out"] == 100.0
    assert report["cash_net"] == 0.0
    assert report["billed"] == 0.0
    assert report["denom_in"]["100"] == 1
    assert report["denom_out"]["100"] == 1
