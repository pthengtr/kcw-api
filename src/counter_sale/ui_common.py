"""Shared CSS / JS snippets for counter-sale UIs (cash, credit, special, backorder)."""

from __future__ import annotations

# Sales-group service accents (HQ + SYP share the same hex).
ACCENT_CASH = "#28766E"  # ขายสด
ACCENT_CREDIT = "#456E9E"  # ขายเชื่อ
ACCENT_SPECIAL = "#7665A0"  # สั่งพิเศษ
ACCENT_BACKORDER = "#64748B"  # รอสินค้า

# Mobile-first shell — service accent drives header / primary / selected tabs.
CSS = r"""
:root{
  --bronze:#8B632F;--green:#166534;--bad:#b42318;--warn:#9a3412;
  --line:#dbe3ef;--muted:#64748b;--text:#0f172a;--bg:#F6F2EB;--card:#fff;
  --bad-bg:#fef3f2;--warn-bg:#fff7ed;--ok-bg:#dcfce7;--wash:#f0fdf4;
}
*{box-sizing:border-box}
html,body{margin:0;min-height:100%}
body{font-family:Prompt,"Noto Sans Thai",system-ui,sans-serif;background:var(--bg);color:var(--text);-webkit-tap-highlight-color:transparent}
a{color:var(--bronze);font-weight:600}
header.top{position:sticky;top:0;z-index:20;background:var(--bronze);color:#fff;padding:max(10px,env(safe-area-inset-top)) 12px 10px}
header.top h1{margin:0;font-size:17px;font-weight:650}
header.top .sub{margin:2px 0 0;font-size:12px;opacity:.92}
header.top .chrome{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-top:8px}
header.top select,header.top input{border:0;border-radius:8px;padding:6px 8px;font:inherit;font-size:12px;min-height:34px;max-width:100%}
.badge{display:inline-flex;align-items:center;gap:4px;background:rgba(255,255,255,.18);border-radius:999px;padding:3px 9px;font-size:12px;font-weight:600}
.tabs{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px}
.tabs button{flex:1;min-width:4.5rem;min-height:36px;border:1px solid rgba(255,255,255,.45);background:transparent;color:#fff;border-radius:999px;padding:6px 10px;font:inherit;font-size:13px;font-weight:600;cursor:pointer}
.tabs button.on{background:#fff;color:var(--bronze);border-color:#fff}
main{padding:10px 10px calc(120px + env(safe-area-inset-bottom));max-width:720px;margin:0 auto}
.panel{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:12px;margin-bottom:10px}
.row{display:flex;gap:8px;flex-wrap:wrap;align-items:end}
.field{display:grid;gap:3px;font-size:13px;flex:1;min-width:7rem}
.field > span{color:#475467;font-size:11px}
input,select,button,textarea{font:inherit;color:var(--text)}
input,select,textarea{border:1px solid #d0d5dd;border-radius:10px;padding:9px 11px;background:#fff;min-width:0;width:100%}
button,.btn{border:0;border-radius:10px;padding:9px 12px;background:var(--bronze);color:#fff;font-weight:600;cursor:pointer}
button.ghost,.btn.ghost{background:#fff;color:#334155;border:1px solid #d0d5dd}
button.ok,.btn.ok{background:var(--green);color:#fff}
button.danger{background:#fff;color:var(--bad);border:1px solid #fda29b}
button:disabled{opacity:.55;cursor:default}
.scan{width:100%;font-size:16px;min-height:48px;font-weight:600}
.scan-row{display:flex;gap:8px;align-items:stretch}
.scan-row .scan{flex:1;min-width:0}
.scan-row .btn-search{flex-shrink:0;min-width:3rem;min-height:48px;padding:0 14px;font-size:14px}
.hits{display:grid;gap:6px;margin-top:8px;max-height:40vh;overflow:auto}
.hits button{text-align:left;background:#fff;color:var(--text);border:1px solid var(--line);font-weight:500}
.hits button .s{display:block;font-size:12px;color:var(--muted);font-weight:400}
dialog.prod-search{
  border:0;border-radius:16px;padding:0;width:min(720px,96vw);max-width:96vw;
  height:min(88vh,820px);max-height:88vh;margin:auto;overflow:hidden;
  box-shadow:0 20px 50px rgba(15,23,42,.25);
}
dialog.prod-search::backdrop{background:rgba(15,23,42,.45)}
.prod-search-inner{display:flex;flex-direction:column;height:100%;min-height:0;background:var(--card)}
.prod-search-head{display:flex;gap:8px;align-items:center;padding:12px 12px 8px;border-bottom:1px solid var(--line);flex-shrink:0}
.prod-search-head h3{margin:0;font-size:16px;flex:1;min-width:0}
.prod-search-q{padding:10px 12px;border-bottom:1px solid var(--line);flex-shrink:0}
.prod-search-q input{width:100%;font-size:16px;min-height:44px;font-weight:600}
.prod-search-body{flex:1;min-height:0;overflow:auto;padding:10px 12px 14px;-webkit-overflow-scrolling:touch}
.prod-hit{display:grid;gap:4px;width:100%;text-align:left;background:#fff;color:var(--text);border:1px solid var(--line);border-radius:12px;padding:10px 12px;font-weight:500;margin:0 0 8px}
.prod-hit:last-child{margin-bottom:0}
.prod-hit .t{font-weight:650;font-size:14px;line-height:1.3}
.prod-hit .c{font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums}
.prod-hit .m{font-size:12px;color:#475467;line-height:1.35}
.prod-hit .p{display:flex;justify-content:space-between;gap:10px;align-items:baseline;margin-top:2px;font-size:13px}
.prod-hit .p .pr{font-weight:750;font-variant-numeric:tabular-nums;color:var(--green)}
@media(max-width:640px){
  dialog.prod-search{
    /* Prefer vh/dvh — bare 100% often collapses the dialog height in mobile WebViews. */
    width:100vw;max-width:100vw;height:100vh;max-height:100vh;height:100dvh;max-height:100dvh;
    border-radius:0;margin:0;
  }
}
.meta{color:var(--muted);font-size:12px}
.err{color:var(--bad);font-size:13px}
.ok{color:var(--green)}
.warn{color:var(--warn)}
.hidden{display:none!important}
.note{background:var(--warn-bg);color:var(--warn);border-radius:12px;padding:8px 10px;font-size:13px;line-height:1.4;margin:8px 0}
.note.bad{background:var(--bad-bg);color:var(--bad)}
.note.ok{background:var(--ok-bg);color:var(--green)}
.chip{display:inline-block;border-radius:999px;padding:2px 8px;font-size:11px;font-weight:650;background:#f2f4f7;color:#334155}
.chip.bad{background:var(--bad-bg);color:var(--bad)}
.chip.warn{background:var(--warn-bg);color:var(--warn)}
.chip.ok{background:var(--ok-bg);color:var(--green)}
.chip.muted{background:#f1f5f9;color:var(--muted)}
.cart{display:grid;gap:8px}
.line{border:1px solid var(--line);border-radius:12px;padding:10px;background:#fff}
.line.blocked{border-color:#fda29b;background:var(--bad-bg)}
.line .title{font-weight:650;font-size:14px;line-height:1.3}
.line .code{color:var(--muted);font-size:12px;font-variant-numeric:tabular-nums}
.line .acts{display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-top:8px}
.stepper{display:inline-flex;align-items:center;gap:0;border:1px solid #d0d5dd;border-radius:10px;overflow:hidden}
.stepper button{border-radius:0;min-width:36px;min-height:36px;padding:0;background:#f8fafc;color:var(--text);font-size:18px;line-height:1}
.stepper input{width:3.2rem;border:0;border-left:1px solid #d0d5dd;border-right:1px solid #d0d5dd;border-radius:0;text-align:center;padding:6px 2px;font-weight:650}
.price-in{width:5.5rem;text-align:right;padding:6px 8px;border-radius:8px;font-weight:650}
.price-btn{min-width:5.5rem;padding:6px 10px;border-radius:8px;font-weight:650;background:#f8fafc;color:var(--text);border:1px solid #d0d5dd;font-variant-numeric:tabular-nums;display:inline-flex;flex-direction:column;align-items:flex-end;gap:1px;line-height:1.15}
.price-btn .pre-vat{font-size:10px;font-weight:600;color:var(--muted)}
.price-tiers{display:grid;gap:8px;margin-top:4px}
.price-tiers button{text-align:left;background:#fff;color:var(--text);border:1px solid var(--line);font-weight:600;display:flex;justify-content:space-between;gap:10px;align-items:center}
.price-tiers button.on{outline:2px solid var(--bronze);background:var(--wash);color:var(--green)}
.price-tiers button .lab{font-size:13px}
.price-tiers button .val{font-variant-numeric:tabular-nums;font-size:14px}
.unit-pick{display:inline-flex;flex-wrap:nowrap;gap:4px;margin:4px 0 0;align-items:center}
.unit-pick button.unit{min-height:30px;border:1px solid #d0d5dd;background:#fff;border-radius:999px;padding:3px 9px;font-size:12px;font-weight:650;color:#334155}
.unit-pick button.unit.on{background:var(--bronze);color:#fff;border-color:var(--bronze)}
.unit-stock{display:block;margin-top:2px;font-size:11px;color:var(--muted);white-space:nowrap}
.amt{margin-left:auto;font-weight:700;font-variant-numeric:tabular-nums}
.footer{position:fixed;left:0;right:0;bottom:0;z-index:25;background:#fff;border-top:1px solid var(--line);padding:10px 12px calc(10px + env(safe-area-inset-bottom));display:flex;gap:10px;align-items:center;justify-content:space-between;box-shadow:0 -4px 16px rgba(15,23,42,.06)}
.footer .tot{font-size:13px;line-height:1.35;flex:1;min-width:0}
.footer .tot .n{font-size:20px;font-weight:750;font-variant-numeric:tabular-nums}
.footer .tot-row{display:flex;justify-content:space-between;gap:12px;align-items:baseline;color:var(--muted);font-size:12px;max-width:14rem}
.footer .tot-row span:last-child{font-variant-numeric:tabular-nums;font-weight:650;color:var(--text)}
.footer .tot-row.net{color:var(--text);margin-top:2px}
.footer .tot-row.net .n{font-size:20px;font-weight:750}
.footer button.pay{min-width:7.5rem;min-height:48px;font-size:16px;background:var(--green)}
.footer button.pay:disabled{background:#94a3b8}
.bill-tot{display:grid;gap:4px;margin:8px 0;font-size:13px}
.bill-tot .row{display:flex;justify-content:space-between;gap:12px;align-items:baseline;margin:0}
.bill-tot .row span:last-child{font-variant-numeric:tabular-nums;font-weight:650}
.bill-tot .row.net{font-size:15px;font-weight:700;margin-top:2px}
.sheet{border:0;border-radius:16px 16px 0 0;padding:16px 14px calc(16px + env(safe-area-inset-bottom));max-width:720px;width:100%;margin:0 auto 0;position:fixed;left:0;right:0;bottom:0}
.sheet::backdrop{background:rgba(15,23,42,.4)}
.sheet h3{margin:0 0 10px;font-size:16px}
.sheet .acts{display:flex;gap:8px;flex-wrap:wrap;margin-top:12px}
.list .card{border:1px solid var(--line);border-radius:12px;padding:10px;margin-top:8px;background:#fff}
.list .card .h{display:flex;justify-content:space-between;gap:8px;align-items:flex-start}
.list .card .t{font-weight:650}
.empty{color:var(--muted);text-align:center;padding:24px 12px;font-size:14px}
.tender-grid{display:grid;grid-template-columns:1fr 1fr 1fr;gap:8px}
.tender-grid button{min-height:44px}
.tender-grid button.on{outline:2px solid var(--bronze);background:var(--wash);color:var(--green)}
@media(max-width:480px){
  .field{min-width:100%}
  header.top .chrome select{flex:1}
}
"""

JS_HELPERS = r"""
function esc(s){
  return String(s==null?"":s)
    .replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;")
    .replace(/"/g,"&quot;").replace(/'/g,"&#39;");
}
function money(n){
  const x = Number(n);
  if (!Number.isFinite(x)) return "0.00";
  return x.toLocaleString("th-TH",{minimumFractionDigits:2,maximumFractionDigits:2});
}
function isVatBill(mode){
  return String(mode || "").trim().toLowerCase() !== "non_vat";
}
/** Unit price button contents — VAT bills label Ex-VAT unit price. */
function unitPriceBtnHtml(price, vatMode){
  const val = money(price);
  if (!isVatBill(vatMode)) return val;
  return `<span class="val">${val}</span><span class="pre-vat">ก่อน VAT</span>`;
}
/** Footer / confirm summary rows. VAT: before + 7% + net. Non-VAT: net only. */
function fillBillTotals(ids, totals, vatMode){
  const t = totals || {};
  const after = t.aftertax != null ? t.aftertax : 0;
  const before = t.beforetax != null ? t.beforetax : after;
  const tax = t.tax != null ? t.tax : 0;
  const vat = isVatBill(vatMode);
  const beforeEl = $(ids.before);
  const taxEl = $(ids.tax);
  const afterEl = $(ids.after);
  const beforeRow = $(ids.beforeRow);
  const taxRow = $(ids.taxRow);
  if (beforeEl) beforeEl.textContent = money(before);
  if (taxEl) taxEl.textContent = money(tax);
  if (afterEl) afterEl.textContent = money(after);
  show(beforeRow, vat);
  show(taxRow, vat);
}
function billTotalsSheetHtml(totals, vatMode){
  const t = totals || {};
  const after = t.aftertax != null ? t.aftertax : 0;
  const before = t.beforetax != null ? t.beforetax : after;
  const tax = t.tax != null ? t.tax : 0;
  if (!isVatBill(vatMode)) {
    return `<div class="bill-tot"><div class="row net"><span>ยอดสุทธิ</span><span>${money(after)}</span></div></div>`;
  }
  return `<div class="bill-tot">
    <div class="row"><span>ยอดก่อน VAT</span><span>${money(before)}</span></div>
    <div class="row"><span>VAT 7%</span><span>${money(tax)}</span></div>
    <div class="row net"><span>ยอดสุทธิ</span><span>${money(after)}</span></div>
  </div>`;
}
function api(path, opts){
  const p = String(path||"");
  const base = (typeof API_PREFIX==="string" && API_PREFIX) ? API_PREFIX.replace(/\/$/,"") : "";
  const url = p.startsWith("http") || p.startsWith("/") ? p : (base + "/" + p.replace(/^\//,""));
  const o = Object.assign({credentials:"same-origin"}, opts||{});
  if (o.body && typeof o.body==="object" && !(o.body instanceof FormData)) {
    o.headers = Object.assign({"Content-Type":"application/json"}, o.headers||{});
    o.body = JSON.stringify(o.body);
  }
  return fetch(url, o).then(async (r)=>{
    const text = await r.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch(e) { data = {raw:text}; }
    if (!r.ok) {
      const msg = (data && (data.detail || data.message || data.error)) || ("HTTP "+r.status);
      const err = new Error(typeof msg==="string" ? msg : JSON.stringify(msg));
      err.status = r.status; err.data = data; throw err;
    }
    return data;
  });
}
function uid(){ return "L"+Math.random().toString(36).slice(2,10); }
function $(id){ return document.getElementById(id); }
function show(el, on){ if(!el) return; el.classList.toggle("hidden", !on); }
function openSheet(id){ const d=$(id); if(d && d.showModal) d.showModal(); }
function closeSheet(id){ const d=$(id); if(d && d.close) d.close(); }
/** PARTS9 PRICE1–5 (or PRICEM) slots that are set (>0). */
function priceTiersFrom(prices, usePack){
  const bag = prices || {};
  const prefix = usePack ? "PRICEM" : "PRICE";
  const out = [];
  for (let t = 1; t <= 5; t++) {
    const key = prefix + t;
    const raw = bag[key] != null ? bag[key] : bag[key.toLowerCase()];
    const n = Number(raw);
    if (Number.isFinite(n) && n > 0) out.push({ tier: t, price: n, key: key });
  }
  return out;
}
/** Compare PARTS9 units after stripping ``*`` (logic only; labels stay as-is). */
function normalizeUi(ui){
  return String(ui == null ? "" : ui).replace(/\*/g, "").trim();
}
function uiEq(a, b){
  const left = normalizeUi(a);
  const right = normalizeUi(b);
  return !!left && left === right;
}
function packFields(p){
  const ui2 = String((p && p.ui2) || "").trim();
  const mtp2 = Number((p && p.mtp2) || 0);
  let ui1 = String((p && p.ui1) || "").trim();
  if (!ui1) {
    const ui = String((p && p.ui) || "").trim();
    if (ui && (!ui2 || !uiEq(ui, ui2))) ui1 = ui;
  }
  return {
    ui1,
    ui2,
    mtp2: (mtp2 > 1 && ui2 && !uiEq(ui1, ui2)) ? mtp2 : null,
  };
}
function mtpForUi(ln, ui){
  const asked = String(ui || (ln && ln.ui) || "").trim();
  const ui2 = String((ln && ln.ui2) || "").trim();
  const mtp2 = Number((ln && ln.mtp2) || 0);
  if (asked && ui2 && uiEq(asked, ui2) && mtp2 > 1) return mtp2;
  return 1;
}
function unitPickHtml(L){
  const ui1 = String(L.ui1 || "").trim();
  const ui2 = String(L.ui2 || "").trim();
  const mtp2 = Number(L.mtp2);
  const current = String(L.ui || ui1 || "").trim();
  const id = L.line_id || "";
  if (!ui1 || !ui2 || !(mtp2 > 1) || uiEq(ui1, ui2)) {
    return `<span class="meta">${esc(current || "—")}</span>`;
  }
  const smallOn = !current || uiEq(current, ui1) ? " on" : "";
  const largeOn = uiEq(current, ui2) ? " on" : "";
  const mtp = Number(L.mtp) > 0 ? Number(L.mtp) : mtpForUi(L, current);
  const stockHint = mtp > 1
    ? `<span class="unit-stock">= ${((Number(L.qty)||0) * mtp).toLocaleString("th-TH")}${ui1 ? " " + esc(ui1) : ""}</span>`
    : "";
  return `<div class="unit-pick" role="group" aria-label="หน่วย ${esc(L.bcode || "")}">
    <button type="button" class="unit${smallOn}" data-act="unit" data-u="${esc(ui1)}">${esc(ui1)}</button>
    <button type="button" class="unit${largeOn}" data-act="unit" data-u="${esc(ui2)}">${esc(ui2)} ×${esc(String(mtp2))}</button>
  </div>${stockHint}`;
}
function applyLineUnit(L, ui){
  if (!L) return false;
  const next = String(ui || "").trim();
  if (!next || uiEq(next, L.ui)) return false;
  const newMtp = mtpForUi(L, next);
  L.ui = next;
  L.mtp = newMtp;
  L.use_pack = newMtp > 1;
  L.price = null; // re-resolve PRICE vs PRICEM for the chosen unit
  return true;
}
function lineFromProduct(p, extras){
  const pack = packFields(p || {});
  const ui = String((p && (p.ui || pack.ui1)) || "").trim() || "หน่วย";
  const mtp = mtpForUi({...pack, ui}, ui);
  return Object.assign({
    line_id: uid(),
    bcode: p.bcode,
    detail: p.descr,
    ui,
    ui1: pack.ui1 || p.ui1 || p.ui || "",
    ui2: pack.ui2 || p.ui2 || "",
    mtp2: pack.mtp2 || p.mtp2 || null,
    mtp,
    use_pack: mtp > 1,
    qty: 1,
    price: null,
    prices: p.prices,
    costlast: p.costlast,
    costnet: p.costnet,
    fifo_unit: p.fifo_unit,
    qtyoh2: p.qtyoh2,
    isvat: p.isvat || "N",
  }, extras || {});
}
function stockNeed(L){
  const qty = Number(L && L.qty) || 0;
  const mtp = Number(L && L.mtp) > 0 ? Number(L.mtp) : mtpForUi(L, L && L.ui);
  return qty * (mtp || 1);
}
/** PRICE{n} for the customer's ATPRICE tier (fallback toward PRICE1). */
function priceAtTier(prices, atprice){
  const bag = prices || {};
  let t = Number(atprice) || 1;
  if (t < 1 || t > 5) t = 1;
  for (let i = t; i >= 1; i--) {
    const raw = bag["PRICE"+i] != null ? bag["PRICE"+i] : bag["price"+i];
    const n = Number(raw);
    if (Number.isFinite(n) && n > 0) return n;
  }
  for (let i = t + 1; i <= 5; i++) {
    const raw = bag["PRICE"+i] != null ? bag["PRICE"+i] : bag["price"+i];
    const n = Number(raw);
    if (Number.isFinite(n) && n > 0) return n;
  }
  return null;
}
/** Rich product-search card (รหัส · ชื่อ · รุ่น · ยี่ห้อ · เบอร์แท้/โรงงาน · ราคา · สต็อก · ตำแหน่ง). */
function prodSearchHitHtml(p, atprice){
  const code = String((p && p.bcode) || "").trim();
  const descr = String((p && p.descr) || code || "—").trim();
  const brand = String((p && p.brand) || "").trim();
  const model = String((p && p.model) || "").trim();
  const pcode = String((p && p.pcode) || "").trim();
  const mcode = String((p && p.mcode) || "").trim();
  const loc = String((p && (p.location || p.location1)) || "").trim();
  const oh = Number(p && p.qtyoh2);
  const price = priceAtTier(p && p.prices, atprice);
  const mid = [];
  if (model) mid.push("รุ่น "+model);
  if (brand) mid.push("ยี่ห้อ "+brand);
  if (pcode) mid.push("แท้ "+pcode);
  if (mcode) mid.push("โรงงาน "+mcode);
  const stockBits = [];
  if (Number.isFinite(oh)) stockBits.push("คงเหลือ "+oh);
  if (loc) stockBits.push("จัดเก็บ "+loc);
  return `<button type="button" class="prod-hit" data-bcode="${esc(code)}">
    <span class="t">${esc(descr)}</span>
    <span class="c">${esc(code || "—")}</span>
    ${mid.length ? `<span class="m">${esc(mid.join(" · "))}</span>` : ""}
    <span class="p">
      <span class="meta">${esc(stockBits.join(" · ") || "—")}</span>
      <span class="pr">${price == null ? "—" : money(price)}</span>
    </span>
  </button>`;
}
"""

REG_STORAGE_KEY = "kcw.counter_sale.register"
BOOK_STORAGE_KEY = "kcw.counter_sale.book"


def css_with_accent(accent: str) -> str:
    """Return shared CSS with --bronze set to the service accent color."""
    hex_color = (accent or "").strip() or "#8B632F"
    return CSS.replace("--bronze:#8B632F", f"--bronze:{hex_color}", 1)


__all__ = [
    "ACCENT_BACKORDER",
    "ACCENT_CASH",
    "ACCENT_CREDIT",
    "ACCENT_SPECIAL",
    "CSS",
    "JS_HELPERS",
    "REG_STORAGE_KEY",
    "BOOK_STORAGE_KEY",
    "css_with_accent",
]
