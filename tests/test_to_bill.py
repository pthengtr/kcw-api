from datetime import date
from decimal import Decimal

from src.to_bill.buyers import (
    armas_prefill,
    display_branch_label,
    is_generic_party,
    parse_buyer,
    shop_label,
    usable_tax_id,
    validate_buyer,
)
from src.to_bill.kss import LiveBill, LiveLine, like_prefix
from src.to_bill.net import is_private_lan
from src.to_bill.kinds import list_kind, parse_pay_via, pay_via_label
from src.to_bill.numbering import buddhist_yymm, format_docno, month_bounds, recent_months
from src.to_bill.errors import ToBillError
from src.to_bill.service import changed_from_kss
from src.to_bill.sheet import build_sheet
from src.to_bill.signers import (
    AON,
    APPROVER,
    CARTOON,
    ISSUER,
    MAY,
    assert_can_issue,
    can_issue,
    display_name,
    match_signer,
    sheet_signers,
)
from src.handlers.to_bill_entry import is_to_bill_command
from src.handlers.services_menu import services_menu_handlers_match


def test_docno_padding_and_overflow():
    assert format_docno("6910", 1) == "TO6910-001"
    assert format_docno("6910", 999) == "TO6910-999"
    assert format_docno("6910", 1000) == "TO6910-1000"
    assert format_docno("6911", 2, "RVO") == "RVO6911-002"


def test_buddhist_month_and_bounds():
    assert buddhist_yymm(date(2026, 10, 28)) == "6910"
    start, end = month_bounds("6910")
    assert start.isoformat().startswith("2026-10-01")
    assert end.isoformat().startswith("2026-11-01")


def test_recent_months_and_list_kind():
    months = recent_months(3, date(2026, 11, 2))
    assert [item["yymm"] for item in months] == ["6911", "6910", "6909"]
    assert months[0]["label"] == "พฤศจิกายน 2569"
    assert recent_months(2, date(2026, 1, 15))[1] == {"yymm": "6812", "label": "ธันวาคม 2568"}
    assert list_kind("rvo") == "rvo"
    assert list_kind("to") == "to"
    assert list_kind("") == ""
    assert list_kind("ทั้งหมด") == ""


def test_shop_label_names_the_marketplace_channel():
    assert shop_label("คุณลูกค้าทั่วไป LAZADA (KC INDUSTRY)", "7LAZ1") == (
        "LAZADA | KC INDUSTRY (7LAZ1)"
    )
    assert shop_label("คุณลูกค้าทั่วไป LAZADA ( PNT TRACTOR)", "7LPNT") == (
        "LAZADA | PNT TRACTOR (7LPNT)"
    )
    assert shop_label("คุณลูกค้าทั่วไป TIKTOK (ICE TIKTOK SHOP)", "7ICE") == (
        "TIKTOK | ICE TIKTOK SHOP (7ICE)"
    )
    assert shop_label("หจก. สมชายอะไหล่", "C001") == ""


def test_generic_party_and_tax_id():
    assert is_generic_party("คุณลูกค้าทั่วไป LAZADA ( PNT TRACTOR)")
    assert is_generic_party("เงินสด")
    assert not is_generic_party("หจก. สมชายอะไหล่")
    assert usable_tax_id("0000000000001") == ""
    assert usable_tax_id("0000-000-00000-1") == ""
    assert usable_tax_id("1234567890123") == "1234567890123"


def test_buyer_validation_and_branch():
    buyer = parse_buyer(
        {
            "customer_name": "บริษัท ทดสอบ จำกัด",
            "address": "1 ถนนทดสอบ",
            "tax_id": "1234567890123",
            "branch_label": "สาขาที่",
            "branch_no": "2",
            "phone": "0812345678",
        }
    )
    assert buyer.branch_label == "สาขาที่ 00002"
    assert validate_buyer(buyer) is None
    assert validate_buyer(parse_buyer({"customer_name": "A", "address": "B", "tax_id": "123"}))
    padded = parse_buyer(
        {
            "customer_name": "บริษัท ทดสอบ จำกัด",
            "address": "1 ถนนทดสอบ",
            "tax_id": "1234567890123",
            "branch_label": "สาขาที่",
            "branch_no": "00001",
        }
    )
    assert padded.branch_label == "สาขาที่ 00001"
    # Already-issued rows saved before padding (e.g. TO6911-010) still print 00001.
    assert display_branch_label("สาขาที่ 1") == "สาขาที่ 00001"
    assert display_branch_label("สำนักงานใหญ่") == "สำนักงานใหญ่"


def test_armas_prefill_skips_marketplace():
    assert armas_prefill({"acctname": "คุณลูกค้าทั่วไป SHOPEE", "tax_id": "0000000000003"}) is None
    filled = armas_prefill(
        {
            "acctname": "หจก. สมชาย",
            "addr1": "99 หมู่ 2",
            "addr2": "=DONE=",
            "phone": "038-000000",
            "tax_id": "1234567890123",
            "email": "a@example.com",
        }
    )
    assert filled["address"] == "99 หมู่ 2"
    assert filled["tax_id"] == "1234567890123"


def test_like_prefix_escapes():
    assert like_prefix("TAD_69%") == "TAD[_]69[%]%"


def test_private_lan():
    assert is_private_lan("192.168.1.21")
    assert is_private_lan("127.0.0.1")
    assert is_private_lan("10.1.1.1")
    assert not is_private_lan("100.113.10.32")
    assert not is_private_lan("8.8.8.8")


def test_changed_from_kss_detects_amount():
    live = LiveBill(
        billno="TAD6910-014",
        bill_date=date(2026, 10, 1),
        acctno="7LPNT",
        acctname="คุณลูกค้าทั่วไป LAZADA",
        online_po="123",
        beforetax=Decimal("100.00"),
        tax=Decimal("7.00"),
        aftertax=Decimal("107.00"),
        discount=Decimal("0.00"),
        canceled=False,
        lines=[
            LiveLine(10, "A", "น็อต", Decimal("1"), "หน่วย", Decimal("107.00"), Decimal("107.00"))
        ],
    )
    saved = {
        "tad_billno": "TAD6910-014",
        "beforetax": 100,
        "tax": 7,
        "aftertax": 107,
        "discount": 0,
        "kss_canceled": False,
        "lines": [{"bcode": "A", "detail": "น็อต", "qty": 1, "amount": 107}],
    }
    assert changed_from_kss(saved, live) is False
    saved["aftertax"] = 200
    assert changed_from_kss(saved, live) is True


def test_sheet_names_the_tad_and_buyer():
    html = build_sheet(
        {
            "status": "issued",
            "docno": "TO6910-001",
            "tad_billno": "TAD6910-014",
            "bill_date": "2026-10-27",
            "issued_at": "2026-10-28",
            "customer_name": "บริษัท ทดสอบ จำกัด",
            "address": "1 ถนนทดสอบ",
            "tax_id": "1234567890123",
            "branch_label": "สำนักงานใหญ่",
            "phone": "0812345678",
            "beforetax": 100,
            "tax": 7,
            "aftertax": 107,
            "discount": 0,
            "online_po": "9988",
            "acctno": "7LAZ1",
            "acctname_kss": "คุณลูกค้าทั่วไป LAZADA (KC INDUSTRY)",
            "lines": [{"bcode": "12053560", "detail": "แหวน", "qty": 1, "ui": "หน่วย", "price": 107, "amount": 107}],
        },
        seller_tax_id="0105537000000",
    )
    assert "ใบกำกับภาษี" in html
    assert "ใบกำกับภาษี/ใบเสร็จรับเงิน" not in html
    assert "ใบเสร็จรับเงิน" not in html
    assert "ใบกำกับภาษีเต็มรูป" not in html
    assert "FULL TAX INVOICE" not in html
    assert html.count("(ต้นฉบับ)") == 1
    assert html.count("(สำเนา)") == 1
    assert "เลขที่เอกสาร" in html
    assert html.count("TO6910-001") == 2
    assert "ร้านค้า" in html
    assert "LAZADA | KC INDUSTRY (7LAZ1)" in html
    assert "27 ตุลาคม 2569" in html
    assert "27/10/2569" in html
    assert "ลูกค้า" in html
    assert "ผู้ซื้อ" not in html
    assert "ที่อยู่" in html
    assert "เลขคำสั่งซื้อ" in html
    assert "เลขออเดอร์" not in html
    assert "9988" in html
    assert "ออกแทนใบกำกับภาษีอย่างย่อ TAD6910-014" in html
    assert "วันที่ 27/10/2569 ซึ่งยกเลิกแล้ว" in html
    assert html.count("ผู้ออกเอกสาร (ผู้ขาย)") == 2
    assert html.count("ผู้อนุมัติเอกสาร (ผู้ขาย)") == 2
    assert html.count("ผู้รับเอกสาร (ลูกค้า)") == 2
    assert html.count("มัญชุนันท์ คำลา (อ้อน)") == 2
    assert html.count("ปิยะนุช นันตาบุตร (เมย์)") == 2
    assert "data:image/jpeg;base64," in html
    assert "ลายมือชื่อ" in html
    assert "TAD6910-014" in html
    assert "บริษัท ทดสอบ จำกัด" in html
    assert "1234567890123" in html
    assert "0105537000000" in html
    assert "class='void'" not in html


def test_only_named_sellers_may_issue():
    assert can_issue("อ้อน")
    assert can_issue("เมย์ KCW")
    assert can_issue("การ์ตูน")
    assert can_issue("จิดาภา กระจาย")
    assert can_issue("มัญชุนันท์ คำลา")
    assert can_issue("ปิยะนุช")
    # Real LINE display names (stretched latin nicks).
    assert can_issue("Manchunannnnn")
    assert can_issue("Aon")
    assert can_issue("Cartoonnnn!🦭 KCW")
    assert match_signer("อ้อน") is ISSUER is AON
    assert match_signer("May") is APPROVER is MAY
    assert match_signer("การ์ตูน") is CARTOON
    assert match_signer("Manchunannnnn") is AON
    assert match_signer("Cartoonnnn!🦭 KCW") is CARTOON
    assert sheet_signers("") == (AON, MAY)
    assert sheet_signers("อ้อน") == (AON, MAY)
    assert sheet_signers("Manchunannnnn") == (AON, MAY)
    assert sheet_signers("การ์ตูน") == (CARTOON, CARTOON)
    assert display_name(AON) == "มัญชุนันท์ คำลา (อ้อน)"
    assert display_name(CARTOON) == "จิดาภา กระจาย (การ์ตูน)"
    assert not can_issue("LAN")
    assert not can_issue("Pannawit")
    assert not can_issue("peung")
    assert not can_issue("น้อง")
    try:
        assert_can_issue("someone else")
    except ToBillError as exc:
        assert exc.code == "not_allowed"
        assert exc.status == 403
    else:
        raise AssertionError("expected not_allowed")


def test_cartoon_signs_both_roles_on_sheet():
    html = build_sheet(
        {
            "status": "issued",
            "docno": "TO6911-009",
            "tad_billno": "TAD6911-009",
            "issued_by": "การ์ตูน",
            "issued_at": "2026-11-08",
            "bill_date": "2026-11-08",
            "customer_name": "ทดสอบ",
            "address": "1",
            "tax_id": "1234567890123",
            "branch_label": "สำนักงานใหญ่",
            "beforetax": 0,
            "tax": 0,
            "aftertax": 0,
            "lines": [],
        },
        seller_tax_id="0105537000000",
    )
    assert html.count("จิดาภา กระจาย (การ์ตูน)") == 4
    assert "มัญชุนันท์ คำลา" not in html
    assert "ปิยะนุช นันตาบุตร" not in html


def test_receipt_sheet_names_payment():
    html = build_sheet(
        {
            "status": "issued",
            "doc_kind": "rvo",
            "docno": "RVO6911-001",
            "source_docno": "TO6911-001",
            "tad_billno": "TAD6911-008",
            "pay_via": "platform",
            "customer_name": "บริษัท ทดสอบ จำกัด",
            "address": "1 ถนนทดสอบ",
            "tax_id": "1234567890123",
            "branch_label": "สำนักงานใหญ่",
            "beforetax": 100,
            "tax": 7,
            "aftertax": 107,
            "lines": [],
        },
        seller_tax_id="0105537000000",
    )
    assert "ใบเสร็จรับเงิน" in html
    assert "ใบกำกับภาษี/ใบเสร็จรับเงิน" not in html
    assert "ชำระผ่านแพลตฟอร์ม" in html
    assert "อ้างอิงใบกำกับภาษี TO6911-001" in html
    assert pay_via_label("cod") == "เก็บเงินปลายทาง (COD)"
    assert parse_pay_via("platform") == "platform"
    assert parse_pay_via("") is None


def test_sheet_pads_legacy_branch_number():
    html = build_sheet(
        {
            "status": "issued",
            "docno": "TO6911-010",
            "tad_billno": "TAD6911-010",
            "customer_name": "บริษัท ทดสอบ จำกัด",
            "address": "1 ถนนทดสอบ",
            "tax_id": "1234567890123",
            "branch_label": "สาขาที่ 1",
            "beforetax": 100,
            "tax": 7,
            "aftertax": 107,
            "lines": [],
        },
        seller_tax_id="0105537000000",
    )
    assert "สาขาที่ 00001" in html
    assert "สาขาที่ 1" not in html


def test_void_sheet_has_watermark():
    html = build_sheet(
        {
            "status": "void",
            "docno": "TO6910-001",
            "tad_billno": "TAD6910-014",
            "customer_name": "ทดสอบ",
            "address": "1",
            "tax_id": "1234567890123",
            "branch_label": "สำนักงานใหญ่",
            "beforetax": 0,
            "tax": 0,
            "aftertax": 0,
            "void_reason": "พิมพ์ผิด",
            "lines": [],
        },
        seller_tax_id="0105537000000",
    )
    assert html.count("class='void'>ยกเลิก") == 2
    assert "พิมพ์ผิด" in html
    assert "(ต้นฉบับ)" in html and "(สำเนา)" in html


def test_line_command_and_menu():
    assert is_to_bill_command("ใบเต็ม")
    assert is_to_bill_command("ใบเต็มออนไลน์")
    assert is_to_bill_command("TO Bill")
    assert not is_to_bill_command("สั่งซื้อ")
    # TO is merged into online-sale; no longer a separate LINE menu button.
    assert "to_bill" not in services_menu_handlers_match()
    assert services_menu_handlers_match()["online_sale"]


def test_draft_ui_has_delete_button():
    from src.to_bill.ui import page

    html = page(user_name="tester")
    assert "deleteDraftBtn" in html
    assert "ลบฉบับร่าง" in html
    assert "/to-bill/api/invoices/${id}/delete" in html


def test_invoice_list_is_sortable_table():
    from src.to_bill.ui import page

    html = page(user_name="tester")
    assert 'class="inv-table"' in html
    for label in ("เลขเอกสาร", "ประเภทเอกสาร", "วันที่เอกสาร", "ชื่อผู้ซื้อ", "เลข TAD อ้างอิง", "ยอดเงิน", "วิธีชำระ", "สถานะ"):
        assert label in html
    assert 'issued: "ออกแล้ว"' in html
    assert 'listSort = {key: "date", dir: "desc"}' in html
    assert "<article class=\"inv\">" not in html
