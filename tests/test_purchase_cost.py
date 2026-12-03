from src.purchase_cost import attach_unit_cost, line_unit_cost
from src.parts9_explorer.cost_access import redact_trade_history


def test_unit_cost_divides_line_total_once():
    # AMOUNT is already the line total after line discount: 10 units for 643.46.
    assert line_unit_cost(amount=643.46, qty=10) == 64.346


def test_unit_cost_applies_bill_discount_pro_rata():
    # 1000 of a 2000 bill with a 100 bill discount carries a 50 share.
    assert line_unit_cost(amount=1000, qty=10, discount=100, subtotal=2000) == 95.0


def test_unit_cost_removes_vat_when_amount_includes_it():
    assert line_unit_cost(amount=107, qty=1, taxic="Y") == 100.0
    assert line_unit_cost(amount=107, qty=1, taxic="N") == 107.0


def test_unit_cost_not_computable():
    assert line_unit_cost(amount=100, qty=0) is None
    assert line_unit_cost(amount=None, qty=2) is None


def test_attach_unit_cost_uses_bill_discount_and_keeps_price():
    rows = [
        {"billno": "B1", "billdate": "2026-01-02", "qty": 4.0, "price": 30.0, "amount": 100.0, "taxic": "N"},
        {"billno": "B2", "billdate": "2026-01-03", "qty": 2.0, "price": 60.0, "amount": 120.0, "taxic": "N"},
    ]
    attach_unit_cost(rows, site="hq", discounts={("B1", "2026-01-02"): (10.0, 200.0)})
    assert rows[0]["unit_cost"] == 23.75
    assert rows[0]["price"] == 30.0
    assert rows[1]["unit_cost"] == 60.0


def test_unit_cost_hidden_from_non_admin():
    out = redact_trade_history({"kind": "purchase", "rows": [{"qty": 1, "unit_cost": 5.0, "price": 6.0}]})
    assert out["rows"] == [{"qty": 1}]
