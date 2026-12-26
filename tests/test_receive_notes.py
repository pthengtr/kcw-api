from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from src.handlers.receive_notes_entry import is_receive_notes_command
from src.receive_notes.company_banks import (
    brdet_line_from_payment,
    list_company_receive_accounts,
    resolve_company_receive_account,
)
from src.receive_notes.noteno import buddhist_yymm, note_stem
from src.receive_notes.parts9 import (
    credit_term_days,
    infer_settle_method,
    sort_bills_for_display,
    suggested_due_date,
)
from src.receive_notes.tiger import ar_pos_bill_id, is_ar_pos_bill_id, receipt_id_from_pos_bill_id
from src.receive_notes.writer import voucher_stem
from src.staff_shell.catalog import get_service


def test_receive_notes_commands():
    assert is_receive_notes_command("รับชำระลูกหนี้")
    assert is_receive_notes_command("รับชำระ")
    assert is_receive_notes_command("receivenote")
    assert is_receive_notes_command(" receive note ")
    assert not is_receive_notes_command("ชำระเจ้าหนี้")


def test_catalog_entry():
    svc = get_service("receive-notes")
    assert svc is not None
    assert svc.port == 8797
    assert svc.path == "/receive-notes/"
    assert "HQ" in svc.hosts
    assert svc.icon == "ar"


def test_number_stems_match_product_series():
    when = datetime(2026, 11, 18, tzinfo=ZoneInfo("Asia/Bangkok"))
    assert buddhist_yymm(when) == "6911"
    # VAT
    assert note_stem("1", when) == "BN6911-"
    assert voucher_stem("1", when) == "RC6911-"
    # Non-VAT
    assert note_stem("2", when) == "BNN6911-"
    assert voucher_stem("2", when) == "RCN6911-"
    # Marketplace TAD → RVI
    assert voucher_stem("1", when, acctno="7LAZ1") == "RVI6911-"
    assert voucher_stem("2", when, acctno="7SP") == "RVI6911-"
    assert voucher_stem("1", when, acctno="7ICE") == "RVI6911-"


def test_proof_required_skips_cash_and_rvi():
    from src.receive_notes.writer import proof_required, uses_rvi_voucher

    assert uses_rvi_voucher("7LAZ1")
    assert uses_rvi_voucher("7iaps")
    assert not uses_rvi_voucher("C001")
    assert proof_required(voucno="RC6911-001", settle_method="transfer") is True
    assert proof_required(voucno="RC6911-001", settle_method="cash") is False
    assert proof_required(voucno="RVI6911-001", settle_method="transfer") is False
    assert proof_required(voucno="RVI6911-001", settle_method="cash") is False


def test_brdet_transfer_line():
    line = brdet_line_from_payment(
        settle_method="transfer",
        chkno="",
        chkamt=100.0,
        chkdate="2026-11-18",
        receive_bank_key="kbank_91723",
    )
    assert line["chkno"] == "โอน"
    assert line["acctno"] == "2101.1"
    assert "91723" in line["bankname"]


def test_brdet_cash_line():
    line = brdet_line_from_payment(
        settle_method="cash",
        chkno="",
        chkamt=50,
        chkdate="2026-11-18",
        tiger_payment_no="PA2601",
    )
    assert line["chkno"] == "PA2601"
    assert line["bankname"] == ""
    assert line["acctno"] == ""


def test_company_receive_accounts_product_list():
    labels = {a["label"] for a in list_company_receive_accounts()}
    assert labels == {
        "กรุงไทย 248-0-44244-6",
        "กรุงไทย 248-6-00138-7",
        "กรุงไทย 248-0-42113-9",
        "กสิกร 064-8-91723-6",
        "กสิกร 064-8-92039-3",
    }
    acct = resolve_company_receive_account(None)
    assert acct["key"] == "ktb_44244"
    # legacy alias
    assert resolve_company_receive_account("ktb_04211")["key"] == "ktb_42113"


def test_tiger_ar_source_key():
    rid = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    key = ar_pos_bill_id(rid)
    assert key.startswith("ar:")
    assert is_ar_pos_bill_id(key)
    assert receipt_id_from_pos_bill_id(key) == rid
    assert not is_ar_pos_bill_id("pos-bill-1")


def test_tiger_cash_skips_non_ar_pos_bill():
    from src.receive_notes.service import complete_tiger_receipt_for_pos_bill

    assert complete_tiger_receipt_for_pos_bill(pos_bill_id="sale-123") is None
    assert complete_tiger_receipt_for_pos_bill(pos_bill_id="") is None


def test_duplicate_note_key_error_detection():
    from src.receive_notes.db import is_duplicate_note_key_error

    assert is_duplicate_note_key_error(
        Exception('duplicate key value violates unique constraint "note_pkey"')
    )
    assert is_duplicate_note_key_error(Exception("code=23505"))
    err = Exception("boom")
    err.code = "23505"  # type: ignore[attr-defined]
    assert is_duplicate_note_key_error(err)
    assert not is_duplicate_note_key_error(Exception("connection reset"))


def test_ensure_open_note_reactivates_canceled(monkeypatch):
    from src.receive_notes import db as rn_db

    calls: dict[str, object] = {}

    def fake_get(_client, acctno, noteno):
        calls["get"] = (acctno, noteno)
        return {"acctno": acctno, "noteno": noteno, "status": "canceled"}

    def fake_patch(_client, acctno, noteno, patch):
        calls["patch"] = (acctno, noteno, patch)
        return {"acctno": acctno, "noteno": noteno, **patch}

    def fail_insert(*_a, **_k):
        raise AssertionError("insert should not run when overlay exists")

    monkeypatch.setattr(rn_db, "get_note", fake_get)
    monkeypatch.setattr(rn_db, "patch_note", fake_patch)
    monkeypatch.setattr(rn_db, "insert_note", fail_insert)

    out = rn_db.ensure_open_note(
        object(),
        {
            "acctno": "TEST",
            "noteno": "BNN6911-007",
            "jourmode": "2",
            "status": "open",
            "due_date": "2026-11-22",
            "discount_mode": "amount",
            "discount_input": 0,
            "discount_amount": 0,
        },
    )
    assert out["status"] == "open"
    assert calls["get"] == ("TEST", "BNN6911-007")
    assert calls["patch"][0] == "TEST"
    assert calls["patch"][2]["status"] == "open"


def test_ensure_open_note_blocks_received(monkeypatch):
    from src.receive_notes import db as rn_db

    monkeypatch.setattr(
        rn_db,
        "get_note",
        lambda *_a, **_k: {"acctno": "TEST", "noteno": "BNN6911-001", "status": "received"},
    )
    try:
        rn_db.ensure_open_note(
            object(),
            {"acctno": "TEST", "noteno": "BNN6911-001", "jourmode": "2", "status": "open"},
        )
        assert False, "expected NoteOverlayConflict"
    except rn_db.NoteOverlayConflict as exc:
        assert exc.code == "already_received"


def test_customer_credit_term_suggests_due_date():
    from datetime import date

    assert credit_term_days(30) == 30
    assert credit_term_days("14") == 14
    assert credit_term_days(0) is None
    assert credit_term_days(None) is None
    assert credit_term_days("") is None
    assert suggested_due_date(30, as_of=date(2026, 12, 26)) == "2027-01-25"
    assert suggested_due_date(None, as_of=date(2026, 12, 26)) is None
    assert suggested_due_date(0, as_of=date(2026, 12, 26)) is None


def test_get_debtor_exposes_credit_term(monkeypatch):
    from src.receive_notes import parts9 as rn_parts9

    class _Result:
        def mappings(self):
            return self

        def first(self):
            return {
                "acctno": "7PCH",
                "acctname": "พีซีเอช",
                "addr1": "ระยอง",
                "addr2": "",
                "tax_id": "123",
                "term_days": 30,
            }

    class _Conn:
        def execute(self, *_a, **_k):
            return _Result()

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    class _Eng:
        def connect(self):
            return _Conn()

    monkeypatch.setattr(rn_parts9, "get_site_engine", lambda *_a, **_k: _Eng())
    monkeypatch.setattr(rn_parts9, "suggested_due_date", lambda term, as_of=None: "2027-01-25" if term == 30 else None)
    row = rn_parts9.get_debtor("HQ", "7PCH")
    assert row["term"] == 30
    assert row["suggested_due_date"] == "2027-01-25"
    assert row["address"] == "ระยอง"


def test_ui_create_requires_due_date_and_prints_it():
    from src.receive_notes import ui as rn_ui

    html = rn_ui.page(user_name="Test", site="HQ", write_enabled=True)
    assert 'id="dueDate"' in html
    assert "วันครบกำหนดชำระ (optional)" not in html
    assert "ว่างไว้ = ใช้วันนี้" not in html
    assert "เลือกวันครบกำหนดชำระก่อนบันทึก" in html
    assert "applyCreateDueDefault" in html
    assert "/debtor?acctno=" in html
    create_fn = html[html.index("async function createNote") : html.index("$('btnCreateNote').onclick")]
    assert "todayISO()" not in create_fn
    assert "เลือกวันครบกำหนดชำระก่อนบันทึก" in create_fn
    print_fn = html[html.index("function fillPrintSheet") : html.index("function printDetail")]
    assert "วันครบกำหนดชำระ" in print_fn
    assert "if (!voucno)" in print_fn


def test_ui_exports_and_tabs():
    from src.receive_notes import ui as rn_ui

    assert rn_ui.APP == "receive-notes"
    assert rn_ui.SESSION_COOKIE == "kcw_receive_notes"
    html = rn_ui.page(user_name="Test", site="HQ", write_enabled=False)
    assert "รับชำระลูกหนี้" in html
    assert "รอรับชำระ" in html
    assert "ใบเสร็จรับเงิน" in html
    assert "ใบสำคัญรับเงิน" not in html
    assert "บัญชีสำหรับรับชำระ" in html
    assert "ค้นหาตามลูกหนี้" in html
    assert "กรอกเอง" not in html
    assert "ช่วยอ่านเอกสาร" not in html
    assert "เตือนโอน KBIZ" not in html
    assert "จำนวนเงินที่รับ" in html
    assert "บัญชีที่รับเงิน" in html
    assert "รับชำระ" in html
    assert "บันทึกและรับชำระ" in html
    assert "btnCreateAndPay" in html
    assert "createNote({ openPayAfter: true })" in html
    assert "createInFlight" in html
    assert 'id="billSelectAll"' in html
    assert "เลือกทั้งหมด" in html
    assert "setAllBillsSelected" in html
    assert "syncBillSelectAll" in html
    assert "detEditMetaBtn" in html
    assert 'id="detEditNoteBtn"' in html
    assert 'id="detCancelNoteBtn"' in html
    assert "foot-left" in html
    assert "openEditNote(keyOf(detailRow)" in html
    # Pending board: detail + settle only (edit/cancel live in detail dialog)
    assert "Pending board: only detail + settle" in html
    assert 'data-open="${esc(keyOf(r))}">ดูรายละเอียด</button>' in html
    assert "data-pay-acct=" in html
    assert 'data-edit="${esc(keyOf(r))}">แก้ไข</button>\n        <button type="button" class="btn sm outline" data-open="${esc(keyOf(r))}">ดูรายละเอียด</button>' not in html
    assert "dlgEditReceipt" in html
    # Receipt board owns proof tracking (no separate awaiting-proof tab)
    assert 'id="tabAwaitProof"' not in html
    assert 'id="panelAwaitProof"' not in html
    assert 'id="voucherProofKpis"' in html
    assert 'data-proof="all"' in html
    assert 'data-proof="awaiting"' in html
    assert 'data-proof="done"' in html
    assert "vouchered?proof=all" in html
    assert "voucherProofBucket" in html
    assert "แนบหลักฐาน" in html
    assert "สร้าง → รอรับชำระ → ใบเสร็จรับเงิน" in html
    # Mobile proof upload: opaque overlay input (not display:none + JS click)
    assert 'id="dropProofWrap"' in html
    assert 'class="drop-file-input"' in html
    assert 'id="detProofFiles" class="hidden"' not in html
    assert "แตะหรือคลิกเพื่อเลือกไฟล์" in html
    # Optional proof attach on settle dialog (transfer/cheque only; not cash/RVI)
    assert 'id="payProofWrap"' in html
    assert 'id="payProofFiles"' in html
    assert 'id="payProofCamera"' in html
    assert 'capture="environment"' in html
    assert "updatePayProofVisibility" in html
    assert "uploadPayProofFiles" in html
    assert "attachedProof" in html
    assert "RVI_ACCTNOS" in html
    assert "7LAZ1" in html
    # Negative BN/BNN → refund labels (same dialog / tabs, no new tab)
    assert "บันทึกและคืนเงินลูกค้า" in html
    assert "syncCreatePayButton" in html
    assert "รอคืนเงิน" in html
    assert "ยอดค้างคืน" in html
    assert "คืนเงินลูกค้า" in html
    assert "ใบสำคัญจ่าย" in html
    # Cash refund shows Tiger voucher QR (KCN pattern) in the same pay dialog
    assert "renderTigerAwaiting" in html
    assert "tiger-voucher-box" in html
    assert "สแกน QR ที่ตู้ Tiger เพื่อจ่ายเงินสด" in html
    assert "รอเครื่องยืนยันจ่ายคืนเงินสด" in html
    assert "Tiger voucher QR" in html
    # Tiger cash poll on existing pay dialog (no new page)
    assert "pollTigerVoucher" in html
    assert "/vouchers/tiger-status" in html
    assert "รอ Tiger ยืนยันรับเงินสด" in html
    # AR brand accent (Deep Teal)
    assert "#247B74" in html
    assert "formatDiscountLabel" in html
    # pending board no longer filters/columns by settle method
    assert "pfMethod" not in html
    # canceled notes must not stay on รอรับชำระ (history via ค้นหาตามลูกหนี้)
    assert "keep canceled visible in \"all\"" not in html
    assert "if (isCanceledRow(r)) return false;" in html


def test_pending_board_sorts_filtered_rows_before_paging():
    """รอรับชำระ: due date (default) then billing-note number, or note number alone.

    The full filtered list is ordered before the pager slices it, so page 2
    continues page 1.
    """
    import json
    import shutil
    import subprocess

    from src.receive_notes.ui import page

    node = shutil.which("node")
    assert node, "node is required to check the pending-list sort"
    html = page(user_name="ทดสอบ", site="HQ")
    assert 'id="pfSort"' not in html
    assert 'data-psort="noteno"' in html
    assert 'data-psort="due"' in html
    filtered = html[html.index("function filteredPending") : html.index("function renderKpis")]
    assert "rows.sort(comparePending)" in filtered
    rendered = html[html.index("function renderPending()") : html.index("function renderPending()") + 700]
    assert "const all = filteredPending();" in rendered
    assert "slicePage(all, pendingPage, PAGE_SIZE)" in rendered

    script = "\n".join(
        [
            "let pendingSort = {key: 'due', dir: 'asc'};",
            html[html.index("function noteSortKey") : html.index("function renderPendingSortIcons")],
            html[html.index("function remDue") : html.index("function netAmt")],
            html[html.index("function displayNoteno") : html.index("function notenoReuseMeta")],
        ]
    )
    rows = [
        {"acctno": "Z", "noteno": "BN6912-005", "reminder": {"due_date": "2026-12-01"}},
        {"acctno": "A", "noteno": "BN6912-002", "reminder": {"due_date": "2026-12-01"}},
        {"acctno": "M", "noteno": "BN6912-004", "reminder": {"due_date": "2026-12-15"}},
        {
            "acctno": "B",
            "noteno": "BN6912-004_1",
            "noteno_display": "BN6912-004",
            "reminder": {"due_date": "2026-12-15"},
        },
        {"acctno": "C", "noteno": "BN6911-020", "reminder": {"due_date": "2026-12-20"}},
        {"acctno": "D", "noteno": "BN6912-001", "reminder": {"due_date": "2026-11-30"}},
        {"acctno": "E", "noteno": "BN6912-003", "reminder": {}},
    ]
    program = (
        f"{script}\n"
        f"const rows = {json.dumps(rows)};\n"
        "function sorted() { return rows.slice().sort(comparePending); }\n"
        "function labels(list) { return list.map(r => r.noteno); }\n"
        "const byDue = labels(sorted());\n"
        "pendingSort = {key: 'due', dir: 'desc'};\n"
        "const byDueDesc = labels(sorted());\n"
        "pendingSort = {key: 'noteno', dir: 'asc'};\n"
        "const full = sorted();\n"
        "const byNote = labels(full);\n"
        "pendingSort = {key: 'noteno', dir: 'desc'};\n"
        "const byNoteDesc = labels(sorted());\n"
        "const pageSize = 3;\n"
        "const page1 = labels(full.slice(0, pageSize));\n"
        "const page2 = labels(full.slice(pageSize, pageSize * 2));\n"
        "process.stdout.write(JSON.stringify({ byDue, byDueDesc, byNote, byNoteDesc, page1, page2 }));\n"
    )
    out = subprocess.check_output([node, "-e", program], text=True)
    body = json.loads(out)
    # Same due date follows the billing-note number, not the customer code.
    assert body["byDue"] == [
        "BN6912-003",
        "BN6912-001",
        "BN6912-002",
        "BN6912-005",
        "BN6912-004",
        "BN6912-004_1",
        "BN6911-020",
    ]
    assert body["byNote"] == [
        "BN6911-020",
        "BN6912-001",
        "BN6912-002",
        "BN6912-003",
        "BN6912-004",
        "BN6912-004_1",
        "BN6912-005",
    ]
    assert body["byDueDesc"] == list(reversed(body["byDue"]))
    assert body["byNoteDesc"] == list(reversed(body["byNote"]))
    assert body["page1"] == ["BN6911-020", "BN6912-001", "BN6912-002"]
    assert body["page2"] == ["BN6912-003", "BN6912-004", "BN6912-004_1"]
    assert body["page1"] + body["page2"] == body["byNote"][:6]


def test_pvn_refund_voucher_stem():
    when = datetime(2026, 11, 23, tzinfo=ZoneInfo("Asia/Bangkok"))
    from src.receive_notes.writer import voucher_stem

    assert voucher_stem("1", when, refund=True) == "PVN6911-"
    assert voucher_stem("2", when, refund=True) == "PVN6911-"
    assert voucher_stem("1", when, refund=False) == "RC6911-"
    assert voucher_stem("2", when, refund=False) == "RCN6911-"


def test_tiger_ar_refund_source_key():
    from src.receive_notes.tiger import (
        ar_refund_pos_bill_id,
        is_ar_refund_pos_bill_id,
        receipt_id_from_pos_bill_id,
    )

    rid = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    key = ar_refund_pos_bill_id(rid)
    assert key.startswith("ar-refund:")
    assert is_ar_refund_pos_bill_id(key)
    assert not is_ar_pos_bill_id(key)
    assert receipt_id_from_pos_bill_id(key) == rid


def test_ar_refund_voucher_display_builds_qr():
    """Cash refund API must expose scannable QR like KCN companion voucher."""
    from src.receive_notes.tiger import ar_refund_voucher_display

    display = ar_refund_voucher_display(
        {
            "voucher_num": "082475711990",
            "status": "pending",
            "raw_status": "pending",
            "raw_create_response": {"data": {"voucher_num": "082475711990", "used": "N"}},
        }
    )
    assert display is not None
    assert display["voucher_num"] == "082475711990"
    assert display["code"] == "082475711990"
    assert str(display.get("qr_image") or "").startswith("data:image/png;base64,")


def test_note_refund_snapshot(monkeypatch):
    from src.receive_notes import service as rn_svc

    monkeypatch.setattr(rn_svc, "confirmed_refund_total", lambda *_a, **_k: 400.0)
    snap = rn_svc.note_refund_snapshot(
        acctno="C001", noteno="BNN6911-001", note_net=-1500.0, client=object()
    )
    assert snap["is_refund"] is True
    assert snap["credit_amt"] == 1500.0
    assert snap["refunded_amt"] == 400.0
    assert snap["remaining_refund"] == 1100.0

    snap2 = rn_svc.note_refund_snapshot(
        acctno="C001", noteno="BN6911-002", note_net=500.0, client=object()
    )
    assert snap2["is_refund"] is False
    assert snap2["remaining_refund"] == 0.0


def test_pay_notes_ui_ap_accent_and_discount_label():
    from src.pay_notes import ui as pn_ui

    html = pn_ui.page(user_name="Test", site="HQ", write_enabled=False)
    # AP brand accent (Deep Blue)
    assert "#315C83" in html
    assert "formatDiscountLabel" in html


def test_infer_settle_method_prefers_bank_gl():
    assert infer_settle_method("", bankname="", acctno="") == "cash"
    assert infer_settle_method("โอน", bankname="กสิกร", acctno="2101.1") == "transfer"
    assert infer_settle_method("PA2601", bankname="", acctno="") == "cash"
    assert infer_settle_method("123456", bankname="กรุงไทย", acctno="") == "cheque"


def test_list_vouchered_notes_sets_settle_method_from_brdet(monkeypatch):
    """Tab 4 column วิธีรับชำระ reads top-level settle_method from /vouchered."""
    from datetime import date

    from src.receive_notes import parts9 as rn_parts9

    class _Result:
        def __init__(self, rows):
            self._rows = rows

        def mappings(self):
            return self

        def all(self):
            return self._rows

    class _Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def execute(self, sql, params=None):
            text_sql = str(sql)
            if "FROM dbo.RVMAS" in text_sql:
                return _Result(
                    [
                        {
                            "acctno": "C001",
                            "acctname": "ลูกค้า",
                            "noteno": "BNN6911-001",
                            "voucno": "RCN6911-001",
                            "VOUCDATE": date(2026, 11, 18),
                            "BILLAMT": 100.0,
                            "NETAMT": 100.0,
                            "PAYAMT": 100.0,
                            "CHKAMT": 100.0,
                            "DISCOUNT": 0.0,
                            "JOURMODE": "2",
                        },
                        {
                            "acctno": "7LAZ1",
                            "acctname": "Lazada",
                            "noteno": "BN6911-002",
                            "voucno": "RVI6911-001",
                            "VOUCDATE": date(2026, 11, 18),
                            "BILLAMT": 50.0,
                            "NETAMT": 50.0,
                            "PAYAMT": 50.0,
                            "CHKAMT": 50.0,
                            "DISCOUNT": 0.0,
                            "JOURMODE": "1",
                        },
                    ]
                )
            if "FROM dbo.BRDET" in text_sql:
                return _Result(
                    [
                        {
                            "voucno": "RCN6911-001",
                            "chkno": "โอน",
                            "bankname": "กสิกร",
                            "acctno": "2101.1",
                        },
                        {
                            "voucno": "RVI6911-001",
                            "chkno": "PA2601",
                            "bankname": "",
                            "acctno": "",
                        },
                    ]
                )
            raise AssertionError(f"unexpected sql: {text_sql}")

    class _Eng:
        def connect(self):
            return _Conn()

    monkeypatch.setattr(rn_parts9, "get_site_engine", lambda *_a, **_k: _Eng())

    overlays = [
        {"acctno": "C001", "noteno": "BNN6911-001", "settle_method": "transfer", "status": "received"},
        {"acctno": "7LAZ1", "noteno": "BN6911-002", "settle_method": "cash", "status": "received"},
    ]
    rows = rn_parts9.list_vouchered_notes("HQ", overlays)
    by_vo = {r["voucno"]: r for r in rows}
    assert by_vo["RCN6911-001"]["settle_method"] == "transfer"
    assert by_vo["RVI6911-001"]["settle_method"] == "cash"


def test_list_vouchered_notes_falls_back_to_overlay_when_brdet_missing(monkeypatch):
    from datetime import date

    from src.receive_notes import parts9 as rn_parts9

    class _Result:
        def __init__(self, rows):
            self._rows = rows

        def mappings(self):
            return self

        def all(self):
            return self._rows

    class _Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def execute(self, sql, params=None):
            text_sql = str(sql)
            if "FROM dbo.RVMAS" in text_sql:
                return _Result(
                    [
                        {
                            "acctno": "C001",
                            "acctname": "ลูกค้า",
                            "noteno": "BNN6911-001",
                            "voucno": "RCN6911-002",
                            "VOUCDATE": date(2026, 11, 18),
                            "BILLAMT": 100.0,
                            "NETAMT": 100.0,
                            "PAYAMT": None,
                            "CHKAMT": None,
                            "DISCOUNT": 0.0,
                            "JOURMODE": "2",
                        }
                    ]
                )
            if "FROM dbo.BRDET" in text_sql:
                return _Result([])
            raise AssertionError(f"unexpected sql: {text_sql}")

    class _Eng:
        def connect(self):
            return _Conn()

    monkeypatch.setattr(rn_parts9, "get_site_engine", lambda *_a, **_k: _Eng())
    rows = rn_parts9.list_vouchered_notes(
        "HQ",
        [{"acctno": "C001", "noteno": "BNN6911-001", "settle_method": "cheque", "status": "received"}],
    )
    assert len(rows) == 1
    assert rows[0]["settle_method"] == "cheque"


def test_optional_receive_account():
    from src.receive_notes.company_banks import resolve_optional_receive_account

    assert resolve_optional_receive_account("") is None
    assert resolve_optional_receive_account(None) is None
    assert resolve_optional_receive_account("kbank_91723")["key"] == "kbank_91723"


def test_resolve_discount_allows_negative_billamt():
    """ใบลดหนี้ nets are valid BN/BNN totals — not 'discount exceeds bill'."""
    from app.routers.receive_notes import _resolve_discount

    mode, raw, amount = _resolve_discount(-1500.0, "amount", 0.0)
    assert mode == "amount"
    assert raw == 0.0
    assert amount == 0.0

    mode, raw, amount = _resolve_discount(-500.0, "amount", -0.01)
    assert amount == -0.01

    # Positive bill still rejects discount above total.
    try:
        _resolve_discount(100.0, "amount", 100.01)
        assert False, "expected ValueError"
    except ValueError as exc:
        assert "discount exceeds" in str(exc)


def test_ui_disc_exceeds_allows_negative_bill_total():
    from src.receive_notes import ui as rn_ui

    html = rn_ui.page(user_name="Test", site="HQ", write_enabled=True)
    assert "function discExceedsBill" in html
    assert "Number(bill) >= 0 && Number(disc) - Number(bill) > 1e-9" in html
    assert "discExceedsBill(resolveDiscAmount(total), total)" in html
    assert "discExceedsBill(resolveEditDiscAmount(total), total)" in html


def test_assess_receive_edit_gate_flags_posted_and_bank_done():
    from src.receive_notes.parts9 import assess_receive_edit_gate

    open_gate = assess_receive_edit_gate(
        header={"POSTED1": "N", "POSTED2": "N", "DONE": "N"},
        payments=[{"DONE": "N"}],
    )
    assert open_gate["needs_accounting_review"] is False
    assert open_gate["reasons"] == []

    posted = assess_receive_edit_gate(
        header={"POSTED1": "Y", "POSTED2": "N", "DONE": "N"},
        payments=[{"DONE": "N"}],
    )
    assert posted["needs_accounting_review"] is True
    assert "period_closed" in posted["reasons"]

    bank = assess_receive_edit_gate(
        header={"POSTED1": "N", "POSTED2": "N", "DONE": "N"},
        payments=[{"DONE": "Y"}],
    )
    assert bank["needs_accounting_review"] is True
    assert "bank_reconciled" in bank["reasons"]


def test_receive_bank_key_from_gl_and_name():
    from src.receive_notes.company_banks import (
        receive_bank_key_from_bankname,
        receive_bank_key_from_gl,
    )

    assert receive_bank_key_from_gl("2101.7") == "ktb_44244"
    assert receive_bank_key_from_gl("") is None
    assert receive_bank_key_from_bankname("กสิกร 064-8-91723-6") == "kbank_91723"


def test_ui_has_voucher_meta_edit_controls():
    from src.receive_notes import ui as rn_ui

    html = rn_ui.page(user_name="Test", site="HQ", write_enabled=True)
    assert 'id="detEditMetaBtn"' in html
    assert "แก้ไขข้อมูลรับชำระ" in html
    assert "/api/vouchers/meta" in html
    assert "accounting_reviewed" in html
    assert "editRcptAcctAck" in html
    assert "ประวัติการแก้ไข" in html


def test_voucher_meta_edit_model_fields():
    from app.routers.receive_notes import VoucherMetaEdit

    body = VoucherMetaEdit(
        acctno="C001",
        noteno="BN6911-001",
        received_at="2026-11-20",
        remark="แก้วันที่",
        receive_bank_key="ktb_44244",
        accounting_reviewed=True,
    )
    assert body.acctno == "C001"
    assert body.accounting_reviewed is True


def test_get_receipt_by_voucno_uses_limit_not_maybe_single():
    import inspect

    from src.receive_notes import db as rn_db

    src = inspect.getsource(rn_db.get_receipt_by_voucno)
    assert ".maybe_single(" not in src
    assert ".limit(1)" in src


def test_list_receipt_edit_audits_soft_fails(monkeypatch):
    from src.receive_notes import db as rn_db

    class Boom:
        def schema(self, *_a, **_k):
            raise RuntimeError("PGRST205 schema cache")

    assert rn_db.list_receipt_edit_audits(Boom(), voucno="RV6911-001") == []


def test_normalize_receive_channels_and_label():
    from src.receive_notes.service import (
        ReceiveServiceError,
        normalize_receive_channels,
        settle_method_label,
    )

    rows = normalize_receive_channels(
        [
            {"settle_method": "cash", "amount": 3000},
            {
                "settle_method": "transfer",
                "amount": 7000,
                "receive_bank_key": "kbank_91723",
            },
        ],
        default_chkdate="2026-11-30",
    )
    assert len(rows) == 2
    assert rows[0]["settle_method"] == "cash"
    assert rows[0]["amount"] == 3000.0
    assert rows[1]["chkno"] == "โอน"
    assert settle_method_label(rows) == "multi"
    assert settle_method_label([rows[0]]) == "cash"

    try:
        normalize_receive_channels(
            [{"settle_method": "cheque", "amount": 100, "receive_bank_key": "ktb_44244"}]
        )
        assert False, "expected cheque chkno required"
    except ReceiveServiceError as exc:
        assert exc.code == "validation"


def test_proof_required_multi_needs_proof():
    from src.receive_notes.writer import proof_required

    assert proof_required(voucno="RC6911-001", settle_method="multi") is True
    assert proof_required(voucno="RVI6911-001", settle_method="multi") is False
    assert proof_required(voucno="RC6911-001", settle_method="cash") is False


def test_brdet_settle_map_marks_multi(monkeypatch):
    from datetime import date

    from src.receive_notes import parts9 as rn_parts9

    class _Result:
        def __init__(self, rows):
            self._rows = rows

        def mappings(self):
            return self

        def all(self):
            return self._rows

    class _Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def execute(self, sql, params=None):
            text_sql = str(sql)
            if "FROM dbo.RVMAS" in text_sql:
                return _Result(
                    [
                        {
                            "acctno": "C001",
                            "acctname": "ลูกค้า",
                            "noteno": "BNN6911-001",
                            "voucno": "RCN6911-010",
                            "VOUCDATE": date(2026, 11, 30),
                            "BILLAMT": 10000.0,
                            "NETAMT": 10000.0,
                            "PAYAMT": 10000.0,
                            "CHKAMT": 10000.0,
                            "DISCOUNT": 0.0,
                            "JOURMODE": "2",
                        }
                    ]
                )
            if "FROM dbo.BRDET" in text_sql:
                return _Result(
                    [
                        {
                            "voucno": "RCN6911-010",
                            "chkno": "PA2601",
                            "bankname": "",
                            "acctno": "",
                        },
                        {
                            "voucno": "RCN6911-010",
                            "chkno": "โอน",
                            "bankname": "กสิกร",
                            "acctno": "2101.1",
                        },
                    ]
                )
            raise AssertionError(f"unexpected sql: {text_sql}")

    class _Eng:
        def connect(self):
            return _Conn()

    monkeypatch.setattr(rn_parts9, "get_site_engine", lambda *_a, **_k: _Eng())
    rows = rn_parts9.list_vouchered_notes(
        "HQ",
        [{"acctno": "C001", "noteno": "BNN6911-001", "settle_method": "cash", "status": "received"}],
    )
    assert rows[0]["settle_method"] == "multi"


def test_ui_has_multi_channel_settle_controls():
    from src.receive_notes import ui as rn_ui

    html = rn_ui.page(user_name="Test", site="HQ", write_enabled=True)
    assert 'id="settleMulti"' in html
    assert "หลายช่องทาง" in html
    assert 'id="payMultiWrap"' in html
    assert "collectMultiChannelsPayload" in html
    assert "updateMultiLiveTotals" in html
    assert "settle_method: 'multi'" in html
    # Receipt detail must show aggregated settle (multi), not only BRDET line 0 (often cash).
    assert "det.settle_method" in html
    assert "uniq.length > 1 ? 'multi'" in html
    assert "pay0 && pay0.settle_method" not in html


def test_overlay_settle_method_keeps_multi():
    from src.receive_notes.parts9 import _overlay_settle_method

    assert _overlay_settle_method({"settle_method": "multi"}) == "multi"
    assert _overlay_settle_method({"settle_method": "cash"}) == "cash"
    assert _overlay_settle_method({"settle_method": "weird"}) == ""


def test_voucher_create_accepts_channels():
    from app.routers.receive_notes import VoucherChannel, VoucherCreate

    body = VoucherCreate(
        acctno="C001",
        noteno="BN6911-001",
        settle_method="multi",
        chkamt=10000,
        channels=[
            VoucherChannel(settle_method="cash", amount=3000),
            VoucherChannel(
                settle_method="transfer",
                amount=7000,
                receive_bank_key="kbank_91723",
            ),
        ],
    )
    assert body.settle_method == "multi"
    assert len(body.channels) == 2
    assert body.channels[0].amount == 3000


def test_note_tiger_cash_blockers():
    from src.receive_notes.service import note_tiger_cash_blockers

    class FakeClient:
        pass

    class Fake:
        @staticmethod
        def list_receipts_for_note(_client, _acct, _note):
            return [
                {
                    "id": "r1",
                    "voucno": None,
                    "workflow_status": "awaiting_tiger",
                    "cash_amt": 3000,
                    "money_confirmed": False,
                }
            ]

    import src.receive_notes.service as svc

    original = svc.list_receipts_for_note
    svc.list_receipts_for_note = Fake.list_receipts_for_note
    try:
        block = note_tiger_cash_blockers(FakeClient(), "C001", "BN6911-001")
        assert block is not None
        assert block["code"] == "tiger_in_flight"
    finally:
        svc.list_receipts_for_note = original


def test_resolve_voucher_receive_bank_skips_cash_first_multi():
    from src.receive_notes.service import (
        resolve_voucher_receive_bank_key,
        voucher_has_editable_receive_bank,
    )

    channels = [
        {"settle_method": "cash", "amount": 3000, "receive_bank_key": None},
        {
            "settle_method": "transfer",
            "amount": 7000,
            "receive_bank_key": "kbank_91723",
            "bankname": "กสิกร 064-8-91723-6",
            "bank_gl": "2101.1",
        },
    ]
    payments = [
        {
            "settle_method": "cash",
            "CHKNO": "PA2601",
            "BANKNAME": "",
            "ACCTNO": "",
        },
        {
            "settle_method": "transfer",
            "CHKNO": "โอน",
            "BANKNAME": "กสิกร 064-8-91723-6",
            "ACCTNO": "2101.1",
        },
    ]
    assert resolve_voucher_receive_bank_key(channels=channels, payments=payments) == (
        "kbank_91723"
    )
    assert resolve_voucher_receive_bank_key(channels=[], payments=payments) == (
        "kbank_91723"
    )
    assert voucher_has_editable_receive_bank(
        channels=channels, payments=payments, settle_method="multi"
    )
    assert voucher_has_editable_receive_bank(
        channels=[{"settle_method": "cash", "amount": 100}],
        payments=[{"settle_method": "cash", "CHKNO": "PA1", "BANKNAME": "", "ACCTNO": ""}],
        settle_method="cash",
    ) is False
    assert voucher_has_editable_receive_bank(
        channels=[],
        payments=[
            {
                "settle_method": "transfer",
                "CHKNO": "โอน",
                "BANKNAME": "กสิกร",
                "ACCTNO": "2101.1",
            }
        ],
        settle_method="transfer",
    )


def test_edit_vouchered_receive_meta_allows_multi_bank_change(monkeypatch):
    """Cash+transfer must edit the transfer bank; cash/Tiger untouched."""
    import src.receive_notes.service as svc

    channels = [
        {
            "id": "ch-cash",
            "settle_method": "cash",
            "amount": 3000,
            "chkdate": "2026-11-20",
            "receive_bank_key": None,
        },
        {
            "id": "ch-xfer",
            "settle_method": "transfer",
            "amount": 7000,
            "chkdate": "2026-11-20",
            "receive_bank_key": "kbank_91723",
            "bankname": "กสิกร 064-8-91723-6",
            "bank_gl": "2101.1",
        },
    ]
    payments = [
        {
            "ID": 1,
            "CHKNO": "PA2601",
            "CHKDATE": "2026-11-20",
            "BANKNAME": "",
            "ACCTNO": "",
            "DONE": "N",
            "settle_method": "cash",
        },
        {
            "ID": 2,
            "CHKNO": "โอน",
            "CHKDATE": "2026-11-20",
            "BANKNAME": "กสิกร 064-8-91723-6",
            "ACCTNO": "2101.1",
            "DONE": "N",
            "settle_method": "transfer",
        },
    ]
    overlay = {
        "id": "rcpt-1",
        "voucno": "RCN6911-018",
        "received_at": "2026-11-20",
        "remark": "",
        "receipt_channel": channels,
    }
    channel_patches: list[tuple[str, dict]] = []
    kss_calls: list[dict] = []

    class _Settings:
        receive_notes_write_enabled = True
        site = "HQ"

    monkeypatch.setattr(svc, "get_receive_notes_settings", lambda: _Settings())
    monkeypatch.setattr(svc, "get_receive_notes_supabase_client", lambda: object())
    monkeypatch.setattr(
        svc,
        "get_note_header",
        lambda *_a, **_k: {
            "voucno": "RCN6911-018",
            "VOUCDATE": "2026-11-20",
            "POSTED1": "N",
            "POSTED2": "N",
            "DONE": "N",
        },
    )
    monkeypatch.setattr(svc, "list_brdet", lambda *_a, **_k: payments)
    monkeypatch.setattr(svc, "get_receipt_by_voucno", lambda *_a, **_k: overlay)
    monkeypatch.setattr(svc, "get_note", lambda *_a, **_k: {"remark": ""})
    monkeypatch.setattr(svc, "get_receipt", lambda *_a, **_k: overlay)
    monkeypatch.setattr(svc, "patch_receipt", lambda *_a, **_k: overlay)
    monkeypatch.setattr(
        svc,
        "patch_receipt_channel",
        lambda _c, cid, patch: channel_patches.append((cid, dict(patch))),
    )
    monkeypatch.setattr(svc, "patch_note", lambda *_a, **_k: None)
    monkeypatch.setattr(
        svc,
        "insert_receipt_edit_audit",
        lambda *_a, **_k: {"id": "audit-1"},
    )
    monkeypatch.setattr(svc, "list_receipt_edit_audits", lambda *_a, **_k: [])

    def _fake_kss(**kwargs):
        kss_calls.append(dict(kwargs))
        return {"voucno": "RCN6911-018", "bank_updated": True}

    monkeypatch.setattr(svc, "update_voucher_receive_meta", _fake_kss)

    result = svc.edit_vouchered_receive_meta(
        acctno="C001",
        noteno="BNN6911-001",
        receive_bank_key="ktb_44244",
        operator="tester",
    )
    assert result["unchanged"] is False
    assert result["persisted"] is True
    assert result["audit_warning"] is None
    assert result["settle_method"] == "multi"
    assert result["new_values"]["receive_bank_key"] == "ktb_44244"
    assert result["old_values"]["receive_bank_key"] == "kbank_91723"
    assert len(kss_calls) == 1
    assert kss_calls[0]["update_bank"] is True
    assert kss_calls[0]["bank_gl"] == "2101.7"
    # Only non-cash channel gets bank fields; cash channel untouched.
    assert channel_patches == [
        (
            "ch-xfer",
            {
                "receive_bank_key": "ktb_44244",
                "bankname": resolve_company_receive_account("ktb_44244")["bank_name"],
                "bank_gl": "2101.7",
            },
        )
    ]


def test_edit_vouchered_receive_meta_soft_fails_audit_after_kss(monkeypatch):
    """PARTS9/overlay already saved — audit insert must not look like total failure."""
    import src.receive_notes.service as svc

    overlay = {
        "id": "rcpt-audit",
        "voucno": "RCN6911-007",
        "received_at": "2026-11-24",
        "remark": "TEST",
        "receipt_channel": [
            {
                "id": "ch-1",
                "settle_method": "cash",
                "chkdate": "2026-11-24",
                "amount": 20,
            }
        ],
    }
    kss_calls: list[dict] = []

    class _Settings:
        receive_notes_write_enabled = True
        site = "HQ"

    monkeypatch.setattr(svc, "get_receive_notes_settings", lambda: _Settings())
    monkeypatch.setattr(svc, "get_receive_notes_supabase_client", lambda: object())
    monkeypatch.setattr(
        svc,
        "get_note_header",
        lambda *_a, **_k: {
            "voucno": "RCN6911-007",
            "VOUCDATE": "2026-11-24",
            "POSTED1": "N",
            "POSTED2": "N",
            "DONE": "N",
        },
    )
    monkeypatch.setattr(
        svc,
        "list_brdet",
        lambda *_a, **_k: [
            {
                "ID": 1,
                "CHKNO": "PA2611240025",
                "CHKDATE": "2026-11-24",
                "BANKNAME": "",
                "ACCTNO": "",
                "DONE": "N",
                "settle_method": "cash",
            }
        ],
    )
    monkeypatch.setattr(svc, "get_receipt_by_voucno", lambda *_a, **_k: overlay)
    monkeypatch.setattr(svc, "get_note", lambda *_a, **_k: {"remark": "TEST"})
    monkeypatch.setattr(
        svc,
        "patch_receipt",
        lambda *_a, **_k: {**overlay, "received_at": "2026-11-23"},
    )
    monkeypatch.setattr(svc, "patch_receipt_channel", lambda *_a, **_k: None)
    monkeypatch.setattr(
        svc,
        "get_receipt",
        lambda *_a, **_k: {**overlay, "received_at": "2026-11-23"},
    )
    monkeypatch.setattr(svc, "patch_note", lambda *_a, **_k: None)

    def _boom(*_a, **_k):
        raise RuntimeError("PGRST205 schema cache")

    monkeypatch.setattr(svc, "insert_receipt_edit_audit", _boom)
    monkeypatch.setattr(svc, "list_receipt_edit_audits", lambda *_a, **_k: [])

    def _fake_kss(**kwargs):
        kss_calls.append(dict(kwargs))
        return {"voucno": "RCN6911-007", "updated": 1}

    monkeypatch.setattr(svc, "update_voucher_receive_meta", _fake_kss)

    result = svc.edit_vouchered_receive_meta(
        acctno="TEST",
        noteno="BNN6911-016",
        received_at="2026-11-23",
        operator="tester",
    )
    assert result["persisted"] is True
    assert result["unchanged"] is False
    assert result["audit"] is None
    assert result["audit_warning"]
    assert result["new_values"]["received_at"] == "2026-11-23"
    assert result["old_values"]["received_at"] == "2026-11-24"
    assert len(kss_calls) == 1
    assert kss_calls[0]["chkdate"] == "2026-11-23"


def test_edit_vouchered_receive_meta_rejects_pure_cash(monkeypatch):
    import src.receive_notes.service as svc

    class _Settings:
        receive_notes_write_enabled = True
        site = "HQ"

    monkeypatch.setattr(svc, "get_receive_notes_settings", lambda: _Settings())
    monkeypatch.setattr(svc, "get_receive_notes_supabase_client", lambda: object())
    monkeypatch.setattr(
        svc,
        "get_note_header",
        lambda *_a, **_k: {
            "voucno": "RC6911-001",
            "VOUCDATE": "2026-11-20",
            "POSTED1": "N",
            "POSTED2": "N",
            "DONE": "N",
        },
    )
    monkeypatch.setattr(
        svc,
        "list_brdet",
        lambda *_a, **_k: [
            {
                "CHKNO": "PA2601",
                "BANKNAME": "",
                "ACCTNO": "",
                "DONE": "N",
                "settle_method": "cash",
            }
        ],
    )
    monkeypatch.setattr(
        svc,
        "get_receipt_by_voucno",
        lambda *_a, **_k: {
            "id": "r1",
            "receipt_channel": [
                {"id": "c1", "settle_method": "cash", "amount": 100, "chkdate": "2026-11-20"}
            ],
        },
    )
    monkeypatch.setattr(svc, "get_note", lambda *_a, **_k: {"remark": ""})

    try:
        svc.edit_vouchered_receive_meta(
            acctno="C001",
            noteno="BN6911-001",
            receive_bank_key="ktb_44244",
        )
        assert False, "expected not_editable"
    except svc.ReceiveServiceError as exc:
        assert exc.code == "not_editable"


def test_ui_edit_receipt_bank_allows_multi():
    from src.receive_notes import ui as rn_ui

    html = rn_ui.page(user_name="Test", site="HQ", write_enabled=True)
    assert "hasBankLeg" in html
    assert "settle === 'multi'" in html
    assert "m === 'transfer' || m === 'cheque'" in html
    # Prefer transfer/cheque BRDET line for bank display, not cash-first [0].
    assert "bankPay" in html
    # Soft-fail audit / legacy 503 must surface the date already persisted.
    assert "audit_unavailable" in html
    assert "audit_warning" in html
    assert "ไม่ต้องกดบันทึกซ้ำ" in html


def test_billing_note_and_receipt_print_footer_has_three_sign_boxes():
    """BN and receipt print footer match the full tax invoice: issuer, approver, receiver.

    Signature images stay off. Only the issuer name and note date are filled.
    Receipts use the same footer; issuer name falls back to the current user.
    """
    import json
    import shutil
    import subprocess

    from src.receive_notes.ui import page

    node = shutil.which("node")
    assert node, "node is required to check the billing-note footer"
    html = page(user_name="ผู้ใช้ปัจจุบัน", site="HQ")
    assert ".pv-sign3" in html
    assert "grid-template-columns:1fr 1fr 1fr" in html
    signs = html[html.index("function billingNoteSigns") : html.index("function fillPrintSheet")]
    assert "USER_NAME" not in signs
    assert "<img" not in signs
    call = html[html.index("const issuerStored") : html.index("$('printSheet').innerHTML")]
    assert "header.NOTEDATE" in call
    assert "header.VOUCDATE" in call
    assert "todayISO" not in call
    assert "billingNoteSigns(voucno ? (issuerStored || USER_NAME || '') : issuerStored, issuerDate)" in call
    assert "ผู้รับเงิน" not in call
    assert "ผู้จัดทำ" not in call

    script = "\n".join(
        [
            html[html.index("function esc") : html.index("function fmtMoney")],
            signs,
            "const filled = billingNoteSigns('มัญชุนันท์ คำลา (อ้อน)', '01/12/2026');",
            "const blank = billingNoteSigns('', '');",
            "const escaped = billingNoteSigns('A & B <C>', '01/12/2026');",
            "console.log(JSON.stringify({filled, blank, escaped}));",
        ]
    )
    proc = subprocess.run([node, "-e", script], check=True, capture_output=True, text=True)
    out = json.loads(proc.stdout)
    filled = out["filled"]
    assert filled.index("ผู้ออกเอกสาร (ผู้ขาย)") < filled.index("ผู้อนุมัติเอกสาร (ผู้ขาย)")
    assert filled.index("ผู้อนุมัติเอกสาร (ผู้ขาย)") < filled.index("ผู้รับเอกสาร (ลูกค้า)")
    assert filled.count("ลายมือชื่อ") == 3
    assert filled.count(">ชื่อ<") == 3
    assert filled.count(">วันที่<") == 3
    assert "<img" not in filled
    issuer, approver, receiver = filled.split("<h3>")[1:]
    assert "มัญชุนันท์ คำลา (อ้อน)" in issuer
    assert "01/12/2026" in issuer
    assert issuer.count('<span class="line"></span>') == 1
    assert approver.count('<span class="line"></span>') == 3
    assert "มัญชุนันท์" not in approver
    assert receiver.count('<span class="line"></span>') == 3
    assert "มัญชุนันท์" not in receiver
    assert "01/12/2026" not in receiver
    blank = out["blank"]
    assert blank.count('<span class="line"></span>') == 9
    assert "ผู้ใช้ปัจจุบัน" not in blank
    assert "A &amp; B &lt;C&gt;" in out["escaped"]


def test_sort_bills_for_display_oldest_first_then_billno():
    bills = [
        {"BILLNO": "IV10", "BILLDATE": "2026-02-01"},
        {"BILLNO": "IV9", "BILLDATE": "2026-02-01"},
        {"BILLNO": "IV99", "BILLDATE": "2026-01-15"},
        {"BILLNO": "IV2", "BILLDATE": "2026-03-01"},
    ]
    assert [b["BILLNO"] for b in sort_bills_for_display(bills)] == ["IV99", "IV9", "IV10", "IV2"]


def test_list_vouchered_notes_uses_brdet_chkdate_as_received_at(monkeypatch):
    """Received date comes from BRDET.CHKDATE; VOUCDATE stays the issue date."""
    from datetime import date

    from src.receive_notes import parts9 as rn_parts9

    class _Result:
        def __init__(self, rows):
            self._rows = rows

        def mappings(self):
            return self

        def all(self):
            return self._rows

    class _Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def execute(self, sql, params=None):
            text_sql = str(sql)
            if "FROM dbo.RVMAS" in text_sql:
                return _Result(
                    [
                        {
                            "acctno": "7LAZ1",
                            "acctname": "Lazada",
                            "noteno": "BN6911-002",
                            "voucno": "RVI6911-032",
                            "VOUCDATE": date(2026, 12, 4),
                            "BILLAMT": 50.0,
                            "NETAMT": 50.0,
                            "PAYAMT": 50.0,
                            "CHKAMT": 50.0,
                            "DISCOUNT": 0.0,
                            "JOURMODE": "1",
                        },
                        {
                            "acctno": "C001",
                            "acctname": "ลูกค้า",
                            "noteno": "BNN6911-001",
                            "voucno": "RCN6911-001",
                            "VOUCDATE": date(2026, 12, 4),
                            "BILLAMT": 10.0,
                            "NETAMT": 10.0,
                            "PAYAMT": 10.0,
                            "CHKAMT": 10.0,
                            "DISCOUNT": 0.0,
                            "JOURMODE": "2",
                        },
                    ]
                )
            if "FROM dbo.BRDET" in text_sql:
                return _Result(
                    [
                        {"voucno": "RVI6911-032", "chkno": "PA2601", "bankname": "",
                         "acctno": "", "chkdate": date(2026, 11, 25)},
                    ]
                )
            raise AssertionError(f"unexpected sql: {text_sql}")

    class _Eng:
        def connect(self):
            return _Conn()

    monkeypatch.setattr(rn_parts9, "get_site_engine", lambda *_a, **_k: _Eng())
    rows = rn_parts9.list_vouchered_notes(
        "HQ",
        [
            {"acctno": "7LAZ1", "noteno": "BN6911-002", "status": "received"},
            {"acctno": "C001", "noteno": "BNN6911-001", "status": "received"},
        ],
    )
    by_vo = {r["voucno"]: r for r in rows}
    assert by_vo["RVI6911-032"]["received_at"] == "2026-11-25"
    assert by_vo["RVI6911-032"]["issue_date"] == "2026-12-04"
    assert by_vo["RVI6911-032"]["VOUCDATE"] == "2026-12-04"
    # No BRDET date -> fall back to issue date
    assert by_vo["RCN6911-001"]["received_at"] == "2026-12-04"


def test_ui_voucher_table_has_received_and_issue_date_columns():
    from src.receive_notes import ui as rn_ui

    html = rn_ui.page(user_name="Test", site="HQ", write_enabled=True)
    assert 'data-vsort="date"' in html and "วันที่รับชำระ" in html
    assert 'data-vsort="issue"' in html and "วันที่ออกใบเสร็จ" in html
    assert "r.received_at || r.VOUCDATE" in html


def test_bill_open_amount_prefers_dueamt():
    from src.receive_notes.parts9 import bill_open_amount, _format_bill_rows

    assert bill_open_amount({"AFTERTAX": 21320.0, "DUEAMT": 6320.0}) == 6320.0
    assert bill_open_amount({"AFTERTAX": None, "DUEAMT": 3743.0}) == 3743.0
    assert bill_open_amount({"AFTERTAX": 100.0, "DUEAMT": None}) == 100.0
    assert bill_open_amount({"AFTERTAX": -500.0}) == -500.0
    assert bill_open_amount({}) == 0.0

    rows = _format_bill_rows(
        [
            {
                "BILLNO": "5K63-03640",
                "BILLDATE": None,
                "DUEDATE": None,
                "AFTERTAX": 21320.0,
                "DUEAMT": 6320.0,
            },
            {
                "BILLNO": "&6902-039",
                "BILLDATE": None,
                "DUEDATE": None,
                "AFTERTAX": None,
                "DUEAMT": 3743.0,
            },
        ]
    )
    assert rows[0]["OPENAMT"] == 6320.0
    assert rows[1]["AFTERTAX"] == 0.0
    assert rows[1]["OPENAMT"] == 3743.0


def test_debtor_summary_sums_open_amount(monkeypatch):
    from src.receive_notes import parts9 as rn_parts9

    monkeypatch.setattr(
        rn_parts9,
        "list_pickable_bills",
        lambda *_a, **_k: [
            {"BILLNO": "A", "AFTERTAX": 21320.0, "DUEAMT": 6320.0, "OPENAMT": 6320.0},
            {"BILLNO": "B", "AFTERTAX": 0.0, "DUEAMT": 3743.0, "OPENAMT": 3743.0},
            {"BILLNO": "C", "AFTERTAX": 0.0, "DUEAMT": 3743.0, "OPENAMT": 3743.0},
        ],
    )
    monkeypatch.setattr(rn_parts9, "list_pending_notes_raw", lambda *_a, **_k: [])
    monkeypatch.setattr(rn_parts9, "list_vouchered", lambda *_a, **_k: [])

    summary = rn_parts9.debtor_summary("HQ", "ชน")
    assert summary["open_bill_count"] == 3
    assert summary["open_bill_amount"] == 13806.0


def test_ui_bill_pick_uses_open_amount():
    from src.receive_notes import ui as rn_ui

    html = rn_ui.page(user_name="Test", site="HQ", write_enabled=True)
    assert "function billOpenAmt(b)" in html
    assert "data-amt=\"${billOpenAmt(b)}\"" in html
    assert "fmtMoney(billOpenAmt(b))" in html


def test_list_pickable_bills_has_no_default_top_cap(monkeypatch):
    """Create-note bill pick must return every open SIMAS row, not TOP 200."""
    from src.receive_notes import parts9 as rn_parts9

    seen: dict[str, object] = {}

    class _Result:
        def mappings(self):
            return self

        def all(self):
            return []

    class _Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def execute(self, sql, params=None):
            seen["sql"] = str(sql)
            seen["params"] = dict(params or {})
            return _Result()

    class _Eng:
        def connect(self):
            return _Conn()

    monkeypatch.setattr(rn_parts9, "get_site_engine", lambda *_a, **_k: _Eng())

    rn_parts9.list_pickable_bills("HQ", "7ICE", include_noted=False)
    sql = str(seen["sql"]).upper().replace(" ", "")
    assert "SELECTTOP" not in sql
    assert "lim" not in seen["params"]

    rn_parts9.list_pickable_bills("HQ", "7ICE", include_noted=False, limit=50)
    sql_capped = str(seen["sql"]).upper().replace(" ", "")
    assert "SELECTTOP" in sql_capped
    assert seen["params"]["lim"] == 50


def test_can_cancel_receive_receipt_admin_exec_only(monkeypatch):
    from src.receive_notes import access as rn_access

    monkeypatch.setattr(
        rn_access,
        "_access_group",
        lambda uid: {"Uadmin": "admin", "Uexec": "exec", "Ustaff": "staff"}.get(
            uid or "", ""
        ),
    )
    assert rn_access.can_cancel_receive_receipt("Uadmin") is True
    assert rn_access.can_cancel_receive_receipt("Uexec") is True
    assert rn_access.can_cancel_receive_receipt("Ustaff") is False
    assert rn_access.can_cancel_receive_receipt("tailscale") is False
    assert rn_access.can_cancel_receive_receipt(None) is False


def test_ui_cancel_receipt_gated_by_flag():
    from src.receive_notes import ui as rn_ui

    denied = rn_ui.page(user_name="Test", site="HQ", write_enabled=True, can_cancel_receipt=False)
    assert "const CAN_CANCEL_RECEIPT = false;" in denied
    allowed = rn_ui.page(user_name="Test", site="HQ", write_enabled=True, can_cancel_receipt=True)
    assert "const CAN_CANCEL_RECEIPT = true;" in allowed
    assert "ยกเลิกใบเสร็จ" in allowed
    assert "dlgCancelRcpt" in allowed


def test_ui_shows_canceled_receipt_history_helpers():
    from src.receive_notes import ui as rn_ui

    html = rn_ui.page(user_name="Test", site="HQ", write_enabled=True, can_cancel_receipt=True)
    assert "isReceiptCanceledRow" in html
    assert "canceled_voucno=" in html
    assert "row-receipt-canceled" in html
    assert "detCancelInfo" in html
    assert "ใบเสร็จยกเลิกแล้ว" in html


def test_next_voucno_uses_brdet_max():
    from unittest.mock import MagicMock

    from src.receive_notes.writer import next_voucno

    conn = MagicMock()
    conn.execute.return_value.mappings.return_value.first.return_value = {
        "max_no": "RC6912-011"
    }
    when = datetime(2026, 12, 4, tzinfo=ZoneInfo("Asia/Bangkok"))
    assert next_voucno(conn, jourmode="1", when=when) == "RC6912-012"
    sql = str(conn.execute.call_args.args[0])
    assert "BRDET" in sql
    assert "RVMAS" in sql


def test_api_cancel_voucher_requires_reason():
    from unittest.mock import patch

    from fastapi.testclient import TestClient
    from src.stock_check.auth import StockCheckIdentity

    ident = StockCheckIdentity(
        line_user_id="Uadmin", display_name="Admin", branch="HQ", app="receive-notes"
    )
    with (
        patch("app.routers.receive_notes._require_api", return_value=(ident, None)),
        patch(
            "app.routers.receive_notes.can_cancel_receive_receipt",
            return_value=True,
        ),
    ):
        from app.receive_notes_app import app

        client = TestClient(app)
        res = client.post(
            "/receive-notes/api/vouchers/cancel",
            json={"acctno": "7พลม", "noteno": "BN6912-016", "reason": "  "},
        )
    assert res.status_code == 400
    assert res.json()["code"] == "reason_required"


def test_api_cancel_voucher_forbidden_for_non_admin():
    from unittest.mock import patch

    from fastapi.testclient import TestClient
    from src.stock_check.auth import StockCheckIdentity

    ident = StockCheckIdentity(
        line_user_id="Ustaff", display_name="Staff", branch="HQ", app="receive-notes"
    )
    with (
        patch("app.routers.receive_notes._require_api", return_value=(ident, None)),
        patch(
            "app.routers.receive_notes.can_cancel_receive_receipt",
            return_value=False,
        ),
    ):
        from app.receive_notes_app import app

        client = TestClient(app)
        res = client.post(
            "/receive-notes/api/vouchers/cancel",
            json={
                "acctno": "7พลม",
                "noteno": "BN6912-016",
                "reason": "แยกสลิป",
            },
        )
    assert res.status_code == 403
    assert res.json()["code"] == "forbidden"


def test_api_cancel_voucher_success_returns_to_pending():
    from unittest.mock import MagicMock, patch

    from fastapi.testclient import TestClient
    from src.stock_check.auth import StockCheckIdentity

    ident = StockCheckIdentity(
        line_user_id="Uadmin", display_name="Admin", branch="HQ", app="receive-notes"
    )
    header = {
        "acctno": "7พลม",
        "noteno": "BN6912-016",
        "voucno": "RC6912-011",
        "VOUCED": "Y",
        "BILLAMT": 35073.5,
    }
    rem = {
        "acctno": "7พลม",
        "noteno": "BN6912-016",
        "status": "received",
        "settle_method": "transfer",
        "receive_bank_key": "kbank_91723",
    }
    kss = {
        "acctno": "7พลม",
        "noteno": "BN6912-016",
        "voucno": "RC6912-011",
        "voucdate": "2026-12-04",
        "billamt": 35073.5,
        "discount": 0.0,
        "netamt": 35073.5,
        "brdet_canceled": 1,
        "canceled": True,
    }
    history = {
        "id": "h1",
        "acctno": "7พลม",
        "noteno": "BN6912-016",
        "voucno": "RC6912-011",
        "reason": "แยกสลิปตาม Bank Statement",
    }
    patched_rem = {**rem, "status": "open"}
    with (
        patch("app.routers.receive_notes._require_api", return_value=(ident, None)),
        patch(
            "app.routers.receive_notes.can_cancel_receive_receipt",
            return_value=True,
        ),
        patch("app.routers.receive_notes.get_note", return_value=rem),
        patch("app.routers.receive_notes.get_note_header", return_value=header),
        patch(
            "app.routers.receive_notes.get_receive_notes_supabase_client",
            return_value=MagicMock(),
        ),
        patch(
            "app.routers.receive_notes.cancel_receipt_voucher",
            return_value=kss,
        ) as cancel_m,
        patch(
            "app.routers.receive_notes.insert_receipt_cancel",
            return_value=history,
        ) as hist_m,
        patch(
            "app.routers.receive_notes.patch_note",
            return_value=patched_rem,
        ) as patch_m,
        patch(
            "app.routers.receive_notes.get_receipt_by_voucno",
            return_value=None,
        ),
    ):
        from app.receive_notes_app import app

        client = TestClient(app)
        res = client.post(
            "/receive-notes/api/vouchers/cancel",
            json={
                "acctno": "7พลม",
                "noteno": "BN6912-016",
                "reason": "แยกสลิปตาม Bank Statement",
            },
        )
    assert res.status_code == 200
    body = res.json()
    assert body["canceled"] is True
    assert body["stage"] == "pending"
    assert body["is_editable"] is True
    assert body["voucno"] == "RC6912-011"
    assert body["history"]["reason"] == "แยกสลิปตาม Bank Statement"
    cancel_m.assert_called_once()
    hist_m.assert_called_once()
    assert hist_m.call_args.args[1]["reason"] == "แยกสลิปตาม Bank Statement"
    patch_m.assert_called_once()
    assert patch_m.call_args.args[3]["status"] == "open"


def test_api_cancel_voucher_rejects_unvouchered_note():
    from unittest.mock import MagicMock, patch

    from fastapi.testclient import TestClient
    from src.stock_check.auth import StockCheckIdentity

    ident = StockCheckIdentity(
        line_user_id="Uadmin", display_name="Admin", branch="HQ", app="receive-notes"
    )
    header = {
        "acctno": "7พลม",
        "noteno": "BN6912-016",
        "voucno": "",
        "VOUCED": "N",
    }
    with (
        patch("app.routers.receive_notes._require_api", return_value=(ident, None)),
        patch(
            "app.routers.receive_notes.can_cancel_receive_receipt",
            return_value=True,
        ),
        patch(
            "app.routers.receive_notes.get_note",
            return_value={"acctno": "7พลม", "noteno": "BN6912-016", "status": "open"},
        ),
        patch("app.routers.receive_notes.get_note_header", return_value=header),
        patch(
            "app.routers.receive_notes.get_receive_notes_supabase_client",
            return_value=MagicMock(),
        ),
        patch("app.routers.receive_notes.cancel_receipt_voucher") as cancel_m,
    ):
        from app.receive_notes_app import app

        client = TestClient(app)
        res = client.post(
            "/receive-notes/api/vouchers/cancel",
            json={
                "acctno": "7พลม",
                "noteno": "BN6912-016",
                "reason": "แยกสลิป",
            },
        )
    assert res.status_code == 409
    assert res.json()["code"] == "not_vouchered"
    cancel_m.assert_not_called()


def test_api_cancel_voucher_rejects_posted():
    from unittest.mock import MagicMock, patch

    from fastapi.testclient import TestClient
    from src.receive_notes.writer import ReceiveNoteWriteError
    from src.stock_check.auth import StockCheckIdentity

    ident = StockCheckIdentity(
        line_user_id="Uadmin", display_name="Admin", branch="HQ", app="receive-notes"
    )
    header = {
        "acctno": "7พลม",
        "noteno": "BN6912-016",
        "voucno": "RC6912-011",
        "VOUCED": "Y",
    }
    with (
        patch("app.routers.receive_notes._require_api", return_value=(ident, None)),
        patch(
            "app.routers.receive_notes.can_cancel_receive_receipt",
            return_value=True,
        ),
        patch(
            "app.routers.receive_notes.get_note",
            return_value={"acctno": "7พลม", "noteno": "BN6912-016", "status": "received"},
        ),
        patch("app.routers.receive_notes.get_note_header", return_value=header),
        patch(
            "app.routers.receive_notes.get_receive_notes_supabase_client",
            return_value=MagicMock(),
        ),
        patch(
            "app.routers.receive_notes.cancel_receipt_voucher",
            side_effect=ReceiveNoteWriteError(
                "cannot cancel posted voucher", code="already_posted"
            ),
        ),
    ):
        from app.receive_notes_app import app

        client = TestClient(app)
        res = client.post(
            "/receive-notes/api/vouchers/cancel",
            json={
                "acctno": "7พลม",
                "noteno": "BN6912-016",
                "reason": "แยกสลิป",
            },
        )
    assert res.status_code == 409
    assert res.json()["code"] == "already_posted"


def test_api_vouchered_merges_receipt_cancel_history():
    from unittest.mock import MagicMock, patch

    from fastapi.testclient import TestClient
    from src.stock_check.auth import StockCheckIdentity

    ident = StockCheckIdentity(
        line_user_id="Uadmin", display_name="Admin", branch="HQ", app="receive-notes"
    )
    live = {
        "acctno": "7พลม",
        "acctname": "พลม",
        "noteno": "BN6912-020",
        "voucno": "RC6912-020",
        "VOUCDATE": "2026-12-10",
        "issue_date": "2026-12-10",
        "received_at": "2026-12-10",
        "BILLAMT": 1000.0,
        "NETAMT": 1000.0,
        "settle_method": "transfer",
        "reminder": {"acctno": "7พลม", "noteno": "BN6912-020", "status": "received"},
    }
    cancel = {
        "id": "c1",
        "acctno": "7พลม",
        "noteno": "BN6912-016",
        "voucno": "RC6912-011",
        "reason": "แยกสลิปตาม Bank Statement",
        "canceled_by": "Admin",
        "canceled_at": "2026-12-09T10:00:00+07:00",
        "snapshot": {
            "billamt": 35073.5,
            "discount": 0.0,
            "netamt": 35073.5,
            "voucdate": "2026-12-04",
            "settle_method": "transfer",
            "acctname": "พลม",
        },
    }
    with (
        patch("app.routers.receive_notes._require_api", return_value=(ident, None)),
        patch(
            "app.routers.receive_notes.can_cancel_receive_receipt",
            return_value=True,
        ),
        patch(
            "app.routers.receive_notes.get_receive_notes_supabase_client",
            return_value=MagicMock(),
        ),
        patch(
            "app.routers.receive_notes.list_all_service_notes",
            return_value=[
                {"acctno": "7พลม", "noteno": "BN6912-020", "status": "received"},
                {"acctno": "7พลม", "noteno": "BN6912-016", "status": "open"},
            ],
        ),
        patch(
            "app.routers.receive_notes.list_vouchered_notes",
            return_value=[live],
        ),
        patch(
            "app.routers.receive_notes.list_receipt_cancels_recent",
            return_value=[cancel],
        ),
        patch("app.routers.receive_notes.list_folder", return_value=[]),
    ):
        from app.receive_notes_app import app

        client = TestClient(app)
        res = client.get("/receive-notes/api/vouchered?proof=all")
    assert res.status_code == 200
    rows = res.json()
    by_vouc = {str(r.get("voucno") or ""): r for r in rows}
    assert "RC6912-020" in by_vouc
    assert "RC6912-011" in by_vouc
    canceled = by_vouc["RC6912-011"]
    assert canceled["canceled"] is True
    assert canceled["receipt_canceled"] is True
    assert canceled["stage"] == "canceled"
    assert canceled["workflow_status"] == "ยกเลิก"
    assert canceled["cancel_reason"] == "แยกสลิปตาม Bank Statement"
    assert canceled["canceled_by"] == "Admin"
    assert canceled["NETAMT"] == 35073.5
    assert canceled["can_cancel_receipt"] is False
    # Live receipt stays editable for cancel; canceled amount is separate history.
    assert by_vouc["RC6912-020"]["canceled"] is False


def test_api_vouchered_excludes_canceled_from_done_filter():
    from unittest.mock import MagicMock, patch

    from fastapi.testclient import TestClient
    from src.stock_check.auth import StockCheckIdentity

    ident = StockCheckIdentity(
        line_user_id="Uadmin", display_name="Admin", branch="HQ", app="receive-notes"
    )
    cancel = {
        "id": "c1",
        "acctno": "7พลม",
        "noteno": "BN6912-016",
        "voucno": "RC6912-011",
        "reason": "แยกสลิป",
        "canceled_by": "Admin",
        "canceled_at": "2026-12-09T10:00:00+07:00",
        "snapshot": {"billamt": 100.0, "netamt": 100.0, "voucdate": "2026-12-04"},
    }
    with (
        patch("app.routers.receive_notes._require_api", return_value=(ident, None)),
        patch(
            "app.routers.receive_notes.can_cancel_receive_receipt",
            return_value=True,
        ),
        patch(
            "app.routers.receive_notes.get_receive_notes_supabase_client",
            return_value=MagicMock(),
        ),
        patch("app.routers.receive_notes.list_all_service_notes", return_value=[]),
        patch("app.routers.receive_notes.list_vouchered_notes", return_value=[]),
        patch(
            "app.routers.receive_notes.list_receipt_cancels_recent",
            return_value=[cancel],
        ),
        patch("app.routers.receive_notes.list_folder", return_value=[]),
    ):
        from app.receive_notes_app import app

        client = TestClient(app)
        done = client.get("/receive-notes/api/vouchered?proof=done")
        all_rows = client.get("/receive-notes/api/vouchered?proof=all")
    assert done.status_code == 200
    assert all_rows.status_code == 200
    assert done.json() == []
    assert len(all_rows.json()) == 1
    assert all_rows.json()[0]["voucno"] == "RC6912-011"


def test_api_notes_canceled_voucno_returns_snapshot_detail():
    from unittest.mock import MagicMock, patch

    from fastapi.testclient import TestClient
    from src.stock_check.auth import StockCheckIdentity

    ident = StockCheckIdentity(
        line_user_id="Uadmin", display_name="Admin", branch="HQ", app="receive-notes"
    )
    cancel = {
        "id": "c1",
        "acctno": "7พลม",
        "noteno": "BN6912-016",
        "voucno": "RC6912-011",
        "reason": "แยกสลิปตาม Bank Statement",
        "canceled_by": "Admin",
        "canceled_at": "2026-12-09T10:00:00+07:00",
        "snapshot": {
            "billamt": 35073.5,
            "discount": 0.0,
            "netamt": 35073.5,
            "voucdate": "2026-12-04",
            "settle_method": "transfer",
            "receive_bank_key": "kbank_91723",
            "acctname": "พลม",
        },
    }
    with (
        patch("app.routers.receive_notes._require_api", return_value=(ident, None)),
        patch(
            "app.routers.receive_notes.get_receive_notes_supabase_client",
            return_value=MagicMock(),
        ),
        patch(
            "app.routers.receive_notes.get_receipt_cancel_by_voucno",
            return_value=cancel,
        ),
        patch(
            "app.routers.receive_notes.get_note",
            return_value={
                "acctno": "7พลม",
                "noteno": "BN6912-016",
                "status": "open",
                "settle_method": "transfer",
            },
        ),
        patch("app.routers.receive_notes._enrich_note_issuer", side_effect=lambda r: r),
        patch("app.routers.receive_notes.list_folder", return_value=[]),
        patch("app.routers.receive_notes.list_note_bills", return_value=[]),
        patch(
            "app.routers.receive_notes.list_brdet",
            return_value=[
                {
                    "CHKNO": "โอน",
                    "CHKDATE": "2026-12-04",
                    "CHKAMT": 35073.5,
                    "BANKNAME": "กสิกร",
                    "ACCTNO": "91723",
                    "CANCELED": "Y",
                }
            ],
        ),
        patch(
            "app.routers.receive_notes.get_debtor",
            return_value={"acctno": "7พลม", "acctname": "พลม"},
        ),
        patch(
            "app.routers.receive_notes.resolve_optional_receive_account",
            return_value={"key": "kbank_91723", "label": "กสิกร 917-2-3"},
        ),
    ):
        from app.receive_notes_app import app

        client = TestClient(app)
        res = client.get(
            "/receive-notes/api/notes",
            params={
                "acctno": "7พลม",
                "noteno": "BN6912-016",
                "canceled_voucno": "RC6912-011",
            },
        )
    assert res.status_code == 200
    body = res.json()
    assert body["canceled"] is True
    assert body["receipt_canceled"] is True
    assert body["cancel_reason"] == "แยกสลิปตาม Bank Statement"
    assert body["canceled_by"] == "Admin"
    assert body["can_edit_meta"] is False
    assert body["can_cancel_receipt"] is False
    assert body["header"]["voucno"] == "RC6912-011"
    assert body["totals"]["netamt"] == 35073.5
    assert body["stage"] == "canceled"


def test_existing_voucno_for_note_bills_requires_uniform_stamp(monkeypatch):
    from src.receive_notes import writer as rn_writer

    monkeypatch.setattr(
        "src.receive_notes.parts9.list_note_bills",
        lambda *_a, **_k: [
            {
                "BILLNO": "TD6911-072",
                "VOUCNO2": "RC6912-022",
                "PAID": "Y",
            }
        ],
    )
    assert (
        rn_writer.existing_voucno_for_note_bills(
            "HQ", "7บผ", "BN6912-008", ["TD6911-072"]
        )
        == "RC6912-022"
    )

    monkeypatch.setattr(
        "src.receive_notes.parts9.list_note_bills",
        lambda *_a, **_k: [
            {"BILLNO": "A", "VOUCNO2": "RC1", "PAID": "Y"},
            {"BILLNO": "B", "VOUCNO2": "RC2", "PAID": "Y"},
        ],
    )
    assert (
        rn_writer.existing_voucno_for_note_bills("HQ", "X", "BN1", ["A", "B"]) is None
    )

    monkeypatch.setattr(
        "src.receive_notes.parts9.list_note_bills",
        lambda *_a, **_k: [
            {"BILLNO": "TD6911-072", "VOUCNO2": "", "PAID": "N"},
        ],
    )
    assert (
        rn_writer.existing_voucno_for_note_bills(
            "HQ", "7บผ", "BN6912-008", ["TD6911-072"]
        )
        is None
    )


def test_create_receipt_voucher_adopts_orphan_parts9_stamp(monkeypatch):
    """When SIMAS is already stamped by a PARTS9-native CR, adopt instead of failing."""
    from src.receive_notes import writer as rn_writer
    from src.receive_notes.config import ReceiveNotesSettings

    settings = ReceiveNotesSettings(
        RECEIVE_NOTES_ENABLED=True,
        RECEIVE_NOTES_WRITE_ENABLED=True,
        RECEIVE_NOTES_SITE="HQ",
        POS_MSSQL_WRITER_USERNAME="writer",
    )
    calls: dict[str, object] = {}

    monkeypatch.setattr(
        "src.receive_notes.parts9.fetch_bills_for_receive",
        lambda *_a, **_k: [],  # stamped → unavailable for fresh cut
    )
    monkeypatch.setattr(
        rn_writer,
        "existing_voucno_for_note_bills",
        lambda *_a, **_k: "RC6912-022",
    )

    def fake_adopt(**kwargs):
        calls["adopt"] = kwargs
        return {
            "acctno": kwargs["acctno"],
            "noteno": kwargs["noteno"],
            "voucno": kwargs["voucno"],
            "billamt": 2789.49,
            "discount": -0.51,
            "netamt": 2790.0,
            "idempotent": True,
            "adopted": True,
            "stamped_bills": ["TD6911-072"],
        }

    monkeypatch.setattr(rn_writer, "adopt_existing_receipt_onto_note", fake_adopt)

    out = rn_writer.create_receipt_voucher(
        settings=settings,
        acctno="7บผ",
        acctname="คุณ บุบผา",
        bill_allocations=[{"billno": "TD6911-072", "allocate_amt": 2789.49}],
        brdet_lines=[
            {"chkamt": 2790.0, "chkno": "โอน", "settle_method": "transfer", "chkdate": "2026-12-12"}
        ],
        noteno="BN6912-008",
    )
    assert out["adopted"] is True
    assert out["voucno"] == "RC6912-022"
    assert calls["adopt"]["voucno"] == "RC6912-022"
    assert calls["adopt"]["noteno"] == "BN6912-008"


def test_reopen_overlay_when_parts9_deleted_rvi(monkeypatch):
    """PARTS9 hard-delete of RVI leaves KSS unvouchered; overlay must return to open."""
    from src.receive_notes import service as svc

    patched: dict[str, object] = {}
    retired: list[dict[str, object]] = []
    cancels: list[dict[str, object]] = []

    monkeypatch.setattr(
        svc,
        "list_unvouchered_note_keys",
        lambda *_a, **_k: {("7ICE", "BN6912-069")},
    )
    monkeypatch.setattr(
        svc,
        "list_note_bills",
        lambda *_a, **_k: [
            {"BILLNO": "TAD6912-092", "PAID": "N", "VOUCNO2": ""},
        ],
    )
    monkeypatch.setattr(svc, "note_tiger_cash_blockers", lambda *_a, **_k: None)
    monkeypatch.setattr(
        svc,
        "list_receipts_for_note",
        lambda *_a, **_k: [
            {
                "id": "rcpt-1",
                "voucno": "RVI6912-026",
                "workflow_status": "done",
                "billamt": 63457.0,
                "discount": 14028.81,
                "netamt": 49428.19,
                "acctname": "7ICE",
            }
        ],
    )
    monkeypatch.setattr(svc, "get_voucher_header", lambda *_a, **_k: None)
    monkeypatch.setattr(svc, "get_receipt_cancel_by_voucno", lambda *_a, **_k: None)

    def fake_insert_cancel(_client, row):
        cancels.append(row)
        return row

    def fake_patch_receipt(_client, receipt_id, patch):
        retired.append({"id": receipt_id, **patch})
        return {"id": receipt_id, **patch}

    def fake_patch_note(_client, acctno, noteno, patch):
        patched["note"] = (acctno, noteno, patch)
        return {"acctno": acctno, "noteno": noteno, **patch}

    monkeypatch.setattr(svc, "insert_receipt_cancel", fake_insert_cancel)
    monkeypatch.setattr(svc, "patch_receipt", fake_patch_receipt)
    monkeypatch.setattr(svc, "patch_note", fake_patch_note)

    overlays = [
        {
            "acctno": "7ICE",
            "noteno": "BN6912-069",
            "status": "received",
            "settle_method": "transfer",
            "receive_bank_key": "ktb_42113",
        }
    ]
    out = svc.reopen_overlays_after_external_voucher_delete(
        client=object(),
        site="HQ",
        overlays=overlays,
    )
    assert out[0]["status"] == "open"
    assert patched["note"][0] == "7ICE"
    assert patched["note"][1] == "BN6912-069"
    assert patched["note"][2]["status"] == "open"
    assert cancels[0]["voucno"] == "RVI6912-026"
    assert cancels[0]["snapshot"]["source"] == "parts9_voucher_missing"
    assert retired[0]["workflow_status"] == "failed"
    assert retired[0]["voucno"] is None


def test_reopen_overlay_skips_when_bills_still_paid(monkeypatch):
    from src.receive_notes import service as svc

    monkeypatch.setattr(
        svc,
        "list_unvouchered_note_keys",
        lambda *_a, **_k: {("7ICE", "BN6912-069")},
    )
    monkeypatch.setattr(
        svc,
        "list_note_bills",
        lambda *_a, **_k: [
            {"BILLNO": "TAD6912-092", "PAID": "Y", "VOUCNO2": "RVI6912-026"},
        ],
    )

    def fail_patch(*_a, **_k):
        raise AssertionError("must not reopen while bills remain paid")

    monkeypatch.setattr(svc, "patch_note", fail_patch)
    overlays = [{"acctno": "7ICE", "noteno": "BN6912-069", "status": "received"}]
    out = svc.reopen_overlays_after_external_voucher_delete(
        client=object(),
        site="HQ",
        overlays=overlays,
    )
    assert out[0]["status"] == "received"


def test_list_unvouchered_note_keys_skips_live_vouchers(monkeypatch):
    from src.receive_notes import parts9 as rn_parts9

    class _Rows:
        def mappings(self):
            return self

        def all(self):
            return [
                {
                    "acctno": "7ICE",
                    "noteno": "BN6912-069",
                    "voucno": "",
                    "VOUCED": "N",
                },
                {
                    "acctno": "7ICE",
                    "noteno": "BN6912-032",
                    "voucno": "RVI6912-009",
                    "VOUCED": "Y",
                },
            ]

    class _Conn:
        def execute(self, *_a, **_k):
            return _Rows()

        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

    class _Eng:
        def connect(self):
            return _Conn()

    monkeypatch.setattr(rn_parts9, "get_site_engine", lambda *_a, **_k: _Eng())
    keys = rn_parts9.list_unvouchered_note_keys(
        "HQ",
        [("7ICE", "BN6912-069"), ("7ICE", "BN6912-032")],
    )
    assert keys == {("7ICE", "BN6912-069")}
