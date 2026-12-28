from __future__ import annotations

from datetime import date
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.hq_receive_app import app
from src.handlers.services_menu import services_menu_handlers_match
from src.hq_receive import db_v2, doctax, putaway, service
from src.hq_receive.calc import compute_totals, seven_tyi_fixture
from src.hq_receive.config import HqReceiveSettings
from src.hq_receive.rules import (
    assert_confirmable,
    line_pi_qty,
    line_sticker_qty,
    line_stock_qty,
)
from src.hq_receive.writers.receive_pimas import _apply_iclow_receive, plan_receive
from src.stock_check.auth import mint_access_token


def test_seven_tyi_bill_exact():
    lines, payload, expected = seven_tyi_fixture()
    out = compute_totals(lines, payload)
    assert abs(out["beforetax"] - expected["beforetax"]) < 0.005
    assert abs(out["vat"] - expected["vat"]) < 0.005
    assert abs(out["net"] - expected["net"]) < 0.005
    assert abs(out["rounding_adj"] - expected["rounding_adj"]) < 0.005
    by_code = {l["bcode"]: l for l in out["lines"]}
    assert by_code["07010524"]["unit_cost_4dp"] == 64.7099
    # Lines store ex-VAT base so re-running plan_receive stays idempotent.
    assert by_code["07010524"]["amount"] == 1553.04
    assert by_code["07010524"]["line_total_2dp"] == 1661.75
    # Stock total = 28 + 1 free = 29
    total_stock = sum(l["received_qty"] for l in out["lines"])
    assert total_stock == 29

    # Seven-TYI with same-SKU free (23+1=24) must pass confirmability and plan_receive.
    ready = assert_confirmable({"lines": lines})
    assert len(ready) == 4
    by_ready = {l["bcode"]: l for l in ready}
    assert by_ready["07010524"]["qty"] == 23  # PI posts paid qty only
    plan = plan_receive({"vendor_acctno": "7TYI", "vat_mode": "inclusive", "lines": lines})
    assert abs(plan["beforetax"] - expected["beforetax"]) < 0.005
    assert abs(plan["tax"] - expected["vat"]) < 0.005
    assert abs(plan["aftertax"] - expected["net"]) < 0.005


def test_thirteen_for_ten_thousand_exact():
    lines = [
        {"bcode": "X1", "bill_qty": 13, "free_qty": 0, "received_qty": 13, "entry_total_inc_vat": 10000.00, "status": "ok"}
    ]
    out = compute_totals(lines, {"vat_mode": "inclusive"})
    assert out["net"] == 10000.00


def test_sticker_zero_and_hold():
    assert line_sticker_qty({"bcode": "A", "bill_qty": 10, "received_qty": 0, "status": "ok"}) == 0
    assert line_sticker_qty({"bcode": "A", "bill_qty": 10, "received_qty": 8, "status": "hold"}) == 0
    assert line_sticker_qty({"bcode": "A", "bill_qty": 10, "received_qty": 8, "quarantine_qty": 3, "status": "ok"}) == 5


def test_stock_and_putaway_include_free_once():
    line = {"bcode": "07010524", "bill_qty": 23, "received_qty": 24, "free_qty": 1, "status": "ok"}
    assert line_stock_qty(line) == 24
    assert line_sticker_qty(line) == 24
    assert putaway._storable_for_line(line) == 24
    assert putaway._storable_for_line({**line, "status": "hold"}) == 0


def test_partial_and_free_iclow_receive():
    def _mock_conn(open_qty: float):
        sel = MagicMock()
        sel.mappings.return_value.first.return_value = {"ID": 9, "QTY": open_qty}
        upd = MagicMock(rowcount=1)
        conn = MagicMock()
        conn.execute.side_effect = [sel, upd]
        return conn

    # PO 10 / Bill 8 / Goods 8 without variance_action must leave 2 open (not stamp RECEIVED)
    c1 = _mock_conn(10.0)
    assert _apply_iclow_receive(c1, iclow_id=9, line={"bcode": "A", "bill_qty": 8, "received_qty": 8}, rcvdno="BN1", rcvddate=date(2026, 12, 3)) == "reduced"
    assert c1.execute.call_args_list[1].args[1]["qty"] == 2.0

    # PO 30 / Bill 23 + Free 1 = Received 24 -> consumes only 23 from PO, leaving 7 open
    c2 = _mock_conn(30.0)
    assert _apply_iclow_receive(c2, iclow_id=9, line={"bcode": "07010524", "bill_qty": 23, "free_qty": 1, "received_qty": 24}, rcvdno="BN1", rcvddate=date(2026, 12, 3)) == "reduced"
    assert c2.execute.call_args_list[1].args[1]["qty"] == 7.0

    # Credit note closes ICLOW even when received < open
    c3 = _mock_conn(10.0)
    assert _apply_iclow_receive(c3, iclow_id=9, line={"bcode": "A", "bill_qty": 10, "received_qty": 8, "variance_action": "credit_note"}, rcvdno="BN1", rcvddate=date(2026, 12, 3)) == "received"


def test_non_vat_draft_stays_non_vat():
    with patch("src.hq_receive.service.db.create_receipt", side_effect=lambda b: b):
        draft = service.create_draft(
            {
                "vendor_acctno": "V1",
                "vat_rate": 0,
                "tax": 0,
                "lines": [{"bcode": "A1", "bill_qty": 2, "received_qty": 2, "cost": 100}],
            },
            actor="Tester",
        )
    assert draft["vat_mode"] == "non_vat"
    assert draft["vat"] == 0.0
    assert draft["net"] == 200.0


def test_wait_rest_plan_matches_received_qty():
    receipt = {
        "vendor_acctno": "V1",
        "vat_mode": "non_vat",
        "lines": [
            {"bcode": "A1", "bill_qty": 10, "received_qty": 8, "cost": 100, "variance_action": "wait_rest", "status": "ok"}
        ],
    }
    plan = plan_receive(receipt)
    assert plan["beforetax"] == 800.0
    assert plan["aftertax"] == 800.0


def test_transport_and_putaway_memory_roundtrip():
    with patch.object(db_v2, "_use_memory", return_value=True):
        rnd = db_v2.create_transport_round({"received_by": "Tester", "box_count": 3})
        assert rnd["round_id"]
        log = db_v2.save_putaway({"receipt_id": "r1", "line_no": 10, "bcode": "07010524", "qty_stored": 2})
        assert log["qty_stored"] == 2
        fu = db_v2.save_follow_up({"kind": "amount_variance", "payload": {"delta": 1}})
        resolved = db_v2.resolve_follow_up(fu["id"], actor="Tester")
        assert resolved["status"] == "resolved"


def test_db_v2_exports_supabase_client_and_services_menu_matches():
    assert callable(db_v2.get_hq_receive_supabase_client)
    matched = services_menu_handlers_match()
    assert matched["hq_receive"] is True
    assert matched["hq_transport"] is True
    assert matched["hq_putaway"] is True


def test_routers_auth_cookies_and_v2_receipt_fields(monkeypatch):
    secret = "test-secret-for-hq-receive-v04-32b"
    settings = HqReceiveSettings(hq_receive_enabled=True, hq_receive_token_secret=secret)
    monkeypatch.setattr("app.routers.hq_receive._settings", lambda: settings)
    monkeypatch.setattr("app.routers.hq_receive._client_ip", lambda req: "203.0.113.10")

    token = mint_access_token(
        secret=secret,
        line_user_id="U123",
        display_name="Staff1",
        branch="HQ",
        ttl_seconds=3600,
        app="kcw-hq-receive",
    )

    client = TestClient(app)

    # Unauthenticated external IP gets 401
    assert client.get("/hq-receive/api/meta").status_code == 401
    assert client.get("/hq-transport/api/rounds").status_code == 401
    assert client.get("/hq-putaway/api/queue").status_code == 401
    assert client.get("/hq-putaway/api/counts").status_code == 401

    # Opening /hq-transport/?t=<token> sets session + staff cookies so /api/* works without ?t=
    with patch("src.staff_shell.access_log.log_service_access"):
        r_tr = client.get(f"/hq-transport/?t={token}")
    assert r_tr.status_code == 200
    assert "kcwShellMenuBtn" in r_tr.text
    with patch.object(db_v2, "_use_memory", return_value=True):
        r_rounds = client.get("/hq-transport/api/rounds")
    assert r_rounds.status_code == 200

    # Opening /hq-putaway/?t=<token> sets cookies and renders shell
    with patch("src.staff_shell.access_log.log_service_access"):
        r_pu = client.get(f"/hq-putaway/?t={token}")
    assert r_pu.status_code == 200
    assert "kcwShellMenuBtn" in r_pu.text
    assert "#8B632F" in r_pu.text
    # Queue rows must be clickable and open the receipt detail for storing.
    assert "openReceipt" in r_pu.text
    assert "/store" in r_pu.text
    assert "#F6F2EB" in r_pu.text
    assert "#166534" not in r_pu.text
    assert "#f4f7fb" not in r_pu.text

    # POST /hq-receive/api/receipts preserves v0.4 fields (doc_type, vat_mode, calc_mode)
    with patch("src.hq_receive.db._use_memory", return_value=True):
        res = client.post(
            "/hq-receive/api/receipts",
            json={
                "vendor_acctno": "7TYI",
                "vendor_billno": "B337657",
                "doc_type": "delivery_note",
                "vat_mode": "inclusive",
                "calc_mode": "reverse",
                "lines": [
                    {
                        "bcode": "07010524",
                        "bill_qty": 23,
                        "free_qty": 1,
                        "received_qty": 24,
                        "entry_total_inc_vat": 1661.75,
                    }
                ],
            },
        )
    assert res.status_code == 200
    body = res.json()
    assert body["doc_type"] == "delivery_note"
    assert body["vat_mode"] == "inclusive"
    assert body["calc_mode"] == "reverse"
    assert abs(body["net"] - 1661.75) < 0.02
    assert body["lines"][0]["free_qty"] == 1


def test_queue_payload_dedupes_and_ui_has_four_tabs():
    cn = {"credit_note_id": "cn1", "cn_billno": "7KCCN1", "aftertax": 10}
    with patch.object(doctax.db_v2, "list_follow_ups", return_value=[
        {"kind": "other", "id": "f1", "credit_note_id": "cn1"},
        {"kind": "amount_variance", "id": "f2", "credit_note_id": None},
        {"kind": "amount_variance", "id": "f2", "credit_note_id": None},
    ]), patch.object(doctax.db, "list_credit_notes", return_value=[cn, cn]), \
            patch.object(doctax.db, "list_claims", return_value=[]), \
            patch.object(doctax.db, "list_discrepancies", return_value=[]), \
            patch.object(doctax.db, "list_confirmed_delivery_notes", return_value=[]):
        out = doctax.queue_payload()
    assert [(i["kind"], i["id"]) for i in out["queue"]] == [
        ("amount_variance", "f2"), ("credit_note", "cn1")]
    assert out["counts"]["all"] == 2
    assert out["counts"]["credit_note"] == 1
    assert out["counts"]["anomaly"] == 1

    from src.hq_receive.ui import _HTML

    assert "<title>คีย์สินค้าเข้า HQ</title>" in _HTML
    assert "<h1>คีย์สินค้าเข้า HQ</h1>" in _HTML
    assert "รับสินค้าเข้า HQ" not in _HTML
    assert _HTML.count('data-tab="') == 4
    for label in ("คีย์สินค้า", "รอจัดการ", "บาร์โค้ด", "ประวัติ"):
        assert label in _HTML.split('<div class="tabs">')[1].split("</div>")[0]
    # Status bar + queue tab show explicit loading; status uses counts-only API.
    assert "/hq-putaway/api/counts" in _HTML
    assert "กำลังโหลดสรุปงาน" in _HTML
    assert "กำลังโหลดงานค้าง" in _HTML
    assert 'id="queueKinds"' in _HTML
    assert 'id="queueStatus"' in _HTML
    assert 'id="queueQ"' in _HTML
    assert 'id="queueTable"' in _HTML
    assert 'id="queueKind"' not in _HTML


def test_queue_pending_tax_batches_allocations_without_per_bill_get():
    hist = [
        {"receipt_id": "d1", "status": "confirmed", "doc_type": "delivery_note",
         "net": 100, "short_id": "S1", "vendor_acctno": "V1", "vendor_name": "Ven",
         "pimas_billno": "BN1", "updated_at": "2026-01-02"},
        {"receipt_id": "t1", "status": "confirmed", "doc_type": "tax_invoice", "net": 50},
    ]
    with patch.object(doctax.db_v2, "list_follow_ups", return_value=[]), \
         patch.object(doctax.db, "list_credit_notes", return_value=[]), \
         patch.object(doctax.db, "list_claims", return_value=[]), \
         patch.object(doctax.db, "list_discrepancies", return_value=[]), \
         patch.object(doctax.db, "list_confirmed_delivery_notes", return_value=hist), \
         patch.object(doctax.db_v2, "list_tax_allocations_for_receipts", return_value=[
             {"receipt_id": "d1", "allocated_net": 40},
         ]) as alloc, \
         patch.object(doctax.db, "get_receipt") as get_one:
        out = doctax.queue_payload()
    get_one.assert_not_called()
    alloc.assert_called_once_with(["d1"])
    pending = [i for i in out["queue"] if i["kind"] == "pending_tax_inv"]
    assert len(pending) == 1
    assert pending[0]["payload"]["remaining_net"] == 60.0


def test_queue_payload_filters_search_status_and_pages():
    open_cn = {
        "credit_note_id": "cn-open",
        "cn_billno": "7KCCN-OPEN",
        "aftertax": 10,
        "vendor_name": "บริษัทเอ",
        "vendor_acctno": "V001",
        "status": "awaiting_vendor_doc",
        "created_at": "2026-03-01T00:00:00+00:00",
    }
    done_cn = {
        "credit_note_id": "cn-done",
        "cn_billno": "7KCCN-DONE",
        "aftertax": 5,
        "vendor_name": "บริษัทบี",
        "vendor_acctno": "V002",
        "status": "completed",
        "created_at": "2026-02-01T00:00:00+00:00",
    }
    closed_claim = {
        "claim_id": "cl1",
        "wn_billno": "7KCWN1",
        "vendor_name": "บริษัทบี",
        "vendor_acctno": "V002",
        "status": "closed",
        "lines": [{"bcode": "PART99", "qty_claimed": 2, "qty_received": 2}],
        "created_at": "2026-02-15T00:00:00+00:00",
    }

    def list_cn(*, status="", **_kw):
        if status == "awaiting_vendor_doc":
            return [open_cn]
        if status == "completed":
            return [done_cn]
        return [open_cn, done_cn]

    def list_claims(*, status="", **_kw):
        if status == "closed":
            return [closed_claim]
        return []

    with patch.object(doctax.db_v2, "list_follow_ups", return_value=[]), \
         patch.object(doctax.db, "list_credit_notes", side_effect=list_cn), \
         patch.object(doctax.db, "list_claims", side_effect=list_claims), \
         patch.object(doctax.db, "list_discrepancies", return_value=[]), \
         patch.object(doctax.db, "list_confirmed_delivery_notes", return_value=[]), \
         patch.object(doctax.db_v2, "list_tax_invoice_docs", return_value=[]):
        open_only = doctax.queue_payload(status="open")
        done_only = doctax.queue_payload(status="done", kind="credit_note")
        claims_done = doctax.queue_payload(status="done", kind="claim_open")
        search = doctax.queue_payload(status="all", q="PART99")
        paged = doctax.queue_payload(status="all", page=1, page_size=1)

    assert [i["id"] for i in open_only["queue"]] == ["cn-open"]
    assert open_only["counts"]["credit_note"] == 1
    assert [i["id"] for i in done_only["queue"]] == ["cn-done"]
    assert done_only["queue"][0]["status"] == "done"
    assert [i["id"] for i in claims_done["queue"]] == ["cl1"]
    assert [i["id"] for i in search["queue"]] == ["cl1"]
    assert paged["total"] == 3
    assert paged["page_size"] == 1
    assert len(paged["queue"]) == 1


def test_putaway_counts_payload_omits_receipt_list():
    hist = [{"receipt_id": "r1", "status": "confirmed", "pimas_billno": "BN1"}]
    closure = {"r1": {"receipt_id": "r1", "reason": "x"}}
    with patch.object(putaway.db, "list_history", return_value=hist), \
         patch.object(putaway.db_v2, "list_putaway_closures", return_value=closure):
        out = putaway.counts_payload()
    assert "receipts" not in out
    assert out["counts"]["closed"] == 1


def test_ui_line_selection_checkboxes():
    from src.hq_receive.ui import _HTML

    assert 'id="selAll"' in _HTML and "data-sel=" in _HTML
    # only selected lines feed calc/save; unselected stay open on the PO
    assert "selectedLines().map(apiLine)" in _HTML
    assert "picked.map(apiLine)" in _HTML
    assert "function isSelected(ln){ return ln.selected !== false; }" in _HTML
    # review status is separate from select/hold; staff can ✓ without editing
    assert "function isVerified(ln){ return ln.verified === true; }" in _HTML
    assert 'id="lineFilter"' in _HTML
    assert "warnUnverifiedLines" in _HTML
    assert "#F0FDF4" in _HTML
    assert "assignPoSeq" in _HTML


def _putaway_receipt():
    return {
        "receipt_id": "r1",
        "status": "confirmed",
        "lines": [{"line_no": 10, "bcode": "B1", "received_qty": 5, "status": "ok", "location1": ""}],
    }


def test_putaway_detail_defaults_location_from_icmas():
    prod = MagicMock(bcode="B1", location1="A-01")
    with patch.object(putaway.db, "get_receipt", return_value=_putaway_receipt()), \
         patch.object(putaway.db_v2, "list_putaway", return_value=[]), \
         patch.object(putaway._parts9, "get_products_by_bcodes", return_value=[prod]), \
         patch.object(putaway, "_product_photos", return_value={}):
        out = putaway.detail_payload("r1")
    assert out["lines"][0]["location1"] == "A-01"
    assert out["lines"][0]["photo"] == "" and out["lines"][0]["photos"] == []


def test_putaway_detail_includes_existing_photo():
    with patch.object(putaway.db, "get_receipt", return_value=_putaway_receipt()), \
         patch.object(putaway.db_v2, "list_putaway", return_value=[]), \
         patch.object(putaway, "_current_locations", return_value={}), \
         patch.object(putaway, "_photo_urls", return_value=["https://x/B1.jpg"]):
        out = putaway.detail_payload("r1")
    assert out["lines"][0]["photo"] == "https://x/B1.jpg"


def test_putaway_photo_lookup_failure_means_no_photo():
    with patch.object(putaway, "_photo_urls", side_effect=RuntimeError("down")):
        assert putaway._product_photos(["B1", " ", "B1"]) == {"B1": []}


def test_putaway_upload_photo_returns_first_photo_and_maps_errors():
    from src.parts9_explorer import writes

    with patch.object(writes, "upload_product_image_bytes", return_value={"photos": ["u1", "u2"]}):
        assert putaway.upload_missing_product_photo(bcode="B1", image_bytes=b"x")["photo"] == "u1"
    err = writes.ExplorerWriteError("empty_image", "ไม่มีไฟล์รูป")
    with patch.object(writes, "upload_product_image_bytes", side_effect=err):
        with pytest.raises(putaway.HqReceiveError):
            putaway.upload_missing_product_photo(bcode="B1", image_bytes=b"")


def test_putaway_page_has_photo_capture_ui():
    from app.routers.hq_putaway import _PAGE_HTML as html

    assert "ยังไม่มีรูป" in html and 'capture="environment"' in html and "/photo" in html


def test_putaway_store_writes_changed_location_back():
    prod = MagicMock(bcode="B1", location1="A-01")
    settings = MagicMock(pos_mssql_writer_username="w")
    with patch.object(putaway.db, "get_receipt", return_value=_putaway_receipt()), \
         patch.object(putaway.db_v2, "list_putaway", return_value=[]), \
         patch.object(putaway.db_v2, "save_putaway", side_effect=lambda p: p) as save, \
         patch.object(putaway._parts9, "get_product_by_bcode", return_value=prod), \
         patch.object(putaway, "get_stock_check_settings", return_value=settings), \
         patch.object(putaway._parts9, "update_product_location") as upd:
        putaway.confirm_store(receipt_id="r1", line_no=10, qty_stored=2, location1="B-02")
        upd.assert_called_once_with("B1", location1="B-02")
        assert save.call_args[0][0]["location1"] == "B-02"
        upd.reset_mock()
        putaway.confirm_store(receipt_id="r1", line_no=10, qty_stored=2, location1="A-01")
        upd.assert_not_called()


def test_history_detail_is_read_only_and_reports_putaway_state():
    receipt = {
        "receipt_id": "r1",
        "status": "confirmed",
        "pimas_billno": "7KC001",
        "lines": [
            {"line_no": 1, "bcode": "A", "received_qty": 10, "status": "ok"},
            {"line_no": 2, "bcode": "B", "received_qty": 4, "status": "ok"},
            {"line_no": 3, "bcode": "C", "received_qty": 3, "status": "ok"},
            {"line_no": 4, "bcode": "D", "received_qty": 2, "status": "hold"},
        ],
    }
    logs = [
        {"line_no": 1, "qty_stored": 10},
        {"line_no": 2, "qty_stored": 1},
    ]
    with patch.object(service.db, "get_receipt", return_value=receipt), \
         patch.object(db_v2, "list_putaway", return_value=logs):
        out = service.history_detail_payload("r1")
    assert "lines" not in out["receipt"]
    assert out["receipt"]["pimas_billno"] == "7KC001"
    assert [ln["store_status"] for ln in out["lines"]] == ["done", "partial", "waiting", "none"]


def test_history_ui_has_table_search_sort_and_view():
    from src.hq_receive.ui import _HTML

    for token in (
        'id="historyTable"',
        'id="historyQ"',
        'data-sort="date"',
        'data-sort="vendor_billno"',
        'data-sort="bill"',
        "เลขที่บิลเจ้าหนี้",
        "เลข BN",
        "histVendorBillNo",
        "data-view",
        "/detail",
        "data-bc",
        "data-cancel",
        "data-resume",
        'id="hdResume"',
        "ทำรายการต่อ",
        "resumeDraft(",
        # Search must hit the DB (not only the open page).
        "params.set('q'",
        "scheduleHistorySearch",
        "histState.loadedQ",
        # Server-side pagination (30 / page).
        "HIST_PAGE_SIZE = 30",
        'id="historyPager"',
        "renderHistoryPager",
        "loadHistory({page:",
        "histState.page = 1",
        # Deep-link from pay-notes ดูบิลซื้อ (?tab=history&q=&open=1).
        "tab=history",
        "deepOpen",
        "openHistoryDetail(exact)",
    ):
        assert token in _HTML


def test_history_filter_parts_skip_uuid_ilike():
    """PostgREST must not ``ilike`` uuid ``receipt_id`` (Postgres 42883)."""
    from src.hq_receive import db

    parts = db._history_filter_parts("6912-029")
    assert not any(p.startswith("receipt_id.ilike.") for p in parts)
    assert any(p.startswith("vendor_billno.ilike.%6912-029%") for p in parts)
    assert any(p.startswith("kcw_billno.ilike.%6912-029%") for p in parts)
    assert any(p.startswith("vendor_acctno.ilike.%6912-029%") for p in parts)

    rid = "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
    uuid_parts = db._history_filter_parts(rid)
    assert f"receipt_id.eq.{rid}" in uuid_parts
    assert not any(p.startswith("receipt_id.ilike.") for p in uuid_parts)


def test_list_history_search_finds_older_than_recent_window(monkeypatch):
    """History tab loads a recent page; ``q`` must still find older receipts."""
    from src.hq_receive import db

    monkeypatch.setattr(db, "_use_memory", lambda: True)
    db._MEMORY.clear()
    # 120 newest rows without the target bill no, then an older match.
    for i in range(120):
        rid = f"r-new-{i:03d}"
        db._MEMORY[rid] = {
            "receipt_id": rid,
            "short_id": rid[-8:].upper(),
            "status": "confirmed",
            "vendor_acctno": "V1",
            "vendor_name": "Vendor",
            "vendor_billno": f"INV-NEW-{i:03d}",
            "kcw_billno": f"KBN6912{i:05d}",
            "pimas_billno": f"KBN6912{i:05d}",
            "updated_at": f"2026-12-11T{i % 24:02d}:00:00+00:00",
            "net": 100,
        }
    db._MEMORY["r-old"] = {
        "receipt_id": "r-old",
        "short_id": "OLD00001",
        "status": "confirmed",
        "vendor_acctno": "V9",
        "vendor_name": "Old Vendor",
        "vendor_billno": "6912-029",
        "kcw_billno": "KBN691100999",
        "pimas_billno": "KBN691100999",
        "updated_at": "2026-12-05T08:00:00+00:00",
        "net": 250,
    }
    recent = db.list_history(limit=100)
    assert len(recent) == 100
    assert all(r["vendor_billno"] != "6912-029" for r in recent)

    found = db.list_history(limit=100, q="6912-029")
    assert [r["receipt_id"] for r in found] == ["r-old"]

    by_bn = db.list_history(limit=100, q="KBN691100999")
    assert [r["receipt_id"] for r in by_bn] == ["r-old"]

    by_acct = db.list_history(limit=100, q="V9")
    assert [r["receipt_id"] for r in by_acct] == ["r-old"]

    # Thai status label maps to confirmed; widen limit so older confirmed rows are included.
    by_status = db.list_history(limit=200, q="รับเข้าแล้ว")
    assert any(r["receipt_id"] == "r-old" for r in by_status)
    assert all(r["status"] == "confirmed" for r in by_status)

    payload = service.history_payload(page=1, page_size=30, q="6912-029")
    assert [r["receipt_id"] for r in payload["receipts"]] == ["r-old"]
    assert payload["total"] == 1
    assert payload["page"] == 1
    assert payload["page_size"] == 30
    db._MEMORY.clear()


def test_list_history_page_paginates_newest_first(monkeypatch):
    from src.hq_receive import db

    monkeypatch.setattr(db, "_use_memory", lambda: True)
    db._MEMORY.clear()
    for i in range(75):
        rid = f"r-{i:03d}"
        db._MEMORY[rid] = {
            "receipt_id": rid,
            "short_id": f"S{i:03d}",
            "status": "confirmed",
            "vendor_acctno": "V1",
            "vendor_name": "Vendor",
            "vendor_billno": f"INV-{i:03d}",
            "kcw_billno": f"KBN{i:09d}",
            "pimas_billno": f"KBN{i:09d}",
            "updated_at": f"2026-12-{(i % 28) + 1:02d}T12:00:00+00:00",
            "net": i,
        }
    page1 = db.list_history_page(page=1, page_size=30)
    page2 = db.list_history_page(page=2, page_size=30)
    page3 = db.list_history_page(page=3, page_size=30)
    assert page1["total"] == 75
    assert page1["page"] == 1
    assert page1["page_size"] == 30
    assert len(page1["receipts"]) == 30
    assert len(page2["receipts"]) == 30
    assert len(page3["receipts"]) == 15
    assert page1["receipts"][0]["receipt_id"] != page2["receipts"][0]["receipt_id"]
    # Newest first across page boundaries (no overlap).
    ids1 = {r["receipt_id"] for r in page1["receipts"]}
    ids2 = {r["receipt_id"] for r in page2["receipts"]}
    assert not (ids1 & ids2)
    assert page1["receipts"][0]["updated_at"] >= page1["receipts"][-1]["updated_at"]
    assert page1["receipts"][-1]["updated_at"] >= page2["receipts"][0]["updated_at"]

    searched = service.history_payload(page=1, page_size=30, q="INV-010")
    assert searched["total"] == 1
    assert searched["page"] == 1
    assert [r["receipt_id"] for r in searched["receipts"]] == ["r-010"]
    db._MEMORY.clear()


def test_closed_putaway_receipt_leaves_backlog_without_fake_logs():
    hist = [{"receipt_id": "r1", "status": "confirmed", "pimas_billno": "BN691200211"}]
    closure = {"r1": {"receipt_id": "r1", "reason": "จัดเก็บเรียบร้อยก่อนเริ่มใช้งานระบบใหม่"}}
    with patch.object(putaway.db, "list_history", return_value=hist), \
         patch.object(putaway.db_v2, "list_putaway_closures", return_value=closure), \
         patch.object(putaway.db_v2, "save_putaway") as save:
        out = putaway.queue_payload()
        with patch.object(putaway.db, "get_receipt", return_value=_putaway_receipt()):
            with pytest.raises(putaway.HqReceiveError) as ei:
                putaway.confirm_store(receipt_id="r1", line_no=10, qty_stored=1)
    assert ei.value.code == "putaway_closed"
    assert out["receipts"][0]["stage"] == "closed"
    assert out["counts"]["closed"] == 1 and out["counts"]["waiting_print"] == 0
    save.assert_not_called()


def test_close_without_putaway_requires_reason_and_writes_closure_only():
    with patch.object(putaway.db, "get_receipt", return_value=_putaway_receipt()), \
         patch.object(putaway.db_v2, "close_putaway", side_effect=lambda **k: k) as close, \
         patch.object(putaway.db_v2, "save_putaway") as save:
        with pytest.raises(putaway.HqReceiveError):
            putaway.close_without_putaway(receipt_ids=["r1"], reason=" ")
        putaway.close_without_putaway(receipt_ids=["r1"], reason="x", closed_by="u")
    close.assert_called_once()
    save.assert_not_called()


def test_sticker_pending_lists_waiting_print_receipts_only():
    hist = [
        {"receipt_id": "r1", "status": "confirmed", "pimas_billno": "7KC001", "short_id": "s1"},
        {"receipt_id": "r2", "status": "confirmed", "pimas_billno": "7KC002", "short_id": "s2"},
        {"receipt_id": "r3", "status": "draft"},
    ]
    receipt = {
        "receipt_id": "r1",
        "status": "confirmed",
        "lines": [
            {"line_no": 1, "bcode": "A", "descr": "a", "received_qty": 3, "status": "ok"},
            {"line_no": 2, "bcode": "B", "received_qty": 2, "status": "hold"},
            {"line_no": 3, "bcode": "C", "received_qty": 0, "status": "ok"},
        ],
    }

    def jobs_for_receipts(receipt_ids):
        return (
            [{"job_id": "j", "receipt_id": "r2", "created_at": "2026-01-01T00:00:00+00:00"}]
            if "r2" in receipt_ids
            else []
        )

    def receipts_batch(receipt_ids, **_kwargs):
        return {rid: {**receipt, "receipt_id": rid} for rid in receipt_ids}

    with patch.object(putaway.db, "list_history", return_value=hist), \
         patch.object(putaway.db_v2, "list_putaway_closures", return_value={}), \
         patch.object(putaway.db_v2, "list_putaway_for_receipts", return_value=[]), \
         patch.object(putaway.db_v2, "sticker_increase_map", return_value={}), \
         patch.object(putaway.db, "list_print_jobs_for_receipts", side_effect=jobs_for_receipts), \
         patch.object(putaway.db, "get_receipts_batch", side_effect=receipts_batch), \
         patch.object(service.db, "get_receipts_batch", side_effect=receipts_batch):
        out = service.sticker_pending_payload()
    assert out["count"] == 1
    assert out["receipts"][0]["receipt_id"] == "r1"
    assert out["receipts"][0]["lines"] == [{"bcode": "A", "qty": 3, "descr": "a"}]


def test_sticker_pending_and_jobs_expose_vendor_billno_for_display():
    hist = [{"receipt_id": "r1", "status": "confirmed", "pimas_billno": "7KC001", "short_id": "s1",
             "vendor_billno": " INV-9 ", "vendor_acctno": "AC01"}]
    receipt = {"receipt_id": "r1", "status": "confirmed",
               "lines": [{"line_no": 1, "bcode": "A", "received_qty": 1, "status": "ok"}]}

    def receipts_batch(receipt_ids, **_kwargs):
        return {rid: {**receipt, "receipt_id": rid} for rid in receipt_ids}

    with patch.object(putaway.db, "list_history", return_value=hist), \
         patch.object(putaway.db_v2, "list_putaway_closures", return_value={}), \
         patch.object(putaway.db_v2, "list_putaway_for_receipts", return_value=[]), \
         patch.object(putaway.db_v2, "sticker_increase_map", return_value={}), \
         patch.object(putaway.db, "list_print_jobs_for_receipts", return_value=[]), \
         patch.object(putaway.db, "get_receipts_batch", side_effect=receipts_batch), \
         patch.object(service.db, "get_receipts_batch", side_effect=receipts_batch):
        out = service.sticker_pending_payload()
    assert out["receipts"][0]["vendor_billno"] == "INV-9"
    assert out["receipts"][0]["pimas_billno"] == "7KC001"

    jobs = [{"job_id": "j1", "receipt_id": "r1", "pimas_billno": "7KC001"}]
    with patch.object(service.sticker_svc, "list_jobs", return_value=jobs), \
         patch.object(service.db, "list_history", return_value=hist):
        res = service.sticker_jobs()
    assert res["jobs"][0]["vendor_billno"] == "INV-9"
    assert res["jobs"][0]["vendor_acctno"] == "AC01"
    assert res["jobs"][0]["pimas_billno"] == "7KC001"


def test_sticker_tab_supports_select_all_pending_and_reprint():
    from src.hq_receive.ui import _HTML

    for token in ('id="stickerSelAll"', "/stickers/pending", "loadStickerPending", "พิมพ์ซ้ำ", "stickerReceiptId"):
        assert token in _HTML


def test_sticker_tab_supports_multi_bill_selection():
    from src.hq_receive.ui import _HTML

    for token in ("pendingSelAll", "bill-sel", "rebuildStickerFromPendingSel", "stickerPendingSel"):
        assert token in _HTML


def test_multi_bill_print_records_one_job_per_bill():
    from src.hq_receive import stickers

    saved = []
    lines = [
        {"bcode": "A", "qty": 3, "receipt_id": "r1", "pimas_billno": "7KC001"},
        {"bcode": "B", "qty": 2, "receipt_id": "r2", "pimas_billno": "7KC002"},
        {"bcode": "A", "qty": 4, "receipt_id": "r2", "pimas_billno": "7KC002"},
    ]
    with patch.object(stickers, "_labels_from_lines", return_value=[]), \
         patch.object(stickers, "validate_batch", return_value=None), \
         patch.object(stickers, "build_batch_tspl", return_value=b"x"), \
         patch.object(stickers, "count_copies", return_value=9), \
         patch.object(stickers, "_record_job", side_effect=saved.append):
        out = stickers.print_or_download(lines, action="download", actor="t")
    assert out["copies"] == 9
    assert [(j["receipt_id"], j["pimas_billno"], j["copies"]) for j in saved] == [
        ("r1", "7KC001", 3),
        ("r2", "7KC002", 6),
    ]
    assert saved[1]["lines"] == [{"bcode": "B", "qty": 2}, {"bcode": "A", "qty": 4}]


def test_putaway_queue_exposes_vendor_billno_and_receive_date():
    hist = [
        {"receipt_id": "r1", "status": "confirmed", "pimas_billno": "BN1", "vendor_billno": " INV-9 ",
         "receive_date": "2026-12-03"},
        {"receipt_id": "r2", "status": "confirmed", "pimas_billno": "BN2", "confirmed_at": "2026-12-01T03:00:00+00:00"},
    ]
    closure = {r["receipt_id"]: {"reason": "x"} for r in hist}
    with patch.object(putaway.db, "list_history", return_value=hist), \
         patch.object(putaway.db_v2, "list_putaway_closures", return_value=closure):
        out = putaway.queue_payload()["receipts"]
    assert (out[0]["vendor_billno"], out[0]["receive_date"], out[0]["pimas_billno"]) == ("INV-9", "2026-12-03", "BN1")
    assert (out[1]["vendor_billno"], out[1]["receive_date"]) == ("", "2026-12-01")


def test_putaway_page_has_date_filter_and_single_line_bill():
    from app.routers.hq_putaway import _PAGE_HTML

    for token in ('id="dm"', 'id="d1"', 'id="d2"', "ทุกวันที่", "วันที่รับสินค้าเข้า", "vendor_billno", "inDateFilter"):
        assert token in _PAGE_HTML


def _batch_receipt():
    return {
        "receipt_id": "r1",
        "status": "confirmed",
        "lines": [
            {"line_no": 10, "bcode": "B1", "received_qty": 5, "status": "ok", "location1": "A-01"},
            {"line_no": 20, "bcode": "B2", "received_qty": 3, "status": "ok", "location1": "A-02"},
        ],
    }


def test_putaway_store_batch_validates_and_reports_per_item():
    rid = "0b5d6c0e-8f3f-4a53-9d1a-6a9d8f0c1111"
    items = [
        {"line_no": 10, "qty_stored": 2, "request_id": rid},
        {"line_no": 20, "qty_stored": 9},  # over remaining
        {"line_no": 99, "qty_stored": 1},  # unknown line
        {"line_no": 10, "qty_stored": 1},  # duplicate in request
        {"line_no": 20, "qty_stored": 0},  # line already seen
    ]
    with patch.object(putaway.db, "get_receipt", return_value=_batch_receipt()), \
         patch.object(putaway.db_v2, "list_putaway_closures", return_value={}), \
         patch.object(putaway.db_v2, "list_putaway", return_value=[]), \
         patch.object(putaway, "_current_locations", return_value={}), \
         patch.object(putaway.db_v2, "save_putaway", side_effect=lambda p: p) as save:
        out = putaway.confirm_store_batch(receipt_id="r1", items=items, stored_by="u")
    assert [r["ok"] for r in out] == [True, False, False, False, False]
    assert [r.get("error") for r in out[1:]] == ["over_store", "not_found", "duplicate_line", "duplicate_line"]
    save.assert_called_once()
    assert save.call_args[0][0]["log_id"] == rid and save.call_args[0][0]["qty_stored"] == 2


def test_putaway_store_batch_retry_with_same_request_id_does_not_save_twice():
    rid = "0b5d6c0e-8f3f-4a53-9d1a-6a9d8f0c1111"
    logs = [{"log_id": rid, "receipt_id": "r1", "line_no": 10, "qty_stored": 5}]
    with patch.object(putaway.db, "get_receipt", return_value=_batch_receipt()), \
         patch.object(putaway.db_v2, "list_putaway_closures", return_value={}), \
         patch.object(putaway.db_v2, "list_putaway", return_value=logs), \
         patch.object(putaway.db_v2, "save_putaway") as save:
        out = putaway.confirm_store_batch(receipt_id="r1", items=[{"line_no": 10, "qty_stored": 5, "request_id": rid}])
    assert out[0]["ok"] and out[0]["duplicate"]
    save.assert_not_called()


def test_putaway_store_batch_location_failure_does_not_block_other_items():
    err = putaway.HqReceiveError("location_update_failed", "x")
    with patch.object(putaway.db, "get_receipt", return_value=_batch_receipt()), \
         patch.object(putaway.db_v2, "list_putaway_closures", return_value={}), \
         patch.object(putaway.db_v2, "list_putaway", return_value=[]), \
         patch.object(putaway, "_current_locations", return_value={}), \
         patch.object(putaway, "_sync_product_location", side_effect=[err, None]), \
         patch.object(putaway.db_v2, "save_putaway", side_effect=lambda p: p) as save:
        out = putaway.confirm_store_batch(receipt_id="r1", items=[
            {"line_no": 10, "qty_stored": 1, "location1": "Z"}, {"line_no": 20, "qty_stored": 1, "location1": "Y"}])
    assert [r["ok"] for r in out] == [False, True]
    assert save.call_count == 1


def test_putaway_page_has_batch_select_ui():
    from app.routers.hq_putaway import _PAGE_HTML as html

    for token in ('id="selall"', 'id="sbtn"', "store-batch", "position:sticky", "askMissingPhoto", "snapshot()"):
        assert token in html
