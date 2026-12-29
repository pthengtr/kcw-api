from datetime import date

from src.handlers.hq_receive_entry import is_hq_receive_command
from src.handlers.services_menu import services_menu_handlers_match
from src.hq_receive.docno import bn_prefix, buddhist_yymm, format_bn, format_cn, cn_prefix
from src.hq_receive.invoice_ai import _normalize_structured, _score_match
from src.hq_receive.net import is_private_lan
from src.hq_receive.rules import (
    RULES_SUMMARY,
    assert_confirmable,
    assert_vendor_bill_header,
    classify_line,
    cost_mismatch,
    credit_note_lines,
    line_cn_qty,
    line_pi_qty,
    line_sticker_qty,
)
from src.hq_receive.icmas_create import _main_from_bcode
from src.hq_receive.iclow_open import _po_key
from src.hq_receive.service import _normalize_lines, _totals
from src.hq_receive.guards import HqReceiveError
from src.hq_receive.ui import page
from src.hq_receive.writers.credit_note_pimas import plan_credit_note, receipt_is_vat
from src.hq_receive.writers.receive_pimas import _apply_iclow_receive
import pytest
from unittest.mock import MagicMock


def test_docno_bn_sequence():
    assert buddhist_yymm(date(2026, 11, 7)) == "6911"
    assert bn_prefix(date(2026, 11, 7)) == "KBN6911"
    assert format_bn(450, date(2026, 11, 7)) == "KBN691100450"
    assert cn_prefix(is_vat=False, when=date(2026, 11, 7)) == "KCCN6911-"
    assert cn_prefix(is_vat=True, when=date(2026, 11, 7)) == "7KCCN6911-"
    assert format_cn(3, is_vat=False, when=date(2026, 11, 7)) == "KCCN6911-003"
    assert format_cn(1, is_vat=True, when=date(2026, 11, 7)) == "7KCCN6911-001"
    from src.hq_receive.docno import dn_prefix, format_dn, format_wn, wn_prefix

    assert wn_prefix(is_vat=False, when=date(2026, 11, 7)) == "KCWN6911-"
    assert format_wn(2, is_vat=True, when=date(2026, 11, 7)) == "7KCWN6911-002"
    assert dn_prefix(is_vat=False, when=date(2026, 11, 7)) == "KCDN6911-"
    assert format_dn(5, is_vat=True, when=date(2026, 11, 7)) == "7KCDN6911-005"


def test_pimas_remarks_kbn_helpers():
    from src.hq_receive.legacy_text import (
        classify_remarks_stamp,
        format_pimas_remarks,
        normalize_kcw_billno,
        normalize_return_claim_docno,
        parse_internal_docno_from_remarks,
        parse_kbn_from_remarks,
        remarks_date_str,
        seq_from_prefixed_docno,
    )

    assert normalize_kcw_billno("kbn691200001") == "KBN691200001"
    assert normalize_kcw_billno("BN691200001") == "BN691200001"
    assert normalize_kcw_billno("D-0-261200239") is None
    assert remarks_date_str(date(2026, 12, 12)) == "12/12/69"
    assert format_pimas_remarks("KBN691200001", date(2026, 12, 12)) == "KBN691200001 12/12/69"
    assert format_pimas_remarks("KBN691200001", "2026-12-01") == "KBN691200001 01/12/69"
    # Date change keeps the same KBN prefix.
    assert format_pimas_remarks("KBN691200001", date(2026, 12, 31)).startswith("KBN691200001 ")
    assert parse_kbn_from_remarks("KBN691200001 12/12/69") == "KBN691200001"
    assert parse_kbn_from_remarks("BN691200099 01/12/69") == "BN691200099"
    assert parse_kbn_from_remarks("01/12/69") is None
    assert parse_kbn_from_remarks("garbage") is None
    assert classify_remarks_stamp(kcw_billno="KBN691200001", current_remarks="01/12/69") == "plan"
    assert (
        classify_remarks_stamp(
            kcw_billno="KBN691200001", current_remarks="KBN691200001 01/12/69"
        )
        == "skip_same"
    )
    assert (
        classify_remarks_stamp(
            kcw_billno="KBN691200001", current_remarks="KBN691200099 01/12/69"
        )
        == "conflict"
    )
    # Return / claim internal ids also stamp into REMARKS (BILLNO may later be vendor CN/DN).
    assert normalize_return_claim_docno("7kccn6912-001") == "7KCCN6912-001"
    assert normalize_return_claim_docno("KCWN6912-010") == "KCWN6912-010"
    assert normalize_return_claim_docno("KCDN6912-003") == "KCDN6912-003"
    assert normalize_return_claim_docno("KBN691200001") is None
    assert format_pimas_remarks("7KCCN6912-001", date(2026, 12, 12)) == "7KCCN6912-001 12/12/69"
    assert format_pimas_remarks("KCWN6912-002", date(2026, 12, 1)) == "KCWN6912-002 01/12/69"
    assert parse_internal_docno_from_remarks("7KCCN6912-001 12/12/69") == "7KCCN6912-001"
    assert parse_internal_docno_from_remarks("KCDN6912-004 01/12/69") == "KCDN6912-004"
    assert seq_from_prefixed_docno("KCCN6912-007", "KCCN6912-") == 7
    assert (
        classify_remarks_stamp(
            kcw_billno="KCCN6912-001", current_remarks="KCCN6912-001 12/12/69"
        )
        == "skip_same"
    )


def test_private_lan():
    assert is_private_lan("127.0.0.1")
    assert is_private_lan("192.168.1.21")
    assert not is_private_lan("8.8.8.8")


def test_normalize_and_totals():
    lines = _normalize_lines(
        [
            {"bcode": "A1", "qty": 2, "cost": 100, "discount": 10, "status": "ok"},
            {"bcode": "B2", "qty": 1, "cost": 50, "status": "hold"},
        ]
    )
    assert len(lines) == 2
    assert lines[0]["amount"] == 190
    assert lines[0]["bill_qty"] == 2
    assert lines[0]["received_qty"] == 2
    totals = _totals(lines, {"discount": 20, "vat_rate": 7})
    assert totals["subtotal"] == 190
    assert totals["discount"] == 20
    assert totals["tax"] == 11.9
    assert totals["net"] == 181.9


def test_normalize_variance_and_change_product_holds():
    lines = _normalize_lines(
        [
            {
                "bcode": "A1",
                "bill_qty": 10,
                "received_qty": 9,
                "cost": 100,
                "variance_action": "credit_note",
                "status": "ok",
            },
            {
                "bcode": "B2",
                "bill_qty": 5,
                "received_qty": 4,
                "cost": 50,
                "variance_action": "change_product",
            },
        ]
    )
    assert lines[0]["variance_action"] == "credit_note"
    assert lines[0]["amount"] == 1000  # bill qty for money
    assert lines[1]["status"] == "hold"
    assert line_pi_qty(lines[0]) == 10
    assert line_cn_qty(lines[0]) == 1
    assert line_sticker_qty(lines[0]) == 9


def test_line_commands_and_menu():
    assert is_hq_receive_command("รับสินค้า")
    assert is_hq_receive_command("hq receive")
    assert not is_hq_receive_command("สั่งซื้อ")
    matched = services_menu_handlers_match()
    assert matched["hq_receive"] is True
    assert matched["hq_po"] is True


def test_rules_partial_and_over_po():
    under = classify_line(open_qty=10, receive_qty=4, known_product=True)
    assert under["status"] == "ok"
    assert "under_po" in under["flags"]
    over = classify_line(open_qty=10, receive_qty=12, known_product=True)
    assert over["status"] == "mismatch"
    assert "over_po" in over["flags"]
    assert cost_mismatch(100, 105) is True
    assert cost_mismatch(100, 101) is False
    assert "Confirm required" in RULES_SUMMARY or "confirm" in RULES_SUMMARY.lower()


def test_assert_confirmable_skips_hold_and_blocks_mismatch():
    ready = assert_confirmable(
        {
            "lines": [
                {"bcode": "A", "qty": 1, "status": "ok"},
                {"bcode": "B", "qty": 2, "status": "hold"},
            ]
        }
    )
    assert len(ready) == 1
    with pytest.raises(HqReceiveError):
        assert_confirmable(
            {"lines": [{"bcode": "X", "qty": 1, "status": "mismatch"}]}
        )


def test_variance_requires_action_and_credit_note_plan():
    with pytest.raises(HqReceiveError) as exc:
        assert_confirmable(
            {
                "lines": [
                    {
                        "bcode": "A",
                        "bill_qty": 10,
                        "received_qty": 9,
                        "cost": 100,
                        "status": "ok",
                    }
                ]
            }
        )
    assert exc.value.code == "variance_unresolved"

    receipt = {
        "vendor_acctno": "V1",
        "tax": 0,
        "lines": [
            {
                "bcode": "A",
                "bill_qty": 10,
                "received_qty": 9,
                "cost": 100,
                "status": "ok",
                "variance_action": "credit_note",
            }
        ],
    }
    ready = assert_confirmable(receipt)
    assert ready[0]["qty"] == 10
    cn_lines = credit_note_lines(receipt)
    assert len(cn_lines) == 1
    assert cn_lines[0]["qty"] == 1
    assert cn_lines[0]["amount"] == 100
    plan = plan_credit_note(receipt, source_billno="BN691100001")
    assert plan is not None
    assert plan["is_vat"] is False
    assert plan["status"] == "completed"
    assert plan["beforetax"] == -100
    assert receipt_is_vat({"tax": 7}) is True
    vat_plan = plan_credit_note({**receipt, "tax": 7}, source_billno="BN691100001")
    assert vat_plan["is_vat"] is True
    assert vat_plan["status"] == "awaiting_vendor_doc"
    assert vat_plan["prefix"].startswith("7KCCN")

    wait_receipt = {
        "lines": [
            {
                "bcode": "A",
                "bill_qty": 10,
                "received_qty": 9,
                "cost": 100,
                "status": "ok",
                "variance_action": "wait_rest",
            }
        ]
    }
    ready_wait = assert_confirmable(wait_receipt)
    assert ready_wait[0]["qty"] == 9
    assert credit_note_lines(wait_receipt) == []


def test_ui_po_first_and_typed_cost():
    html = page(user_name="tester", write_enabled=False)
    assert "ดึงรายการจาก PO ที่เลือก" in html
    assert "AI Match ค้างรับ" not in html
    assert 'inputmode="decimal"' in html
    assert "/open-pos" in html
    assert "/products" in html
    assert "renderPoLines" in html
    assert "จัดการสินค้า" in html
    assert "PUT" in html and "/products/" in html


def test_ui_shows_hq_on_hand_after_open_qty():
    """Draft shows BCODE · ค้าง N · เหลือ HQ N (blue); PO preview same bit after ค้าง."""
    html = page(user_name="tester", write_enabled=False)
    assert "function hqOhBit(" in html
    assert "เหลือ HQ" in html
    assert ".hq-oh{color:#1d4ed8" in html
    assert "<strong>${esc(ln.bcode||'')}</strong>${ln.open_qty!=null?' · ค้าง '+ln.open_qty:''}${hqOhBit(ln)}" in html
    assert "ค้าง ${qty.toLocaleString('th-TH')}${ln.ui ? ' ' + esc(ln.ui) : ''}${hqOhBit(ln)}" in html
    # Stored on the line at pull/add time — cost/discount edits only re-render.
    assert "qtyoh2: ln.qtyoh2 != null && ln.qtyoh2 !== '' ? Number(ln.qtyoh2) : null" in html
    assert "qtyoh2: p.qtyoh2 != null && p.qtyoh2 !== '' ? Number(p.qtyoh2) : null" in html


def test_ui_add_product_uses_shared_parts9_form():
    html = page(user_name="tester", write_enabled=True)
    # "+ เพิ่มสินค้า" replaces the old create button on both the PO page and the keying page.
    assert 'id="btnNewProduct">+ เพิ่มสินค้า<' in html
    assert 'id="btnDraftNewProduct">+ เพิ่มสินค้า<' in html
    assert "สร้างสินค้าใหม่</button>" in html  # inside the add dialog
    # Search + create + copy come from the shared PARTS9 pieces, not a private form.
    assert "/product-search?q=" in html
    assert "function productFormHtml(px, opts)" in html
    assert "คัดลอกข้อมูลจากสินค้าเดิม" in html
    assert "/products/new" in html and "pfRead('np')" in html
    assert "PF_CATEGORIES_URL = '/hq-receive/api/categories'" in html
    # Default vendor = bill vendor; created product goes straight onto the bill.
    assert "pfSet('np', 'Vendor', state.vendor.acctno)" in html
    assert "addDraftLine(lineFromProduct(" in html
    # Latest cost hint, PO-bound and off-PO lines side by side.
    assert "ทุนล่าสุด" in html
    assert "ผูก PO" in html and "เพิ่มโดยไม่ผูก PO" in html
    assert "const kept = state.draftLines.filter(l => l.manual)" in html


def test_ui_edit_product_uses_shared_parts9_manage_form():
    html = page(user_name="tester", write_enabled=True)
    # Edit opens the central product form (same as PARTS9 จัดการสินค้า), not a private field grid.
    assert "productFormHtml('ep', {mode:'edit'})" in html
    assert "function pfValuesForEdit" in html
    assert "body.extra_numbers" in html and "body.remarks" in html
    assert "body['price'+n] = null" in html
    assert "/qtymin" in html
    # Saving must not rewrite bill qty / bill_price / discount / po_cost.
    assert "Do not touch po_cost" in html
    save_fn = html.split("async function saveEditProduct()")[1].split("function openDraft()")[0]
    assert "ln.bill_price =" not in save_fn
    assert "ln.po_cost =" not in save_fn
    assert "ln.bill_qty =" not in save_fn
    assert "ln.received_qty =" not in save_fn
    assert "epDescr" not in html  # old private edit form removed


def test_product_search_decorates_hits_with_vendor_open_po_lines(monkeypatch):
    from src.hq_receive import product_lookup as pl

    hits = [
        {"bcode": "A1", "descr": "no po", "prices": {"PRICE1": 10}, "costlast": 5.5, "ui1": "ชิ้น",
         "ui2": "ลัง", "mtp2": 10, "photos": ["/p/a1.jpg"], "qtyoh2": 3},
        {"bcode": "B2", "descr": "on po", "prices": {}, "costlast": None, "ui1": "ตัว", "photos": []},
    ]
    seen = {}

    def fake_search(q, **kw):
        seen.update(kw)
        return hits, None

    monkeypatch.setattr("src.parts9_explorer.search.search_products", fake_search)
    monkeypatch.setattr(
        pl,
        "list_open_lines",
        lambda acctno="": [
            {"bcode": "B2", "iclow_id": 7, "qty": 4, "hq_po_docno": "HP1"},
            {"bcode": "B2", "iclow_id": 8, "qty": 2, "hq_po_docno": "HP2"},
        ],
    )
    out = pl.search_payload(q="x", acctno="V1")
    assert seen["site"] == "hq" and seen["shop_only"] is False and seen["include_skip"] is True
    assert [h["bcode"] for h in out["products"]] == ["B2", "A1"]  # PO items first
    b2, a1 = out["products"]
    assert [l["iclow_id"] for l in b2["open_po_lines"]] == [7, 8] and b2["open_qty"] == 6
    assert a1["open_po_lines"] == [] and a1["costlast"] == 5.5 and a1["photo"] == "/p/a1.jpg"
    assert a1["price1"] == 10 and a1["ui"] == "ชิ้น"
    assert a1["ui1"] == "ชิ้น" and a1["ui2"] == "ลัง" and a1["mtp2"] == 10


def test_product_search_survives_open_line_failure_and_empty_query(monkeypatch):
    from src.hq_receive import product_lookup as pl

    assert pl.search_payload(q="  ", acctno="V1")["products"] == []
    monkeypatch.setattr(
        "src.parts9_explorer.search.search_products",
        lambda q, **kw: ([{"bcode": "A1", "prices": {}}], None),
    )

    def boom(acctno=""):
        raise RuntimeError("iclow down")

    monkeypatch.setattr(pl, "list_open_lines", boom)
    out = pl.search_payload(q="a", acctno="V1")
    assert out["count"] == 1 and out["products"][0]["open_po_lines"] == []


def test_create_payload_uses_explorer_auto_numbering(monkeypatch):
    from src.hq_receive import product_lookup as pl
    from src.parts9_explorer.writes import ExplorerWriteError

    got = {}

    def fake_create(payload, actor=""):
        got.update(payload, actor=actor)
        return {"bcode": "07000001", "descr": payload["descr"]}

    monkeypatch.setattr("src.parts9_explorer.writes.create_product_from_explorer", fake_create)
    out = pl.create_payload({"category": "07", "descr": "x", "vendor": "V1"}, actor="tester")
    assert out["bcode"] == "07000001" and got["category"] == "07" and got["actor"] == "tester"

    def bad(payload, actor=""):
        raise ExplorerWriteError("missing_category", "เลือกหมวด")

    monkeypatch.setattr("src.parts9_explorer.writes.create_product_from_explorer", bad)
    try:
        pl.create_payload({"descr": "x"}, actor="t")
    except HqReceiveError as exc:
        assert exc.code == "missing_category"
    else:
        raise AssertionError("expected HqReceiveError")


def test_update_payload_uses_explorer_writer(monkeypatch):
    from src.hq_receive import product_lookup as pl
    from src.parts9_explorer.writes import ExplorerWriteError

    got = {}

    def fake_update(bcode, fields, *, site, actor=""):
        got.update(bcode=bcode, site=site, actor=actor, **fields)
        return {"bcode": bcode, "descr": fields.get("descr"), "price2": fields.get("price2")}

    monkeypatch.setattr("src.parts9_explorer.writes.update_product_from_explorer", fake_update)
    out = pl.update_payload(
        "07000001",
        {"descr": "n", "price2": 12.5, "remarks": "note", "extra_numbers": ["X1"]},
        actor="tester",
        site="hq",
    )
    assert out["product"]["bcode"] == "07000001"
    assert got["price2"] == 12.5 and got["remarks"] == "note" and got["extra_numbers"] == ["X1"]
    assert got["actor"] == "tester" and got["site"] == "hq"

    def bad(bcode, fields, *, site, actor=""):
        raise ExplorerWriteError("nothing_to_update", "ไม่มีฟิลด์")

    monkeypatch.setattr("src.parts9_explorer.writes.update_product_from_explorer", bad)
    try:
        pl.update_payload("07000001", {"descr": "x"}, actor="t")
    except HqReceiveError as exc:
        assert exc.code == "nothing_to_update"
    else:
        raise AssertionError("expected HqReceiveError")


def test_main_from_bcode_and_po_key():
    assert _main_from_bcode("07051647") == 7
    assert _main_from_bcode("AB") is None
    assert _po_key({"hq_po_docno": "HP6911-AAAA", "docno": "X"}) == "HP6911-AAAA"
    assert _po_key({"docno": "DOC1"}) == "DOC1"


def test_line_preview_and_open_pos_shape():
    from src.hq_receive.iclow_open import _line_preview

    preview = _line_preview(
        {
            "bcode": "07051647",
            "descr": "ไส้กรอง",
            "model": "M1",
            "brand": "B1",
            "pcode": "P1",
            "mcode": "F1",
            "photo": "https://example/x.jpg",
            "qty": 3,
            "ui": "ชิ้น",
        }
    )
    assert preview["bcode"] == "07051647"
    assert preview["pcode"] == "P1"
    assert preview["photo"].endswith(".jpg")
    assert preview["qty"] == 3.0


def _iclow_select_then(update_rowcount: int = 1):
    select_result = MagicMock()
    select_result.mappings.return_value.first.return_value = {"ID": 9, "QTY": 10.0}
    update_result = MagicMock(rowcount=update_rowcount)
    conn = MagicMock()
    conn.execute.side_effect = [select_result, update_result]
    return conn


def test_apply_iclow_receive_reduces_on_wait_rest():
    conn = _iclow_select_then()
    result = _apply_iclow_receive(
        conn,
        iclow_id=9,
        line={
            "bcode": "A",
            "bill_qty": 10,
            "received_qty": 4,
            "variance_action": "wait_rest",
        },
        rcvdno="BN691100001",
        rcvddate=date(2026, 11, 9),
    )
    assert result == "reduced"
    assert conn.execute.call_count == 2
    reduce_sql = str(conn.execute.call_args_list[1].args[0])
    assert "SET QTY" in reduce_sql
    assert conn.execute.call_args_list[1].args[1]["qty"] == 6.0


def test_apply_iclow_receive_stamps_on_full():
    conn = _iclow_select_then()
    result = _apply_iclow_receive(
        conn,
        iclow_id=9,
        line={"bcode": "A", "bill_qty": 10, "received_qty": 10},
        rcvdno="BN691100001",
        rcvddate=date(2026, 11, 9),
    )
    assert result == "received"
    stamp_sql = str(conn.execute.call_args_list[1].args[0])
    assert "RECEIVED" in stamp_sql


def test_invoice_normalize_and_score():
    structured = _normalize_structured(
        {
            "vendor_billno": "IV-1",
            "bill_date": "2026-11-07",
            "lines": [
                {
                    "raw_code": "07051647",
                    "raw_name": "ไส้กรอง",
                    "qty": 2,
                    "cost": 50,
                    "confidence": 0.9,
                }
            ],
        }
    )
    assert structured["vendor_billno"] == "IV-1"
    assert structured["bill_date"] == "2026-11-07"
    assert structured["lines"][0]["amount"] == 100
    buddhist = _normalize_structured({"vendor_billno": "IV-1", "bill_date": "2569-11-07", "lines": []})
    assert buddhist["bill_date"] == "2026-11-07"
    dmy = _normalize_structured({"vendor_billno": "IV-1", "bill_date": "07/11/2569", "lines": []})
    assert dmy["bill_date"] == "2026-11-07"
    score = _score_match(
        {"raw_code": "07051647", "raw_name": "ไส้กรอง", "qty": 2},
        {"bcode": "07051647", "descr": "ไส้กรองเครื่อง", "qty": 2},
    )
    assert score >= 0.7


def _sticker_lines():
    return [{"bcode": "A1", "qty": 2, "descr": "x"}]


def _patch_stickers(monkeypatch, sticker_mod, saved):
    from src.transfer.sticker import StickerLabel  # noqa: F401

    monkeypatch.setattr(sticker_mod, "_labels_from_lines", lambda lines: [
        sticker_mod.resolve_sticker_labels(lines, {}, site="hq")[0]
    ])
    monkeypatch.setattr(sticker_mod, "build_batch_tspl", lambda labels, printer_model="": b"TSPL")
    monkeypatch.setattr(sticker_mod, "_record_job", lambda job: saved.append(job))


def test_hq_sticker_lan_print_uses_transfer_send_tspl_signature(monkeypatch):
    from src.hq_receive import stickers as sticker_mod

    saved, calls = [], []
    _patch_stickers(monkeypatch, sticker_mod, saved)
    monkeypatch.setattr(
        sticker_mod, "send_tspl",
        lambda payload, *, host, port=9100, timeout=5: calls.append((payload, host, port)),
    )
    out = sticker_mod.print_or_download(_sticker_lines(), action="print", printer_host="192.168.1.50")
    assert out["printed"] is True
    assert calls and calls[0][0] == b"TSPL" and calls[0][1] == "192.168.1.50"
    assert len(saved) == 1


def test_hq_sticker_lan_print_failure_not_recorded(monkeypatch):
    import pytest
    from src.hq_receive import stickers as sticker_mod
    from src.hq_receive.guards import HqReceiveError

    saved = []
    _patch_stickers(monkeypatch, sticker_mod, saved)

    def _boom(payload, *, host, port=9100, timeout=5):
        raise OSError("timed out")

    monkeypatch.setattr(sticker_mod, "send_tspl", _boom)
    with pytest.raises(HqReceiveError) as ei:
        sticker_mod.print_or_download(_sticker_lines(), action="print", printer_host="192.168.1.50")
    assert ei.value.code == "print_failed"
    assert "ไม่สำเร็จ" in ei.value.message
    assert saved == []


def _fake_settings(**kw):
    from types import SimpleNamespace

    base = dict(
        hq_receive_sticker_printer_model="",
        hq_receive_sticker_printer_host="",
        stock_check_sticker_printer_model="ttp244pro",
        stock_check_sticker_printer_host="192.168.1.77",
        stock_check_sticker_printer_port=9101,
    )
    base.update(kw)
    return SimpleNamespace(**base)


def test_hq_sticker_reuses_stock_check_printer(monkeypatch):
    from src.hq_receive import stickers as sticker_mod
    import src.stock_check.config as sc_cfg

    fake = _fake_settings()
    monkeypatch.setattr(sticker_mod, "get_hq_receive_settings", lambda: fake)
    monkeypatch.setattr(sc_cfg, "get_stock_check_settings", lambda: fake)
    assert sticker_mod.resolve_printer() == ("ttp244pro", "192.168.1.77", 9101)
    assert sticker_mod.config_payload()["default_host"] == "192.168.1.77"

    saved, calls = [], []
    _patch_stickers(monkeypatch, sticker_mod, saved)
    monkeypatch.setattr(
        sticker_mod, "send_tspl",
        lambda payload, *, host, port=9100, timeout=5: calls.append((host, port)),
    )
    out = sticker_mod.print_or_download(_sticker_lines(), action="print")
    assert out["printed"] is True and calls == [("192.168.1.77", 9101)]


def test_hq_sticker_own_config_overrides_stock_check(monkeypatch):
    from src.hq_receive import stickers as sticker_mod
    import src.stock_check.config as sc_cfg

    fake = _fake_settings(
        hq_receive_sticker_printer_host="10.0.0.5", hq_receive_sticker_printer_model="te310"
    )
    monkeypatch.setattr(sticker_mod, "get_hq_receive_settings", lambda: fake)
    monkeypatch.setattr(sc_cfg, "get_stock_check_settings", lambda: fake)
    model, host, _port = sticker_mod.resolve_printer()
    assert (model, host) == ("te310", "10.0.0.5")


# ---- cancel bill before confirm ----

@pytest.fixture
def memory_receipts(monkeypatch):
    from src.hq_receive import db

    monkeypatch.setattr(db, "_use_memory", lambda: True)
    db._MEMORY.clear()
    yield db
    db._MEMORY.clear()


def _draft(db):
    return db.create_receipt({"vendor_acctno": "V1", "lines": [{"bcode": "A1", "qty": 1}]})


def test_cancel_draft_sets_canceled_and_blocks_confirm_edit_print(memory_receipts, monkeypatch):
    from src.hq_receive import service

    db = memory_receipts
    rid = _draft(db)["receipt_id"]
    out = service.cancel_receipt(rid, actor="tester")
    assert out["receipt"]["status"] == "canceled"
    assert db.get_receipt(rid)["status"] == "canceled"

    with pytest.raises(HqReceiveError) as e:
        service.confirm_receipt(rid, actor="tester")
    assert e.value.code == "already_canceled"
    with pytest.raises(HqReceiveError) as e:
        db.update_receipt(rid, {"notes": "x"})
    assert e.value.code == "not_draft"
    with pytest.raises(HqReceiveError) as e:
        service.sticker_print({"receipt_id": rid, "lines": [{"bcode": "A1", "qty": 1}]}, actor="t")
    assert e.value.code == "receipt_canceled"
    with pytest.raises(HqReceiveError) as e:
        service.cancel_receipt(rid, actor="tester")
    assert e.value.code == "already_canceled"


def test_cancel_rejects_confirmed_receipt(memory_receipts):
    from src.hq_receive import service

    db = memory_receipts
    rid = _draft(db)["receipt_id"]
    db.mark_confirmed(rid, kcw_billno="BN1", pimas_billno="BN1", actor="t", dry_run=False)
    with pytest.raises(HqReceiveError) as e:
        service.cancel_receipt(rid, actor="tester")
    assert e.value.code == "not_cancelable"
    assert db.get_receipt(rid)["status"] == "confirmed"


def test_ui_has_cancel_bill_button():
    html = page(user_name="x", write_enabled=False)
    assert 'id="btnCancelBill"' in html
    assert "/cancel" in html


def test_create_receipt_does_not_silently_fallback_to_memory_on_supabase_error(monkeypatch):
    from src.hq_receive import db

    db._MEMORY.clear()
    monkeypatch.setattr(db, "_use_memory", lambda: False)
    fake_client = MagicMock()
    fake_client.schema.return_value.from_.return_value.insert.return_value.execute.side_effect = (
        RuntimeError("PGRST204: Could not find the 'bill_net' column")
    )
    monkeypatch.setattr(db, "get_hq_receive_supabase_client", lambda: fake_client)
    with pytest.raises(HqReceiveError) as exc:
        db.create_receipt({"vendor_acctno": "7HHT", "lines": [{"bcode": "03052646", "qty": 2}]})
    assert exc.value.code == "supabase_write_failed"
    assert db._MEMORY == {}


def test_assert_vendor_bill_header_requires_no_and_date():
    assert_vendor_bill_header({"vendor_billno": "INV-1", "vendor_bill_date": "2026-12-01"})
    with pytest.raises(HqReceiveError) as exc:
        assert_vendor_bill_header({"vendor_billno": "  ", "vendor_bill_date": "2026-12-01"})
    assert exc.value.code == "missing_vendor_billno"
    with pytest.raises(HqReceiveError) as exc:
        assert_vendor_bill_header({"vendor_billno": "INV-1", "vendor_bill_date": ""})
    assert exc.value.code == "missing_vendor_bill_date"
    assert_vendor_bill_header({"vendor_billno": "INV-1", "vendor_bill_date": "01/12/2026"})
    assert_vendor_bill_header({"vendor_billno": "INV-1", "vendor_bill_date": "01/12/2569"})
    with pytest.raises(HqReceiveError) as exc:
        assert_vendor_bill_header({"vendor_billno": "INV-1", "vendor_bill_date": "not-a-date"})
    assert exc.value.code == "missing_vendor_bill_date"


def test_confirm_requires_vendor_bill_header(memory_receipts, monkeypatch):
    from src.hq_receive import service

    db = memory_receipts
    rid = _draft(db)["receipt_id"]
    posted = []
    monkeypatch.setattr(service, "post_vendor_receive", lambda *a, **kw: posted.append(1))
    with pytest.raises(HqReceiveError) as exc:
        service.confirm_receipt(rid, actor="tester")
    assert exc.value.code == "missing_vendor_billno"
    assert posted == []

    db.update_receipt(rid, {"vendor_billno": "INV-9"})
    with pytest.raises(HqReceiveError) as exc:
        service.confirm_receipt(rid, actor="tester")
    assert exc.value.code == "missing_vendor_bill_date"
    assert posted == []


def test_confirm_refuses_memory_receipt_when_live_write_enabled(memory_receipts, monkeypatch):
    from src.hq_receive import db_v2, service
    from types import SimpleNamespace

    db = memory_receipts
    rid = _draft(db)["receipt_id"]
    db.update_receipt(rid, {"vendor_billno": "INV-9", "vendor_bill_date": "2026-12-01"})
    live_settings = SimpleNamespace(write_enabled=True, hq_receive_require_supabase=False)
    monkeypatch.setattr(db_v2, "get_hq_receive_settings", lambda: live_settings)
    monkeypatch.setattr(db_v2, "_use_memory", lambda: False)
    posted = []
    monkeypatch.setattr(service, "post_vendor_receive", lambda *a, **kw: posted.append(1))
    with pytest.raises(HqReceiveError) as exc:
        service.confirm_receipt(rid, actor="tester")
    assert exc.value.code == "supabase_required"
    assert posted == []


def test_confirm_retries_mark_confirmed_and_guards_if_supabase_still_fails(monkeypatch):
    from src.hq_receive import db_v2, service
    from types import SimpleNamespace

    receipt = {
        "receipt_id": "r-sync",
        "status": "draft",
        "vendor_acctno": "7HHT",
        "vendor_billno": "C261229659",
        "vendor_bill_date": "2026-12-01",
        "net": 627.95,
        "lines": [{"bcode": "03052646", "qty": 2, "status": "ok"}],
    }
    monkeypatch.setattr(service, "_MARK_CONFIRMED_RETRY_DELAYS", (0, 0))
    monkeypatch.setattr(service.db, "get_receipt", lambda rid: dict(receipt))
    monkeypatch.setattr(db_v2, "find_duplicate_vendor_bill", lambda a, b: None)
    monkeypatch.setattr(db_v2, "claim_confirm", lambda rid, actor="": {**receipt, "status": "confirming"})
    released = []
    monkeypatch.setattr(db_v2, "release_claim", lambda rid, actor="": released.append(rid))
    monkeypatch.setattr(
        service,
        "post_vendor_receive",
        lambda r, operator="": {
            "dry_run": False,
            "kcw_billno": "BN691200217",
            "pimas_billno": "BN691200217",
        },
    )
    monkeypatch.setattr(service, "get_hq_receive_settings", lambda: SimpleNamespace(write_enabled=True))
    monkeypatch.setattr(service, "_remember_vendor_vat", lambda *a, **kw: None)

    # Case 1: transient failure on attempt 1, succeeds on attempt 2.
    attempts = []

    def flaky_mark(rid, **kw):
        attempts.append(1)
        if len(attempts) == 1:
            raise RuntimeError("transient network error")
        return {**receipt, "status": "confirmed", "pimas_billno": kw["pimas_billno"]}

    monkeypatch.setattr(service.db, "mark_confirmed", flaky_mark)
    out = service.confirm_receipt("r-sync", actor="tester")
    assert len(attempts) == 2
    assert out["receipt"]["pimas_billno"] == "BN691200217"

    # Case 2: persistent failure after PARTS9 already committed -> clear error, claim NOT released.
    monkeypatch.setattr(
        service.db,
        "mark_confirmed",
        MagicMock(side_effect=RuntimeError("supabase down")),
    )
    with pytest.raises(HqReceiveError) as exc:
        service.confirm_receipt("r-sync", actor="tester")
    assert exc.value.code == "post_saved_supabase_failed"
    assert "BN691200217" in exc.value.message
    assert "ห้าม" in exc.value.message
    assert released == []


def test_recover_confirming_releases_to_draft_when_parts9_missing(memory_receipts, monkeypatch):
    from types import SimpleNamespace

    from src.hq_receive import service

    db = memory_receipts
    rid = _draft(db)["receipt_id"]
    db.update_receipt(
        rid,
        {
            "vendor_billno": "ิBV6912000006",
            "vendor_bill_date": "2026-12-10",
            "net": 1565.41,
            "bill_net": 1565.41,
            "lines": [
                {"bcode": "11056440", "qty": 2, "status": "ok"},
                {"bcode": "11051817", "qty": 2, "status": "ok"},
                {"bcode": "13052366", "qty": 2, "status": "ok"},
            ],
        },
    )
    # Simulate stuck confirm claim without going through live write_enabled guards.
    row = db.get_receipt(rid)
    row["status"] = "confirming"
    db._MEMORY[rid] = row

    monkeypatch.setattr(service, "get_hq_receive_settings", lambda: SimpleNamespace(write_enabled=True))
    monkeypatch.setattr(
        "src.hq_receive.writers.receive_pimas.find_posted_vendor_receive",
        lambda *a, **k: None,
    )
    out = service.recover_confirming_receipt(rid, actor="tester")
    assert out["action"] == "released_to_draft"
    saved = db.get_receipt(rid)
    assert saved["status"] == "draft"
    assert saved["vendor_billno"] == "BV6912000006"
    assert saved["pimas_billno"] is None


def test_recover_confirming_syncs_when_parts9_already_posted(memory_receipts, monkeypatch):
    from types import SimpleNamespace

    from src.hq_receive import service

    db = memory_receipts
    rid = _draft(db)["receipt_id"]
    db.update_receipt(
        rid,
        {
            "vendor_billno": "BV6912000006",
            "vendor_bill_date": "2026-12-10",
            "lines": [{"bcode": "11056440", "qty": 2, "status": "ok"}],
        },
    )
    row = db.get_receipt(rid)
    row["status"] = "confirming"
    db._MEMORY[rid] = row
    monkeypatch.setattr(service, "get_hq_receive_settings", lambda: SimpleNamespace(write_enabled=True))
    monkeypatch.setattr(
        "src.hq_receive.writers.receive_pimas.find_posted_vendor_receive",
        lambda *a, **k: {"pimas_billno": "BV6912000006", "acctno": "7MSC", "aftertax": 1565.41},
    )
    out = service.recover_confirming_receipt(rid, actor="tester")
    assert out["action"] == "synced_confirmed"
    saved = db.get_receipt(rid)
    assert saved["status"] == "confirmed"
    assert saved["pimas_billno"] == "BV6912000006"
    assert str(saved.get("kcw_billno") or "").startswith("KBN")


def test_recover_confirming_refuses_amend_claim(memory_receipts):
    from src.hq_receive import service

    db = memory_receipts
    rid = _draft(db)["receipt_id"]
    db.mark_confirmed(rid, kcw_billno="BN1", pimas_billno="BV1", actor="t", dry_run=False)
    # Simulate amend claim left confirming while confirmed_at remains.
    row = db.get_receipt(rid)
    row["status"] = "confirming"
    db._MEMORY[rid] = row
    with pytest.raises(HqReceiveError) as exc:
        service.recover_confirming_receipt(rid, actor="tester")
    assert exc.value.code == "amend_confirming"
    assert db.get_receipt(rid)["status"] == "confirming"


def test_ui_has_recover_confirming_controls():
    html = page(user_name="x", write_enabled=True)
    assert 'id="hdRecover"' in html
    assert "กู้บิลค้างยืนยัน" in html
    assert "/recover" in html or "recoverConfirming" in html


def test_post_vendor_receive_updates_icmas_vendor_with_costlast(monkeypatch):
    """Confirm stamps ICMAS.VENDOR from the bill creditor, same as COSTLAST."""
    from contextlib import contextmanager
    from types import SimpleNamespace

    from src.hq_receive.writers import receive_pimas

    class _Res:
        def __init__(self, rows=None, rowcount=1):
            self._rows = rows or []
            self.rowcount = rowcount

        def mappings(self):
            return self

        def first(self):
            return self._rows[0] if self._rows else None

    class _Conn:
        def __init__(self):
            self.log = []
            self.icmas = {
                "30050833": {
                    "MCODE": "",
                    "PCODE": "",
                    "DESCR": "part",
                    "UI1": "ชิ้น",
                    "UI2": "",
                    "MTP2": 1,
                    "LOCATION1": "A1",
                    "QTYOH2": 3.0,
                    "VENDOR": "7PB",
                }
            }

        def execute(self, stmt, params=None):
            sql = " ".join(str(stmt).split())
            params = dict(params or {})
            self.log.append((sql, params))
            if "FROM dbo.APMAS" in sql:
                return _Res([{"ACCTNAME": "CRRK Co"}])
            if "FROM dbo.ICMAS" in sql and "SELECT" in sql:
                row = self.icmas.get(params.get("bcode"))
                return _Res([dict(row)] if row else [])
            if "FROM dbo.PIMAS" in sql and "NOTENO" in sql:
                return _Res([])
            if "MAX(" in sql and "FROM dbo.PIMAS" in sql:
                return _Res([{"BILLNO": "BN691200000"}])
            if "UPDATE dbo.ICMAS" in sql and params.get("bcode") in self.icmas:
                row = self.icmas[params["bcode"]]
                row["QTYOH2"] = params.get("qty", row["QTYOH2"])
                if "cost" in params:
                    row["COSTLAST"] = params["cost"]
                if "costnet" in params:
                    row["COSTNET"] = params["costnet"]
                if "costset1" in params:
                    row["COSTSET1"] = params["costset1"]
                if "datelast" in params:
                    row["DATELAST"] = params["datelast"]
                if "vendor" in params:
                    row["VENDOR"] = params["vendor"]
                if "isvat" in params:
                    row["ISVAT"] = params["isvat"]
            return _Res([], rowcount=1)

    conn = _Conn()
    conn.icmas["30050833"]["ISVAT"] = "Y"

    @contextmanager
    def begin():
        yield conn

    monkeypatch.setattr(
        receive_pimas,
        "get_hq_receive_settings",
        lambda: SimpleNamespace(write_enabled=True),
    )
    monkeypatch.setattr(
        receive_pimas,
        "writer_engine_for_branch",
        lambda branch: SimpleNamespace(begin=begin),
    )

    receipt = {
        "vendor_acctno": "CRRK",
        "vendor_name": "CRRK Co",
        "vendor_billno": "INV-CRRK-1",
        "vendor_bill_date": "2026-12-01",
        "receive_date": "2026-12-01",
        "vat_mode": "non_vat",
        "doc_type": "delivery_note",
        "bill_net": 100.0,
        "lines": [
            {
                "bcode": "30050833",
                "descr": "part",
                "ui": "ชิ้น",
                "qty": 1,
                "bill_qty": 1,
                "received_qty": 1,
                "cost": 100.0,
                "amount": 100.0,
                "status": "ok",
            }
        ],
    }
    out = receive_pimas.post_vendor_receive(receipt, operator="tester")
    assert out["status"] == "confirmed"
    assert out["pimas_billno"] == "INV-CRRK-1"
    assert str(out["kcw_billno"]).startswith("KBN")
    assert out["kcw_billno"] != out["pimas_billno"]
    icmas_updates = [p for s, p in conn.log if "UPDATE dbo.ICMAS" in s and "VENDOR" in s]
    assert icmas_updates
    assert icmas_updates[0]["vendor"] == "CRRK"
    pimas_inserts = [(s, p) for s, p in conn.log if "INSERT INTO dbo.PIMAS" in s]
    assert pimas_inserts
    insert_sql, insert_params = pimas_inserts[0]
    assert insert_params["billno"] == "INV-CRRK-1"
    assert ", NULL, :remarks" in " ".join(insert_sql.split()) or ", NULL, :remarks" in insert_sql
    assert str(insert_params["remarks"]).startswith(str(out["kcw_billno"]))
    assert "noteno" not in insert_params
    assert not any("NOTEDATE" in s for s, _ in conn.log)
    assert icmas_updates[0]["bcode"] == "30050833"
    assert conn.icmas["30050833"]["VENDOR"] == "CRRK"
    assert conn.icmas["30050833"]["COSTLAST"] == 100.0
    # Non-VAT: COSTNET / COSTSET1 follow COSTLAST; DATELAST = receive date.
    assert conn.icmas["30050833"]["COSTNET"] == 100.0
    assert conn.icmas["30050833"]["COSTSET1"] == 100.0
    assert str(conn.icmas["30050833"]["DATELAST"]).startswith("2026-12-01")
    assert icmas_updates[0]["costnet"] == 100.0
    assert "COSTNET" in next(s for s, _ in conn.log if "UPDATE dbo.ICMAS" in s and "COSTLAST" in s)
    # PARTS9 purchase-history "Supp No." reads PIDET.ACCTNO (not only PIMAS).
    pidet_inserts = [p for s, p in conn.log if "INSERT INTO dbo.PIDET" in s]
    assert pidet_inserts
    assert pidet_inserts[0]["acctno"] == "CRRK"
    assert "ACCTNO" in next(s for s, _ in conn.log if "INSERT INTO dbo.PIDET" in s)
    # Delivery-note GR is not the tax invoice yet — product มีภาษี stays.
    assert conn.icmas["30050833"]["ISVAT"] == "Y"
    assert not any("ISVAT" in s for s, _ in conn.log if "UPDATE dbo.ICMAS" in s)


def test_post_vendor_receive_stamps_costnet_costset1_datelast_for_vat(monkeypatch):
    """VAT confirm: COSTNET = COSTLAST×1.07, COSTSET1 from bill_price, DATELAST set."""
    from contextlib import contextmanager
    from types import SimpleNamespace

    from src.hq_receive.writers import receive_pimas

    class _Res:
        def __init__(self, rows=None, rowcount=1):
            self._rows = rows or []
            self.rowcount = rowcount

        def mappings(self):
            return self

        def first(self):
            return self._rows[0] if self._rows else None

    class _Conn:
        def __init__(self):
            self.log = []
            self.icmas = {
                "22010026": {
                    "MCODE": "",
                    "PCODE": "",
                    "DESCR": "น้ำยาแอร์",
                    "UI1": "ถัง",
                    "UI2": "",
                    "MTP2": 1,
                    "LOCATION1": "A1",
                    "QTYOH2": 0.0,
                    "VENDOR": "OLD",
                    "COSTLAST": 4532.71,
                    "COSTNET": 4850.01,
                    "COSTSET1": 4850.0,
                    "DATELAST": "2026-08-25",
                }
            }

        def execute(self, stmt, params=None):
            sql = " ".join(str(stmt).split())
            params = dict(params or {})
            self.log.append((sql, params))
            if "FROM dbo.APMAS" in sql:
                return _Res([{"ACCTNAME": "7MTECH"}])
            if "FROM dbo.ICMAS" in sql and "SELECT" in sql:
                row = self.icmas.get(params.get("bcode"))
                return _Res([dict(row)] if row else [])
            if "FROM dbo.PIMAS" in sql:
                return _Res([])
            if "UPDATE dbo.ICMAS" in sql and params.get("bcode") in self.icmas:
                row = self.icmas[params["bcode"]]
                row["QTYOH2"] = params.get("qty", row["QTYOH2"])
                for key, col in (
                    ("cost", "COSTLAST"),
                    ("costnet", "COSTNET"),
                    ("costset1", "COSTSET1"),
                    ("datelast", "DATELAST"),
                    ("vendor", "VENDOR"),
                    ("isvat", "ISVAT"),
                ):
                    if key in params:
                        row[col] = params[key]
            return _Res([], rowcount=1)

    conn = _Conn()
    conn.icmas["22010026"]["ISVAT"] = "N"

    @contextmanager
    def begin():
        yield conn

    monkeypatch.setattr(
        receive_pimas,
        "get_hq_receive_settings",
        lambda: SimpleNamespace(write_enabled=True),
    )
    monkeypatch.setattr(
        receive_pimas,
        "writer_engine_for_branch",
        lambda branch: SimpleNamespace(begin=begin),
    )

    # Ticket case: 2 × 5,100 inc-VAT → COSTLAST 4766.3551, COSTNET 5100.
    receipt = {
        "vendor_acctno": "7MTECH",
        "vendor_name": "7MTECH",
        "vendor_billno": "69-M26173",
        "vendor_bill_date": "2026-12-18",
        "receive_date": "2026-12-18",
        "vat_mode": "inclusive",
        "doc_type": "tax_invoice",
        "bill_net": 10200.0,
        "lines": [
            {
                "bcode": "22010026",
                "descr": "น้ำยาแอร์",
                "ui": "ถัง",
                "qty": 2,
                "bill_qty": 2,
                "received_qty": 2,
                "bill_price": 5100.0,
                "entry_mode": "price",
                "status": "ok",
            }
        ],
    }
    out = receive_pimas.post_vendor_receive(receipt, operator="tester")
    assert out["status"] == "confirmed"
    row = conn.icmas["22010026"]
    assert abs(row["COSTLAST"] - 4766.3551) < 0.0002
    assert row["COSTNET"] == 5100.0
    assert row["COSTSET1"] == 5100.0  # bill_price kept in inc-VAT basis
    assert str(row["DATELAST"]).startswith("2026-12-18")
    assert row["VENDOR"] == "7MTECH"
    assert row["QTYOH2"] == 2.0
    assert row["ISVAT"] == "Y"
    # Native Kacc9: PIDET.PRICE = keyed bill unit; COSTSET1 tracks it.
    pidet_inserts = [p for s, p in conn.log if "INSERT INTO dbo.PIDET" in s]
    assert pidet_inserts
    assert pidet_inserts[0]["price"] == 5100.0
    assert pidet_inserts[0]["xprice"] == 5100.0

    # Overlay shape: entry_total_inc_vat only (no bill_price column) still stamps PRICE.
    conn.log.clear()
    conn.icmas["22010026"].update(
        {
            "QTYOH2": 0.0,
            "COSTLAST": 4532.71,
            "COSTNET": 4850.01,
            "COSTSET1": 4850.0,
            "DATELAST": "2026-08-25",
        }
    )
    receipt_entry = {
        **receipt,
        "lines": [
            {
                "bcode": "22010026",
                "descr": "น้ำยาแอร์",
                "ui": "ถัง",
                "qty": 2,
                "bill_qty": 2,
                "received_qty": 2,
                "entry_total_inc_vat": 10200.0,
                "discount": 0,
                "status": "ok",
            }
        ],
    }
    out2 = receive_pimas.post_vendor_receive(receipt_entry, operator="tester")
    assert out2["status"] == "confirmed"
    assert conn.icmas["22010026"]["COSTSET1"] == 5100.0
    pidet2 = [p for s, p in conn.log if "INSERT INTO dbo.PIDET" in s]
    assert pidet2 and pidet2[0]["price"] == 5100.0


def test_product_isvat_for_receipt_leaves_delivery_note_and_follows_vat():
    from src.hq_receive.writers.receive_pimas import product_isvat_for_receipt

    assert product_isvat_for_receipt({"doc_type": "delivery_note", "vat_mode": "inclusive"}, 70) is None
    assert product_isvat_for_receipt({"doc_type": "tax_invoice", "vat_mode": "inclusive"}, 70) == "Y"
    assert product_isvat_for_receipt({"doc_type": "non_vat", "vat_mode": "non_vat"}, 0) == "N"
