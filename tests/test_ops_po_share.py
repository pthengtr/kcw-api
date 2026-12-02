from src.hq_po.guards import HqPoError
from src.ops.po_pdf import build_po_sheet_pdf, po_pdf_filename
from src.ops.po_sheet import build_po_sheet_forms

PAYLOAD = {
    "site": "SYP",
    "docno": "SP6911-ABCD",
    "header": {
        "docno": "SP6911-ABCD",
        "docdate": "2026-12-01",
        "acctno": "SM",
        "acctname": "สมชายอะไหล่",
        "beforetax": 1000,
        "tax": 70,
        "aftertax": 1070,
        "billed": "N",
        "canceled": "",
        "billno": "",
        "billdate": "",
        "remarks": "",
        "open": True,
    },
    "lines": [
        {
            "docno": "SP6911-ABCD",
            "bcode": "12345678",
            "detail": "สายพาน",
            "mcode": "M1",
            "qty": 4,
            "ui": "เส้น",
            "price": 250,
            "amount": 1000,
            # Internal fields that must never appear in the vendor sheet.
            "location1": "HQ-A",
            "location2": "HQ-B",
            "qtyoh2": 999,
            "hq_qty": 888,
        }
    ],
    "live": True,
}


def _patch_vendor(monkeypatch):
    # Deterministic vendor card from the POMAS header only (no PARTS9 lookups).
    monkeypatch.setattr(
        "src.ops.po_sheet._vendor_card",
        lambda p: {
            "acctno": (p.get("header") or {}).get("acctno", ""),
            "name": (p.get("header") or {}).get("acctname", ""),
            "addr1": "",
            "addr2": "",
            "phone": "",
            "fax": "",
            "tax_id": "",
            "contact": "",
            "term": "",
        },
    )


def test_po_sheet_forms_vendor_safe(monkeypatch):
    _patch_vendor(monkeypatch)
    monkeypatch.setattr("src.ops.po_sheet._photo_urls", lambda bcodes: {})
    forms = build_po_sheet_forms(PAYLOAD)
    simple = forms["simple_html"]
    full = forms["full_html"]
    assert "SP6911-ABCD" in simple
    assert "12345678" in simple
    assert "สายพาน" in simple
    assert "สมชายอะไหล่" in simple
    # Internal-only columns must not leak.
    for internal in ("HQ-A", "HQ-B", "999", "888", "prepared", "TF"):
        assert internal not in full
    assert "SP6911-ABCD" in full


def test_po_sheet_forms_empty_rejected():
    try:
        build_po_sheet_forms({"header": {}, "lines": []})
    except HqPoError as exc:
        assert exc.code == "empty"
    else:
        raise AssertionError("expected HqPoError")


def test_po_pdf_filename():
    assert po_pdf_filename("SP6911-ABCD") == "SP6911-ABCD.pdf"
    assert po_pdf_filename("../evil name") == "evil-name.pdf"
    assert po_pdf_filename("") == "PO.pdf"


def test_build_po_sheet_pdf_variant(monkeypatch):
    _patch_vendor(monkeypatch)
    captured = {}

    monkeypatch.setattr("src.ops.po_sheet._photo_urls", lambda bcodes: {})

    def fake_html_to_pdf(html):
        captured["html"] = html
        return b"%PDF-1.4 fake"

    monkeypatch.setattr("src.ops.po_pdf.html_to_pdf", fake_html_to_pdf)
    pdf, name = build_po_sheet_pdf(PAYLOAD, "simple")
    assert pdf.startswith(b"%PDF")
    assert name == "SP6911-ABCD.pdf"
    assert "ใบสั่งซื้อ" in captured["html"]
