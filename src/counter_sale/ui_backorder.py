"""รอสินค้า (backorder) list + create + mark arrived."""

from __future__ import annotations

import html as html_lib
import json

from src.counter_sale import APP, SESSION_COOKIE
from src.counter_sale.ui_common import ACCENT_BACKORDER, JS_HELPERS, css_with_accent

MODE = "backorder"

STATUSES = (
    ("waiting", "รอของ"),
    ("ready", "ของถึงแล้ว"),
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
        _HTML.replace("/*__CSS__*/", css_with_accent(ACCENT_BACKORDER))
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
<title>รอสินค้า</title>
<link href="https://fonts.googleapis.com/css2?family=Prompt:wght@400;500;600;700&display=swap" rel="stylesheet"/>
<style>/*__CSS__*/
main{padding-bottom:calc(24px + env(safe-area-inset-bottom))}
.status-tabs{display:flex;gap:6px;overflow-x:auto;padding-bottom:4px}
.status-tabs button{flex:0 0 auto;white-space:nowrap;min-height:34px;padding:6px 12px;border-radius:999px;border:1px solid var(--line);background:#fff;color:var(--text);font-size:12px;font-weight:600}
.status-tabs button.on{background:var(--bronze);color:#fff;border-color:var(--bronze)}
</style>
</head>
<body>
<header class="top">
  <div class="row" style="justify-content:space-between;align-items:flex-start">
    <div>
      <h1>รอสินค้า · <span>__BRANCH__</span></h1>
      <p class="sub"><span>__USER__</span> · BCODE จริงที่สต็อกไม่พอ · <span id="writeBadge"></span></p>
    </div>
    <div id="kcwShellSlot"></div>
  </div>
  <nav class="tabs">
    <button type="button" data-tab="list" class="on">รายการ</button>
    <button type="button" data-tab="new">+ สร้างรายการรอ</button>
  </nav>
</header>

<main>
<section id="tab-list">
  <div class="panel">
    <div class="status-tabs" id="statusTabs"></div>
  </div>
  <div id="list" class="list"></div>
  <p id="empty" class="empty hidden">ไม่มีรายการ</p>
</section>

<section id="tab-new" class="panel hidden">
  <p class="note">ต้องเป็นรหัสในแคตตาล็อก (ICMAS) — ไม่ใช่สั่งพิเศษ</p>
  <label class="field"><span>รหัสสินค้า</span>
    <input id="nBcode" class="scan" placeholder="สแกน / พิมพ์ BCODE" autocomplete="off">
  </label>
  <p class="meta" id="prodHint"></p>
  <div class="row">
    <label class="field"><span>ลูกค้า</span><input id="nCust"></label>
    <label class="field"><span>รหัสลูกหนี้</span><input id="nAcct"></label>
  </div>
  <div class="row">
    <label class="field"><span>จำนวน</span><input id="nQty" type="number" min="0.01" step="1" value="1"></label>
    <label class="field"><span>ราคา/quote</span><input id="nPrice" type="number" min="0" step="0.01"></label>
  </div>
  <div class="row">
    <label class="field"><span>รับสินค้า</span>
      <select id="nFulfill"><option value="pickup">มารับ</option><option value="ship">จัดส่ง</option></select>
    </label>
    <label class="field"><span>มัดจำ</span><input id="nDeposit" type="number" min="0" step="0.01" value="0"></label>
  </div>
  <label class="field"><span>ETA</span><input id="nEta" type="date"></label>
  <label class="field"><span>หมายเหตุ</span><textarea id="nNotes" rows="2"></textarea></label>
  <button type="button" id="btnCreate" style="margin-top:10px" disabled>สร้างรายการรอ</button>
  <p class="meta" id="createMsg"></p>
</section>
</main>

<dialog class="sheet" id="actSheet">
  <h3 id="actTitle">รายการรอ</h3>
  <p class="meta" id="actMeta"></p>
  <div id="actPo" class="note hidden"></div>
  <div class="acts">
    <button type="button" class="ok" id="actArrived">ของถึงแล้ว</button>
    <a class="btn ghost" id="actPoLink" href="#" target="_blank" rel="noopener">ไปสั่งซื้อ</a>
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

const state = { status: "waiting", holds: [], current: null, product: null, meta: null };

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
  const rows = state.holds || [];
  show($("empty"), !rows.length);
  $("list").innerHTML = rows.map(h=>{
    const po = h.po_ref || h.po_billno;
    return `<div class="card" data-id="${esc(h.id)}">
      <div class="h">
        <div>
          <div class="t">${esc(h.descr||h.bcode)}</div>
          <div class="meta">${esc(h.bcode)} · ${esc(h.customer_name||h.acctno||"—")} · qty ${esc(h.qty)}</div>
        </div>
        <span class="chip ${h.status==="ready"?"ok":""}">${esc(labelStatus(h.status))}</span>
      </div>
      <div class="meta" style="margin-top:6px">
        ${po ? `<span class="chip ok">มี PO เปิดแล้ว · ${esc(po)}</span>` : `<span class="chip warn">ยังไม่มี PO</span>`}
        ${h.eta ? " · ETA "+esc(h.eta) : ""}
        · ${h.fulfill==="ship"?"จัดส่ง":"มารับ"}
      </div>
    </div>`;
  }).join("");
  $("list").querySelectorAll(".card").forEach(card=>{
    card.onclick = ()=>openHold(card.dataset.id);
  });
}

async function loadList(){
  try {
    const data = await api("holds?status="+encodeURIComponent(state.status)+"&branch="+encodeURIComponent(BRANCH));
    state.holds = Array.isArray(data) ? data : (data.holds || data.items || []);
  } catch(e) {
    state.holds = [];
    $("list").innerHTML = `<p class="err">${esc(e.message)}</p>`;
    return;
  }
  renderList();
}

function openHold(id){
  const h = state.holds.find(x=>String(x.id)===String(id));
  if (!h) return;
  state.current = h;
  $("actTitle").textContent = h.descr || h.bcode;
  $("actMeta").textContent = `${h.bcode} · ${h.customer_name||""} · qty ${h.qty} · ${money(h.price)}`;
  const po = h.po_ref || h.po_billno;
  const poBox = $("actPo");
  if (po) {
    poBox.textContent = "มี PO เปิดแล้ว: " + po;
    poBox.className = "note ok";
    show(poBox, true);
  } else {
    poBox.textContent = "ยังไม่มี PO — กดไปสั่งซื้อเพื่อเปิดใน hq-po / รอสั่ง";
    poBox.className = "note";
    show(poBox, true);
  }
  const hq = (state.meta && state.meta.hq_po_url) || "";
  const link = $("actPoLink");
  if (hq) {
    const u = new URL(hq.endsWith("/") ? hq : hq+"/", location.origin);
    u.searchParams.set("bcode", h.bcode || "");
    u.searchParams.set("waiting", "1");
    link.href = u.toString();
    show(link, true);
  } else {
    link.href = "#";
    show(link, !!h.bcode);
    if (h.bcode) link.href = "/hq-po/?bcode="+encodeURIComponent(h.bcode);
  }
  $("actArrived").disabled = !WRITE || h.status === "ready" || h.status === "closed";
  $("actMsg").textContent = "";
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
    show($("tab-list"), btn.dataset.tab==="list");
    show($("tab-new"), btn.dataset.tab==="new");
  });
});

async function lookupBcode(){
  const code = $("nBcode").value.trim();
  if (!code) { state.product = null; $("prodHint").textContent = ""; return; }
  try {
    const p = await api("product?bcode="+encodeURIComponent(code));
    state.product = p;
    $("prodHint").textContent = `${p.descr||""} · OH ${p.qtyoh2??"—"} · ราคา ${money(p.price1||0)}`;
    $("prodHint").className = "meta";
    if (!$("nPrice").value) $("nPrice").value = String(p.price1 || p.prices?.price1 || "");
  } catch(e) {
    state.product = null;
    $("prodHint").textContent = e.message || "ไม่พบในแคตตาล็อก";
    $("prodHint").className = "err";
  }
}
$("nBcode").addEventListener("keydown", (ev)=>{
  if (ev.key==="Enter") { ev.preventDefault(); lookupBcode(); }
});
$("nBcode").addEventListener("blur", lookupBcode);

$("btnCreate").onclick = async ()=>{
  if (!WRITE) return;
  const bcode = $("nBcode").value.trim();
  if (!bcode) { $("createMsg").textContent = "ใส่รหัสสินค้า"; return; }
  if (!$("nCust").value.trim() && !$("nAcct").value.trim()) {
    $("createMsg").textContent = "ใส่ลูกค้า"; $("createMsg").className="err"; return;
  }
  $("createMsg").textContent = "กำลังสร้าง…";
  try {
    await api("holds", {method:"POST", body:{
      branch: BRANCH,
      bcode,
      qty: Number($("nQty").value)||1,
      price: Number($("nPrice").value)||null,
      customer_name: $("nCust").value.trim(),
      acctno: $("nAcct").value.trim(),
      fulfill: $("nFulfill").value,
      deposit: Number($("nDeposit").value)||0,
      eta: $("nEta").value || null,
      notes: $("nNotes").value.trim(),
      source: "manual",
    }});
    $("createMsg").textContent = "สร้างแล้ว";
    $("createMsg").className = "meta ok";
    $("nBcode").value=""; $("nCust").value=""; $("nAcct").value=""; $("nNotes").value="";
    $("nQty").value="1"; $("nPrice").value=""; $("nDeposit").value="0";
    state.product = null; $("prodHint").textContent = "";
    document.querySelectorAll("header .tabs button").forEach(b=>b.classList.toggle("on", b.dataset.tab==="list"));
    show($("tab-list"), true); show($("tab-new"), false);
    state.status = "waiting";
    $("statusTabs").querySelectorAll("button").forEach(b=>b.classList.toggle("on", b.dataset.st==="waiting"));
    loadList();
  } catch(e) {
    $("createMsg").textContent = e.message || String(e);
    $("createMsg").className = "err";
  }
};

$("actArrived").onclick = async ()=>{
  if (!state.current || !WRITE) return;
  $("actMsg").textContent = "บันทึก…";
  try {
    await api("holds/"+encodeURIComponent(state.current.id)+"/arrived", {method:"POST", body:{}});
    $("actMsg").textContent = "แจ้งเจ้าของเคสแล้ว";
    $("actMsg").className = "meta ok";
    closeSheet("actSheet");
    loadList();
  } catch(e) {
    $("actMsg").textContent = e.message || String(e);
    $("actMsg").className = "err";
  }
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
