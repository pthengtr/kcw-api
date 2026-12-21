"""Unit tests for counter-sale books, pricing, margin, calc."""

from __future__ import annotations

from decimal import Decimal

from src.counter_sale.books import get_book, list_books
from src.counter_sale.calc import bill_totals, calc_cart
from src.counter_sale.docno import format_nonvat_billno, format_vat_billno
from src.counter_sale.margin import evaluate_line_margin
from src.counter_sale.pricing import list_set_price_tiers, resolve_unit_price
from src.counter_sale.service import scrub_unauthorized_price_overrides
from src.counter_sale.ui_cash import page as cash_page
from src.counter_sale.ui_credit import page as credit_page


def test_hq_books_always_book_0():
    cash = list_books("HQ", sale_kind="cash")
    credit = list_books("HQ", sale_kind="credit")
    assert {b.bookno for b in cash} == {"0"}
    assert {b.bookno for b in credit} == {"0"}
    assert {b.prefix for b in cash} == {"TR", "0K"}
    assert {b.prefix for b in credit} == {"TD", "0C"}


def test_syp_books_always_book_3():
    cash = list_books("SYP", sale_kind="cash")
    credit = list_books("SYP", sale_kind="credit")
    assert {b.bookno for b in cash} == {"3"}
    assert {b.bookno for b in credit} == {"3"}
    assert {b.prefix for b in cash} == {"3TR", "3K"}
    assert {b.prefix for b in credit} == {"3TD", "3C"}


def test_syp_credit_books():
    vat = get_book("SYP", sale_kind="credit", vat_kind="vat")
    nv = get_book("SYP", sale_kind="credit", vat_kind="non_vat")
    assert vat is not None and vat.prefix == "3TD" and vat.bookno == "3"
    assert nv is not None and nv.prefix == "3C" and nv.bookno == "3"


def test_default_nonvat_cash_book_hq():
    book = get_book("HQ", sale_kind="cash", vat_kind="non_vat")
    assert book is not None
    assert book.bookno == "0"
    assert book.prefix == "0K"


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


def test_list_set_price_tiers_skips_empty():
    prices = {"PRICE1": 100, "PRICE2": 0, "PRICE3": None, "PRICE4": 80, "PRICE5": ""}
    tiers = list_set_price_tiers(prices)
    assert [(t, float(p)) for t, p in tiers] == [(1, 100.0), (4, 80.0)]


def test_line_atprice_overrides_cart_default():
    """Staff-picked PRICE tier on a line wins over cart ATPRICE; VAT still strips."""
    lines = [
        {
            "line_id": "L0",
            "bcode": "A",
            "qty": 1,
            "atprice": 3,
            "prices": {"PRICE1": 107, "PRICE2": 96.3, "PRICE3": 85.6},
            "isvat": "Y",
            "costlast": 1,
        }
    ]
    cart = calc_cart(lines, vat_mode="vat", atprice=1)
    assert cart["lines"][0]["price_tier"] == 3
    assert cart["lines"][0]["price"] == 80.0  # 85.6 / 1.07
    assert cart["lines"][0]["price_source"] == "price3"


def test_scrub_unauthorized_price_overrides():
    lines = [{"bcode": "A", "price": 50, "atprice": 2, "prices": {"PRICE1": 100}}]
    scrubbed = scrub_unauthorized_price_overrides(lines, allow_override=False)
    assert scrubbed[0]["price"] is None
    assert scrubbed[0]["atprice"] == 2
    kept = scrub_unauthorized_price_overrides(lines, allow_override=True)
    assert kept[0]["price"] == 50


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


def test_vat_strips_isvat_y_then_adds_7pct_on_full_beforetax():
    """ISVAT=Y catalog 107 → net 100; tax 7 on full before-tax."""
    lines = [
        {
            "line_id": "L0",
            "bcode": "A",
            "qty": 1,
            "prices": {"PRICE1": 107},
            "isvat": "Y",
            "costlast": 50,
        }
    ]
    cart = calc_cart(lines, vat_mode="vat", atprice=1)
    assert cart["lines"][0]["price"] == 100.0
    assert cart["totals"]["beforetax"] == 100.0
    assert cart["totals"]["tax"] == 7.0
    assert cart["totals"]["aftertax"] == 107.0
    assert cart["totals"]["taxic"] == "N"
    assert cart["totals"]["isvat"] == "Y"
    assert cart["vat_mode"] == "vat"


def test_vat_strip_keeps_precision_until_after_qty():
    """Inclusive 100 × 10 must stay 1,000.00 (not 1,000.02 from early Ex-VAT 2-dp)."""
    lines = [
        {
            "line_id": "L0",
            "bcode": "A",
            "qty": 10,
            "prices": {"PRICE1": 100},
            "isvat": "Y",
            "costlast": 1,
        }
    ]
    cart = calc_cart(lines, vat_mode="vat", atprice=1)
    assert cart["lines"][0]["price"] == 93.46  # 2-dp unit for SIDET/UI
    assert cart["lines"][0]["amount"] == 934.58  # round after × qty
    assert cart["totals"]["beforetax"] == 934.58
    assert cart["totals"]["tax"] == 65.42
    assert cart["totals"]["aftertax"] == 1000.0


def test_vat_bill_end_preserves_inclusive_sell_price():
    """Inclusive 130 × 1 must stay 130.00 (not 130.01 from before×7% re-add)."""
    lines = [
        {
            "line_id": "L0",
            "bcode": "22050139",
            "qty": 1,
            "prices": {"PRICE1": 130},
            "isvat": "Y",
            "costlast": 1,
        }
    ]
    cart = calc_cart(lines, vat_mode="vat", atprice=1)
    assert cart["lines"][0]["price"] == 121.5
    assert cart["lines"][0]["amount"] == 121.5
    assert cart["totals"]["beforetax"] == 121.5
    assert cart["totals"]["tax"] == 8.5
    assert cart["totals"]["aftertax"] == 130.0


def test_vat_mixed_isvat_still_taxes_full_beforetax():
    """ISVAT=Y strips; ISVAT=N as-is; 7% on sum of both nets."""
    lines = [
        {
            "line_id": "L0",
            "bcode": "A",
            "qty": 1,
            "prices": {"PRICE1": 107},
            "isvat": "Y",
            "costlast": 1,
        },
        {
            "line_id": "L1",
            "bcode": "B",
            "qty": 1,
            "prices": {"PRICE1": 50},
            "isvat": "N",
            "costlast": 1,
        },
    ]
    cart = calc_cart(lines, vat_mode="vat", atprice=1)
    assert cart["lines"][0]["price"] == 100.0
    assert cart["lines"][1]["price"] == 50.0
    assert cart["totals"]["beforetax"] == 150.0
    assert cart["totals"]["tax"] == 10.5
    assert cart["totals"]["aftertax"] == 160.5


def test_non_vat_takes_price_as_is_regardless_isvat():
    lines = [
        {
            "line_id": "L0",
            "bcode": "A",
            "qty": 1,
            "prices": {"PRICE1": 107},
            "isvat": "Y",
            "costlast": 1,
        }
    ]
    cart = calc_cart(lines, vat_mode="non_vat", atprice=1)
    assert cart["lines"][0]["price"] == 107.0
    assert cart["totals"]["tax"] == 0.0
    assert cart["totals"]["aftertax"] == 107.0
    assert cart["totals"]["isvat"] == "N"


def test_legacy_inclusive_maps_to_vat():
    totals = bill_totals([Decimal("100")], vat_mode="inclusive")
    assert totals["vat_mode"] == "vat"
    assert totals["tax"] == 7.0
    assert totals["aftertax"] == 107.0


def test_staff_override_not_double_stripped():
    lines = [
        {
            "line_id": "L0",
            "bcode": "A",
            "qty": 1,
            "price": 100,  # already net
            "prices": {"PRICE1": 107},
            "isvat": "Y",
            "costlast": 1,
        }
    ]
    cart = calc_cart(lines, vat_mode="vat", atprice=1)
    assert cart["lines"][0]["price"] == 100.0
    assert cart["totals"]["beforetax"] == 100.0


def test_billno_formats():
    from datetime import datetime

    when = datetime(2026, 12, 19)
    assert format_vat_billno("TR", 40, when) == "TR6912-040"
    assert format_vat_billno("3TD", 1, when) == "3TD6912-001"
    assert format_nonvat_billno("0K", 23656, when) == "0K69-0023656"
    assert format_nonvat_billno("3C", 1, when) == "3C69-0000001"


def test_cash_ui_renders():
    html = cash_page(user_name="Tester", branch="HQ", write_enabled=True, can_unlock=True)
    assert "ขายสด" in html
    assert 'value="vat"' in html
    assert "รวม VAT" not in html
    assert "แยก VAT" not in html
    assert "สร้างรายการรอ" in html or "สต็อกไม่พอ" in html or "api/holds" in html
    assert "เลือกระดับราคา" in html
    assert "price-btn" in html
    assert 'data-act="price"' in html
    assert "priceTiersFrom" in html
    assert "unitPickHtml" in html
    assert "applyLineUnit" in html
    assert "normalizeUi" in html
    assert "ยอดก่อน VAT" in html
    assert "VAT 7%" in html
    assert "ก่อน VAT" in html
    assert "unitPriceBtnHtml" in html
    assert "billTotalsSheetHtml" in html
    assert "fillBillTotals" in html
    assert 'id="btnProdSearch"' in html
    assert 'id="prodSearchSheet"' in html
    assert "สแกน / รหัสสินค้า แล้ว Enter" in html
    assert "product?q=" in html
    assert "prodSearchHitHtml" in html
    assert "เบอร์แท้" in html
    assert "เบอร์โรงงาน" in html
    # Optional customer (like credit) — walk-in stays PRICE1; scan never locked.
    assert "ลูกค้า (ไม่บังคับ)" in html
    assert 'id="custQ"' in html
    assert 'id="custClear"' in html
    assert 'class="ghost hidden" id="custClear"' in html
    assert "function applyCustomerPricing" in html
    assert "function saleAtprice" in html
    assert "state.customer?.acctno" in html
    assert "ขายสดได้ตามปกติ" in html
    assert "มีสินค้าในตะกร้า — ยืนยันเปลี่ยนลูกค้า" in html
    assert "ระดับราคาจะอัปเดตตามลูกค้าคนใหม่" in html
    assert 'id="tenderCust"' in html
    assert "$(\"scan\").disabled" not in html
    # Confirm without prior draft; green OK buttons must keep white label text.
    assert 'draft_id: state.draftId || ""' in html
    assert "button.ok,.btn.ok{background:var(--green);color:#fff}" in html
    assert 'id="tenderConfirm">ยืนยันขาย</button>' in html


def test_credit_ui_renders():
    html = credit_page(user_name="Tester", branch="SYP", write_enabled=False)
    assert "ขายเชื่อ" in html
    assert 'value="vat"' in html
    assert "รวม VAT" not in html
    assert "เลือกระดับราคา" in html
    assert "price-btn" in html
    assert "unitPickHtml" in html
    assert "Dry Run" in html
    assert "ยอดก่อน VAT" in html
    assert "VAT 7%" in html
    assert "unitPriceBtnHtml" in html
    assert "billTotalsSheetHtml" in html
    assert 'id="btnProdSearch"' in html
    assert 'id="prodSearchSheet"' in html
    assert "สแกน / รหัสสินค้า แล้ว Enter" in html
    assert "product?q=" in html
    assert "prodSearchHitHtml" in html
    assert "เบอร์แท้" in html
    assert "เบอร์โรงงาน" in html
    assert "function creditBlocked" in html
    assert "c.credit_blocked" in html
    assert "งดให้เครดิต" in html
    assert "ไม่สามารถยืนยันขายเชื่อได้" in html
    # Change-customer control must use .hidden (show()) — not HTML hidden attr.
    assert 'id="custClear"' in html
    assert "เปลี่ยนลูกค้า" in html
    assert 'class="ghost hidden" id="custClear"' in html
    assert 'id="custClear" hidden' not in html
    assert "function applyCustomerPricing" in html
    assert "มีสินค้าในตะกร้า — ยืนยันเปลี่ยนลูกค้า" in html
    assert "ระดับราคาและสถานะเครดิตจะอัปเดตตามลูกค้าคนใหม่" in html
    assert 'draft_id: state.draftId || ""' in html
    assert "button.ok,.btn.ok{background:var(--green);color:#fff}" in html
    assert 'id="confOk">บันทึกบิล</button>' in html


def test_post_body_accepts_null_draft_id():
    """Confirm sale must work without saving a draft first (JS sends null)."""
    from app.routers.counter_sale import PostBody

    body = PostBody.model_validate(
        {
            "vat_mode": "non_vat",
            "draft_id": None,
            "idempotency_key": None,
            "bookno": None,
            "prefix": None,
            "lines": [],
        }
    )
    assert body.draft_id == ""
    assert body.idempotency_key == ""
    assert body.bookno == ""
    assert body.prefix == ""


def test_search_products_reuses_parts9_explorer(monkeypatch):
    """POS product?q= delegates to PARTS9 explorer search (tokenized Fb 135 etc.)."""
    from src.counter_sale import parts9 as p9

    captured: dict = {}

    def fake_explorer(raw, *, site, include_skip=False, shop_only=True, limit=50, **_kw):
        captured["raw"] = raw
        captured["site"] = site
        captured["shop_only"] = shop_only
        captured["include_skip"] = include_skip
        captured["limit"] = limit
        return (
            [
                {
                    "bcode": "02050135",
                    "descr": "FILTER FB135",
                    "pcode": "FB135",
                    "mcode": "FB-135",
                    "brand": "FB",
                    "model": "135",
                    "location": "A-1",
                    "location1": "A-1",
                    "location2": "",
                    "ui1": "ชิ้น",
                    "ui2": "",
                    "mtp2": 1,
                    "qtyoh2": 12,
                    "prices": {"PRICE1": 100.0, "PRICE2": 90.0},
                }
            ],
            None,
        )

    monkeypatch.setattr(p9, "lookup_product", lambda *_a, **_k: None)
    monkeypatch.setattr(
        "src.parts9_explorer.search.search_products",
        fake_explorer,
    )
    hits = p9.search_products("SYP", "Fb 135")
    assert captured["raw"] == "Fb 135"
    assert captured["site"] == "syp"
    assert captured["shop_only"] is True
    assert captured["include_skip"] is True
    assert len(hits) == 1
    assert hits[0]["bcode"] == "02050135"
    assert hits[0]["brand"] == "FB"
    assert hits[0]["model"] == "135"
    assert hits[0]["pcode"] == "FB135"
    assert hits[0]["mcode"] == "FB-135"
    assert hits[0]["location"] == "A-1"
    assert hits[0]["prices"]["PRICE2"] == 90.0


def test_cash_ui_scan_miss_opens_prod_search():
    """Scan Enter on a non-BCODE query (Fb 135) should open the PARTS9 search popup."""
    html = cash_page(user_name="Tester", branch="HQ", write_enabled=False)
    assert "openProdSearch(code)" in html
    assert "e.status === 404" in html
    assert "100dvh" in html


def test_credit_ui_scan_miss_opens_prod_search():
    html = credit_page(user_name="Tester", branch="SYP", write_enabled=False)
    assert "openProdSearch(code)" in html
    assert "e.status === 404" in html


def test_normalize_ui_strips_star_for_compare():
    from src.counter_sale.units import line_mtp, normalize_ui, ui_eq

    assert normalize_ui("ลัง*") == "ลัง"
    assert normalize_ui("*กล่อง") == "กล่อง"
    assert ui_eq("ลัง*", "ลัง")
    product = {"UI1": "หน่วย", "UI2": "ลัง*", "MTP2": 12}
    assert line_mtp("ลัง", product) == 12
    assert line_mtp("ลัง*", product) == 12
    assert line_mtp("หน่วย", product) == 1


def test_pack_price_uses_pricem_and_mtp_stock():
    lines = [
        {
            "line_id": "L0",
            "bcode": "A",
            "qty": 2,
            "ui": "ลัง",
            "ui1": "หน่วย",
            "ui2": "ลัง*",
            "mtp2": 10,
            "prices": {"PRICE1": 10, "PRICEM1": 95},
            "isvat": "N",
            "costlast": 5,
        }
    ]
    cart = calc_cart(lines, vat_mode="non_vat", atprice=1)
    row = cart["lines"][0]
    assert row["use_pack"] is True
    assert row["mtp"] == 10
    assert row["stock_qty"] == 20
    assert row["price"] == 95.0
    assert row["amount"] == 190.0
    assert row["price_source"] == "pricem1"


def test_dry_run_post_when_write_disabled(monkeypatch):
    from src.counter_sale import service as svc

    monkeypatch.setattr(
        svc,
        "lookup_product",
        lambda _branch, _bcode: {
            "bcode": "A1",
            "descr": "test",
            "ui": "หน่วย",
            "ui1": "หน่วย",
            "ui2": "ลัง",
            "mtp2": 10,
            "prices": {"PRICE1": 10, "PRICEM1": 90},
            "isvat": "N",
            "costlast": 1,
            "qtyoh2": 100,
        },
    )
    result = svc.post_payload(
        "HQ",
        sale_kind="cash",
        vat_mode="non_vat",
        bookno="0",
        prefix="0K",
        acctno="000",
        acctname="เงินสด",
        operator="Tester",
        lines=[{"bcode": "A1", "qty": 1, "ui": "ลัง", "ui1": "หน่วย", "ui2": "ลัง", "mtp2": 10,
                "prices": {"PRICE1": 10, "PRICEM1": 90}, "isvat": "N", "costlast": 1}],
        write_enabled=False,
        allow_price_override=True,
    )
    assert result["dry_run"] is True
    assert result["billno"] is None
    assert result["lines"][0]["mtp"] == 10
    assert result["lines"][0]["stock_qty"] == 10
    assert result["aftertax"] == 90.0


def test_customer_credit_blocked_from_parts9_markers():
    from src.counter_sale.parts9 import customer_credit_blocked

    assert customer_credit_blocked("ร้าน A ***งดให้เครดิต***") is True
    assert customer_credit_blocked("ร้าน B", "งดเครดิต จนกว่าจะเคลียร์หนี้") is True
    assert customer_credit_blocked("***งด*** ร้าน C") is True
    assert customer_credit_blocked("ร้านปกติ") is False
    assert customer_credit_blocked("ร้านปกติ", "ลูกค้าประจำ") is False


def test_credit_post_rejects_credit_blocked_customer(monkeypatch):
    from src.counter_sale import service as svc
    from src.counter_sale.errors import CounterSaleError

    monkeypatch.setattr(
        svc,
        "get_customer",
        lambda _branch, _acct: {
            "acctno": "C001",
            "acctname": "ลูกค้า ***งดให้เครดิต***",
            "atprice": 1,
            "credit_blocked": True,
        },
    )
    monkeypatch.setattr(
        svc,
        "lookup_product",
        lambda *_a, **_k: {
            "bcode": "A1",
            "descr": "test",
            "ui": "หน่วย",
            "ui1": "หน่วย",
            "ui2": "",
            "mtp2": 1,
            "prices": {"PRICE1": 100},
            "isvat": "N",
            "costlast": 10,
            "qtyoh2": 50,
        },
    )
    try:
        svc.post_payload(
            "HQ",
            sale_kind="credit",
            vat_mode="non_vat",
            bookno="0",
            prefix="0C",
            acctno="C001",
            acctname="ลูกค้า ***งดให้เครดิต***",
            operator="Tester",
            lines=[{"bcode": "A1", "qty": 1, "prices": {"PRICE1": 100}, "isvat": "N", "costlast": 10}],
            write_enabled=False,
            allow_price_override=True,
        )
        raise AssertionError("expected CounterSaleError")
    except CounterSaleError as exc:
        assert exc.code == "credit_blocked"
        assert "งดให้เครดิต" in exc.message


def test_cash_post_allows_credit_blocked_customer_name(monkeypatch):
    """ขายสด must still work even if the walk-in name text mentions งดเครดิต."""
    from src.counter_sale import service as svc

    monkeypatch.setattr(
        svc,
        "lookup_product",
        lambda *_a, **_k: {
            "bcode": "A1",
            "descr": "test",
            "ui": "หน่วย",
            "ui1": "หน่วย",
            "ui2": "",
            "mtp2": 1,
            "prices": {"PRICE1": 100},
            "isvat": "N",
            "costlast": 10,
            "qtyoh2": 50,
        },
    )
    result = svc.post_payload(
        "HQ",
        sale_kind="cash",
        vat_mode="non_vat",
        bookno="0",
        prefix="0K",
        acctno="000",
        acctname="ลูกค้า ***งดให้เครดิต***",
        operator="Tester",
        lines=[{"bcode": "A1", "qty": 1, "prices": {"PRICE1": 100}, "isvat": "N", "costlast": 10}],
        write_enabled=False,
        allow_price_override=True,
    )
    assert result["dry_run"] is True
    assert result["aftertax"] == 100.0


def test_cash_post_with_customer_uses_atprice_and_allows_credit_hold(monkeypatch):
    """Optional cash customer: ATPRICE tier + credit-hold still allowed; acct saved."""
    from src.counter_sale import service as svc

    monkeypatch.setattr(
        svc,
        "get_customer",
        lambda *_a, **_k: {
            "acctno": "C009",
            "acctname": "ร้าน ***งดให้เครดิต***",
            "atprice": 2,
            "credit_blocked": True,
        },
    )
    monkeypatch.setattr(
        svc,
        "lookup_product",
        lambda *_a, **_k: {
            "bcode": "A1",
            "descr": "test",
            "ui": "หน่วย",
            "ui1": "หน่วย",
            "ui2": "",
            "mtp2": 1,
            "prices": {"PRICE1": 100, "PRICE2": 80},
            "isvat": "N",
            "costlast": 10,
            "qtyoh2": 50,
        },
    )
    result = svc.post_payload(
        "SYP",
        sale_kind="cash",
        vat_mode="vat",
        bookno="3",
        prefix="3TR",
        acctno="C009",
        acctname="ร้าน ***งดให้เครดิต***",
        operator="Tester",
        lines=[
            {
                "bcode": "A1",
                "qty": 1,
                "prices": {"PRICE1": 100, "PRICE2": 80},
                "isvat": "Y",
                "costlast": 10,
            }
        ],
        atprice=2,
        write_enabled=False,
        allow_price_override=True,
    )
    assert result["dry_run"] is True
    assert result["acctno"] == "C009"
    assert result["acctname"] == "ร้าน ***งดให้เครดิต***"
    # Catalog ISVAT=Y PRICE2=80 inclusive → aftertax stays 80; unit net ≈ 74.77.
    assert result["aftertax"] == 80.0
    assert result["lines"][0]["price"] == 74.77
