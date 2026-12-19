"""Unit tests for counter-sale books, pricing, margin, calc."""

from __future__ import annotations

from decimal import Decimal

from src.counter_sale.books import get_book, list_books
from src.counter_sale.calc import bill_totals, calc_cart
from src.counter_sale.docno import format_nonvat_billno, format_vat_billno
from src.counter_sale.margin import evaluate_line_margin
from src.counter_sale.pricing import resolve_unit_price
from src.counter_sale.ui_cash import page as cash_page
from src.counter_sale.ui_credit import page as credit_page


def test_hq_cash_books():
    books = list_books("HQ", sale_kind="cash")
    prefixes = {b.prefix for b in books}
    assert "TR" in prefixes
    assert "5K" in prefixes and "6K" in prefixes and "8K" in prefixes


def test_syp_credit_books_new():
    vat = get_book("SYP", sale_kind="credit", vat_kind="vat")
    nv = get_book("SYP", sale_kind="credit", vat_kind="non_vat")
    assert vat is not None and vat.prefix == "3TD"
    assert nv is not None and nv.prefix == "32C"


def test_default_nonvat_cash_book_hq_prefers_8():
    book = get_book("HQ", sale_kind="cash", vat_kind="non_vat")
    assert book is not None
    assert book.bookno == "8"
    assert book.prefix == "8K"


def test_price1_default_and_atprice_tier():
    prices = {"PRICE1": 100, "PRICE2": 90, "PRICE3": 80}
    p1, t1, s1 = resolve_unit_price(prices, atprice=1)
    assert float(p1) == 100 and t1 == 1
    p2, t2, _ = resolve_unit_price(prices, atprice=2)
    assert float(p2) == 90 and t2 == 2
    # Missing PRICE3 → fall back toward PRICE2 then PRICE1
    sparse = {"PRICE1": 50, "PRICE2": 45}
    p3, t3, _ = resolve_unit_price(sparse, atprice=3)
    assert float(p3) == 45 and t3 == 2


def test_override_wins():
    prices = {"PRICE1": 100}
    p, _, src = resolve_unit_price(prices, atprice=1, override=77)
    assert float(p) == 77 and src == "override"


def test_margin_below_cost_hard_flag():
    m = evaluate_line_margin(
        unit_price=50,
        vat_mode="non_vat",
        costlast=80,
    )
    assert m["below_cost"] is True
    assert m["low_margin"] is False


def test_margin_low_warn():
    m = evaluate_line_margin(
        unit_price=100,
        vat_mode="non_vat",
        costlast=97,  # 3% margin
    )
    assert m["below_cost"] is False
    assert m["low_margin"] is True


def test_margin_fifo_preferred():
    m = evaluate_line_margin(
        unit_price=100,
        vat_mode="non_vat",
        fifo_unit=40,
        costlast=90,
    )
    assert m["cost_source"] == "fifo"
    assert abs(m["cost_net"] - 40) < 0.001


def test_calc_blocks_below_cost_until_unlock():
    lines = [
        {
            "line_id": "L0",
            "bcode": "X",
            "qty": 1,
            "price": 10,
            "prices": {"PRICE1": 10},
            "costlast": 50,
        }
    ]
    blocked = calc_cart(lines, vat_mode="non_vat", atprice=1)
    assert blocked["blocked"] is True
    unlocked = calc_cart(
        lines,
        vat_mode="non_vat",
        atprice=1,
        below_cost_unlocked={"L0"},
    )
    assert unlocked["blocked"] is False


def test_vat_inclusive_totals():
    totals = bill_totals([Decimal("107")], vat_mode="inclusive")
    assert totals["aftertax"] == 107.0
    assert totals["tax"] == 7.0
    assert totals["beforetax"] == 100.0
    assert totals["taxic"] == "Y"


def test_billno_formats():
    from datetime import datetime

    when = datetime(2026, 12, 19)
    assert format_vat_billno("TR", 40, when) == "TR6912-040"
    assert format_vat_billno("3TD", 1, when) == "3TD6912-001"
    assert format_nonvat_billno("8K", 23656, when) == "8K69-0023656"
    assert format_nonvat_billno("32C", 1, when) == "32C69-0000001"


def test_cash_ui_renders():
    html = cash_page(user_name="Tester", branch="HQ", write_enabled=True, can_unlock=True)
    assert "ขายสด" in html
    assert "__MODE__" not in html or "cash" in html
    assert "สร้างรายการรอ" in html or "สต็อกไม่พอ" in html or "api/holds" in html


def test_credit_ui_renders():
    html = credit_page(user_name="Tester", branch="SYP", write_enabled=False)
    assert "ขายเชื่อ" in html
