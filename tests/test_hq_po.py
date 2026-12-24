import shutil
import subprocess
from datetime import date, datetime, timedelta, timezone

from src.handlers.hq_po_entry import is_hq_po_command
from src.handlers.services_menu import handle_services_menu, services_menu_handlers_match
from src.hq_po.docno import make_docno
from src.hq_po.group import group_by_vendor, sort_products
from src.hq_po.guards import (
    HqPoError,
    can_revert_row,
    can_stamp_row,
    skip_already_open,
    chosen_pack,
    plan_cancel,
    plan_confirm,
    plan_created,
    receive_view,
    release_badge,
)
from src.hq_po.insight import ai_recommendation, annotate_iclow_items, insight_only_lines
from src.hq_po.stock import parts9_order_qty
from src.hq_po.ui import page

import pytest


@pytest.fixture(autouse=True)
def _no_live_extra_drafts(monkeypatch):
    # Never read the real shared waiting_extra_drafts table from unit tests.
    monkeypatch.setattr("src.hq_po.db.list_extra_waiting_drafts", lambda _client: [])


def test_product_insight_payload_uses_the_selected_site(monkeypatch):
    from src.hq_po.service import product_insight_payload

    seen = {}

    def fake(site, bcode):
        seen["site"] = site
        seen["bcode"] = bcode
        return {"status": "ready", "summary": "ok", "insight": {"demand_hint": "ขายสม่ำเสมอ"}}

    monkeypatch.setattr("src.parts9_explorer.insights.lookup_insight", fake)
    monkeypatch.setattr("src.hq_po.service.thumb_url", lambda code: "")
    payload = product_insight_payload("12054177", "SYP")
    assert seen == {"site": "syp", "bcode": "12054177"}
    assert payload["site"] == "syp"
    assert payload["status"] == "ready"


def test_trade_history_payloads_pass_site_and_months(monkeypatch):
    from src.hq_po import service

    seen = {}

    monkeypatch.setattr(
        "src.hq_po.trade_history.purchase_history",
        lambda bcode, site="hq", months=12: seen.update(
            kind="purchase", bcode=bcode, site=site, months=months
        ) or {"rows": []},
    )
    monkeypatch.setattr(
        "src.hq_po.trade_history.sales_history",
        lambda bcode, site="hq", months=12: seen.update(
            kind="sales", bcode=bcode, site=site, months=months
        ) or {"rows": []},
    )
    def fake_bill(**kw):
        seen.clear()
        seen.update(kw)
        seen["called"] = "bill_detail"
        return {"lines": []}

    monkeypatch.setattr("src.hq_po.trade_history.bill_detail", fake_bill)
    service.product_purchase_history_payload("A1", site="syp", months=6)
    assert seen == {"kind": "purchase", "bcode": "A1", "site": "syp", "months": 6}
    service.product_sales_history_payload("A1", site="hq", months=3)
    assert seen == {"kind": "sales", "bcode": "A1", "site": "hq", "months": 3}
    service.product_bill_detail_payload(
        kind="purchase", billno="B1", site="hq", bcode="A1"
    )
    assert seen["called"] == "bill_detail"
    assert seen["billno"] == "B1"
    assert seen["kind"] == "purchase"


def test_purchase_history_bill_label_prefers_vendor_billno(monkeypatch):
    from src.hq_po import trade_history
    from src.hq_po.trade_history import annotate_purchase_bill_labels

    monkeypatch.setattr(trade_history, "_overlay_vendor_billnos", lambda rows: None)
    rows = annotate_purchase_bill_labels(
        [
            {"billno": "BN691200351", "vendor_billno": "IV2612-0397"},
            {"billno": "BN691200099", "noteno": "CHA6900662"},
            {"billno": "IV6951213", "noteno": ""},
            # Modern: BILLNO is vendor invoice; pay-note NOTENO must not win.
            {"billno": "D-H-261100129", "noteno": "BIL-H-261200135"},
            {"billno": "D-H-261100295", "noteno": "BN-20261200099"},
        ]
    )
    assert rows[0]["bill_label"] == "IV2612-0397"
    assert rows[0]["billno"] == "BN691200351"  # link key unchanged
    assert rows[1]["bill_label"] == "CHA6900662"
    assert rows[2]["bill_label"] == "IV6951213"
    assert rows[3]["bill_label"] == "D-H-261100129"
    assert rows[3]["noteno"] == "BIL-H-261200135"
    assert rows[4]["bill_label"] == "D-H-261100295"


def test_purchase_history_ignores_pay_note_on_legacy_bn(monkeypatch):
    from src.hq_po import trade_history
    from src.hq_po.trade_history import annotate_purchase_bill_labels

    monkeypatch.setattr(trade_history, "_overlay_vendor_billnos", lambda rows: None)
    rows = annotate_purchase_bill_labels(
        [{"billno": "BN691200303", "noteno": "BIL-H-261200135", "vendor_billno": ""}]
    )
    # Pay-note stamp is not a supplier invoice; fall back to BILLNO.
    assert rows[0]["bill_label"] == "BN691200303"
    assert rows[0]["noteno"] == "BIL-H-261200135"


def test_purchase_history_overlay_fills_bn_vendor_billno(monkeypatch):
    from src.hq_po import trade_history
    from src.hq_po.trade_history import annotate_purchase_bill_labels

    monkeypatch.setattr(
        "src.hq_receive.db_v2.vendor_billnos_for_pimas",
        lambda billnos: {"BN691200442": "D-0-261200239"},
    )
    rows = annotate_purchase_bill_labels(
        [{"billno": "BN691200442", "noteno": "BIL-H-261200001"}]
    )
    assert rows[0]["vendor_billno"] == "D-0-261200239"
    assert rows[0]["bill_label"] == "D-0-261200239"
    assert rows[0]["billno"] == "BN691200442"
    assert rows[0]["noteno"] == "BIL-H-261200001"


def test_release_badge_names_the_old_vendor():
    switch = release_badge("switch", "7SKKS")
    reorder = release_badge("reorder", "7SKKS")
    assert switch["label"] == "เปลี่ยนเจ้าสั่ง (เดิม 7SKKS)"
    assert reorder["label"] == "สั่งย้ำเจ้าเดิม (7SKKS)"
    assert release_badge("other", "7SKKS") is None


NOW = datetime(2026, 10, 9, 3, 0, tzinfo=timezone.utc)
FRESH = "2026-10-08T10:00:00+07:00"


def _policy(**kwargs):
    row = {
        "bcode": "A1",
        "generated_at": FRESH,
        "dead_stock": "no",
        "safe_holding_qty": 10,
        "safe_holding_reason": "",
        "suggested_order_qty": 12,
        "last_supplier": "V1",
    }
    row.update(kwargs)
    return row


def _live(**kwargs):
    row = {
        "iclow_id": 1,
        "vendor": "V1",
        "bcode": "A1",
        "descr": "bolt",
        "qty": 2,
        "ui": "PCS",
        "ordered": "N",
        "received": "N",
        "canceled": "N",
        "docno": "",
    }
    row.update(kwargs)
    return row


def test_docno_uses_buddhist_yymm():
    assert make_docno("a1b2c3d4", date(2026, 10, 9)) == "HP6910-A1B2"


def test_group_by_vendor_puts_blank_last_and_sorts_products():
    items = [
        {"vendor": "", "vendor_name": None, "bcode": "Z", "descr": "z", "confirmable": True, "iclow_id": 2},
        {"vendor": "V2", "vendor_name": "Beta", "bcode": "B", "descr": "b", "confirmable": True, "iclow_id": 3},
        {"vendor": "V1", "vendor_name": "Alpha", "bcode": "C", "descr": "c", "confirmable": True, "iclow_id": 5},
        {"vendor": "V1", "vendor_name": "Alpha", "bcode": "A", "descr": "a", "confirmable": True, "iclow_id": 4},
    ]
    groups = group_by_vendor(items)
    assert [g["vendor"] for g in groups] == ["V1", "V2", ""]
    assert [line["bcode"] for line in groups[0]["lines"]] == ["A", "C"]
    assert groups[0]["confirmable_count"] == 2


def test_product_sort_keeps_confirmable_before_insight():
    rows = sort_products(
        [
            {"bcode": "A", "descr": "a", "source": "insight", "confirmable": False, "iclow_id": None},
            {"bcode": "B", "descr": "b", "source": "iclow", "confirmable": True, "iclow_id": 1},
        ]
    )
    assert [row["bcode"] for row in rows] == ["B", "A"]


def test_ai_qty_is_company_gap_packed():
    advice = ai_recommendation(_policy(), live_company=3, mtp2=4, now=NOW)
    assert advice is not None
    assert advice["ai_qty"] == 8
    assert advice["reason"].startswith("คงเหลือ 3 / เป้า 10")


def test_ai_qty_subtracts_incoming():
    advice = ai_recommendation(_policy(), live_company=3, mtp2=1, incoming=6, now=NOW)
    assert advice is not None
    assert advice["ai_qty"] == 1
    assert "ค้างรับ 6" in advice["reason"]
    assert ai_recommendation(_policy(), live_company=3, mtp2=1, incoming=7, now=NOW) is None


def test_ai_skips_stale_dead_enough_and_subunit():
    stale = (NOW - timedelta(days=30)).isoformat()
    assert ai_recommendation(_policy(generated_at=stale), live_company=0, mtp2=1, now=NOW) is None
    assert ai_recommendation(_policy(dead_stock="yes"), live_company=0, mtp2=1, now=NOW) is None
    assert ai_recommendation(_policy(), live_company=10, mtp2=1, now=NOW) is None
    assert ai_recommendation(
        _policy(safe_holding_qty=0.2, suggested_order_qty=0.4),
        live_company=0,
        mtp2=12,
        now=NOW,
    ) is None


def test_ai_falls_back_to_suggested_order_qty():
    advice = ai_recommendation(
        _policy(safe_holding_qty=None, suggested_order_qty=6),
        live_company=1,
        mtp2=1,
        now=NOW,
    )
    assert advice is not None
    assert advice["ai_qty"] == 5


def test_annotate_keeps_iclow_qty():
    items = [
        {
            "bcode": "A1",
            "source": "iclow",
            "qty": 2,
            "hq_qtyoh2": 1,
            "syp_qtyoh2": 1,
            "mtp2": 1,
            "hq_blocked": False,
        }
    ]
    annotate_iclow_items(items, {"A1": _policy()}, now=NOW)
    assert items[0]["qty"] == 2
    assert items[0]["propose_meta"]["source"] == "both"
    assert items[0]["propose_meta"]["ai_qty"] == 8


def test_insight_only_skips_iclow_and_blocked():
    policies = {
        "A1": _policy(bcode="A1"),
        "B2": _policy(bcode="B2", safe_holding_qty=6, last_supplier="V9"),
    }
    hq = {
        "A1": {"qtyoh2": 0, "blocked": False, "mtp2": 1, "descr": "A"},
        "B2": {"qtyoh2": 0, "blocked": False, "mtp2": 1, "descr": "B"},
    }
    syp = {
        "A1": {"qtyoh2": 0, "blocked": False, "mtp2": 1},
        "B2": {"qtyoh2": 0, "blocked": False, "mtp2": 1},
    }
    lines = insight_only_lines(policies, iclow_bcodes={"A1"}, hq_icmas=hq, syp_icmas=syp, now=NOW)
    assert [row["bcode"] for row in lines] == ["B2"]
    assert lines[0]["confirmable"] is True
    assert lines[0]["source"] == "insight"
    assert lines[0]["vendor"] == "V9"
    assert lines[0]["iclow_id"] is None


def test_insight_stock_read_skips_waiting_and_stale_policies(monkeypatch):
    from src.hq_po import suggest
    from src.hq_po.insight import stock_codes_for_insight

    fresh_at = datetime.now(timezone.utc).isoformat()
    stale_at = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat()
    policies = {
        "WAIT": _policy(bcode="WAIT", generated_at=fresh_at),
        "STALE": _policy(bcode="STALE", generated_at=stale_at, safe_holding_qty=50),
        "FRESH": _policy(bcode="FRESH", generated_at=fresh_at, safe_holding_qty=8),
    }
    assert stock_codes_for_insight(policies, {"WAIT"}) == ["FRESH"]

    calls: list[tuple[list[str], bool]] = []

    def dual(codes, refresh=False):
        calls.append((list(codes), refresh))
        meta = {
            code: {"qtyoh2": 0, "mtp2": 1, "blocked": False, "descr": code}
            for code in codes
        }
        return meta, {code: {"qtyoh2": 0, "mtp2": 1, "blocked": False} for code in codes}, True

    monkeypatch.setattr(suggest, "fetch_dual_stock", dual)
    monkeypatch.setattr(suggest, "fetch_vendor_names", lambda _vendors: {})
    suggest._insight_cache = None
    try:
        lines = suggest._compute_insight_only(policies, frozenset({"WAIT"}), {})
    finally:
        suggest._insight_cache = None
    assert calls[0] == (["FRESH"], False)
    assert [line["bcode"] for line in lines] == ["FRESH"]
    assert calls[-1][0] == ["FRESH"]
    assert calls[-1][1] is True


def test_stamp_and_revert_guards():
    assert can_stamp_row(_live()) is None
    assert can_stamp_row(_live(ordered="Y")) == "already_ordered"
    assert can_stamp_row(_live(ordered="X")) is None
    assert can_stamp_row(_live(received="Y")) == "already_received"
    assert can_stamp_row(_live(canceled="Y")) == "canceled"
    assert can_revert_row(_live(ordered="Y", docno="HP6910-A1B2"), "HP6910-A1B2") is None
    assert can_revert_row(_live(ordered="Y", docno="HP6910-A1B2", received="Y"), "HP6910-A1B2") == "already_received"
    assert can_revert_row(_live(ordered="Y", docno="PO6901-1"), "HP6910-A1B2") == "docno_mismatch"
    assert can_revert_row(_live(ordered="N", docno=""), "HP6910-A1B2") is None


def test_skip_already_open_keeps_the_rest_of_the_po():
    lines = [
        {"iclow_id": 1, "bcode": "BACK"},
        {"iclow_id": 2, "bcode": "NEW"},
        {"iclow_id": 3, "bcode": "HELD"},
        {"iclow_id": 4, "bcode": "GONE"},
    ]
    live = {
        1: _live(iclow_id=1, bcode="BACK", ordered="X"),
        2: _live(iclow_id=2, bcode="NEW"),
        3: _live(iclow_id=3, bcode="HELD"),
    }
    kept, skipped = skip_already_open(
        lines,
        live,
        {
            1: {"bcode": "BACK", "docno": "HP6910-31D4"},
            3: {"bcode": "HELD", "docno": "HP6910-DE07"},
        },
    )
    assert [row["iclow_id"] for row in kept] == [1, 2]
    assert [row["bcode"] for row in skipped] == ["HELD", "GONE"]
    assert skipped[0]["docno"] == "HP6910-DE07"
    assert "HP6910-DE07" in skipped[0]["message"]
    assert skipped[1]["message"].startswith("ไม่พบ ICLOW")


def test_plan_confirm_uses_live_row_and_rejects_other_vendor():
    planned = plan_confirm(
        [{"iclow_id": 7, "bcode": "NOPE", "qty": 99, "propose_meta": {"source": "both", "ai_qty": 4}}],
        {7: _live(iclow_id=7, qty=3, bcode="REAL")},
        vendor="V1",
    )
    assert planned[0]["bcode"] == "REAL"
    assert planned[0]["qty"] == 99
    fallback = plan_confirm(
        [{"iclow_id": 7}],
        {7: _live(iclow_id=7, qty=3, bcode="REAL")},
        vendor="V1",
    )
    assert fallback[0]["qty"] == 3
    try:
        plan_confirm([{"iclow_id": None}], {1: _live()}, vendor="V1")
    except HqPoError as exc:
        assert exc.code == "not_confirmable"
    else:
        raise AssertionError("expected not_confirmable")
    switched = plan_confirm(
        [{"iclow_id": 7, "vendor": "V2", "ui": "กล่อง", "mtp": 10}],
        {7: _live(iclow_id=7, vendor="V1", ui="ชิ้น")},
        vendor="V2",
    )
    assert switched[0]["vendor"] == "V2"
    assert switched[0]["ui"] == "กล่อง"
    assert switched[0]["mtp"] == 10
    same_unit = plan_confirm(
        [{"iclow_id": 7, "ui": "ชิ้น", "mtp": 1}],
        {7: _live(iclow_id=7, ui="ชิ้น")},
        vendor="V1",
    )
    assert same_unit[0]["mtp"] is None
    assert switched[0]["bcode"] == "A1"
    try:
        plan_confirm([{"iclow_id": 7}], {7: _live(iclow_id=7, vendor="V2")}, vendor="V1")
    except HqPoError as exc:
        assert exc.code == "vendor_mismatch"
    else:
        raise AssertionError("expected vendor_mismatch")


def test_plan_created_uses_server_line():
    resolved = {
        "B2": {
            "bcode": "B2",
            "vendor": "V9",
            "qty": 4,
            "descr": "from-server",
            "propose_meta": {"source": "insight", "ai_qty": 4, "reason": "gap"},
        }
    }
    planned = plan_created([{"bcode": "B2", "qty": 99}], resolved, vendor="V9")
    assert planned[0]["qty"] == 99
    fallback = plan_created([{"bcode": "B2"}], resolved, vendor="V9")
    assert fallback[0]["qty"] == 4
    assert planned[0]["iclow_id"] is None
    assert planned[0]["propose_meta"]["iclow_origin"] == "created"
    switched = plan_created([{"bcode": "B2", "vendor": "ALT", "qty": 2}], resolved, vendor="ALT")
    assert switched[0]["vendor"] == "ALT"
    try:
        plan_created([{"bcode": "B2"}], resolved, vendor="V1")
    except HqPoError as exc:
        assert exc.code == "vendor_mismatch"
    else:
        raise AssertionError("expected vendor_mismatch")


def test_plan_cancel_blocks_received():
    try:
        plan_cancel([_live(docno="HP6910-A1B2", received="Y")], "HP6910-A1B2")
    except HqPoError as exc:
        assert exc.code == "already_received"
    else:
        raise AssertionError("expected already_received")


def test_receive_view_does_not_invent_a_write():
    view = receive_view(
        {"received": "Y", "rcvdno": "A1", "rcvddate": "2026-10-09"},
        {"pimas_matched_billno": "A1-99"},
    )
    assert view["label"] == "รับแล้ว"
    assert view["pimas_billno"] == "A1-99"
    assert receive_view({"received": "N"})["label"] == "ค้างรับ"


def test_parts9_order_qty_prefers_lot_then_min_gap():
    assert parts9_order_qty(qtyget=12, qtymin=4, qtyoh=1) == 12
    assert parts9_order_qty(qtyget=0, qtymin=10, qtyoh=3) == 7
    assert parts9_order_qty(qtyget=0, qtymin=2, qtyoh=5) is None
    assert parts9_order_qty(qtyget=8, qtymin=-1, qtyoh=0) is None


def test_page_defaults_vendor_view():
    html = page(user_name="Pannawit", stamp_enabled=False)
    assert 'id="viewVendor" class="on"' in html
    assert 'view:"vendor"' in html
    assert "ตามบริษัท" in html
    assert "ตามสินค้า" in html
    assert 'id="viewHint"' in html
    assert "จัดการ" in html
    assert "Insight / ประวัติ" in html
    assert 'id="histTabs"' in html
    assert 'data-hist-tab="insight"' in html
    assert 'data-hist-tab="purchase"' in html
    assert 'data-hist-tab="sales"' in html
    assert "HIST_MONTHS = 12" in html
    assert "/hq-po/api/history/" in html
    assert "/purchases" in html
    assert "/sales" in html
    assert "ควรสั่งเพิ่ม" in html
    assert "manage-menu" in html
    assert "function placeManageMenu" in html
    assert "position:fixed" in html.split(".manage-menu{", 1)[1].split("}", 1)[0]
    assert "data-cancel-waiting=" in html
    assert "data-dismiss=" in html
    tools_fn = html.split("function productTools", 1)[1].split("function qtyCell", 1)[0]
    assert "data-cancel-waiting=" in tools_fn
    assert "data-dismiss=" in tools_fn
    assert "waitingActs" not in tools_fn
    assert 'id="vendorSort"' in html
    assert 'id="sortCount" class="on"' in html
    assert "จำนวนสินค้า" in html
    assert "state.vendorSort" in html
    assert "data-key" in html
    assert "PARTS9" in html
    assert "ดูใบส่งเจ้าหนี้" in html
    assert 'id="photo"' in html
    assert "data-photo" in html
    assert "function openPhoto" in html
    assert "แบบย่อ" in html
    assert "แบบเต็ม" in html
    assert "kcw-doc-toolbar" in html
    assert "kcw-doc-seg" in html
    assert 'id="sheetPrint" class="kcw-doc-print"' in html
    assert 'id="sheetPdf"' in html
    assert "function openPdfInBrowser" in html
    assert "intent://" in html
    assert 'scheme=" + scheme + "' in html
    assert "#Intent;scheme=https;action=android.intent.action.VIEW;end" not in html
    assert "createObjectURL" not in html
    assert "คัดลอกส่งฝ่ายขาย" not in html
    assert "พิมพ์ / คัดลอก" not in html
    assert "/hq-po/api/sheet" in html
    assert "/hq-po/api/suppliers/" in html
    assert "HQ_PO_ICLOW_STAMP_ENABLED" in html
    assert "กำลังโหลดรายการรอสั่ง" in html
    assert "กำลังค้นหา" in html
    assert 'id="qStatus"' in html
    assert "ชื่อรุ่น" in html
    assert 'id="histName"' in html
    assert 'id="histModel"' in html
    assert 'model: row.model || ""' in html
    assert "เบอร์แท้" in html
    assert "เบอร์โรงงาน" in html
    assert "ยี่ห้อ" in html
    assert 'bits.push("ราคา " + price)' not in html
    assert "ทุน " in html
    assert "ที่เก็บ" in html
    assert "#64748B" in html
    assert "bits.push(\"ค่า \"" not in html
    assert "function orderAdviceHtml" in html
    assert "line-rec" in html
    assert "ยังไม่ต้องสั่ง" in html
    assert "propose_meta.reason" not in html.split("function recHtml", 1)[1].split("function lineAmount", 1)[0]
    assert "เปลี่ยนเจ้าหนี้" in html
    assert "สั่งกับบริษัทนี้" not in html
    assert "เลือกบริษัทก่อนสั่ง" not in html
    assert "สต็อกคงเหลือ" in html
    assert "คงเหลือรวม" in html
    assert "Safety Stock" in html
    assert "แล้วใช้บริษัทนี้" in html
    assert "/hq-po/api/blocks/clear" in html
    assert "ดูสินค้าที่เคยสั่งจากเจ้าหนี้นี้" in html
    assert "เลือกเจ้าหนี้ใหม่" in html
    assert 'id="addProduct"' in html
    assert "เพิ่มสินค้าจากรหัสนี้" in html
    assert "เพิ่มสินค้าที่ไม่อยู่ในรายการ" in html
    assert "หรือที่เก็บ" in html
    assert "ที่เก็บ หรือเจ้าหนี้" in html
    assert "Location เดียวกัน" in html
    assert "อาจไม่ได้ใช้ทดแทนกันทุกตัว" in html
    assert 'data-peer-catalog="1"' in html
    assert "function openPeerCatalog" in html
    assert "ไม่สั่งซ้ำรหัสเดิม (L = -1)" in html
    assert "data-catalog-retire" in html
    assert "catalogPeerOrigin" in html
    assert "function catalogRetireOriginalHtml" in html
    peer_line_fn = html.split("function peerLineHtml", 1)[1].split("function peerPanelHtml", 1)[0]
    assert 'data-peer-catalog="1"' in peer_line_fn
    assert 'section === "location"' not in peer_line_fn
    use_peer_fn = html.split("function usePeer", 1)[1].split("async function loadSuppliers", 1)[0]
    assert "openPeerCatalog(hit, row)" in use_peer_fn
    open_peer_fn = html.split("function openPeerCatalog", 1)[1].split("function usePeer", 1)[0]
    assert "loadCatalogSuppliers(state.catalogPick)" in open_peer_fn
    assert 'document.getElementById("catalog").hidden = false' in open_peer_fn
    assert "retire_original: false" in open_peer_fn
    assert "catalogPeerOrigin" in open_peer_fn
    accept_fn = html.split("function acceptCatalog", 1)[1].split(
        'document.getElementById("catalogClose")', 1
    )[0]
    assert 'iclow_origin: peerPick ? "peer" : "catalog"' in accept_fn
    assert "meta.retire_original = origin" in accept_fn
    assert "/hq-po/api/products" in html
    assert "/hq-po/api/vendors" in html
    assert "openVendorOrder" in html
    assert "function afterVendorChange" in html
    stay_fn = html.split("function afterVendorChange", 1)[1].split("function setSource", 1)[0]
    assert 'state.view === "vendor" && state.vendorKey != null' in stay_fn
    assert "renderList()" in stay_fn
    assert "openVendorOrder(row)" in stay_fn
    assert "scheduleDraftSave(row)" in stay_fn
    choose_fn = html.split("async function chooseSupplier", 1)[1].split(
        'document.getElementById("list").onchange', 1
    )[0]
    assert "afterVendorChange(row)" in choose_fn
    assert "openVendorOrder(row)" not in choose_fn
    apply_fn = html.split("function applyNewVendor", 1)[1].split("function syncVendorLabel", 1)[0]
    assert "afterVendorChange(row)" in apply_fn
    assert "สินค้าแทน" in html
    assert "data-peers" in html
    assert "data-open-vendor" in html
    assert "data-select-all" in html
    assert "เลือกทั้งหมด" in html
    assert "data-vendor-back" in html
    assert 'state.view === "vendor" && state.vendorKey != null' in html
    assert "row.bcode, row.descr" in html
    assert "row.vendor, row.vendor_name" in html
    assert "list_vendor" not in html
    assert "จะไปใบของ" not in html
    assert "hqpo-view" not in html
    assert "ยกเลิกบรรทัด" in html
    assert "ไม่เอาแล้ว" in html
    assert "data-drop" in html
    assert "/hq-po/api/incoming/" in html
    hold_fn = html.split("function holdLineHtml", 1)[1].split("function renderHold", 1)[0]
    assert "manage-menu" in hold_fn
    assert 'data-kind="switch"' in hold_fn
    assert 'data-kind="reorder"' in hold_fn
    assert "data-block-ordered=" in hold_fn
    assert "tradeButton(row.bcode)" in hold_fn
    release_fn = html.split("async function releaseHold", 1)[1].split("async function dropHold", 1)[0]
    assert 'setTab("order")' not in release_fn
    assert "data-cancel-line" in html
    assert 'id="todayBox"' in html
    assert "ยอดรวมก่อนภาษี" in html
    assert "function renderToday" in html
    assert 'id="doneQ"' in html
    assert "ค้นรหัส ชื่อสินค้า ที่เก็บ หรือเจ้าหนี้" in html
    assert 'id="orderVendor"' not in html
    assert 'id="orderBcode"' not in html
    assert "กรองเจ้าหนี้" not in html
    assert "กรองรหัสสินค้า" not in html
    assert "function orderVisible" in html
    assert "ไม่พบใบสั่งซื้อตามตัวกรอง" in html
    assert "function orderDateText" in html
    assert "วันที่สั่ง" in html
    assert 'class="po-lines"' in html
    assert "รายการสินค้า" in html
    assert "function linesTable" in html
    assert "lines-table" in html
    assert "col-product" in html
    assert "col-company" in html
    assert "col-stock" in html
    assert "col-qty" in html
    assert "col-acts" in html
    assert "สินค้า</span>" in html
    assert "บริษัท / สถานะ" in html
    assert "คงเหลือ</span>" in html
    assert "จำนวนสั่ง" in html
    assert ".col-company .flag[hidden],.col-company .flag:empty{display:none}" in html
    assert "function vendorTitle" in html
    assert "function vendorTitleTip" in html
    assert "vendor-short" in html
    assert "function productCellHtml" in html
    assert "function companyStatusCellHtml" in html
    assert "function productMeta" in html
    assert "function stockCellHtml" in html
    assert "--line-cols:" in html
    assert ".lines-table.mode-hold,.lines-table.mode-order" in html
    assert "minmax(160px,1.55fr)" in html
    assert ".badge{flex:none;font-size:12px;font-weight:650;border-radius:999px;padding:3px 8px;background:var(--blue-soft);color:var(--blue-deep);white-space:nowrap}" in html
    assert 'class="badge wait"' in html
    assert 'return "ค้าง " + days + " วัน"' in html
    head_fn = html.split("function linesHead", 1)[1].split("function linesTable", 1)[0]
    assert 'mode === "hold" || mode === "order"' in head_fn
    assert 'col-stock">คงเหลือ' in head_fn
    vendor_title_fn = html.split("function vendorTitle", 1)[1].split("function vendorTitleTip", 1)[0]
    assert "name · ${code}" not in vendor_title_fn
    assert "return code;" in vendor_title_fn
    line_fn = html.split("function lineHtml", 1)[1].split("function selectAllHtml", 1)[0]
    assert "productCellHtml(row, \"\", {locations:false})" in line_fn
    assert "companyStatusCellHtml(row" in line_fn
    assert "stockCellHtml(row)" in line_fn
    assert "stockCellHtml(row, {recs:true})" not in line_fn
    assert "${qtyCell(row)}${recHtml(row)}" in line_fn
    assert "productTools(row)" in line_fn
    assert "tools.actions" in line_fn
    assert "tools.extra" in line_fn
    assert "linesTable(\"product\"" in html
    assert "linesTable(\"pick\"" in html
    assert "linesTable(\"hold\"" in html
    assert "linesTable(\"order\"" in html
    orders_fn = html.split("function renderOrders", 1)[1].split("async function loadOrders", 1)[0]
    assert "stockCellHtml(" not in orders_fn
    hold_vendor = html.split("function holdLineHtml", 1)[1].split("function renderHold", 1)[0]
    assert "companyStatusCellHtml" in hold_vendor
    assert "vendor_name + \" · \" + row.vendor" not in hold_vendor
    assert "productCellHtml(row)" in hold_vendor
    assert "stockCellHtml(row)" not in hold_vendor


def test_suggest_returns_iclow_without_waiting_for_insight_scan(monkeypatch):
    from src.hq_po import suggest

    row = {
        "iclow_id": 7,
        "vendor": "V1",
        "bcode": "A1",
        "descr": "bolt",
        "mcode": "M",
        "qty": 2,
        "ui": "PCS",
    }
    scanned: list[int] = []

    monkeypatch.setattr(suggest, "fetch_to_order_rows", lambda: [row])
    monkeypatch.setattr(suggest, "fetch_vendor_names", lambda _codes: {"V1": "Vendor"})
    refreshed: list[bool] = []
    scheduled: list[list[str]] = []

    def dual_stock(codes, refresh=False):
        refreshed.append(refresh)
        # Stored QTYOH2 is what the first paint shows. The ledger rebuild is separate.
        qty = 10 if refresh else 4
        return (
            {
                "A1": {
                    "qtyoh2": qty,
                    "qtymin": 5,
                    "mtp2": 1,
                    "blocked": False,
                    "descr": "bolt",
                }
            },
            {"A1": {"qtyoh2": 0, "mtp2": 1, "blocked": False}},
            True,
        )

    monkeypatch.setattr(suggest, "fetch_dual_stock", dual_stock)
    monkeypatch.setattr(suggest, "schedule_qtyoh2_refresh", lambda codes: scheduled.append(list(codes)))
    monkeypatch.setattr(
        suggest,
        "load_insight_policies_for",
        lambda codes: {code: _policy(bcode=code) for code in codes if code in {"A1", "B2"}},
    )
    monkeypatch.setattr(suggest, "fetch_incoming_qty", lambda: {})
    monkeypatch.setattr(suggest, "fetch_parts9_qty", lambda _codes: {})
    monkeypatch.setattr(suggest, "fetch_sheet_products", lambda _codes: {})

    def suppliers_must_wait(_codes):
        raise AssertionError("supplier scan must wait until one product asks")

    monkeypatch.setattr(suggest, "fetch_bcode_suppliers", suppliers_must_wait)
    monkeypatch.setattr(suggest, "_peek_insight_cache", lambda _key: None)

    def ensure(policies, bcodes, incoming=None):
        scanned.append(len([b for b in policies if b not in bcodes]))

    monkeypatch.setattr(suggest, "_ensure_insight_future", ensure)
    payload = suggest.build_suggest()
    assert payload["insight_pending"] is False
    assert "vendors" not in payload
    assert "suppliers" not in payload["items"][0]
    assert scanned == []
    assert [item["bcode"] for item in payload["items"]] == ["A1"]
    assert payload["items"][0]["source"] == "iclow"
    assert payload["items"][0]["hq_qtyoh2"] == 4
    assert payload["items"][0]["hq_qtymin"] == 5
    assert refreshed == [False]
    assert scheduled == [["A1"]]


def test_suggest_drops_a_line_with_no_product_code(monkeypatch):
    from src.hq_po import suggest

    rows = [
        {"iclow_id": 1, "vendor": "", "bcode": "", "descr": "", "mcode": "", "qty": 0, "ui": ""},
        {"iclow_id": 2, "vendor": "", "bcode": "-", "descr": "", "mcode": "", "qty": 0, "ui": ""},
        {"iclow_id": 7, "vendor": "V1", "bcode": "A1", "descr": "bolt", "mcode": "", "qty": 2, "ui": "PCS"},
    ]
    monkeypatch.setattr(suggest, "fetch_to_order_rows", lambda: rows)
    monkeypatch.setattr(suggest, "fetch_vendor_names", lambda _codes: {"V1": "Vendor"})
    monkeypatch.setattr(suggest, "schedule_qtyoh2_refresh", lambda _codes: None)
    monkeypatch.setattr(suggest, "fetch_dual_stock", lambda _codes, refresh=False: ({}, {}, False))
    monkeypatch.setattr(suggest, "fetch_incoming_qty", lambda: {})
    monkeypatch.setattr(suggest, "fetch_parts9_qty", lambda _codes: {})
    monkeypatch.setattr(suggest, "fetch_sheet_products", lambda _codes: {})
    payload = suggest.build_suggest()
    assert [item["bcode"] for item in payload["items"]] == ["A1"]


def test_suggest_attaches_model_codes_brand_price_and_cost(monkeypatch):
    from src.hq_po import suggest

    row = {
        "iclow_id": 7,
        "vendor": "V1",
        "bcode": "A1",
        "descr": "bolt",
        "mcode": "",
        "qty": 2,
        "ui": "PCS",
    }
    monkeypatch.setattr(suggest, "fetch_to_order_rows", lambda: [row])
    monkeypatch.setattr(suggest, "fetch_vendor_names", lambda _codes: {"V1": "Vendor"})
    monkeypatch.setattr(suggest, "schedule_qtyoh2_refresh", lambda _codes: None)
    monkeypatch.setattr(suggest, "fetch_dual_stock", lambda _codes, refresh=False: ({}, {}, False))
    monkeypatch.setattr(suggest, "load_insight_policies", lambda: {})
    monkeypatch.setattr(suggest, "fetch_parts9_qty", lambda _codes: {})
    monkeypatch.setattr(
        suggest,
        "fetch_sheet_products",
        lambda codes: {
            "A1": {
                "model": "Vios",
                "brand": "Toyota",
                "pcode": "OEM-1",
                "mcode": "FAC-1",
                "price1": 120,
                "costlast": 0,
                "costnet": 80.5,
            }
        }
        if "A1" in codes
        else {},
    )
    item = suggest.build_suggest()["items"][0]
    assert item["model"] == "Vios"
    assert item["pcode"] == "OEM-1"
    assert item["mcode"] == "FAC-1"
    assert item["brand"] == "Toyota"
    assert item["price"] == 120
    assert item["cost"] == 80.5


def test_suppliers_for_one_bcode(monkeypatch):
    from src.hq_po import suggest

    seen: list[list[str]] = []

    def fetch(codes):
        seen.append(list(codes))
        return (
            {"A1": [{"acctno": "NEW", "name": "ใหม่", "bills": 2, "last_date": "2026-10-01"}]},
            {"A1": {"acctno": "CAT", "name": "มาสเตอร์"}},
        )

    monkeypatch.setattr(suggest, "fetch_bcode_suppliers", fetch)
    rows = suggest.suppliers_for_bcode("A1", current="IC", current_name="บนแถว")
    assert seen == [["A1"]]
    assert rows[0]["acctno"] == "NEW"
    assert {row["acctno"] for row in rows} == {"NEW", "CAT", "IC"}


def test_supplier_choices_keep_purchase_accounts_and_the_current_vendor():
    from src.hq_po.iclow_read import supplier_choices

    rows = supplier_choices(
        [
            {"acctno": "OLD", "name": "เก่า", "bills": 1, "last_date": "2020-01-01"},
            {"acctno": "NEW", "name": "ใหม่", "bills": 4, "last_date": "2026-10-01"},
        ],
        current="IC",
        current_name="บนแถว",
        catalog="CAT",
        catalog_name="มาสเตอร์",
    )
    assert rows[0]["acctno"] == "NEW"
    assert {row["acctno"] for row in rows} == {"NEW", "OLD", "CAT", "IC"}
    assert rows[0]["name"] == "ใหม่"


def test_unknown_supplier_is_rejected(monkeypatch):
    from src.hq_po import service

    monkeypatch.setattr(
        service,
        "fetch_bcode_suppliers",
        lambda _codes: (
            {"A1": [{"acctno": "NEW", "name": "ใหม่", "bills": 2, "last_date": "2026-01-01"}]},
            {"A1": {"acctno": "CAT", "name": "มาสเตอร์"}},
        ),
    )
    monkeypatch.setattr(service, "fetch_live_vendors", lambda _codes: {})
    service._assert_supplier_choices(
        [{"iclow_id": 7, "vendor": "NEW"}],
        live_by_id={7: {"bcode": "A1", "vendor": "OLD"}},
        resolved={},
    )
    service._assert_supplier_choices(
        [{"iclow_id": 7, "vendor": "CAT"}],
        live_by_id={7: {"bcode": "A1", "vendor": "OLD"}},
        resolved={},
    )
    try:
        service._assert_supplier_choices(
            [{"iclow_id": 7, "vendor": "NOPE"}],
            live_by_id={7: {"bcode": "A1", "vendor": "OLD"}},
            resolved={},
        )
    except HqPoError as exc:
        assert "ไม่เคยรับจาก" in str(exc)
    else:
        raise AssertionError("expected vendor_mismatch")


def test_live_ap_can_be_chosen_for_a_product_it_has_not_supplied(monkeypatch):
    from src.hq_po import service

    monkeypatch.setattr(service, "fetch_bcode_suppliers", lambda _codes: ({}, {}))
    monkeypatch.setattr(service, "fetch_live_vendors", lambda codes: {"NEWAP": "ร้านใหม่"} if "NEWAP" in codes else {})
    service._assert_supplier_choices(
        [{"iclow_id": 7, "vendor": "NEWAP"}],
        live_by_id={7: {"bcode": "A1", "vendor": "OLD"}},
        resolved={},
    )


def test_line_command_and_menu():
    assert is_hq_po_command("สั่งซื้อ")
    assert is_hq_po_command("HQ PO")
    assert not is_hq_po_command("โอนสินค้า")
    from src.handlers.services_menu import iter_services_menu_buttons

    labels = [
        c["action"]["label"] for c in iter_services_menu_buttons(handle_services_menu())
    ]
    assert "สั่งซื้อ" in labels
    assert services_menu_handlers_match()["hq_po"]


def test_chosen_pack_uses_small_unit_or_large_pack():
    product = {"ui": "ชิ้น", "ui2": "กล่อง", "mtp2": 10}
    assert chosen_pack("ชิ้น", product) == ("ชิ้น", 1.0)
    assert chosen_pack("กล่อง", product) == ("กล่อง", 10.0)
    assert chosen_pack("ลัง", product) is None
    assert chosen_pack("", product) is None
    assert chosen_pack("กล่อง", {"ui": "ชิ้น", "ui2": "กล่อง", "mtp2": 1}) is None


def test_peer_line_resolves_without_an_ai_policy(monkeypatch):
    from src.hq_po import service

    monkeypatch.setattr(service, "lookup_holds", lambda _codes: {})
    monkeypatch.setattr(service, "fetch_unordered_bcodes", lambda _codes: set())
    monkeypatch.setattr(
        service,
        "fetch_sheet_products",
        lambda _codes: {"B2": {"descr": "seal", "ui": "ชิ้น", "ui2": "กล่อง", "mtp2": 10, "mcode": "M"}},
    )
    monkeypatch.setattr(
        service,
        "fetch_bcode_suppliers",
        lambda _codes: (
            {"B2": [{"acctno": "V2", "name": "ร้าน", "bills": 1, "last_date": "2026-01-01"}]},
            {},
        ),
    )
    resolved = service._resolve_peer(
        [{"bcode": "B2", "vendor": "V2", "ui": "กล่อง", "propose_meta": {"iclow_origin": "peer"}}]
    )
    assert resolved["B2"]["ui"] == "กล่อง"
    assert resolved["B2"]["propose_meta"]["iclow_origin"] == "created"
    monkeypatch.setattr(service, "lookup_holds", lambda _codes: {})
    monkeypatch.setattr(service, "fetch_unordered_bcodes", lambda _codes: {"B2"})
    try:
        service._resolve_peer([{"bcode": "B2", "vendor": "V2", "ui": "ชิ้น"}])
    except HqPoError as exc:
        assert exc.code == "already_on_iclow"
    else:
        raise AssertionError("expected already_on_iclow")


def test_peer_groups_keep_catalog_ahead_of_part_numbers():
    from src.hq_po.peers import group_peer_hits

    groups = group_peer_hits(
        catalog=[{"bcode": "B2", "descr": "confirmed"}],
        suggestions=[
            {"bcode": "B2", "source": "pcode", "sources": ["pcode"], "descr": "same oem"},
            {"bcode": "C3", "source": "pcode", "sources": ["pcode", "mcode"], "descr": "oem"},
            {"bcode": "D4", "source": "mcode", "sources": ["mcode"], "descr": "factory"},
            {"bcode": "E5", "source": "remarks", "sources": ["remarks"], "descr": "note"},
            {
                "bcode": "F6",
                "source": "pcode_x_mcode",
                "sources": ["pcode_x_mcode"],
                "descr": "cross",
                "evidence": "PCODE↔MCODE=011-684",
            },
            {
                "bcode": "G7",
                "source": "mcode_x_pcode",
                "sources": ["mcode_x_pcode"],
                "descr": "cross2",
                "evidence": "MCODE↔PCODE=FAC-1",
            },
        ],
        pcode="OEM-1",
        mcode="FAC-1",
    )
    assert [group["key"] for group in groups] == ["catalog", "pcode", "mcode", "other"]
    assert groups[0]["label"] == "กลุ่มทดแทน"
    assert [line["bcode"] for line in groups[0]["lines"]] == ["B2"]
    assert groups[1]["label"] == "เบอร์แท้เดียวกัน OEM-1"
    assert [line["bcode"] for line in groups[1]["lines"]] == ["C3", "F6"]
    assert groups[1]["lines"][1]["reason"] == "แท้=โรงงาน 011-684"
    assert [line["bcode"] for line in groups[2]["lines"]] == ["D4", "G7"]
    assert groups[2]["lines"][1]["reason"] == "โรงงาน=แท้ FAC-1"
    assert [line["bcode"] for line in groups[3]["lines"]] == ["E5"]


def test_peer_groups_keep_same_location_separate_from_substitutes():
    from src.hq_po.peers import group_peer_hits

    groups = group_peer_hits(
        catalog=[{"bcode": "B2", "descr": "confirmed"}],
        suggestions=[
            {"bcode": "C3", "source": "pcode", "sources": ["pcode"], "descr": "oem"},
        ],
        location_mates=[
            {"bcode": "B2", "descr": "also in bin"},
            {"bcode": "30052033", "descr": "bin mate"},
            {"bcode": "30052971", "descr": "blocked L-1"},
        ],
        pcode="OEM-1",
        location1="15B-3-5",
    )
    assert [group["key"] for group in groups] == ["catalog", "location", "pcode"]
    assert groups[0]["label"] == "กลุ่มทดแทน"
    assert [line["bcode"] for line in groups[0]["lines"]] == ["B2"]
    assert groups[1]["label"] == "Location เดียวกัน 15B-3-5"
    assert [line["bcode"] for line in groups[1]["lines"]] == ["30052033", "30052971"]
    assert groups[2]["label"] == "เบอร์แท้เดียวกัน OEM-1"


def test_products_at_location_skips_blank_and_self(monkeypatch):
    from src.hq_po import iclow_read

    assert iclow_read.products_at_location("") == []
    assert iclow_read.products_at_location("   ") == []

    class _Result:
        def mappings(self):
            return self

        def all(self):
            return [
                {
                    "BCODE": "30052033",
                    "DESCR": "A",
                    "MODEL": "M1",
                    "BRAND": "X",
                    "PCODE": "",
                    "MCODE": "",
                    "UI1": "ชิ้น",
                    "UI2": "",
                    "LOCATION1": "15B-3-5",
                    "MTP2": 1,
                    "PRICE1": 10,
                    "COSTLAST": 8,
                    "COSTNET": 7,
                    "VENDOR": "AP1",
                    "QTYOH2": 2,
                    "QTYMIN": 5,
                },
                {
                    "BCODE": "30052069",
                    "DESCR": "self",
                    "MODEL": "",
                    "BRAND": "",
                    "PCODE": "",
                    "MCODE": "",
                    "UI1": "ชิ้น",
                    "UI2": "",
                    "LOCATION1": "15B-3-5",
                    "MTP2": 1,
                    "PRICE1": 1,
                    "COSTLAST": 1,
                    "COSTNET": 1,
                    "VENDOR": "",
                    "QTYOH2": 0,
                    "QTYMIN": -1,
                },
            ]

    class _Conn:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, *_args, **_kwargs):
            return _Result()

    class _Engine:
        def connect(self):
            return _Conn()

    monkeypatch.setattr(iclow_read, "get_site_engine", lambda _site: _Engine())
    rows = iclow_read.products_at_location("15B-3-5", exclude="30052069")
    assert [row["bcode"] for row in rows] == ["30052033"]
    assert rows[0]["location1"] == "15B-3-5"
    assert rows[0]["qtymin"] == 5


def test_load_peers_includes_same_location_group(monkeypatch):
    from src.hq_po import peers

    monkeypatch.setattr(
        peers,
        "fetch_sheet_products",
        lambda codes: {
            "30052069": {
                "descr": "source",
                "model": "M",
                "brand": "B",
                "pcode": "",
                "mcode": "",
                "location1": "15B-3-5",
                "ui": "ชิ้น",
                "ui2": "",
                "mtp2": 1,
                "price1": 10,
                "costlast": 8,
                "costnet": 7,
            },
            "30052033": {
                "descr": "mate",
                "model": "M2",
                "brand": "Y",
                "pcode": "",
                "mcode": "",
                "location1": "15B-3-5",
                "ui": "ชิ้น",
                "ui2": "",
                "mtp2": 1,
                "price1": 12,
                "costlast": 9,
                "costnet": 8,
            },
            "30052971": {
                "descr": "blocked",
                "model": "M3",
                "brand": "Z",
                "pcode": "",
                "mcode": "",
                "location1": "15B-3-5",
                "ui": "ชิ้น",
                "ui2": "",
                "mtp2": 1,
                "price1": 11,
                "costlast": 7,
                "costnet": 6,
            },
        },
    )
    monkeypatch.setattr(peers, "_catalog_peers", lambda _bcode: [])
    monkeypatch.setattr(peers, "_live_peers", lambda _bcode: [])
    monkeypatch.setattr(
        peers,
        "products_at_location",
        lambda loc, exclude="", limit=48: [
            {
                "bcode": "30052033",
                "descr": "mate",
                "model": "M2",
                "brand": "Y",
                "pcode": "",
                "mcode": "",
                "ui": "ชิ้น",
                "ui2": "",
                "location1": loc,
                "mtp2": 1,
                "price1": 12,
                "costlast": 9,
                "costnet": 8,
                "vendor": "AP1",
                "qtyoh2": 4,
                "qtymin": 2,
            },
            {
                "bcode": "30052971",
                "descr": "blocked",
                "model": "M3",
                "brand": "Z",
                "pcode": "",
                "mcode": "",
                "ui": "ชิ้น",
                "ui2": "",
                "location1": loc,
                "mtp2": 1,
                "price1": 11,
                "costlast": 7,
                "costnet": 6,
                "vendor": "AP2",
                "qtyoh2": 0,
                "qtymin": -1,
            },
        ]
        if loc == "15B-3-5" and exclude == "30052069"
        else [],
    )
    monkeypatch.setattr(
        peers,
        "fetch_dual_stock",
        lambda codes, refresh=False: (
            {
                "30052033": {"qtyoh2": 4, "qtymin": 2, "mtp2": 1},
                "30052971": {"qtyoh2": 0, "qtymin": -1, "mtp2": 1, "blocked": True},
            },
            {
                "30052033": {"qtyoh2": 1, "mtp2": 1},
                "30052971": {"qtyoh2": 0, "mtp2": 1},
            },
            True,
        ),
    )
    monkeypatch.setattr(
        peers,
        "fetch_bcode_suppliers",
        lambda _codes: (
            {
                "30052033": [{"acctno": "AP1", "name": "ร้าน A", "bills": 2, "last_date": "2026-01-01"}],
                "30052971": [{"acctno": "AP2", "name": "ร้าน B", "bills": 1, "last_date": "2026-02-01"}],
            },
            {},
        ),
    )
    monkeypatch.setattr(
        peers,
        "supplier_choices",
        lambda history, catalog="", catalog_name="": list(history or []),
    )
    payload = peers.load_peers("30052069")
    assert payload["location1"] == "15B-3-5"
    assert [group["key"] for group in payload["groups"]] == ["location"]
    assert payload["groups"][0]["label"] == "Location เดียวกัน 15B-3-5"
    lines = payload["groups"][0]["lines"]
    assert [line["bcode"] for line in lines] == ["30052033", "30052971"]
    assert lines[0]["hq_qtyoh2"] == 4
    assert lines[0]["syp_qtyoh2"] == 1
    assert lines[0]["hq_qtymin"] == 2
    assert lines[0]["vendor"] == "AP1"
    assert lines[1]["hq_qtymin"] == -1
    assert lines[1]["cost"] == 7


def test_history_reorder_uses_the_peer_path():
    from src.hq_po.service import _peer_flag

    assert _peer_flag({"propose_meta": {"iclow_origin": "history"}})
    assert _peer_flag({"propose_meta": {"iclow_origin": "peer"}})
    assert _peer_flag({"propose_meta": {"iclow_origin": "catalog"}})
    assert not _peer_flag({"propose_meta": {"iclow_origin": "created"}})


def test_catalog_line_accepts_a_live_ap_without_purchase_history(monkeypatch):
    from src.hq_po import service

    monkeypatch.setattr(service, "lookup_holds", lambda _codes: {})
    monkeypatch.setattr(service, "fetch_unordered_bcodes", lambda _codes: set())
    monkeypatch.setattr(
        service,
        "fetch_sheet_products",
        lambda _codes: {"C9": {"descr": "ใหม่", "ui": "ชิ้น", "mcode": "M"}},
    )
    monkeypatch.setattr(service, "fetch_bcode_suppliers", lambda _codes: ({}, {}))
    monkeypatch.setattr(service, "fetch_live_vendors", lambda codes: {"AP1": "เจ้าหนี้ใหม่"} if "AP1" in codes else {})
    resolved = service._resolve_peer(
        [{"bcode": "C9", "vendor": "AP1", "ui": "ชิ้น", "propose_meta": {"iclow_origin": "catalog"}}]
    )
    assert resolved["C9"]["vendor"] == "AP1"
    assert resolved["C9"]["propose_meta"]["catalog"] is True
    monkeypatch.setattr(service, "fetch_live_vendors", lambda _codes: {})
    try:
        service._resolve_peer(
            [{"bcode": "C9", "vendor": "GONE", "ui": "ชิ้น", "propose_meta": {"iclow_origin": "catalog"}}]
        )
    except HqPoError as exc:
        assert exc.code == "vendor_mismatch"
    else:
        raise AssertionError("expected vendor_mismatch")


def test_product_search_payload_marks_waiting_and_last_vendor(monkeypatch):
    from src.hq_po import service

    monkeypatch.setattr(
        service,
        "search_products",
        lambda _q: [
            {
                "bcode": "01011980",
                "descr": "ลูกปืน",
                "model": "6203",
                "brand": "NSK",
                "pcode": "OEM",
                "mcode": "FAC",
                "ui": "ชิ้น",
                "ui2": "กล่อง",
                "location1": "15B-3-5",
                "mtp2": 10,
                "price1": 120,
                "costlast": 80,
                "costnet": 70,
                "vendor": "CAT",
                "qtyoh2": 4,
            }
        ],
    )
    monkeypatch.setattr(
        service,
        "fetch_bcode_suppliers",
        lambda _codes: (
            {"01011980": [{"acctno": "YSR", "name": "ยนต์เสรี", "bills": 3, "last_date": "2026-08-01"}]},
            {"01011980": {"acctno": "CAT", "name": "มาสเตอร์"}},
        ),
    )
    monkeypatch.setattr(
        service,
        "lookup_holds",
        lambda _codes: {"01011980": {"waiting": True, "docs": []}},
    )
    monkeypatch.setattr(service, "fetch_unordered_bcodes", lambda _codes: {"01011980"})
    monkeypatch.setattr(
        "src.hq_po.stock.fetch_dual_stock",
        lambda _codes, refresh=False: (
            {"01011980": {"qtyoh2": 2, "qtymin": -1}},
            {"01011980": {"qtyoh2": 1}},
            True,
        ),
    )
    payload = service.product_search_payload("01011")
    item = payload["products"][0]
    assert item["bcode"] == "01011980"
    assert item["vendor"] == "YSR"
    assert item["last_vendor_name"] == "ยนต์เสรี"
    assert item["waiting"] is True
    assert item["hold_docs"] == []
    assert item["company_qtyoh2"] == 3
    assert item["hq_qtymin"] == -1.0
    assert item["price"] == 120
    assert item["cost"] == 80
    assert item["location1"] == "15B-3-5"


def test_describe_holds_names_the_po_instead_of_calling_it_waiting():
    from src.hq_po.suggest import describe_holds

    rows = [
        {"iclow_id": 118563, "bcode": "35050170", "ordered": "X", "docno": "PO6910-0407"},
        {"iclow_id": 2, "bcode": "01011980", "ordered": "N", "docno": ""},
    ]
    held = {118563: {"docno": "HP6910-31D4", "order_id": "47bf"}}
    found = describe_holds(rows, held)
    assert found["35050170"]["waiting"] is True
    assert found["35050170"]["docs"] == [
        {"docno": "HP6910-31D4", "order_id": "47bf"},
        {"docno": "PO6910-0407", "order_id": ""},
    ]
    assert found["01011980"]["waiting"] is True
    assert found["01011980"]["docs"] == []


def test_visible_waiting_rows_keep_ordered_x_and_link_the_hp():
    from src.hq_po.suggest import visible_waiting_rows

    rows = [
        {"iclow_id": 118563, "bcode": "35050170", "ordered": "X", "docno": "PO6910-0407"},
        {"iclow_id": 9, "bcode": "HELD", "ordered": "N", "docno": ""},
    ]
    held = {118563: {"docno": "HP6910-31D4", "order_id": "47bf"}, 9: {"docno": "HP1", "order_id": "x"}}
    visible = visible_waiting_rows(rows, held)
    assert [row["bcode"] for row in visible] == ["35050170"]
    assert visible[0]["prior_order"] == {"docno": "HP6910-31D4", "order_id": "47bf"}
    assert visible[0]["legacy_docno"] == "PO6910-0407"


def test_without_incoming_duplicates_hides_same_bcode_with_ค้างรับ():
    from src.hq_po.suggest import without_incoming_duplicates

    rows = [
        {"iclow_id": 267654, "bcode": "03052152", "ordered": "N", "qty": 5.0},
        {"iclow_id": 1, "bcode": "01011980", "ordered": "N", "qty": 2.0},
        {"iclow_id": 2, "bcode": "35050170", "ordered": "X", "qty": 1.0},
    ]
    visible = without_incoming_duplicates(rows, {"03052152": 5.0})
    assert [row["bcode"] for row in visible] == ["01011980", "35050170"]


def test_without_incoming_duplicates_keeps_สั่งเพิ่ม_when_wait_exceeds_ค้างรับ():
    from src.hq_po.suggest import without_incoming_duplicates

    rows = [
        {"iclow_id": 10, "bcode": "03052152", "ordered": "N", "qty": 10.0},
        {"iclow_id": 11, "bcode": "01011980", "ordered": "N", "qty": 2.0},
    ]
    visible = without_incoming_duplicates(rows, {"03052152": 5.0})
    assert [row["bcode"] for row in visible] == ["03052152", "01011980"]


def test_without_held_rows_still_filters_incoming_when_supabase_fails(monkeypatch):
    from src.hq_po import suggest

    rows = [
        {"iclow_id": 267654, "bcode": "03052152", "ordered": "N", "docno": "", "qty": 5.0},
        {"iclow_id": 9, "bcode": "01011980", "ordered": "N", "docno": "", "qty": 1.0},
    ]

    def boom(*_a, **_k):
        raise RuntimeError("supabase down")

    monkeypatch.setattr(
        "src.hq_po.db.get_hq_po_supabase_client",
        boom,
    )
    monkeypatch.setattr(
        suggest,
        "fetch_incoming_qty",
        lambda: {"03052152": 5.0},
    )
    visible = suggest._without_held_rows(rows)
    assert [row["bcode"] for row in visible] == ["01011980"]


def test_product_search_reports_an_existing_po_as_not_waiting(monkeypatch):
    from src.hq_po import service

    monkeypatch.setattr(
        service,
        "search_products",
        lambda _q: [{"bcode": "35050170", "descr": "ซีล", "ui": "หน่วย", "qtyoh2": 1}],
    )
    monkeypatch.setattr(service, "fetch_bcode_suppliers", lambda _codes: ({}, {}))
    monkeypatch.setattr(
        service,
        "lookup_holds",
        lambda _codes: {"35050170": {"waiting": False, "docs": ["HP6910-31D4", "PO6910-0407"]}},
    )
    monkeypatch.setattr(
        "src.hq_po.stock.fetch_dual_stock",
        lambda _codes, refresh=False: ({}, {}, False),
    )
    item = service.product_search_payload("35050170")["products"][0]
    assert item["waiting"] is False
    assert item["hold_docs"] == ["HP6910-31D4", "PO6910-0407"]
    assert "อยู่ในใบสั่งแล้ว" in page()
    assert 'id="poBox"' in page()
    assert "data-po=" in page()


def test_product_search_skips_a_short_query():
    from src.hq_po.iclow_read import search_products

    assert search_products("a") == []
    assert search_products("  ") == []


def test_vendor_insight_rebuilds_on_hand_before_listing(monkeypatch):
    from src.hq_po import service

    seen: dict[str, object] = {}

    def dual(codes, refresh=False):
        seen["refresh"] = refresh
        seen["codes"] = list(codes)
        return (
            {"13051176": {"qtyoh2": 11, "mtp2": 1, "blocked": False}},
            {"13051176": {"qtyoh2": 3, "mtp2": 1}},
            True,
        )

    monkeypatch.setattr(service, "fetch_vendor_names", lambda _codes: {"SKM": "สุกมล"})
    monkeypatch.setattr(
        service,
        "load_insight_policies_for_supplier",
        lambda *_args: {"13051176": {"bcode": "13051176", "safe_holding_qty": 7}},
    )
    monkeypatch.setattr(service, "fetch_to_order_rows", lambda: [])
    monkeypatch.setattr(service, "fetch_incoming_qty", lambda: {})
    monkeypatch.setattr(service, "insight_only_lines", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(service, "attach_catalog", lambda _items: None)
    monkeypatch.setattr("src.hq_po.stock.fetch_dual_stock", dual)
    monkeypatch.setattr("src.hq_po.stock.fetch_parts9_qty", lambda _codes: {})

    payload = service.vendor_insight_payload("SKM")

    assert payload["items"] == []
    assert seen["refresh"] is True
    assert seen["codes"] == ["13051176"]


def test_vendor_history_skips_products_already_waiting(monkeypatch):
    from src.hq_po import service

    monkeypatch.setattr(service, "fetch_vendor_names", lambda _codes: {"RR": "รุ่งโรจน์"})
    monkeypatch.setattr(
        service,
        "fetch_ordered_product_rows",
        lambda _acct: [
            {"bcode": "A1", "last_date": "2026-09-01", "bills": 2},
            {"bcode": "B2", "last_date": "2026-08-01", "bills": 1},
        ],
    )
    monkeypatch.setattr(service, "fetch_sheet_products", lambda _codes: {"B2": {"descr": "past", "ui": "ชิ้น"}})
    monkeypatch.setattr(service, "fetch_unordered_bcodes", lambda _codes: {"A1"})
    monkeypatch.setattr(
        "src.hq_po.stock.fetch_dual_stock",
        lambda _codes, refresh=False: ({"B2": {"qtyoh2": 1, "mtp2": 1}}, {"B2": {"qtyoh2": 0, "mtp2": 1}}, True),
    )
    monkeypatch.setattr("src.hq_po.stock.fetch_parts9_qty", lambda _codes: {})
    payload = service.vendor_ordered_payload("RR")
    assert [item["bcode"] for item in payload["items"]] == ["B2"]
    assert payload["items"][0]["propose_meta"]["iclow_origin"] == "history"
    assert payload["items"][0]["vendor"] == "RR"


def test_refresh_qtyoh2_syncs_both_sites(monkeypatch):
    import src.db.qtyoh2_ledger as ledger
    import src.parts9_explorer.db as explorer_db
    from src.hq_po.stock import fetch_dual_stock, refresh_qtyoh2

    monkeypatch.setattr(ledger, "qtyoh2_sync_on_read_enabled", lambda: True)
    engines = {"hq": object(), "syp": object()}
    monkeypatch.setattr(explorer_db, "get_site_writer_engine", lambda site: engines[site])
    seen: list[tuple[tuple[str, ...], object]] = []

    def sync(codes, *, engine):
        seen.append((tuple(codes), engine))
        return [type("Row", (), {"bcode": code, "skipped": False})() for code in codes]

    monkeypatch.setattr(ledger, "sync_qtyoh2_from_ledger_many", sync)
    from src.hq_po import stock as stock_mod

    stock_mod._fresh_until.clear()
    refresh_qtyoh2(["A1", "A1", " B2 "])
    assert {engine for _, engine in seen} == set(engines.values())
    assert {codes for codes, _ in seen} == {("A1", "B2")}
    seen.clear()
    refresh_qtyoh2(["A1", "B2"])
    assert seen == []

    seen.clear()
    monkeypatch.setattr(ledger, "qtyoh2_sync_on_read_enabled", lambda: False)
    refresh_qtyoh2(["A1"])
    assert seen == []

    order: list[str] = []
    monkeypatch.setattr(
        "src.hq_po.stock.refresh_qtyoh2",
        lambda codes, sites=("hq", "syp"): order.append("refresh"),
    )
    import src.transfer.parts9 as parts9

    monkeypatch.setattr(parts9, "_fetch_icmas_chunked", lambda site, codes: order.append(site) or {})
    fetch_dual_stock(["A1"], refresh=True)
    assert order[0] == "refresh"
    fetch_dual_stock(["A1"])
    assert order.count("refresh") == 1


def test_preflight_confirm_flags_recommend_change(monkeypatch):
    from src.hq_po import service

    monkeypatch.setattr("src.hq_po.stock.refresh_qtyoh2", lambda _codes: None)
    monkeypatch.setattr(service, "fetch_incoming_qty", lambda: {})
    monkeypatch.setattr(
        "src.hq_po.stock.fetch_dual_stock",
        lambda _codes, refresh=False: (
            {"30051110": {"qtyoh2": 10, "qtymin": 3, "mtp2": 1}},
            {"30051110": {"qtyoh2": 1, "mtp2": 1}},
            True,
        ),
    )
    monkeypatch.setattr(
        service,
        "load_insight_policies_for",
        lambda _codes: {
            "30051110": {
                "bcode": "30051110",
                "safe_holding_qty": 13.82,
                "suggested_order_qty": 14,
                "dead_stock": "no",
                "generated_at": "2026-12-18T22:34:24+07:00",
            }
        },
    )
    payload = service.preflight_confirm_lines(
        [{"bcode": "30051110", "qty": 11, "source": "insight"}]
    )
    assert payload["stock_ok"] is True
    item = payload["items"][0]
    assert item["bcode"] == "30051110"
    assert item["source"] == "insight"
    assert item["hq_qtyoh2"] == 10
    assert item["syp_qtyoh2"] == 1
    assert item["changed"] is True
    assert "recommend_changed" in item["change_reasons"]
    assert item["recommend_qty"] == 3.0


def test_preflight_iclow_does_not_use_ai_or_warn_at_L(monkeypatch):
    """รอสั่งปกติ: HQ ≤ L stays eligible; stale/missing AI is not stock_covered."""
    from src.hq_po import service

    stock = {
        "08022870": {"qtyoh2": 2, "qtymin": 2, "mtp2": 1},
        "13010021": {"qtyoh2": 2, "qtymin": 2, "mtp2": 1},
        "13050642": {"qtyoh2": 2, "qtymin": 2, "mtp2": 1},
        "13052548": {"qtyoh2": 0, "qtymin": 1, "mtp2": 1},
        "13052116": {"qtyoh2": 1, "qtymin": 1, "mtp2": 1},
    }
    syp = {code: {"qtyoh2": 3 if code != "13052116" else 1, "mtp2": 1} for code in stock}
    loaded: list[list[str]] = []

    monkeypatch.setattr("src.hq_po.stock.refresh_qtyoh2", lambda _codes: None)
    monkeypatch.setattr(service, "fetch_incoming_qty", lambda: {})
    monkeypatch.setattr(
        "src.hq_po.stock.fetch_dual_stock",
        lambda codes, refresh=False: (
            {c: stock[c] for c in codes},
            {c: syp[c] for c in codes},
            True,
        ),
    )

    def load_policies(codes):
        loaded.append(list(codes))
        raise AssertionError("iclow preflight must not load AI policies")

    monkeypatch.setattr(service, "load_insight_policies_for", load_policies)

    payload = service.preflight_confirm_lines(
        [
            {"bcode": "08022870", "qty": 2, "source": "iclow", "iclow_id": 1},
            {"bcode": "13010021", "qty": 4, "source": "iclow", "iclow_id": 2},
            {"bcode": "13050642", "qty": 4, "source": "iclow", "iclow_id": 3},
            {"bcode": "13052548", "qty": 3, "source": "iclow", "iclow_id": 4},
            {"bcode": "13052116", "qty": 4, "source": "iclow", "iclow_id": 5},
        ]
    )
    assert payload["stock_ok"] is True
    assert loaded == []
    by_code = {item["bcode"]: item for item in payload["items"]}
    for code in stock:
        item = by_code[code]
        assert item["changed"] is False
        assert item["change_reasons"] == []
        assert item["recommend_qty"] is None
        assert "stock_covered" not in item["change_reasons"]


def test_preflight_iclow_warns_only_when_hq_above_L_or_incoming(monkeypatch):
    from src.hq_po import service

    monkeypatch.setattr("src.hq_po.stock.refresh_qtyoh2", lambda _codes: None)
    monkeypatch.setattr(service, "fetch_incoming_qty", lambda: {"A1": 5.0})
    monkeypatch.setattr(
        "src.hq_po.stock.fetch_dual_stock",
        lambda _codes, refresh=False: (
            {
                "A1": {"qtyoh2": 4, "qtymin": 2, "mtp2": 1},
                "B1": {"qtyoh2": 2, "qtymin": 2, "mtp2": 1},
            },
            {"A1": {"qtyoh2": 0, "mtp2": 1}, "B1": {"qtyoh2": 0, "mtp2": 1}},
            True,
        ),
    )
    monkeypatch.setattr(service, "load_insight_policies_for", lambda _codes: {})

    payload = service.preflight_confirm_lines(
        [
            {"bcode": "A1", "qty": 2, "source": "iclow"},
            {"bcode": "B1", "qty": 2, "source": "iclow"},
        ]
    )
    by_code = {item["bcode"]: item for item in payload["items"]}
    assert by_code["A1"]["changed"] is True
    assert set(by_code["A1"]["change_reasons"]) == {"above_l", "has_incoming"}
    assert by_code["B1"]["changed"] is False
    assert by_code["B1"]["change_reasons"] == []


def test_preflight_stale_ai_policy_is_not_stock_covered(monkeypatch):
    from src.hq_po import service

    monkeypatch.setattr("src.hq_po.stock.refresh_qtyoh2", lambda _codes: None)
    monkeypatch.setattr(service, "fetch_incoming_qty", lambda: {})
    monkeypatch.setattr(
        "src.hq_po.stock.fetch_dual_stock",
        lambda _codes, refresh=False: (
            {"13052548": {"qtyoh2": 0, "qtymin": 1, "mtp2": 1}},
            {"13052548": {"qtyoh2": 3, "mtp2": 1}},
            True,
        ),
    )
    monkeypatch.setattr(
        service,
        "load_insight_policies_for",
        lambda _codes: {
            "13052548": {
                "bcode": "13052548",
                "safe_holding_qty": 1.0,
                "suggested_order_qty": 1,
                "dead_stock": "no",
                "generated_at": "2026-11-19T10:00:00+07:00",
            }
        },
    )
    payload = service.preflight_confirm_lines(
        [{"bcode": "13052548", "qty": 3, "source": "insight"}]
    )
    item = payload["items"][0]
    assert item["changed"] is False
    assert item["change_reasons"] == []
    assert item["recommend_qty"] is None


def test_preflight_manual_add_ignores_ai(monkeypatch):
    from src.hq_po import service

    loaded: list[list[str]] = []
    monkeypatch.setattr("src.hq_po.stock.refresh_qtyoh2", lambda _codes: None)
    monkeypatch.setattr(service, "fetch_incoming_qty", lambda: {})
    monkeypatch.setattr(
        "src.hq_po.stock.fetch_dual_stock",
        lambda _codes, refresh=False: (
            {"X1": {"qtyoh2": 20, "qtymin": 1, "mtp2": 1}},
            {"X1": {"qtyoh2": 0, "mtp2": 1}},
            True,
        ),
    )

    def load_policies(codes):
        loaded.append(list(codes))
        return {}

    monkeypatch.setattr(service, "load_insight_policies_for", load_policies)
    payload = service.preflight_confirm_lines(
        [{"bcode": "X1", "qty": 5, "source": "catalog"}]
    )
    assert loaded == []
    item = payload["items"][0]
    assert item["changed"] is False
    assert item["change_reasons"] == []


def test_confirm_stamps_iclow_before_supabase_order(monkeypatch):
    """A stamp failure must not leave a canceled phantom PO while lines stay on รอสั่ง."""
    from src.hq_po import service

    class Settings:
        stamp_enabled = True

    live = {
        9: {
            "iclow_id": 9,
            "bcode": "A1",
            "descr": "part",
            "qty": 2,
            "ui": "ชิ้น",
            "vendor": "V1",
            "ordered": "N",
            "received": "N",
            "canceled": "N",
        }
    }
    events: list[str] = []

    def stamp(lines, *, docno):
        events.append(f"stamp:{docno}")
        raise HqPoError("stamp_conflict", "สั่ง A1 ไม่ได้ เพราะแถว ICLOW เปลี่ยนไปแล้ว")

    def insert(*_args, **_kwargs):
        events.append("insert_order")
        raise AssertionError("Supabase order must not be written before ICLOW stamp succeeds")

    monkeypatch.setattr(service, "get_hq_po_settings", lambda: Settings())
    monkeypatch.setattr(service, "get_hq_po_supabase_client", lambda: object())
    monkeypatch.setattr(service, "fetch_iclow_by_ids", lambda _ids: live)
    monkeypatch.setattr(service, "open_lines_for_iclow", lambda _client, _ids: {})
    monkeypatch.setattr(service, "_release_returned_lines", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(service, "fetch_sheet_products", lambda _codes: {})
    monkeypatch.setattr(service, "_assert_supplier_choices", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(service, "_assert_orderable_vendors", lambda _lines: None)
    monkeypatch.setattr(service, "_vendor_name", lambda acct, hinted: hinted or acct)
    monkeypatch.setattr(service, "make_short_id", lambda: "AAAA1111")
    monkeypatch.setattr(service, "stamp_ordered", stamp)
    monkeypatch.setattr(service, "insert_order", insert)
    monkeypatch.setattr(service, "insert_ordered_lines", lambda *_args, **_kwargs: [])
    monkeypatch.setattr(service, "mark_order_canceled", lambda *_args, **_kwargs: events.append("canceled"))

    expected = make_docno("AAAA1111")
    try:
        service.confirm_order(
            vendor="V1",
            vendor_name="Vendor",
            lines=[{"iclow_id": 9, "qty": 2, "vendor": "V1"}],
            ordered_by="tester",
        )
    except HqPoError as exc:
        assert exc.code == "stamp_conflict"
    else:
        raise AssertionError("expected stamp_conflict")
    assert events == [f"stamp:{expected}"]
    assert "insert_order" not in events
    assert "canceled" not in events


def test_confirm_reverts_stamp_when_supabase_write_fails(monkeypatch):
    from src.hq_po import service

    class Settings:
        stamp_enabled = True

    live = {
        9: {
            "iclow_id": 9,
            "bcode": "A1",
            "descr": "part",
            "qty": 2,
            "ui": "ชิ้น",
            "vendor": "V1",
            "ordered": "N",
            "received": "N",
            "canceled": "N",
        }
    }
    events: list[str] = []

    monkeypatch.setattr(service, "get_hq_po_settings", lambda: Settings())
    monkeypatch.setattr(service, "get_hq_po_supabase_client", lambda: object())
    monkeypatch.setattr(service, "fetch_iclow_by_ids", lambda _ids: live)
    monkeypatch.setattr(service, "open_lines_for_iclow", lambda _client, _ids: {})
    monkeypatch.setattr(service, "_release_returned_lines", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(service, "fetch_sheet_products", lambda _codes: {})
    monkeypatch.setattr(service, "_assert_supplier_choices", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(service, "_assert_orderable_vendors", lambda _lines: None)
    monkeypatch.setattr(service, "_vendor_name", lambda acct, hinted: hinted or acct)
    monkeypatch.setattr(service, "make_short_id", lambda: "BBBB2222")
    monkeypatch.setattr(
        service,
        "stamp_ordered",
        lambda lines, docno: events.append(f"stamp:{docno}"),
    )
    monkeypatch.setattr(
        service,
        "revert_ordered",
        lambda lines, docno: events.append(f"revert:{docno}"),
    )
    monkeypatch.setattr(
        service,
        "insert_order",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("supabase down")),
    )
    monkeypatch.setattr(service, "insert_ordered_lines", lambda *_args, **_kwargs: [])

    expected = make_docno("BBBB2222")
    try:
        service.confirm_order(
            vendor="V1",
            vendor_name="Vendor",
            lines=[{"iclow_id": 9, "qty": 2, "vendor": "V1"}],
            ordered_by="tester",
        )
    except HqPoError as exc:
        assert exc.code == "supabase_write"
    else:
        raise AssertionError("expected supabase_write")
    assert events == [f"stamp:{expected}", f"revert:{expected}"]


def test_restore_stamp_failed_order_restamps_surviving_lines(monkeypatch):
    from src.hq_po import service

    class Settings:
        stamp_enabled = True

    order = {
        "order_id": "o1",
        "docno": "HP6911-2744",
        "vendor_acctno": "7VP",
        "status": "canceled",
        "cancel_reason": "stamp_failed",
        "lines": [
            {
                "line_id": "l1",
                "iclow_id": 265029,
                "bcode": "15013130",
                "qty": 2,
                "ui": "หน่วย",
                "canceled_at": "2026-11-27T00:54:34+00:00",
            },
            {
                "line_id": "l2",
                "iclow_id": 265048,
                "bcode": "15010210",
                "qty": 10,
                "ui": "ตับ",
                "canceled_at": "2026-11-27T00:54:34+00:00",
            },
            {
                "line_id": "l3",
                "iclow_id": 254840,
                "bcode": "15010867",
                "qty": 2,
                "ui": "หน่วย",
                "canceled_at": "2026-11-27T00:54:34+00:00",
            },
        ],
    }
    live = {
        265029: {
            "iclow_id": 265029,
            "bcode": "15013130",
            "qty": 2,
            "ui": "หน่วย",
            "vendor": "VP",
            "ordered": "N",
            "received": "N",
            "canceled": "N",
        },
        254840: {
            "iclow_id": 254840,
            "bcode": "15010867",
            "qty": 2,
            "ui": "หน่วย",
            "vendor": "7VP",
            "ordered": "N",
            "received": "N",
            "canceled": "N",
        },
    }
    events: list[tuple] = []

    monkeypatch.setattr(service, "get_hq_po_settings", lambda: Settings())
    monkeypatch.setattr(service, "get_hq_po_supabase_client", lambda: object())
    monkeypatch.setattr(service, "get_order", lambda _client, _order_id: order)
    monkeypatch.setattr(service, "fetch_iclow_by_ids", lambda _ids: live)
    monkeypatch.setattr(service, "open_lines_for_iclow", lambda _client, _ids: {})
    monkeypatch.setattr(
        service,
        "stamp_ordered",
        lambda lines, docno: events.append(("stamp", docno, [line["iclow_id"] for line in lines])),
    )
    monkeypatch.setattr(
        service,
        "reopen_stamp_failed_order",
        lambda _client, order_id, line_ids: events.append(("reopen", order_id, list(line_ids))),
    )
    monkeypatch.setattr(
        service,
        "delete_waiting_drafts",
        lambda _client, iclow_ids: events.append(("drafts", list(iclow_ids))),
    )
    monkeypatch.setattr(
        service,
        "get_open_order",
        lambda order_id: {
            "order_id": order_id,
            "docno": "HP6911-2744",
            "status": "ordered",
            "lines": [line for line in order["lines"] if line["line_id"] in {"l1", "l3"}],
        },
    )

    result = service.restore_stamp_failed_order("o1")
    assert result["status"] == "ordered"
    assert result["restored_line_ids"] == ["l1", "l3"]
    assert result["skipped"][0]["bcode"] == "15010210"
    assert events[0][0] == "stamp"
    assert events[0][1] == "HP6911-2744"
    assert events[0][2] == [265029, 254840]
    assert events[1] == ("reopen", "o1", ["l1", "l3"])
    assert events[2][0] == "drafts"


def test_cancel_line_returns_the_row_to_iclow(monkeypatch):
    from src.hq_po import service

    class Settings:
        stamp_enabled = True

    order = {
        "order_id": "o1",
        "status": "ordered",
        "docno": "HP6910-AAAA",
        "lines": [
            {
                "line_id": "l1",
                "iclow_id": 9,
                "bcode": "A1",
                "canceled_at": None,
                "propose_meta": {"iclow_origin": "created"},
            },
            {
                "line_id": "l2",
                "iclow_id": 10,
                "bcode": "B2",
                "canceled_at": None,
            },
        ],
    }
    monkeypatch.setattr(service, "get_hq_po_settings", lambda: Settings())
    monkeypatch.setattr(service, "get_hq_po_supabase_client", lambda: object())
    monkeypatch.setattr(service, "get_order", lambda _client, _order_id: order)
    monkeypatch.setattr(
        service,
        "fetch_iclow_by_ids",
        lambda _ids: {
            9: {"iclow_id": 9, "bcode": "A1", "ordered": "Y", "received": "N", "docno": "HP6910-AAAA"}
        },
    )
    reverted: list[tuple[list, str]] = []
    marked: list[tuple] = []
    def _do_not_retire(*_args, **_kwargs):
        raise AssertionError("created row must return to ICLOW")

    monkeypatch.setattr(service, "revert_ordered", lambda lines, docno: reverted.append((lines, docno)))
    monkeypatch.setattr(service, "cancel_created", _do_not_retire)
    monkeypatch.setattr(
        service,
        "mark_line_canceled",
        lambda client, order_id, line_id, reason=None: marked.append((order_id, line_id, reason)),
    )
    service.cancel_order_line("o1", "l1")
    assert reverted[0][1] == "HP6910-AAAA"
    assert reverted[0][0][0]["iclow_id"] == 9
    assert marked == [("o1", "l1", "line_canceled")]

    monkeypatch.setattr(
        service,
        "fetch_iclow_by_ids",
        lambda _ids: {
            9: {"iclow_id": 9, "bcode": "A1", "ordered": "Y", "received": "Y", "docno": "HP6910-AAAA"}
        },
    )
    try:
        service.cancel_order_line("o1", "l1")
    except HqPoError as exc:
        assert exc.code == "already_received"
    else:
        raise AssertionError("expected already_received")


class _DismissResult:
    def __init__(self, row=None, rowcount=1):
        self.rowcount = rowcount
        self._row = row

    def mappings(self):
        return self

    def first(self):
        return self._row


class _DismissConn:
    def __init__(self, row, *, icmas_count=1, iclow_count=1):
        self.row = row
        self.icmas_count = icmas_count
        self.iclow_count = iclow_count
        self.sql: list[tuple[str, dict | None]] = []

    def execute(self, statement, params=None):
        query = str(statement)
        self.sql.append((query, params))
        if "SELECT" in query:
            return _DismissResult(self.row)
        if "ICMAS" in query:
            return _DismissResult(rowcount=self.icmas_count)
        return _DismissResult(rowcount=self.iclow_count)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


class _DismissEngine:
    def __init__(self, conn):
        self.conn = conn

    def begin(self):
        return self.conn


def test_dismiss_waiting_sets_low_stock_and_cancels_open_iclow(monkeypatch):
    from src.hq_po import stamp

    conn = _DismissConn(
        {
            "ID": 7,
            "BCODE": "A1",
            "ORDERED": "N",
            "RECEIVED": "N",
            "CANCELED": "N",
            "QTYMIN": 5,
        },
        iclow_count=2,
    )
    monkeypatch.setattr(stamp, "_engine", lambda: _DismissEngine(conn))
    result = stamp.dismiss_waiting(7)
    assert result == {
        "iclow_id": 7,
        "bcode": "A1",
        "qtymin": -1,
        "qtymin_before": 5,
        "iclow_canceled": 2,
    }
    updates = [query for query, _params in conn.sql if "UPDATE" in query]
    assert any("QTYMIN = -1" in query and "ICMAS" in query for query in updates)
    assert any("CANCELED = 'Y'" in query and "ICLOW" in query for query in updates)
    assert all(params["bcode"] == "A1" for query, params in conn.sql if "UPDATE" in query)


def test_cancel_waiting_marks_only_that_iclow_row(monkeypatch):
    from src.hq_po import stamp

    conn = _DismissConn(
        {"ID": 7, "BCODE": "A1", "ORDERED": "N", "RECEIVED": "N", "CANCELED": "N"}
    )
    monkeypatch.setattr(stamp, "_engine", lambda: _DismissEngine(conn))
    result = stamp.cancel_waiting(7)
    assert result == {"iclow_id": 7, "bcode": "A1", "canceled": True}
    updates = [query for query, params in conn.sql if "UPDATE" in query]
    assert len(updates) == 1
    assert "CANCELED = 'Y'" in updates[0]
    assert "ICMAS" not in updates[0]
    assert "QTYMIN" not in updates[0]
    assert conn.sql[-1][1] == {"iclow_id": 7}


def test_cancel_waiting_refuses_a_line_already_ordered(monkeypatch):
    from src.hq_po import stamp

    conn = _DismissConn(
        {"ID": 7, "BCODE": "A1", "ORDERED": "Y", "RECEIVED": "N", "CANCELED": "N"}
    )
    monkeypatch.setattr(stamp, "_engine", lambda: _DismissEngine(conn))
    try:
        stamp.cancel_waiting(7)
    except HqPoError as exc:
        assert exc.code == "already_ordered"
    else:
        raise AssertionError("expected already_ordered")
    assert not any("UPDATE" in query for query, _params in conn.sql)


def test_cancel_waiting_line_requires_the_stamp_flag(monkeypatch):
    from src.hq_po import service

    class _Settings:
        stamp_enabled = False

    monkeypatch.setattr(service, "get_hq_po_settings", lambda: _Settings())
    try:
        service.cancel_waiting_line(7)
    except HqPoError as exc:
        assert exc.code == "stamp_disabled"
    else:
        raise AssertionError("expected stamp_disabled")


class _QtyminConn:
    def __init__(self, *, icmas_count=1, before=None, after=None):
        self.icmas_count = icmas_count
        self.before = before if before is not None else {"QTYMIN": 4}
        self.after = after or {"QTYGET": 0, "QTYMIN": 8, "QTYOH2": 2}
        self.sql: list[tuple[str, dict | None]] = []
        self._selects = 0

    def execute(self, statement, params=None):
        query = str(statement)
        self.sql.append((query, params))
        if "UPDATE" in query:
            return _DismissResult(rowcount=self.icmas_count)
        self._selects += 1
        if self._selects == 1 and "QTYMIN" in query and "QTYGET" not in query:
            return _DismissResult(self.before)
        return _DismissResult(self.after)

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False


def test_update_qtymin_writes_positive_low_stock(monkeypatch):
    from src.hq_po import stamp

    conn = _QtyminConn(after={"QTYGET": 0, "QTYMIN": 8, "QTYOH2": 2})
    ensure_calls: list[tuple[str, float]] = []

    def fake_ensure(conn_arg, *, bcode, qtyoh, on=None):
        ensure_calls.append((bcode, qtyoh))
        assert conn_arg is conn
        return 42

    monkeypatch.setattr(stamp, "_engine", lambda site="hq": _DismissEngine(conn))
    monkeypatch.setattr(
        "src.transfer.writers.iclow_low.ensure_hq_low_stock_iclow",
        fake_ensure,
    )
    result = stamp.update_qtymin("A1", 8)
    assert result == {
        "bcode": "A1",
        "qtymin": 8.0,
        "qtymin_before": 4,
        "parts9_qty": 6.0,
        "waiting_iclow_id": 42,
    }
    assert ensure_calls == [("A1", 2.0)]
    updates = [(query, params) for query, params in conn.sql if "UPDATE" in query]
    assert len(updates) == 1
    assert "QTYMIN = :qtymin" in updates[0][0]
    assert updates[0][1] == {"bcode": "A1", "qtymin": 8.0}
    assert "SELECT" in conn.sql[0][0]
    assert conn.sql[0][1] == {"bcode": "A1"}


def test_update_qtymin_refuses_zero_and_other_negatives():
    from src.hq_po import stamp

    for bad in (0, -3.5, -2):
        try:
            stamp.update_qtymin("A1", bad)
        except HqPoError as exc:
            assert exc.code == "missing"
            assert "มากกว่า 0" in str(exc) or "-1" in str(exc)
        else:
            raise AssertionError(f"expected refusal for {bad}")


def test_update_qtymin_allows_do_not_restock(monkeypatch):
    from src.hq_po import stamp

    conn = _QtyminConn(after={"QTYGET": 0, "QTYMIN": -1, "QTYOH2": 0})
    ensure_calls: list[object] = []

    def fake_ensure(*_args, **_kwargs):
        ensure_calls.append(True)
        return 99

    monkeypatch.setattr(stamp, "_engine", lambda site="hq": _DismissEngine(conn))
    monkeypatch.setattr(
        "src.transfer.writers.iclow_low.ensure_hq_low_stock_iclow",
        fake_ensure,
    )
    result = stamp.update_qtymin("A1", -1, site="syp")
    assert result == {
        "bcode": "A1",
        "qtymin": -1.0,
        "qtymin_before": 4,
        "parts9_qty": None,
        "waiting_iclow_id": None,
    }
    assert ensure_calls == []
    updates = [(query, params) for query, params in conn.sql if "UPDATE" in query]
    assert len(updates) == 1
    assert "QTYMIN = :qtymin" in updates[0][0]
    assert updates[0][1] == {"bcode": "A1", "qtymin": -1.0}


def test_update_qtymin_skips_waiting_when_stock_still_above_l(monkeypatch):
    from src.hq_po import stamp

    conn = _QtyminConn(after={"QTYGET": 0, "QTYMIN": 3, "QTYOH2": 10})
    monkeypatch.setattr(stamp, "_engine", lambda site="hq": _DismissEngine(conn))
    monkeypatch.setattr(
        "src.transfer.writers.iclow_low.ensure_hq_low_stock_iclow",
        lambda *_args, **_kwargs: None,
    )
    result = stamp.update_qtymin("A1", 3)
    assert result["waiting_iclow_id"] is None
    assert result["parts9_qty"] is None


def test_apply_confirm_qtymin_writes_only_positive_overrides(monkeypatch):
    from src.hq_po import service

    writes = []

    def fake_update(bcode, qtymin):
        writes.append((bcode, qtymin))
        return {"bcode": bcode, "qtymin": qtymin, "qtymin_before": 1}

    monkeypatch.setattr(service, "update_qtymin_icmas", fake_update)
    monkeypatch.setattr(service, "_record_waiting_audit", lambda **kw: None)
    service._apply_confirm_qtymin(
        [
            {"bcode": "A1", "qtymin": 8},
            {"bcode": "A1", "qtymin": 9},
            {"bcode": "B2"},
            {"bcode": "C3", "qtymin": -1},
            {"bcode": "D4", "qtymin": 0},
            {"bcode": "E5", "qtymin": 3.5},
        ]
    )
    assert writes == [("A1", 8), ("E5", 3.5)]


def test_mark_no_reorder_sets_l_minus_one_without_touching_iclow(monkeypatch):
    from src.hq_po import stamp

    conn = _QtyminConn(before={"QTYMIN": 3}, after={"QTYGET": 0, "QTYMIN": -1, "QTYOH2": 0})
    monkeypatch.setattr(stamp, "_engine", lambda: _DismissEngine(conn))
    result = stamp.mark_no_reorder("OLD1")
    assert result == {"bcode": "OLD1", "qtymin": -1, "qtymin_before": 3}
    updates = [query for query, _params in conn.sql if "UPDATE" in query]
    assert len(updates) == 1
    assert "QTYMIN = -1" in updates[0]
    assert "ICLOW" not in updates[0]
    assert conn.sql[0][1] == {"bcode": "OLD1"}
    assert "SELECT" in conn.sql[0][0]


def test_retire_original_codes_dedupes_and_skips_self():
    from src.hq_po import service

    codes = service._retire_original_codes(
        [
            {"bcode": "NEW1", "propose_meta": {"retire_original": "OLD1"}},
            {"bcode": "NEW2", "retire_original": "OLD1"},
            {"bcode": "OLD2", "propose_meta": {"retire_original": "OLD2"}},
            {"bcode": "NEW3"},
            {"bcode": "NEW4", "propose_meta": {"retire_original": "OLD3"}},
        ]
    )
    assert codes == ["OLD1", "OLD3"]


def test_apply_confirm_retire_original_marks_no_reorder(monkeypatch):
    from src.hq_po import service

    writes = []
    monkeypatch.setattr(
        service,
        "mark_no_reorder_icmas",
        lambda bcode: writes.append(bcode) or {"bcode": bcode, "qtymin": -1},
    )
    service._apply_confirm_retire_original(["OLD1", "OLD2"])
    assert writes == ["OLD1", "OLD2"]


def test_plan_created_carries_qtymin_override():
    from src.hq_po.guards import plan_created

    planned = plan_created(
        [{"bcode": "A1", "qty": 2, "vendor": "V1", "qtymin": 10}],
        {"A1": {"bcode": "A1", "qty": 1, "vendor": "V1", "propose_meta": {}}},
        vendor="V1",
    )
    assert planned[0]["qtymin"] == 10.0
    planned_plain = plan_created(
        [{"bcode": "A1", "qty": 2, "vendor": "V1"}],
        {"A1": {"bcode": "A1", "qty": 1, "vendor": "V1", "propose_meta": {}}},
        vendor="V1",
    )
    assert "qtymin" not in planned_plain[0]


def test_update_product_qtymin_requires_the_stamp_flag(monkeypatch):
    from src.hq_po import service

    class _Settings:
        stamp_enabled = False

    monkeypatch.setattr(service, "get_hq_po_settings", lambda: _Settings())
    try:
        service.update_product_qtymin("A1", 5)
    except HqPoError as exc:
        assert exc.code == "stamp_disabled"
    else:
        raise AssertionError("expected stamp_disabled")


def test_dismiss_waiting_refuses_a_line_already_ordered(monkeypatch):
    from src.hq_po import stamp

    conn = _DismissConn(
        {"ID": 7, "BCODE": "A1", "ORDERED": "Y", "RECEIVED": "N", "CANCELED": "N"}
    )
    monkeypatch.setattr(stamp, "_engine", lambda: _DismissEngine(conn))
    try:
        stamp.dismiss_waiting(7)
    except HqPoError as exc:
        assert exc.code == "already_ordered"
    else:
        raise AssertionError("expected already_ordered")
    assert not any("UPDATE" in query for query, _params in conn.sql)


def test_dismiss_waiting_line_requires_the_stamp_flag(monkeypatch):
    from src.hq_po import service

    class _Settings:
        stamp_enabled = False

    monkeypatch.setattr(service, "get_hq_po_settings", lambda: _Settings())
    try:
        service.dismiss_waiting_line(7)
    except HqPoError as exc:
        assert exc.code == "stamp_disabled"
    else:
        raise AssertionError("expected stamp_disabled")


def test_page_confirms_before_removing_a_waiting_line():
    html = page(user_name="Pannawit", stamp_enabled=True)
    assert "data-dismiss" in html
    assert "นำออก" in html
    assert "ตั้งสต็อกต่ำเป็น -1" in html
    assert "ไม่ขึ้นในรายการรอสั่งอีก" in html
    assert "data-cancel-waiting" in html
    assert "cancelWaiting" in html
    assert '+ "/cancel"' in html
    assert "HQ เกิน L" in html
    assert "stockRecovered" in html
    assert "hq > L" in html
    assert "/hq-po/api/waiting/" in html
    assert 'row.source === "iclow"' in html
    assert "ต้องเลือกเจ้าหนี้" in html
    assert "บริษัทนี้สินค้าหมด" in html
    tools_fn = html.split("function productTools", 1)[1].split("function qtyCell", 1)[0]
    assert "data-unblock=" in tools_fn
    assert "data-clear-block=" in tools_fn
    assert "สั่งย้ำเจ้าเดิม" in tools_fn
    assert "มีสินค้าแล้ว" not in tools_fn
    assert "อยู่หน้ารอสั่งนี้ต่อ" in html
    assert "data-block-ordered" in html
    assert "/hq-po/api/iclow/" in html
    assert "data-l=" in html
    assert "แก้ไขค่า L" in html
    assert "ค่า L" in html
    assert "L ปัจจุบัน" in html
    assert "ไม่สั่งซ้ำ" in html
    assert "function lowStockEdit" in html
    assert "function lowStockLabel" in html
    assert "function draftQtymin" in html
    assert "function catalogLowStockHtml" in html
    assert "lowStockEdit(row)" in html.split("function productTools", 1)[1].split("function linesHead", 1)[0]
    assert "lowStockEdit" not in html.split("function qtyCell", 1)[1].split("function liveLowStock", 1)[0]
    assert "data-l=" in html.split("function lowStockEdit", 1)[1].split("function stockRecovered", 1)[0]
    assert "data-l=" not in html.split("function lowStockLabel", 1)[1].split("function lowStockEdit", 1)[0]
    assert "data-l=" not in html.split("function stockCellHtml", 1)[1].split("function lineHtml", 1)[0]
    assert "HQ เกิน L" in html.split("function stockCellHtml", 1)[1].split("function lineHtml", 1)[0]
    assert "data-catalog-l" in html
    assert "qtymin" in html
    assert "ต้องมากกว่า 0" in html
    assert "applyDraftLowStock" in html
    assert "saveLowStock" not in html
    assert "lowStockQtyHtml" not in html


def test_page_autosaves_waiting_drafts():
    html = page(user_name="Pannawit", stamp_enabled=True)
    assert "scheduleDraftSave" in html
    assert "flushPendingDrafts" in html
    assert "keepalive: true" in html
    assert "pagehide" in html
    assert "/hq-po/api/drafts/" in html
    assert "/hq-po/api/drafts/extra/" in html
    assert "/hq-po/api/drafts/check" in html
    assert "canDraftSave" in html
    assert "removeExtraDraft" in html
    assert "data-remove-extra" in html
    assert "scheduleDraftSave(added)" in html
    assert "body.qtymin" in html
    assert "order_qtymin" in html
    assert "บันทึกแล้ว" in html
    assert "warnStaleDrafts" in html
    assert "warnConfirmStock" in html
    assert "/hq-po/api/orders/preflight" in html
    assert "source: row.source" in html.split("function warnConfirmStock", 1)[1].split("async function confirmRows", 1)[0]
    assert "above_l" in html
    assert "HQ เกิน L" in html.split("function preflightReasonLabel", 1)[1].split("async function warnConfirmStock", 1)[0]
    assert "softReloadStock" in html
    assert "armStockWatch" in html
    assert "staleFlagLabel" in html
    assert "เปลี่ยนยอดสั่ง" in html
    assert "ยอดค้างสั่ง/สินค้าเปลี่ยน" not in html


def _extract_js_function(html: str, name: str) -> str:
    needle = f"function {name}"
    start = html.index(needle)
    brace = html.index("{", start)
    depth = 0
    for idx in range(brace, len(html)):
        char = html[idx]
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return html[start : idx + 1]
    raise AssertionError(f"unterminated function {name}")


def test_auto_refresh_keeps_picked_order_edits():
    html = page(user_name="Pannawit", stamp_enabled=True)
    reload_fn = html.split("async function softReloadStock", 1)[1].split("function armStockWatch", 1)[0]
    assert "snapshotWorkState" in reload_fn
    assert "restoreWorkState" in reload_fn
    assert "window.scrollTo(0, y)" in reload_fn
    assert "warnConfirmStock" in html
    assert "/hq-po/api/orders/preflight" in html
    assert "45000" in html
    assert "สินค้านี้ไม่เข้าเงื่อนไขสั่งซื้อแล้ว" in html
    assert "lineCanPick" in html.split("function lineHtml", 1)[1].split("function selectAllHtml", 1)[0]
    assert "lineCanPick" in html.split("function selectAllHtml", 1)[1].split("function applyPicked", 1)[0]

    node = shutil.which("node")
    assert node, "node is required to check auto-refresh selection state"
    names = [
        "haystack",
        "validBcode",
        "rowKey",
        "orderableVendor",
        "snapshotWorkState",
        "applyWorkSnap",
        "liveRowQualifies",
        "restoreWorkState",
        "lineCanPick",
        "mergeLiveRows",
    ]
    extracted = "\n".join(_extract_js_function(html, name) for name in names)
    script = f"""
const STAMP = true;
const REFRESH_WARN = "สินค้านี้ไม่เข้าเงื่อนไขสั่งซื้อแล้ว";
const state = {{items: []}};
{extracted}
function freshWaiting(extra) {{
  return Object.assign({{
    iclow_id: 7, source: "iclow", bcode: "A1", descr: "bolt",
    vendor: "V1", vendor_name: "Alpha", confirmable: true, qty: 2, ui: "PCS"
  }}, extra || {{}});
}}
function freshInsight(extra) {{
  return Object.assign({{
    iclow_id: null, source: "insight", bcode: "B2", descr: "nut",
    vendor: "V2", vendor_name: "Beta", confirmable: true, qty: 4, ui: "PCS"
  }}, extra || {{}});
}}

state.items = [
  Object.assign(freshWaiting(), {{picked: true, order_qty: 9, order_ui: "BOX", vendor: "V9", vendor_name: "Nine"}}),
  Object.assign(freshWaiting({{iclow_id: 8, bcode: "A2"}}), {{picked: true, order_qty: 3}}),
  Object.assign(freshInsight(), {{picked: true, order_qty: 6, order_ui: "SET", vendor: "V8", vendor_name: "Eight"}}),
];
const snap = snapshotWorkState();
const liveWaiting = mergeLiveRows([
  freshWaiting({{qty: 5, hq_qtyoh2: 1}}),
  freshWaiting({{iclow_id: 8, bcode: "A2", qty: 3}}),
]);
state.items = state.items.filter(row => row.source !== "insight").concat([freshInsight({{qty: 1, confirmable: true}})]);
const liveKeys = new Set([...liveWaiting, "ai:B2"]);
restoreWorkState(snap, liveKeys);
const waiting = state.items.find(row => row.iclow_id === 7);
const second = state.items.find(row => row.iclow_id === 8);
const insight = state.items.find(row => row.bcode === "B2");
if(!waiting.picked || waiting.order_qty !== 9 || waiting.order_ui !== "BOX" || waiting.vendor !== "V9") {{
  throw new Error("waiting edits lost: " + JSON.stringify(waiting));
}}
if(!second.picked || second.order_qty !== 3) throw new Error("select-all waiting tick lost");
if(!insight.picked || insight.order_qty !== 6 || insight.order_ui !== "SET" || insight.vendor !== "V8") {{
  throw new Error("insight edits lost: " + JSON.stringify(insight));
}}
if(waiting.qty !== 5) throw new Error("live waiting qty was not refreshed");

state.items = [Object.assign(freshWaiting({{iclow_id: null, source: "catalog", bcode: "C3"}}), {{picked: false, order_qty: 2}})];
const extraSnap = snapshotWorkState();
mergeLiveRows([Object.assign(freshWaiting({{iclow_id: null, source: "catalog", bcode: "C3", vendor: "V1"}}), {{picked: true, order_qty: 1}})]);
restoreWorkState(extraSnap, new Set(["ai:C3"]));
if(state.items.length !== 1 || state.items[0].picked || state.items[0].order_qty !== 2) throw new Error("catalog extra selection was reset");

state.items = [Object.assign(freshWaiting(), {{picked: true, order_qty: 4, vendor: "V1"}})];
const goneSnap = snapshotWorkState();
const goneLive = mergeLiveRows([]);
restoreWorkState(goneSnap, goneLive);
const kept = state.items.find(row => row.bcode === "A1");
if(!kept || !kept.picked || kept.refresh_warn !== REFRESH_WARN || kept.order_qty !== 4) {{
  throw new Error("disappeared waiting row was dropped: " + JSON.stringify(state.items));
}}

state.items = [Object.assign(freshInsight(), {{picked: true, order_qty: 6, vendor: "V2"}})];
const aiSnap = snapshotWorkState();
mergeLiveRows([]);
state.items = state.items.filter(row => row.source !== "insight").concat([freshInsight({{confirmable: false, vendor: "V2", qty: 0}})]);
restoreWorkState(aiSnap, new Set(["ai:B2"]));
const warned = state.items.find(row => row.bcode === "B2");
if(!warned.picked || warned.refresh_warn !== REFRESH_WARN || warned.order_qty !== 6 || !lineCanPick(warned)) {{
  throw new Error("unqualified insight row lost its tick: " + JSON.stringify(warned));
}}
console.log("ok");
"""
    proc = subprocess.run([node, "-e", script], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert "ok" in proc.stdout


def test_apply_waiting_draft_overlays_qty_and_vendor():
    from src.hq_po.suggest import apply_waiting_draft, draft_stale_reasons

    item = {
        "iclow_id": 7,
        "bcode": "A1",
        "qty": 2,
        "vendor": "V1",
        "vendor_name": "Alpha",
        "descr": "bolt",
        "ui": "PCS",
    }
    draft = {
        "qty": 5,
        "ui": "BOX",
        "vendor_acctno": "V2",
        "vendor_name": "Beta",
        "qtymin": 12,
        "base_qty": 2,
        "base_vendor": "V1",
        "base_descr": "bolt",
        "updated_at": "2026-11-23T10:00:00+00:00",
        "updated_by": "Pannawit",
    }
    assert draft_stale_reasons(item, draft) == []
    apply_waiting_draft(item, draft)
    assert item["order_qty"] == 5
    assert item["order_ui"] == "BOX"
    assert item["vendor"] == "V2"
    assert item["vendor_name"] == "Beta"
    assert item["order_qtymin"] == 12.0
    assert item["draft"]["saved"] is True
    assert item["draft"]["stale"] is False
    assert item["draft"]["qtymin"] == 12.0

    stale_item = dict(item, qty=9, vendor="V1", descr="bolt v2", order_qty=None)
    reasons = draft_stale_reasons(stale_item, draft)
    assert set(reasons) == {"qty", "product"}
    apply_waiting_draft(stale_item, draft)
    assert stale_item["order_qty"] == 5
    assert stale_item["vendor"] == "V2"
    assert stale_item["draft"]["stale"] is True
    assert set(stale_item["draft"]["stale_reasons"]) == {"qty", "product"}


def test_draft_stale_ignores_vendor_settle_on_refresh():
    from src.hq_po.suggest import apply_waiting_draft, draft_stale_reasons

    draft = {
        "qty": 4,
        "ui": "PCS",
        "vendor_acctno": "BK",
        "vendor_name": "บี.เค.",
        "base_qty": 2,
        "base_vendor": "BK",
        "base_descr": "bolt",
    }
    # settle cleared an unknown placeholder; original ICLOW value is in vendor_raw
    unknown = {
        "iclow_id": 1,
        "qty": 2,
        "vendor": "",
        "vendor_raw": "สั่งเอง",
        "descr": "bolt",
    }
    draft_unknown = dict(draft, base_vendor="สั่งเอง", vendor_acctno="BK")
    assert draft_stale_reasons(unknown, draft_unknown) == []

    # settle stripped a trail note; display vendor is the account
    trail = {
        "iclow_id": 2,
        "qty": 2,
        "vendor": "BK",
        "vendor_raw": "BK1",
        "descr": "bolt",
    }
    assert draft_stale_reasons(trail, draft) == []
    apply_waiting_draft(trail, draft)
    assert trail["order_qty"] == 4
    assert trail["vendor"] == "BK"
    assert trail["draft"]["stale"] is False

    # old draft snapshotted the trail form; live row was rewritten to the account
    rewritten = {"iclow_id": 3, "qty": 2, "vendor": "BK", "descr": "bolt"}
    assert draft_stale_reasons(rewritten, dict(draft, base_vendor="BK1")) == []

    # real vendor change still flags
    changed = {"iclow_id": 4, "qty": 2, "vendor": "V9", "descr": "bolt"}
    assert draft_stale_reasons(changed, draft) == ["vendor"]


def test_save_waiting_draft_writes_shared_row(monkeypatch):
    from src.hq_po import service

    class _Settings:
        stamp_enabled = True

    stored = {}

    monkeypatch.setattr(service, "get_hq_po_settings", lambda: _Settings())
    monkeypatch.setattr(
        service,
        "fetch_iclow_by_ids",
        lambda _ids: {
            7: {
                "iclow_id": 7,
                "bcode": "A1",
                "qty": 2,
                "ui": "PCS",
                "vendor": "V1",
                "descr": "bolt",
                "ordered": "N",
                "canceled": "N",
            }
        },
    )
    monkeypatch.setattr(service, "fetch_live_vendors", lambda codes: {"V1": "Vendor One"} if "V1" in codes else {})
    monkeypatch.setattr(service, "get_hq_po_supabase_client", lambda: object())

    def fake_upsert(_client, row):
        stored.update(row)
        row = dict(row)
        row["updated_at"] = "2026-11-23T10:00:00+00:00"
        return row

    monkeypatch.setattr(service, "upsert_waiting_draft", fake_upsert)
    result = service.save_waiting_draft(
        7,
        qty=8,
        vendor="V2",
        vendor_name="Beta",
        ui="BOX",
        updated_by="Pannawit",
    )
    assert stored["iclow_id"] == 7
    assert stored["qty"] == 8
    assert stored["vendor_acctno"] == "V2"
    assert stored["base_qty"] == 2
    assert stored["base_vendor"] == "V1"
    assert result["draft"]["saved"] is True
    assert result["draft"]["qty"] == 8
    assert result["draft"]["stale"] is False


def test_save_waiting_draft_snapshots_trail_parent(monkeypatch):
    from src.hq_po import service

    stored = {}
    monkeypatch.setattr(
        service,
        "fetch_iclow_by_ids",
        lambda _ids: {
            8: {
                "iclow_id": 8,
                "bcode": "A1",
                "qty": 3,
                "ui": "PCS",
                "vendor": "BK1",
                "descr": "bolt",
                "ordered": "N",
                "canceled": "N",
            }
        },
    )
    monkeypatch.setattr(service, "fetch_live_vendors", lambda codes: {"BK": "บี.เค."} if "BK" in codes else {})
    monkeypatch.setattr(service, "get_hq_po_supabase_client", lambda: object())

    def fake_upsert(_client, row):
        stored.update(row)
        return dict(row, updated_at="2026-11-23T10:00:00+00:00")

    monkeypatch.setattr(service, "upsert_waiting_draft", fake_upsert)
    result = service.save_waiting_draft(8, qty=3, vendor="BK", vendor_name="บี.เค.", updated_by="Pannawit")
    assert stored["base_vendor"] == "BK"
    assert result["draft"]["stale"] is False


def test_save_extra_waiting_draft_writes_shared_bcode_row(monkeypatch):
    from src.hq_po import service
    from src.hq_po.guards import HqPoError

    stored = {}
    monkeypatch.setattr(service, "fetch_unordered_bcodes", lambda _codes: set())
    monkeypatch.setattr(service, "get_hq_po_supabase_client", lambda: object())

    def fake_upsert(_client, row):
        stored.clear()
        stored.update(row)
        return dict(row, updated_at="2026-11-28T10:00:00+00:00")

    monkeypatch.setattr(service, "upsert_extra_waiting_draft", fake_upsert)
    result = service.save_extra_waiting_draft(
        "30052971",
        qty=2,
        vendor="7STKG",
        vendor_name="สตาร์ทกัง",
        ui="PCS",
        source="catalog",
        qtymin=8,
        updated_by="Pannawit",
    )
    assert stored["bcode"] == "30052971"
    assert stored["qty"] == 2
    assert stored["vendor_acctno"] == "7STKG"
    assert stored["ui"] == "PCS"
    assert stored["source"] == "catalog"
    assert stored["qtymin"] == 8.0
    assert result["draft"]["saved"] is True
    assert result["draft"]["vendor"] == "7STKG"
    assert result["draft"]["qtymin"] == 8.0

    monkeypatch.setattr(service, "fetch_unordered_bcodes", lambda _codes: {"30052971"})
    try:
        service.save_extra_waiting_draft(
            "30052971",
            qty=1,
            vendor="7STKG",
            source="peer",
            updated_by="Pannawit",
        )
        raise AssertionError("expected duplicate")
    except HqPoError as exc:
        assert exc.code == "duplicate"

    monkeypatch.setattr(service, "fetch_unordered_bcodes", lambda _codes: set())

    def boom(_client, _row):
        raise RuntimeError('relation "hq_po.waiting_extra_drafts" does not exist')

    monkeypatch.setattr(service, "upsert_extra_waiting_draft", boom)
    try:
        service.save_extra_waiting_draft(
            "22010585",
            qty=1,
            vendor="7SSY",
            source="catalog",
            updated_by="Pannawit",
        )
        raise AssertionError("expected missing table")
    except HqPoError as exc:
        assert exc.code == "supabase_missing"
        assert "Draft" in str(exc)


def test_extra_draft_item_and_merge_skips_existing_bcode(monkeypatch):
    from src.hq_po import suggest

    draft = {
        "bcode": "30052971",
        "qty": 4,
        "ui": "BOX",
        "vendor_acctno": "7STKG",
        "vendor_name": "สตาร์ทกัง",
        "qtymin": 6,
        "source": "catalog",
        "updated_at": "2026-11-28T10:00:00+00:00",
        "updated_by": "Pannawit",
    }
    item = suggest._extra_draft_item(
        draft,
        product={"descr": "สินค้าทดสอบ", "ui": "PCS", "ui2": "BOX", "mtp2": 10},
        names={},
    )
    assert item["iclow_id"] is None
    assert item["source"] == "catalog"
    assert item["bcode"] == "30052971"
    assert item["order_qty"] == 4
    assert item["order_ui"] == "BOX"
    assert item["vendor"] == "7STKG"
    assert item["order_qtymin"] == 6.0
    assert item["propose_meta"]["iclow_origin"] == "catalog"
    assert item["draft"]["saved"] is True
    assert item["draft"]["qtymin"] == 6.0

    items = [{"iclow_id": 1, "bcode": "30052971", "source": "iclow"}]
    monkeypatch.setattr(
        "src.hq_po.db.list_extra_waiting_drafts",
        lambda _client: [draft],
    )
    monkeypatch.setattr(
        "src.hq_po.db.get_hq_po_supabase_client",
        lambda: object(),
    )
    suggest._merge_extra_waiting_drafts(items)
    assert len(items) == 1

    items = [{"iclow_id": 2, "bcode": "OTHER", "source": "iclow"}]
    monkeypatch.setattr(suggest, "fetch_sheet_products", lambda _codes: {"30052971": {"descr": "x", "ui": "PCS"}})
    monkeypatch.setattr(suggest, "fetch_vendor_names", lambda _codes: {"7STKG": "สตาร์ทกัง"})
    monkeypatch.setattr(suggest, "fetch_dual_stock", lambda _codes: ({}, {}, False))
    monkeypatch.setattr(suggest, "fetch_parts9_qty", lambda _codes: {})
    monkeypatch.setattr("src.hq_po.vendor_link.apply_vendor_blocks", lambda _items: None)
    suggest._merge_extra_waiting_drafts(items)
    assert len(items) == 2
    assert items[1]["bcode"] == "30052971"
    assert items[1]["source"] == "catalog"


def test_resolve_vendor_keeps_the_account_under_a_trail():
    from src.hq_po.vendor_link import resolve_vendor

    live = {"7MCP", "BK", "7SSY1"}
    assert resolve_vendor("7MCPหมด", live) == {"status": "trail", "acctno": "7MCP", "raw": "7MCPหมด"}
    assert resolve_vendor("MCไม่มี", live | {"MC"})["acctno"] == "MC"
    assert resolve_vendor("BK1", live) == {"status": "trail", "acctno": "BK", "raw": "BK1"}
    assert resolve_vendor("BK1หมด", live)["acctno"] == "BK"
    assert resolve_vendor("7SSY1", live)["status"] == "linked"
    assert resolve_vendor("7SSY1หมด", live)["acctno"] == "7SSY1"
    assert resolve_vendor("2PARTS", live)["status"] == "unknown"
    assert resolve_vendor("สั่งเอง", live)["acctno"] == ""
    assert resolve_vendor("", live)["status"] == "unknown"
    assert resolve_vendor("7SSY", live)["status"] == "unknown"


def test_settle_waiting_vendor_strips_the_trail_and_tags_it(monkeypatch):
    from src.hq_po import vendor_link

    item = {"iclow_id": 3, "vendor": "BK1", "bcode": "A1", "vendor_name": None, "source": "iclow"}
    monkeypatch.setattr(
        "src.hq_po.iclow_read.fetch_live_vendors",
        lambda _codes: {"BK": "บี.เค."},
    )
    monkeypatch.setattr(vendor_link, "_blocked_pairs", lambda _bcodes: {("A1", "BK")})
    stored: list[tuple[str, str]] = []
    rewritten: list[tuple[int, str]] = []

    class _Settings:
        stamp_enabled = True

    monkeypatch.setattr(vendor_link, "get_hq_po_supabase_client", lambda: object(), raising=False)
    monkeypatch.setattr("src.hq_po.config.get_hq_po_settings", lambda: _Settings())
    monkeypatch.setattr(
        "src.hq_po.db.block_product_vendor",
        lambda _client, **kwargs: stored.append((kwargs["bcode"], kwargs["acctno"])),
    )
    monkeypatch.setattr(
        "src.hq_po.stamp.rewrite_waiting_vendor",
        lambda iclow_id, vendor: rewritten.append((iclow_id, vendor)),
    )
    # settle imports the client and settings from their modules inside the function.
    monkeypatch.setattr("src.hq_po.db.get_hq_po_supabase_client", lambda: object())
    vendor_link.settle_waiting_vendors([item])
    assert item["vendor"] == "BK"
    assert item["vendor_name"] == "บี.เค."
    assert item["vendor_raw"] == "BK1"
    assert item["vendor_blocked"] is True
    assert stored == [("A1", "BK")]
    assert rewritten == [(3, "BK")]


def test_settle_unknown_vendor_asks_for_a_pick(monkeypatch):
    from src.hq_po import vendor_link

    item = {"iclow_id": 4, "vendor": "สั่งเอง", "bcode": "B2", "vendor_name": None}
    monkeypatch.setattr("src.hq_po.iclow_read.fetch_live_vendors", lambda _codes: {})
    monkeypatch.setattr(vendor_link, "_blocked_pairs", lambda _bcodes: set())
    vendor_link.settle_waiting_vendors([item])
    assert item["vendor"] == ""
    assert item["vendor_raw"] == "สั่งเอง"
    assert item["vendor_blocked"] is False


def test_orderable_vendor_must_be_live_and_not_blocked(monkeypatch):
    from src.hq_po import service

    monkeypatch.setattr(service, "fetch_live_vendors", lambda codes: {"BK": "บี.เค."} if "BK" in codes else {})
    monkeypatch.setattr(service, "get_hq_po_supabase_client", lambda: object())
    monkeypatch.setattr(service, "active_blocks_for_bcodes", lambda _client, _codes: {("A1", "BK")})
    try:
        service._assert_orderable_vendors([{"bcode": "A1", "vendor": "BK"}])
    except HqPoError as exc:
        assert exc.code == "vendor_unavailable"
    else:
        raise AssertionError("expected vendor_unavailable")
    monkeypatch.setattr(service, "active_blocks_for_bcodes", lambda _client, _codes: set())
    try:
        service._assert_orderable_vendors([{"bcode": "A1", "vendor": "2PARTS"}])
    except HqPoError as exc:
        assert exc.code == "vendor_mismatch"
        assert "APMAS" in str(exc)
    else:
        raise AssertionError("expected vendor_mismatch")
    service._assert_orderable_vendors([{"bcode": "A1", "vendor": "BK"}])


def test_mark_unavailable_sends_an_ordered_line_back_with_the_original_vendor(monkeypatch):
    from src.hq_po import service

    class _Settings:
        stamp_enabled = True

    row = {
        "iclow_id": 9,
        "bcode": "A1",
        "vendor": "BK1",
        "ordered": "Y",
        "received": "N",
        "canceled": "N",
        "docno": "PO6908-1",
    }
    released: list[int] = []
    rewritten: list[tuple[int, str]] = []
    blocked: list[tuple[str, str]] = []
    monkeypatch.setattr(service, "get_hq_po_settings", lambda: _Settings())
    monkeypatch.setattr(service, "fetch_iclow_by_ids", lambda _ids: {9: row})
    monkeypatch.setattr(service, "fetch_live_vendors", lambda _codes: {"BK": "บี.เค."})
    monkeypatch.setattr(service, "get_hq_po_supabase_client", lambda: object())
    monkeypatch.setattr(service, "open_lines_for_iclow", lambda _client, _ids: {})
    monkeypatch.setattr(service, "fetch_vendor_names", lambda _codes: {"BK": "บี.เค."})
    monkeypatch.setattr(
        service,
        "block_product_vendor",
        lambda _client, **kwargs: blocked.append((kwargs["bcode"], kwargs["acctno"])),
    )
    monkeypatch.setattr(
        "src.hq_po.stamp.release_to_waiting",
        lambda iclow_id: released.append(iclow_id),
    )
    monkeypatch.setattr(
        "src.hq_po.stamp.rewrite_waiting_vendor",
        lambda iclow_id, vendor: rewritten.append((iclow_id, vendor)),
    )
    result = service.mark_product_unavailable(9, marked_by="Pannawit")
    assert result["vendor"] == "BK"
    assert result["vendor_blocked"] is True
    assert blocked == [("A1", "BK")]
    assert released == [9]
    assert rewritten == [(9, "BK")]


def test_drop_incoming_cancels_the_row_and_closes_the_po_line(monkeypatch):
    from src.hq_po import service

    class _Settings:
        stamp_enabled = True

    row = {
        "iclow_id": 9,
        "bcode": "A1",
        "vendor": "BK",
        "ordered": "Y",
        "received": "N",
        "canceled": "N",
        "docno": "HP6911-A1B2",
    }
    closed: list[tuple[str, str, str]] = []
    canceled: list[int] = []
    monkeypatch.setattr(service, "get_hq_po_settings", lambda: _Settings())
    monkeypatch.setattr(service, "fetch_iclow_by_ids", lambda _ids: {9: row})
    monkeypatch.setattr(service, "get_hq_po_supabase_client", lambda: object())
    monkeypatch.setattr(
        service,
        "open_lines_for_iclow",
        lambda _client, _ids: {9: {"order_id": "ord", "line_id": "ln"}},
    )
    monkeypatch.setattr(
        service,
        "mark_line_canceled",
        lambda _client, order_id, line_id, reason=None: closed.append((order_id, line_id, reason)),
    )
    monkeypatch.setattr(service, "cancel_incoming", lambda iclow_id: canceled.append(iclow_id))
    result = service.drop_incoming(9)
    assert result == {"iclow_id": 9, "bcode": "A1"}
    assert closed == [("ord", "ln", "dropped")]
    assert canceled == [9]


def test_cancel_incoming_sets_canceled_on_one_ordered_row(monkeypatch):
    from src.hq_po import stamp

    conn = _DismissConn({"ID": 9}, iclow_count=1)
    monkeypatch.setattr(stamp, "_engine", lambda: _DismissEngine(conn))
    stamp.cancel_incoming(9)
    updates = [(query, params) for query, params in conn.sql if "UPDATE" in query]
    assert len(updates) == 1
    query, params = updates[0]
    assert "CANCELED = 'Y'" in query
    assert "ORDERED" in query
    assert params["iclow_id"] == 9


def test_rewrite_waiting_vendor_refuses_an_ordered_row(monkeypatch):
    from src.hq_po import stamp

    conn = _DismissConn({"ID": 7}, iclow_count=0)
    monkeypatch.setattr(stamp, "_engine", lambda: _DismissEngine(conn))
    try:
        stamp.rewrite_waiting_vendor(7, "BK")
    except HqPoError as exc:
        assert exc.code == "stamp_conflict"
    else:
        raise AssertionError("expected stamp_conflict")
    updates = [query for query, _params in conn.sql if "UPDATE" in query]
    assert updates
    assert "VENDOR" in updates[0]
    assert "ORDERED" in updates[0]


def test_page_has_copy_bcode_button():
    html = page(user_name="Pannawit", stamp_enabled=False)
    assert "function copyBtnHtml" in html
    assert "คัดลอกรหัสแล้ว" in html
    assert 'id="copyToast"' in html
    assert "${copyBtnHtml(row.bcode)}" in html


def test_page_share_copy_uses_toast_and_fallback_box():
    html = page(user_name="Pannawit", stamp_enabled=False)
    assert "function copyShareUrl" in html
    assert "คัดลอกลิงก์แชร์แล้ว" in html
    assert 'id="shareCopyBox"' in html
    assert 'id="shareCopyBtn"' in html
    assert "showShareCopyFallback" in html
    assert "window.prompt" not in html
    assert 'alert("คัดลอกรายละเอียดและลิงก์แชร์แล้ว' not in html


def test_location_text_joins_both_locations_with_commas():
    from src.hq_po.stock import location_text

    assert location_text({"location1": "A02-1", "location2": "B3"}) == "A02-1, B3"
    assert location_text({"location1": " A02-1 ", "location2": "A02-1"}) == "A02-1"
    assert location_text({"location1": "", "location2": ""}) == ""
    assert location_text(None) == ""


def test_attach_stock_carries_each_branch_location():
    from src.hq_po.suggest import _attach_stock

    item = {"bcode": "A1"}
    _attach_stock(
        item,
        {"qtyoh2": 1, "location1": "A02-1", "location2": ""},
        {"qtyoh2": 2, "location1": "C1", "location2": "C2"},
    )
    assert item["hq_location"] == "A02-1"
    assert item["syp_location"] == "C1, C2"


def test_attach_catalog_fills_locations_for_ordered_lines(monkeypatch):
    from src.hq_po import suggest

    monkeypatch.setattr(
        suggest,
        "fetch_dual_stock",
        lambda codes, refresh=False: (
            {"A1": {"qtyoh2": 1, "location1": "A02-1"}},
            {"A1": {"qtyoh2": 0, "location1": "S9"}},
            True,
        ),
    )
    lines = [{"bcode": "A1"}, {"bcode": "A2", "hq_location": "", "syp_location": ""}]
    suggest.attach_catalog(lines, {})
    assert lines[0]["hq_location"] == "A02-1"
    assert lines[0]["syp_location"] == "S9"
    assert lines[1]["hq_location"] == ""


def test_trade_history_lists_default_to_all_time():
    from src.hq_po import trade_history

    assert trade_history._months(None) == 0
    assert trade_history._months("bogus") == 0
    assert trade_history._months(0) == 0
    assert trade_history._since(0) is None
    assert trade_history._months(12) == 12


def test_waiting_draft_upsert_retries_without_missing_qtymin_column():
    from src.hq_po import db

    err = Exception(
        "{'message': \"Could not find the 'qtymin' column of 'waiting_drafts' in the schema cache\", "
        "'code': 'PGRST204'}"
    )
    calls: list[dict] = []

    class Resp:
        def __init__(self, data):
            self.data = data

    class Query:
        def __init__(self, payload):
            self.payload = payload

        def execute(self):
            calls.append(dict(self.payload))
            if "qtymin" in self.payload:
                raise err
            return Resp([dict(self.payload)])

    class Table:
        def upsert(self, payload, on_conflict=None):
            return Query(payload)

    class Client:
        def schema(self, _name):
            return self

        def from_(self, _name):
            return Table()

    stored = db.upsert_waiting_draft(Client(), {"iclow_id": 1, "qty": 3, "qtymin": None})
    assert len(calls) == 2
    assert "qtymin" not in calls[1]
    assert stored["qty"] == 3


def test_history_backfills_live_rows_older_than_warehouse(monkeypatch):
    from datetime import datetime

    from src.hq_po import trade_history as th

    th._floor_cache.clear()
    monkeypatch.setattr(th, "_warehouse_floor", lambda *a, **k: "2023-12-01")
    seen = {}

    def fetch(before, lim):
        seen.update(before=before, lim=lim)
        return [{"billno": "OLD"}]

    kw = dict(floor_key="k", floor_sql=None, since=None, fetch=fetch)
    out = th._backfill_live([{"billno": "NEW"}], **kw)
    assert [r["billno"] for r in out] == ["NEW", "OLD"]
    assert seen == {"before": datetime(2023, 12, 1), "lim": th._ROW_LIMIT - 1}

    # Lookback starting after the warehouse floor needs no live read.
    seen.clear()
    assert th._backfill_live([], **{**kw, "since": "2025-01-01"}) == []
    assert not seen

    # Full page, or a failing PARTS9, keeps the warehouse rows as-is.
    full = [{"billno": str(i)} for i in range(th._ROW_LIMIT)]
    assert th._backfill_live(full, **kw) == full

    def boom(before, lim):
        raise RuntimeError("down")

    assert th._backfill_live([{"billno": "NEW"}], **{**kw, "fetch": boom}) == [
        {"billno": "NEW"}
    ]


def test_dismiss_waiting_line_writes_audit(monkeypatch):
    from src.hq_po import service

    class _Settings:
        stamp_enabled = True

    audits = []
    monkeypatch.setattr(service, "get_hq_po_settings", lambda: _Settings())
    monkeypatch.setattr(
        service,
        "dismiss_waiting_iclow",
        lambda iclow_id: {
            "iclow_id": iclow_id,
            "bcode": "14010966",
            "qtymin": -1,
            "qtymin_before": 4,
            "iclow_canceled": 1,
        },
    )
    monkeypatch.setattr(service, "get_hq_po_supabase_client", lambda: object())
    monkeypatch.setattr(service, "delete_waiting_drafts", lambda *a, **k: None)
    monkeypatch.setattr(
        service,
        "insert_waiting_action_audit",
        lambda _client, **kw: audits.append(kw) or kw,
    )
    result = service.dismiss_waiting_line(
        7,
        actor={"line_user_id": "U1", "display_name": "Ann"},
    )
    assert result["bcode"] == "14010966"
    assert len(audits) == 1
    row = audits[0]
    assert row["action"] == "dismiss_waiting"
    assert row["bcode"] == "14010966"
    assert row["iclow_id"] == 7
    assert row["line_user_id"] == "U1"
    assert row["display_name"] == "Ann"
    assert row["before"] == {"qtymin": 4, "canceled": "N"}
    assert row["after"]["qtymin"] == -1
    assert row["after"]["canceled"] == "Y"


def test_cancel_waiting_line_writes_audit(monkeypatch):
    from src.hq_po import service

    class _Settings:
        stamp_enabled = True

    audits = []
    monkeypatch.setattr(service, "get_hq_po_settings", lambda: _Settings())
    monkeypatch.setattr(
        service,
        "cancel_waiting_iclow",
        lambda iclow_id: {"iclow_id": iclow_id, "bcode": "A1", "canceled": True},
    )
    monkeypatch.setattr(service, "get_hq_po_supabase_client", lambda: object())
    monkeypatch.setattr(service, "delete_waiting_drafts", lambda *a, **k: None)
    monkeypatch.setattr(
        service,
        "insert_waiting_action_audit",
        lambda _client, **kw: audits.append(kw) or kw,
    )
    service.cancel_waiting_line(9, actor={"line_user_id": "U2", "display_name": "Bee"})
    assert audits[0]["action"] == "cancel_waiting"
    assert audits[0]["bcode"] == "A1"
    assert audits[0]["before"] == {"canceled": "N"}
    assert audits[0]["after"] == {"canceled": "Y"}


def test_update_product_qtymin_writes_audit(monkeypatch):
    from src.hq_po import service

    class _Settings:
        stamp_enabled = True

    audits = []
    monkeypatch.setattr(service, "get_hq_po_settings", lambda: _Settings())
    monkeypatch.setattr(
        service,
        "update_qtymin_icmas",
        lambda bcode, qtymin, site="hq": {
            "bcode": bcode,
            "qtymin": float(qtymin),
            "qtymin_before": 2,
            "parts9_qty": 3,
        },
    )
    monkeypatch.setattr(
        service,
        "insert_waiting_action_audit",
        lambda _client, **kw: audits.append(kw) or kw,
    )
    monkeypatch.setattr(service, "get_hq_po_supabase_client", lambda: object())
    out = service.update_product_qtymin(
        "A1",
        8,
        actor={"line_user_id": "U3", "display_name": "Cat"},
        source="hq-po",
    )
    assert out["qtymin"] == 8.0
    assert audits[0]["action"] == "edit_qtymin"
    assert audits[0]["before"] == {"qtymin": 2, "site": "hq"}
    assert audits[0]["after"] == {"qtymin": 8.0, "site": "hq"}


def test_waiting_audit_payload_lists_rows(monkeypatch):
    from src.hq_po import service

    monkeypatch.setattr(service, "get_hq_po_supabase_client", lambda: object())
    monkeypatch.setattr(
        service,
        "list_waiting_action_audit",
        lambda _client, bcode, limit=100: [
            {"bcode": bcode, "action": "dismiss_waiting", "display_name": "Ann"}
        ],
    )
    payload = service.waiting_audit_payload("14010966")
    assert payload["bcode"] == "14010966"
    assert payload["rows"][0]["action"] == "dismiss_waiting"


def test_page_shows_track_tab_for_everyone_and_audit_for_admin():
    plain = page(user_name="Staff", stamp_enabled=True, is_admin=False)
    assert "const IS_ADMIN = false;" in plain
    assert 'id="tabAudit"' in plain
    assert "/hq-po/api/track" in plain
    assert 'id="trackStatus"' in plain
    assert 'data-status="waiting"' in plain
    assert 'id="trackRange"' in plain
    assert 'data-range="7"' in plain
    assert 'id="trackVendor"' in plain
    assert 'id="trackFilterBtn"' in plain
    assert 'id="trackFilterPanel"' in plain
    assert 'id="trackCustomDates"' in plain
    assert 'id="trackActiveFilters"' in plain
    assert "track-search-row" in plain
    assert "trackPageSize" in plain
    assert "page_size" in plain
    assert "refresh" in plain
    assert "truncated" in plain
    assert 'id="auditAdmin"' in plain
    assert "auditAdmin" in plain
    # Compact history filters: no long hint; vendor lives in the filter panel.
    assert "ติดตามประวัติสั่งซื้อ–รับสินค้าครบวงจร" not in plain
    admin = page(user_name="Admin", stamp_enabled=True, is_admin=True)
    assert "const IS_ADMIN = true;" in admin
    assert "/hq-po/api/audit/" in admin
    assert "นำออกจากรอสั่งซื้อ" in admin
    assert "ดูใบสั่งซื้อต้นฉบับ" in plain
    assert "/hq-po/api/original/share" in plain
    assert 'id="origPoPdf"' in plain
    assert 'id="origPoShare"' in plain
    assert 'id="origPoPrint"' in plain
    assert "function openOriginalPo" in plain
    assert "Audit Trail (Admin)" in admin


def test_derive_status_keeps_unknown_separate_from_open():
    from src.hq_po.track_history import (
        STATUS_CLOSED,
        STATUS_DISMISSED,
        STATUS_OPEN,
        STATUS_PARTIAL,
        STATUS_RECEIVED,
        STATUS_UNKNOWN,
        STATUS_WAITING,
        derive_status,
    )

    assert (
        derive_status(
            iclow=None,
            ordered_qty=5,
            received_qty=0,
            open_qty=0,
            close_remaining=False,
            po_canceled=False,
            cancel_reason=None,
        )
        == STATUS_UNKNOWN
    )
    assert (
        derive_status(
            iclow={"ordered": "N", "received": "N", "canceled": "N"},
            ordered_qty=0,
            received_qty=0,
            open_qty=2,
            close_remaining=False,
            po_canceled=False,
            cancel_reason=None,
        )
        == STATUS_WAITING
    )
    assert (
        derive_status(
            iclow={"ordered": "Y", "received": "N", "canceled": "N"},
            ordered_qty=10,
            received_qty=0,
            open_qty=10,
            close_remaining=False,
            po_canceled=False,
            cancel_reason=None,
        )
        == STATUS_OPEN
    )
    assert (
        derive_status(
            iclow={"ordered": "Y", "received": "N", "canceled": "N"},
            ordered_qty=10,
            received_qty=4,
            open_qty=6,
            close_remaining=False,
            po_canceled=False,
            cancel_reason=None,
        )
        == STATUS_PARTIAL
    )
    assert (
        derive_status(
            iclow={"ordered": "Y", "received": "Y", "canceled": "N"},
            ordered_qty=10,
            received_qty=10,
            open_qty=0,
            close_remaining=False,
            po_canceled=False,
            cancel_reason=None,
        )
        == STATUS_RECEIVED
    )
    assert (
        derive_status(
            iclow={"ordered": "Y", "received": "Y", "canceled": "N"},
            ordered_qty=10,
            received_qty=6,
            open_qty=4,
            close_remaining=True,
            po_canceled=False,
            cancel_reason=None,
        )
        == STATUS_CLOSED
    )
    assert (
        derive_status(
            iclow={"ordered": "Y", "received": "N", "canceled": "Y"},
            ordered_qty=10,
            received_qty=3,
            open_qty=0,
            close_remaining=False,
            po_canceled=True,
            cancel_reason="dropped",
        )
        == STATUS_DISMISSED
    )


def test_build_track_row_legacy_received_without_overlay_is_received_not_closed():
    from src.hq_po.track_history import STATUS_RECEIVED, build_track_row

    row = build_track_row(
        po_line={"iclow_id": 9, "bcode": "L9", "qty": 3, "ui": "ชิ้น"},
        order={
            "docno": "HP6911-LEG",
            "vendor_acctno": "7Z",
            "ordered_at": "2026-11-01T00:00:00+00:00",
            "status": "ordered",
        },
        iclow={
            "iclow_id": 9,
            "ordered": "Y",
            "received": "Y",
            "canceled": "N",
            "qty": 3,
            "mtp": 1,
            "rcvdno": "OLD1",
            "docno": "HP6911-LEG",
        },
        receives=[],
    )
    assert row["status"] == STATUS_RECEIVED
    assert row["received_qty"] == 3
    assert row["open_qty"] == 0


def test_build_track_row_partial_and_pack_units():
    from src.hq_po.track_history import STATUS_PARTIAL, STATUS_RECEIVED, build_track_row

    partial = build_track_row(
        po_line={"iclow_id": 1, "bcode": "A1", "descr": "x", "qty": 6, "ui": "ชิ้น"},
        order={
            "docno": "HP6912-AAAA",
            "vendor_acctno": "7X",
            "vendor_name": "Vendor",
            "ordered_by": "Ann",
            "ordered_at": "2026-12-01T00:00:00+00:00",
            "status": "ordered",
        },
        iclow={
            "iclow_id": 1,
            "ordered": "Y",
            "received": "N",
            "canceled": "N",
            "qty": 1,
            "mtp": 1,
            "billdate": "2026-11-28",
            "docdate": "2026-12-01",
            "docno": "HP6912-AAAA",
        },
        receives=[
            {
                "received_qty": 5,
                "mtp": 1,
                "ui": "ชิ้น",
                "receive_date": "2026-12-10",
                "receiver": "Benz",
                "vendor_billno": "BN1",
                "po_close_remaining": False,
            }
        ],
    )
    assert partial["status"] == STATUS_PARTIAL
    assert partial["ordered_qty"] == 6
    assert partial["received_qty"] == 5
    assert partial["open_qty"] == 1
    assert partial["receive_billno"] == "BN1"

    pack = build_track_row(
        po_line={"iclow_id": 2, "bcode": "B2", "descr": "y", "qty": 4, "ui": "ลัง"},
        order={
            "docno": "HP6912-BBBB",
            "vendor_acctno": "7Y",
            "ordered_at": "2026-12-14T00:00:00+00:00",
            "status": "ordered",
        },
        iclow={
            "iclow_id": 2,
            "ordered": "Y",
            "received": "Y",
            "canceled": "N",
            "qty": 4,
            "mtp": 10,
            "docno": "HP6912-BBBB",
            "rcvdno": "DO1",
        },
        receives=[
            {
                "received_qty": 4,
                "mtp": 10,
                "ui": "ลัง",
                "receive_date": "2026-12-14",
                "receiver": "Im",
                "vendor_billno": "DO1",
                "po_close_remaining": False,
            }
        ],
    )
    assert pack["status"] == STATUS_RECEIVED
    assert pack["ordered_qty"] == 4
    assert pack["received_qty"] == 4
    assert pack["open_qty"] == 0


def test_track_search_payload_filters_status(monkeypatch):
    from src.hq_po import track_history as th

    th.clear_track_search_cache()
    monkeypatch.setattr(th, "get_hq_po_supabase_client", lambda: object())
    monkeypatch.setattr(
        th,
        "search_track_po_lines",
        lambda *_a, **_k: [
            {
                "iclow_id": 10,
                "bcode": "1001",
                "descr": "bolt",
                "qty": 3,
                "ui": "ชิ้น",
                "order_id": "o1",
                "docno": "HP6912-OLD1",
                "vendor_acctno": "7A",
                "vendor_name": "Alpha",
                "ordered_by": "Ann",
                "ordered_at": "2026-11-01T00:00:00+00:00",
                "order_status": "ordered",
                "cancel_reason": None,
                "canceled_at": None,
            }
        ],
    )
    monkeypatch.setattr(th, "search_waiting_rows", lambda **_k: [])
    monkeypatch.setattr(
        th,
        "fetch_iclow_by_ids",
        lambda _ids: {
            10: {
                "iclow_id": 10,
                "ordered": "Y",
                "received": "N",
                "canceled": "N",
                "qty": 3,
                "mtp": 1,
                "bcode": "1001",
                "docno": "HP6912-OLD1",
                "billdate": "2026-10-28",
                "docdate": "2026-11-01",
            }
        },
    )
    monkeypatch.setattr(th, "receive_lines_for_iclows", lambda _ids: {10: []})
    monkeypatch.setattr(th, "ledger_for_iclows", lambda _ids: {})
    monkeypatch.setattr(th, "fetch_vendor_names", lambda _v: {"7A": "Alpha"})
    monkeypatch.setattr(th, "list_dismiss_waiting_actions_by_bcodes", lambda *_a, **_k: {})

    open_only = th.track_search_payload(status="open", page_size=25, refresh=True)
    assert open_only["count"] == 1
    assert open_only["total"] == 1
    assert open_only["page"] == 1
    assert open_only["page_size"] == 25
    assert open_only["items"][0]["docno"] == "HP6912-OLD1"
    assert open_only["ledger_empty"] is True
    assert open_only["truncated"] is False
    assert open_only["candidate_cap"] == 5000

    received_only = th.track_search_payload(status="received", page_size=25, refresh=True)
    assert received_only["count"] == 0
    assert received_only["total"] == 0


def test_track_search_payload_paginates_after_full_filter(monkeypatch):
    from src.hq_po import track_history as th

    th.clear_track_search_cache()
    po_rows = []
    live = {}
    for i in range(1, 61):
        po_rows.append(
            {
                "iclow_id": i,
                "bcode": f"1{i:03d}",
                "descr": "bolt",
                "qty": 3,
                "ui": "ชิ้น",
                "order_id": f"o{i}",
                "docno": f"HP6912-{i:04d}",
                "vendor_acctno": "7A",
                "vendor_name": "Alpha",
                "ordered_by": "Ann",
                "ordered_at": f"2026-11-{(i % 28) + 1:02d}T00:00:00+00:00",
                "order_status": "ordered",
                "cancel_reason": None,
                "canceled_at": None,
            }
        )
        live[i] = {
            "iclow_id": i,
            "ordered": "Y",
            "received": "N",
            "canceled": "N",
            "qty": 3,
            "mtp": 1,
            "bcode": f"1{i:03d}",
            "docno": f"HP6912-{i:04d}",
            "billdate": "2026-10-28",
            "docdate": f"2026-11-{(i % 28) + 1:02d}",
        }

    captured = {"po_calls": 0, "waiting_calls": 0, "build_calls": 0}

    def fake_po(_client, **kwargs):
        captured["po_calls"] += 1
        captured["po_limit"] = kwargs.get("limit")
        return list(po_rows)

    def fake_waiting(**kwargs):
        captured["waiting_calls"] += 1
        captured["waiting_limit"] = kwargs.get("limit")
        captured["waiting_date_from"] = kwargs.get("date_from")
        return []

    monkeypatch.setattr(th, "get_hq_po_supabase_client", lambda: object())
    monkeypatch.setattr(th, "search_track_po_lines", fake_po)
    monkeypatch.setattr(th, "search_waiting_rows", fake_waiting)
    monkeypatch.setattr(th, "fetch_iclow_by_ids", lambda _ids: live)
    monkeypatch.setattr(th, "receive_lines_for_iclows", lambda _ids: {})
    monkeypatch.setattr(th, "ledger_for_iclows", lambda _ids: {})
    monkeypatch.setattr(th, "fetch_vendor_names", lambda _v: {"7A": "Alpha"})
    monkeypatch.setattr(th, "list_dismiss_waiting_actions_by_bcodes", lambda *_a, **_k: {})

    page1 = th.track_search_payload(status="open", page=1, page_size=25, refresh=True)
    page2 = th.track_search_payload(status="open", page=2, page_size=25, refresh=False)
    page3 = th.track_search_payload(status="open", page=3, page_size=25, refresh=False)

    assert captured["po_limit"] == 5000
    assert captured["po_calls"] == 1  # page flips reuse short TTL cache
    assert captured["waiting_calls"] == 0  # status=open skips waiting fetch

    assert page1["total"] == 60
    assert page1["pages"] == 3
    assert len(page1["items"]) == 25
    assert len(page2["items"]) == 25
    assert len(page3["items"]) == 10

    ids1 = {row["iclow_id"] for row in page1["items"]}
    ids2 = {row["iclow_id"] for row in page2["items"]}
    ids3 = {row["iclow_id"] for row in page3["items"]}
    assert not (ids1 & ids2)
    assert not (ids1 & ids3)
    assert not (ids2 & ids3)
    assert ids1 | ids2 | ids3 == set(range(1, 61))

    all_statuses = th.track_search_payload(page=1, page_size=50, refresh=True)
    assert captured["waiting_limit"] == 5000
    assert all_statuses["page_size"] == 50


def test_track_search_payload_batches_audit_and_flags_truncation(monkeypatch):
    from src.hq_po import track_history as th

    th.clear_track_search_cache()
    po_rows = [
        {
            "iclow_id": i,
            "bcode": f"9{i:03d}",
            "descr": "nut",
            "qty": 1,
            "ui": "ชิ้น",
            "order_id": f"x{i}",
            "docno": f"HP6912-X{i:04d}",
            "vendor_acctno": "7B",
            "vendor_name": "Beta",
            "ordered_by": "Bee",
            "ordered_at": "2026-12-01T00:00:00+00:00",
            "order_status": "ordered",
            "cancel_reason": None,
            "canceled_at": None,
        }
        for i in range(1, 6)
    ]
    live = {
        i: {
            "iclow_id": i,
            "ordered": "Y",
            "received": "N",
            "canceled": "N",
            "qty": 1,
            "mtp": 1,
            "bcode": f"9{i:03d}",
            "docno": f"HP6912-X{i:04d}",
            "billdate": "2026-11-28",
            "docdate": "2026-12-01",
        }
        for i in range(1, 6)
    }
    audit_calls = {"n": 0}

    def fake_batch(_client, *, bcodes):
        audit_calls["n"] += 1
        audit_calls["codes"] = list(bcodes)
        return {}

    monkeypatch.setattr(th, "get_hq_po_supabase_client", lambda: object())
    monkeypatch.setattr(th, "search_track_po_lines", lambda *_a, **_k: list(po_rows))
    # Force truncation via waiting cap (5,000 rows).
    monkeypatch.setattr(
        th,
        "search_waiting_rows",
        lambda **_k: [
            {
                "iclow_id": 9000 + i,
                "bcode": f"w{i}",
                "ordered": "N",
                "received": "N",
                "canceled": "N",
                "qty": 1,
                "mtp": 1,
                "vendor": "7B",
                "billdate": "2026-12-01",
                "descr": "wait",
            }
            for i in range(th._CANDIDATE_FETCH)
        ],
    )
    monkeypatch.setattr(th, "fetch_iclow_by_ids", lambda _ids: live)
    monkeypatch.setattr(th, "receive_lines_for_iclows", lambda _ids: {})
    monkeypatch.setattr(th, "ledger_for_iclows", lambda _ids: {})
    monkeypatch.setattr(th, "fetch_vendor_names", lambda _v: {"7B": "Beta"})
    monkeypatch.setattr(th, "list_dismiss_waiting_actions_by_bcodes", fake_batch)

    out = th.track_search_payload(page=1, page_size=25, refresh=True)
    assert audit_calls["n"] == 1
    assert out["truncated"] is True
    assert out["truncated_message"]
    assert "5,000" in out["truncated_message"] or "5000" in out["truncated_message"]


def test_original_order_groups_keep_lines_canceled_after_issue():
    from src.hq_po.service import original_order_groups

    groups = original_order_groups(
        {
            "docno": "HP6912-6355",
            "vendor_acctno": "7SL",
            "vendor_name": "บริษัท 7SL",
            "ordered_at": "2026-12-18T02:09:33+00:00",
            "lines": [
                {"bcode": "08013928", "descr": "หม้อน้ำหนา", "qty": 2, "ui": "หน่วย"},
                {
                    "bcode": "03011474",
                    "descr": "หม้อน้ำกระบะ",
                    "qty": 1,
                    "ui": "ลูก",
                    "canceled_at": "2026-12-22T07:27:11+00:00",
                },
            ],
        }
    )
    assert groups[0]["docno"] == "HP6912-6355"
    assert groups[0]["vendor"] == "7SL"
    assert [line["bcode"] for line in groups[0]["lines"]] == ["08013928", "03011474"]


def test_issue_original_po_share_reuses_expired_snapshot(monkeypatch):
    from src.hq_po import service

    builds = {"n": 0}
    stashed = {}

    monkeypatch.setattr(service, "get_hq_po_supabase_client", lambda: object())
    monkeypatch.setattr(
        service,
        "get_order_by_docno",
        lambda _client, docno: {
            "order_id": "ord-1",
            "docno": docno,
            "vendor_acctno": "7SL",
            "vendor_name": "บริษัท 7SL",
            "ordered_at": "2026-12-18T02:09:33+00:00",
            "status": "ordered",
            "lines": [
                {"bcode": "08013928", "qty": 2, "canceled_at": None},
                {"bcode": "03011474", "qty": 1, "canceled_at": "2026-12-22"},
            ],
        },
    )
    monkeypatch.setattr(
        service,
        "find_original_share_link",
        lambda *_a, **_k: {
            "pdf": b"%PDF-1.4 original-7sl",
            "filename": "HP6912-6355.pdf",
            "variant": "simple",
            "expires_at": "2026-12-25T02:09:45+00:00",
        },
    )

    def boom(*_a, **_k):
        builds["n"] += 1
        raise AssertionError("must not rebuild original PDF from current data")

    def fake_stash(pdf, filename, **kwargs):
        stashed["pdf"] = pdf
        stashed["filename"] = filename
        stashed.update(kwargs)
        return "fresh-token"

    monkeypatch.setattr("src.hq_po.pdf.build_sheet_pdf", boom)
    monkeypatch.setattr("src.hq_po.pdf.stash_sheet_pdf", fake_stash)

    payload = service.issue_original_po_share("HP6912-6355")
    assert builds["n"] == 0
    assert payload["source"] == "stored"
    assert payload["token"] == "fresh-token"
    assert payload["vendor_acctno"] == "7SL"
    assert stashed["pdf"] == b"%PDF-1.4 original-7sl"
    assert stashed["docno"] == "HP6912-6355"
    assert stashed["filename"] == "HP6912-6355.pdf"


def test_issue_original_po_share_reconstructs_only_when_snapshot_missing(monkeypatch):
    from src.hq_po import service

    monkeypatch.setattr(service, "get_hq_po_supabase_client", lambda: object())
    monkeypatch.setattr(
        service,
        "get_order_by_docno",
        lambda _client, docno: {
            "order_id": "ord-2",
            "docno": docno,
            "vendor_acctno": "7SL",
            "vendor_name": "7SL",
            "ordered_at": "2026-12-18",
            "lines": [
                {"bcode": "08013928", "descr": "A", "qty": 2, "ui": "หน่วย", "canceled_at": None},
                {"bcode": "03011474", "descr": "B", "qty": 1, "ui": "ลูก", "canceled_at": "x"},
            ],
        },
    )
    monkeypatch.setattr(service, "find_original_share_link", lambda *_a, **_k: None)

    seen = {}

    def fake_build(groups, variant="simple"):
        seen["groups"] = groups
        seen["variant"] = variant
        return b"%PDF-1.4 rebuilt", "HP6912-6355.pdf"

    monkeypatch.setattr("src.hq_po.pdf.build_sheet_pdf", fake_build)
    monkeypatch.setattr("src.hq_po.pdf.stash_sheet_pdf", lambda *_a, **_k: "tok-rebuild")

    payload = service.issue_original_po_share("HP6912-6355")
    assert payload["source"] == "reconstructed"
    assert [line["bcode"] for line in seen["groups"][0]["lines"]] == ["08013928", "03011474"]
