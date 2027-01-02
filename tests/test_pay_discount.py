"""Payment-day discount and the amount check before closing AP/AR debt."""

from __future__ import annotations

import json
import shutil
import subprocess
from contextlib import contextmanager

import pytest
from fastapi.responses import JSONResponse

from app.routers import pay_notes as ap
from app.routers import receive_notes as ar
from src.pay_notes import writer as ap_writer
from src.pay_notes.config import PayNotesSettings
from src.pay_notes.pay_confirm import PAY_DISCOUNT_JS
from src.pay_notes.pay_discount import resolve_pay_discount, split_voucher_discount
from src.pay_notes.ui import page as ap_page
from src.receive_notes import parts9 as ar_parts9
from src.receive_notes import service
from src.receive_notes import writer as ar_writer
from src.receive_notes.config import ReceiveNotesSettings
from src.receive_notes.ui import page as ar_page
from src.stock_check.auth import StockCheckIdentity

BILL = 106205.40  # BN6912-004
PAID = 106195.00
KEY = {"acctno": "7TEST", "noteno": "BN6912-004"}
IDENT = StockCheckIdentity(line_user_id="u1", display_name="Tester", branch="HQ", app="x")


class _Res:
    def __init__(self, row=None):
        self.row = row
        self.rowcount = 1

    def mappings(self):
        return self

    def first(self):
        return self.row


class FakeKss:
    """Just enough PVMAS/RVMAS, PIMAS/SIMAS and BPDET/BRDET for the real writers."""

    def __init__(self, billamt=BILL):
        self.h = {"ID": 1, "JOURMODE": "1", "BILLAMT": billamt, "VOUCED": "N", "VOUCNO": "", "PAID": "N"}
        self.bill_paid = False
        self.lines: list[dict] = []
        self.sql: list[str] = []
        self.seq = 0

    @contextmanager
    def begin(self):
        yield self

    def execute(self, stmt, params=None):
        sql = " ".join(str(stmt).split())
        self.sql.append(sql)
        p = params or {}
        if "MAX(v)" in sql:
            self.seq += 1
            return _Res({"max_no": f"{p['pat'][:-1]}{self.seq:03d}"})
        if sql.startswith("SELECT"):
            return _Res(dict(self.h))
        if sql.startswith("INSERT"):
            self.lines.append({"CHKAMT": p["chkamt"], "CHKNO": p["chkno"], "VOUCNO": p["voucno"], "CANCELED": "N"})
        elif "IMAS" in sql.split("SET")[0]:
            self.bill_paid = "PAID = 'Y'" in sql
        elif "VMAS" in sql.split("SET")[0]:
            if "VOUCED = 'Y'," in sql:
                self.h.update(VOUCED="Y", VOUCNO=p["voucno"], DISCOUNT=p["discount"], NETAMT=p["netamt"], PAID="Y")
            else:
                self.h.update(VOUCED="N", VOUCNO="", DISCOUNT=None, NETAMT=None, PAID="N")
        else:
            for line in self.lines:
                if line["VOUCNO"] == p["voucno"]:
                    line["CANCELED"] = "Y"
        return _Res()

    def header(self, *_a, **_k):
        return {**self.h, **KEY, "acctname": "T", "voucno": self.h["VOUCNO"]}

    def live(self):
        return [line for line in self.lines if line["CANCELED"] == "N"]


def _out(res):
    if isinstance(res, JSONResponse):
        return res.status_code, json.loads(res.body)
    return 200, res


class Side:
    def __init__(self, kind, mp, billamt=BILL, disc=0.0):
        self.kind = kind
        self.kss = FakeKss(billamt)
        self.rem = {**KEY, "bank_id": "b1", "discount_amount": disc, "status": "open"}
        self.history: list[dict] = []
        self.receipts: dict[str, dict] = {}
        self.attempts: dict[str, dict] = {}
        self.existing_vo = None
        r = self.r = ap if kind == "ap" else ar

        def put(mod, **fns):
            for name, fn in fns.items():
                mp.setattr(mod, name, fn)

        def patch_rem(_c, _a, _n, patch):
            self.rem.update(patch)
            return dict(self.rem)

        def hist(_c, row):
            self.history.append(row)
            return row

        get_rem = lambda *_a: dict(self.rem)  # noqa: E731
        put(r, _require_api=lambda _q: (IDENT, None), get_note_header=self.kss.header, list_folder=lambda *_a: [])
        if kind == "ap":
            self.settings = PayNotesSettings(pay_notes_write_enabled=True)
            put(ap_writer, _writer_engine=lambda _s: self.kss)
            put(r, _settings=lambda: self.settings, get_pay_notes_supabase_client=object,
                get_reminder=get_rem, get_vendor_bank=lambda *_a: {"bank_id": "b1"},
                patch_reminder=patch_rem, insert_payment_cancel=hist)
            return

        self.settings = ReceiveNotesSettings(RECEIVE_NOTES_WRITE_ENABLED=True, RECEIVE_NOTES_SITE="HQ")
        bills = lambda *_a, **_k: [{"BILLNO": "B1", "AFTERTAX": billamt, "JOURMODE": "1"}]  # noqa: E731
        put(ar_writer, _writer_engine=lambda _s: self.kss)
        put(ar_parts9, fetch_bills_for_receive=bills, get_voucher_header=lambda *_a, **_k: dict(self.kss.h))
        put(r, _settings=lambda: self.settings, get_receive_notes_supabase_client=object,
            reopen_note_after_external_voucher_delete=lambda **_k: None, get_note=get_rem,
            patch_note=patch_rem, list_note_bills=bills, insert_receipt_cancel=hist,
            existing_voucno_for_note_bills=lambda *_a: self.existing_vo,
            can_cancel_receive_receipt=lambda _u: True)

        def insert(_c, row):
            rid = f"r{len(self.receipts) + 1}"
            self.receipts[rid] = {**row, "id": rid}
            return self.receipts[rid]

        def patch_r(_c, rid, patch):
            self.receipts[rid].update(patch)

        def get_r(_c, rid):
            return dict(self.receipts[rid])

        def by_vo(_c, vo):
            return next((x for x in self.receipts.values() if x.get("voucno") == vo), None)

        def pending(*_a):
            return next((x for x in self.receipts.values() if x["workflow_status"] == "awaiting_tiger"), None)

        def prior(_c, _b):
            live = [x for x in self.receipts.values() if x["workflow_status"] not in ("failed", "awaiting_tiger")]
            return {"B1": sum(b["allocate_amt"] for x in live for b in x["receipt_bill"])}

        def tiger(*, receipt_id, amount, **_k):
            self.attempts[receipt_id] = {"id": "t" + receipt_id, "status": "pending", "amount": amount,
                                         "tiger_payment_no": "PA1"}
            return self.attempts[receipt_id]

        put(r, get_receipt_by_voucno=by_vo, patch_receipt=patch_r)
        mp.setattr("src.receive_notes.db.get_receipt", get_r)
        put(service, get_receive_notes_settings=lambda: self.settings,
            get_receive_notes_supabase_client=object, fetch_bills_for_receive=bills,
            prior_allocations_for_bills=prior, insert_receipt=insert, patch_receipt=patch_r,
            get_receipt=get_r, patch_note=patch_rem, get_pending_tiger_receipt_for_note=pending,
            list_receipts_for_note=lambda *_a: list(self.receipts.values()),
            insert_receipt_bills=lambda _c, rows: self.receipts[rows[0]["receipt_id"]].update(receipt_bill=rows),
            insert_receipt_channels=lambda _c, rows: self.receipts[rows[0]["receipt_id"]].update(receipt_channel=rows),
            start_ar_cash_attempt=tiger, get_ar_attempt=self.attempts.get)

    def pay(self, amount, extra=None, **kw):
        body = {**KEY, "chkamt": amount, "chkdate": "2026-12-29", **kw}
        if extra is not None:
            body["pay_discount"] = extra
        return _out(self.r.api_create_voucher(None, self.r.VoucherCreate(**body)))

    def cancel(self):
        return _out(self.r.api_cancel_voucher(None, self.r.VoucherCancel(**KEY, reason="retry")))

    def totals(self):
        return self.r._note_totals(self.kss.header(), self.rem)

    def assert_closed(self, disc, net):
        assert self.kss.h["PAID"] == "Y" and self.kss.bill_paid
        assert (self.kss.h["DISCOUNT"] or 0) == disc
        assert self.kss.h["NETAMT"] == net
        assert round(sum(line["CHKAMT"] for line in self.kss.live()), 2) == net

    def assert_open(self):
        assert self.kss.h["PAID"] == "N" and not self.kss.bill_paid and not self.kss.live()


@pytest.fixture(params=["ap", "ar"])
def side(request, monkeypatch):
    return lambda **kw: Side(request.param, monkeypatch, **kw)


@pytest.fixture
def recv(monkeypatch):
    return lambda **kw: Side("ar", monkeypatch, **kw)


def test_bn6912_004_closes_at_the_statement_amount(side):
    s = side()
    status, body = s.pay(PAID, 10.40)
    assert status == 200, body
    s.assert_closed(10.40, PAID)
    assert (body["note_discount"], body["pay_discount"]) == (0, 10.40)
    t = s.totals()
    assert (t["billamt"], t["note_discount"], t["pay_discount"], t["netamt"]) == (BILL, 0, 10.40, PAID)
    assert s.rem["discount_amount"] == 0
    # Only the voucher header, the paid stamp and the payment lines are written.
    writes = [q for q in s.kss.sql if not q.startswith("SELECT")]
    assert len(writes) == 3
    assert not any(w in q for q in writes for w in ("AFTERTAX", "TAX", "ICMAS", "COST"))


@pytest.mark.parametrize("disc", [1000.0, -0.01, -10.40])
def test_adds_to_the_note_discount_once(side, disc):
    s = side(disc=disc)
    total, net = round(disc + 10.40, 2), round(BILL - disc - 10.40, 2)
    assert s.pay(net, 10.40)[0] == 200
    s.assert_closed(total, net)
    t = s.totals()
    assert (t["note_discount"], t["pay_discount"], t["netamt"]) == (disc, 10.40, net)
    assert s.rem["discount_amount"] == disc


@pytest.mark.parametrize("disc", [0.0, 500.0])
def test_no_extra_discount_keeps_the_old_flow(side, disc):
    s = side(disc=disc)
    assert s.pay(round(BILL - disc, 2))[0] == 200
    s.assert_closed(disc, round(BILL - disc, 2))
    assert (s.totals()["note_discount"], s.totals()["pay_discount"]) == (disc, 0)


@pytest.mark.parametrize("amount,extra", [(PAID, None), (PAID, 0), (PAID, 5), (BILL + 1, None)])
def test_mismatch_never_closes_or_becomes_a_discount(side, amount, extra):
    s = side()
    assert s.pay(amount, extra)[0] == 400
    s.assert_open()


@pytest.mark.parametrize("extra", [900.0, 950.0, 2000.0, -5.0])
def test_invalid_extra_discount_is_rejected(side, extra):
    s = side(billamt=1000.0, disc=100.0)
    status, body = s.pay(0, extra)
    assert status == 400 and body["code"] == "validation"
    s.assert_open()


def test_duplicate_cancel_and_retry(side):
    s = side(disc=100.0)
    net = round(BILL - 110.40, 2)
    status, first = s.pay(net, 10.40)
    assert status == 200
    assert s.pay(net, 10.40)[0] in (400, 409)
    s.assert_closed(110.40, net)
    assert s.cancel()[0] == 200
    s.assert_open()
    snap = s.history[0]["snapshot"]
    assert (snap["note_discount"], snap["pay_discount"]) == (100.0, 10.40)
    t = s.totals()
    assert (t["pay_discount"], t["netamt"]) == (0, round(BILL - 100, 2))
    status, again = s.pay(net, 10.40)
    assert status == 200 and again["voucno"] != first["voucno"]
    s.assert_closed(110.40, net)


def test_ap_writer_checks_every_channel(monkeypatch):
    s = Side("ap", monkeypatch, billamt=1000.0)

    def write(*amounts):
        return ap_writer.create_voucher(settings=s.settings, **KEY, discount=10.0,
                                        bpdet_lines=[{"chkamt": a} for a in amounts])

    with pytest.raises(ap_writer.PayNoteWriteError) as err:
        write(500, 400)
    assert err.value.code == "channel_mismatch"
    s.assert_open()
    write(500, 490)
    s.assert_closed(10.0, 990.0)


def _multi(transfer, cheque):
    return {"settle_method": "multi", "channels": [
        {"settle_method": "transfer", "amount": transfer},
        {"settle_method": "cheque", "amount": cheque, "chkno": "123"},
    ]}


def test_ar_multi_channel(recv):
    s = recv()
    status, body = s.pay(PAID, **_multi(100000, 6195))
    assert status == 409 and body["code"] == "channel_mismatch"
    s.assert_open()
    assert not s.receipts
    assert s.pay(PAID, 10.40, **_multi(100000, 6195))[0] == 200
    s.assert_closed(10.40, PAID)


def test_ar_tiger_cash_cancel_retry_and_resume(recv):
    s = recv()
    assert s.pay(PAID, settle_method="cash")[0] == 400
    assert not s.attempts

    status, body = s.pay(PAID, 10.40, settle_method="cash")
    assert status == 200 and body["awaiting_tiger"] and body["cash_amt"] == PAID
    assert body["pay_discount"] == 10.40
    s.assert_open()
    # Reopening the dialog resumes the same charge with its stored discount.
    _, again = s.pay(BILL, settle_method="cash")
    assert again["receipt_id"] == body["receipt_id"] and again["pay_discount"] == 10.40
    assert len(s.attempts) == 1

    s.attempts[body["receipt_id"]]["status"] = "cancelled"
    assert _out(ar.api_tiger_voucher_status(None, body["receipt_id"]))[0] == 409
    s.assert_open()

    _, retry = s.pay(PAID, 10.40, settle_method="cash")
    s.attempts[retry["receipt_id"]]["status"] = "success"
    status, done = _out(ar.api_tiger_voucher_status(None, retry["receipt_id"]))
    assert status == 200 and done["pay_discount"] == 10.40
    _out(ar.api_tiger_voucher_status(None, retry["receipt_id"]))
    s.assert_closed(10.40, PAID)


def test_ar_refund_keeps_its_flow(recv, monkeypatch):
    s = recv(billamt=-500.0)
    calls = []

    def refund(**kw):
        calls.append(kw)
        return {"kss": {"partial": True}, "remaining_refund": 300.0}

    monkeypatch.setattr(ar, "start_note_refund", refund)
    assert s.pay(200, 10)[0] == 400 and not calls
    assert s.pay(200, settle_method="cash")[0] == 200
    assert calls[0]["refund_amt"] == 200 and calls[0]["discount"] == 0


def test_ar_guards_adopted_and_closed_receipts(recv):
    s = recv()
    s.existing_vo = "RC6912-001"
    assert s.pay(PAID, 10.40)[0] == 409
    s.existing_vo = None
    s.pay(PAID, 10.40)
    res = ar.api_reminder_patch(None, KEY["acctno"], KEY["noteno"], ar.ReminderPatch(discount_input=5))
    assert _out(res)[0] == 409


def test_helpers():
    for bad in (float("nan"), float("inf"), "x"):
        with pytest.raises(ValueError):
            resolve_pay_discount(100, 0, bad)
    assert split_voucher_discount(10, None) == {"note_discount": 10, "pay_discount": 0}
    assert split_voucher_discount(5, {"discount_amount": 8}) == {"note_discount": 5, "pay_discount": 0}


@pytest.mark.parametrize("page", [ap_page, ar_page])
def test_pages_embed_the_field(page):
    html = page(user_name="x", site="HQ", write_enabled=True)
    assert "__PAY_DISCOUNT" not in html
    assert html.count('id="payExtraDisc"') == 1
    assert "ส่วนลด ณ วันชำระเงิน" in html and "checkPayDiscount()) return;" in html


def test_ui_logic():
    program = (
        "const els = {};\n"
        "const $ = id => els[id] || (els[id] = {value: '', textContent: '', innerHTML: '',"
        " classList: {toggle() {}}, addEventListener() {}});\n"
        "const esc = String, fmtMoney = n => n.toFixed(2);\n"
        f"const payTarget = {{billamt: {BILL}, discount: 0, netamt: {BILL}}};\n"
        "const payActualAmount = () => Number($('payChkamt').value), onPayNetChanged = () => {};\n"
        f"{PAY_DISCOUNT_JS}\n"
        f"$('payChkamt').value = '{BILL}'; resetPayDiscount();\n"
        "const set = v => { $('payExtraDisc').value = v; onPayExtraInput(); };\n"
        "const out = [$('payExtraDisc').value];\n"
        "set('10.40'); out.push($('payChkamt').value, checkPayDiscount(), payDiscountConfirmRows().length);\n"
        "set('0'); $('payChkamt').value = '106195'; refreshPayActual();\n"
        "out.push(checkPayDiscount(), $('payExtraDisc').value);\n"
        "set('10.40'); out.push($('payChkamt').value, checkPayDiscount());\n"
        f"set('{BILL}'); out.push(checkPayDiscount());\n"
        "console.log(JSON.stringify(out));\n"
    )
    got = json.loads(subprocess.check_output([shutil.which("node"), "-e", program], text=True))
    assert got == ["0", "106195.00", True, 4, False, "0", "106195", True, False]
