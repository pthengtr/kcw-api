from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from src.handlers.pay_notes_entry import is_pay_notes_command
from src.pay_notes.net import rewrite_base_port
from src.pay_notes.ui import initials, page
from src.pay_notes.writer import PayNoteWriteError, create_pay_note, next_voucno, voucher_stem
from src.pay_notes.config import PayNotesSettings
from src.pay_notes.noteno import display_noteno, format_suffixed_noteno, noteno_meta, parse_noteno_suffix
from src.pay_notes.parts9 import (
    attach_pidet_lines,
    infer_settle_method,
    list_note_bills_with_lines,
    not_on_live_pay_note_sql,
    resolve_stored_noteno,
    stampable_noteno_sql,
)
from src.pay_notes.baht_text import baht_text
from src.pay_notes.storage import (
    bill_image_prefix,
    list_payment_proof_prefixes,
    payment_image_prefix,
    safe_storage_filename,
    safe_storage_segment,
)
from app.routers.pay_notes import (
    _note_totals,
    _normalize_note_pay_method,
    _parse_kbiz_datetime,
    _resolve_discount,
    _workflow_meta,
)


def test_safe_storage_filename_strips_thai_spaces_and_plus():
    name = safe_storage_filename(
        "LINE_ALBUM_วางบิลด.62569 NONVAT+VAT_260911_1.jpg"
    )
    assert name == "LINE_ALBUM_.62569_NONVAT_VAT_260911_1.jpg"
    assert " " not in name
    assert "+" not in name
    assert all(ord(c) < 128 for c in name)


def test_safe_storage_filename_defaults_and_paths():
    assert safe_storage_filename(None) == "upload.jpg"
    assert safe_storage_filename("") == "upload.jpg"
    assert safe_storage_filename("โฟลเดอร์/สลิป.png", default="proof.jpg") == "proof.png"
    assert safe_storage_filename("a\\b\\ok-file_01.JPEG") == "ok-file_01.jpeg"
    assert safe_storage_filename("evil/../x.pdf") == "x.pdf"


def test_safe_storage_segment_keeps_ascii_identity():
    assert safe_storage_segment("INV-001_1") == "INV-001_1"
    assert safe_storage_segment("7GP") == "7GP"
    assert bill_image_prefix("7GP", "NOTE01") == "public/pay_note/bill/7GP/NOTE01"
    assert payment_image_prefix("PV25001") == "public/pay_note/payment/PV25001"


def test_safe_storage_segment_thai_noteno_is_ascii_stable():
    # Operator-reported NOTENO with Thai characters — must not land raw in the key.
    note = "7รกชน_ด6"
    seg = safe_storage_segment(note)
    assert seg.isascii()
    assert all(c.isalnum() or c in "._-" for c in seg)
    assert seg == safe_storage_segment(note)
    assert seg != safe_storage_segment("7มขญ_ด6")  # different Thai → different hash
    prefix = bill_image_prefix("7GP", note)
    assert prefix.startswith("public/pay_note/bill/7GP/")
    assert "รกชน" not in prefix
    assert note not in prefix


def test_pay_notes_commands():
    assert is_pay_notes_command("ชำระเจ้าหนี้")
    assert is_pay_notes_command("โน้ตจ่าย")
    assert is_pay_notes_command(" โน้ต ")
    assert is_pay_notes_command("paynote")
    assert not is_pay_notes_command("ค้นหา")


def test_not_on_live_pay_note_sql_allows_vendor_invoice_noteno():
    clause = not_on_live_pay_note_sql("i")
    assert "NOT EXISTS" in clause
    assert "dbo.PVMAS" in clause
    assert "CANCELED" in clause
    # Qualify outer PIMAS so EXISTS cannot bind NOTENO to PVMAS itself.
    assert "i.NOTENO" in clause
    assert "i.ACCTNO" in clause
    assert "ISNULL(LTRIM(RTRIM(i.NOTENO)), '') = ''" in clause


def test_stampable_noteno_sql_edit_keeps_current_note():
    create_clause = stampable_noteno_sql(allow_current_noteno=False, pimas_alias="i")
    edit_clause = stampable_noteno_sql(allow_current_noteno=True, pimas_alias="i")
    assert "NOT EXISTS" in create_clause
    assert "LTRIM(RTRIM(i.NOTENO)) = :noteno" not in create_clause
    assert "LTRIM(RTRIM(i.NOTENO)) = :noteno" in edit_clause
    assert "NOT EXISTS" in edit_clause


def test_rewrite_explorer_port_to_pay_notes():
    assert rewrite_base_port("http://100.113.143.97:8788", 8791) == "http://100.113.143.97:8791"
    assert rewrite_base_port("", 8791) is None


def test_pay_notes_page_renders():
    html = page(user_name="ทดสอบ", site="HQ", write_enabled=False)
    assert "ชำระเจ้าหนี้" in html
    assert "ทดสอบ" in html
    assert "WRITE_ENABLED = false" in html
    assert "สร้างใบวางบิล" in html
    assert "รอชำระ" in html
    assert "ใบสำคัญจ่าย" in html
    assert "รอแนบหลักฐาน" in html
    assert "ค้นหาตามเจ้าหนี้" in html
    assert "themeBtn" in html
    assert "kcw.pay_notes.theme" in html
    assert 'id="tabCreate"' in html
    assert 'id="tabPending"' in html
    assert 'id="tabAwaitProof"' in html
    assert 'id="tabVoucher"' in html
    assert 'id="tabByAp"' in html
    assert 'id="tabNotes"' not in html
    assert 'id="tabVouchers"' not in html
    assert 'id="panelEdit"' in html
    assert 'mob-cards' in html
    assert 'id="btnPrintDetail"' in html
    assert 'id="detBills"' in html
    assert 'id="printSheet"' in html
    assert "รายละเอียดบิลซื้อ" in html
    assert "ใบสำคัญจ่าย / PAYMENT VOUCHER" in html
    assert "#dlgDetail[open]" in html
    assert "dialog.dlg:not([open])" in html
    assert "function closeDialogs" in html
    assert "class=\"line-row\"" not in html
    assert "<th>วันที่ครบกำหนด</th>" in html
    assert "<th>เลขที่บิล</th>" in html
    assert 'id="kbizDatetime"' in html
    assert 'id="editKbizDatetime"' in html
    assert 'id="btnAddBank"' in html
    assert 'id="btnEditBank"' in html
    assert 'id="btnEditAddBank"' in html
    assert 'id="btnEditEditBank"' in html
    assert 'id="noteBillMonth"' in html
    assert 'id="editBillMonth"' in html
    assert 'id="pfBillMonth"' in html
    assert 'id="notePayTransfer"' in html
    assert 'id="notePayCheque"' in html
    assert 'id="editPayTransfer"' in html
    assert 'id="editPayCheque"' in html
    assert 'id="pfMethod"' in html
    assert 'id="pfSort"' not in html
    assert "เรียงตามเตือนโอน KBIZ" not in html
    assert 'data-psort="acctno"' in html
    assert 'data-psort="noteno"' in html
    assert 'data-psort="amount"' in html
    assert 'data-psort="due"' in html
    assert 'data-psort="kbiz"' in html
    assert "คลิกเพื่อเรียงลำดับ" in html
    assert "function comparePending" in html
    assert "let pendingSort = {key: 'due', dir: 'asc'};" in html
    assert "kcw.pay_notes.pendingSort" in html
    assert "timeZone: 'Asia/Bangkok'" in html
    assert 'id="detPayMethodWrap"' in html
    assert 'function setNotePayMethod' in html
    assert 'settle_method: notePayMethod' in html
    assert 'formatRemarkShort' in html


def test_pending_list_sorts_kbiz_reminders_soonest_first():
    import json
    import shutil
    import subprocess

    node = shutil.which("node")
    assert node, "node is required to check the pending-list sort"
    html = page(user_name="ทดสอบ", site="HQ")
    start = html.index("function remKbiz")
    end = html.index("function kbizPendingCell")
    due = html.index("function remDue")
    due_end = html.index("function netAmt")
    note = html.index("function displayNoteno")
    note_end = html.index("function notenoReuseMeta")
    net = html.index("function pendingNet")
    net_end = html.index("function filteredPending")
    script = (
        html[start:end]
        + "\n"
        + html[due:due_end]
        + "\n"
        + html[note:note_end]
        + "\n"
        + html[net:net_end]
    )
    rows = [
        {"acctno": "B", "reminder": {"due_date": "2026-09-20"}},
        {
            "acctno": "A",
            "reminder": {
                "due_date": "2026-09-30",
                "kbiz_datetime": "2026-09-25T15:00:00+07:00",
            },
        },
        {
            "acctno": "C",
            "reminder": {
                "due_date": "2026-09-28",
                "kbiz_datetime": "2026-09-24T09:00:00+07:00",
            },
        },
        {
            "acctno": "E",
            "reminder": {
                "due_date": "2026-09-29",
                "kbiz_datetime": "2026-09-24T02:00:00+00:00",
            },
        },
        {"acctno": "D", "reminder": {"due_date": "2026-09-21", "kbiz_datetime": "not-a-date"}},
    ]
    program = (
        "let pendingSort = {key: 'due', dir: 'asc'};\n"
        f"{script}\n"
        f"const rows = {json.dumps(rows)};\n"
        "function order() { return rows.slice().sort(comparePending).map(r => r.acctno); }\n"
        "pendingSort = {key: 'due', dir: 'asc'};\n"
        "const byDue = order();\n"
        "pendingSort = {key: 'kbiz', dir: 'asc'};\n"
        "const byKbiz = order();\n"
        "process.stdout.write(JSON.stringify({ byDue, byKbiz }));\n"
    )
    out = subprocess.check_output([node, "-e", program], text=True)
    body = json.loads(out)
    assert body["byDue"] == ["B", "D", "C", "E", "A"]
    # Same instant (09:00 +07 and 02:00 +00) stays together; earlier due date first.
    # Rows with no usable KBIZ time stay at the bottom, still by due date.
    assert body["byKbiz"] == ["C", "E", "A", "B", "D"]


def test_pending_board_sorts_filtered_rows_before_paging():
    """รอชำระ: click column headers; default due nearest-first; sort all rows before paging."""
    import json
    import shutil
    import subprocess

    node = shutil.which("node")
    assert node, "node is required to check the pending-list sort"
    html = page(user_name="ทดสอบ", site="HQ")
    filtered = html[html.index("function filteredPending") : html.index("function renderKpis")]
    assert "rows.sort(comparePending)" in filtered
    rendered = html[html.index("function renderPending()") : html.index("function renderPending()") + 700]
    assert "const all = filteredPending();" in rendered
    assert "slicePage(all, pendingPage, PAGE_SIZE)" in rendered

    start = html.index("function remKbiz")
    end = html.index("function kbizPendingCell")
    due = html.index("function remDue")
    due_end = html.index("function netAmt")
    note = html.index("function displayNoteno")
    note_end = html.index("function notenoReuseMeta")
    net = html.index("function pendingNet")
    net_end = html.index("function filteredPending")
    settle = html.index("function noteSettleMethod")
    settle_end = html.index("function settleBadge")
    script = "\n".join(
        [
            "let pendingSort = {key: 'due', dir: 'asc'};",
            html[start:end],
            html[due:due_end],
            html[note:note_end],
            html[net:net_end],
            html[settle:settle_end],
            "function formatRemarkShort(r) { return String(((r.reminder || {}).remark) || '—'); }",
            "function dueBucket(due) { return due ? 'later' : 'later'; }",
        ]
    )
    rows = [
        {"acctno": "Z", "noteno": "PN6912-005", "BILLAMT": 50, "reminder": {"due_date": "2026-12-01"}},
        {"acctno": "A", "noteno": "PN6912-002", "BILLAMT": 400, "reminder": {"due_date": "2026-12-01"}},
        {"acctno": "M", "noteno": "PN6912-004", "BILLAMT": 80, "reminder": {"due_date": "2026-12-15"}},
        {
            "acctno": "B",
            "noteno": "PN6912-004_1",
            "noteno_display": "PN6912-004",
            "BILLAMT": 90,
            "reminder": {"due_date": "2026-12-15", "discount_amount": 10},
        },
        {"acctno": "C", "noteno": "PN6911-020", "BILLAMT": 10, "reminder": {"due_date": "2026-12-20"}},
        {"acctno": "D", "noteno": "PN6912-001", "BILLAMT": 200, "reminder": {"due_date": "2026-11-30"}},
        {"acctno": "E", "noteno": "PN6912-003", "BILLAMT": 30, "reminder": {}},
    ]
    program = (
        f"{script}\n"
        f"const rows = {json.dumps(rows)};\n"
        "function sorted() { return rows.slice().sort(comparePending); }\n"
        "function labels(list) { return list.map(r => r.noteno); }\n"
        "function accts(list) { return list.map(r => r.acctno); }\n"
        "const byDue = labels(sorted());\n"
        "pendingSort = {key: 'due', dir: 'desc'};\n"
        "const byDueDesc = labels(sorted());\n"
        "pendingSort = {key: 'noteno', dir: 'asc'};\n"
        "const full = sorted();\n"
        "const byNote = labels(full);\n"
        "pendingSort = {key: 'noteno', dir: 'desc'};\n"
        "const byNoteDesc = labels(sorted());\n"
        "pendingSort = {key: 'acctno', dir: 'asc'};\n"
        "const byAcct = accts(sorted());\n"
        "pendingSort = {key: 'amount', dir: 'asc'};\n"
        "const byAmt = labels(sorted());\n"
        "pendingSort = {key: 'amount', dir: 'desc'};\n"
        "const byAmtDesc = labels(sorted());\n"
        "const pageSize = 3;\n"
        "pendingSort = {key: 'noteno', dir: 'asc'};\n"
        "const paged = labels(sorted());\n"
        "const page1 = paged.slice(0, pageSize);\n"
        "const page2 = paged.slice(pageSize, pageSize * 2);\n"
        "process.stdout.write(JSON.stringify({ byDue, byDueDesc, byNote, byNoteDesc, byAcct, byAmt, byAmtDesc, page1, page2, paged }));\n"
    )
    out = subprocess.check_output([node, "-e", program], text=True)
    body = json.loads(out)
    # Same due date keeps the previous creditor-code tie-break.
    assert body["byDue"] == [
        "PN6912-003",
        "PN6912-001",
        "PN6912-002",
        "PN6912-005",
        "PN6912-004_1",
        "PN6912-004",
        "PN6911-020",
    ]
    assert body["byDueDesc"] == [
        "PN6911-020",
        "PN6912-004_1",
        "PN6912-004",
        "PN6912-002",
        "PN6912-005",
        "PN6912-001",
        "PN6912-003",
    ]
    assert body["byNote"] == [
        "PN6911-020",
        "PN6912-001",
        "PN6912-002",
        "PN6912-003",
        "PN6912-004",
        "PN6912-004_1",
        "PN6912-005",
    ]
    assert body["byAcct"] == ["A", "B", "C", "D", "E", "M", "Z"]
    assert body["byAmt"] == [
        "PN6911-020",
        "PN6912-003",
        "PN6912-005",
        "PN6912-004_1",
        "PN6912-004",
        "PN6912-001",
        "PN6912-002",
    ]
    assert body["byAmtDesc"] == [
        "PN6912-002",
        "PN6912-001",
        "PN6912-004_1",
        "PN6912-004",
        "PN6912-005",
        "PN6912-003",
        "PN6911-020",
    ]
    assert body["byNoteDesc"] == list(reversed(body["byNote"]))
    assert body["page1"] == ["PN6911-020", "PN6912-001", "PN6912-002"]
    assert body["page2"] == ["PN6912-003", "PN6912-004", "PN6912-004_1"]
    assert body["page1"] + body["page2"] == body["paged"][:6]


def test_print_sheet_includes_numeric_net_amount():
    html = page(user_name="ทดสอบ", site="HQ", write_enabled=False)
    assert '<div class="row"><span>จำนวนเงินรวม</span><span class="n">${fmtMoney(billamt)}</span></div>' in html
    assert '<div class="row"><span>ส่วนลด</span><span class="n">${esc(formatDiscountLabel(rem, disc))}</span></div>' in html
    assert '<div class="row pv-net"><span>ยอดสุทธิ</span><span class="n">${fmtMoney(net)}</span></div>' in html
    assert ".pv-tot .pv-net" in html
    assert "function formatDiscountLabel" in html


def test_recorded_payment_puts_account_number_on_its_own_line():
    import json
    import shutil
    import subprocess

    node = shutil.which("node")
    assert node, "node is required to check the payment bank line"
    html = page(user_name="ทดสอบ", site="HQ")
    start = html.index("function formatBankDisplay")
    end = html.index("function fmtTokens")
    program = (
        html[start:end]
        + "\nconst samples = [\n"
        + "  formatBankDisplay('กรุงไทย 248-0-44244-6'),\n"
        + "  formatBankDisplay('ไทยพาณิชย์ บ.ไอซีน # 420-0-24341-0'),\n"
        + "  formatBankDisplay('กสิกร 141-1-72355-7'),\n"
        + "  formatBankDisplay(''),\n"
        + "];\n"
        + "process.stdout.write(JSON.stringify(samples));\n"
    )
    out = subprocess.check_output([node, "-e", program], text=True)
    lines = json.loads(out)
    assert lines[0] == "กรุงไทย\n248-0-44244-6"
    assert lines[1] == "ไทยพาณิชย์ บ.ไอซีน\n420-0-24341-0"
    assert lines[2] == "กสิกร\n141-1-72355-7"
    assert lines[3] == ""
    assert 'class="pv-bank"' in html
    assert "formatBankDisplay(bankname)" in html
    assert "#payBankLine { white-space:pre-line; }" in html


def test_page_has_voucher_and_proof_tabs():
    html = page(user_name="Alice Doe", site="HQ", write_enabled=True)
    assert "ใบสำคัญจ่าย" in html
    assert "บันทึกการจ่าย" in html
    assert "WRITE_ENABLED = true" in html
    assert "/vouchers" in html
    assert "/vouchered" in html
    assert "248-0-44244-6" in html
    assert "248-6-00618-4" in html
    assert "248-6-00138-7" in html
    assert "141-1-72355-7" in html
    assert "payBankSelect" in html
    assert "defaultPayBankForAcct" in html
    assert "VENDOR_PREFIX_7_PAY_BANK" in html
    assert "openEditNote" in html
    assert "data-print=" in html
    assert "openDetailByKey" in html
    assert "AD" in html
    assert "อัปเดตรูป" in html
    assert "deleteProofImage" in html
    assert "ต้องมีอย่างน้อย 1 รูป" in html
    assert "/api/images/payment" in html
    assert "deleteStoredBillImage" in html
    assert "deleteEditBillImage" in html
    assert "allowDeleteLast" in html
    assert "data-scan-idx" in html
    assert "ลบรูปใบวางบิลนี้?" in html
    assert "กด × เพื่อลบรูปที่แนบผิด" in html
    assert "ยกเลิกการชำระ" in html
    assert 'id="dlgCancelPay"' in html
    assert 'id="detCancelPayBtn"' in html
    assert 'id="detEditNoteBtn"' in html
    assert 'id="detCancelNoteBtn"' in html
    assert 'id="detPayBtn"' in html
    assert "foot-left" in html
    assert ">ดูรายละเอียด<" not in html
    assert 'data-open="${esc(keyOf(r))}">ดู</button>' in html
    assert "data-pay-acct=" not in html
    assert "data-cancel-pay=" in html
    assert "/vouchers/cancel" in html
    assert "กรุณาระบุเหตุผลการยกเลิก" in html


class _FakeStorage:
    """Storage bucket that counts list calls and can cap its page size."""

    def __init__(self, folders, *, cap=1000, error=None):
        self.entries = [{"name": name, "id": None} for name in folders]
        self.cap = cap
        self.error = error
        self.calls = []

    @property
    def storage(self):
        return self

    def from_(self, _bucket):
        return self

    def list(self, path=None, options=None):
        self.calls.append((path, options))
        if self.error:
            raise self.error
        start = options["offset"]
        return self.entries[start : start + min(options["limit"], self.cap)]


def _voucher_row(voucno, day, *, acctno="7BNT", bill_month=None, remark=""):
    return {
        "acctno": acctno,
        "acctname": "บริษัท ทดสอบ",
        "noteno": f"N-{voucno}",
        "voucno": voucno,
        "VOUCDATE": day,
        "NETAMT": 100.0,
        "reminder": {"bill_month": bill_month, "remark": remark, "remark_extra": ""},
    }


def _get_vouchered(rows, storage, chkno_by_voucno=None, **params):
    from app.pay_notes_app import app

    methods_read = []

    def attach(_site, batch):
        methods_read.append([r["voucno"] for r in batch])
        for row in batch:
            row["chkno"] = (chkno_by_voucno or {}).get(row["voucno"], "โอน")
            row["settle_method"] = infer_settle_method(row["chkno"])

    with (
        patch("app.routers.pay_notes._require_api", return_value=(None, None)),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=storage),
        patch("app.routers.pay_notes.list_board_reminders", return_value=[]),
        patch("app.routers.pay_notes.list_vouchered_notes", return_value=[dict(r) for r in rows]),
        patch("app.routers.pay_notes.attach_voucher_payment", side_effect=attach),
    ):
        res = TestClient(app).get("/pay-notes/api/vouchered", params=params)
    return res, methods_read


def test_vouchered_board_checks_proof_in_one_batch_and_pages():
    """No per-voucher Storage call; a new payment must be on page 1, not the last page."""
    rows = [_voucher_row(f"P6911-{i:03d}", "2026-11-23") for i in range(1, 41)] + [
        _voucher_row("P6912-060", "2026-12-26", acctno="7ORB"),
        _voucher_row("P6912-061", "2026-12-26", acctno="7SSY"),
    ]
    storage = _FakeStorage([f"P6911-{i:03d}" for i in range(1, 21)])
    res, methods_read = _get_vouchered(rows, storage, proof="awaiting", page_size=10)
    assert res.status_code == 200
    body = res.json()
    assert (body["total"], body["total_all"], body["page"], body["pages"]) == (22, 22, 1, 3)
    vouchers = [r["voucno"] for r in body["items"]]
    assert vouchers[:3] == ["P6912-061", "P6912-060", "P6911-040"]
    assert len(vouchers) == 10
    assert {r["stage"] for r in body["items"]} == {"await_proof"}
    # One listing plus the empty page that ends it, whatever the voucher count.
    assert len(storage.calls) == 2
    # BPDET is read for the visible page only.
    assert methods_read == [vouchers]

    done, _ = _get_vouchered(rows, storage, proof="done", page=99, page_size=10)
    body = done.json()
    assert (body["total"], body["page"], body["pages"]) == (20, 2, 2)
    assert {r["stage"] for r in body["items"]} == {"voucher"}
    assert all(r["has_proof"] for r in body["items"])


def test_vouchered_board_search_and_filters_run_on_the_server():
    rows = [
        _voucher_row("P6910-001", "2026-10-05", acctno="7ORB", bill_month="2026-09-01"),
        _voucher_row("P6911-001", "2026-11-05", acctno="7SSY", remark="ค่าอะไหล่ด่วน"),
        _voucher_row("P6912-001", "2026-12-05", acctno="7SSY", bill_month="2026-11-01"),
    ]
    storage = _FakeStorage([r["voucno"] for r in rows])

    def found(**params):
        res, _ = _get_vouchered(rows, storage, {"P6911-001": "00123"}, proof="done", **params)
        assert res.json()["total_all"] == 3
        return [r["voucno"] for r in res.json()["items"]]

    assert found(q=" 7orb ") == ["P6910-001"]
    assert found(q="อะไหล่ด่วน") == ["P6911-001"]
    assert found(q="9/2026") == ["P6910-001"]
    assert found(q="ไม่มี") == []
    assert found(bill_month="2026-11") == ["P6912-001"]
    assert found(date_from="2026-11-05", date_to="2026-11-30") == ["P6911-001"]
    assert found(method="cheque") == ["P6911-001"]
    assert found(method="transfer") == ["P6912-001", "P6910-001"]


def test_vouchered_board_reports_storage_failure_instead_of_awaiting():
    """A failed proof lookup must not make paid vouchers look like they await proof."""
    storage = _FakeStorage([], error=RuntimeError("storage down"))
    res, _ = _get_vouchered([_voucher_row("P6911-001", "2026-11-23")], storage, proof="awaiting")
    assert res.status_code == 502
    assert "storage down" in res.json()["error"]


def test_list_payment_proof_prefixes_reads_every_page():
    storage = _FakeStorage([f"P6911-{i:03d}" for i in range(250)], cap=100)
    storage.entries.append({"name": "loose.jpg", "id": "file-id"})
    prefixes = list_payment_proof_prefixes(storage)
    assert len(prefixes) == 250
    assert payment_image_prefix("P6911-249") in prefixes


def test_list_vouchered_notes_stays_under_sql_parameter_limit(monkeypatch):
    from src.pay_notes import parts9

    param_counts = []

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def execute(self, _sql, params):
            param_counts.append(len(params))
            n = len([k for k in params if k.startswith("a")])
            rows = [
                {"acctno": params[f"a{i}"], "noteno": params[f"n{i}"], "voucno": params[f"n{i}"], "VOUCDATE": None}
                for i in range(n)
            ]
            result = MagicMock()
            result.mappings.return_value.all.return_value = rows
            return result

    engine = MagicMock()
    engine.connect.side_effect = Conn
    monkeypatch.setattr(parts9, "get_site_engine", lambda _site: engine)
    reminders = [{"acctno": "7BNT", "noteno": f"N{i}"} for i in range(2500)]
    rows = parts9.list_vouchered_notes("HQ", reminders, with_payment=False)
    assert len(rows) == 2500
    assert max(param_counts) <= 2100


class _FakeReminders:
    """PostgREST reminder table that truncates silently at ``cap`` rows, like production."""

    def __init__(self, rows, *, cap=1000):
        self.rows = rows
        self.cap = cap
        self.calls = 0

    def schema(self, _name):
        return self

    def from_(self, _name):
        self._acctnos, self._order, self._range = None, [], (0, self.cap - 1)
        return self

    def select(self, _columns):
        return self

    def in_(self, column, values):
        assert column == "acctno"
        self._acctnos = set(values)
        return self

    def order(self, column, **_kw):
        self._order.append(column)
        return self

    def range(self, start, end):
        self._range = (start, end)
        return self

    def execute(self):
        self.calls += 1
        rows = [r for r in self.rows if self._acctnos is None or r["acctno"] in self._acctnos]
        rows.sort(key=lambda r: tuple(r[c] for c in self._order))
        start, end = self._range
        return MagicMock(data=rows[start : min(end + 1, start + self.cap)])


def _fake_pvmas(monkeypatch, open_rows):
    from src.pay_notes import parts9

    param_counts = []

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def execute(self, _sql, params=None):
            param_counts.append(len(params or {}))
            result = MagicMock()
            result.mappings.return_value.all.return_value = open_rows
            return result

    engine = MagicMock()
    engine.connect.side_effect = Conn
    monkeypatch.setattr(parts9, "get_site_engine", lambda _site: engine)
    return param_counts


def test_pending_board_keeps_every_note_when_history_passes_the_row_caps(monkeypatch):
    """Paid history must never push open notes off รอชำระ (1000-row / 2100-parameter caps)."""
    from app.pay_notes_app import app

    reminders = [
        {
            "acctno": "7BNT",
            "noteno": f"N{i:05d}",
            "due_date": f"{2026 + i // 1000}-01-01",
            "discount_amount": 5,
            "vendor_bank": {"bank_name": "KBANK"},
        }
        for i in range(2500)
    ]
    # Open notes spread over all batches, plus a legacy KSS note this service never created.
    open_notes = [
        {"acctno": "7BNT", "acctname": "x", "noteno": n, "BILLAMT": 100, "NOTEDATE": None, "VOUCNO": ""}
        for n in ("N02499", "N00000", "N01500", "LEGACY")
    ]
    param_counts = _fake_pvmas(monkeypatch, open_notes)
    table = _FakeReminders(reminders)
    with (
        patch("app.routers.pay_notes._require_api", return_value=(None, None)),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=table),
    ):
        res = TestClient(app).get("/pay-notes/api/pending")
    assert res.status_code == 200
    body = res.json()
    assert [r["noteno"] for r in body] == ["N00000", "N01500", "N02499"]
    assert {r["stage"] for r in body} == {"pending"}
    assert body[0]["reminder"]["vendor_bank"] == {"bank_name": "KBANK"}
    assert param_counts == [0]


def test_vendor_notes_read_one_vendor_and_check_proof_in_one_batch():
    from app.pay_notes_app import app

    table = _FakeReminders(
        [{"acctno": "7ORB", "noteno": f"A{i}", "due_date": "2026-12-01"} for i in range(3)]
        + [{"acctno": "7SSY", "noteno": f"B{i}", "due_date": "2026-12-01"} for i in range(1500)]
    )
    storage = _FakeStorage(["P1"])

    client = MagicMock(schema=table.schema, storage=storage)
    seen = []

    def vouchered(_site, reminders):
        seen.extend(r["noteno"] for r in reminders)
        return [
            {"acctno": "7ORB", "noteno": "A0", "voucno": "P1", "reminder": {"due_date": "2026-12-01"}},
            {"acctno": "7ORB", "noteno": "A1", "voucno": "P2", "reminder": {"due_date": "2026-12-02"}},
        ]

    def get():
        with (
            patch("app.routers.pay_notes._require_api", return_value=(None, None)),
            patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=client),
            patch("app.routers.pay_notes.list_pending_notes", return_value=[]),
            patch("app.routers.pay_notes.list_vouchered_notes", side_effect=vouchered),
        ):
            return TestClient(app).get("/pay-notes/api/notes", params={"acctno": "7ORB"})

    res = get()
    assert res.status_code == 200
    assert seen == ["A0", "A1", "A2"]
    assert [(r["noteno"], r["stage"]) for r in res.json()] == [("A0", "voucher"), ("A1", "await_proof")]
    # One listing plus the empty page that ends it, whatever the voucher count.
    assert len(storage.calls) == 2

    storage.error = RuntimeError("storage down")
    assert get().status_code == 502


def test_list_reminders_with_no_vendors_reads_nothing():
    from src.pay_notes.db import list_reminders

    table = _FakeReminders([{"acctno": "7ORB", "noteno": "A"}])
    assert list_reminders(table, acctnos=["", " "]) == []
    assert table.calls == 0
    assert len(list_reminders(table)) == 1


def test_proof_upload_finds_voucher_that_is_not_on_the_visible_page():
    import json
    import shutil
    import subprocess

    node = shutil.which("node")
    assert node, "node is required to check the proof upload flow"
    html = page(user_name="x", site="HQ", write_enabled=True)
    flow = html[html.index("function applyDetailProof") : html.index("async function deleteProofImage")]
    program = (
        "const log = [];\n"
        "const MAX_FILE_BYTES = 10, AI_ENABLED = false;\n"
        "let awaitProofRows = [], voucherRows = [];\n"
        "let detailRow = {acctno: '7ORB', noteno: 'N1', voucno: 'P1', stage: 'await_proof', has_proof: false};\n"
        "globalThis.FormData = class { append() {} };\n"
        "const fetch = async () => ({ok: true, json: async () => ({})});\n"
        "const api = async (path) => { log.push(path); return [{path: 'slip.jpg'}]; };\n"
        "const loadAwaitProof = async () => {}, loadVouchers = async () => {};\n"
        "const keyOf = r => r.acctno + '|' + r.noteno;\n"
        "const $ = () => ({close() {}});\n"
        "const showTab = name => log.push('tab:' + name);\n"
        "const openDetailByKey = (key, opts) => log.push([key, opts.voucher, opts.row.stage, opts.row.has_proof]);\n"
        f"{flow}\n"
        "uploadProofFiles([{name: 'slip.jpg', size: 1}]).then(() => console.log(JSON.stringify(log)));\n"
    )
    log = json.loads(subprocess.check_output([node, "-e", program], text=True))
    assert log == ["/images/payment?voucno=P1", "tab:voucher", ["7ORB|N1", True, "voucher", True]]


def test_workflow_meta():
    pending = _workflow_meta()
    assert pending["stage"] == "pending"
    assert pending["is_editable"] is True
    await_proof = _workflow_meta(voucno="KCPN6908-001", has_proof=False)
    assert await_proof["stage"] == "await_proof"
    assert await_proof["is_editable"] is False
    done = _workflow_meta(voucno="KCPN6908-001", has_proof=True)
    assert done["stage"] == "voucher"
    assert done["is_editable"] is False


def test_parse_kbiz_datetime():
    assert _parse_kbiz_datetime(None) is None
    assert _parse_kbiz_datetime("") is None
    assert _parse_kbiz_datetime("2026-08-28T14:30") == "2026-08-28T14:30:00+07:00"
    assert _parse_kbiz_datetime("2026-08-28") == "2026-08-28T00:00:00+07:00"


def test_ui_initials():
    assert initials("Alice Doe") == "AD"
    assert initials("peung") == "PE"
    assert initials("ทดสอบ") == "ทด"
    assert initials("") == "OP"


def test_normalize_note_pay_method():
    assert _normalize_note_pay_method(None) == "transfer"
    assert _normalize_note_pay_method("") == "transfer"
    assert _normalize_note_pay_method("CHEQUE") == "cheque"
    assert _normalize_note_pay_method("transfer") == "transfer"
    try:
        _normalize_note_pay_method("cash")
        raised = False
    except ValueError:
        raised = True
    assert raised


def test_api_create_note_stores_cheque_pay_method():
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    settings = PayNotesSettings(pay_notes_write_enabled=True)
    kss = {"acctno": "7GP", "noteno": "N-001", "billamt": 100.0, "billcnt": 1}
    rem = {"acctno": "7GP", "noteno": "N-001", "settle_method": "cheque"}
    with (
        patch("app.routers.pay_notes._require_api", return_value=(_pay_notes_ident(), None)),
        patch("app.routers.pay_notes._settings", return_value=settings),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=object()),
        patch("app.routers.pay_notes.get_vendor_bank", return_value={"acctno": "7GP", "bank_id": "b1"}),
        patch("app.routers.pay_notes.list_folder", return_value=[{"path": "x.jpg"}]),
        patch("app.routers.pay_notes.open_unvouchered_note_exists", return_value=False),
        patch("app.routers.pay_notes.create_pay_note", return_value=kss),
        patch("app.routers.pay_notes.insert_reminder", return_value=rem) as insert_m,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.post(
            "/pay-notes/api/notes",
            json={
                "acctno": "7GP",
                "acctname": "Vendor",
                "noteno": "N-001",
                "due_date": "2026-09-30",
                "bank_id": "b1",
                "billnos": ["B1"],
                "settle_method": "cheque",
            },
        )
    assert res.status_code == 200
    payload = insert_m.call_args[0][1]
    assert payload["settle_method"] == "cheque"
    assert "kbiz_datetime" not in payload


def test_api_create_note_rejects_cash_pay_method():
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    settings = PayNotesSettings(pay_notes_write_enabled=True)
    with (
        patch("app.routers.pay_notes._require_api", return_value=(_pay_notes_ident(), None)),
        patch("app.routers.pay_notes._settings", return_value=settings),
        patch("app.routers.pay_notes.create_pay_note") as create_m,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.post(
            "/pay-notes/api/notes",
            json={
                "acctno": "7GP",
                "acctname": "Vendor",
                "noteno": "N-001",
                "due_date": "2026-09-30",
                "bank_id": "b1",
                "billnos": ["B1"],
                "settle_method": "cash",
            },
        )
    assert res.status_code == 400
    assert res.json()["code"] == "validation"
    create_m.assert_not_called()


def test_api_update_note_patches_settle_method():
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    settings = PayNotesSettings(pay_notes_write_enabled=True)
    rem = {"acctno": "7GP", "noteno": "N-001", "settle_method": "transfer", "discount_mode": "amount", "discount_input": 0}
    with (
        patch("app.routers.pay_notes._require_api", return_value=(_pay_notes_ident(), None)),
        patch("app.routers.pay_notes._settings", return_value=settings),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=object()),
        patch("app.routers.pay_notes.get_reminder", return_value=rem),
        patch("app.routers.pay_notes.get_note_header", return_value={"acctno": "7GP", "noteno": "N-001", "voucno": "", "VOUCED": "N", "BILLAMT": 100}),
        patch("app.routers.pay_notes.update_pay_note", return_value={"acctno": "7GP", "noteno": "N-001", "billamt": 100}),
        patch("app.routers.pay_notes.get_vendor_bank", return_value={"acctno": "7GP", "bank_id": "b1"}),
        patch("app.routers.pay_notes.patch_reminder", return_value={**rem, "settle_method": "cheque"}) as patch_m,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.patch(
            "/pay-notes/api/notes",
            params={"acctno": "7GP", "noteno": "N-001"},
            json={"billnos": ["B1"], "bank_id": "b1", "settle_method": "cheque"},
        )
    assert res.status_code == 200
    assert patch_m.call_args[0][3]["settle_method"] == "cheque"
    assert patch_m.call_args[0][3]["kbiz_datetime"] is None


def test_infer_settle_method():
    assert infer_settle_method("โอน") == "transfer"
    assert infer_settle_method("") == "cash"
    assert infer_settle_method(None) == "cash"
    assert infer_settle_method("123456") == "cheque"


def test_create_pay_note_write_disabled():
    settings = PayNotesSettings(pay_notes_write_enabled=False)
    try:
        create_pay_note(
            settings=settings,
            acctno="7GP",
            acctname="Test Vendor",
            noteno="TEST-NOTE-001",
            billnos=["B1"],
        )
        raised = False
    except PayNoteWriteError as exc:
        raised = True
        assert exc.code == "write_disabled"
    assert raised


def test_noteno_max_length_validation_in_writer():
    settings = PayNotesSettings(pay_notes_write_enabled=True, pos_mssql_writer_username="x")
    try:
        create_pay_note(
            settings=settings,
            acctno="7GP",
            acctname="Test",
            noteno="X" * 16,
            billnos=["B1"],
        )
        raised = False
    except PayNoteWriteError as exc:
        raised = True
        assert exc.code == "validation"
    assert raised


def test_cancel_pay_note_write_disabled():
    settings = PayNotesSettings(pay_notes_write_enabled=False)
    try:
        from src.pay_notes.writer import cancel_unvouchered_pay_note

        cancel_unvouchered_pay_note(settings=settings, acctno="7GP", noteno="X")
        raised = False
    except PayNoteWriteError as exc:
        raised = True
        assert exc.code == "write_disabled"
    assert raised


def test_api_cancel_unpaid_note():
    from unittest.mock import MagicMock, patch

    from fastapi.testclient import TestClient
    from src.stock_check.auth import StockCheckIdentity

    ident = StockCheckIdentity(
        line_user_id="u1", display_name="Tester", branch="HQ", app="pay-notes"
    )
    header = {
        "acctno": "7GP",
        "acctname": "Vendor",
        "noteno": "N-001",
        "voucno": "",
        "VOUCED": "N",
        "BILLAMT": 100,
        "BILLCNT": 1,
    }
    images = [{"name": "a.jpg", "path": "public/pay_note/bill/7GP/N-001/a.jpg"}]
    with (
        patch("app.routers.pay_notes._require_api", return_value=(ident, None)),
        patch("app.routers.pay_notes.get_note_header", return_value=header),
        patch("app.routers.pay_notes.get_reminder", return_value={"acctno": "7GP", "noteno": "N-001"}),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=MagicMock()),
        patch(
            "app.routers.pay_notes.cancel_unvouchered_pay_note",
            return_value={"acctno": "7GP", "noteno": "N-001", "canceled": True},
        ) as cancel_m,
        patch("app.routers.pay_notes.delete_reminder", return_value=True) as del_rem,
        patch("app.routers.pay_notes.list_folder", return_value=images),
        patch("app.routers.pay_notes.remove_paths", return_value=[images[0]["path"]]) as rem_paths,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.delete("/pay-notes/api/notes", params={"acctno": "7GP", "noteno": "N-001"})
    assert res.status_code == 200
    body = res.json()
    assert body["canceled"] is True
    assert body["reminder_deleted"] is True
    assert body["images_removed"] == 1
    cancel_m.assert_called_once()
    del_rem.assert_called_once()
    rem_paths.assert_called_once()


def test_api_cancel_rejects_vouchered_note():
    from unittest.mock import MagicMock, patch

    from fastapi.testclient import TestClient
    from src.stock_check.auth import StockCheckIdentity

    ident = StockCheckIdentity(
        line_user_id="u1", display_name="Tester", branch="HQ", app="pay-notes"
    )
    header = {
        "acctno": "7GP",
        "noteno": "N-001",
        "voucno": "KCPN6908-001",
        "VOUCED": "Y",
    }
    with (
        patch("app.routers.pay_notes._require_api", return_value=(ident, None)),
        patch("app.routers.pay_notes.get_note_header", return_value=header),
        patch("app.routers.pay_notes.get_reminder", return_value={"acctno": "7GP", "noteno": "N-001"}),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=MagicMock()),
        patch("app.routers.pay_notes.cancel_unvouchered_pay_note") as cancel_m,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.delete("/pay-notes/api/notes", params={"acctno": "7GP", "noteno": "N-001"})
    assert res.status_code == 409
    assert res.json()["code"] == "already_vouchered"
    cancel_m.assert_not_called()


def test_api_cancel_orphan_reminder_only():
    from unittest.mock import MagicMock, patch

    from fastapi.testclient import TestClient
    from src.stock_check.auth import StockCheckIdentity

    ident = StockCheckIdentity(
        line_user_id="u1", display_name="Tester", branch="HQ", app="pay-notes"
    )
    with (
        patch("app.routers.pay_notes._require_api", return_value=(ident, None)),
        patch("app.routers.pay_notes.get_note_header", return_value=None),
        patch("app.routers.pay_notes.get_reminder", return_value={"acctno": "7GP", "noteno": "N-001"}),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=MagicMock()),
        patch("app.routers.pay_notes.cancel_unvouchered_pay_note") as cancel_m,
        patch("app.routers.pay_notes.delete_reminder", return_value=True),
        patch("app.routers.pay_notes.list_folder", return_value=[]),
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.delete("/pay-notes/api/notes", params={"acctno": "7GP", "noteno": "N-001"})
    assert res.status_code == 200
    assert res.json()["canceled"] is True
    assert res.json()["reminder_deleted"] is True
    cancel_m.assert_not_called()


def test_cancel_awaiting_proof_payment_write_disabled():
    settings = PayNotesSettings(pay_notes_write_enabled=False)
    try:
        from src.pay_notes.writer import cancel_awaiting_proof_payment

        cancel_awaiting_proof_payment(settings=settings, acctno="7GP", noteno="X")
        raised = False
    except PayNoteWriteError as exc:
        raised = True
        assert exc.code == "write_disabled"
    assert raised


def test_api_cancel_voucher_requires_reason():
    from unittest.mock import MagicMock, patch

    from fastapi.testclient import TestClient
    from src.stock_check.auth import StockCheckIdentity

    ident = StockCheckIdentity(
        line_user_id="u1", display_name="Tester", branch="HQ", app="pay-notes"
    )
    with patch("app.routers.pay_notes._require_api", return_value=(ident, None)):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.post(
            "/pay-notes/api/vouchers/cancel",
            json={"acctno": "7GP", "noteno": "N-001", "reason": "  "},
        )
    assert res.status_code == 400
    assert res.json()["code"] == "reason_required"


def test_api_cancel_voucher_success_returns_to_pending():
    from unittest.mock import MagicMock, patch

    from fastapi.testclient import TestClient
    from src.stock_check.auth import StockCheckIdentity

    ident = StockCheckIdentity(
        line_user_id="u1", display_name="Tester", branch="HQ", app="pay-notes"
    )
    header = {
        "acctno": "7GP",
        "noteno": "N-001",
        "voucno": "KCPN6908-001",
        "VOUCED": "Y",
        "BILLAMT": 1000,
    }
    rem = {
        "acctno": "7GP",
        "noteno": "N-001",
        "settle_method": "transfer",
        "pay_bank": "ktb_44244",
    }
    kss = {
        "acctno": "7GP",
        "noteno": "N-001",
        "voucno": "KCPN6908-001",
        "voucdate": "2026-08-30",
        "billamt": 1000.0,
        "discount": 0.0,
        "netamt": 1000.0,
        "bpdet_canceled": 1,
        "canceled": True,
    }
    history = {
        "id": "h1",
        "acctno": "7GP",
        "noteno": "N-001",
        "voucno": "KCPN6908-001",
        "reason": "โอนไม่สำเร็จ",
    }
    patched_rem = {**rem, "pay_bank": None}
    with (
        patch("app.routers.pay_notes._require_api", return_value=(ident, None)),
        patch("app.routers.pay_notes.get_reminder", return_value=rem),
        patch("app.routers.pay_notes.get_note_header", return_value=header),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=MagicMock()),
        patch("app.routers.pay_notes.list_folder", return_value=[]),
        patch(
            "app.routers.pay_notes.cancel_awaiting_proof_payment",
            return_value=kss,
        ) as cancel_m,
        patch("app.routers.pay_notes.insert_payment_cancel", return_value=history) as hist_m,
        patch("app.routers.pay_notes.patch_reminder", return_value=patched_rem) as patch_m,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.post(
            "/pay-notes/api/vouchers/cancel",
            json={"acctno": "7GP", "noteno": "N-001", "reason": "โอนไม่สำเร็จ"},
        )
    assert res.status_code == 200
    body = res.json()
    assert body["canceled"] is True
    assert body["stage"] == "pending"
    assert body["is_editable"] is True
    assert body["voucno"] == "KCPN6908-001"
    assert body["history"]["reason"] == "โอนไม่สำเร็จ"
    cancel_m.assert_called_once()
    hist_m.assert_called_once()
    assert hist_m.call_args.args[1]["reason"] == "โอนไม่สำเร็จ"
    patch_m.assert_called_once()


def test_api_cancel_voucher_rejects_when_proof_attached():
    from unittest.mock import MagicMock, patch

    from fastapi.testclient import TestClient
    from src.stock_check.auth import StockCheckIdentity

    ident = StockCheckIdentity(
        line_user_id="u1", display_name="Tester", branch="HQ", app="pay-notes"
    )
    header = {
        "acctno": "7GP",
        "noteno": "N-001",
        "voucno": "KCPN6908-001",
        "VOUCED": "Y",
    }
    with (
        patch("app.routers.pay_notes._require_api", return_value=(ident, None)),
        patch("app.routers.pay_notes.get_reminder", return_value={"acctno": "7GP", "noteno": "N-001"}),
        patch("app.routers.pay_notes.get_note_header", return_value=header),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=MagicMock()),
        patch(
            "app.routers.pay_notes.list_folder",
            return_value=[{"path": "public/pay_note/payment/KCPN6908-001/slip.jpg"}],
        ),
        patch("app.routers.pay_notes.cancel_awaiting_proof_payment") as cancel_m,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.post(
            "/pay-notes/api/vouchers/cancel",
            json={"acctno": "7GP", "noteno": "N-001", "reason": "โอนไม่สำเร็จ"},
        )
    assert res.status_code == 409
    assert res.json()["code"] == "has_proof"
    cancel_m.assert_not_called()


def test_api_cancel_voucher_rejects_unvouchered_note():
    from unittest.mock import MagicMock, patch

    from fastapi.testclient import TestClient
    from src.stock_check.auth import StockCheckIdentity

    ident = StockCheckIdentity(
        line_user_id="u1", display_name="Tester", branch="HQ", app="pay-notes"
    )
    header = {
        "acctno": "7GP",
        "noteno": "N-001",
        "voucno": "",
        "VOUCED": "N",
    }
    with (
        patch("app.routers.pay_notes._require_api", return_value=(ident, None)),
        patch("app.routers.pay_notes.get_reminder", return_value={"acctno": "7GP", "noteno": "N-001"}),
        patch("app.routers.pay_notes.get_note_header", return_value=header),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=MagicMock()),
        patch("app.routers.pay_notes.cancel_awaiting_proof_payment") as cancel_m,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.post(
            "/pay-notes/api/vouchers/cancel",
            json={"acctno": "7GP", "noteno": "N-001", "reason": "โอนไม่สำเร็จ"},
        )
    assert res.status_code == 409
    assert res.json()["code"] == "not_vouchered"
    cancel_m.assert_not_called()


def test_baht_text_matches_voucher_sample():
    assert baht_text(18454.25) == "หนึ่งหมื่นแปดพันสี่ร้อยห้าสิบสี่บาทยี่สิบห้าสตางค์"
    assert baht_text(1) == "หนึ่งบาทถ้วน"
    assert baht_text(21) == "ยี่สิบเอ็ดบาทถ้วน"
    assert baht_text(11) == "สิบเอ็ดบาทถ้วน"
    assert baht_text(0.25) == "ยี่สิบห้าสตางค์"
    assert baht_text(0) == "ศูนย์บาทถ้วน"
    assert baht_text(1000000) == "หนึ่งล้านบาทถ้วน"


def test_attach_pidet_lines_groups_by_billno():
    bills = [{"BILLNO": "IV1", "AFTERTAX": 100.0}, {"BILLNO": "IV2", "AFTERTAX": 50.0}]
    lines = [
        {"BILLNO": "IV1", "QTY": 2, "PRICE": 40, "AMOUNT": 80, "DETAIL": "A"},
        {"BILLNO": "IV1", "QTY": 1, "PRICE": 20, "AMOUNT": 20, "DETAIL": "B"},
        {"BILLNO": "IV2", "QTY": 1, "PRICE": 50, "AMOUNT": 50, "DETAIL": "C"},
    ]
    out = attach_pidet_lines(bills, lines)
    assert [len(b["lines"]) for b in out] == [2, 1]
    assert out[0]["lines"][0]["DETAIL"] == "A"
    assert out[1]["lines"][0]["DETAIL"] == "C"


def test_note_totals_uses_reminder_discount_before_voucher():
    totals = _note_totals({"BILLAMT": 19025, "BILLCNT": 6}, {"discount_amount": 570.75})
    assert totals["billamt"] == 19025
    assert totals["discount"] == 570.75
    assert totals["netamt"] == 18454.25
    assert totals["net_text"] == "หนึ่งหมื่นแปดพันสี่ร้อยห้าสิบสี่บาทยี่สิบห้าสตางค์"


def test_resolve_discount_allows_negative_amount():
    mode, raw, amount = _resolve_discount(1000.0, "amount", -0.01)
    assert mode == "amount"
    assert raw == -0.01
    assert amount == -0.01


def test_resolve_discount_allows_negative_percent():
    mode, raw, amount = _resolve_discount(1000.0, "percent", -1.0)
    assert mode == "percent"
    assert raw == -1.0
    assert amount == -10.0


def test_api_create_voucher_allows_negative_discount():
    """Surcharge (discount -0.01) must record when CHKAMT matches bill + surcharge."""
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    settings = PayNotesSettings(pay_notes_write_enabled=True)
    created = {
        "acctno": "7LK",
        "noteno": "BI260600041",
        "voucno": "P6909-001",
        "billamt": 57840.66,
        "discount": -0.01,
        "netamt": 57840.67,
    }
    with (
        patch("app.routers.pay_notes._require_api", return_value=(_pay_notes_ident(), None)),
        patch("app.routers.pay_notes._settings", return_value=settings),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=object()),
        patch(
            "app.routers.pay_notes.get_reminder",
            return_value={"bank_id": "b1", "discount_amount": -0.01, "settle_method": "transfer"},
        ),
        patch("app.routers.pay_notes.get_vendor_bank", return_value={"bank_id": "b1", "acctno": "7LK"}),
        patch(
            "app.routers.pay_notes.get_note_header",
            return_value={"BILLAMT": 57840.66, "acctno": "7LK", "noteno": "BI260600041"},
        ),
        patch("app.routers.pay_notes.create_voucher", return_value=created) as create_m,
        patch("app.routers.pay_notes.patch_reminder", return_value={"discount_amount": -0.01}),
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.post(
            "/pay-notes/api/vouchers",
            json={
                "acctno": "7LK",
                "noteno": "BI260600041",
                "settle_method": "transfer",
                "chkamt": 57840.67,
                "chkdate": "2026-09-24",
                "pay_bank": "kbank_72355",
            },
        )
    assert res.status_code == 200, res.text
    assert create_m.call_args.kwargs["discount"] == -0.01
    lines = create_m.call_args.kwargs["bpdet_lines"]
    assert lines and lines[0]["chkamt"] == 57840.67
    assert lines[0]["acctno"] == "2101.5"
    assert res.json()["voucno"] == "P6909-001"


def test_api_create_voucher_rejects_discount_above_bill():
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    settings = PayNotesSettings(pay_notes_write_enabled=True)
    with (
        patch("app.routers.pay_notes._require_api", return_value=(_pay_notes_ident(), None)),
        patch("app.routers.pay_notes._settings", return_value=settings),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=object()),
        patch(
            "app.routers.pay_notes.get_reminder",
            return_value={"bank_id": "b1", "discount_amount": 100},
        ),
        patch("app.routers.pay_notes.get_vendor_bank", return_value={"bank_id": "b1"}),
        patch("app.routers.pay_notes.get_note_header", return_value={"BILLAMT": 50}),
        patch("app.routers.pay_notes.create_voucher") as create_m,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.post(
            "/pay-notes/api/vouchers",
            json={"acctno": "7LK", "noteno": "BI260600041", "chkamt": 1},
        )
    assert res.status_code == 400
    assert res.json()["error"] == "stored discount invalid"
    create_m.assert_not_called()


def test_note_totals_prefers_voucher_net():
    totals = _note_totals(
        {"BILLAMT": 100, "DISCOUNT": 10, "NETAMT": 90, "voucno": "KCPN6908-001", "BILLCNT": 1},
        {"discount_amount": 10},
    )
    assert totals["netamt"] == 90
    assert totals["net_text"] == "เก้าสิบบาทถ้วน"


def test_note_detail_api_includes_pidet_lines():
    from unittest.mock import MagicMock, patch

    from fastapi.testclient import TestClient
    from src.stock_check.auth import StockCheckIdentity

    ident = StockCheckIdentity(
        line_user_id="u1", display_name="Tester", branch="HQ", app="pay-notes"
    )
    header = {
        "acctno": "BRC",
        "acctname": "บ.ไอซีนคลัช",
        "noteno": "N-001",
        "voucno": "KCPN6908-046",
        "VOUCDATE": "2026-08-28",
        "BILLAMT": 19025,
        "DISCOUNT": 570.75,
        "NETAMT": 18454.25,
        "BILLCNT": 1,
    }
    bills = [
        {
            "BILLNO": "IV69080102",
            "BILLDATE": "2026-08-01",
            "AFTERTAX": 1900.0,
            "REMARKS": "",
            "lines": [
                {
                    "BILLNO": "IV69080102",
                    "BCODE": "CL-01",
                    "DETAIL": "คลัช",
                    "QTY": 2,
                    "UI": "ชิ้น",
                    "PRICE": 800.0,
                    "AMOUNT": 1600.0,
                    "LINE": 1,
                }
            ],
        }
    ]
    payments = [
        {
            "CHKNO": "โอน",
            "CHKDATE": "2026-08-28",
            "CHKAMT": 18454.25,
            "BANKNAME": "ไทยพาณิชย์ # 420-0-24341-0",
            "settle_method": "transfer",
        }
    ]

    with (
        patch("app.routers.pay_notes._require_api", return_value=(ident, None)),
        patch("app.routers.pay_notes.get_note_header", return_value=header),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=MagicMock()),
        patch("app.routers.pay_notes.list_folder", return_value=[]),
        patch("app.routers.pay_notes.list_vendor_banks", return_value=[]),
        patch("app.routers.pay_notes.get_reminder", return_value={"discount_amount": 570.75, "due_date": "2026-09-30"}),
        patch("app.routers.pay_notes.get_vendor_bank", return_value=None),
        patch("app.routers.pay_notes.list_note_bills_with_lines", return_value=bills),
        patch("app.routers.pay_notes.list_voucher_payments", return_value=payments),
        patch("app.routers.pay_notes.get_pay_notes_settings") as settings_m,
    ):
        settings_m.return_value.site = "HQ"
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.get("/pay-notes/api/notes?acctno=BRC&noteno=N-001")
    assert res.status_code == 200
    body = res.json()
    assert body["bills"][0]["lines"][0]["QTY"] == 2
    assert body["bills"][0]["lines"][0]["PRICE"] == 800.0
    assert body["payments"][0]["CHKNO"] == "โอน"
    assert body["totals"]["netamt"] == 18454.25
    assert body["totals"]["net_text"] == "หนึ่งหมื่นแปดพันสี่ร้อยห้าสิบสี่บาทยี่สิบห้าสตางค์"


def test_page_has_ai_create_mode_elements():
    html = page(user_name="Test", site="HQ", write_enabled=True, ai_enabled=True)
    assert "createModeToggle" in html
    assert "btnModeAssist" in html
    assert "wizardNav" in html
    assert "dropScan" in html
    assert "หลายหน้าจะอ่านทีละหน้าแล้วรวมรายการ" in html
    assert "aiLineMatch" in html
    assert "billMatchAck" in html
    assert "detProofVerify" in html
    assert "proofMismatchAck" in html
    assert "AI_ENABLED = true" in html


def test_page_ai_disabled_hides_flag():
    html = page(user_name="Test", site="HQ", write_enabled=True, ai_enabled=False)
    assert "AI_ENABLED = false" in html


def test_scan_bills_requires_acctno():
    from io import BytesIO
    from unittest.mock import patch

    from fastapi.testclient import TestClient
    from src.stock_check.auth import StockCheckIdentity

    ident = StockCheckIdentity(
        line_user_id="u1", display_name="Tester", branch="HQ", app="pay-notes"
    )
    settings = PayNotesSettings(pay_notes_ai_enabled=True)
    with (
        patch("app.routers.pay_notes._require_api", return_value=(ident, None)),
        patch("app.routers.pay_notes._settings", return_value=settings),
        patch("app.routers.pay_notes._ai_settings_ok") as ai_ok,
    ):
        ai_ok.return_value = (settings, None)
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.post(
            "/pay-notes/api/ai/scan-bills",
            data={"acctno": ""},
            files=[("files", ("x.jpg", BytesIO(b"fake"), "image/jpeg"))],
        )
    assert res.status_code in (400, 422)


def test_scan_bills_multiple_files_mock():
    from io import BytesIO
    from unittest.mock import patch

    from fastapi.testclient import TestClient
    from src.stock_check.auth import StockCheckIdentity

    ident = StockCheckIdentity(
        line_user_id="u1", display_name="Tester", branch="HQ", app="pay-notes"
    )
    settings = PayNotesSettings(pay_notes_ai_enabled=True)
    extracted = {
        "lines": [{"billno": "A1", "amount": 100.0}],
        "total_amount": 100.0,
        "warnings": [],
        "usage": {"input_tokens": 120, "output_tokens": 30, "total_tokens": 150},
    }
    with (
        patch("app.routers.pay_notes._require_api", return_value=(ident, None)),
        patch("app.routers.pay_notes._settings", return_value=settings),
        patch("app.routers.pay_notes._ai_settings_ok", return_value=(settings, None)),
        patch("app.routers.pay_notes.list_pickable_bills", return_value=[{"BILLNO": "A1", "AFTERTAX": 100.0}]),
        patch("app.routers.pay_notes.extract_bill_lines_from_images", return_value=extracted),
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.post(
            "/pay-notes/api/ai/scan-bills",
            data={"acctno": "BRC"},
            files=[
                ("files", ("a.jpg", BytesIO(b"fake1"), "image/jpeg")),
                ("files", ("b.jpg", BytesIO(b"fake2"), "image/jpeg")),
            ],
        )
    assert res.status_code == 200
    body = res.json()
    assert body["image_count"] == 2
    assert body["usage"]["total_tokens"] == 150
    assert body["auto_selected_billnos"] == ["A1"]


def test_verify_payment_api_mock():
    from io import BytesIO
    from unittest.mock import MagicMock, patch

    from fastapi.testclient import TestClient
    from src.stock_check.auth import StockCheckIdentity

    ident = StockCheckIdentity(
        line_user_id="u1", display_name="Tester", branch="HQ", app="pay-notes"
    )
    settings = PayNotesSettings(pay_notes_ai_enabled=True)
    header = {
        "acctno": "BRC",
        "noteno": "N-001",
        "BILLAMT": 1000,
        "NETAMT": 900,
        "voucno": "KCPN6908-001",
    }
    verify_payload = {
        "extracted_amount": 800.0,
        "expected_amount": 900.0,
        "difference": -100.0,
        "match": False,
        "confidence": "high",
        "transfer_date": "",
        "reference": "",
        "warnings": [],
    }
    with (
        patch("app.routers.pay_notes._require_api", return_value=(ident, None)),
        patch("app.routers.pay_notes._settings", return_value=settings),
        patch("app.routers.pay_notes._ai_settings_ok", return_value=(settings, None)),
        patch("app.routers.pay_notes.get_note_by_voucno", return_value=header),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=MagicMock()),
        patch("app.routers.pay_notes.get_reminder", return_value={"discount_amount": 100}),
        patch("app.routers.pay_notes.verify_payment_from_image", return_value=verify_payload),
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.post(
            "/pay-notes/api/ai/verify-payment",
            data={"voucno": "KCPN6908-001"},
            files={"file": ("slip.jpg", BytesIO(b"fake"), "image/jpeg")},
        )
    assert res.status_code == 200
    body = res.json()
    assert body["match"] is False
    assert body["expected_amount"] == 900.0


def test_delete_payment_image_rejects_last_image():
    from unittest.mock import MagicMock, patch
    from fastapi.testclient import TestClient

    ident = MagicMock()
    only = [
        {
            "name": "slip.jpg",
            "path": "public/pay_note/payment/KCPN6908-001/slip.jpg",
            "url": "http://x/slip.jpg",
        }
    ]
    with (
        patch("app.routers.pay_notes._require_api", return_value=(ident, None)),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=MagicMock()),
        patch("app.routers.pay_notes.list_folder", return_value=only),
        patch("app.routers.pay_notes.remove_paths") as rem,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.delete(
            "/pay-notes/api/images/payment",
            params={
                "voucno": "KCPN6908-001",
                "path": "public/pay_note/payment/KCPN6908-001/slip.jpg",
            },
        )
    assert res.status_code == 400
    assert res.json()["code"] == "last_image"
    rem.assert_not_called()


def test_delete_payment_image_allows_when_more_remain():
    from unittest.mock import MagicMock, patch
    from fastapi.testclient import TestClient

    ident = MagicMock()
    two = [
        {
            "name": "a.jpg",
            "path": "public/pay_note/payment/KCPN6908-001/a.jpg",
            "url": "http://x/a.jpg",
        },
        {
            "name": "b.jpg",
            "path": "public/pay_note/payment/KCPN6908-001/b.jpg",
            "url": "http://x/b.jpg",
        },
    ]
    remaining = [two[1]]
    with (
        patch("app.routers.pay_notes._require_api", return_value=(ident, None)),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=MagicMock()),
        patch("app.routers.pay_notes.list_folder", side_effect=[two, remaining]),
        patch("app.routers.pay_notes.remove_paths", return_value=["public/pay_note/payment/KCPN6908-001/a.jpg"]) as rem,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.delete(
            "/pay-notes/api/images/payment",
            params={
                "voucno": "KCPN6908-001",
                "path": "public/pay_note/payment/KCPN6908-001/a.jpg",
            },
        )
    assert res.status_code == 200
    body = res.json()
    assert body["deleted"].endswith("/a.jpg")
    assert body["has_proof"] is True
    rem.assert_called_once()


def test_delete_bill_image_allows_last_image():
    from unittest.mock import MagicMock, patch
    from fastapi.testclient import TestClient

    ident = MagicMock()
    only = [
        {
            "name": "wrong.jpg",
            "path": "public/pay_note/bill/7GP/N-001/wrong.jpg",
            "url": "http://x/wrong.jpg",
        }
    ]
    with (
        patch("app.routers.pay_notes._require_api", return_value=(ident, None)),
        patch("app.routers.pay_notes._settings", return_value=MagicMock(site="HQ")),
        patch(
            "app.routers.pay_notes.get_note_header",
            return_value={"acctno": "7GP", "noteno": "N-001", "voucno": "", "VOUCED": "N"},
        ),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=MagicMock()),
        patch("app.routers.pay_notes.list_folder", side_effect=[only, []]),
        patch(
            "app.routers.pay_notes.remove_paths",
            return_value=["public/pay_note/bill/7GP/N-001/wrong.jpg"],
        ) as rem,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.delete(
            "/pay-notes/api/images/bill",
            params={
                "acctno": "7GP",
                "noteno": "N-001",
                "path": "public/pay_note/bill/7GP/N-001/wrong.jpg",
            },
        )
    assert res.status_code == 200
    body = res.json()
    assert body["deleted"].endswith("/wrong.jpg")
    assert body["remaining"] == []
    rem.assert_called_once()


def test_delete_bill_image_before_note_exists():
    from unittest.mock import MagicMock, patch
    from fastapi.testclient import TestClient

    ident = MagicMock()
    only = [
        {
            "name": "scan.jpg",
            "path": "public/pay_note/bill/7GP/STK5-69/scan.jpg",
            "url": "http://x/scan.jpg",
        }
    ]
    with (
        patch("app.routers.pay_notes._require_api", return_value=(ident, None)),
        patch("app.routers.pay_notes._settings", return_value=MagicMock(site="HQ")),
        patch("app.routers.pay_notes.get_note_header", return_value=None),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=MagicMock()),
        patch("app.routers.pay_notes.list_folder", side_effect=[only, []]),
        patch("app.routers.pay_notes.remove_paths", return_value=[only[0]["path"]]) as rem,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.delete(
            "/pay-notes/api/images/bill",
            params={"acctno": "7GP", "noteno": "STK5-69", "path": only[0]["path"]},
        )
    assert res.status_code == 200
    assert res.json()["remaining"] == []
    rem.assert_called_once()


def test_delete_bill_image_rejects_vouchered_note():
    from unittest.mock import MagicMock, patch
    from fastapi.testclient import TestClient

    ident = MagicMock()
    with (
        patch("app.routers.pay_notes._require_api", return_value=(ident, None)),
        patch("app.routers.pay_notes._settings", return_value=MagicMock(site="HQ")),
        patch(
            "app.routers.pay_notes.get_note_header",
            return_value={"voucno": "KCPN6908-001", "VOUCED": "Y"},
        ),
        patch("app.routers.pay_notes.list_folder") as listed,
        patch("app.routers.pay_notes.remove_paths") as rem,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.delete(
            "/pay-notes/api/images/bill",
            params={
                "acctno": "7GP",
                "noteno": "N-001",
                "path": "public/pay_note/bill/7GP/N-001/a.jpg",
            },
        )
    assert res.status_code == 409
    assert res.json()["code"] == "already_vouchered"
    listed.assert_not_called()
    rem.assert_not_called()


def test_delete_bill_image_rejects_foreign_path():
    from unittest.mock import MagicMock, patch
    from fastapi.testclient import TestClient

    ident = MagicMock()
    with (
        patch("app.routers.pay_notes._require_api", return_value=(ident, None)),
        patch("app.routers.pay_notes.get_note_header") as header,
        patch("app.routers.pay_notes.remove_paths") as rem,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.delete(
            "/pay-notes/api/images/bill",
            params={
                "acctno": "7GP",
                "noteno": "N-001",
                "path": "public/pay_note/payment/KCPN6908-001/slip.jpg",
            },
        )
    assert res.status_code == 400
    header.assert_not_called()
    rem.assert_not_called()


def test_delete_bill_image_not_found():
    from unittest.mock import MagicMock, patch
    from fastapi.testclient import TestClient

    ident = MagicMock()
    with (
        patch("app.routers.pay_notes._require_api", return_value=(ident, None)),
        patch("app.routers.pay_notes._settings", return_value=MagicMock(site="HQ")),
        patch(
            "app.routers.pay_notes.get_note_header",
            return_value={"voucno": "", "VOUCED": "N"},
        ),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=MagicMock()),
        patch("app.routers.pay_notes.list_folder", return_value=[]),
        patch("app.routers.pay_notes.remove_paths") as rem,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.delete(
            "/pay-notes/api/images/bill",
            params={
                "acctno": "7GP",
                "noteno": "N-001",
                "path": "public/pay_note/bill/7GP/N-001/missing.jpg",
            },
        )
    assert res.status_code == 404
    rem.assert_not_called()


def test_bill_thumbs_allow_deleting_the_last_image():
    import json
    import shutil
    import subprocess

    node = shutil.which("node")
    assert node, "node is required to check bill image thumbs"
    html = page(user_name="ทดสอบ", site="HQ", write_enabled=True)
    start = html.index("function thumbsHtml")
    end = html.index("function billMonthLabel")
    script = html[start:end]
    program = (
        "function esc(s) { return String(s ?? ''); }\n"
        f"{script}\n"
        "const one = [{name:'wrong.jpg', path:'public/pay_note/bill/7GP/N-001/wrong.jpg', url:'http://x/wrong.jpg'}];\n"
        "const two = one.concat([{name:'ok.jpg', path:'public/pay_note/bill/7GP/N-001/ok.jpg', url:'http://x/ok.jpg'}]);\n"
        "const bill = thumbsHtml(one, {canDelete:true, allowDeleteLast:true});\n"
        "const proof = thumbsHtml(one, {canDelete:true});\n"
        "const plain = thumbsHtml(two);\n"
        "const empty = thumbsHtml([], {emptyHtml:'<p class=\"muted\">none</p>'});\n"
        "process.stdout.write(JSON.stringify({\n"
        "  billHasDel: bill.includes('data-del-path'),\n"
        "  billDisabled: bill.includes('disabled'),\n"
        "  proofDisabled: proof.includes('disabled'),\n"
        "  plainHasDel: plain.includes('thumb-del'),\n"
        "  empty,\n"
        "}));\n"
    )
    out = subprocess.check_output([node, "-e", program], text=True)
    body = json.loads(out)
    assert body["billHasDel"] is True
    assert body["billDisabled"] is False
    assert body["proofDisabled"] is True
    assert body["plainHasDel"] is False
    assert "none" in body["empty"]


def test_create_note_select_all_bills_updates_count_and_total():
    import json
    import shutil
    import subprocess

    node = shutil.which("node")
    assert node, "node is required to check bill select-all"
    html = page(user_name="ทดสอบ", site="HQ", write_enabled=True)
    assert 'id="btnSelectAllBills"' in html
    assert 'id="btnClearAllBills"' in html
    select = html[html.index("function selectedBillTotal") : html.index("function resolveDiscAmount")]
    status = html[html.index("function updateBillSelectStatus") : html.index("function billMatchNeedsAck")]
    program = (
        "const els = {};\n"
        "const $ = id => (els[id] ||= {});\n"
        "let boxes = [];\n"
        "$('billList').querySelectorAll = sel => boxes.filter(b => !sel.includes(':checked') || b.checked);\n"
        "$('noteBillMonth').value = '2026-12';\n"
        "const fmtMoney = n => Number(n).toFixed(2);\n"
        "let synced = 0;\n"
        "function syncDiscPreview() { synced += 1; }\n"
        "function updateWizardNextState() {}\n"
        f"{select}\n{status}\n"
        "const box = (amt, disabled) => ({checked: false, disabled: !!disabled, dataset: {amt: String(amt)}});\n"
        "const snap = () => ({n: $('billSelectStatus').textContent, total: $('billSelectTotal').textContent,\n"
        "  all: $('btnSelectAllBills').disabled, clear: $('btnClearAllBills').disabled,\n"
        "  checked: boxes.map(b => b.checked), synced});\n"
        "const out = {};\n"
        "updateBillSelectStatus(); out.empty = snap();\n"
        "boxes = [box(100.5), box(200), box(999, true)];\n"
        "updateBillSelectStatus(); out.loaded = snap();\n"
        "boxes[0].checked = true; updateBillSelectStatus(); out.partial = snap();\n"
        "$('btnSelectAllBills').onclick(); out.all = snap();\n"
        "$('btnClearAllBills').onclick(); out.cleared = snap();\n"
        "process.stdout.write(JSON.stringify(out));\n"
    )
    out = json.loads(subprocess.check_output([node, "-e", program], text=True))
    assert (out["empty"]["all"], out["empty"]["clear"]) == (True, True)
    assert (out["loaded"]["all"], out["loaded"]["clear"]) == (False, True)
    assert (out["partial"]["all"], out["partial"]["clear"]) == (False, False)
    assert out["all"]["checked"] == [True, True, False]
    assert out["all"]["n"] == "เลือก 2 บิล"
    assert out["all"]["total"] == "ยอดรวม 300.50 บาท"
    assert (out["all"]["all"], out["all"]["clear"]) == (True, False)
    assert out["cleared"]["checked"] == [False, False, False]
    assert out["cleared"]["n"] == "เลือก 0 บิล"
    assert out["cleared"]["total"] == "ยอดรวม 0.00 บาท"
    assert out["cleared"]["synced"] == out["all"]["synced"] + 1


def test_list_note_bills_with_lines_unvouchered_only(monkeypatch):
    from src.pay_notes import parts9 as p9

    def fake_note_bills(*_a, **_kw):
        return [{"BILLNO": "OPEN-1"}]

    def fake_attached(*_a, **_kw):
        return [{"BILLNO": "PAID-1"}, {"BILLNO": "OPEN-1"}]

    monkeypatch.setattr(p9, "list_note_bills", fake_note_bills)
    monkeypatch.setattr(p9, "list_attached_bills", fake_attached)
    monkeypatch.setattr(p9, "list_pidet_lines", lambda *_a, **_kw: [])

    open_only = list_note_bills_with_lines("HQ", "THL", "EE1044-04", unvouchered_only=True)
    all_bills = list_note_bills_with_lines("HQ", "THL", "EE1044-04", unvouchered_only=False)

    assert [b["BILLNO"] for b in open_only] == ["OPEN-1"]
    assert [b["BILLNO"] for b in all_bills] == ["PAID-1", "OPEN-1"]


def test_note_bills_sql_orders_oldest_first():
    from unittest.mock import MagicMock
    from src.pay_notes import parts9 as p9

    eng = MagicMock()
    conn = eng.connect.return_value.__enter__.return_value
    conn.execute.return_value.mappings.return_value.all.return_value = []

    p9.list_note_bills("HQ", "THL", "BI6908147", engine=eng)
    p9.list_attached_bills("HQ", "THL", "BI6908147", engine=eng)

    for call in conn.execute.call_args_list:
        sql = str(call.args[0])
        assert "ORDER BY BILLDATE ASC, BILLNO ASC" in sql


def test_note_detail_uses_unvouchered_bills_for_open_note(monkeypatch):
    from unittest.mock import MagicMock, patch
    from fastapi.testclient import TestClient

    header = {
        "acctno": "THL",
        "acctname": "ตั้งเฮงล้ง",
        "noteno": "EE1044-04_1",
        "BILLCNT": 2,
        "BILLAMT": 4500.0,
        "voucno": "",
        "VOUCED": "N",
    }
    captured: dict[str, object] = {}

    def fake_list_note_bills_with_lines(*_a, **kw):
        captured.update(kw)
        return []

    ident = MagicMock(line_user_id="u1", display_name="op")
    with (
        patch("app.routers.pay_notes._require_api", return_value=(ident, None)),
        patch("app.routers.pay_notes.get_note_header", return_value=header),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=MagicMock()),
        patch("app.routers.pay_notes.list_folder", return_value=[]),
        patch("app.routers.pay_notes.list_vendor_banks", return_value=[]),
        patch("app.routers.pay_notes.get_reminder", return_value=None),
        patch("app.routers.pay_notes.list_note_bills_with_lines", side_effect=fake_list_note_bills_with_lines),
        patch("app.routers.pay_notes.get_pay_notes_settings") as settings_m,
    ):
        settings_m.return_value.site = "HQ"
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.get("/pay-notes/api/notes?acctno=THL&noteno=EE1044-04_1")

    assert res.status_code == 200
    assert captured.get("unvouchered_only") is True
    body = res.json()
    assert body["totals"]["billcnt"] == 2
    assert body["is_reused_label"] is True
    assert body["noteno_display"] == "EE1044-04"


def test_display_noteno_strips_auto_suffix():
    assert display_noteno("EE1044-04") == "EE1044-04"
    assert display_noteno("EE1044-04_1") == "EE1044-04"
    assert display_noteno("THL3/69_2") == "THL3/69"
    assert parse_noteno_suffix("EE1044-04_1") == ("EE1044-04", 1)


def test_noteno_meta_marks_reused_labels():
    plain = noteno_meta("EE1044-04")
    reused = noteno_meta("EE1044-04_1")
    assert plain["is_reused_label"] is False
    assert plain["reuse_badge"] == ""
    assert reused["is_reused_label"] is True
    assert reused["noteno_display"] == "EE1044-04"
    assert reused["reuse_round"] == 2
    assert "EE1044-04_1" in reused["reuse_hint"]


def test_format_suffixed_noteno_respects_max_length():
    assert format_suffixed_noteno("EE1044-04", 1) == "EE1044-04_1"
    try:
        format_suffixed_noteno("X" * 14, 12)
        raised = False
    except ValueError:
        raised = True
    assert raised


def test_resolve_stored_noteno_allocates_suffix_on_collision(monkeypatch):
    from src.pay_notes import parts9 as p9

    def in_use(_site, _acct, label, *, engine=None):
        return label in {"EE1044-04", "EE1044-04_1"}

    monkeypatch.setattr(p9, "noteno_label_in_use", in_use)
    assert resolve_stored_noteno("HQ", "THL", "EE1044-04") == "EE1044-04_2"
    assert resolve_stored_noteno("HQ", "THL", "THL3/69") == "THL3/69"


def test_voucher_stem_follows_jourmode():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    when = datetime(2026, 8, 30, tzinfo=ZoneInfo("Asia/Bangkok"))
    assert voucher_stem("1", when) == "P6908-"
    assert voucher_stem("2", when) == "KCPN6908-"


def test_next_voucno_uses_vat_prefix_for_jourmode_one():
    from datetime import datetime
    from unittest.mock import MagicMock
    from zoneinfo import ZoneInfo

    conn = MagicMock()
    conn.execute.return_value.mappings.return_value.first.return_value = {"max_no": "P6908-024"}
    when = datetime(2026, 8, 30, tzinfo=ZoneInfo("Asia/Bangkok"))
    assert next_voucno(conn, jourmode="1", when=when) == "P6908-025"


def test_next_voucno_uses_kcpn_prefix_for_jourmode_two():
    from datetime import datetime
    from unittest.mock import MagicMock
    from zoneinfo import ZoneInfo

    conn = MagicMock()
    conn.execute.return_value.mappings.return_value.first.return_value = {"max_no": "KCPN6908-046"}
    when = datetime(2026, 8, 30, tzinfo=ZoneInfo("Asia/Bangkok"))
    assert next_voucno(conn, jourmode="2", when=when) == "KCPN6908-047"


def test_note_detail_query_accepts_slash_in_noteno():
    from unittest.mock import MagicMock, patch

    from fastapi.testclient import TestClient

    ident = MagicMock(line_user_id="u1", display_name="Tester", branch="HQ", app="pay-notes")
    header = {"acctno": "CTS", "noteno": "CTS3/69", "VOUCED": "N", "voucno": "", "BILLAMT": 8340}
    images = [
        {
            "name": "line_oa_chat_260829_113830.jpg",
            "url": "https://example.test/img.jpg",
            "path": "public/pay_note/bill/CTS/CTS3/69/line_oa_chat_260829_113830.jpg",
        }
    ]

    with (
        patch("app.routers.pay_notes._require_api", return_value=(ident, None)),
        patch("app.routers.pay_notes.get_note_header", return_value=header),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=MagicMock()),
        patch("app.routers.pay_notes.list_folder", return_value=images),
        patch("app.routers.pay_notes.list_vendor_banks", return_value=[]),
        patch("app.routers.pay_notes.get_reminder", return_value={"due_date": "2026-08-29"}),
        patch("app.routers.pay_notes.get_vendor_bank", return_value=None),
        patch("app.routers.pay_notes.list_note_bills_with_lines", return_value=[]),
        patch("app.routers.pay_notes.list_voucher_payments", return_value=[]),
        patch("app.routers.pay_notes.get_pay_notes_settings") as settings_m,
    ):
        settings_m.return_value.site = "HQ"
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.get("/pay-notes/api/notes?acctno=CTS&noteno=CTS3/69")

    assert res.status_code == 200
    body = res.json()
    assert body["bill_images"][0]["name"] == "line_oa_chat_260829_113830.jpg"
    assert body["noteno_display"] == "CTS3/69"


def test_compose_remark_month_only():
    from datetime import date
    from src.pay_notes.remark import compose_remark, parse_legacy_remark, resolve_remark_fields

    bm = date(2026, 8, 1)
    assert compose_remark("BRC", bm, "") == "BRC-บิลเดือน 8/2026"
    assert compose_remark("BRC", bm, "รอใบลดหนี้") == "BRC-บิลเดือน 8/2026 / รอใบลดหนี้"
    assert compose_remark("BRC", None, "นัดโอนวันศุกร์") == "นัดโอนวันศุกร์"
    assert compose_remark("BRC", None, "") == ""

    parsed = parse_legacy_remark("BRC-บิลเดือน 08/2026 / รอใบลดหนี้")
    assert parsed["bill_month"] == date(2026, 8, 1)
    assert parsed["remark_extra"] == "รอใบลดหนี้"

    parsed2 = parse_legacy_remark("legacy free text")
    assert parsed2["bill_month"] is None
    assert parsed2["remark_extra"] == "legacy free text"

    fields = resolve_remark_fields("BRC", bill_month="2026-08", remark_extra="extra")
    assert fields["bill_month"] == "2026-08-01"
    assert fields["remark_extra"] == "extra"
    assert fields["remark"] == "BRC-บิลเดือน 8/2026 / extra"

    fields2 = resolve_remark_fields("BRC", remark="BRC-บิลเดือน 7/2025")
    assert fields2["bill_month"] == "2025-07-01"
    assert fields2["remark"] == "BRC-บิลเดือน 7/2025"


def _pay_notes_ident():
    from src.stock_check.auth import StockCheckIdentity

    return StockCheckIdentity(
        line_user_id="u1", display_name="Tester", branch="HQ", app="pay-notes"
    )


def test_api_create_bank_with_branch_type_default():
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    saved = {
        "bank_id": "bank-1",
        "acctno": "7GP",
        "bank_name": "กสิกรไทย",
        "bank_account_name": "ร้านทดสอบ",
        "bank_account_number": "123-4",
        "bank_branch": "สาขาสยาม",
        "account_type": "SAVINGS",
        "is_default": True,
    }
    with (
        patch("app.routers.pay_notes._require_api", return_value=(_pay_notes_ident(), None)),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=object()),
        patch("app.routers.pay_notes.insert_vendor_bank", return_value=saved) as insert_m,
        patch("app.routers.pay_notes.clear_other_default_banks") as clear_m,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.post(
            "/pay-notes/api/banks",
            json={
                "acctno": "7GP",
                "bank_name": "กสิกรไทย",
                "bank_account_name": "ร้านทดสอบ",
                "bank_account_number": "123-4",
                "bank_branch": "สาขาสยาม",
                "account_type": "SAVINGS",
                "is_default": True,
            },
        )
    assert res.status_code == 200
    assert res.json()["bank_id"] == "bank-1"
    payload = insert_m.call_args[0][1]
    assert payload["bank_branch"] == "สาขาสยาม"
    assert payload["account_type"] == "SAVINGS"
    assert payload["is_default"] is True
    clear_m.assert_called_once()
    assert clear_m.call_args[0][1:] == ("7GP", "bank-1")


def test_api_patch_bank_updates_and_rejects_other_vendor():
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    existing = {"bank_id": "bank-1", "acctno": "7GP"}
    saved = {**existing, "bank_name": "ไทยพาณิชย์", "bank_account_number": "999"}
    with (
        patch("app.routers.pay_notes._require_api", return_value=(_pay_notes_ident(), None)),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=object()),
        patch("app.routers.pay_notes.get_vendor_bank", return_value=existing),
        patch("app.routers.pay_notes.update_vendor_bank", return_value=saved) as update_m,
        patch("app.routers.pay_notes.clear_other_default_banks") as clear_m,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.patch(
            "/pay-notes/api/banks",
            params={"bank_id": "bank-1"},
            json={
                "acctno": "7GP",
                "bank_name": "ไทยพาณิชย์",
                "bank_account_name": "ร้านทดสอบ",
                "bank_account_number": "999",
                "account_type": "CHECKING",
                "is_default": False,
            },
        )
        denied = client.patch(
            "/pay-notes/api/banks",
            params={"bank_id": "bank-1"},
            json={
                "acctno": "OTHER",
                "bank_name": "ไทยพาณิชย์",
                "bank_account_name": "ร้านทดสอบ",
                "bank_account_number": "999",
            },
        )
    assert res.status_code == 200
    assert res.json()["bank_name"] == "ไทยพาณิชย์"
    assert update_m.call_args[0][1] == "bank-1"
    assert update_m.call_args[0][2]["account_type"] == "CHECKING"
    clear_m.assert_not_called()
    assert denied.status_code == 400
    assert denied.json()["error"] == "invalid bank for vendor"


def test_clear_other_default_banks_clears_siblings():
    from unittest.mock import MagicMock

    from src.pay_notes.db import clear_other_default_banks

    query = MagicMock()
    query.update.return_value = query
    query.eq.return_value = query
    query.neq.return_value = query
    query.execute.return_value = MagicMock(data=[])
    client = MagicMock()
    client.schema.return_value.from_.return_value = query

    clear_other_default_banks(client, "7GP", "bank-1")

    payload = query.update.call_args[0][0]
    assert payload["is_default"] is False
    query.eq.assert_any_call("acctno", "7GP")
    query.eq.assert_any_call("is_default", True)
    query.neq.assert_called_with("bank_id", "bank-1")
    client.schema.assert_called_with("pay_note")


def test_billing_note_print_footer_has_three_sign_boxes():
    """AP billing-note print footer matches the full tax invoice.

    Signature images stay off. Only the issuer name and note date are filled.
    Payment vouchers keep the previous two-column footer.
    """
    import json
    import shutil
    import subprocess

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
    assert "todayISO" not in call
    assert "billingNoteSigns(issuerStored, issuerDate)" in call
    assert "ผู้รับเงิน / เช็ค" in call
    assert "ผู้จัดทำ" in call
    assert "issuerStored || USER_NAME" in call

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


def test_list_pickable_bills_has_no_default_top_cap(monkeypatch):
    """Create-note bill pick must return every open PIMAS row, not TOP 200."""
    from src.pay_notes import parts9 as pn_parts9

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

    monkeypatch.setattr(pn_parts9, "get_site_engine", lambda *_a, **_k: _Eng())

    pn_parts9.list_pickable_bills("HQ", "VENDOR1")
    sql = str(seen["sql"]).upper().replace(" ", "")
    assert "SELECTTOP" not in sql
    assert "lim" not in seen["params"]

    pn_parts9.list_pickable_bills("HQ", "VENDOR1", limit=50)
    sql_capped = str(seen["sql"]).upper().replace(" ", "")
    assert "SELECTTOP" in sql_capped
    assert seen["params"]["lim"] == 50


def test_list_pickable_bills_defaults_to_credit_only(monkeypatch):
    from src.pay_notes import parts9 as pn_parts9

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
            return _Result()

    class _Eng:
        def connect(self):
            return _Conn()

    monkeypatch.setattr(pn_parts9, "get_site_engine", lambda *_a, **_k: _Eng())
    pn_parts9.list_pickable_bills("HQ", "VENDOR1")
    sql = str(seen["sql"]).upper()
    assert "BOOKNO" in sql
    assert "CASHED" in sql
    assert "NOT (" in sql or "NOT(" in sql.replace(" ", "")

    pn_parts9.list_pickable_bills("HQ", "VENDOR1", pay_kind="cash")
    sql_cash = str(seen["sql"]).upper()
    assert "BOOKNO" in sql_cash
    assert " = '2'" in sql_cash or "='2'" in sql_cash.replace(" ", "")


def test_is_cash_buy_bill_and_list_cash_buy_sql(monkeypatch):
    from src.pay_notes.parts9 import is_cash_buy_bill, list_cash_buy_bills

    assert is_cash_buy_bill({"BOOKNO": "2", "CASHED": "N"}) is True
    assert is_cash_buy_bill({"BOOKNO": "1", "CASHED": "Y"}) is True
    assert is_cash_buy_bill({"BOOKNO": "1", "CASHED": "N"}) is False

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

    monkeypatch.setattr("src.pay_notes.parts9.get_site_engine", lambda *_a, **_k: _Eng())
    list_cash_buy_bills("HQ")
    assert "acctno" not in seen["params"]
    assert "BOOKNO" in str(seen["sql"]).upper()

    list_cash_buy_bills("HQ", acctno="7GP")
    assert seen["params"]["acctno"] == "7GP"


def test_cash_buy_noteno_stem_and_next():
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from src.pay_notes.writer import cash_buy_noteno_stem, next_cash_buy_noteno

    when = datetime(2026, 12, 12, tzinfo=ZoneInfo("Asia/Bangkok"))
    stem = cash_buy_noteno_stem(when)
    assert stem == "CB-H-6912"
    assert len(stem) <= 9

    class _Conn:
        def execute(self, sql, params=None):
            class _R:
                def mappings(self):
                    return self

                def first(self):
                    return {"max_no": "CB-H-6912000003"}

            return _R()

    note = next_cash_buy_noteno(_Conn(), when=when)
    assert note == "CB-H-6912000004"
    assert len(note) <= 15


def test_api_cash_buy_settle_one_shot():
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    settings = PayNotesSettings(pay_notes_write_enabled=True)
    kss = {
        "acctno": "7GP",
        "noteno": "CB-H-6912000001",
        "noteno_display": "CB-H-6912000001",
        "billamt": 1500.0,
        "billcnt": 1,
        "notedate": "2026-12-12",
        "jourmode": "1",
    }
    rem = {"acctno": "7GP", "noteno": "CB-H-6912000001", "settle_method": "transfer", "bank_id": "b1"}
    voucher = {
        "acctno": "7GP",
        "noteno": "CB-H-6912000001",
        "voucno": "P6912-001",
        "voucdate": "2026-12-12",
        "billamt": 1500.0,
        "discount": 0.0,
        "netamt": 1500.0,
        "bpdet_count": 1,
    }
    with (
        patch("app.routers.pay_notes._require_api", return_value=(_pay_notes_ident(), None)),
        patch("app.routers.pay_notes._settings", return_value=settings),
        patch("app.routers.pay_notes._issuer_label_for_identity", return_value="Tester"),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=object()),
        patch("app.routers.pay_notes.get_vendor_bank", return_value={"acctno": "7GP", "bank_id": "b1"}),
        patch("app.routers.pay_notes.allocate_cash_buy_noteno", return_value="CB-H-6912000001"),
        patch("app.routers.pay_notes.create_pay_note", return_value=kss) as create_m,
        patch("app.routers.pay_notes.insert_reminder", return_value=rem) as insert_m,
        patch("app.routers.pay_notes.create_voucher", return_value=voucher) as voucher_m,
        patch("app.routers.pay_notes.patch_reminder", return_value={**rem, "pay_bank": "kbank_72355"}),
        patch("app.routers.pay_notes.bpdet_line_from_payment", return_value={"chkamt": 1500.0}) as bpdet_m,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.post(
            "/pay-notes/api/cash-buy/settle",
            json={
                "acctno": "7GP",
                "acctname": "Vendor",
                "billnos": ["INV-1"],
                "bank_id": "b1",
                "pay_bank": "kbank_72355",
                "chkdate": "2026-12-11",
            },
        )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["voucno"] == "P6912-001"
    assert body["stage"] == "await_proof"
    assert body["pay_bank"] == "kbank_72355"
    assert create_m.call_args.kwargs["pay_kind"] == "cash"
    assert create_m.call_args.kwargs["billnos"] == ["INV-1"]
    assert insert_m.called
    assert voucher_m.called
    assert bpdet_m.call_args.kwargs["chkdate"] == "2026-12-11"
    assert bpdet_m.call_args.kwargs["pay_bank_key"] == "kbank_72355"


def test_api_cash_buy_settle_rejects_credit_bills():
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    settings = PayNotesSettings(pay_notes_write_enabled=True)
    with (
        patch("app.routers.pay_notes._require_api", return_value=(_pay_notes_ident(), None)),
        patch("app.routers.pay_notes._settings", return_value=settings),
        patch("app.routers.pay_notes._issuer_label_for_identity", return_value="Tester"),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=object()),
        patch("app.routers.pay_notes.get_vendor_bank", return_value={"acctno": "7GP", "bank_id": "b1"}),
        patch("app.routers.pay_notes.allocate_cash_buy_noteno", return_value="CB-H-6912000001"),
        patch(
            "app.routers.pay_notes.create_pay_note",
            side_effect=PayNoteWriteError("one or more bills unavailable for note", code="bill_invalid"),
        ),
        patch("app.routers.pay_notes.create_voucher") as voucher_m,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.post(
            "/pay-notes/api/cash-buy/settle",
            json={
                "acctno": "7GP",
                "acctname": "Vendor",
                "billnos": ["CREDIT-1"],
                "bank_id": "b1",
                "pay_bank": "ktb_44244",
                "chkdate": "2026-12-11",
            },
        )
    assert res.status_code == 400
    assert res.json()["code"] == "bill_invalid"
    voucher_m.assert_not_called()


def test_ui_includes_cash_buy_tab():
    html = page(user_name="Tester", site="HQ", write_enabled=True, ai_enabled=False)
    assert 'id="tabCashBuy"' in html
    assert 'id="panelCashBuy"' in html
    assert "cash-buy/settle" in html
    assert "cashbuy" in html
    assert "จ่ายบิลซื้อสด" in html
    assert 'id="cbSubPending"' in html
    assert 'id="cbSubHistory"' in html
    assert "ประวัติซื้อสด" in html
    assert "cash-buy/history" in html
    assert "ดูบิลซื้อ" in html
    assert 'id="cbHistSize"' in html
    # Tools (cash-buy + AP search) sit outside numbered steps 1–4.
    flow_nav = '<nav class="tabs tabs-flow"'
    tools_nav = '<nav class="tabs tabs-tools"'
    assert flow_nav in html
    assert tools_nav in html
    flow_idx = html.index(flow_nav)
    tools_idx = html.index(tools_nav)
    assert flow_idx < tools_idx
    assert (
        html.index('id="tabCreate"')
        < html.index('id="tabPending"')
        < html.index('id="tabAwaitProof"')
        < html.index('id="tabVoucher"')
        < tools_idx
        < html.index('id="tabCashBuy"')
        < html.index('id="tabByAp"')
    )


def test_list_cash_buy_history_sql_and_paging(monkeypatch):
    from src.pay_notes.parts9 import list_cash_buy_history

    seen: dict[str, object] = {}

    class _Result:
        def __init__(self, *, scalar=0, rows=None):
            self._scalar = scalar
            self._rows = rows or []

        def scalar(self):
            return self._scalar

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
            seen.setdefault("sqls", []).append(text_sql)
            seen["params"] = dict(params or {})
            if "COUNT(1)" in text_sql.upper().replace(" ", ""):
                return _Result(scalar=1)
            return _Result(
                rows=[
                    {
                        "BILLNO": "IV0101047",
                        "BILLDATE": None,
                        "ACCTNO": "7KT",
                        "ACCTNAME": "Vendor",
                        "AFTERTAX": 1840.40,
                        "PAID": "Y",
                        "NOTENO": "",
                        "VOUCNO2": "",
                        "VOUCDATE2": None,
                        "BOOKNO": "2",
                        "CASHED": "N",
                    }
                ]
            )

    class _Eng:
        def connect(self):
            return _Conn()

    monkeypatch.setattr("src.pay_notes.parts9.get_site_engine", lambda *_a, **_k: _Eng())
    board = list_cash_buy_history(
        "HQ", q="IV0101047", date_from="2026-01-01", page=1, page_size=25
    )
    assert board["total"] == 1
    assert board["page_size"] == 25
    assert board["items"][0]["BILLNO"] == "IV0101047"
    assert board["items"][0]["ACCTNO"] == "7KT"
    joined = "\n".join(seen["sqls"])
    assert "PAID" in joined.upper()
    assert "VOUCNO2" in joined.upper()
    assert "BOOKNO" in joined.upper()
    assert "OFFSET" in joined.upper()
    assert seen["params"]["pat"] == "%IV0101047%"
    assert seen["params"]["lim"] == 25

    # Invalid page_size falls back to 25.
    board2 = list_cash_buy_history("HQ", page_size=99)
    assert board2["page_size"] == 25


def test_api_cash_buy_history_enriches_no_voucher():
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    board = {
        "items": [
            {
                "BILLNO": "IV0101047",
                "BILLDATE": "2026-01-10",
                "ACCTNO": "7KT",
                "ACCTNAME": "7KT Co",
                "AFTERTAX": 1840.40,
                "PAID": "Y",
                "NOTENO": "",
                "VOUCNO2": "",
                "VOUCDATE2": None,
                "BOOKNO": "2",
                "CASHED": "N",
            }
        ],
        "total": 1,
        "page": 1,
        "page_size": 25,
        "pages": 1,
    }
    with (
        patch("app.routers.pay_notes._require_api", return_value=(_pay_notes_ident(), None)),
        patch("app.routers.pay_notes._settings", return_value=PayNotesSettings()),
        patch("app.routers.pay_notes.list_cash_buy_history", return_value=board),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client", return_value=object()),
        patch("app.routers.pay_notes.list_reminders", return_value=[]),
        patch("app.routers.pay_notes.bpdet_pay_info_map", return_value={}),
        patch("app.routers.pay_notes.list_folder", return_value=[]),
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        res = client.get("/pay-notes/api/cash-buy/history?q=IV0101047")
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["total"] == 1
    row = body["items"][0]
    assert row["BILLNO"] == "IV0101047"
    assert row["ACCTNO"] == "7KT"
    assert row["voucno"] == ""
    assert row["has_proof"] is False
    assert row["pay_status_code"] == "paid_no_voucher"
    assert "ไม่มีใบสำคัญจ่าย" in row["pay_status"]


class _ReceiptsClient:
    """Minimal Supabase client serving hq_receive receipts and credit notes."""

    def __init__(self, rows, credit_notes=None):
        self.rows = rows
        self.credit_notes = credit_notes or []
        self.queries = 0

    def schema(self, name):
        assert name == "hq_receive"
        return self

    def from_(self, name):
        assert name in ("receipts", "credit_notes")
        self._hit = list(self.rows if name == "receipts" else self.credit_notes)
        return self

    def select(self, _cols):
        return self

    def eq(self, col, val):
        self._hit = [r for r in self._hit if r[col] == val]
        return self

    def in_(self, col, vals):
        self._hit = [r for r in self._hit if r[col] in vals]
        return self

    def order(self, _col):
        return self

    def range(self, start, end):
        self._hit = self._hit[start : end + 1]
        return self

    def execute(self):
        from types import SimpleNamespace

        self.queries += 1
        return SimpleNamespace(data=self._hit)


def _receipt(billno, day, *, acct="7CNH", status="confirmed", received=None, pay="credit"):
    return {
        "receive_date": received or day,
        "pay_method": pay,
        "vendor_acctno": acct,
        "pimas_billno": billno,
        "vendor_bill_date": day,
        "status": status,
    }


_CNH_RECEIPTS = [
    _receipt("T-20261200014", "2026-12-04"),
    _receipt("T-20261200098", "2026-12-23"),
    _receipt("T-20261200119", "2026-12-25"),
]


def test_vendor_bill_dates_scopes_to_vendor_and_live_receipts():
    from src.pay_notes.db import vendor_bill_dates

    client = _ReceiptsClient(
        [
            *_CNH_RECEIPTS,
            _receipt("OTHER", "2026-12-01", acct="7XX"),
            _receipt("CANCELED", "2026-12-01", status="canceled"),
        ]
    )
    wanted = ["T-20261200014 ", "OTHER", "CANCELED", ""]
    got = vendor_bill_dates(client, [("7CNH", b) for b in wanted])
    assert got == {("7CNH", "T-20261200014"): "2026-12-04"}

    client.queries = 0
    many = [f"X{i}" for i in range(250)] + ["T-20261200119"]
    assert vendor_bill_dates(client, [("7CNH", b) for b in many]) == {
        ("7CNH", "T-20261200119"): "2026-12-25"
    }
    assert client.queries == 3


def test_note_detail_shows_vendor_bill_date_not_receive_date():
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    header = {
        "acctno": "7CNH",
        "noteno": "BN-20261200013",
        "voucno": "",
        "VOUCED": "N",
        "BILLCNT": 4,
        "BILLAMT": 400.0,
    }
    # PIMAS.BILLDATE = goods receive date; LEGACY was never received via HQ receive.
    bills = [
        {"BILLNO": "LEGACY", "BILLDATE": "2026-12-07", "AFTERTAX": 100.0},
        {"BILLNO": "T-20261200014", "BILLDATE": "2026-12-08", "AFTERTAX": 100.0},
        {"BILLNO": "T-20261200098", "BILLDATE": "2026-12-25", "AFTERTAX": 100.0},
        {"BILLNO": "T-20261200119", "BILLDATE": "2026-12-26", "AFTERTAX": 100.0},
    ]
    with (
        patch("app.routers.pay_notes._require_api", return_value=(_pay_notes_ident(), None)),
        patch("app.routers.pay_notes._settings", return_value=PayNotesSettings()),
        patch("app.routers.pay_notes.get_note_header", return_value=header),
        patch(
            "app.routers.pay_notes.get_pay_notes_supabase_client",
            return_value=_ReceiptsClient(_CNH_RECEIPTS),
        ),
        patch("app.routers.pay_notes.list_folder", return_value=[]),
        patch("app.routers.pay_notes.list_vendor_banks", return_value=[]),
        patch("app.routers.pay_notes.get_reminder", return_value={"due_date": "2027-01-31"}),
        patch("app.routers.pay_notes.list_note_bills_with_lines", return_value=bills),
    ):
        from app.pay_notes_app import app

        res = TestClient(app).get("/pay-notes/api/notes?acctno=7CNH&noteno=BN-20261200013")
    assert res.status_code == 200, res.text
    body = res.json()
    assert [(b["BILLNO"], b["BILLDATE"]) for b in body["bills"]] == [
        ("T-20261200014", "2026-12-04"),
        ("LEGACY", "2026-12-07"),
        ("T-20261200098", "2026-12-23"),
        ("T-20261200119", "2026-12-25"),
    ]
    assert body["totals"]["billamt"] == 400.0
    assert body["reminder"]["due_date"] == "2027-01-31"


def test_api_bills_vendor_dates_keep_attached_first():
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    rows = [
        {"BILLNO": "T-20261200014", "BILLDATE": "2026-12-08", "attached": True},
        {"BILLNO": "T-20261200119", "BILLDATE": "2026-12-26", "attached": False},
        {"BILLNO": "T-20261200098", "BILLDATE": "2026-12-25", "attached": False},
    ]
    with (
        patch("app.routers.pay_notes._require_api", return_value=(_pay_notes_ident(), None)),
        patch("app.routers.pay_notes._settings", return_value=PayNotesSettings()),
        patch("app.routers.pay_notes.list_bills_for_edit", return_value=rows),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client") as get_client,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        url = "/pay-notes/api/bills?acctno=7CNH&noteno=BN-20261200013"
        get_client.return_value = _ReceiptsClient(_CNH_RECEIPTS)
        res = client.get(url)
        get_client.side_effect = RuntimeError("supabase down")
        fallback = client.get(url)
    assert [(b["BILLNO"], b["BILLDATE"]) for b in res.json()] == [
        ("T-20261200014", "2026-12-04"),
        ("T-20261200119", "2026-12-25"),
        ("T-20261200098", "2026-12-23"),
    ]
    # Lookup failure must not block the page.
    assert fallback.status_code == 200
    assert fallback.json() == rows


_CASH_RECEIPTS = [
    _receipt("D-1009", "2026-12-26", acct="7SSY", received="2026-12-28", pay="cash"),
    _receipt("IV-309", "2026-12-03", acct="7NSTG", received="2026-12-04", pay="cash"),
    _receipt("DO-465", "2026-12-12", acct="7WMW", pay="cash"),
    _receipt("SAME", "2026-12-01", acct="7AAA", received="2026-12-04", pay="cash"),
]


def test_api_cash_buy_bills_show_vendor_bill_date():
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    rows = [
        {"BILLNO": "D-1009", "ACCTNO": "7SSY ", "BILLDATE": "2026-12-28", "AFTERTAX": 10.0},
        {"BILLNO": "OLD", "ACCTNO": "7KT", "BILLDATE": "2026-12-27", "AFTERTAX": 20.0},
        # Same bill number as 7AAA's receipt, other vendor: keeps PARTS9's date.
        {"BILLNO": "SAME", "ACCTNO": "7KT", "BILLDATE": "2026-12-05", "AFTERTAX": 30.0},
    ]
    with (
        patch("app.routers.pay_notes._require_api", return_value=(_pay_notes_ident(), None)),
        patch("app.routers.pay_notes._settings", return_value=PayNotesSettings()),
        patch("app.routers.pay_notes.list_cash_buy_bills", return_value=rows),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client") as get_client,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        get_client.return_value = _ReceiptsClient(_CASH_RECEIPTS)
        res = client.get("/pay-notes/api/cash-buy/bills")
        get_client.side_effect = RuntimeError("supabase down")
        fallback = client.get("/pay-notes/api/cash-buy/bills")
    assert [(b["BILLNO"], b["BILLDATE"], b["AFTERTAX"]) for b in res.json()] == [
        ("OLD", "2026-12-27", 20.0),
        ("D-1009", "2026-12-26", 10.0),
        ("SAME", "2026-12-05", 30.0),
    ]
    assert fallback.json() == rows


def test_cash_bill_date_shifts_only_bills_crossing_the_range():
    from datetime import date

    from src.pay_notes.db import cash_bill_date_shifts

    client = _ReceiptsClient(
        [
            *_CASH_RECEIPTS,
            _receipt("CREDIT", "2026-12-26", received="2026-12-28"),
            _receipt("CANCELED", "2026-12-26", received="2026-12-28", pay="cash", status="canceled"),
        ]
    )
    day = date(2026, 12, 4)
    assert cash_bill_date_shifts(client, day, day) == (
        [],
        [("7NSTG", "IV-309"), ("7AAA", "SAME")],
    )
    assert cash_bill_date_shifts(client, None, date(2026, 12, 27)) == ([("7SSY", "D-1009")], [])
    # Both dates inside the range: nothing to correct. Reads past one batch.
    assert cash_bill_date_shifts(client, date(2026, 12, 1), None, batch_size=2) == ([], [])


def test_cash_buy_history_filters_by_the_bill_date_shown(monkeypatch):
    """Runs the real history SQL on SQLite, which only lacks the paging syntax."""
    from unittest.mock import patch

    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, event
    from sqlalchemy.pool import StaticPool

    eng = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )

    @event.listens_for(eng, "before_cursor_execute", retval=True)
    def _to_sqlite(_conn, _cur, sql, params, _ctx, _many):
        # The paging binds are positional (offset, limit), so keep their order.
        sql = sql.replace("dbo.PIMAS", "PIMAS").replace("ISNULL(", "IFNULL(")
        sql = sql.replace("CAST(i.BILLDATE AS date)", "i.BILLDATE")
        sql = sql.replace("OFFSET ? ROWS FETCH NEXT ? ROWS ONLY", "LIMIT ?, ?")
        return sql, params

    with eng.begin() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE PIMAS (BILLNO, BILLDATE, ACCTNO, ACCTNAME, AFTERTAX, PAID, NOTENO,"
            " VOUCNO2, VOUCDATE2, BOOKNO, CASHED, CANCELED)"
        )
        for billno, acct, received, paid_on in [
            ("D-1009", "7SSY", "2026-12-28", "2026-12-28"),
            ("IV-309", "7NSTG", "2026-12-04", "2026-12-05"),
            ("DO-465", "7WMW", "2026-12-12", "2026-12-12"),
            ("LEGACY", "7KT", "2026-12-04", "2026-12-04"),
        ]:
            conn.exec_driver_sql(
                "INSERT INTO PIMAS VALUES (?, ?, ?, 'V', 100, 'Y', '', '', ?, '2', 'N', 'N')",
                (billno, received, acct, paid_on),
            )
    monkeypatch.setattr("src.pay_notes.parts9.get_site_engine", lambda *_a, **_k: eng)

    with (
        patch("app.routers.pay_notes._require_api", return_value=(_pay_notes_ident(), None)),
        patch("app.routers.pay_notes._settings", return_value=PayNotesSettings()),
        patch(
            "app.routers.pay_notes.get_pay_notes_supabase_client",
            return_value=_ReceiptsClient(_CASH_RECEIPTS),
        ),
        patch("app.routers.pay_notes.list_reminders", return_value=[]),
        patch("app.routers.pay_notes.bpdet_pay_info_map", return_value={}),
    ):
        from app.pay_notes_app import app

        client = TestClient(app)

        def search(**params):
            body = client.get("/pay-notes/api/cash-buy/history", params=params).json()
            assert body["total"] == len(body["items"])
            return [(b["BILLNO"], b["BILLDATE"], b["pay_date"]) for b in body["items"]]

        ssy = ("D-1009", "2026-12-26", "2026-12-28")
        nstg = ("IV-309", "2026-12-03", "2026-12-05")
        wmw = ("DO-465", "2026-12-12", "2026-12-12")
        legacy = ("LEGACY", "2026-12-04", "2026-12-04")
        # Order stays by payment date, which is never changed.
        assert search() == [ssy, wmw, nstg, legacy]
        assert search(date_from="2026-12-26", date_to="2026-12-26") == [ssy]
        assert search(date_from="2026-12-28") == []
        assert search(date_from="2026-12-04", date_to="2026-12-04") == [legacy]
        assert search(date_to="2026-12-03") == [nstg]
        # The text search still applies to bills added by supplier date.
        assert search(q="7KT", date_to="2026-12-26") == [legacy]

        # Lookup down: filter and column both use PIMAS.BILLDATE.
        with patch(
            "app.routers.pay_notes.cash_bill_date_shifts", side_effect=RuntimeError("down")
        ):
            assert search(date_from="2026-12-28") == [("D-1009", "2026-12-28", "2026-12-28")]


def _credit_note(
    cn_billno,
    day,
    *,
    vendor_cn_no="",
    acct="7PB",
    status="completed",
):
    return {
        "credit_note_id": cn_billno,
        "vendor_acctno": acct,
        "cn_billno": cn_billno,
        "vendor_cn_no": vendor_cn_no or None,
        "vendor_cn_date": day,
        "status": status,
    }


_PB_CREDIT_NOTES = [
    # PARTS9 BILLNO is the vendor CN number; BILLDATE stays the record date.
    _credit_note("7KCCN69120001", "2026-08-29", vendor_cn_no="-202608/00100"),
    _credit_note("7KCCN69120002", None, vendor_cn_no="-202608/00101"),
    _credit_note("7KCCN69120003", "2026-08-01", vendor_cn_no="-202608/00999", acct="7XX"),
    _credit_note("7KCCN69120004", "2026-08-02", vendor_cn_no="-202608/00888", status="canceled"),
]


def test_vendor_cn_dates_use_vendor_doc_and_skip_missing_dates():
    from src.pay_notes.db import vendor_cn_dates

    client = _ReceiptsClient([], _PB_CREDIT_NOTES)
    wanted = [
        ("7PB", "-202608/00100"),
        ("7PB", "7KCCN69120002"),
        ("7PB", "-202608/00999"),
        ("7PB", "-202608/00888"),
        ("7PB", ""),
    ]
    assert vendor_cn_dates(client, wanted) == {("7PB", "-202608/00100"): "2026-08-29"}

    # Overlay kept the full vendor number; PARTS9 BILLNO is the right 13 characters.
    long_no = "CN-" + "-202608/00100"
    client = _ReceiptsClient(
        [],
        [_credit_note("7KCCN69120009", "2026-08-29", vendor_cn_no=long_no)],
    )
    assert vendor_cn_dates(client, [("7PB", "-202608/00100")]) == {
        ("7PB", "-202608/00100"): "2026-08-29"
    }


def test_note_detail_shows_vendor_cn_date_not_parts9_record_date():
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    header = {
        "acctno": "7PB",
        "noteno": "BN-20261200099",
        "voucno": "",
        "VOUCED": "N",
        "BILLCNT": 3,
        "BILLAMT": 150.0,
    }
    bills = [
        {"BILLNO": "LEGACY-CN", "BILLDATE": "2026-12-20", "AFTERTAX": -50.0},
        {"BILLNO": "-202608/00100", "BILLDATE": "2026-12-24", "AFTERTAX": -100.0},
        {"BILLNO": "BUY-1", "BILLDATE": "2026-09-01", "AFTERTAX": 300.0},
    ]
    with (
        patch("app.routers.pay_notes._require_api", return_value=(_pay_notes_ident(), None)),
        patch("app.routers.pay_notes._settings", return_value=PayNotesSettings()),
        patch("app.routers.pay_notes.get_note_header", return_value=header),
        patch(
            "app.routers.pay_notes.get_pay_notes_supabase_client",
            return_value=_ReceiptsClient([], _PB_CREDIT_NOTES),
        ),
        patch("app.routers.pay_notes.list_folder", return_value=[]),
        patch("app.routers.pay_notes.list_vendor_banks", return_value=[]),
        patch("app.routers.pay_notes.get_reminder", return_value={"due_date": "2027-01-31"}),
        patch("app.routers.pay_notes.list_note_bills_with_lines", return_value=bills),
    ):
        from app.pay_notes_app import app

        res = TestClient(app).get("/pay-notes/api/notes?acctno=7PB&noteno=BN-20261200099")
    assert res.status_code == 200, res.text
    body = res.json()
    assert [(b["BILLNO"], b["BILLDATE"], b["AFTERTAX"]) for b in body["bills"]] == [
        ("-202608/00100", "2026-08-29", -100.0),
        ("BUY-1", "2026-09-01", 300.0),
        ("LEGACY-CN", "2026-12-20", -50.0),
    ]
    assert body["totals"]["billamt"] == 150.0


def test_api_bills_show_and_sort_vendor_cn_date():
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    rows = [
        {"BILLNO": "-202608/00100", "BILLDATE": "2026-12-24", "AFTERTAX": -100.0},
        {"BILLNO": "BUY-1", "BILLDATE": "2026-09-01", "AFTERTAX": 300.0},
        {"BILLNO": "7KCCN69120002", "BILLDATE": "2026-12-24", "AFTERTAX": -20.0},
    ]
    with (
        patch("app.routers.pay_notes._require_api", return_value=(_pay_notes_ident(), None)),
        patch("app.routers.pay_notes._settings", return_value=PayNotesSettings()),
        patch("app.routers.pay_notes.list_pickable_bills", return_value=rows),
        patch("app.routers.pay_notes.get_pay_notes_supabase_client") as get_client,
    ):
        from app.pay_notes_app import app

        client = TestClient(app)
        url = "/pay-notes/api/bills?acctno=7PB"
        get_client.return_value = _ReceiptsClient([], _PB_CREDIT_NOTES)
        res = client.get(url)
        get_client.side_effect = RuntimeError("supabase down")
        fallback = client.get(url)
    assert [(b["BILLNO"], b["BILLDATE"], b["AFTERTAX"]) for b in res.json()] == [
        ("7KCCN69120002", "2026-12-24", -20.0),
        ("BUY-1", "2026-09-01", 300.0),
        ("-202608/00100", "2026-08-29", -100.0),
    ]
    assert fallback.status_code == 200
    assert fallback.json() == rows


def test_api_bills_edit_list_shows_vendor_cn_date():
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    rows = [
        {"BILLNO": "-202608/00100", "BILLDATE": "2026-12-24", "AFTERTAX": -100.0, "attached": True},
        {"BILLNO": "BUY-1", "BILLDATE": "2026-09-01", "AFTERTAX": 300.0, "attached": False},
    ]
    with (
        patch("app.routers.pay_notes._require_api", return_value=(_pay_notes_ident(), None)),
        patch("app.routers.pay_notes._settings", return_value=PayNotesSettings()),
        patch("app.routers.pay_notes.list_bills_for_edit", return_value=rows),
        patch(
            "app.routers.pay_notes.get_pay_notes_supabase_client",
            return_value=_ReceiptsClient([], _PB_CREDIT_NOTES),
        ),
    ):
        from app.pay_notes_app import app

        res = TestClient(app).get("/pay-notes/api/bills?acctno=7PB&noteno=BN-20261200099")
    assert [(b["BILLNO"], b["BILLDATE"], b["attached"]) for b in res.json()] == [
        ("-202608/00100", "2026-08-29", True),
        ("BUY-1", "2026-09-01", False),
    ]
