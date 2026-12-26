"""Shared confirm-before-save dialog on pay-notes and receive-notes."""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from src.pay_notes.pay_confirm import PAY_CONFIRM_JS
from src.pay_notes.ui import page as pay_page
from src.receive_notes.ui import page as receive_page

PAGES = {"pay": pay_page, "receive": receive_page}


def _node(program: str):
    node = shutil.which("node")
    assert node, "node is required to check the payment confirm flow"
    return json.loads(subprocess.check_output([node, "-e", program], text=True))


def _block(html: str, start: str, end: str) -> str:
    at = html.index(start)
    return html[at : html.index(end, at)]


@pytest.mark.parametrize("name", PAGES)
def test_both_pages_embed_the_same_confirm_dialog(name):
    html = PAGES[name](user_name="x", site="HQ", write_enabled=True)
    assert "__PAY_CONFIRM" not in html
    assert html.count('id="dlgPayConfirm"') == 1
    assert PAY_CONFIRM_JS in html
    dialog = _block(html, '<dialog id="dlgPay"', "</dialog>")
    assert 'class="dlg-foot pay-foot"' in dialog
    assert dialog.count("data-pay-close") == 2
    assert dialog.count("data-pay-save") == 1


@pytest.mark.parametrize(
    "name,start,end,call",
    [
        ("pay", "$('btnConfirmPay').onclick", "let vendorTimer", "api('/vouchers'"),
        ("pay", "$('btnConfirmCashBuy')?.addEventListener", "async function loadPending", "api('/cash-buy/settle'"),
        ("receive", "$('btnConfirmPay').onclick", "$('btnClosePay').onclick", "api('/vouchers'"),
    ],
)
def test_save_confirms_and_locks_before_the_request(name, start, end, call):
    html = PAGES[name](user_name="x", site="HQ", write_enabled=True)
    flow = _block(html, start, end)
    order = [flow.index(s) for s in ("isPaySaving(", "await confirmPay({", "if (!ok) return;", "'saving')", call)]
    assert order == sorted(order)
    assert "'เลขใบวางบิล'" in flow and "amount:" in flow


def test_confirm_ignores_double_tap_and_saving_locks_the_dialog():
    program = (
        "const els = {};\n"
        "const el = () => { const on = {}; return {dataset: {}, disabled: false, open: false, textContent: '', innerHTML: '',\n"
        "  addEventListener(t, f) { on[t] = f; }, click() { if (!this.disabled) on.click(); },\n"
        "  showModal() { this.open = true; }, close() { this.open = false; on.close && on.close(); }}; };\n"
        "const $ = id => els[id] || (els[id] = el());\n"
        "const esc = String, fmtMoney = n => n.toFixed(2);\n"
        "const document = {querySelectorAll: () => [], addEventListener() {}};\n"
        f"{PAY_CONFIRM_JS}\n"
        "const ask = () => confirmPay({title: 't', rows: [['k', 'v']], amountLabel: 'a', amount: 5, note: 'n', okLabel: 'ok'});\n"
        "const sleep = ms => new Promise(r => setTimeout(r, ms));\n"
        "(async () => {\n"
        "  const out = {};\n"
        "  let first = ask();\n"
        "  out.second = await ask();\n"
        "  $('btnPayConfirmOk').click();\n"
        "  out.openAfterDoubleTap = $('dlgPayConfirm').open;\n"
        "  await sleep(PAY_CONFIRM_ARM_MS + 50);\n"
        "  $('btnPayConfirmOk').click();\n"
        "  out.ok = await first;\n"
        "  first = ask(); $('btnPayConfirmBack').click(); out.back = await first;\n"
        "  first = ask(); $('dlgPayConfirm').close(); out.escape = await first;\n"
        "  const save = el(), close = el(); save.textContent = 'save';\n"
        "  Object.assign($('dlgPay'), {querySelector: () => save, querySelectorAll: () => [close]});\n"
        "  const state = s => { setPayState('dlgPay', s); return [save.disabled, close.disabled, save.textContent, reopenIfPaySaving('dlgPay')]; };\n"
        "  out.states = ['saving', 'waiting', ''].map(state);\n"
        "  console.log(JSON.stringify(out));\n"
        "})();\n"
    )
    assert _node(program) == {
        "second": False,
        "openAfterDoubleTap": True,
        "ok": True,
        "back": False,
        "escape": False,
        "states": [
            [True, True, "กำลังบันทึก…", True],
            [True, False, "save", False],
            [False, False, "save", False],
        ],
    }


def test_receive_confirm_lists_channels_and_keeps_tiger_as_the_cash_proof():
    html = receive_page(user_name="x", site="HQ", write_enabled=True)
    program = (
        _block(html, "function settleLabel", "function noteSettleMethod")
        + "const fmtMoney = n => n.toFixed(2);\n"
        + _block(html, "function payMethodSummary", "$('btnConfirmPay').onclick")
        + "const multi = {settle_method: 'multi', channels: [{settle_method: 'cash', amount: 500},"
        " {settle_method: 'cheque', amount: 250, chkno: 'C1'}]};\n"
        "console.log(JSON.stringify([payMethodSummary(multi), payConfirmNoteText(multi, false),"
        " payConfirmNoteText({settle_method: 'cash'}, true), payConfirmNoteText({settle_method: 'transfer'}, false)]));\n"
    )
    summary, multi, refund, transfer = _node(program)
    assert summary == "เงินสด 500.00 + เช็ค 250.00 (เลขที่ C1)"
    assert "Tiger ยืนยันรับเงินจริง" in multi
    assert "Tiger ยืนยันจ่ายเงินจริง" in refund
    assert "Tiger" not in transfer
