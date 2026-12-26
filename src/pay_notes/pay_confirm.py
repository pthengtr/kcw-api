"""Shared "confirm before saving a payment" UI for pay-notes and receive-notes.

Both pages embed the same CSS, dialog and script so staff see one pattern. The
host page supplies `$`, `esc` and `fmtMoney`. In a payment dialog, mark the save
button with `data-pay-save` and every close/cancel button with `data-pay-close`.
"""

from __future__ import annotations

PAY_CONFIRM_CSS = """
.dlg-foot.pay-foot {
  justify-content:space-between; gap:1.75rem;
  border-top:1px solid var(--line); padding-top:.9rem;
}
.pay-foot .btn.primary { min-width:11rem; }
.dlg-x:disabled { opacity:.35; cursor:not-allowed; }
#dlgPayConfirm { max-width:28rem; }
#dlgPayConfirm .sum-box { grid-template-columns:1fr; margin-bottom:.75rem; }
#dlgPayConfirm .sum-box > div { display:flex; justify-content:space-between; gap:1rem; }
#dlgPayConfirm .sum-box .k { flex:0 0 auto; font-size:.85rem; }
#dlgPayConfirm .sum-box .v { margin:0; text-align:right; overflow-wrap:anywhere; }
#dlgPayConfirm .sum-box .net .v { font-size:1.2rem; }
@media (max-width: 640px) {
  #dlgPayConfirm { max-width:none; }
}
"""

PAY_CONFIRM_DIALOG = """<dialog id="dlgPayConfirm" class="dlg" aria-labelledby="payConfirmTitle">
  <div class="dlg-head"><h2 id="payConfirmTitle">ยืนยันก่อนบันทึก</h2></div>
  <div class="dlg-body">
    <div class="sum-box" id="payConfirmRows"></div>
    <p class="ai-panel ai-warn" id="payConfirmNote" style="margin:0"></p>
  </div>
  <div class="dlg-foot pay-foot">
    <button type="button" class="btn ghost" id="btnPayConfirmBack">กลับไปแก้ไข</button>
    <button type="button" class="btn primary" id="btnPayConfirmOk">ยืนยัน</button>
  </div>
</dialog>"""

PAY_CONFIRM_JS = """
// The confirm button lands where the save button was, so a double tap must not pass through it.
const PAY_CONFIRM_ARM_MS = 600;
let payConfirmResolve = null;
let payConfirmTimer = null;
function closePayConfirm(ok) {
  const done = payConfirmResolve;
  payConfirmResolve = null;
  clearTimeout(payConfirmTimer);
  if ($('dlgPayConfirm').open) $('dlgPayConfirm').close();
  if (done) done(ok);
}
function confirmPay({ title, rows, amountLabel, amount, note, okLabel }) {
  if (payConfirmResolve) return Promise.resolve(false);
  $('payConfirmTitle').textContent = title;
  $('payConfirmRows').innerHTML = rows.map(([k, v]) =>
    `<div><div class="k">${esc(k)}</div><div class="v">${esc(v || '—')}</div></div>`
  ).join('') + `<div class="net"><div class="k">${esc(amountLabel)}</div><div class="v">${fmtMoney(amount)} บาท</div></div>`;
  $('payConfirmNote').textContent = note;
  const ok = $('btnPayConfirmOk');
  ok.textContent = okLabel;
  ok.disabled = true;
  return new Promise((resolve) => {
    payConfirmResolve = resolve;
    $('dlgPayConfirm').showModal();
    payConfirmTimer = setTimeout(() => { ok.disabled = false; }, PAY_CONFIRM_ARM_MS);
  });
}
$('btnPayConfirmOk').addEventListener('click', () => closePayConfirm(true));
$('btnPayConfirmBack').addEventListener('click', () => closePayConfirm(false));
$('dlgPayConfirm').addEventListener('close', () => closePayConfirm(false));

// '' = ready, 'saving' = request in flight (dialog locked), 'waiting' = saved, save button stays off.
const payStates = {};
function isPaySaving(dlgId) { return payStates[dlgId] === 'saving'; }
function setPayState(dlgId, state) {
  const dlg = $(dlgId);
  payStates[dlgId] = state;
  dlg.querySelectorAll('[data-pay-close]').forEach(b => { b.disabled = state === 'saving'; });
  const save = dlg.querySelector('[data-pay-save]');
  save.disabled = !!state;
  if (state === 'saving') {
    if (!save.dataset.label) save.dataset.label = save.textContent;
    save.textContent = 'กำลังบันทึก…';
  } else if (save.dataset.label) {
    save.textContent = save.dataset.label;
    delete save.dataset.label;
  }
}
// A browser can still force a dialog shut; show the running save again instead of starting another.
function reopenIfPaySaving(dlgId) {
  if (!isPaySaving(dlgId)) return false;
  if (!$(dlgId).open) $(dlgId).showModal();
  return true;
}
document.querySelectorAll('dialog').forEach(dlg => {
  dlg.addEventListener('cancel', (e) => { if (isPaySaving(dlg.id)) e.preventDefault(); });
});
document.addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && Object.keys(payStates).some(isPaySaving)) e.preventDefault();
});
"""


def embed_pay_confirm(html: str) -> str:
    return (
        html.replace("/*__PAY_CONFIRM_CSS__*/", PAY_CONFIRM_CSS)
        .replace("<!--__PAY_CONFIRM_DIALOG__-->", PAY_CONFIRM_DIALOG)
        .replace("/*__PAY_CONFIRM_JS__*/", PAY_CONFIRM_JS)
    )
