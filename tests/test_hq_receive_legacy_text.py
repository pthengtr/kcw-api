from src.db.nvarchar import truncate_sql_nvarchar_right
from src.hq_receive.legacy_text import (
    NOTENO_COL_LEN,
    NOTENO_LEN,
    VENDOR_BILLNO_LEN,
    clean_ocr_vendor_billno,
    clean_text,
    clean_vendor_billno,
    legacy_staff_name,
)
from src.hq_receive.writers.receive_pimas import friendly_sql_error


def _units(s: str) -> int:
    return sum(2 if ord(c) > 0xFFFF else 1 for c in s)


def test_plain_names_kept():
    assert legacy_staff_name("เมย์", 10) == "เมย์"
    assert legacy_staff_name("Somchai", 15) == "Somchai"


def test_fancy_name_maps_to_roster_nick():
    out = legacy_staff_name("🅼🅾🅾🅼🅰🆈", 10)
    assert out == "เมย์"


def test_unknown_fancy_name_fits_columns():
    name = "𝓢𝓸𝓶𝓬𝓱𝓪𝓲 🌟 𝓚𝓲𝓷𝓰 Long Name"
    for n in (10, 15):
        out = legacy_staff_name(name, n)
        assert out and _units(out) <= n
        assert all(ord(c) <= 0xFFFF for c in out)
    assert legacy_staff_name("🌟🌟", 10) == "HQ"


def test_clean_text_counts_utf16_units():
    out = clean_text("ก😀" * 20, 15)
    assert _units(out) <= 15
    assert clean_text("C26\n1229659 ", 15) == "C26 1229659"


def test_vendor_billno_keeps_last_13():
    assert VENDOR_BILLNO_LEN == NOTENO_LEN == 13
    assert NOTENO_COL_LEN == 15
    assert clean_vendor_billno("ID-O-261200113") == "D-O-261200113"
    assert clean_vendor_billno("ID-O-26120011") == "ID-O-26120011"
    assert clean_vendor_billno("  ABC-1234567890  ") == "BC-1234567890"
    assert clean_vendor_billno("SHORT") == "SHORT"
    assert clean_vendor_billno("") == ""
    assert _units(clean_vendor_billno("X" * 40)) == 13
    # Combining marks (Thai sara i) are never bill chars — strip even on staff path.
    assert clean_vendor_billno("ิBV6912000006") == "BV6912000006"
    # Leading/trailing bill marks staff typed must survive (7PB-style invoice nos).
    assert clean_vendor_billno("-202612/01807") == "-202612/01807"
    assert _units(clean_vendor_billno("-202612/01807")) == 13
    assert clean_vendor_billno("202612/01807") == "202612/01807"
    assert clean_vendor_billno("-202612/01807") != clean_vendor_billno("202612/01807")
    # Spaces between letters/digits (real invoices) are kept; still right-fit to 13.
    assert clean_vendor_billno("BV 6911000018") == "BV 6911000018"
    assert clean_vendor_billno("XX BV 6911000018") == "BV 6911000018"
    assert clean_vendor_billno("  BV  6911  ") == "BV 6911"


def test_ocr_vendor_billno_strips_edge_junk_keeps_bill_marks():
    assert clean_ocr_vendor_billno("ิBV6912000006") == "BV6912000006"
    assert clean_ocr_vendor_billno("***-202612/01807***") == "-202612/01807"
    assert clean_ocr_vendor_billno("  -202612/01807  ") == "-202612/01807"
    # Staff path must not strip decorative stars the way OCR does.
    assert clean_vendor_billno("***IV-1***") == "***IV-1***"
    assert clean_ocr_vendor_billno("***IV-1***") == "IV-1"


def test_legacy_noteno_match_keeps_pre_change_left_fit():
    # Pre-change writes left-fitted to nvarchar(15); amend must still match them.
    stored = "ID-O-261200113"
    assert clean_text(stored, NOTENO_COL_LEN) == stored
    assert clean_vendor_billno(stored) == "D-O-261200113"
    assert clean_text(stored, NOTENO_COL_LEN) != clean_vendor_billno(stored)


def test_resolve_legacy_vendor_billno_separates_pay_note():
    from src.hq_receive.legacy_text import (
        is_legacy_bn_billno,
        resolve_legacy_vendor_billno,
    )

    # New-shape: BILLNO is the invoice; shared ใบวางบิล NOTENO must not win.
    assert (
        resolve_legacy_vendor_billno(billno="KTC-001", noteno="PN-SHARED") == "KTC-001"
    )
    assert (
        resolve_legacy_vendor_billno(billno="CMT-002", noteno="PN-SHARED") == "CMT-002"
    )
    assert resolve_legacy_vendor_billno(billno="CRRK-9", noteno="") == "CRRK-9"
    # Legacy BN*: invoice still lives in NOTENO.
    assert is_legacy_bn_billno("BN691200310")
    assert not is_legacy_bn_billno("0IS69120103")
    assert (
        resolve_legacy_vendor_billno(billno="BN691200310", noteno="0IS69120103")
        == "0IS69120103"
    )
    assert resolve_legacy_vendor_billno(billno="BN691200310", noteno="") == "BN691200310"


def test_plan_imported_pay_note_vendor_fix():
    from src.hq_receive.legacy_text import plan_imported_pay_note_vendor_fix

    # Reported PARTS9 imports: overlay stored ใบวางบิล, PARTS9 BILLNO is the invoice.
    cmt = plan_imported_pay_note_vendor_fix(
        overlay_vendor_billno="7cmt16-30/69",
        overlay_doc_no="7cmt16-30/69",
        pimas_billno="69003294",
        pimas_noteno="7cmt16-30/69",
    )
    assert cmt == {
        "vendor_billno": "69003294",
        "old_vendor_billno": "7cmt16-30/69",
        "doc_no": "69003294",
    }
    state = plan_imported_pay_note_vendor_fix(
        overlay_vendor_billno="7STATE11/69",
        overlay_doc_no="7STATE11/69",
        pimas_billno="B2611-0866",
        pimas_noteno="7STATE11/69",
    )
    assert state["vendor_billno"] == "B2611-0866"
    # Already showing the creditor invoice — leave it.
    assert (
        plan_imported_pay_note_vendor_fix(
            overlay_vendor_billno="69003294",
            overlay_doc_no="69003294",
            pimas_billno="69003294",
            pimas_noteno="7cmt16-30/69",
        )
        is None
    )
    # Legacy BN*: NOTENO still holds the supplier invoice.
    assert (
        plan_imported_pay_note_vendor_fix(
            overlay_vendor_billno="0IS69120103",
            overlay_doc_no="0IS69120103",
            pimas_billno="BN691200310",
            pimas_noteno="0IS69120103",
        )
        is None
    )
    # Staff-typed overlay number that is neither BILLNO nor NOTENO is not this bug.
    assert (
        plan_imported_pay_note_vendor_fix(
            overlay_vendor_billno="IV69/640323511",
            overlay_doc_no="IV69/640323511",
            pimas_billno="V69/640323511",
            pimas_noteno="",
        )
        is None
    )
    # Keep a distinct doc_no if staff already changed it.
    kept = plan_imported_pay_note_vendor_fix(
        overlay_vendor_billno="7MC7/69",
        overlay_doc_no="OTHER-DOC",
        pimas_billno="692368",
        pimas_noteno="7MC7/69",
    )
    assert kept == {"vendor_billno": "692368", "old_vendor_billno": "7MC7/69"}


def test_truncate_sql_nvarchar_right_utf16():
    # emoji = 2 UTF-16 units; keep the end within 4 units
    assert truncate_sql_nvarchar_right("ab😀cd", 4) == "😀cd"
    assert truncate_sql_nvarchar_right("hello", 3) == "llo"


def test_friendly_error_hides_sql():
    msg = friendly_sql_error(Exception("(pyodbc.Error) ('42000', '[42000] String or binary data would be truncated (8152)') [SQL: INSERT INTO dbo.PIMAS"))
    assert "INSERT" not in msg and "8152" not in msg and "pyodbc" not in msg
    assert "ยังไม่มีการบันทึก" in msg
