"""สั่งพิเศษ ops UI — always catch-all BCODE + soft SKU remark."""

from __future__ import annotations

import html as html_lib
import json

from src.counter_sale import APP, SESSION_COOKIE
from src.counter_sale.ui_common import ACCENT_SPECIAL, JS_HELPERS, css_with_accent

MODE = "special"

STATUSES = (
    ("pending", "รอดำเนินการ"),
    ("ordered", "สั่งซัพฯแล้ว"),
    ("arrived", "ของถึง"),
    ("awaiting_payment", "รอชำระ"),
    ("closed", "ปิด"),
    ("cancelled", "ยกเลิก"),
)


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
        _HTML.replace("/*__CSS__*/", css_with_accent(ACCENT_SPECIAL))
        .replace("/*__JS_HELPERS__*/", JS_HELPERS)
        .replace("__USER_JSON__", json.dumps(who, ensure_ascii=False))
        .replace("__USER__", html_lib.escape(who))
        .replace("__BRANCH__", html_lib.escape(br))
        .replace("__BRANCH_JSON__", json.dumps(br))
        .replace("__WRITE__", "true" if write_enabled else "false")
        .replace("__CAN_UNLOCK__", "true" if can_unlock else "false")
        .replace("__MODE__", MODE)
        .replace("__STATUSES_JSON__", json.dumps(list(STATUSES), ensure_ascii=False))
    )


_HTML = r"""<!doctype html>
<html lang="th">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"/>
<title>สั่งพิเศษ</title>
<link href="https://fonts.googleapis.com/css2?family=Prompt:wght@400;500;600;700&display=swap" rel="stylesheet"/>
<style>/*__CSS__*/
main{padding-bottom:calc(24px + env(safe-area-inset-bottom))}
.status-tabs{display:flex;gap:6px;overflow-x:auto;padding-bottom:4px;-webkit-overflow-scrolling:touch}
.status-tabs button{flex:0 0 auto;white-space:nowrap;min-height:34px;padding:6px 12px;border-radius:999px;border:1px solid var(--line);background:#fff;color:var(--text);font-size:12px;font-weight:600}
.status-tabs button.on{background:var(--bronze);color:#fff;border-color:var(--bronze)}
</style>
</head>
<body>
<header class="top">
  <div class="row" style="justify-content:space-between;align-items:flex-start">
    <div>
      <h1>สั่งพิเศษ · <span>__BRANCH__</span></h1>
      <p class="sub"><span>__USER__</span> · ขาย catch-all เสมอ · <span id="writeBadge"></span></p>
    </div>
    <div id="kcwShellSlot"></div>
  </div>
  <nav class="tabs">
    <button type="button" data-tab="list" class="on">รายการ</button>
    <button type="button" data-tab="new">+ สร้าง</button>
  </nav>
</header>

<main>
<section id="tab-list">
  <div class="panel">
    <div class="status-tabs" id="statusTabs"></div>
    <p class="meta" style="margin-top:8px">จัดการรหัสพิเศษ → <a href="/sale-special/products/">โปรโมตเป็น BCODE</a></p>
  </div>
  <div id="list" class="list"></div>
  <p id="empty" class="empty hidden">ไม่มีรายการในสถานะนี้</p>
</section>

<section id="tab-new" class="panel hidden">
  <p class="note">ทุกบิลขายใช้ catch-all BCODE + soft SKU ใน remark — ไม่สลับเป็นรหัสจริงกลางทาง</p>
  <label class="field"><span>คำอธิบายสินค้า (soft SKU)</span>
    <input id="nDescr" placeholder="เช่น ชุดข้อต่อพิเศษตามแบบ">
  </label>
  <label class="field"><span>ซัพพลายเออร์ (hint)</span><input id="nSupplier"></label>
  <div class="row">
    <label class="field"><span>ลูกค้า</span><input id="nCust"></label>
    <label class="field"><span>รหัสลูกหนี้</span><input id="nAcct"></label>
  </div>
  <div class="row">
    <label class="field"><span>จำนวน</span><input id="nQty" type="number" min="0.01" step="1" value="1"></label>
    <label class="field"><span>ราคา</span><input id="nPrice" type="number" min="0" step="0.01"></label>
  </div>
  <div class="row">
    <label class="field"><span>ประเภทบิล</span>
      <select id="nVat">
        <option value="non_vat">Non-VAT</option>
        <option value="vat">VAT</option>
      </select>
    </label>
    <label class="field"><span>ขายเป็น</span>
      <select id="nKind"><option value="cash">สด</option><option value="credit">เชื่อ</option></select>
    </label>
  </div>
  <div class="row">
    <label class="field"><span>มัดจำ</span><input id="nDeposit" type="number" min="0" step="0.01" value="0"></label>
    <label class="field"><span>ETA</span><input id="nEta" type="date"></label>
  </div>
  <label class="field"><span>หมายเหตุ</span><textarea id="nNotes" rows="2"></textarea></label>
  <div class="row" style="margin-top:10px">
    <button type="button" id="btnCreate" disabled>สร้างรายการ</button>
  </div>
  <p class="meta" id="createMsg"></p>
</section>
</main>

<dialog class="sheet" id="actSheet">
  <h3 id="actTitle">รายการ</h3>
  <p class="meta" id="actMeta"></p>
  <label class="field"><span>เปลี่ยนสถานะ</span><select id="actStatus"></select></label>
  <div class="acts">
    <button type="button" id="actSave">บันทึกสถานะ</button>
    <button type="button" class="ok" id="actPost">ออกบิล (catch-all)</button>
    <button type="button" class="ghost" id="actClose">ปิด</button>
  </div>
  <p class="meta" id="actMsg"></p>
</dialog>

<script>
const USER = __USER_JSON__;
const BRANCH = __BRANCH_JSON__;
const WRITE = __WRITE__;
const MODE = "__MODE__";
const API_PREFIX = "/sale-" + MODE + "/api";
const STATUSES = __STATUSES_JSON__;
/*__JS_HELPERS__*/

const state = { status: "pending", orders: [], current: null, meta: null };

$("writeBadge").textContent = WRITE ? "เขียนได้" : "อ่านอย่างเดียว";
$("btnCreate").disabled = !WRITE;

$("statusTabs").innerHTML = STATUSES.map(([k,l],i)=>
  `<button type="button" data-st="${k}" class="${i===0?"on":""}">${esc(l)}</button>`
).join("");

function labelStatus(k){
  const hit = STATUSES.find(x=>x[0]===k);
  return hit ? hit[1] : k;
}

function renderList(){
  const rows = state.orders || [];
  show($("empty"), !rows.length);
  $("list").innerHTML = rows.map(o=>{
    const soft = o.products || {};
    const sku = soft.sku || o.soft_sku || "—";
    return `<div class="card" data-id="${esc(o.id)}">
      <div class="h">
        <div>
          <div class="t">${esc(soft.descr || o.descr || sku)}</div>
          <div class="meta">${esc(sku)} · ${esc(o.customer_name||o.acctno||"—")} · qty ${esc(o.qty)} · ${money(o.price)}</div>
        </div>
        <span class="chip">${esc(labelStatus(o.status))}</span>
      </div>
      <div class="meta" style="margin-top:6px">มัดจำ ${money(o.deposit||0)}${o.eta?" · ETA "+esc(o.eta):""}${o.posted_billno?" · บิล "+esc(o.posted_billno):""}</div>
    </div>`;
  }).join("");
  $("list").querySelectorAll(".card").forEach(card=>{
    card.onclick = ()=>openOrder(card.dataset.id);
  });
}

async function loadList(){
  try {
    const data = await api("orders?status="+encodeURIComponent(state.status)+"&branch="+encodeURIComponent(BRANCH));
    state.orders = Array.isArray(data) ? data : (data.orders || data.items || []);
  } catch(e) {
    state.orders = [];
    $("list").innerHTML = `<p class="err">${esc(e.message)}</p>`;
    return;
  }
  renderList();
}

function openOrder(id){
  const o = state.orders.find(x=>String(x.id)===String(id));
  if (!o) return;
  state.current = o;
  const soft = o.products || {};
  $("actTitle").textContent = soft.descr || soft.sku || "รายการ";
  $("actMeta").textContent = `${soft.sku||"—"} · ${o.customer_name||""} · ${money(o.price)}`;
  $("actStatus").innerHTML = STATUSES.map(([k,l])=>
    `<option value="${k}" ${o.status===k?"selected":""}>${esc(l)}</option>`
  ).join("");
  $("actMsg").textContent = "";
  $("actPost").disabled = !WRITE || o.status==="closed" || o.status==="cancelled";
  $("actSave").disabled = !WRITE;
  openSheet("actSheet");
}

$("statusTabs").addEventListener("click", (ev)=>{
  const b = ev.target.closest("[data-st]"); if (!b) return;
  $("statusTabs").querySelectorAll("button").forEach(x=>x.classList.toggle("on", x===b));
  state.status = b.dataset.st;
  loadList();
});

document.querySelectorAll("header .tabs button").forEach(btn=>{
  btn.addEventListener("click", ()=>{
    document.querySelectorAll("header .tabs button").forEach(b=>b.classList.remove("on"));
    btn.classList.add("on");
    const tab = btn.dataset.tab;
    show($("tab-list"), tab==="list");
    show($("tab-new"), tab==="new");
  });
});

$("btnCreate").onclick = async ()=>{
  $("createMsg").textContent = "กำลังบันทึก…";
  try {
    await api("orders", {method:"POST", body:{
      branch: BRANCH,
      descr: $("nDescr").value.trim(),
      supplier: $("nSupplier").value.trim(),
      customer_name: $("nCust").value.trim(),
      acctno: $("nAcct").value.trim(),
      qty: Number($("nQty").value)||1,
      price: Number($("nPrice").value)||0,
      vat_intent: $("nVat").value,
      sale_kind: $("nKind").value,
      deposit: Number($("nDeposit").value)||0,
      eta: $("nEta").value || null,
      notes: $("nNotes").value.trim(),
      status: "pending",
    }});
    $("createMsg").textContent = "สร้างแล้ว";
    $("createMsg").className = "meta ok";
    ["nDescr","nSupplier","nCust","nAcct","nNotes"].forEach(id=>$(id).value="");
    $("nQty").value="1"; $("nPrice").value=""; $("nDeposit").value="0";
    state.status = "pending";
    document.querySelectorAll("header .tabs button").forEach(b=>b.classList.toggle("on", b.dataset.tab==="list"));
    show($("tab-list"), true); show($("tab-new"), false);
    $("statusTabs").querySelectorAll("button").forEach(b=>b.classList.toggle("on", b.dataset.st==="pending"));
    loadList();
  } catch(e) {
    $("createMsg").textContent = e.message || String(e);
    $("createMsg").className = "err";
  }
};

$("actSave").onclick = async ()=>{
  if (!state.current) return;
  $("actMsg").textContent = "บันทึก…";
  try {
    await api("orders/"+encodeURIComponent(state.current.id)+"/status", {
      method:"POST", body:{ status: $("actStatus").value },
    });
    closeSheet("actSheet");
    loadList();
  } catch(e) { $("actMsg").textContent = e.message; $("actMsg").className="err"; }
};

$("actPost").onclick = async ()=>{
  if (!state.current || !WRITE) return;
  $("actMsg").textContent = "ออกบิล catch-all…";
  try {
    const res = await api("orders/"+encodeURIComponent(state.current.id)+"/post", {
      method:"POST", body:{ operator: USER },
    });
    $("actMsg").textContent = "บิล "+(res.billno||"—")+" · soft "+(res.soft_sku||"");
    $("actMsg").className = "meta ok";
    loadList();
  } catch(e) { $("actMsg").textContent = e.message; $("actMsg").className="err"; }
};
$("actClose").onclick = ()=>closeSheet("actSheet");

async function boot(){
  try { state.meta = await api("meta"); } catch(e) {}
  loadList();
}
boot();
</script>
</body>
</html>
"""

__all__ = ["APP", "SESSION_COOKIE", "MODE", "STATUSES", "page"]
