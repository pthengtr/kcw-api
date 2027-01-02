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


PAY_DISCOUNT_FIELD = """<div id="payExtraWrap" style="margin-bottom:.75rem">
      <label class="lbl" for="payExtraDisc">ส่วนลด ณ วันชำระเงิน (บาท)</label>
      <input class="inp" id="payExtraDisc" type="number" inputmode="decimal" step="0.01" min="0" value="0"/>
      <p class="date-hint">ใส่เฉพาะส่วนลดที่ตกลงจริงเพิ่มจากใบวางบิล · ยอดใบวางบิลเดิมไม่เปลี่ยน · ห้ามใช้แทนการจ่ายบางส่วน หัก ณ ที่จ่าย หรือใบลดหนี้</p>
      <p class="err hidden" id="payDiffMsg"></p>
    </div>"""

PAY_DISCOUNT_JS = """
// Payment-day discount. The host page supplies payTarget, payActualAmount() and onPayNetChanged(prevNet).
const round2 = n => Math.round((Number(n) || 0) * 100) / 100;
function payBaseNet() { return round2(payTarget.billamt - payTarget.discount); }
function payExtraValue() { return round2($('payExtraDisc').value); }
function payExtraError() {
  if (payTarget.is_refund) return '';
  const extra = payExtraValue();
  if (extra < 0) return 'ส่วนลด ณ วันชำระเงินต้องไม่ติดลบ';
  if (extra > 0 && extra >= payBaseNet()) return `ส่วนลด ณ วันชำระเงินต้องน้อยกว่ายอดที่ต้องชำระ ${fmtMoney(payBaseNet())}`;
  return '';
}
function payMismatchError() {
  if (payTarget.is_refund) return '';
  const paid = round2(payActualAmount());
  const diff = round2(paid - payTarget.netamt);
  if (Math.abs(diff) <= 0.01) return '';
  return `ยอดจริง ${fmtMoney(paid)} ${diff < 0 ? 'ขาด' : 'เกิน'} ${fmtMoney(Math.abs(diff))} จากยอดสุทธิ ${fmtMoney(payTarget.netamt)} — ปิดหนี้ไม่ได้`;
}
function refreshPayActual() {
  if (!payTarget) return;
  $('payActualAmt').textContent = fmtMoney(payActualAmount());
  const msg = payExtraError() || payMismatchError();
  $('payDiffMsg').textContent = msg;
  $('payDiffMsg').classList.toggle('hidden', !msg);
}
function resetPayDiscount() {
  payTarget.netamt = round2(payTarget.netamt);
  $('payExtraDisc').value = '0';
  const off = !!payTarget.is_refund || payBaseNet() <= 0;
  $('payExtraWrap').classList.toggle('hidden', off);
  $('payExtraSumWrap').classList.toggle('hidden', off);
  $('payActualSumWrap').classList.toggle('hidden', !!payTarget.is_refund);
  $('payExtraAmt').textContent = fmtMoney(0);
  refreshPayActual();
}
function onPayExtraInput() {
  if (!payTarget || payTarget.is_refund) return;
  const prev = payTarget.netamt;
  const extra = payExtraError() ? 0 : payExtraValue();
  payTarget.netamt = round2(payBaseNet() - extra);
  $('payExtraAmt').textContent = fmtMoney(extra);
  $('payNetAmt').textContent = fmtMoney(payTarget.netamt);
  // Follow the net only while staff have not typed their own amount.
  if (Math.abs(round2($('payChkamt').value) - prev) < 0.005) $('payChkamt').value = payTarget.netamt.toFixed(2);
  onPayNetChanged(prev);
  refreshPayActual();
}
function payDiscountConfirmRows() {
  const extra = payExtraValue();
  if (payTarget.is_refund || !(extra > 0)) return [];
  return [
    ['ยอดบิล', fmtMoney(payTarget.billamt)],
    ['ส่วนลดเดิม (ใบวางบิล)', fmtMoney(payTarget.discount)],
    ['ส่วนลด ณ วันชำระเงิน', fmtMoney(extra)],
    ['ยอดสุทธิ', fmtMoney(payTarget.netamt)],
  ];
}
function payDiscountConfirmNote(note) {
  const extra = payExtraValue();
  return (!payTarget.is_refund && extra > 0)
    ? `ยืนยันว่า ${fmtMoney(extra)} บาทเป็นส่วนลดที่ตกลงจริง · ${note}` : note;
}
function checkPayDiscount() {
  const msg = payExtraError() || payMismatchError();
  if (msg) $('payMsg').innerHTML = `<p class="err">${esc(msg)}</p>`;
  return !msg;
}
$('payExtraDisc').addEventListener('input', onPayExtraInput);
$('payChkamt').addEventListener('input', refreshPayActual);
"""


def embed_pay_confirm(html: str) -> str:
    return (
        html.replace("/*__PAY_CONFIRM_CSS__*/", PAY_CONFIRM_CSS)
        .replace("<!--__PAY_CONFIRM_DIALOG__-->", PAY_CONFIRM_DIALOG)
        .replace("/*__PAY_CONFIRM_JS__*/", PAY_CONFIRM_JS + PAY_DISCOUNT_JS)
        .replace("<!--__PAY_DISCOUNT_FIELD__-->", PAY_DISCOUNT_FIELD)
    )
