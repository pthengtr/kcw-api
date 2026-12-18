"""HQ receive key-in page: bill-style entry (inc/ex/Non-VAT, discounts, rounding)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from unittest.mock import patch

from app.hq_receive_app import app
from src.hq_receive import db, db_v2, service
from src.hq_receive.calc import compute_totals
from src.hq_receive.config import HqReceiveSettings
from src.hq_receive.guards import HqReceiveError
from src.hq_receive.service import calc_payload, create_draft
from src.hq_receive.writers.receive_pimas import plan_receive
from src.stock_check.auth import mint_access_token


def _line(**kw):
    return {"bcode": "A1", "bill_qty": 1, "received_qty": 1, "status": "ok", **kw}


def test_chalit_bill_inclusive_ten_percent():
    # ยอดสินค้า 765 รวม VAT ส่วนลด 10% → ก่อน VAT 643.46 / VAT 45.04 / สุทธิ 688.50
    out = calc_payload({
        "vat_mode": "inclusive", "header_discount_type": "pct", "header_discount_value": 10,
        "lines": [_line(bill_qty=5, received_qty=5, bill_price=153)],
    })
    assert out["subtotal_bill"] == 765.0
    assert out["discount_bill"] == 76.5
    assert out["beforetax"] == 643.46
    assert out["vat"] == 45.04
    assert out["net"] == 688.5
    assert out["beforetax"] + out["vat"] == out["net"]
    # PIMAS identity: SUM(PIDET.AMOUNT) - DISCOUNT = BEFORETAX
    totals = compute_totals(
        [_line(bill_qty=5, received_qty=5, bill_price=153)],
        {"vat_mode": "inclusive", "header_discount_type": "pct", "header_discount_value": 10},
    )
    amounts = sum(ln["amount"] for ln in totals["lines"])
    assert round(amounts - totals["discount"], 2) == totals["beforetax"] == 643.46


def test_inclusive_baht_discount_matches_percent():
    pct = calc_payload({"vat_mode": "inclusive", "header_discount_type": "pct",
                        "header_discount_value": 10, "lines": [_line(bill_qty=5, received_qty=5, bill_price=153)]})
    baht = calc_payload({"vat_mode": "inclusive", "header_discount_type": "baht",
                         "header_discount_value": 76.5, "lines": [_line(bill_qty=5, received_qty=5, bill_price=153)]})
    for key in ("beforetax", "vat", "net"):
        assert pct[key] == baht[key]


def test_exclusive_bill_line_and_header_discounts():
    out = calc_payload({
        "vat_mode": "exclusive", "header_discount_type": "pct", "header_discount_value": 5,
        "lines": [_line(bill_qty=3, received_qty=3, bill_price=100,
                        line_discount_type="baht", line_discount_value=10)],
    })
    assert out["lines"][0]["line_total"] == 290.0
    assert out["subtotal_bill"] == 290.0
    assert out["discount_bill"] == 14.5
    assert out["beforetax"] == 275.5
    assert out["vat"] == 19.29
    assert out["net"] == 294.79
    assert out["lines"][0]["unit_cost_4dp"] == 91.8333


def test_non_vat_doc_never_adds_vat_even_with_price_basis():
    out = calc_payload({
        "doc_type": "non_vat", "vat_mode": "inclusive",
        "lines": [_line(bill_qty=2, received_qty=2, bill_price=50.5)],
    })
    assert out["vat_mode"] == "non_vat"
    assert out["vat"] == 0.0
    assert out["beforetax"] == out["net"] == 101.0
    assert out["lines"][0]["unit_cost_4dp"] == 50.5


def test_line_percent_discount_price_or_total_entry_agree():
    by_price = calc_payload({"vat_mode": "inclusive", "lines": [_line(
        bill_qty=10, received_qty=10, bill_price=10, line_discount_type="pct", line_discount_value=10)]})
    by_total = calc_payload({"vat_mode": "inclusive", "lines": [_line(
        bill_qty=10, received_qty=10, entry_mode="total", line_total=90,
        line_discount_type="pct", line_discount_value=10)]})
    assert by_price["lines"][0]["line_total"] == by_total["lines"][0]["line_total"] == 90.0
    assert by_total["lines"][0]["bill_price"] == pytest.approx(10.0)
    assert by_price["net"] == by_total["net"] == 90.0
    assert by_price["lines"][0]["unit_cost_4dp"] == by_total["lines"][0]["unit_cost_4dp"]


def test_unit_cost_not_divisible_keeps_document_exact():
    # 1000 inc-VAT for 3 pcs: unit cost 311.5265 (4dp), document total stays 1000.00
    out = calc_payload({"vat_mode": "inclusive", "lines": [
        _line(bill_qty=3, received_qty=3, entry_mode="total", line_total=1000)]})
    assert out["lines"][0]["unit_cost_4dp"] == 311.5265
    assert (out["beforetax"], out["vat"], out["net"]) == (934.58, 65.42, 1000.0)


def test_pack_unit_converts_stock_and_primary_unit_cost():
    # 21050343-style: 2 ลัง × MTP 10, 500 บาท/ลัง exclusive → stock 20, ทุน/หน่วย 50
    out = calc_payload({
        "vat_mode": "exclusive",
        "lines": [_line(
            bcode="21050343", bill_qty=2, received_qty=2, bill_price=500,
            ui="ลัง", ui1="หน่วย", ui2="ลัง", mtp2=10, mtp=10,
        )],
    })
    ln = out["lines"][0]
    assert ln["mtp"] == 10
    assert ln["stock_qty"] == 20
    assert ln["unit_cost_4dp"] == 50.0
    assert out["beforetax"] == 1000.0
    assert out["vat"] == 70.0
    assert out["net"] == 1070.0


def test_icmas_purchase_costs_vat_inclusive_ticket_case():
    """22010026-style: 5,100 inc-VAT → COSTLAST 4766.3551, COSTNET 5100, COSTSET1=5100."""
    from datetime import datetime

    from src.hq_receive.calc import icmas_purchase_costs

    costs = icmas_purchase_costs(
        unit_cost=4766.3551,
        bill_price=5100.0,
        mtp=1,
        vat_mode="inclusive",
        billdate=datetime(2026, 12, 18),
    )
    assert costs["costlast"] == 4766.3551
    assert costs["costnet"] == 5100.0
    assert costs["costset1"] == 5100.0  # bill basis (inc-VAT), native PRICE/COSTNET
    assert costs["datelast"] == datetime(2026, 12, 18)

    # Missing bill_price on inclusive VAT → COSTSET1 falls back to COSTNET.
    no_price = icmas_purchase_costs(unit_cost=4766.3551, vat_mode="inclusive")
    assert no_price["costset1"] == 5100.0


def test_icmas_purchase_costs_free_blend_keeps_costset1_at_bill_price():
    """Same-SKU free: COSTLAST blends; COSTSET1 stays at pre-blend bill unit (inc-VAT)."""
    from src.hq_receive.calc import icmas_purchase_costs

    # 23+1 at 1661.75 inc-VAT → unit 64.7099; bill_price ≈ 72.25 inc before free.
    costs = icmas_purchase_costs(
        unit_cost=64.7099,
        bill_price=72.25,
        mtp=1,
        vat_mode="inclusive",
    )
    assert costs["costlast"] == 64.7099
    assert costs["costnet"] == 69.24  # 64.7099 * 1.07 → 2dp
    assert costs["costset1"] == 72.25  # keyed bill unit, not blended / not stripped


def test_icmas_purchase_costs_non_vat_and_pack():
    from src.hq_receive.calc import icmas_purchase_costs

    costs = icmas_purchase_costs(
        unit_cost=50.0, bill_price=500.0, mtp=10, vat_mode="non_vat"
    )
    assert costs == {"costlast": 50.0, "costnet": 50.0, "costset1": 50.0}


def test_enrich_lines_keeps_parts9_unit_name(monkeypatch):
    """PARTS9 UI1='หน่วย' must surface as-is; pack UI2 must not overwrite UI1."""
    from src.hq_receive import service as svc

    monkeypatch.setattr(
        "src.hq_po.iclow_read.fetch_sheet_products",
        lambda _codes: {
            "A1": {"ui": "หน่วย", "ui2": "ลัง", "mtp2": 10, "qtyoh2": 38},
            "B2": {"ui": "ชุด", "ui2": "", "mtp2": 1, "qtyoh2": 0},
        },
    )
    rows = svc._enrich_lines_with_packs([
        {"bcode": "A1", "ui": "ลัง", "mtp": 10},
        {"bcode": "B2", "ui": ""},
        {"bcode": "C3", "ui": "กล่อง"},  # unknown to PARTS9 — keep keyed ui, no invented name
    ])
    assert rows[0]["ui1"] == "หน่วย" and rows[0]["ui2"] == "ลัง" and rows[0]["mtp2"] == 10
    assert rows[0]["ui"] == "ลัง"  # chosen pack kept
    assert rows[0]["qtyoh2"] == 38
    assert rows[1]["ui1"] == "ชุด" and rows[1]["ui"] == "ชุด"
    assert rows[1]["qtyoh2"] == 0  # real zero on-hand, not missing
    assert rows[2]["ui"] == "กล่อง" and "ui1" not in rows[2]
    assert "qtyoh2" not in rows[2]  # unknown product — no invented 0


def test_pack_unit_inclusive_free_blends_over_primary_stock():
    # 1 ลัง + same-SKU free counted in received: bill 1, free 0, received 1, mtp 10
    # 1070 inc-VAT / 1.07 / 10 = 100 per หน่วย
    out = calc_payload({
        "vat_mode": "inclusive",
        "lines": [_line(
            bill_qty=1, received_qty=1, bill_price=1070,
            ui="ลัง", mtp=10,
        )],
    })
    assert out["lines"][0]["stock_qty"] == 10
    assert out["lines"][0]["unit_cost_4dp"] == 100.0
    assert out["net"] == 1070.0


def test_rounding_adjust_only_within_satang_limit():
    base = {"vat_mode": "inclusive", "header_discount_type": "pct", "header_discount_value": 10,
            "lines": [_line(bill_qty=5, received_qty=5, bill_price=153)]}
    off = calc_payload({**base, "bill_net": 688.51})
    assert off["net"] == 688.5 and off["bill_net_diff"] == 0.01 and off["net_adjust"] == 0.0
    fixed = calc_payload({**base, "bill_net": 688.51, "accept_rounding": True})
    assert fixed["net"] == 688.51 and fixed["net_adjust"] == 0.01
    assert round(fixed["beforetax"] + fixed["vat"], 2) == fixed["net"]
    # Within 1.00 baht (e.g. D-O-261200473-style 0.30 satang gap)
    mid = calc_payload({**base, "bill_net": 688.80, "accept_rounding": True})
    assert mid["net"] == 688.80 and mid["net_adjust"] == 0.30
    assert round(mid["beforetax"] + mid["vat"], 2) == mid["net"]
    # Exactly at the 1.00 limit
    at_limit = calc_payload({**base, "bill_net": 689.50, "accept_rounding": True})
    assert at_limit["net"] == 689.50 and at_limit["net_adjust"] == 1.00
    # Over 1.00 still blocked
    far = calc_payload({**base, "bill_net": 700.0, "accept_rounding": True})
    assert far["net"] == 688.5 and far["net_adjust"] == 0.0 and far["bill_net_diff"] == 11.5
    over = calc_payload({**base, "bill_net": 689.51, "accept_rounding": True})
    assert over["net"] == 688.5 and over["net_adjust"] == 0.0 and over["bill_net_diff"] == 1.01


def test_legacy_lines_still_follow_seven_tyi_totals():
    lines = [{"bcode": "X", "bill_qty": 13, "received_qty": 13, "entry_total_inc_vat": 10000.0}]
    assert compute_totals(lines, {"vat_mode": "inclusive"})["net"] == 10000.0


def _draft(payload):
    captured = {}

    def _create(body):
        captured.update(body)
        return body

    with patch("src.hq_receive.service.db.create_receipt", side_effect=_create):
        create_draft({"vendor_acctno": "V1", **payload}, actor="Tester")
    return captured


@pytest.mark.parametrize("payload", [
    {"vat_mode": "inclusive", "header_discount_type": "pct", "header_discount_value": 10,
     "lines": [_line(bill_qty=5, received_qty=5, bill_price=153)]},
    {"vat_mode": "exclusive", "header_discount_type": "baht", "header_discount_value": 12.34,
     "lines": [_line(bill_qty=3, received_qty=3, bill_price=99.99, line_discount_type="pct", line_discount_value=7.5),
               _line(bcode="B2", bill_qty=7, received_qty=7, entry_mode="total", line_total=123.45)]},
    {"doc_type": "non_vat", "vat_mode": "inclusive",
     "lines": [_line(bill_qty=4, received_qty=4, bill_price=12.5)]},
])
def test_saved_and_posted_totals_equal_keyed_totals(payload):
    keyed = calc_payload(payload)
    saved = _draft({**payload, "bill_net": keyed["net"]})
    assert saved["net"] == keyed["net"]
    assert saved["vat"] == keyed["vat"]
    assert saved["bill_net"] == keyed["net"]
    plan = plan_receive(saved)
    assert plan["aftertax"] == keyed["net"]
    assert plan["beforetax"] == keyed["beforetax"]
    assert plan["tax"] == keyed["vat"]
    assert round(plan["beforetax"] + plan["tax"], 2) == plan["aftertax"]


def test_posting_uses_rounding_adjusted_net_and_blocks_mismatch():
    payload = {"vat_mode": "inclusive", "header_discount_type": "pct", "header_discount_value": 10,
               "lines": [_line(bill_qty=5, received_qty=5, bill_price=153)]}
    saved = _draft({**payload, "bill_net": 688.51, "accept_rounding": True})
    assert saved["net_adjust"] == 0.01 and saved["net"] == 688.51
    plan = plan_receive(saved)
    assert plan["aftertax"] == 688.51
    assert round(plan["beforetax"] + plan["tax"], 2) == 688.51

    unadjusted = _draft({**payload, "bill_net": 688.51})
    with pytest.raises(HqReceiveError) as exc:
        plan_receive(unadjusted)
    assert exc.value.code == "bill_net_mismatch"


CASCADE = [{"type": "pct", "value": 15}, {"type": "pct", "value": 2.73}]


def _cascade_lines():
    return [_line(bill_qty=1, received_qty=1, bill_price=759.50)]


def test_cascading_header_discounts_c261229659():
    # C261229659: 759.50 less 15% then 2.73% of the remainder -> 131.55 / 627.95
    out = calc_payload({"vat_mode": "exclusive", "header_discounts": CASCADE, "lines": _cascade_lines()})
    assert out["subtotal_bill"] == 759.5
    assert out["discount_steps"] == [113.93, 17.62]
    assert out["discount_bill"] == 131.55
    assert out["beforetax"] == 627.95
    assert out["vat"] == 43.96
    assert out["net"] == 671.91


def test_cascading_discounts_inclusive_non_vat_and_mixed_types():
    inc = calc_payload({"vat_mode": "inclusive", "header_discounts": CASCADE, "lines": _cascade_lines()})
    assert inc["discount_bill"] == 131.55 and inc["net"] == 627.95
    assert round(inc["beforetax"] + inc["vat"], 2) == 627.95
    nv = calc_payload({"doc_type": "non_vat", "vat_mode": "inclusive",
                       "header_discounts": CASCADE, "lines": _cascade_lines()})
    assert nv["net"] == 627.95 and nv["vat"] == 0
    mixed = calc_payload({"vat_mode": "exclusive", "lines": _cascade_lines(),
                          "header_discounts": [{"type": "baht", "value": 59.5}, {"type": "pct", "value": 10}]})
    assert mixed["discount_steps"] == [59.5, 70.0] and mixed["beforetax"] == 630.0


def test_single_discount_unchanged_without_chain():
    one = calc_payload({"vat_mode": "exclusive", "header_discount_type": "pct",
                        "header_discount_value": 15, "lines": _cascade_lines()})
    assert one["discount_steps"] == [113.93] and one["beforetax"] == 645.57


def test_cascading_discounts_saved_and_posted_match_keyed():
    payload = {"vat_mode": "inclusive", "header_discounts": CASCADE, "lines": _cascade_lines()}
    keyed = calc_payload(payload)
    saved = _draft({**payload, "bill_net": 627.95})
    assert saved["header_discounts"] == CASCADE
    assert saved["header_discount_type"] == "pct" and saved["header_discount_value"] == 15
    assert saved["net"] == keyed["net"] == 627.95
    plan = plan_receive(saved)
    assert plan["aftertax"] == 627.95
    assert round(plan["beforetax"] + plan["tax"], 2) == 627.95
    assert plan["beforetax"] == keyed["beforetax"]


def test_remember_vendor_vat_keeps_credit_days():
    with patch.object(db_v2, "_use_memory", return_value=True):
        db_v2.save_vendor_pref({"vendor_acctno": "V9", "default_vat_mode": "inclusive", "default_credit_days": 30})
        service._remember_vendor_vat({"vendor_acctno": "V9", "doc_type": "tax_invoice", "vat_mode": "exclusive"}, actor="T")
        pref = db_v2.get_vendor_pref("V9")
        assert pref["default_vat_mode"] == "exclusive" and pref["default_credit_days"] == 30
        service._remember_vendor_vat({"vendor_acctno": "V9", "doc_type": "non_vat", "vat_mode": "inclusive"}, actor="T")
        assert db_v2.get_vendor_pref("V9")["default_vat_mode"] == "non_vat"


def test_calc_endpoint_and_page_markup(monkeypatch):
    secret = "test-secret-for-hq-receive-calc-32b"
    settings = HqReceiveSettings(hq_receive_enabled=True, hq_receive_token_secret=secret)
    monkeypatch.setattr("app.routers.hq_receive._settings", lambda: settings)
    monkeypatch.setattr("app.routers.hq_receive._client_ip", lambda req: "203.0.113.10")
    token = mint_access_token(secret=secret, line_user_id="U1", display_name="Somchai",
                              branch="HQ", ttl_seconds=3600, app="kcw-hq-receive")
    client = TestClient(app)
    with patch("src.staff_shell.access_log.log_service_access"):
        page = client.get(f"/hq-receive/?t={token}")
    assert page.status_code == 200
    html = page.text
    assert "Somchai" in html and 'id="receiver"' not in html
    for needle in ("บิล VAT", "บิลรอใบกำกับภาษี", "บิลไม่มี VAT", "รวม VAT", "ไม่รวม VAT", "DD/MM/YYYY",
                   "ยอดสุทธิตามบิลบริษัท", "ไปพิมพ์บาร์โค้ด", "ราคา/หน่วย",
                   "มีใบกำกับภาษีครบ", "รับของก่อน", "บิลไม่มีภาษีมูลค่าเพิ่ม",
                   "validateVendorBillHeader", "field-invalid", "vendorBillnoErr",
                   "กรุณากรอกเลขที่บิลเจ้าหนี้", "กรุณากรอกวันที่บิล", "กรุณากรอกเลขที่ใบส่งของ",
                   "unitPickHtml", "setLineUnit", "mtpForUi", "unit-pick",
                   "Never invent names", "packFields"):
        assert needle in html
    # PARTS9 unit names only — do not invent ชิ้น when the card says หน่วย / is blank.
    assert "pack.ui1 || p.ui || 'ชิ้น'" not in html
    assert "|| 'ชิ้น'" not in html.split("function lineFromProduct")[1].split("function addDraftLine")[0]
    assert "#8B632F" in html
    res = client.post("/hq-receive/api/calc", json={
        "vat_mode": "inclusive", "header_discount_type": "pct", "header_discount_value": 10,
        "bill_net": 688.5,
        "lines": [{"bcode": "A1", "bill_qty": 5, "received_qty": 5, "bill_price": 153}],
    })
    assert res.status_code == 200
    body = res.json()
    assert (body["beforetax"], body["vat"], body["net"], body["bill_net_diff"]) == (643.46, 45.04, 688.5, 0.0)


def test_credit_note_does_not_double_deduct_line_discount():
    from src.hq_receive.rules import credit_note_lines

    saved = _draft({
        "vat_mode": "exclusive",
        "lines": [_line(bill_qty=10, received_qty=9, bill_price=100, line_discount_type="pct",
                        line_discount_value=10, variance_action="credit_note")],
    })
    # 10 x 100 less 10% = 900 -> unit cost 90; one short piece credits 90, not 80.
    cn = credit_note_lines(saved)
    assert len(cn) == 1 and cn[0]["qty"] == 1
    assert cn[0]["amount"] == 90.0


def test_multi_step_line_discount_is_cascading_not_summed():
    # 2,000 less 1+0.50% -> 1,980.00 -> 1,970.10 (not 1.5% = 1,970.00)
    out = calc_payload({
        "vat_mode": "exclusive",
        "lines": [_line(bill_price=2000, line_discount_type="pct", line_discount_value="1+0.50")],
    })
    assert out["lines"][0]["line_total"] == 1970.1
    assert out["lines"][0]["line_discount_amount"] == 29.9
    # same result when keyed by the printed line total
    out = calc_payload({
        "vat_mode": "exclusive",
        "lines": [_line(entry_mode="total", line_total=1970.10,
                        line_discount_type="pct", line_discount_value="1+0.50")],
    })
    assert out["lines"][0]["line_discount_amount"] == 29.9
    assert out["lines"][0]["bill_price"] == pytest.approx(2000.0, abs=0.01)
    three = calc_payload({
        "vat_mode": "exclusive",
        "lines": [_line(bill_price=1000, line_discount_type="pct", line_discount_value="10+5+2")],
    })
    assert three["lines"][0]["line_total"] == 837.9  # 900 -> 855 -> 837.90


def test_multi_step_line_discount_is_saved_as_keyed():
    saved = _draft({
        "vat_mode": "exclusive",
        "lines": [_line(bill_price=2000, line_discount_type="pct", line_discount_value="1+0.50")],
    })
    ln = saved["lines"][0]
    assert ln["line_discount_text"] == "1+0.50"
    assert ln["line_discount_value"] == pytest.approx(1.495)
    assert ln["entry_total_ex_vat"] == 1970.1
    # plain single discounts stay as before (no text column needed)
    plain = _draft({
        "vat_mode": "exclusive",
        "lines": [_line(bill_price=100, line_discount_type="pct", line_discount_value=10)],
    })
    assert "line_discount_text" not in plain["lines"][0]
    assert plain["lines"][0]["line_discount_value"] == 10
