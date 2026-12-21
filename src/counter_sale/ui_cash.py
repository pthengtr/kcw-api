"""ขายสด counter POS UI."""

from __future__ import annotations

import html as html_lib
import json

from src.counter_sale import APP, SESSION_COOKIE
from src.counter_sale.ui_common import (
    ACCENT_CASH,
    BOOK_STORAGE_KEY,
    JS_HELPERS,
    REG_STORAGE_KEY,
    css_with_accent,
)

MODE = "cash"


def page(
    *,
    user_name: str = "",
    branch: str = "HQ",
    write_enabled: bool = False,
    can_unlock: bool = False,
) -> str:
    who = (user_name or "operator").strip()
    br = (branch or "HQ").strip().upper()
    return (
        _HTML.replace("/*__CSS__*/", css_with_accent(ACCENT_CASH))
        .replace("/*__JS_HELPERS__*/", JS_HELPERS)
        .replace("__USER_JSON__", json.dumps(who, ensure_ascii=False))
        .replace("__USER__", html_lib.escape(who))
        .replace("__BRANCH__", html_lib.escape(br))
        .replace("__BRANCH_JSON__", json.dumps(br))
        .replace("__WRITE__", "true" if write_enabled else "false")
        .replace("__CAN_UNLOCK__", "true" if can_unlock else "false")
        .replace("__MODE__", MODE)
        .replace("__REG_KEY__", json.dumps(REG_STORAGE_KEY))
        .replace("__BOOK_KEY__", json.dumps(BOOK_STORAGE_KEY))
    )


_HTML = r"""<!doctype html>
<html lang="th">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"/>
<title>ขายสด</title>
<link href="https://fonts.googleapis.com/css2?family=Prompt:wght@400;500;600;700&display=swap" rel="stylesheet"/>
<style>/*__CSS__*/
.cust-bar{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.cust-bar .chip{font-size:12px}
</style>
</head>
<body>
<header class="top">
  <div class="row" style="justify-content:space-between;align-items:flex-start">
    <div>
      <h1>ขายสด · <span id="branchBadge">__BRANCH__</span></h1>
      <p class="sub"><span id="who">__USER__</span> · <span id="writeBadge"></span></p>
    </div>
    <div id="kcwShellSlot"></div>
  </div>
  <div class="chrome">
    <label class="field" style="flex:1;min-width:7rem"><span style="color:rgba(255,255,255,.85)">ประเภทบิล</span>
      <select id="vatMode">
        <option value="vat">VAT</option>
        <option value="non_vat">Non-VAT</option>
      </select>
    </label>
    <label class="field" style="flex:1.2;min-width:8rem"><span style="color:rgba(255,255,255,.85)">สมุด</span>
      <div id="bookChip" class="scan" style="display:flex;align-items:center;min-height:42px;background:rgba(255,255,255,.12);color:#fff;border:0">—</div>
    </label>
  </div>
  <nav class="tabs">
    <button type="button" data-tab="sale" class="on">ขาย</button>
    <button type="button" data-tab="search">ค้นบิล</button>
  </nav>
</header>

<main>
<section id="tab-sale">
  <div class="panel" id="custPanel">
    <div class="cust-bar">
      <label class="field" style="flex:2"><span>ลูกค้า (ไม่บังคับ)</span>
        <input id="custQ" placeholder="ค้นรหัส / ชื่อลูกค้า — ว่าง = ราคา 1" autocomplete="off">
      </label>
      <button type="button" class="ghost hidden" id="custClear">เปลี่ยนลูกค้า</button>
    </div>
    <div id="custPick" class="hits hidden"></div>
    <div id="custChip" class="hidden" style="margin-top:8px"></div>
  </div>
  <div class="panel">
    <div class="scan-row">
      <input id="scan" class="scan" type="text" inputmode="search" autocomplete="off" autofocus
        placeholder="สแกน / รหัสสินค้า แล้ว Enter">
      <button type="button" class="ghost btn-search" id="btnProdSearch" title="ค้นหาสินค้า">ค้นหา</button>
    </div>
    <p class="meta" id="scanHint" style="margin:6px 0 0"></p>
  </div>
  <div id="blockBanner" class="note bad hidden"></div>
  <div id="cart" class="cart"></div>
  <p id="emptyCart" class="empty">ยังไม่มีรายการ — สแกนสินค้าเพื่อเริ่ม</p>
</section>

<section id="tab-search" class="panel hidden">
  <p class="meta">ค้นบิล — เร็วๆ นี้</p>
  <input id="billQ" placeholder="เลขบิล / วันที่" disabled>
</section>
</main>

<footer class="footer" id="payBar">
  <div class="tot">
    <div><span id="qtyCount">0</span> รายการ</div>
    <div id="totBeforeRow" class="tot-row hidden"><span>ยอดก่อน VAT</span><span id="totBefore">0.00</span></div>
    <div id="totVatRow" class="tot-row hidden"><span>VAT 7%</span><span id="totVat">0.00</span></div>
    <div class="tot-row net"><span>ยอดสุทธิ</span><span class="n" id="grand">0.00</span></div>
  </div>
  <div class="row" style="margin:0">
    <button type="button" class="ghost" id="btnDraft" disabled>ร่าง</button>
    <button type="button" class="pay" id="btnPay" disabled>ชำระ</button>
  </div>
</footer>

<dialog class="prod-search" id="prodSearchSheet">
  <div class="prod-search-inner">
    <div class="prod-search-head">
      <h3>ค้นหาสินค้า</h3>
      <button type="button" class="ghost" id="prodSearchClose">ปิด</button>
    </div>
    <div class="prod-search-q">
      <input id="prodSearchQ" type="search" inputmode="search" autocomplete="off"
        placeholder="ชื่อ · รหัส · เบอร์แท้ · เบอร์โรงงาน">
      <p class="meta" id="prodSearchHint" style="margin:6px 0 0"></p>
    </div>
    <div class="prod-search-body" id="prodSearchHits"></div>
  </div>
</dialog>

<dialog class="sheet" id="oosSheet">
  <h3>สต็อกไม่พอ</h3>
  <p class="meta" id="oosMsg"></p>
  <div class="field"><span>ลูกค้า</span><input id="oosCust" placeholder="ชื่อ / รหัสลูกค้า"></div>
  <div class="row">
    <label class="field"><span>จำนวนรอ</span><input id="oosQty" type="number" min="0.01" step="1" value="1"></label>
    <label class="field"><span>ราคา/quote</span><input id="oosPrice" type="number" min="0" step="0.01"></label>
  </div>
  <label class="field"><span>รับสินค้า</span>
    <select id="oosFulfill"><option value="pickup">มารับ</option><option value="ship">จัดส่ง</option></select>
  </label>
  <label class="field"><span>หมายเหตุ</span><textarea id="oosNote" rows="2"></textarea></label>
  <div class="acts">
    <button type="button" id="oosCreate">สร้างรายการรอ</button>
    <button type="button" class="ghost" id="oosPartial" hidden>ขายจำนวนที่มี</button>
    <button type="button" class="ghost" id="oosCancel">ยกเลิก</button>
  </div>
  <p class="err" id="oosErr"></p>
</dialog>

<dialog class="sheet" id="priceSheet">
  <h3>เลือกระดับราคา</h3>
  <p class="meta" id="priceSheetMeta"></p>
  <div id="priceTierList" class="price-tiers"></div>
  <div id="priceCustomBlock" class="hidden" style="margin-top:12px">
    <label class="field"><span>กำหนดราคาเอง (ก่อน VAT)</span>
      <input id="priceCustomIn" type="number" min="0" step="0.01">
    </label>
    <div class="acts" style="margin-top:8px">
      <button type="button" id="priceCustomApply">ใช้ราคานี้</button>
    </div>
  </div>
  <p class="meta" id="priceSheetHint" style="margin-top:10px">VAT คำนวณอัตโนมัติจากราคา PARTS9</p>
  <div class="acts">
    <button type="button" class="ghost" id="priceCancel">ปิด</button>
  </div>
</dialog>

<dialog class="sheet" id="tenderSheet">
  <h3>ชำระเงิน</h3>
  <p class="meta">ลูกค้า <strong id="tenderCust">เงินสด</strong></p>
  <div id="tenderTotals"></div>
  <div class="tender-grid" id="tenderPick">
    <button type="button" data-t="cash" class="on">เงินสด</button>
    <button type="button" data-t="qr">QR</button>
    <button type="button" data-t="mix">ผสม</button>
  </div>
  <p class="note bad hidden" id="tenderBlock"></p>
  <div class="acts">
    <button type="button" class="ok" id="tenderConfirm">ยืนยันขาย</button>
    <button type="button" class="ghost" id="tenderCancel">ปิด</button>
  </div>
  <p class="meta" id="tenderMsg"></p>
</dialog>

<dialog class="sheet" id="doneSheet">
  <h3 id="doneTitle">บันทึกแล้ว</h3>
  <p id="doneMsg">เลขบิล <strong id="doneBill"></strong></p>
  <div class="acts">
    <a class="btn ok" id="doneCompanion" href="#" target="_blank" rel="noopener">เปิด Companion</a>
    <button type="button" class="ghost" id="doneClose">ขายต่อ</button>
  </div>
</dialog>

<script>
const USER = __USER_JSON__;
const BRANCH = __BRANCH_JSON__;
const WRITE = __WRITE__;
const CAN_UNLOCK = __CAN_UNLOCK__;
const MODE = "__MODE__";
const API_PREFIX = "/sale-" + MODE + "/api";
const REG_KEY = __REG_KEY__;
const BOOK_KEY = __BOOK_KEY__;
/*__JS_HELPERS__*/

const state = {
  books: [], book: null, vatMode: "vat",
  lines: [], unlocked: new Set(), calc: null,
  meta: null, posting: false, tender: "cash",
  customer: null, oos: null, draftId: null, priceEditId: null,
  custTimer: null, prodTimer: null, prodSeq: 0,
};
function saleAtprice(){ return Number(state.customer?.atprice) || 1; }
function defaultAtprice(){ return saleAtprice(); }
function creditBlocked(c){
  return !!(c && (c.credit_blocked || c.no_credit || c.credit_hold));
}
function applyCustomerPricing(){
  const tier = saleAtprice();
  for (const L of state.lines || []) {
    const isOverride = L.price != null && String(L.price).trim() !== "";
    if (!isOverride) L.atprice = tier;
  }
}
function setCustomer(c){
  state.customer = c;
  show($("custPick"), false);
  show($("custClear"), !!c);
  $("custQ").disabled = !!c;
  if (c) {
    const tier = Number(c.atprice)||1;
    let flags = `<span class="chip ok">ราคา ${tier}</span>`;
    if (creditBlocked(c)) flags += ` <span class="chip warn">งดเครดิต · ขายสดได้</span>`;
    $("custChip").innerHTML = `<strong>${esc(c.acctname||c.name||"")}</strong>
      <span class="meta"> · ${esc(c.acctno||"")}</span> ${flags}`;
    show($("custChip"), true);
    applyCustomerPricing();
    if (creditBlocked(c)) {
      $("scanHint").textContent = "ลูกค้านี้งดเครดิต — ขายสดได้ตามปกติ";
      $("scanHint").className = "meta";
    } else {
      $("scanHint").textContent = "สแกนหรือค้นหาสินค้าได้ · ใช้ระดับราคา "+tier;
      $("scanHint").className = "meta";
    }
    if (state.lines.length) { recalc(); return; }
  } else {
    show($("custChip"), false);
    $("custQ").value = "";
    applyCustomerPricing();
    $("scanHint").textContent = state.lines.length
      ? "ไม่เลือกลูกค้า — ใช้ราคา 1"
      : "";
    $("scanHint").className = "meta";
    if (state.lines.length) { recalc(); return; }
  }
  renderCart();
}

document.getElementById("writeBadge").textContent = WRITE ? "เขียนได้" : "Dry Run (ยังไม่เขียน PARTS9)";

function saveBookPrefs(){
  try {
    if (state.book) {
      localStorage.setItem(REG_KEY, state.book.register_hint || state.book.prefix || "");
      localStorage.setItem(BOOK_KEY, JSON.stringify({
        prefix: state.book.prefix,
        bookno: state.book.bookno,
        vat_kind: state.book.vat_kind || state.vatMode,
      }));
    }
  } catch(e) {}
}
function loadBookPrefs(){
  try {
    const raw = localStorage.getItem(BOOK_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch(e) { return null; }
}

function pickBookForVatMode(){
  const books = state.books || [];
  const want = state.vatMode === "non_vat" ? "non_vat" : "vat";
  const pref = loadBookPrefs();
  let hit = books.find(b => (b.vat_kind || "vat") === want && pref && b.prefix === pref.prefix);
  if (!hit) hit = books.find(b => (b.vat_kind || "vat") === want);
  state.book = hit || null;
  const chip = $("bookChip");
  if (chip) {
    chip.textContent = state.book
      ? `${state.book.prefix} · สมุด ${state.book.bookno}`
      : "—";
  }
  $("vatMode").value = state.vatMode;
  saveBookPrefs();
}
function fillBooks(){
  state.books = (state.meta && state.meta.books) || [];
  const pref = loadBookPrefs();
  if (pref && pref.vat_kind) {
    state.vatMode = pref.vat_kind === "non_vat" ? "non_vat" : "vat";
  } else if (pref && pref.prefix) {
    const b = state.books.find(x => x.prefix === pref.prefix);
    if (b) state.vatMode = b.vat_kind === "non_vat" ? "non_vat" : "vat";
  }
  pickBookForVatMode();
}

function lineChips(L){
  const m = L.margin || {};
  let html = "";
  if (L.price_source === "override") html += `<span class="chip warn">กำหนดเอง</span> `;
  else if (L.price_tier) html += `<span class="chip">ราคา ${esc(L.price_tier)}</span> `;
  if (L.below_cost_blocked) html += `<span class="chip bad">แดง · ต่ำกว่าทุน</span>`;
  else if (m.below_cost && L.below_cost_unlocked) html += `<span class="chip warn">ปลดบล็อกแล้ว</span>`;
  else if (m.low_margin) html += `<span class="chip warn">ส้ม · มาร์จินต่ำ</span>`;
  else if (m.has_cost === false) html += `<span class="chip muted">ไม่มีทุน</span>`;
  return html;
}

function openPriceSheet(lineId){
  const L = findLine(lineId);
  if (!L) return;
  state.priceEditId = lineId;
  const calcL = ((state.calc && state.calc.lines) || []).find(x => x.line_id === lineId);
  $("priceSheetMeta").textContent = `${L.bcode || ""} · ${L.detail || L.descr || ""}`;
  const tiers = priceTiersFrom(L.prices, L.use_pack);
  const curTier = Number(L.atprice) || Number(calcL?.price_tier) || defaultAtprice();
  const isOverride = L.price != null && String(L.price).trim() !== "";
  $("priceTierList").innerHTML = tiers.length
    ? tiers.map(t => `<button type="button" data-tier="${t.tier}" class="${(!isOverride && curTier===t.tier)?"on":""}">
        <span class="lab">ราคา ${t.tier}</span>
        <span class="val">${money(t.price)}</span>
      </button>`).join("")
    : `<p class="meta">ไม่มีระดับราคาใน PARTS9</p>`;
  show($("priceCustomBlock"), !!CAN_UNLOCK);
  $("priceCustomIn").value = isOverride ? String(L.price) : "";
  $("priceSheetHint").textContent = CAN_UNLOCK
    ? "เลือกระดับราคาจาก PARTS9 — VAT คำนวณอัตโนมัติ · กำหนดเองได้เฉพาะผู้มีสิทธิ์ (ราคาก่อน VAT)"
    : "เลือกระดับราคาจาก PARTS9 — ระบบคำนวณ VAT อัตโนมัติ";
  openSheet("priceSheet");
}

function mergeCalcOntoLines(){
  const calcLines = (state.calc && state.calc.lines) || [];
  return (state.lines || []).map((raw)=>{
    const calcL = calcLines.find(x => x.line_id === raw.line_id) || {};
    return Object.assign({}, raw, calcL, {
      // Keep client pack fields authoritative for the unit picker.
      ui: raw.ui || calcL.ui,
      ui1: raw.ui1 || calcL.ui1,
      ui2: raw.ui2 || calcL.ui2,
      mtp2: raw.mtp2 != null ? raw.mtp2 : calcL.mtp2,
      mtp: raw.mtp != null ? raw.mtp : calcL.mtp,
      use_pack: raw.use_pack != null ? raw.use_pack : calcL.use_pack,
      prices: raw.prices || calcL.prices,
      qty: raw.qty,
      price: calcL.price != null ? calcL.price : raw.price,
      amount: calcL.amount != null ? calcL.amount : raw.amount,
      line_id: raw.line_id,
    });
  });
}
function renderCart(){
  const box = $("cart");
  const lines = mergeCalcOntoLines();
  show($("emptyCart"), !lines.length);
  box.innerHTML = lines.map((L)=>{
    const id = L.line_id;
    return `<div class="line ${L.below_cost_blocked?"blocked":""}" data-id="${esc(id)}">
      <div class="title">${esc(L.detail||L.descr||"—")}</div>
      <div class="code">${esc(L.bcode)}</div>
      ${unitPickHtml(L)}
      <div style="margin-top:4px">${lineChips(L)}</div>
      <div class="acts">
        <div class="stepper">
          <button type="button" data-act="dec">−</button>
          <input data-act="qty" type="number" min="0.01" step="1" value="${Number(L.qty)||1}">
          <button type="button" data-act="inc">+</button>
        </div>
        <button type="button" class="price-btn" data-act="price">${unitPriceBtnHtml(L.price, state.vatMode)}</button>
        <span class="amt">${money(L.amount)}</span>
        <button type="button" class="ghost danger" data-act="rm" style="padding:6px 8px">ลบ</button>
      </div>
    </div>`;
  }).join("");
  const t = (state.calc && state.calc.totals) || {};
  const after = t.aftertax != null ? t.aftertax : lines.reduce((s,L)=>s+(Number(L.amount)||0),0);
  fillBillTotals({
    before: "totBefore", tax: "totVat", after: "grand",
    beforeRow: "totBeforeRow", taxRow: "totVatRow",
  }, { beforetax: t.beforetax != null ? t.beforetax : after, tax: t.tax, aftertax: after }, state.vatMode);
  $("qtyCount").textContent = String(lines.length);
  const blocked = !!(state.calc && state.calc.blocked);
  $("btnPay").disabled = !lines.length || blocked || state.posting || !state.book;
  $("btnDraft").disabled = !lines.length;
  if (blocked) {
    $("blockBanner").textContent = state.calc.block_message || "ราคาต่ำกว่าทุน — ติดต่อแอดมินเพื่อปลดบล็อก หรือแก้ราคาให้ไม่ต่ำกว่าทุน";
    show($("blockBanner"), true);
  } else show($("blockBanner"), false);
}

async function recalc(){
  if (!state.lines.length) { state.calc = null; renderCart(); return; }
  try {
    state.calc = await api("calc", {
      method:"POST",
      body:{
        vat_mode: state.vatMode,
        atprice: saleAtprice(),
        lines: state.lines,
        unlocked_line_ids: [...state.unlocked],
      },
    });
  } catch(e) {
    $("scanHint").textContent = e.message || String(e);
    $("scanHint").className = "err";
  }
  renderCart();
}

let custSeq = 0;
$("custQ").addEventListener("input", ()=>{
  clearTimeout(state.custTimer);
  const q = $("custQ").value.trim();
  if (q.length < 1) { show($("custPick"), false); return; }
  state.custTimer = setTimeout(async ()=>{
    const seq = ++custSeq;
    try {
      const rows = await api("customers?q="+encodeURIComponent(q));
      if (seq !== custSeq) return;
      const list = Array.isArray(rows) ? rows : (rows.items || rows.customers || []);
      $("custPick").innerHTML = list.slice(0,20).map(c=>`
        <button type="button" data-acct="${esc(c.acctno)}">
          ${esc(c.acctname||c.name||"")}
          <span class="s">${esc(c.acctno)} · ราคา ${esc(c.atprice||1)}${creditBlocked(c)?" · งดเครดิต":""}</span>
        </button>`).join("") || `<p class="meta">ไม่พบ</p>`;
      show($("custPick"), true);
      $("custPick").querySelectorAll("button[data-acct]").forEach(b=>{
        b.onclick = ()=>{
          const c = list.find(x => String(x.acctno)===b.dataset.acct);
          if (c) setCustomer(c);
        };
      });
    } catch(e) {
      $("custPick").innerHTML = `<p class="err">${esc(e.message)}</p>`;
      show($("custPick"), true);
    }
  }, 220);
});
$("custClear").onclick = ()=>{
  if (state.lines.length) {
    const ok = confirm("มีสินค้าในตะกร้า — ยืนยันเปลี่ยนลูกค้า?\nระดับราคาจะอัปเดตตามลูกค้าคนใหม่");
    if (!ok) return;
  }
  // Keep cart; reprice to PRICE1 until the next customer is selected.
  setCustomer(null);
  $("custQ").focus();
};

function findLine(id){ return state.lines.find(L => L.line_id === id); }

$("cart").addEventListener("click", (ev)=>{
  const btn = ev.target.closest("[data-act]");
  if (!btn) return;
  const row = btn.closest(".line");
  const id = row && row.dataset.id;
  const L = findLine(id);
  if (!L) return;
  const act = btn.dataset.act;
  if (act === "inc") { L.qty = (Number(L.qty)||0) + 1; recalc(); }
  if (act === "dec") { L.qty = Math.max(0.01, (Number(L.qty)||1) - 1); recalc(); }
  if (act === "unit") {
    if (applyLineUnit(L, btn.dataset.u)) recalc();
    return;
  }
  if (act === "price") { openPriceSheet(id); return; }
  if (act === "rm") {
    state.lines = state.lines.filter(x => x.line_id !== id);
    state.unlocked.delete(id);
    recalc();
  }
});
$("cart").addEventListener("change", (ev)=>{
  const el = ev.target;
  const act = el.dataset.act;
  if (!act) return;
  const row = el.closest(".line");
  const L = findLine(row && row.dataset.id);
  if (!L) return;
  if (act === "qty") { L.qty = Math.max(0.01, Number(el.value)||1); recalc(); }
});

$("priceTierList").addEventListener("click", (ev)=>{
  const btn = ev.target.closest("[data-tier]");
  if (!btn) return;
  const L = findLine(state.priceEditId);
  if (!L) return;
  L.atprice = Number(btn.dataset.tier) || defaultAtprice();
  L.price = null;
  closeSheet("priceSheet");
  state.priceEditId = null;
  recalc();
});
$("priceCustomApply").onclick = ()=>{
  if (!CAN_UNLOCK) return;
  const L = findLine(state.priceEditId);
  if (!L) return;
  L.price = Number($("priceCustomIn").value) || 0;
  closeSheet("priceSheet");
  state.priceEditId = null;
  recalc();
};
$("priceCancel").onclick = ()=>{ state.priceEditId = null; closeSheet("priceSheet"); };

function closeProdSearch(){
  clearTimeout(state.prodTimer);
  closeSheet("prodSearchSheet");
  $("prodSearchHits").innerHTML = "";
  $("prodSearchHint").textContent = "";
  $("prodSearchQ").value = "";
  $("scan").focus();
}
function openProdSearch(seedQ){
  if (!state.book) {
    $("scanHint").textContent = "เลือก VAT / Non-VAT ก่อน";
    $("scanHint").className = "err";
    return;
  }
  const seed = String(seedQ != null ? seedQ : ($("scan").value || "")).trim();
  $("prodSearchHits").innerHTML = "";
  $("prodSearchHint").textContent = seed
    ? "กำลังค้น…"
    : "พิมพ์เพื่อค้นหา (Logic เดียวกับ Service ค้นหา PARTS9)";
  $("prodSearchHint").className = "meta";
  $("prodSearchQ").value = seed;
  openSheet("prodSearchSheet");
  setTimeout(()=>{
    $("prodSearchQ").focus();
    if (seed) runProdSearch(seed);
  }, 30);
}
function renderProdSearchHits(items){
  const list = Array.isArray(items) ? items : [];
  const tier = saleAtprice();
  if (!list.length) {
    $("prodSearchHits").innerHTML = `<p class="empty">ไม่พบสินค้า</p>`;
    return;
  }
  $("prodSearchHits").innerHTML = list.map(p => prodSearchHitHtml(p, tier)).join("");
  $("prodSearchHits").querySelectorAll("button[data-bcode]").forEach(b=>{
    b.onclick = async ()=>{
      const code = b.dataset.bcode;
      closeProdSearch();
      await addProduct(code);
    };
  });
}
async function runProdSearch(q){
  const needle = String(q||"").trim();
  if (!needle) {
    $("prodSearchHits").innerHTML = "";
    $("prodSearchHint").textContent = "พิมพ์เพื่อค้นหา";
    $("prodSearchHint").className = "meta";
    return;
  }
  const seq = ++state.prodSeq;
  $("prodSearchHint").textContent = "กำลังค้น…";
  $("prodSearchHint").className = "meta";
  try {
    const res = await api("product?q="+encodeURIComponent(needle));
    if (seq !== state.prodSeq) return;
    const items = Array.isArray(res) ? res : (res.items || []);
    $("prodSearchHint").textContent = items.length ? `พบ ${items.length} รายการ` : "ไม่พบสินค้า";
    $("prodSearchHint").className = items.length ? "meta" : "err";
    renderProdSearchHits(items);
  } catch(e) {
    if (seq !== state.prodSeq) return;
    $("prodSearchHits").innerHTML = "";
    $("prodSearchHint").textContent = e.message || "ค้นหาไม่สำเร็จ";
    $("prodSearchHint").className = "err";
  }
}

async function addProduct(bcode){
  const code = String(bcode||"").trim();
  if (!code) return;
  if (!state.book) { $("scanHint").textContent = "เลือก VAT / Non-VAT ก่อน"; $("scanHint").className="err"; return; }
  $("scanHint").textContent = "กำลังค้น…"; $("scanHint").className="meta";
  try {
    const p = await api("product?bcode="+encodeURIComponent(code));
    const draft = lineFromProduct(p, { atprice: saleAtprice() });
    const oh = Number(p.qtyoh2);
    const need = stockNeed(draft);
    if (Number.isFinite(oh) && oh < need) {
      state.oos = { product:p, need, oh, draft };
      $("oosMsg").textContent = `${p.bcode} · OH ${oh} / ต้องการ ${need}${draft.ui ? " ("+draft.ui+")" : ""}`;
      $("oosQty").value = String(Math.max(need - Math.max(oh,0), 1));
      const tier = saleAtprice();
      $("oosPrice").value = String(p.prices?.["PRICE"+tier] || p.price1 || p.prices?.PRICE1 || p.prices?.price1 || "");
      $("oosCust").value = state.customer
        ? ((state.customer.acctname||"") + (state.customer.acctno ? " ("+state.customer.acctno+")" : "")).trim()
        : "";
      $("oosErr").textContent = "";
      show($("oosPartial"), oh > 0);
      openSheet("oosSheet");
      $("scan").value = "";
      return;
    }
    const existing = state.lines.find(L => L.bcode === p.bcode && uiEq(L.ui, draft.ui));
    if (existing) existing.qty = (Number(existing.qty)||0) + 1;
    else state.lines.push(draft);
    $("scan").value = "";
    $("scanHint").textContent = p.descr || p.bcode;
    $("scanHint").className = "meta";
    await recalc();
    $("scan").focus();
  } catch(e) {
    // Exact BCODE miss (e.g. "Fb 135") → PARTS9 search popup; keep cart intact.
    if (e && (e.status === 404 || e.message === "not_found")) {
      $("scan").value = "";
      $("scanHint").textContent = "";
      openProdSearch(code);
      return;
    }
    $("scanHint").textContent = e.message || "ไม่พบสินค้า";
    $("scanHint").className = "err";
  }
}

$("btnProdSearch").onclick = ()=> openProdSearch();
$("prodSearchClose").onclick = ()=> closeProdSearch();
$("prodSearchQ").addEventListener("input", ()=>{
  clearTimeout(state.prodTimer);
  const q = $("prodSearchQ").value.trim();
  if (q.length < 1) {
    $("prodSearchHits").innerHTML = "";
    $("prodSearchHint").textContent = "พิมพ์เพื่อค้นหา";
    $("prodSearchHint").className = "meta";
    return;
  }
  state.prodTimer = setTimeout(()=> runProdSearch(q), 220);
});
$("prodSearchQ").addEventListener("keydown", (ev)=>{
  if (ev.key === "Escape") { ev.preventDefault(); closeProdSearch(); }
  if (ev.key === "Enter") {
    ev.preventDefault();
    clearTimeout(state.prodTimer);
    runProdSearch($("prodSearchQ").value);
  }
});
$("scan").addEventListener("keydown", (ev)=>{
  if (ev.key === "Enter") { ev.preventDefault(); addProduct($("scan").value); }
});

$("vatMode").addEventListener("change", ()=>{
  state.vatMode = $("vatMode").value === "non_vat" ? "non_vat" : "vat";
  pickBookForVatMode();
  recalc();
});

document.querySelectorAll(".tabs button").forEach(btn=>{
  btn.addEventListener("click", ()=>{
    document.querySelectorAll(".tabs button").forEach(b=>b.classList.remove("on"));
    btn.classList.add("on");
    const tab = btn.dataset.tab;
    show($("tab-sale"), tab==="sale");
    show($("tab-search"), tab==="search");
    show($("payBar"), tab==="sale");
  });
});

$("btnPay").addEventListener("click", ()=>{
  if (state.calc?.blocked) {
    $("tenderBlock").textContent = state.calc.block_message || "ติดต่อแอดมินเพื่อปลดบล็อก หรือแก้ราคาให้ไม่ต่ำกว่าทุน";
    show($("tenderBlock"), true);
  } else show($("tenderBlock"), false);
  if (state.customer) {
    $("tenderCust").textContent = (state.customer.acctname||"") + " (" + (state.customer.acctno||"") + ")";
  } else {
    $("tenderCust").textContent = "เงินสด";
  }
  $("tenderTotals").innerHTML = billTotalsSheetHtml(state.calc?.totals, state.vatMode);
  $("tenderMsg").textContent = "";
  openSheet("tenderSheet");
});
$("tenderPick").addEventListener("click", (ev)=>{
  const b = ev.target.closest("[data-t]");
  if (!b) return;
  state.tender = b.dataset.t;
  $("tenderPick").querySelectorAll("button").forEach(x=>x.classList.toggle("on", x===b));
});
$("tenderCancel").onclick = ()=>closeSheet("tenderSheet");
$("oosCancel").onclick = ()=>{ state.oos=null; closeSheet("oosSheet"); $("scan").focus(); };

$("oosCreate").onclick = async ()=>{
  if (!state.oos) return;
  $("oosErr").textContent = "";
  try {
    await api("holds", {method:"POST", body:{
      bcode: state.oos.product.bcode,
      qty: Number($("oosQty").value)||1,
      price: Number($("oosPrice").value)||null,
      acctno: state.customer?.acctno || "",
      customer_name: $("oosCust").value.trim() || (state.customer?.acctname || ""),
      fulfill: $("oosFulfill").value,
      notes: $("oosNote").value.trim(),
      source: "pos_oos",
      branch: BRANCH,
    }});
    closeSheet("oosSheet");
    state.oos = null;
    $("scanHint").textContent = "สร้างรายการรอแล้ว";
    $("scanHint").className = "meta ok";
    $("scan").focus();
  } catch(e) { $("oosErr").textContent = e.message || String(e); }
};
$("oosPartial").onclick = async ()=>{
  if (!state.oos || !(state.oos.oh > 0)) return;
  const p = state.oos.product;
  const draft = state.oos.draft || lineFromProduct(p);
  const mtp = Number(draft.mtp) > 0 ? Number(draft.mtp) : 1;
  draft.qty = Math.max(0.01, Math.floor(state.oos.oh / mtp) || (mtp > 1 ? 0 : state.oos.oh));
  if (!(draft.qty > 0)) {
    $("oosErr").textContent = "สต็อกไม่พอเป็นหน่วยใหญ่ — ลองสลับเป็นหน่วยย่อย";
    return;
  }
  state.lines.push(draft);
  closeSheet("oosSheet"); state.oos=null; await recalc(); $("scan").focus();
};

$("tenderConfirm").onclick = async ()=>{
  if (state.posting) return;
  if (state.calc?.blocked) {
    $("tenderBlock").textContent = state.calc.block_message || "ติดต่อแอดมินเพื่อปลดบล็อก หรือแก้ราคาให้ไม่ต่ำกว่าทุน";
    show($("tenderBlock"), true);
    return;
  }
  state.posting = true;
  $("tenderConfirm").disabled = true;
  $("tenderMsg").textContent = WRITE ? "กำลังบันทึก…" : "กำลัง Dry Run…";
  $("tenderMsg").className = "meta";
  try {
    const res = await api("post", {method:"POST", body:{
      vat_mode: state.vatMode,
      bookno: state.book?.bookno,
      prefix: state.book?.prefix,
      acctno: state.customer?.acctno || "000",
      acctname: state.customer?.acctname || "เงินสด",
      operator: USER,
      lines: state.lines,
      atprice: saleAtprice(),
      unlocked_line_ids: [...state.unlocked],
      tender: state.tender,
      draft_id: state.draftId || "",
      idempotency_key: "cash-"+Date.now()+"-"+Math.random().toString(36).slice(2,8),
    }});
    closeSheet("tenderSheet");
    if (res.dry_run) {
      $("doneTitle").textContent = "Dry Run — ยังไม่เขียน PARTS9";
      const who = state.customer
        ? `${esc(state.customer.acctname||"")} (${esc(state.customer.acctno||"")})`
        : "เงินสด";
      $("doneMsg").innerHTML = `${esc(res.message || "ทดสอบสำเร็จ")} · ลูกค้า <strong>${who}</strong> · ยอดสุทธิ <strong>${money(res.aftertax)}</strong> · ${esc(String(res.line_count||0))} รายการ`;
      show($("doneCompanion"), false);
    } else {
      $("doneTitle").textContent = "บันทึกแล้ว";
      const who = state.customer
        ? `${esc(state.customer.acctname||"")} (${esc(state.customer.acctno||"")})`
        : "เงินสด";
      $("doneMsg").innerHTML = `เลขบิล <strong id="doneBill">${esc(res.billno || "—")}</strong> · ลูกค้า <strong>${who}</strong>`;
      const comp = res.companion_url || (state.meta && state.meta.companion_url);
      const a = $("doneCompanion");
      if (comp) { a.href = comp; show(a, true); } else show(a, false);
      state.lines = []; state.unlocked.clear(); state.calc = null; state.draftId = null;
      setCustomer(null);
      renderCart();
    }
    openSheet("doneSheet");
  } catch(e) {
    $("tenderMsg").textContent = e.message || String(e);
    $("tenderMsg").className = "err";
  } finally {
    state.posting = false;
    $("tenderConfirm").disabled = false;
  }
};
$("doneClose").onclick = ()=>{ closeSheet("doneSheet"); $("scan").focus(); };

async function boot(){
  try {
    state.meta = await api("meta");
    fillBooks();
  } catch(e) {
    $("scanHint").textContent = "โหลด meta ไม่สำเร็จ: "+(e.message||e);
    $("scanHint").className = "err";
  }
  renderCart();
  $("scan").focus();
}
boot();
</script>
</body>
</html>
"""

__all__ = ["APP", "SESSION_COOKIE", "MODE", "page"]
