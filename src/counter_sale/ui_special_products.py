"""Soft SKU management + promote → ICMAS (admin)."""

from __future__ import annotations

import html as html_lib
import json

from src.counter_sale import APP, SESSION_COOKIE
from src.counter_sale.ui_common import ACCENT_SPECIAL, JS_HELPERS, css_with_accent

MODE = "special"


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
    )


_HTML = r"""<!doctype html>
<html lang="th">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"/>
<title>จัดการรหัสพิเศษ</title>
<link href="https://fonts.googleapis.com/css2?family=Prompt:wght@400;500;600;700&display=swap" rel="stylesheet"/>
<style>/*__CSS__*/
main{padding-bottom:calc(24px + env(safe-area-inset-bottom))}
</style>
</head>
<body>
<header class="top">
  <div class="row" style="justify-content:space-between;align-items:flex-start">
    <div>
      <h1>จัดการรหัสพิเศษ</h1>
      <p class="sub"><span>__USER__</span> · <span>__BRANCH__</span> · soft SKU → ICMAS · <span id="writeBadge"></span></p>
    </div>
    <div id="kcwShellSlot"></div>
  </div>
  <nav class="tabs">
    <button type="button" data-tab="list" class="on">รายการ soft</button>
    <button type="button" data-tab="new">+ soft SKU</button>
  </nav>
</header>

<main>
<section id="tab-list">
  <div class="panel">
    <p class="meta"><a href="/sale-special/">← กลับรายการสั่งพิเศษ</a></p>
    <label class="field"><span>ค้นหา</span><input id="q" placeholder="SP-… / คำอธิบาย"></label>
  </div>
  <div id="list" class="list"></div>
  <p id="empty" class="empty hidden">ยังไม่มี soft SKU</p>
</section>

<section id="tab-new" class="panel hidden">
  <label class="field"><span>คำอธิบาย</span><input id="nDescr" required></label>
  <label class="field"><span>ซัพพลายเออร์</span><input id="nSupplier"></label>
  <label class="field"><span>ราคาล่าสุด</span><input id="nQuote" type="number" min="0" step="0.01"></label>
  <label class="field"><span>หมายเหตุ</span><textarea id="nNotes" rows="2"></textarea></label>
  <button type="button" id="btnCreate" style="margin-top:10px" disabled>สร้าง soft SKU</button>
  <p class="meta" id="createMsg"></p>
</section>
</main>

<dialog class="sheet" id="promoteSheet">
  <h3>โปรโมตเป็น BCODE</h3>
  <p class="meta" id="promMeta"></p>
  <p class="note">สร้างรหัสจริงใน ICMAS แล้วเก็บ promoted_bcode — บิลเก่าที่ขาย catch-all ยังมี soft id ใน remark</p>
  <label class="field"><span>BCODE ใหม่</span><input id="promBcode" placeholder="รหัส PARTS9" autocomplete="off"></label>
  <label class="field"><span>ชื่อสินค้า</span><input id="promDescr"></label>
  <label class="field"><span>หน่วย</span><input id="promUi" value="ชิ้น"></label>
  <div class="acts">
    <button type="button" class="ok" id="promGo">โปรโมต</button>
    <button type="button" class="ghost" id="promClose">ปิด</button>
  </div>
  <p class="meta" id="promMsg"></p>
</dialog>

<script>
const USER = __USER_JSON__;
const BRANCH = __BRANCH_JSON__;
const WRITE = __WRITE__;
const MODE = "__MODE__";
const API_PREFIX = "/sale-" + MODE + "/api";
/*__JS_HELPERS__*/

const state = { products: [], current: null, filter: "" };

$("writeBadge").textContent = WRITE ? "เขียนได้" : "อ่านอย่างเดียว";
$("btnCreate").disabled = !WRITE;

function render(){
  const q = state.filter.trim().toLowerCase();
  const rows = (state.products||[]).filter(p=>{
    if (!q) return true;
    const blob = `${p.sku||""} ${p.descr||""} ${p.promoted_bcode||""}`.toLowerCase();
    return blob.includes(q);
  });
  show($("empty"), !rows.length);
  $("list").innerHTML = rows.map(p=>{
    const archived = p.status === "archived" || p.promoted_bcode;
    return `<div class="card" data-id="${esc(p.id)}">
      <div class="h">
        <div>
          <div class="t">${esc(p.descr||"—")}</div>
          <div class="meta">${esc(p.sku||"")} · quote ${money(p.last_quote||0)}${p.supplier_hint?" · "+esc(p.supplier_hint):""}</div>
        </div>
        ${archived
          ? `<span class="chip ok">${esc(p.promoted_bcode||"archived")}</span>`
          : `<span class="chip">active</span>`}
      </div>
      <div class="row" style="margin-top:8px">
        ${!archived && WRITE ? `<button type="button" data-act="promote" data-id="${esc(p.id)}">โปรโมต → ICMAS</button>` : ""}
      </div>
    </div>`;
  }).join("");
  $("list").querySelectorAll("[data-act=promote]").forEach(btn=>{
    btn.onclick = (ev)=>{ ev.stopPropagation(); openPromote(btn.dataset.id); };
  });
}

async function load(){
  try {
    const data = await api("products");
    state.products = Array.isArray(data) ? data : (data.products || data.items || []);
  } catch(e) {
    $("list").innerHTML = `<p class="err">${esc(e.message)}</p>`;
    return;
  }
  render();
}

function openPromote(id){
  const p = state.products.find(x=>String(x.id)===String(id));
  if (!p) return;
  state.current = p;
  $("promMeta").textContent = `${p.sku||""} · ${p.descr||""}`;
  $("promDescr").value = p.descr || "";
  $("promBcode").value = "";
  $("promMsg").textContent = "";
  openSheet("promoteSheet");
}

$("q").addEventListener("input", ()=>{ state.filter = $("q").value; render(); });

document.querySelectorAll("header .tabs button").forEach(btn=>{
  btn.addEventListener("click", ()=>{
    document.querySelectorAll("header .tabs button").forEach(b=>b.classList.remove("on"));
    btn.classList.add("on");
    show($("tab-list"), btn.dataset.tab==="list");
    show($("tab-new"), btn.dataset.tab==="new");
  });
});

$("btnCreate").onclick = async ()=>{
  const descr = $("nDescr").value.trim();
  if (!descr) { $("createMsg").textContent = "ใส่คำอธิบาย"; return; }
  $("createMsg").textContent = "กำลังสร้าง…";
  try {
    await api("products", {method:"POST", body:{
      descr,
      supplier_hint: $("nSupplier").value.trim(),
      last_quote: Number($("nQuote").value)||null,
      notes: $("nNotes").value.trim(),
    }});
    $("createMsg").textContent = "สร้างแล้ว";
    $("createMsg").className = "meta ok";
    $("nDescr").value=""; $("nSupplier").value=""; $("nQuote").value=""; $("nNotes").value="";
    document.querySelectorAll("header .tabs button").forEach(b=>b.classList.toggle("on", b.dataset.tab==="list"));
    show($("tab-list"), true); show($("tab-new"), false);
    load();
  } catch(e) {
    $("createMsg").textContent = e.message || String(e);
    $("createMsg").className = "err";
  }
};

$("promGo").onclick = async ()=>{
  if (!state.current || !WRITE) return;
  const bcode = $("promBcode").value.trim();
  if (!bcode) { $("promMsg").textContent = "ใส่ BCODE"; return; }
  $("promMsg").textContent = "กำลังโปรโมต…";
  try {
    await api("products/"+encodeURIComponent(state.current.id)+"/promote", {
      method:"POST",
      body:{
        bcode,
        descr: $("promDescr").value.trim(),
        ui: $("promUi").value.trim() || "ชิ้น",
        branch: BRANCH,
        operator: USER,
      },
    });
    $("promMsg").textContent = "โปรโมตแล้ว";
    $("promMsg").className = "meta ok";
    closeSheet("promoteSheet");
    load();
  } catch(e) {
    $("promMsg").textContent = e.message || String(e);
    $("promMsg").className = "err";
  }
};
$("promClose").onclick = ()=>closeSheet("promoteSheet");

load();
</script>
</body>
</html>
"""

__all__ = ["APP", "SESSION_COOKIE", "MODE", "page"]
