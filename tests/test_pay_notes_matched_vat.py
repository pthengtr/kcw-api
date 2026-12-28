"""Pay-notes owes the VAT of a delivery note once its tax invoice is fully matched."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from src.pay_notes.config import PayNotesSettings
from src.pay_notes.db import matched_delivery_note_vat
from src.pay_notes.matched_vat import MatchedVatError, note_bills_as_billed, with_matched_vat
from src.pay_notes.writer import PayNoteWriteError, create_pay_note, update_pay_note


class _Client:
    """Supabase stand-in for hq_receive with real filtering."""

    def __init__(self, receipts, allocations):
        self.tables = {"receipts": receipts, "tax_invoice_allocations": allocations}

    def schema(self, name):
        assert name == "hq_receive"
        return self

    def from_(self, name):
        self._hit = list(self.tables[name])
        return self

    def select(self, _cols):
        return self

    def eq(self, col, val):
        self._hit = [r for r in self._hit if r[col] == val]
        return self

    def in_(self, col, vals):
        self._hit = [r for r in self._hit if r[col] in vals]
        return self

    def execute(self):
        return SimpleNamespace(data=self._hit)


def _receipt(rid, billno, vat, net, *, acct="7KCY", doc_type="delivery_note", status="confirmed"):
    return {
        "receipt_id": rid, "vendor_acctno": acct, "pimas_billno": billno,
        "vat": vat, "net": net, "doc_type": doc_type, "status": status,
    }


def _alloc(rid, net):
    return {"receipt_id": rid, "allocated_net": net}


# GR26100351 is the reported bill: 2,859.81 in PARTS9, 3,060.00 on the supplier's bill.
CLIENT = _Client(
    [
        _receipt("r1", "GR26100351", 200.19, 3060.0),
        _receipt("r2", "GR-WAITING", 70.0, 1070.0),
        _receipt("r3", "GR-PARTIAL", 70.0, 1070.0),
        _receipt("r4", "GR-TWO-INV", 70.0, 1070.0),
        _receipt("r5", "GR-CANCELED", 70.0, 1070.0, status="canceled"),
        _receipt("r6", "NON-VAT", 70.0, 1070.0, doc_type="non_vat"),
        _receipt("r7", "GR-OTHER", 70.0, 1070.0, acct="7SL"),
    ],
    [
        _alloc("r1", 3060.0), _alloc("r3", 500.0), _alloc("r4", 500.0), _alloc("r4", 570.0),
        _alloc("r5", 1070.0), _alloc("r6", 1070.0), _alloc("r7", 1070.0),
    ],
)


def _bill(billno, amount, *, jourmode="2", tax=0.0):
    return {
        "BILLNO": billno, "ACCTNO": "7KCY", "AFTERTAX": amount, "JOURMODE": jourmode, "TAX": tax,
    }


GR = _bill("GR26100351", 2859.81)
WAITING = _bill("GR-WAITING", 1000.0)
VAT_BILL = _bill("IV-1", 1070.0, jourmode="1", tax=70.0)


@pytest.fixture(autouse=True)
def supabase():
    with patch(
        "src.pay_notes.matched_vat.get_pay_notes_supabase_client", return_value=CLIENT
    ) as client:
        yield client


def test_only_fully_invoiced_live_delivery_notes_of_the_vendor():
    bills = [r["pimas_billno"] for r in CLIENT.tables["receipts"]]
    assert matched_delivery_note_vat(CLIENT, [("7KCY", b) for b in bills]) == {
        ("7KCY", "GR26100351"): 200.19,
        ("7KCY", "GR-TWO-INV"): 70.0,
    }


def test_reported_bill_shows_vat_inclusive_amount():
    out = with_matched_vat([GR, WAITING, VAT_BILL], "7KCY")
    assert [(b["AFTERTAX"], b["JOURMODE"]) for b in out] == [
        (3060.0, "1"), (1000.0, "2"), (1070.0, "1"),
    ]
    assert GR["AFTERTAX"] == 2859.81


def test_vat_is_never_added_to_a_bill_that_already_has_tax():
    for bill in (
        _bill("GR26100351", 3060.0, jourmode="1", tax=200.19),
        _bill("GR26100351", 3060.0, tax=200.19),
    ):
        assert with_matched_vat([bill], "7KCY") == [bill]


def test_lookup_failure_raises_only_when_a_gr_is_involved(supabase):
    supabase.side_effect = RuntimeError("down")
    assert with_matched_vat([VAT_BILL], "7KCY") == [VAT_BILL]
    with pytest.raises(MatchedVatError):
        with_matched_vat([GR], "7KCY")


def test_note_lines_agree_with_the_stored_note_total():
    assert note_bills_as_billed([GR], "7KCY", 3060.0)[0]["AFTERTAX"] == 3060.0
    # Note made before the match: its total, and any payment, is ex-VAT.
    assert note_bills_as_billed([GR], "7KCY", 2859.81)[0]["AFTERTAX"] == 2859.81


class _Engine:
    """Records writes; answers the note-header SELECT."""

    def __init__(self):
        self.writes = []

    def begin(self):
        return self

    connect = begin

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def execute(self, sql, params=None):
        self.writes.append((str(sql), params or {}))
        header = {"ID": 9, "JOURMODE": "2", "VOUCED": "N", "VOUCNO": "", "NOTEDATE": None}
        return SimpleNamespace(mappings=lambda: SimpleNamespace(first=lambda: header))

    def header_write(self):
        return next(p for sql, p in self.writes if "PVMAS" in sql and "billamt" in p)


SETTINGS = PayNotesSettings(pay_notes_write_enabled=True, pos_mssql_writer_username="x")


def _create(bills):
    eng = _Engine()
    with (
        patch("src.pay_notes.parts9.open_unvouchered_note_exists", return_value=False),
        patch("src.pay_notes.parts9.note_exists", return_value=False),
        patch("src.pay_notes.parts9.resolve_stored_noteno", side_effect=lambda _s, _a, n, **_k: n),
        patch("src.pay_notes.parts9.fetch_bills_for_note", return_value=bills),
    ):
        out = create_pay_note(
            settings=SETTINGS, acctno="7KCY", acctname="KCY", noteno="7KCY11/69",
            billnos=[b["BILLNO"] for b in bills], engine=eng,
        )
    return out, eng


def test_create_note_stores_vat_and_mixes_with_vat_bills():
    out, eng = _create([GR, VAT_BILL])
    assert out["billamt"] == pytest.approx(4130.0)
    assert out["jourmode"] == "1"
    header = eng.header_write()
    assert header["billamt"] == pytest.approx(4130.0)
    assert header["jourmode"] == "1"


def test_create_note_still_refuses_an_unmatched_gr_with_vat_bills():
    with pytest.raises(PayNoteWriteError) as err:
        _create([WAITING, VAT_BILL])
    assert err.value.code == "mixed_jourmode"


def test_create_note_writes_nothing_when_the_match_cannot_be_read(supabase):
    supabase.side_effect = RuntimeError("down")
    with pytest.raises(PayNoteWriteError) as err:
        _create([GR])
    assert err.value.code == "tax_match_unavailable"


def test_saving_an_older_note_picks_up_the_vat():
    eng = _Engine()
    with (
        patch("src.pay_notes.parts9.list_note_bills", return_value=[GR]),
        patch("src.pay_notes.parts9.fetch_bills_for_note", return_value=[GR]),
    ):
        out = update_pay_note(
            settings=SETTINGS, acctno="7KCY", noteno="7KCY11/69",
            billnos=["GR26100351"], engine=eng,
        )
    assert out["billamt"] == pytest.approx(3060.0)
    header = eng.header_write()
    assert (header["billamt"], header["jourmode"]) == (pytest.approx(3060.0), "1")


def test_bill_picker_api_shows_the_amount_the_note_will_store():
    from fastapi.testclient import TestClient

    from app.pay_notes_app import app

    with (
        patch("app.routers.pay_notes._require_api", return_value=(object(), None)),
        patch("app.routers.pay_notes._settings", return_value=PayNotesSettings()),
        patch("app.routers.pay_notes.list_pickable_bills", return_value=[GR]),
        patch("app.routers.pay_notes._with_vendor_bill_dates", side_effect=lambda _a, r, **_k: r),
    ):
        res = TestClient(app).get("/pay-notes/api/bills?acctno=7KCY")
    assert res.status_code == 200, res.text
    assert res.json()[0]["AFTERTAX"] == 3060.0
