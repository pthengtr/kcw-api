from __future__ import annotations

import html as html_lib
import json

from src.parts9_explorer.product_form import PRODUCT_FORM_CSS, PRODUCT_FORM_JS

APP = "kcw-hq-receive"
SESSION_COOKIE = "kcw_hq_receive"


def page(*, user_name: str = "", write_enabled: bool = False, can_unlock: bool = False) -> str:
    who = (user_name or "operator").strip()
    return (
        _HTML.replace("/*__PRODUCT_FORM_CSS__*/", PRODUCT_FORM_CSS)
        .replace("/*__PRODUCT_FORM_JS__*/", PRODUCT_FORM_JS)
        .replace("__USER_JSON__", json.dumps(who, ensure_ascii=False))
        .replace("__USER__", html_lib.escape(who))
        .replace("__WRITE__", "true" if write_enabled else "false")
        .replace("__CAN_UNLOCK__", "true" if can_unlock else "false")
    )


_HTML = r"""<!doctype html>
<html lang="th">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"/>
<title>คีย์สินค้าเข้า HQ</title>
<link href="https://fonts.googleapis.com/css2?family=Prompt:wght@400;500;600;700&display=swap" rel="stylesheet"/>
<style>
:root{
  --green:#166534;--bronze:#8B632F;--line:#dbe3ef;--muted:#64748b;--text:#0f172a;--bg:#F6F2EB;--card:#FFFFFF;
  --warn:#9a3412;--warn-bg:#fff7ed;--bad:#b42318;--bad-bg:#fef3f2;--wash:#f0fdf4;
}
*{box-sizing:border-box}
html,body{margin:0;min-height:100%}
body{font-family:Prompt,"Noto Sans Thai",system-ui,sans-serif;background:var(--bg);color:var(--text)}
header{position:sticky;top:0;z-index:8;background:#8B632F;color:#FFFFFF;padding:max(14px,env(safe-area-inset-top)) 14px 12px}
header h1{margin:0;font-size:18px;font-weight:650}
header p{margin:2px 0 10px;font-size:13px;opacity:.92}
.tabs{display:flex;gap:8px;flex-wrap:wrap}
.tabs button{flex:1;min-width:5.5rem;min-height:40px;border:1px solid rgba(255,255,255,.45);background:transparent;color:#fff;border-radius:999px;padding:8px 10px;font-size:13px;font-weight:600}
.tabs button.on{background:#FFFFFF;color:var(--bronze);border-color:#FFFFFF}
#statusBar{color:var(--text);font-size:13px;font-weight:500}
main{padding:12px 12px calc(24px + env(safe-area-inset-bottom));max-width:960px;margin:0 auto}
.note{background:var(--warn-bg);color:var(--warn);border-radius:12px;padding:10px 12px;font-size:13px;line-height:1.45;margin-bottom:12px}
.note.bad{background:var(--bad-bg);color:var(--bad)}
.panel{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:12px;margin-bottom:12px}
.bar{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:10px;align-items:center}
input,select,button,textarea{font:inherit}
input,select,textarea{border:1px solid #d0d5dd;border-radius:10px;padding:9px 11px;background:#fff;min-width:0}
button{border:0;border-radius:10px;padding:9px 12px;background:var(--bronze);color:#FFFFFF;font-weight:600;cursor:pointer}
button.ghost{background:#fff;color:#334155;border:1px solid #d0d5dd}
button:disabled{opacity:.55;cursor:default}
.list .row{display:flex;gap:10px;align-items:flex-start;border:1px solid var(--line);border-radius:12px;padding:10px;margin-top:8px;background:#fff}
.list .row.on{border-color:var(--bronze);background:var(--bg)}
.meta{color:var(--muted);font-size:12px;margin-top:3px}
.hq-oh{color:#1d4ed8;font-weight:600}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.field{display:grid;gap:4px;font-size:13px}
.field > span{color:#475467;font-size:12px}
.field input.field-invalid{border-color:var(--bad)}
.field .field-warn{color:var(--bad);font-size:12px;line-height:1.35}
/* document header: compact 2-row desktop layout (widths sized to content) */
.doc-grid{display:grid;gap:8px}
.doc-row{display:grid;gap:8px;align-items:start}
.doc-row .field input,.doc-row .field select{width:100%}
@media (min-width:721px){
  .doc-row-1{grid-template-columns:minmax(11.5rem,1.35fr) minmax(8.5rem,1.15fr) 8.75rem 8.75rem}
  .doc-row-2{grid-template-columns:minmax(8rem,9.5rem) minmax(7rem,8.5rem) minmax(8rem,1fr)}
}
@media (max-width:720px) and (min-width:480px){
  .doc-row-1{grid-template-columns:1fr 1fr}
  .doc-row-2{grid-template-columns:1fr 1fr}
  .doc-row-2 .field-receiver{grid-column:1 / -1}
}
@media (max-width:479px){
  .doc-row{grid-template-columns:1fr}
}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{border-bottom:1px solid #eaecf0;padding:7px 4px;text-align:left;vertical-align:top}
th.num,td.num{text-align:right;white-space:nowrap}
.chip{display:inline-block;border-radius:999px;padding:2px 8px;font-size:12px;background:#f2f4f7}
.chip.ok{background:#dcfce7;color:#166534}
.note.ok{background:var(--wash);color:var(--green)}
.chip.hold,.chip.mismatch{background:#ffedd5;color:#9a3412}
.chip.canceled{background:#fee4e2;color:#b42318}
button.danger{background:#fff;color:var(--bad);border:1px solid #fda29b}
.totals{display:grid;gap:4px;font-size:14px;margin-top:8px}
.totals div{display:flex;justify-content:space-between}
.totals .net{font-weight:700;font-size:16px;margin-top:4px}
.err{color:var(--bad);font-size:13px;margin-top:8px}
.preview{max-width:12rem;border:1px solid var(--line);border-radius:8px;background:#fff}
dialog{border:1px solid var(--line);border-radius:14px;padding:16px;max-width:28rem;width:calc(100% - 24px)}
dialog::backdrop{background:rgba(15,23,42,.35)}
dialog h3{margin:0 0 10px;font-size:16px}
.num input[type=text]{width:5.5rem;text-align:right;font:inherit;border:1px solid #d0d5dd;border-radius:8px;padding:6px 8px}
.thumb{width:44px;height:44px;object-fit:cover;border-radius:8px;background:#e2e8f0;display:block;flex:none}
.thumb-btn{padding:0;border:0;background:transparent;border-radius:8px;flex:none;cursor:zoom-in;line-height:0}
/* PO rows: title then line items stacked (not side-by-side on wide screens) */
#openPos .row{flex-direction:column;gap:0}
.po-lines{margin:8px 0 0 28px;display:grid;gap:6px;width:100%;max-width:42rem}
.po-line{display:flex;gap:8px;align-items:flex-start;padding:6px 8px;border:1px solid #eef2f7;border-radius:10px;background:#f8fafc;font-size:12px}
.po-line .grow{flex:1;min-width:0}
.po-line .bits{color:var(--muted);margin-top:2px;line-height:1.35}
.linkish{background:transparent;border:0;color:var(--bronze);padding:0;font:inherit;font-weight:600;cursor:pointer;text-decoration:underline}
#photoOverlay{position:fixed;inset:0;z-index:40;background:rgba(15,23,42,.55);display:flex;align-items:center;justify-content:center;padding:16px}
#photoOverlay[hidden]{display:none}
#photoOverlay img{max-width:min(92vw,28rem);max-height:80vh;border-radius:12px;background:#fff}
.hit{display:grid;gap:6px}
.hit .acts{display:flex;gap:6px;flex-wrap:wrap}
.hit .acts button{padding:6px 10px;font-size:12px}
#addProductDlg,#newProductDlg,#editProductDlg{max-width:40rem;max-height:92vh;overflow:auto}
/* central PARTS9 product form (shared with the explorer) */
.edit-grid{display:grid;gap:.45rem;grid-template-columns:1fr}
@media (min-width:560px){.edit-grid{grid-template-columns:1fr 1fr}}
.edit-grid .span2{grid-column:1 / -1}
.edit-grid input,.edit-grid select,.edit-grid textarea{width:100%}
.edit-msg{font-size:.8rem;margin:.35rem 0 0;min-height:1.1em}
.edit-msg.ok{color:var(--green)}.edit-msg.err{color:var(--bad)}
.field-lbl{font-size:12px;color:#475467}
.copy-btn{display:inline-flex;align-items:center;justify-content:center;width:22px;height:22px;padding:0;border:0;background:transparent;color:var(--bronze);cursor:pointer}
.copy-btn svg{width:14px;height:14px;pointer-events:none}
.mini-btn{font-size:.76rem;padding:.28rem .5rem;line-height:1.2}
.unit-pick{display:inline-flex;flex-wrap:nowrap;gap:4px;margin:0;align-items:center}
.unit-pick button.unit{min-height:30px;border:1px solid #d0d5dd;background:#fff;border-radius:999px;padding:3px 9px;font-size:12px;font-weight:650;color:#334155}
.unit-pick button.unit.on{background:var(--bronze);color:#fff;border-color:var(--bronze)}
.unit-stock{display:block;margin-top:2px;font-size:11px;color:var(--muted);white-space:nowrap}
/*__PRODUCT_FORM_CSS__*/
.hist-wrap{overflow-x:auto}
.hist-wrap td.nowrap{white-space:nowrap}
#historyTable .hist-pay{white-space:nowrap}
#historyTable .chip.pay-credit{background:#e0e7ff;color:#3730a3}
#historyTable .chip.pay-cash{background:#f3e8ff;color:#6b21a8}
#historyTable .hist-pay .chip{padding:2px 7px}
#historyTable .hist-pay-none{color:var(--muted)}
#historyTable .hist-pay-inline{display:none}
/* Narrow screens: tuck the pay method under the net amount so the table gets no wider. */
@media (max-width:900px){
  #historyTable .hist-pay{display:none}
  #historyTable .hist-pay-inline{display:block;margin-top:3px}
  #historyTable th .hist-pay-inline{font-size:11px;font-weight:500;color:var(--muted);margin-top:0}
}
.hist-wrap th.sortable{cursor:pointer;user-select:none;white-space:nowrap}
.hist-wrap th.sortable:hover{color:#1d4ed8}
.hist-wrap th .sort-arrow{display:inline-block;min-width:1em;margin-left:3px;color:#1d4ed8}
.hist-wrap td .acts{display:flex;gap:6px;justify-content:flex-end;white-space:nowrap}
.hist-wrap td .acts button{padding:5px 10px;font-size:12px}
.hist-pager{display:flex;gap:8px;align-items:center;justify-content:space-between;flex-wrap:wrap;margin-top:10px}
.hist-pager .pager{display:flex;gap:4px;align-items:center;flex-wrap:wrap}
.hist-pager .pager button{padding:5px 10px;font-size:12px;min-width:2.1rem}
.hist-pager .pager button.on{border-color:var(--bronze,#b45309);color:var(--bronze,#b45309);font-weight:700}
.hist-dlg{max-width:min(78rem,calc(100% - 24px))}
.hist-dlg table{font-size:12px}
.amend-log details{margin-top:8px;padding:8px 10px;border:1px solid var(--line,#ddd);border-radius:8px;background:#fff}
.amend-log summary{cursor:pointer;list-style:none}
.amend-log summary::-webkit-details-marker{display:none}
.amend-log summary .amend-sum{display:flex;gap:8px;align-items:flex-start}
.amend-log summary .amend-sum::before{content:'▸';color:var(--muted);flex:none;line-height:1.4}
.amend-log details[open] summary .amend-sum::before{content:'▾'}
.amend-log .amend-detail{margin-top:8px}
.cn-doc-dlg{max-width:min(220mm,calc(100% - 16px));width:100%;height:min(92vh,1100px);padding:0;border-radius:14px;border:1px solid var(--line)}
.cn-doc-dlg[open]{display:flex;flex-direction:column}
.cn-doc-dlg .cn-doc-bar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:10px 12px;border-bottom:1px solid var(--line);background:#fff}
.cn-doc-dlg .cn-doc-bar strong{flex:1;font-size:14px}
.cn-doc-dlg iframe{flex:1;width:100%;border:0;background:#fff;min-height:0}
.queue-kinds{display:flex;gap:6px;flex-wrap:wrap;margin:0 0 10px}
.queue-kinds button{background:#fff;color:#334155;border:1px solid #d0d5dd;border-radius:999px;padding:7px 12px;font-size:12px;font-weight:600;min-height:36px}
.queue-kinds button.on{background:var(--bronze);color:#fff;border-color:var(--bronze)}
.queue-kinds button .qn{display:inline-block;min-width:1.25rem;margin-left:4px;padding:0 6px;border-radius:999px;background:rgba(15,23,42,.08);font-size:11px;font-weight:700}
.queue-kinds button.on .qn{background:rgba(255,255,255,.22)}
#queueTable{font-size:12px}
#queueTable th{white-space:nowrap;font-size:12px;color:#475467}
#queueTable td{vertical-align:middle}
#queueTable td.q-co{max-width:12rem}
#queueTable td.q-detail{max-width:16rem;color:var(--muted);line-height:1.35}
#queueTable td .acts{display:flex;gap:6px;justify-content:flex-end;flex-wrap:wrap}
#queueTable td .acts button{padding:5px 10px;font-size:12px}
#queueTable tr.q-expand td{background:#f8fafc;border-bottom:1px solid var(--line)}
#queueTable tr.q-expand .q-act-panel{display:flex;flex-direction:column;gap:8px;padding:4px 0}
#queueTable tr.q-expand .bar{margin:0}
.tax-do{border:1px solid var(--line);border-radius:10px;background:#fff;margin-top:6px;padding:8px 10px}
.tax-do.on{border-color:var(--bronze)}
.tax-do-head{display:flex;gap:8px;align-items:center;flex-wrap:wrap;cursor:pointer}
.tax-do-head .grow{flex:1;min-width:9rem}
.tax-do-list{max-height:26rem;overflow:auto}
.tax-check{display:grid;gap:3px;font-size:13px;max-width:30rem}
.tax-check div{display:flex;justify-content:space-between;gap:12px}
.tax-check .diff{font-weight:700;color:var(--green)}
.tax-check .diff.bad{color:var(--bad)}
@media (max-width:720px){
  #queueTable th:nth-child(4),#queueTable td.q-detail{display:none}
  #queueTable td.q-co{max-width:8rem}
}
@media (min-width:1000px){
  main:has(#tab-history:not([hidden])),main:has(#tab-stickers:not([hidden])),main:has(#tab-queue:not([hidden])){max-width:1100px}
  /* product-key table has many columns — use leftover screen width so desktop avoids horizontal scroll */
  main:has(#tab-receive:not([hidden])){max-width:min(1680px,calc(100vw - 24px))}
  /* PO/vendor pickers stay compact; draft/keying panel uses full main width */
  #tab-receive > .panel:not(#draftPanel){max-width:960px}
}
.subtabs{display:flex;gap:4px;border-bottom:1px solid var(--line);margin-bottom:8px}
.subtabs button{background:transparent;color:var(--muted);border:0;border-bottom:2px solid transparent;border-radius:0;padding:8px 14px;font-size:13px;font-weight:600}
.subtabs button.on{color:var(--bronze);border-bottom-color:var(--bronze)}
.sticker-tbl td.num input[type=number]{width:4.5rem;text-align:right}
.sticker-tbl tr.on{background:var(--bg)}
.sticker-tbl td .acts{display:flex;justify-content:flex-end}
/* line review: verified vs pending vs not-receiving (separate from hold) */
#draftLines tr.line-verified{background:#F0FDF4}
#draftLines tr.line-skip{background:#f1f5f9;opacity:.55}
#draftLines tr.line-hold:not(.line-skip){opacity:.55}
.btn-verify{min-width:2rem;padding:4px 8px;font-size:14px;line-height:1;border:1px solid #bbf7d0;background:#fff;color:#94a3b8;border-radius:8px}
.btn-verify.on{background:#F0FDF4;border-color:#86efac;color:#166534;font-weight:700}
.btn-verify:disabled{opacity:.4}
.line-filter{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0 0}
.line-filter button{padding:5px 10px;font-size:12px;border-radius:999px;background:#fff;color:#475467;border:1px solid #d0d5dd}
.line-filter button.on{background:#F0FDF4;color:#166534;border-color:#86efac;font-weight:650}
.line-seq{color:var(--muted);font-variant-numeric:tabular-nums;white-space:nowrap}
.draft-lines-wrap{overflow-x:auto;margin-top:10px;-webkit-overflow-scrolling:touch}
.sticker-tbl .empty{color:var(--muted);font-size:12px;padding:8px 0}
.sticker-tbl td.nowrap{white-space:nowrap}
:root{--acc:var(--bronze);--chip:#f2f4f7;--inset:#fff;--ok:var(--green);--down:var(--bad);--card:#fff}
/* 3-step receive wizard: vendor → PO → keying (same layout desktop/mobile) */
.recv-step-head{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:10px}
.recv-step-head strong{flex:1;min-width:0;font-size:14px}
.recv-step-num{display:inline-flex;align-items:center;justify-content:center;width:1.5rem;height:1.5rem;border-radius:999px;background:var(--bronze);color:#fff;font-size:12px;font-weight:700;flex:none}
.recv-step.done .recv-step-num{background:#dcfce7;color:#166534}
.combo{position:relative}
.combo-list{position:absolute;left:0;right:0;top:calc(100% + 4px);z-index:6;background:var(--card);border:1px solid var(--line);border-radius:10px;box-shadow:0 8px 24px rgba(15,23,42,.12);max-height:16rem;overflow:auto}
.combo-list.hidden{display:none}
.combo-list button{display:block;width:100%;text-align:left;border:0;background:none;padding:10px 12px;color:var(--text);border-radius:0;font-weight:500}
.combo-list button:hover,.combo-list button:focus{background:var(--bg)}
.combo-list .muted{padding:10px 12px;color:var(--muted);font-size:13px}
.recv-summary{display:flex;align-items:center;gap:8px;flex-wrap:wrap;background:var(--bg);border:1px solid var(--line);border-radius:10px;padding:8px 10px}
.recv-summary-text{flex:1;min-width:0;font-size:13px;font-weight:600}
.recv-summary .meta{margin:0;font-weight:400}
@media (max-width:720px){.grid{grid-template-columns:1fr}}
</style>
</head>
<body>
<header>
  <h1>คีย์สินค้าเข้า HQ</h1>
  <p>ผู้ใช้: __USER__ · เลือกเจ้าหนี้ → เลือก PO → คีย์สินค้า · ยืนยันก่อนตัดสต็อก</p>
  <div class="tabs">
    <button type="button" class="on" data-tab="receive">คีย์สินค้า</button>
    <button type="button" data-tab="queue">รอจัดการ</button>
    <button type="button" data-tab="stickers">บาร์โค้ด</button>
    <button type="button" data-tab="history">ประวัติ</button>
  </div>
  <div id="statusBar" class="panel" style="margin:10px 0 0;padding:10px 12px">กำลังสรุปงาน: รอพิมพ์ / รอเก็บ / เก็บบางส่วน / เสร็จแล้ว…</div>
</header>
<main>
  <div id="banner" class="note" hidden></div>

  <section id="tab-receive">
    <div class="panel recv-step" id="stepVendor">
      <div class="recv-step-head">
        <span class="recv-step-num">1</span>
        <strong>เลือกเจ้าหนี้</strong>
        <button type="button" class="ghost" id="btnCancelEditVendor" hidden>ยกเลิก</button>
      </div>
      <div id="vendorPickBody">
        <div class="combo">
          <input id="vendorQ" placeholder="ค้นหา รหัส / ชื่อเจ้าหนี้" style="width:100%" autocomplete="off"/>
          <div id="vendorResults" class="combo-list hidden"></div>
        </div>
        <p class="meta" style="margin-top:6px">พิมพ์ชื่อหรือรหัสแล้วเลือกจากรายการ — ไม่ต้องกดค้นหา</p>
      </div>
      <div id="vendorPicked" class="recv-summary" hidden>
        <div class="recv-summary-text" id="vendorSummary"></div>
        <button type="button" class="ghost" id="btnEditVendor">เปลี่ยน</button>
      </div>
      <span id="vendorTitle" hidden></span>
    </div>

    <div class="panel recv-step" id="openPanel" hidden>
      <div class="recv-step-head">
        <span class="recv-step-num">2</span>
        <strong>เลือก PO</strong>
        <button type="button" class="ghost" id="btnResumeKeying" hidden>กลับไปคีย์สินค้า</button>
        <button type="button" class="ghost" id="btnReloadPos" hidden>รีเฟรช PO</button>
      </div>
      <div id="poPickBody">
        <p class="meta" id="vendorPoHint" hidden></p>
        <p class="meta">เลือก PO ที่ตรงกับบิล (เลือกได้หลายใบ · กลุ่มเจ้าหนี้ที่ใช้ PO ร่วมกันแสดงอัตโนมัติ) — แล้วดึงรายการค้างรับ หรือเพิ่มสินค้านอก PO</p>
        <div id="openPos" class="list"></div>
        <div class="bar" style="margin-top:10px">
          <button type="button" id="btnUsePos" disabled>ดึงรายการจาก PO ที่เลือก</button>
          <button type="button" class="ghost" id="btnNewProduct">+ เพิ่มสินค้า</button>
        </div>
        <details style="margin-top:12px">
          <summary class="meta" style="cursor:pointer">ตัวเลือก: อ่านหัวบิลจากรูป (ไม่ match สินค้า)</summary>
          <div class="bar" style="margin-top:8px">
            <input type="file" id="invoiceFile" accept="image/jpeg,image/png,image/webp"/>
            <button type="button" class="ghost" id="btnExtract">AI อ่านหัวบิล</button>
          </div>
          <div id="aiMeta" class="meta"></div>
        </details>
      </div>
      <div id="poPicked" class="recv-summary" hidden>
        <div class="recv-summary-text" id="poSummary"></div>
        <button type="button" class="ghost" id="btnEditPo">แก้ไข</button>
      </div>
    </div>

    <dialog id="addProductDlg">
      <h3>+ เพิ่มสินค้า</h3>
      <p class="meta" id="apVendor" style="margin:0 0 8px"></p>
      <div class="bar">
        <input id="apQ" placeholder="ค้นหารหัส / ชื่อ / เบอร์ / ยี่ห้อ / รุ่น (ระบบเดียวกับ PARTS9)" style="flex:1" autocomplete="off"/>
        <button type="button" id="apGo">ค้นหา</button>
      </div>
      <div id="apList" class="list"></div>
      <div id="apMsg" class="edit-msg"></div>
      <div class="bar" style="margin-top:12px">
        <button type="button" class="ghost" id="apCreate">สร้างสินค้าใหม่ (ยังไม่มีรหัส)</button>
        <button type="button" class="ghost" id="apClose">เสร็จสิ้น</button>
      </div>
    </dialog>

    <dialog id="newProductDlg">
      <h3>สร้างสินค้าใหม่ (PARTS9)</h3>
      <div id="npHost"></div>
      <div class="bar" style="margin-top:12px">
        <button type="button" id="npSave">สร้างและเพิ่มเข้าบิล</button>
        <button type="button" class="ghost" id="npCancel">ยกเลิก</button>
      </div>
      <div class="edit-msg" id="npMsg"></div>
    </dialog>

    <dialog id="editProductDlg">
      <h3>จัดการสินค้า</h3>
      <p class="meta" id="epHint" style="margin:0 0 8px">แก้ไขข้อมูลสินค้าชุดเดียวกับค้นหา PARTS9 — ไม่กระทบจำนวนรับเข้า / ราคาในบิล / ส่วนลด / ยอดบิลที่กำลังคีย์</p>
      <div id="epHost"></div>
      <div class="bar" style="margin-top:12px">
        <button type="button" id="btnSaveProduct">บันทึกข้อมูล</button>
        <button type="button" class="ghost" id="btnCancelEditProduct">ปิด</button>
      </div>
      <div class="edit-msg" id="epMsg"></div>
    </dialog>

    <div id="photoOverlay" hidden><img id="photoImg" alt="รูปสินค้า"/></div>

    <div class="panel" id="draftPanel" hidden>
      <div class="recv-step-head">
        <span class="recv-step-num">3</span>
        <strong>คีย์สินค้า</strong>
        <button type="button" class="ghost" id="btnBackToPo">กลับไปเลือก PO</button>
      </div>
      <div class="bar" style="justify-content:space-between;margin-bottom:8px">
        <strong>ยอดสุทธิ</strong>
        <span id="topNet" style="font-size:20px;font-weight:700">0.00</span>
        <span id="topNetChip" class="chip hold">รอกรอกยอดตามบิล</span>
      </div>
      <div class="note" id="amendBar" hidden style="margin-bottom:10px">
        <strong>แก้ไขบิลที่ยืนยันแล้ว <span id="amendBill"></span></strong>
        <div class="meta" style="margin-top:4px">แก้ได้: เจ้าหนี้ · หัวบิล · เพิ่ม/ลบ/เปลี่ยนรายการ · จำนวน · ราคา · ส่วนลด · VAT — ระบบแก้บิลเดิมในระบบเก่า (เลขที่เดิม) ปรับสต็อก ยอดค้างรับ PO และยอดเจ้าหนี้เฉพาะส่วนต่าง ไม่เพิ่มซ้ำ ·
          เปลี่ยนเจ้าหนี้ย้ายยอด AP/ภาษีซื้อไปรหัสใหม่โดยสต็อกและทุนไม่เปลี่ยน · รายการที่จัดเก็บเข้าที่แล้วลดจำนวนต่ำกว่าที่เก็บไม่ได้ · บิลที่ชำระเจ้าหนี้แล้ว admin/exec แก้รายการได้ (เช่น แยกของแถม) ถ้ายอดเงิน VAT เจ้าหนี้ เลขที่บิล วันที่ และจำนวนรวมต่อสินค้าเท่าเดิม · ถ้าคีย์วิธีชำระผิดและยังไม่มีใบสำคัญจ่าย admin/exec เปลี่ยนชำระสด/ลงบัญชีได้เมื่อยอดเงินเท่าเดิม ระบบจะล้างสถานะชำระที่คีย์ไว้ · บิลที่ผูกใบวางบิลแต่ยังไม่ชำระ / ปิดงวด / มีใบลดหนี้ แก้ไม่ได้</div>
        <label class="field" style="margin-top:8px"><span>เหตุผลการแก้ไข *</span><input id="amendReason" maxlength="200" placeholder="เช่น คีย์ราคาผิด / ส่วนลดไม่ครบ / เปลี่ยนเจ้าหนี้ผิด"/></label>
      </div>
      <div class="doc-grid">
        <div class="doc-row doc-row-1">
          <label class="field"><span>ประเภทเอกสาร</span>
            <select id="docType">
              <option value="tax_invoice">บิล VAT</option>
              <option value="delivery_note">บิลรอใบกำกับภาษี</option>
              <option value="non_vat">บิลไม่มี VAT</option>
            </select>
            <span class="meta" id="docTypeHint"></span>
          </label>
          <label class="field"><span>เลขบิลเจ้าหนี้</span><input id="vendorBillno" maxlength="40" autocomplete="off"/><span class="meta" id="vendorBillnoHint" hidden></span><span class="field-warn" id="vendorBillnoErr" hidden></span></label>
          <label class="field"><span>วันที่บิล (DD/MM/YYYY)</span><input id="vendorBillDate" data-dmy placeholder="DD/MM/YYYY" inputmode="numeric" maxlength="10" autocomplete="off"/><span class="field-warn" id="vendorBillDateErr" hidden></span></label>
          <label class="field"><span>วันที่รับ (DD/MM/YYYY)</span><input id="receiveDate" data-dmy placeholder="DD/MM/YYYY" inputmode="numeric" maxlength="10" autocomplete="off"/></label>
        </div>
        <div class="doc-row doc-row-2">
          <label class="field"><span>ราคาตามบิล</span>
            <select id="priceBasis">
              <option value="inclusive">รวม VAT</option>
              <option value="exclusive">ไม่รวม VAT</option>
            </select>
          </label>
          <label class="field"><span>ชำระ</span>
            <select id="payMethod">
              <option value="credit">ลงบัญชี</option>
              <option value="cash">ชำระสด</option>
            </select>
          </label>
          <div class="field field-receiver"><span>ผู้รับสินค้า</span><strong id="receiverName" style="padding:9px 0">__USER__</strong></div>
        </div>
      </div>
      <div class="note" id="varianceHint" hidden style="margin-top:10px">
        จำนวนตามบิล ≠ รับจริง — เลือกว่าจะทำใบลดหนี้ / รอของตามมา / เปลี่ยนสินค้า
      </div>
      <div class="bar" style="margin-top:10px;margin-bottom:0">
        <button type="button" class="ghost" id="btnDraftNewProduct">+ เพิ่มสินค้า</button>
        <span class="meta" style="flex:1">คีย์ราคา/หน่วย หรือยอดรวมต่อรายการก็ได้ — ระบบคำนวณทุน/หน่วยหลังหักส่วนลดและถอด VAT ให้</span>
      </div>
      <p class="meta" id="selSummary" style="margin:8px 0 0"></p>
      <div class="line-filter" id="lineFilter" role="group" aria-label="กรองสถานะตรวจสอบ">
        <button type="button" class="on" data-lf="all">ทั้งหมด <span data-n="all">0</span></button>
        <button type="button" data-lf="verified">ตรวจแล้ว <span data-n="verified">0</span></button>
        <button type="button" data-lf="pending">ยังไม่ตรวจ <span data-n="pending">0</span></button>
        <button type="button" data-lf="skip">ไม่รับรอบนี้ <span data-n="skip">0</span></button>
      </div>
      <div class="draft-lines-wrap">
        <table>
          <thead>
            <tr>
              <th><input type="checkbox" id="selAll" checked title="เลือกทั้งหมด / ยกเลิกทั้งหมด" aria-label="เลือกทั้งหมด"/></th>
              <th class="num">#</th>
              <th title="ยืนยันตรวจรายการ">ตรวจ</th>
              <th>รหัส</th><th>ชื่อ</th>
              <th class="num">ตามบิล</th><th class="num">รับจริง</th><th>หน่วย</th>
              <th class="num">ราคา/หน่วย<br/><span class="meta" id="basisHint">ตามบิล</span></th>
              <th class="num">ส่วนลด</th><th class="num">รวม</th><th class="num">ทุน/หน่วย</th>
              <th>ส่วนต่าง</th><th>สถานะ</th><th></th>
            </tr>
          </thead>
          <tbody id="draftLines"></tbody>
        </table>
      </div>
      <div class="totals">
        <div><span>ส่วนลดท้ายบิล</span>
          <span style="display:flex;gap:6px;align-items:center">
            <input id="billDiscount" type="text" inputmode="decimal" value="0" style="width:6.5rem;text-align:right"/>
            <select id="billDiscType"><option value="baht">บาท</option><option value="pct">%</option></select>
            <button type="button" id="btnAddDisc" class="ghost" style="padding:4px 8px" title="ส่วนลดต่อเนื่อง คิดจากยอดหลังหักส่วนลดก่อนหน้า">+ เพิ่มส่วนลด</button>
          </span>
        </div>
        <div id="extraDiscounts" style="display:flex;flex-direction:column;gap:6px;align-items:flex-end"></div>
        <div><span>ยอดสินค้า</span><span id="sumSub">0.00</span></div>
        <div><span id="discLabel">ส่วนลด</span><span id="sumDisc">0.00</span></div>
        <div><span>มูลค่าก่อน VAT</span><span id="sumBase">0.00</span></div>
        <div><span id="vatLabel">ภาษีมูลค่าเพิ่ม 7%</span><span id="sumVat">0.00</span></div>
        <div id="adjRow" hidden><span>เศษสตางค์ (ปรับตามบิล)</span><span id="sumAdj">0.00</span></div>
        <div class="net"><span>ยอดสุทธิ (ระบบคำนวณ)</span><span id="sumNet">0.00</span></div>
        <div style="align-items:center"><span>ยอดสุทธิตามบิลบริษัท</span>
          <input id="billNet" type="text" inputmode="decimal" placeholder="0.00" style="width:8rem;text-align:right"/>
        </div>
      </div>
      <div id="netCheck" class="note" style="margin-top:8px"></div>
      <div class="bar" style="margin-top:12px">
        <button type="button" class="danger" id="btnCancelBill" style="margin-right:auto">ยกเลิกบิล</button>
        <button type="button" class="ghost" id="btnSaveDraft">บันทึกร่าง</button>
        <button type="button" id="btnConfirm">ยืนยันรับเข้า</button>
        <button type="button" class="ghost" id="btnCancelAmend" hidden>ยกเลิกการแก้ไข</button>
        <button type="button" id="btnAmend" hidden>บันทึกการแก้ไขบิล</button>
        <button type="button" class="ghost" id="btnAcceptRounding" hidden>ปรับเศษสตางค์ตามบิล</button>
        <button type="button" id="btnToStickers" hidden>ไปพิมพ์บาร์โค้ด</button>
      </div>
      <div id="draftErr" class="err" hidden></div>
      <div id="draftResult" class="meta" style="margin-top:8px"></div>
    </div>
  </section>

  <section id="tab-queue" hidden>
    <div class="panel">
      <div class="bar">
        <strong style="flex:1">รอจัดการ</strong>
        <button type="button" class="ghost" id="btnQueue">รีเฟรช</button>
      </div>
      <div class="queue-kinds" id="queueKinds">
        <button type="button" class="on" data-qkind="">ทั้งหมด <span class="qn" data-n="all">0</span></button>
        <button type="button" data-qkind="credit_note">ใบลดหนี้ <span class="qn" data-n="credit_note">0</span></button>
        <button type="button" data-qkind="claim_open">เคลมสินค้า <span class="qn" data-n="claim_open">0</span></button>
        <button type="button" data-qkind="claim_dn">รอเลข DN <span class="qn" data-n="claim_dn">0</span></button>
        <button type="button" data-qkind="pending_tax_inv">ใบกำกับภาษี <span class="qn" data-n="pending_tax_inv">0</span></button>
        <button type="button" data-qkind="anomaly">รายการผิดปกติ <span class="qn" data-n="anomaly">0</span></button>
      </div>
      <div class="bar">
        <select id="queueStatus" title="สถานะงาน" style="min-width:9rem">
          <option value="open" selected>งานค้าง</option>
          <option value="done">เรียบร้อยแล้ว</option>
          <option value="all">ทั้งหมด</option>
        </select>
        <input id="queueQ" placeholder="ค้นหา ชื่อบริษัท / รหัสบริษัท / เลขที่บิล / รหัสสินค้า" style="flex:1;min-width:12rem"/>
      </div>
      <div class="hist-wrap">
        <table id="queueTable">
          <thead><tr>
            <th>วันที่</th>
            <th>เลขที่บิล</th>
            <th>รหัสบริษัท</th>
            <th>รายละเอียด</th>
            <th>สถานะ</th>
            <th class="num">วันค้าง</th>
            <th></th>
          </tr></thead>
          <tbody id="queueList"></tbody>
        </table>
      </div>
      <div id="queueEmpty" class="meta" hidden>ไม่มีงานตามตัวกรองนี้</div>
      <div class="hist-pager" id="queuePager" hidden>
        <span id="queuePageInfo" class="meta" style="margin:0"></span>
        <div class="pager" id="queuePagerBtns"></div>
      </div>
    </div>
  </section>
  <dialog id="cnDocDlg" class="cn-doc-dlg">
    <div class="cn-doc-bar">
      <strong id="cnDocTitle">เอกสารใบลดหนี้</strong>
      <button type="button" id="cnDocPrint">พิมพ์</button>
      <button type="button" class="ghost" id="cnDocClose">ปิด</button>
    </div>
    <iframe id="cnDocFrame" title="เอกสารใบลดหนี้"></iframe>
  </dialog>

  <section id="tab-stickers" hidden>
    <div class="panel">
      <div class="subtabs" id="stickerSubtabs">
        <button type="button" class="on" data-sub="pending" id="subPending">รอพิมพ์</button>
        <button type="button" data-sub="jobs" id="subJobs">ประวัติการพิมพ์</button>
      </div>
      <div class="bar" style="margin:6px 0">
        <input id="stickerQ" placeholder="ค้นหา เลขที่บิลเจ้าหนี้ / เลข BN / รหัสบริษัท" style="flex:1;min-width:14rem"/>
      </div>
      <div class="meta" id="pendingSelCount" style="margin:4px 0"></div>
      <div id="stickerPending" class="hist-wrap"></div>
      <div id="stickerJobs" class="hist-wrap" hidden></div>
    </div>
    <div class="panel">
      <p class="meta" style="margin:0 0 8px">พิมพ์จากรายการที่รับแล้ว / ตรวจแล้วเท่านั้น · พิมพ์ผ่านเครื่องพิมพ์ LAN ได้โดยตรง (TSC TE310 / 244 Pro) หรือดาวน์โหลด .prn เป็นทางเลือกสำรอง</p>
      <div class="bar" id="stickerSelBar" hidden>
        <label class="meta"><input type="checkbox" id="stickerSelAll"/> เลือกทั้งหมด</label>
        <span class="meta" id="stickerSelCount"></span>
      </div>
      <div id="stickerLines" class="hist-wrap"></div>
    </div>
    <div class="panel printer-panel">
      <div class="bar" style="margin-bottom:6px">
        <select id="printerModel"><option value="te310">TSC TE310</option><option value="ttp244pro">TSC 244 Pro</option></select>
        <input id="printerHost" placeholder="IP เครื่องพิมพ์ (ใช้ค่าเดียวกับเช็คสต็อก)" style="flex:1;min-width:10rem"/>
        <button type="button" class="ghost" id="btnPreview">พรีวิว</button>
        <button type="button" id="btnPrintLan">พิมพ์ LAN</button>
        <button type="button" class="ghost" id="btnPrintDl">ดาวน์โหลด .prn (สำรอง)</button>
      </div>
      <p class="meta" id="prnHelper" style="margin:0">ใช้ไฟล์ .prn สำรอง: ติดตั้งตัวช่วย แล้วดับเบิลคลิกไฟล์ .prn <span id="prnHelperVer"></span>
        <a id="prnHelperDownload" href="/tools/prn-printer/install.cmd">ดาวน์โหลดตัวติดตั้ง</a></p>
      <img id="stickerPreview" class="preview" hidden alt="preview"/>
    </div>
  </section>

  <section id="tab-history" hidden>
    <div class="panel">
      <div class="subtabs" id="historySubtabs">
        <button type="button" class="on" data-sub="recv" id="subHistRecv">ประวัติรับสินค้า</button>
        <button type="button" data-sub="legacy" id="subHistLegacy" hidden>ดึงบิลจาก PARTS9</button>
      </div>
      <div id="histSubRecv">
        <div class="bar">
          <input id="historyQ" placeholder="ค้นหา เลขที่บิลเจ้าหนี้ / เลข BN / รหัสบริษัท / สถานะ" style="flex:1;min-width:14rem"/>
          <button type="button" class="ghost" id="btnHistory">รีเฟรช</button>
        </div>
        <div class="hist-wrap">
          <table id="historyTable">
            <thead><tr>
              <th class="sortable" data-sort="date">วันที่<span class="sort-arrow"></span></th>
              <th class="sortable" data-sort="vendor_billno">เลขที่บิลเจ้าหนี้<span class="sort-arrow"></span></th>
              <th class="sortable" data-sort="vendor">รหัสบริษัท<span class="sort-arrow"></span></th>
              <th class="sortable" data-sort="bill">เลข BN<span class="sort-arrow"></span></th>
              <th class="sortable num" data-sort="net">ยอดสุทธิ<span class="sort-arrow"></span><span class="hist-pay-inline">วิธีชำระ</span></th>
              <th class="hist-pay">วิธีชำระ</th>
              <th class="sortable" data-sort="status">สถานะ<span class="sort-arrow"></span></th><th></th>
            </tr></thead>
            <tbody id="historyList"></tbody>
          </table>
        </div>
        <div id="historyEmpty" class="meta" hidden>ยังไม่มีประวัติ</div>
        <div class="hist-pager" id="historyPager" hidden>
          <span id="historyPageInfo" class="meta" style="margin:0"></span>
          <div class="pager" id="historyPagerBtns"></div>
        </div>
      </div>
      <div id="histSubLegacy" hidden>
        <div id="legacyAdoptPanel">
          <div class="bar">
            <select id="legacyKind" style="min-width:8rem">
              <option value="purchase">บิลซื้อ</option>
              <option value="claim">บิลเคลม</option>
              <option value="return">บิลคืนสินค้า</option>
              <option value="all">ทั้งหมด</option>
            </select>
            <input id="legacyQ" placeholder="ค้นหา เลขบิล / KWCN·KCWN / KCCN / เจ้าหนี้ / บิลซื้ออ้างอิง" style="flex:1;min-width:10rem"/>
            <button type="button" class="ghost" id="btnLegacySearch">ค้นหา</button>
          </div>
          <div class="meta" style="margin-bottom:8px">เฉพาะ admin/exec — นำเข้าเฉพาะบิลที่เลือก (ไม่ดึงย้อนหลังทั้งก้อน) · บิลซื้อ = ประวัติรับเข้า · เคลม/คืน = ติดตามต่อในระบบใหม่โดยไม่ตัดสต็อกหรือสร้างเจ้าหนี้/ภาษีซ้ำ</div>
          <div class="hist-wrap"><table>
            <thead><tr>
              <th>วันที่</th><th>ประเภท</th><th>เลขบิล PARTS9</th><th>เจ้าหนี้</th><th>เลขที่บิลเจ้าหนี้ / อ้างอิง</th>
              <th class="num">ยอดสุทธิ</th><th></th>
            </tr></thead>
            <tbody id="legacyList"></tbody>
          </table></div>
          <div id="legacyEmpty" class="meta" hidden>ไม่พบบิลที่ยังไม่ได้นำเข้า</div>
          <div class="hist-pager" id="legacyPager" hidden>
            <span id="legacyPageInfo" class="meta" style="margin:0"></span>
            <div class="pager" id="legacyPagerBtns"></div>
          </div>
        </div>
      </div>
    </div>
  </section>
  <dialog id="historyDlg" class="hist-dlg">
    <h3 id="hdTitle">รายละเอียดบิลรับสินค้า</h3>
    <div class="note ok" id="hdNote">ดูอย่างเดียว — ไม่เปลี่ยนแปลงสต็อก PO ทุน หรือเจ้าหนี้</div>
    <div id="hdHead" class="grid" style="font-size:13px;margin-bottom:10px"></div>
    <div class="hist-wrap"><table>
      <thead><tr>
        <th>#</th><th>สินค้า</th><th class="num">จำนวนบิล</th><th class="num">แถม</th><th class="num">รับเข้า</th>
        <th>หน่วย</th><th class="num">ราคา</th><th class="num">ส่วนลด</th><th class="num">ทุน/หน่วย</th>
        <th class="num">ยอดรวม</th><th class="num">VAT</th><th>PO</th><th>สถานะจัดเก็บ</th>
      </tr></thead>
      <tbody id="hdLines"></tbody>
    </table></div>
    <div id="hdTotals" class="totals"></div>
    <div id="hdReturns" style="margin-top:12px;font-size:13px"></div>
    <div id="hdAmendLog" style="margin-top:12px;font-size:13px"></div>
    <div class="bar" style="margin-top:12px;justify-content:flex-end">
      <button type="button" id="hdResume" hidden>ทำรายการต่อ</button>
      <button type="button" id="hdBillno" hidden>แก้ไขข้อมูลเอกสาร</button>
      <button type="button" id="hdUnlock" hidden>ปลดล็อกแก้ไข</button>
      <button type="button" id="hdLock" hidden>ล็อกกลับ (ไม่แก้)</button>
      <button type="button" id="hdReturn" hidden>คืน / เคลม</button>
      <button type="button" id="hdAmend" hidden>แก้ไขบิล</button>
      <button type="button" id="hdRecover" hidden>กู้บิลค้างยืนยัน</button>
      <button type="button" class="ghost" id="hdClose">ปิด</button>
    </div>
  </dialog>
  <dialog id="returnDlg" class="hist-dlg">
    <h3 id="retTitle">คืน / เคลม</h3>
    <div class="note" id="retNote">ตัดสต็อกอ้างอิง BN เดิม — ไม่แก้ไขบิลรับเข้า</div>
    <div class="bar" style="margin:8px 0;gap:16px">
      <label class="meta" style="display:flex;gap:6px;align-items:center">
        <input type="radio" name="retMode" id="retModeReturn" value="return" checked/> คืน (ใบลดหนี้ KCCN)
      </label>
      <label class="meta" style="display:flex;gap:6px;align-items:center">
        <input type="radio" name="retMode" id="retModeClaim" value="claim"/> เคลม (รอของแทน KCWN)
      </label>
    </div>
    <div class="hist-wrap"><table>
      <thead><tr>
        <th></th><th>สินค้า</th><th class="num">รับเข้า</th><th class="num">คืนแล้ว</th>
        <th class="num">เคลมค้าง</th><th class="num">ทำได้</th><th class="num">จำนวน</th><th class="num" id="retPriceHead">ราคาจากบิลซื้อ</th>
      </tr></thead>
      <tbody id="retLines"></tbody>
    </table></div>
    <div id="retTotals" class="totals" style="margin-top:8px"></div>
    <label class="field" style="margin-top:10px"><span id="retReasonLbl">เหตุผลการคืน *</span>
      <textarea id="retReason" maxlength="200" rows="2" placeholder="เช่น บริษัทส่งสินค้ามาซ้ำ / สินค้าชำรุด"></textarea>
    </label>
    <label class="meta" id="retReopenWrap" style="display:flex;gap:8px;align-items:center;margin-top:10px">
      <input type="checkbox" id="retReopenPo"/> เปิดยอดค้างรับ PO (ค่าเริ่มต้นไม่เปิด)
    </label>
    <div id="retErr" class="err" hidden></div>
    <div class="bar" style="margin-top:12px;justify-content:flex-end">
      <button type="button" class="ghost" id="retCancel">ยกเลิก</button>
      <button type="button" id="retSubmit">ยืนยัน</button>
    </div>
  </dialog>
  <dialog id="claimRecvDlg" class="hist-dlg">
    <h3 id="claimRecvTitle">รับของเคลม</h3>
    <div id="claimRecvForm">
      <div class="note" id="claimRecvNote">สต็อกเข้า KCDN/7KCDN · ทุนจากบิลซื้อเดิม · ไม่กระทบเจ้าหนี้</div>
      <div id="claimRecvHead" class="meta" style="margin:8px 0"></div>
      <div class="hist-wrap"><table>
        <thead><tr>
          <th></th><th>สินค้า</th><th class="num">เคลม</th><th class="num">รับแล้ว</th>
          <th class="num">ค้าง</th><th class="num">จำนวนรับ</th><th class="num">ทุน/หน่วย</th>
        </tr></thead>
        <tbody id="claimRecvLines"></tbody>
      </table></div>
      <div id="claimRecvErr" class="err" hidden></div>
      <div class="bar" style="margin-top:12px;justify-content:flex-end">
        <button type="button" class="ghost" id="claimRecvCancel">ยกเลิก</button>
        <button type="button" id="claimRecvSubmit">ยืนยันรับของเคลม</button>
      </div>
    </div>
    <div id="claimRecvSuccess" hidden>
      <div class="note" id="claimRecvSuccessMsg">รับของเคลมสำเร็จ</div>
      <p class="meta" style="margin:8px 0">พิมพ์บาร์โค้ดและจัดเก็บใช้คิวเดียวกับการรับสินค้าปกติ · พิมพ์/พิมพ์ซ้ำไม่เพิ่มสต็อกและไม่ตัดยอดค้างเคลมซ้ำ</p>
      <div class="bar" style="margin-top:12px;justify-content:flex-end">
        <button type="button" class="ghost" id="claimRecvDone">ปิด</button>
        <button type="button" id="claimRecvPrintBc" hidden>พิมพ์บาร์โค้ด</button>
      </div>
    </div>
  </dialog>
  <dialog id="claimCreditDlg" class="hist-dlg">
    <h3 id="claimCreditTitle">เปลี่ยนเคลมเป็นคืนสินค้า</h3>
    <div class="note">บริษัทออกใบลดหนี้แทนการส่งของทดแทน · สต็อกตัดไปแล้วตอนเคลม · ใบนี้ไม่ตัดสต็อกซ้ำ</div>
    <div id="claimCreditHead" class="meta" style="margin:8px 0"></div>
    <div class="hist-wrap"><table>
      <thead><tr>
        <th></th><th>สินค้า</th><th class="num">เคลม</th><th class="num">รับแล้ว</th>
        <th class="num">ค้าง</th><th class="num">จำนวนคืน</th><th class="num">ทุน/หน่วย</th>
      </tr></thead>
      <tbody id="claimCreditLines"></tbody>
    </table></div>
    <label class="field" style="margin-top:10px"><span>เหตุผล *</span>
      <textarea id="claimCreditReason" maxlength="200" rows="2" placeholder="เช่น บริษัทออกใบลดหนี้แทนการส่งของทดแทน"></textarea>
    </label>
    <div id="claimCreditErr" class="err" hidden></div>
    <div class="bar" style="margin-top:12px;justify-content:flex-end">
      <button type="button" class="ghost" id="claimCreditCancel">ยกเลิก</button>
      <button type="button" id="claimCreditSubmit">ยืนยันออกใบลดหนี้</button>
    </div>
  </dialog>
  <dialog id="returnClaimDlg" class="hist-dlg">
    <h3 id="returnClaimTitle">เปลี่ยนคืนสินค้าเป็นเคลม</h3>
    <div class="note">ยกเลิกใบคืนที่กดผิด แล้วเปิดบิลเคลมจำนวนเดิม · สต็อกยังตัดอยู่ · ยอดลดหนี้เจ้าหนี้ถูกยกเลิก</div>
    <div id="returnClaimHead" class="meta" style="margin:8px 0"></div>
    <div class="hist-wrap"><table>
      <thead><tr>
        <th>สินค้า</th><th class="num">จำนวน</th>
      </tr></thead>
      <tbody id="returnClaimLines"></tbody>
    </table></div>
    <label class="field" style="margin-top:10px"><span>เหตุผลการเคลม *</span>
      <textarea id="returnClaimReason" maxlength="200" rows="2" placeholder="เช่น เคลม เนื่องจากรั่ว"></textarea>
    </label>
    <div id="returnClaimErr" class="err" hidden></div>
    <div class="bar" style="margin-top:12px;justify-content:flex-end">
      <button type="button" class="ghost" id="returnClaimCancel">ยกเลิก</button>
      <button type="button" id="returnClaimSubmit">ยืนยันเปลี่ยนเป็นเคลม</button>
    </div>
  </dialog>
  <dialog id="cnCancelDlg" class="hist-dlg">
    <h3 id="cnCancelTitle">ยกเลิกใบลดหนี้</h3>
    <div class="note">ยกเลิกได้เฉพาะ admin/exec · ยังไม่มีเลขใบลดหนี้จากบริษัท · ยังไม่วางบิล/ชำระ/ปิดงวด · คืนสต็อก เจ้าหนี้ และ PO · เก็บเอกสารและเหตุผลไว้ ไม่ลบทิ้ง · หลังยกเลิกแก้บิลซื้อเดิมได้</div>
    <div id="cnCancelHead" class="meta" style="margin:8px 0"></div>
    <label class="field" style="margin-top:10px"><span>เหตุผลการยกเลิก *</span>
      <textarea id="cnCancelReason" maxlength="200" rows="2" placeholder="เช่น บริษัทส่งของถูกมาแล้ว ต้องแก้บิลซื้อเดิม"></textarea>
    </label>
    <div id="cnCancelErr" class="err" hidden></div>
    <div class="bar" style="margin-top:12px;justify-content:flex-end">
      <button type="button" class="ghost" id="cnCancelBack">ปิด</button>
      <button type="button" class="danger" id="cnCancelSubmit">ยืนยันยกเลิกใบลดหนี้</button>
    </div>
  </dialog>
</main>
<script>
const USER = __USER_JSON__;
const WRITE_ENABLED = __WRITE__;
const CAN_UNLOCK = __CAN_UNLOCK__;
const state = {
  vendor: null,
  openPos: [],
  openLines: [],
  selectedPos: new Set(),
  draftLines: [],
  receiptId: null,
  amendId: null,
  amendOriginalVendor: null,
  amendSaving: false,
  extractionId: null,
  pimasBillno: null,
  stickerSource: [],
  stickerReceiptId: null,
  stickerBillno: null,
  stickerPending: [],
  stickerJobsAll: [],
  stickerPendingSel: [],
  editIdx: null,
  editProduct: null,
  addHits: [],
  acceptRounding: false,
  confirmed: false,
  lineFilter: 'all',
  /* 1=เลือกเจ้าหนี้ 2=เลือก PO 3=คีย์สินค้า — ย้อนกลับไม่ล้าง draftLines */
  recvStep: 1,
  poPulled: false,
};

function esc(s){
  return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
}
/* Kacc9-facing vendor bill max 13 chars — keep the trailing digits (significant).
   Spaces and bill marks (- / # . &) are allowed (e.g. "BV 6911000018", "-202612/01807").
   Match Python clean_vendor_billno: collapse runs, keep marks staff typed, right-fit to 13.
   Do not strip leading/trailing hyphens — OCR junk cleaning is server-side only. */
const VENDOR_BILLNO_MAX = 13;
function scrubVendorBillnoRaw(raw, opts){
  /* opts.live: keep one trailing space so typing "BV 6911…" works keystroke-by-keystroke. */
  let s = String(raw ?? '').replace(/[\x00-\x1f\x7f]+/g, ' ').replace(/\s+/g, ' ');
  if(opts && opts.live) s = s.replace(/^\s+/, '');
  else s = s.trim();
  return s;
}
function normalizeVendorBillno(raw, opts){
  const s = scrubVendorBillnoRaw(raw, opts);
  if(s.length <= VENDOR_BILLNO_MAX) return s;
  return s.slice(-VENDOR_BILLNO_MAX);
}
function setVendorBillno(raw, opts){
  const inp = el('vendorBillno');
  const hint = el('vendorBillnoHint');
  if(!inp) return '';
  const cleaned = scrubVendorBillnoRaw(raw, opts);
  const cut = normalizeVendorBillno(cleaned, opts);
  const wasCut = cleaned.length > VENDOR_BILLNO_MAX;
  if(inp.value !== cut) inp.value = cut;
  if(hint){
    if(wasCut){
      hint.hidden = false;
      hint.textContent = 'ตัดเหลือ 13 ตัวท้าย: ' + cut + ' (เดิม ' + cleaned.length + ' ตัว) — ตรวจก่อนบันทึก';
    }else if(!(opts && opts.keepHint)){
      hint.hidden = true;
      hint.textContent = '';
    }
  }
  return cut;
}
function onVendorBillnoInput(){
  const inp = el('vendorBillno');
  if(!inp) return;
  const start = inp.selectionStart;
  const before = inp.value;
  setVendorBillno(before, {live: true, keepHint: true});
  /* Keep caret near end after right-truncation from paste/type overflow. */
  if(before.length > VENDOR_BILLNO_MAX && typeof start === 'number'){
    const delta = before.length - inp.value.length;
    const pos = Math.max(0, start - delta);
    try{ inp.setSelectionRange(pos, pos); }catch(_){}
  }
}
function thumbHtml(row){
  if(!row || !row.photo) return '';
  const label = String(row.bcode || '').trim();
  return `<button type="button" class="thumb-btn" data-photo="${esc(row.photo)}" aria-label="ดูรูป${label ? ' ' + esc(label) : ''}"><img class="thumb" alt="" loading="lazy" src="${esc(row.photo)}" onerror="this.closest('button').remove()"/></button>`;
}
function openPhoto(src){
  const url = String(src || '').trim();
  if(!url) return;
  el('photoImg').src = url;
  el('photoOverlay').hidden = false;
}
function closePhoto(){
  el('photoOverlay').hidden = true;
  el('photoImg').removeAttribute('src');
}
function productBits(row){
  const bits = [];
  if(row.model) bits.push('รุ่น ' + row.model);
  if(row.brand) bits.push('ยี่ห้อ ' + row.brand);
  if(row.pcode) bits.push('เบอร์แท้ ' + row.pcode);
  if(row.mcode) bits.push('เบอร์โรงงาน ' + row.mcode);
  return bits.join(' · ');
}

function pad2(n){ return String(n).padStart(2,'0'); }
function todayDmy(){ const d = new Date(); return pad2(d.getDate()) + '/' + pad2(d.getMonth()+1) + '/' + d.getFullYear(); }
function isoToDmy(iso){
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso||''));
  return m ? (m[3] + '/' + m[2] + '/' + m[1]) : '';
}
function dmyToIso(v){
  const raw = String(v||'').trim();
  if(!raw) return null;
  const m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(raw);
  if(!m) return undefined;
  let y = Number(m[3]); const mo = Number(m[2]); const d = Number(m[1]);
  if(y > 2400) y -= 543; /* พ.ศ. → ค.ศ. */
  const dt = new Date(Date.UTC(y, mo-1, d));
  if(dt.getUTCFullYear() !== y || dt.getUTCMonth() !== mo-1 || dt.getUTCDate() !== d) return undefined;
  return y + '-' + pad2(mo) + '-' + pad2(d);
}
function isoKeyedToCe(v){
  const raw = String(v||'').trim();
  if(!raw) return null;
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(raw);
  if(!m) return undefined;
  let y = Number(m[1]); const mo = Number(m[2]); const d = Number(m[3]);
  if(y > 2400) y -= 543; /* พ.ศ. → ค.ศ. */
  const dt = new Date(Date.UTC(y, mo-1, d));
  if(dt.getUTCFullYear() !== y || dt.getUTCMonth() !== mo-1 || dt.getUTCDate() !== d) return undefined;
  return y + '-' + pad2(mo) + '-' + pad2(d);
}
function maskDmy(inp){
  const digits = inp.value.replace(/\D/g,'').slice(0,8);
  let out = digits;
  if(digits.length > 4) out = digits.slice(0,2) + '/' + digits.slice(2,4) + '/' + digits.slice(4);
  else if(digits.length > 2) out = digits.slice(0,2) + '/' + digits.slice(2);
  inp.value = out;
}
function money(n){ return Number(n||0).toLocaleString('th-TH',{minimumFractionDigits:2,maximumFractionDigits:2}); }
function el(id){ return document.getElementById(id); }
function showBanner(text, bad=false){
  const b = el('banner');
  b.hidden = !text;
  b.textContent = text || '';
  b.className = 'note' + (bad ? ' bad' : '');
}
async function api(path, opts={}){
  const res = await fetch('/hq-receive/api' + path, {
    headers: opts.body instanceof FormData ? undefined : {'Content-Type':'application/json', ...(opts.headers||{})},
    credentials:'same-origin',
    ...opts,
  });
  const ct = res.headers.get('content-type') || '';
  if(ct.includes('application/octet-stream')){
    if(!res.ok) throw new Error('print failed');
    return res;
  }
  const data = await res.json().catch(()=>({}));
  if(!res.ok){
    const msg = data.detail || data.message || data.error || res.statusText;
    const err = new Error(typeof msg === 'string' ? msg : JSON.stringify(msg));
    err.code = data.error || '';
    err.data = data;
    throw err;
  }
  return data;
}

function setTab(name){
  document.querySelectorAll('.tabs button').forEach(btn=> btn.classList.toggle('on', btn.dataset.tab === name));
  ['receive','queue','stickers','history'].forEach(t=> el('tab-'+t).hidden = t !== name);
  if(name==='history'){
    setHistorySub('recv');
  }
  if(name==='queue') loadQueue();
  if(name==='stickers'){
    renderStickerLines();
    loadStickerJobs().catch(()=>{});
    loadStickerPending().catch(e=> showBanner(e.message||String(e), true));
  }
}
function setHistorySub(name){
  const sub = (name === 'legacy' && CAN_UNLOCK) ? 'legacy' : 'recv';
  document.querySelectorAll('#historySubtabs button').forEach(b=> b.classList.toggle('on', b.dataset.sub === sub));
  el('histSubRecv').hidden = sub !== 'recv';
  el('histSubLegacy').hidden = sub !== 'legacy';
  if(sub === 'recv'){
    loadHistory().catch(e=> showBanner(e.message, true));
  }else if(CAN_UNLOCK){
    loadLegacyBills().catch(e=> showBanner(e.message, true));
  }
}
document.querySelectorAll('.tabs button').forEach(btn=> btn.addEventListener('click', ()=> setTab(btn.dataset.tab)));

async function loadStatusBar(){
  const bar = el('statusBar');
  bar.textContent = 'กำลังโหลดสรุปงาน…';
  bar.setAttribute('aria-busy', 'true');
  try{
    const r = await fetch('/hq-putaway/api/counts', {credentials:'same-origin'});
    if(!r.ok){ bar.textContent = 'โหลดสรุปงานไม่สำเร็จ'; return; }
    const d = await r.json();
    const c = d.counts || {};
    bar.textContent = `สรุปงาน: รอพิมพ์ ${c.waiting_print||0} · รอเก็บ ${c.waiting_store||0} · เก็บบางส่วน ${c.partial||0} · เสร็จแล้ว ${c.done||0}`;
  }catch(e){
    bar.textContent = 'โหลดสรุปงานไม่สำเร็จ';
  }finally{
    bar.removeAttribute('aria-busy');
  }
}
const QUEUE_PAGE_SIZE = 30;
const queueState = { kind: '', status: 'open', q: '', page: 1, pageSize: QUEUE_PAGE_SIZE, total: 0 };
let queueSearchTimer = null;
function cnPrintUrl(id, autoprint){
  const base = '/hq-receive/print/credit-note/' + encodeURIComponent(id);
  return autoprint === false ? (base + '?autoprint=0') : base;
}
function claimPrintUrl(id, autoprint){
  const base = '/hq-receive/print/claim/' + encodeURIComponent(id);
  return autoprint === false ? (base + '?autoprint=0') : base;
}
let cnDocState = { id: null, kind: 'credit_note' };
function openCnDocModal(creditNoteId){
  cnDocState = { id: creditNoteId, kind: 'credit_note' };
  const frame = el('cnDocFrame');
  el('cnDocTitle').textContent = 'เอกสารใบลดหนี้';
  frame.src = 'about:blank';
  frame.src = cnPrintUrl(creditNoteId, false);
  el('cnDocDlg').showModal();
}
function openClaimDocModal(claimId){
  cnDocState = { id: claimId, kind: 'claim' };
  const frame = el('cnDocFrame');
  el('cnDocTitle').textContent = 'เอกสารใบส่งเคลมสินค้า';
  frame.src = 'about:blank';
  frame.src = claimPrintUrl(claimId, false);
  el('cnDocDlg').showModal();
}
function closeCnDocModal(){
  el('cnDocDlg').close();
  el('cnDocFrame').src = 'about:blank';
  cnDocState = { id: null, kind: 'credit_note' };
}
function wireCnViewPrint(row, creditNoteId){
  const viewBtn = row.querySelector('[data-cn-view]');
  const printBtn = row.querySelector('[data-cn-print]');
  if(viewBtn) viewBtn.onclick = ()=> openCnDocModal(creditNoteId);
  if(printBtn) printBtn.onclick = ()=> window.open(cnPrintUrl(creditNoteId), '_blank', 'noopener');
}
function wireClaimViewPrint(row, claimId){
  const viewBtn = row.querySelector('[data-claim-view]');
  const printBtn = row.querySelector('[data-claim-print]');
  if(viewBtn) viewBtn.onclick = ()=> openClaimDocModal(claimId);
  if(printBtn) printBtn.onclick = ()=> window.open(claimPrintUrl(claimId), '_blank', 'noopener');
}
function queueBits(parts){
  return parts.filter(Boolean).join(' · ');
}
function queueStatusChip(it){
  const done = String(it.status||'') === 'done';
  const cls = done ? 'ok' : 'mismatch';
  return `<span class="chip ${cls}">${esc(it.status_label || (done ? 'เรียบร้อยแล้ว' : 'งานค้าง'))}</span>`;
}
function queueCanManage(it){
  return String(it.status||'') === 'open';
}
function queueActionButtonsHtml(it){
  const kind = it.kind || 'other';
  const open = queueCanManage(it);
  if(kind === 'credit_note'){
    const convert = (it.payload||{}).can_convert_to_claim
      ? `<button type="button" class="ghost" data-cn-claim>เปลี่ยนเป็นเคลม</button>`
      : '';
    const cancel = (CAN_UNLOCK && (it.payload||{}).can_cancel)
      ? `<button type="button" class="danger" data-cn-cancel>ยกเลิกใบลดหนี้</button>`
      : '';
    const fixNo = (it.payload||{}).can_edit_vendor_doc
      ? `<button type="button" class="ghost" data-cn-fixno>แก้เลขที่ใบลดหนี้</button>`
      : '';
    return open
      ? `<button type="button" class="ghost" data-cn-view>ดูรายละเอียด</button><button type="button" data-q-manage>จัดการ</button>${convert}${cancel}`
      : `<button type="button" class="ghost" data-cn-view>ดูรายละเอียด</button>${fixNo}${convert}${cancel}`;
  }
  if(kind === 'claim_open'){
    const openQty = Number((it.payload||{}).open_qty||0);
    const view = `<button type="button" class="ghost" data-claim-view>ดูรายละเอียด</button>`;
    if(open && openQty > 0) return `${view}<button type="button" data-claim-recv>รับของเคลม</button><button type="button" class="ghost" data-claim-credit>เปลี่ยนเป็นคืนสินค้า</button>`;
    return view;
  }
  if(kind === 'claim_dn'){
    const p = it.payload||{};
    const rid = p.receipt_id || '';
    const claimId = p.claim_id || String(it.id||'').split(':')[0] || '';
    const dn = p.dn_billno || '';
    const bc = (rid || (claimId && dn))
      ? `<button type="button" class="ghost" data-claim-bc="${esc(rid)}" data-claim-id="${esc(claimId)}" data-claim-dn="${esc(dn)}">พิมพ์บาร์โค้ด</button>`
      : '';
    return open
      ? `${bc}<button type="button" data-q-manage>กรอกเลข DN</button>`
      : (bc || `<span class="meta">—</span>`);
  }
  if(kind === 'pending_tax_inv'){
    return open ? `<button type="button" data-q-manage>จัดการ</button>` : `<span class="meta">—</span>`;
  }
  if(kind === 'discrepancy'){
    return open
      ? `<button type="button" class="ghost" data-q-manage>ตรวจสอบ</button>`
      : `<span class="meta">—</span>`;
  }
  return open
    ? `<button type="button" class="ghost" data-q-manage>จัดการ</button>`
    : `<span class="meta">—</span>`;
}
function queueExpandPanelHtml(it){
  const kind = it.kind || 'other';
  const p = it.payload || {};
  if(kind === 'credit_note'){
    return `<div class="q-act-panel">
      <div class="bar">
        <input data-cnno placeholder="เลขที่ใบลดหนี้เจ้าหนี้" style="flex:1;min-width:8rem"/>
        <input data-cndate type="date"/>
        <button type="button" data-save>บันทึกเลขที่และวันที่</button>
      </div>
    </div>`;
  }
  if(kind === 'claim_dn'){
    return `<div class="q-act-panel">
      <div class="meta" style="margin-bottom:6px">KCDN ชั่วคราว ${esc(p.dn_billno||'')} — กรอกเลขจริงจากเจ้าหนี้ (ระบบเปลี่ยน BILLNO อย่างเดียว · เก็บเลขภายในใน REMARKS)</div>
      <div class="bar">
        <input data-dnno placeholder="เลขที่ใบรับของเคลมเจ้าหนี้" style="flex:1;min-width:8rem"/>
        <input data-dndate type="date"/>
        <button type="button" data-save>บันทึกเลข DN</button>
      </div>
    </div>`;
  }
  if(kind === 'pending_tax_inv'){
    return `<div class="q-act-panel">
      <div class="meta">ใบกำกับ 1 ใบเลือกได้หลายใบส่งของของ ${esc(p.vendor_acctno||'บริษัทเดียวกัน')} · กรอกยอดเต็มตามใบกำกับครั้งเดียว · ไม่เพิ่มสต็อก/เจ้าหนี้</div>
      <div class="bar">
        <label class="field" style="flex:1;min-width:9rem"><span>เลขที่ใบกำกับภาษี</span><input data-tno/></label>
        <label class="field"><span>วันที่ใบกำกับ</span><input data-tdate type="date"/></label>
        <label class="field"><span>ยอดรวมทั้งใบ (รวม VAT)</span><input data-tnet type="number" step="0.01" min="0" inputmode="decimal" style="width:9rem"/></label>
        <label class="field"><span>ภาษี 7%</span><input data-tvat type="number" step="0.01" min="0" inputmode="decimal" style="width:7.5rem"/></label>
      </div>
      <div class="bar">
        <strong style="flex:1;font-size:13px">เลือกใบส่งของในใบกำกับนี้</strong>
        <button type="button" class="ghost mini-btn" data-tall>เลือกทั้งหมด</button>
        <button type="button" class="ghost mini-btn" data-tnone>ล้างที่เลือก</button>
      </div>
      <div data-tdos class="tax-do-list meta">กำลังโหลดใบส่งของที่รอใบกำกับ…</div>
      <div data-tcheck class="tax-check" aria-live="polite"></div>
      <label data-tackwrap hidden style="font-size:13px;color:var(--bad)"><input type="checkbox" data-tack/> ตรวจแล้ว ยืนยันบันทึกทั้งที่ยอดไม่ตรง (ระบบจะตั้งงาน “ส่วนต่างยอด” ให้ตามต่อ)</label>
      <div class="bar"><button type="button" data-save disabled>รับใบกำกับภาษี</button><span data-thint class="meta" style="margin:0"></span></div>
    </div>`;
  }
  if(kind === 'discrepancy'){
    return `<div class="q-act-panel">
      <div class="meta" data-detail>${esc(JSON.stringify(p.detail||{}))}</div>
    </div>`;
  }
  const label = kind === 'amount_variance' ? 'ตรวจส่วนต่างยอดแล้ว' : 'ดำเนินการแล้ว';
  return `<div class="q-act-panel">
    <div class="bar"><button type="button" class="ghost" data-resolve>${label}</button></div>
  </div>`;
}
/* Bill tolerance (baht), same as rules.DEFAULT_TOTAL_TOLERANCE; the server decides. */
const TAX_MATCH_TOLERANCE = 1;
function round2(n){ return Math.round((Number(n)||0)*100 + 1e-6)/100; }
/* DO value covered by the typed qty. Matching every open qty closes the whole balance. */
function taxDoMatched(doc, qtyByLine){
  const lines = doc.lines || [];
  const q = ln => Number(qtyByLine[ln.line_no] || 0);
  if(lines.every(ln => Number(ln.remaining_qty) - q(ln) <= 0.0001)) return round2(doc.remaining_net);
  const value = lines.reduce((sum, ln) => sum + q(ln) * Number(ln.unit_net||0), 0);
  return round2(Math.min(value, Number(doc.remaining_net||0)));
}
function wireTaxMatchPanel(root, it, done, fail){
  const acct = (it.payload || {}).vendor_acctno || '';
  const $ = sel => root.querySelector(sel);
  const box = $('[data-tdos]'), saveBtn = $('[data-save]'), ack = $('[data-tack]');
  let docs = [], loaded = false, saving = false, vatTyped = false;

  function collect(){
    const receipt_ids = [], line_allocations = [];
    let matched = 0, error = '';
    docs.forEach((d, i) => {
      const wrap = box.querySelector(`[data-tdo="${i}"]`);
      const on = wrap.querySelector('[data-tdo-on]').checked;
      wrap.classList.toggle('on', on);
      wrap.querySelector('[data-tdo-lines]').hidden = !on;
      const valueEl = wrap.querySelector('[data-tdo-value]');
      valueEl.textContent = '';
      if(!on) return;
      const qtyByLine = {};
      wrap.querySelectorAll('[data-tline-qty]').forEach(inp => {
        const ln = d.lines[Number(inp.dataset.tlineQty)];
        const qty = Number(inp.value || 0);
        const bad = !(qty >= 0) || qty > Number(ln.remaining_qty) + 0.0001;
        inp.style.borderColor = bad ? 'var(--bad)' : '';
        if(bad) error = error || `จำนวน ${ln.bcode||''} ใน ${d.pimas_billno||''} ต้องอยู่ระหว่าง 0–${ln.remaining_qty}`;
        else if(qty > 0){
          qtyByLine[ln.line_no] = qty;
          line_allocations.push({receipt_id: d.receipt_id, line_no: ln.line_no, qty});
        }
      });
      if(!Object.keys(qtyByLine).length) error = error || `ใบส่งของ ${d.pimas_billno||''} ยังไม่ได้ระบุจำนวน`;
      const value = taxDoMatched(d, qtyByLine);
      valueEl.textContent = '· จับคู่ ' + money(value);
      matched += value;
      receipt_ids.push(d.receipt_id);
    });
    return {receipt_ids, line_allocations, matched: round2(matched), error};
  }
  function refresh(){
    if(!loaded) return null;
    const c = collect();
    const net = round2($('[data-tnet]').value);
    if(!vatTyped) $('[data-tvat]').value = net > 0 ? round2(net - net/1.07).toFixed(2) : '';
    const vat = round2($('[data-tvat]').value);
    const diff = round2(net - c.matched);
    const ready = net > 0 && c.receipt_ids.length > 0;
    const off = ready && Math.abs(diff) > TAX_MATCH_TOLERANCE;
    $('[data-tcheck]').innerHTML = `
      <div><span>ใบส่งของที่เลือก ${c.receipt_ids.length} ใบ</span><span>${money(c.matched)}</span></div>
      <div><span>ยอดใบกำกับ (ก่อนภาษี ${money(net - vat)} + ภาษี ${money(vat)})</span><span>${money(net)}</span></div>`
      + (ready ? `<div class="diff${off ? ' bad' : ''}"><span>${off ? 'ยอดไม่ตรง — ต่าง' : 'ยอดตรงกัน — ต่าง'}</span><span>${diff > 0 ? '+' : ''}${money(diff)}</span></div>` : '');
    $('[data-tackwrap]').hidden = !off;
    if(!off) ack.checked = false;
    const hint = c.error
      || (!c.receipt_ids.length ? 'เลือกใบส่งของอย่างน้อย 1 ใบ' : '')
      || (!$('[data-tno]').value.trim() ? 'กรอกเลขที่ใบกำกับภาษี' : '')
      || (!$('[data-tdate]').value ? 'เลือกวันที่ใบกำกับ' : '')
      || (!(net > 0) ? 'กรอกยอดรวมตามใบกำกับ' : '')
      || (vat < 0 || vat >= net ? 'ตรวจยอดภาษี' : '')
      || (off && !ack.checked ? 'ยอดไม่ตรง — ตรวจจำนวน/ใบส่งของ หรือติ๊กยืนยันส่วนต่าง' : '');
    $('[data-thint]').textContent = saving ? 'กำลังบันทึก…' : hint;
    saveBtn.disabled = saving || !!hint;
    return {...c, net, vat, off};
  }
  root.addEventListener('input', e => {
    if(e.target === ack){ refresh(); return; }
    if(e.target.matches('[data-tnet]')) vatTyped = false;
    if(e.target.matches('[data-tvat]')) vatTyped = e.target.value !== '';
    /* Changing any figure voids an earlier "amount differs" confirmation. */
    if(!e.target.matches('[data-tno],[data-tdate]')) ack.checked = false;
    refresh();
  });
  const setAll = on => {
    box.querySelectorAll('[data-tdo-on]').forEach(c => { c.checked = on; });
    ack.checked = false;
    refresh();
  };
  $('[data-tall]').onclick = ()=> setAll(true);
  $('[data-tnone]').onclick = ()=> setAll(false);

  saveBtn.onclick = async ()=>{
    const c = refresh();
    if(!c || saveBtn.disabled) return;
    const no = $('[data-tno]').value.trim();
    saving = true; refresh();
    try{
      const saved = await api('/tax-invoices', {method:'POST', body: JSON.stringify({
        vendor_acctno: acct, tax_inv_no: no,
        tax_inv_date: isoKeyedToCe($('[data-tdate]').value),
        received_date: new Date().toISOString().slice(0,10),
        doc_base: round2(c.net - c.vat), doc_vat: c.vat, doc_net: c.net,
        receipt_ids: c.receipt_ids, line_allocations: c.line_allocations,
        accept_variance: c.off && ack.checked})});
      showBanner(saved.result === 'already_saved'
        ? `ใบกำกับ ${no} บันทึกครบอยู่แล้ว — ไม่มีการบันทึกซ้ำ`
        : saved.result === 'recovered'
          ? `กู้สถานะแล้ว · ${no} มีในระบบเก่าอยู่แล้ว จับคู่ ${c.receipt_ids.length} ใบส่งของให้เสร็จโดยไม่ลงภาษีซ้ำ`
          : [`รับใบกำกับภาษีแล้ว · ${no} · จับคู่ ${c.receipt_ids.length} ใบส่งของ (JOURMODE 0)`, ...(saved.warnings||[])].join(' · '), !!(saved.warnings||[]).length);
      done();
    }catch(e){ saving = false; refresh(); fail(e); }
  };

  return async function load(){
    if(loaded) return;
    try{
      const open = await api('/docs/open-do?vendor_acctno=' + encodeURIComponent(acct));
      docs = (open.do_receipts || [])
        .map(d => ({...d, lines: (d.lines||[]).filter(ln => Number(ln.remaining_qty) > 0)}))
        .filter(d => d.lines.length);
    }catch(e){
      box.textContent = 'โหลดใบส่งของไม่สำเร็จ — กดปิดแล้วเปิดใหม่อีกครั้ง';
      return;
    }
    if(!docs.length){ box.textContent = 'ไม่มีใบส่งของค้างจับคู่ (หรือจับคู่ครบแล้ว)'; return; }
    /* The row the operator opened comes first; the rest run oldest to newest. */
    const isOwn = d => String(d.receipt_id) === String(it.id);
    docs.sort((a, b) => (isOwn(b) - isOwn(a)) || String(a.receive_date||'').localeCompare(String(b.receive_date||'')));
    box.innerHTML = docs.map((d, i) => `<div class="tax-do" data-tdo="${i}">
      <label class="tax-do-head">
        <input type="checkbox" data-tdo-on${isOwn(d) ? ' checked' : ''}/>
        <span class="grow"><strong>${esc(d.pimas_billno || d.vendor_billno || d.short_id || '')}</strong> · ${esc(isoToDmy(d.receive_date))}</span>
        <span>ค้าง ${money(d.remaining_net)}</span>
        <span data-tdo-value></span>
      </label>
      <div data-tdo-lines hidden><table class="mini"><thead><tr>
        <th>รหัส</th><th class="num">ค้าง</th><th class="num">จำนวนในใบกำกับ</th></tr></thead><tbody>
        ${d.lines.map((ln, j) => `<tr>
          <td>${esc(ln.bcode||'')} <span class="meta">${esc(ln.descr||'')}</span></td>
          <td class="num">${Number(ln.remaining_qty).toLocaleString('th-TH')} ${esc(ln.ui||'')}</td>
          <td class="num"><input type="number" step="any" min="0" max="${Number(ln.remaining_qty)}" data-tline-qty="${j}"
            value="${Number(ln.remaining_qty)}" style="width:5.5rem;text-align:right"/></td>
        </tr>`).join('')}</tbody></table></div>
    </div>`).join('');
    loaded = true;
    refresh();
  };
}
async function openClaimReceiveStickers(receiptId, billno, lines, claimId, dnBillno){
  let rid = String(receiptId || '').trim();
  const cid = String(claimId || '').trim();
  const dn = String(dnBillno || billno || '').trim();
  let src = (lines || []).filter(ln => Number(ln.qty) > 0).map(ln => ({
    bcode: ln.bcode,
    qty: Math.max(0, Math.round(Number(ln.qty)||0)),
    descr: ln.descr || '',
    selected: true,
  }));
  let bill = billno || dn || null;
  /* Legacy receives (ก่อน deploy) อาจยังไม่มี overlay receipt_id — สร้าง/ผูกตอนกดพิมพ์ */
  if(!rid && cid && dn){
    const ensured = await api('/claims/' + encodeURIComponent(cid) + '/ensure-barcode', {
      method:'POST', body: JSON.stringify({ dn_billno: dn }),
    });
    rid = String(ensured.receipt_id || '').trim();
    bill = ensured.dn_billno || dn;
    if(!src.length){
      src = (ensured.sticker_lines || []).filter(ln => Number(ln.qty) > 0).map(ln => ({
        bcode: ln.bcode, qty: Math.max(0, Math.round(Number(ln.qty)||0)),
        descr: ln.descr || '', selected: true,
      }));
    }
    await loadStatusBar().catch(()=>{});
  }
  if(!rid) throw new Error('ไม่พบรายการรับของเคลมสำหรับพิมพ์บาร์โค้ด');
  if(!src.length){
    const full = await api('/receipts/' + encodeURIComponent(rid));
    src = (full.lines||[]).filter(ln => ln.status !== 'hold' && Number(ln.received_qty != null ? ln.received_qty : ln.qty || 0) > 0)
      .map(ln => {
        const q = Number(ln.received_qty != null ? ln.received_qty : ln.qty || 0);
        return {bcode: ln.bcode, qty: Math.max(0, Math.round(q)), descr: ln.descr||'', selected:true};
      })
      .filter(ln => Number(ln.qty) > 0);
  }
  state.stickerPendingSel = [];
  setStickerSource(src, rid, bill || null);
  setTab('stickers');
  showBanner('เลือกรายการรับของเคลมแล้ว — ปรับจำนวนแล้วกดพิมพ์ได้ (หรือพิมพ์ภายหลังที่รอพิมพ์)');
}
function wireClaimBarcodeBtns(root){
  root.querySelectorAll('[data-claim-bc], [data-claim-dn]').forEach(btn => {
    if(btn._claimBcWired) return;
    btn._claimBcWired = true;
    btn.onclick = (e)=>{
      e.stopPropagation();
      openClaimReceiveStickers(
        btn.getAttribute('data-claim-bc'),
        btn.getAttribute('data-claim-dn'),
        null,
        btn.getAttribute('data-claim-id'),
        btn.getAttribute('data-claim-dn'),
      ).catch(err => showBanner(err.message||String(err), true));
    };
  });
}
function wireQueueRowActions(tr, expandTr, it){
  const kind = it.kind || 'other';
  const p = it.payload || {};
  const done = ()=> loadQueue();
  const fail = e=> showBanner(e.message||String(e), true);
  wireCnViewPrint(tr, it.id);
  wireClaimViewPrint(tr, it.id);
  wireClaimBarcodeBtns(tr);
  const claimBtn = tr.querySelector('[data-claim-recv]');
  if(claimBtn) claimBtn.onclick = ()=> openClaimRecvDlg(it.id).catch(fail);
  const creditBtn = tr.querySelector('[data-claim-credit]');
  if(creditBtn) creditBtn.onclick = ()=> openClaimCreditDlg(it.id).catch(fail);
  const cnClaimBtn = tr.querySelector('[data-cn-claim]');
  if(cnClaimBtn) cnClaimBtn.onclick = ()=> openReturnClaimDlg(it.id).catch(fail);
  const cnFixBtn = tr.querySelector('[data-cn-fixno]');
  if(cnFixBtn) cnFixBtn.onclick = ()=> editVendorCnNo({...p, credit_note_id: it.id}, done).catch(fail);
  const cnCancelBtn = tr.querySelector('[data-cn-cancel]');
  if(cnCancelBtn) cnCancelBtn.onclick = ()=> openCnCancelDlg(it.id).catch(fail);
  const loadTax = (kind === 'pending_tax_inv' && expandTr) ? wireTaxMatchPanel(expandTr, it, done, fail) : null;
  const manageBtn = tr.querySelector('[data-q-manage]');
  if(manageBtn && expandTr){
    manageBtn.onclick = ()=>{
      expandTr.hidden = !expandTr.hidden;
      manageBtn.textContent = expandTr.hidden
        ? (kind === 'discrepancy' ? 'ตรวจสอบ' : (kind === 'claim_dn' ? 'กรอกเลข DN' : 'จัดการ'))
        : 'ปิด';
      if(loadTax && !expandTr.hidden) loadTax();
    };
  }
  if(!expandTr) return;
  const saveBtn = expandTr.querySelector('[data-save]');
  if(kind === 'credit_note' && saveBtn){
    saveBtn.onclick = async ()=>{
      const no = expandTr.querySelector('[data-cnno]').value.trim();
      const dt = isoKeyedToCe(expandTr.querySelector('[data-cndate]').value);
      try{
        await api('/credit-notes/' + encodeURIComponent(it.id) + '/vendor-doc', {
          method:'POST', body: JSON.stringify({vendor_cn_no: no, vendor_cn_date: dt})});
        showBanner('บันทึกเลขใบลดหนี้เจ้าหนี้แล้ว · ' + no);
        done();
      }catch(e){ fail(e); }
    };
  }
  if(kind === 'claim_dn' && saveBtn){
    saveBtn.onclick = async ()=>{
      const no = expandTr.querySelector('[data-dnno]').value.trim();
      const dt = isoKeyedToCe(expandTr.querySelector('[data-dndate]').value);
      const claimId = p.claim_id || String(it.id||'').split(':')[0];
      const dn = p.dn_billno || '';
      try{
        await api('/claims/' + encodeURIComponent(claimId) + '/vendor-dn', {
          method:'POST', body: JSON.stringify({dn_billno: dn, vendor_dn_no: no, vendor_dn_date: dt})});
        showBanner('บันทึกเลข DN เจ้าหนี้แล้ว · ' + no);
        done();
      }catch(e){ fail(e); }
    };
  }
  const resolveBtn = expandTr.querySelector('[data-resolve]');
  if(resolveBtn){
    resolveBtn.onclick = async ()=>{
      try{ await api('/queue/' + encodeURIComponent(it.id) + '/resolve', {method:'POST', body:'{}'}); done(); }
      catch(e){ fail(e); }
    };
  }
}
function queueNeedsExpand(it){
  if(!queueCanManage(it)) return false;
  const kind = it.kind || 'other';
  return kind === 'credit_note' || kind === 'claim_dn' || kind === 'pending_tax_inv' || kind === 'discrepancy'
    || kind === 'amount_variance' || kind === 'other';
}
function renderQueueTableRow(it){
  const frag = document.createDocumentFragment();
  const tr = document.createElement('tr');
  const days = it.days_open != null ? String(it.days_open) : '—';
  tr.innerHTML = `<td class="nowrap">${esc(it.date || '—')}</td>
    <td class="nowrap">${esc(it.billno || '—')}</td>
    <td class="q-co" title="${esc(it.vendor || '')}">${esc(it.vendor_acctno || it.company || '—')}</td>
    <td class="q-detail">${esc(it.detail || '')}</td>
    <td>${queueStatusChip(it)}</td>
    <td class="num">${esc(days)}</td>
    <td><div class="acts">${queueActionButtonsHtml(it)}</div></td>`;
  frag.appendChild(tr);
  let expandTr = null;
  if(queueNeedsExpand(it)){
    expandTr = document.createElement('tr');
    expandTr.className = 'q-expand';
    expandTr.hidden = true;
    expandTr.innerHTML = `<td colspan="7">${queueExpandPanelHtml(it)}</td>`;
    frag.appendChild(expandTr);
  }
  wireQueueRowActions(tr, expandTr, it);
  return frag;
}
function updateQueueCounts(counts){
  const c = counts || {};
  document.querySelectorAll('#queueKinds [data-n]').forEach(span=>{
    const key = span.getAttribute('data-n');
    span.textContent = String(c[key] != null ? c[key] : 0);
  });
}
function renderQueuePager(){
  const pager = el('queuePager');
  const btns = el('queuePagerBtns');
  const info = el('queuePageInfo');
  const size = Number(queueState.pageSize || QUEUE_PAGE_SIZE);
  const total = Number(queueState.total || 0);
  const pages = Math.max(1, Math.ceil(total / size) || 1);
  const page = Math.min(Math.max(1, queueState.page || 1), pages);
  queueState.page = page;
  if(total <= size){
    pager.hidden = true;
    btns.innerHTML = '';
    info.textContent = '';
    return;
  }
  pager.hidden = false;
  const from = (page - 1) * size + 1;
  const to = Math.min(page * size, total);
  info.textContent = `${from}–${to} จาก ${total}`;
  btns.innerHTML = '';
  const add = (label, p, on)=>{
    const b = document.createElement('button');
    b.type = 'button';
    b.className = on ? 'ghost on' : 'ghost';
    b.textContent = label;
    b.disabled = p < 1 || p > pages || (on && p === page);
    if(!on || p !== page){
      b.onclick = ()=> loadQueue({page: p}).catch(e=> showBanner(e.message, true));
    }
    btns.appendChild(b);
  };
  add('‹', page - 1, false);
  const windowSize = 5;
  let start = Math.max(1, page - Math.floor(windowSize / 2));
  let end = Math.min(pages, start + windowSize - 1);
  start = Math.max(1, end - windowSize + 1);
  for(let p = start; p <= end; p++) add(String(p), p, true);
  add('›', page + 1, false);
}
function setQueueKind(kind){
  queueState.kind = kind || '';
  document.querySelectorAll('#queueKinds button').forEach(btn=>{
    btn.classList.toggle('on', (btn.dataset.qkind || '') === queueState.kind);
  });
}
async function loadQueue({page} = {}){
  if(page != null) queueState.page = page;
  queueState.status = el('queueStatus').value || 'open';
  queueState.q = (el('queueQ').value || '').trim();
  const box = el('queueList');
  const empty = el('queueEmpty');
  empty.hidden = true;
  box.innerHTML = `<tr><td colspan="7" class="meta" aria-busy="true">กำลังโหลดงานค้าง…</td></tr>`;
  try{
    const params = new URLSearchParams({
      status: queueState.status,
      page: String(queueState.page || 1),
      page_size: String(QUEUE_PAGE_SIZE),
    });
    if(queueState.kind) params.set('kind', queueState.kind);
    if(queueState.q) params.set('q', queueState.q);
    const data = await api('/queue?' + params.toString());
    updateQueueCounts(data.counts || {});
    queueState.total = Number(data.total != null ? data.total : data.count || 0);
    queueState.page = Number(data.page || queueState.page || 1);
    queueState.pageSize = Number(data.page_size || QUEUE_PAGE_SIZE) || QUEUE_PAGE_SIZE;
    box.innerHTML = '';
    const rows = data.queue || [];
    if(!rows.length){
      empty.hidden = false;
      empty.textContent = queueState.status === 'done'
        ? 'ไม่มีงานที่เรียบร้อยตามตัวกรองนี้'
        : 'ไม่มีงานค้างตามตัวกรองนี้';
    }else{
      rows.forEach(it=> box.appendChild(renderQueueTableRow(it)));
    }
    renderQueuePager();
  }catch(e){
    box.innerHTML = `<tr><td colspan="7" class="meta">โหลดงานค้างไม่สำเร็จ</td></tr>`;
    el('queuePager').hidden = true;
    showBanner(e.message||String(e), true);
  }
}

let vendorTimer = null;
async function searchVendors(){
  const q = el('vendorQ').value.trim();
  const box = el('vendorResults');
  if(!q){ box.classList.add('hidden'); box.innerHTML = ''; return; }
  box.classList.remove('hidden');
  box.innerHTML = '<div class="muted">กำลังค้นหา…</div>';
  try{
    const data = await api('/vendors?q=' + encodeURIComponent(q));
    const rows = data.vendors || [];
    if(!rows.length){ box.innerHTML = '<div class="muted">ไม่พบเจ้าหนี้</div>'; return; }
    box.innerHTML = rows.map(v=>{
      const shared = v.po_shared ? ' · ใช้ PO ร่วมกลุ่ม' : '';
      const meta = `ค้างรับ ${v.line_count||0} รายการ · ${(v.qty_total||0).toLocaleString('th-TH')} ชิ้น${shared}`;
      return `<button type="button" data-acct="${esc(v.acctno)}"><strong>${esc(v.acctno)}</strong> — ${esc(v.name||v.acctno)}<div class="meta" style="margin:2px 0 0">${esc(meta)}</div></button>`;
    }).join('');
    box.querySelectorAll('button[data-acct]').forEach(btn=>{
      btn.onclick = ()=>{
        const v = rows.find(x => String(x.acctno) === String(btn.dataset.acct));
        if(v) selectVendor(v).catch(e=> showBanner(e.message, true));
      };
    });
  }catch(e){
    box.innerHTML = `<div class="muted" style="color:var(--bad)">${esc(e.message||String(e))}</div>`;
  }
}

function vendorLabel(v){
  if(!v) return '';
  return (v.acctno || '') + ' — ' + (v.name || v.acctno || '');
}
function poSummaryText(){
  const pos = [...state.selectedPos].filter(Boolean);
  const n = state.draftLines.length;
  if(pos.length){
    return pos.join(', ') + ' · ' + n.toLocaleString('th-TH') + ' รายการ';
  }
  return 'สินค้านอก PO · ' + n.toLocaleString('th-TH') + ' รายการ';
}
function syncRecvSteps(){
  const v = state.vendor;
  const amend = !!state.amendId;
  /* During amend, recvStep 1 = picking a new creditor; otherwise stay on draft (3). */
  const step = amend ? ((state.recvStep === 1) ? 1 : 3) : (state.recvStep || 1);
  const vendorCollapsed = !!v && step > 1;
  el('vendorPickBody').hidden = vendorCollapsed;
  el('vendorPicked').hidden = !vendorCollapsed;
  const cancelVend = el('btnCancelEditVendor');
  if(cancelVend) cancelVend.hidden = vendorCollapsed || !v;
  if(v){
    el('vendorSummary').textContent = vendorLabel(v);
    el('vendorTitle').textContent = (v.name||v.acctno) + ' (' + v.acctno + ')';
  }else{
    el('vendorSummary').textContent = '';
    el('vendorTitle').textContent = '';
  }
  el('stepVendor').classList.toggle('done', vendorCollapsed);
  /* ขั้น 1 ขณะเปลี่ยนเจ้าหนี้ — ซ่อน PO/คีย์ชั่วคราว (ข้อมูลใน state ยังอยู่) */
  el('openPanel').hidden = !v || amend || step < 2;
  if(v && !amend && step >= 2){
    const poCollapsed = step > 2 && state.poPulled;
    el('poPickBody').hidden = poCollapsed;
    el('poPicked').hidden = !poCollapsed;
    el('btnReloadPos').hidden = poCollapsed;
    const resumeKey = el('btnResumeKeying');
    if(resumeKey) resumeKey.hidden = poCollapsed || !state.draftLines.length;
    if(poCollapsed) el('poSummary').textContent = poSummaryText();
    el('openPanel').classList.toggle('done', poCollapsed);
  }else{
    el('openPanel').classList.remove('done');
    const resumeKey = el('btnResumeKeying');
    if(resumeKey) resumeKey.hidden = true;
  }
  /* Keep draft visible while amend-picking vendor (lines stay in state). */
  const showDraft = amend || step >= 3;
  el('draftPanel').hidden = !showDraft || (amend && step === 1);
  const backBtn = el('btnBackToPo');
  if(backBtn) backBtn.hidden = amend || !v;
}

async function selectVendor(v){
  const prev = state.vendor;
  const same = prev && String(prev.acctno) === String(v.acctno);
  /* Amend path: swap creditor in place — keep lines / bill fields / stock. */
  if(state.amendId){
    el('vendorResults').classList.add('hidden');
    el('vendorQ').value = '';
    if(same){
      state.recvStep = 3;
      syncRecvSteps();
      return;
    }
    if(!window.confirm(
      'เปลี่ยนเจ้าหนี้เป็น ' + vendorLabel(v)
      + ' — ยอดเจ้าหนี้/ภาษีซื้อจะย้ายไปรหัสใหม่ สต็อกและทุนไม่เปลี่ยน ต้องการดำเนินการต่อหรือไม่?'
    )) return;
    state.vendor = v;
    state.recvStep = 3;
    syncRecvSteps();
    return;
  }
  if(!same && (state.draftLines.length || state.receiptId) && !state.confirmed){
    if(!window.confirm('เปลี่ยนเจ้าหนี้จะล้างรายการที่คีย์ไว้และ PO ที่เลือก — ต้องการดำเนินการต่อหรือไม่?')) return;
  }
  el('vendorResults').classList.add('hidden');
  el('vendorQ').value = '';
  if(same){
    state.recvStep = Math.max(state.recvStep || 1, 2);
    syncRecvSteps();
    if(!state.openPos.length) await loadOpenPos();
    return;
  }
  state.vendor = v;
  state.selectedPos = new Set();
  state.openPos = [];
  state.openLines = [];
  state.draftLines = [];
  state.receiptId = null;
  state.extractionId = null;
  state.pimasBillno = null;
  state.poPulled = false;
  state.recvStep = 2;
  resetConfirmedState();
  resetBillFields();
  const hint = el('vendorPoHint');
  if(hint){ hint.hidden = true; hint.textContent = ''; }
  el('aiMeta').textContent = '';
  syncRecvSteps();
  loadVendorVatPref(v.acctno);
  await loadOpenPos();
}

function beginEditVendor(){
  state.recvStep = 1;
  el('vendorQ').value = '';
  el('vendorResults').classList.add('hidden');
  syncRecvSteps();
  setTimeout(()=>{ try{ el('vendorQ').focus(); }catch(_){} }, 0);
}
function cancelEditVendor(){
  if(!state.vendor) return;
  el('vendorResults').classList.add('hidden');
  el('vendorQ').value = '';
  if(state.amendId){
    state.recvStep = 3;
    syncRecvSteps();
    return;
  }
  state.recvStep = state.poPulled && state.draftLines.length ? 3 : 2;
  syncRecvSteps();
  if(state.recvStep === 3) openDraft();
}
function beginEditPo(){
  if(state.amendId || !state.vendor) return;
  state.recvStep = 2;
  syncRecvSteps();
}

function resetBillFields(){
  ['vendorBillno','vendorBillDate','billNet'].forEach(id=> el(id).value = '');
  const hint = el('vendorBillnoHint');
  if(hint){ hint.hidden = true; hint.textContent = ''; }
  el('billDiscount').value = '0';
  el('billDiscType').value = 'baht';
  el('extraDiscounts').innerHTML = '';
  el('docType').value = 'tax_invoice';
  el('priceBasis').value = 'inclusive';
  state.acceptRounding = false;
  syncDocType();
}
function resetConfirmedState(){
  state.confirmed = false;
  el('btnConfirm').disabled = false;
  el('btnSaveDraft').disabled = false;
  el('btnCancelBill').disabled = false;
  el('btnToStickers').hidden = true;
  el('draftResult').textContent = '';
}
/* จดจำรูปแบบ VAT ล่าสุดของเจ้าหนี้ (vendor_prefs) */
async function loadVendorVatPref(acctno){
  try{
    const data = await api('/vendors/' + encodeURIComponent(acctno) + '/pref');
    if(!state.vendor || state.vendor.acctno !== acctno) return;
    const mode = data && data.pref && data.pref.default_vat_mode;
    if(mode === 'non_vat'){ el('docType').value = 'non_vat'; }
    else if(mode === 'inclusive' || mode === 'exclusive'){ el('priceBasis').value = mode; }
    vatBasisChanged();
  }catch(e){ /* preference is advisory */ }
}
function syncDocType(){
  const docType = el('docType').value;
  const nonVat = docType === 'non_vat';
  el('priceBasis').disabled = nonVat;
  const basis = nonVat ? 'ไม่มี VAT' : (el('priceBasis').value === 'inclusive' ? 'รวม VAT' : 'ไม่รวม VAT');
  el('basisHint').textContent = basis;
  el('vatLabel').textContent = nonVat ? 'ภาษีมูลค่าเพิ่ม (Non-VAT)' : 'ภาษีมูลค่าเพิ่ม 7%';
  const hint = el('docTypeHint');
  if(hint){
    hint.textContent = ({
      tax_invoice: 'มีใบกำกับภาษีครบ — ลงบัญชี VAT ได้เลย',
      delivery_note: 'รับของก่อน รอใบกำกับภาษีมาจับคู่ทีหลัง',
      non_vat: 'บิลไม่มีภาษีมูลค่าเพิ่ม',
    })[docType] || '';
  }
}
function vatModeValue(){
  return el('docType').value === 'non_vat' ? 'non_vat' : el('priceBasis').value;
}

function hqOhText(v){
  /* Missing ICMAS row → em dash. Zero on-hand stays "0" (data exists). */
  if(v == null || v === '') return '—';
  const n = Number(v);
  if(!Number.isFinite(n)) return '—';
  return n.toLocaleString('th-TH');
}
function hqOhBit(ln){
  return ` · <span class="hq-oh">เหลือ HQ ${hqOhText(ln && ln.qtyoh2)}</span>`;
}
function renderPoLines(po){
  const lines = po.lines || [];
  if(!lines.length) return '<div class="meta" style="margin:6px 0 0 28px">ไม่มีรายการใน PO นี้</div>';
  return `<div class="po-lines">${lines.map(ln => {
    const bits = productBits(ln);
    const qty = Number(ln.qty||0);
    return `<div class="po-line">${thumbHtml(ln)}
      <div class="grow">
        <div><strong>${esc(ln.bcode||'')}</strong> ${esc(ln.descr||'')}</div>
        ${bits ? `<div class="bits">${esc(bits)}</div>` : ''}
        <div class="bits">ค้าง ${qty.toLocaleString('th-TH')}${ln.ui ? ' ' + esc(ln.ui) : ''}${hqOhBit(ln)}</div>
      </div>
    </div>`;
  }).join('')}</div>`;
}

async function loadOpenPos(){
  if(!state.vendor) return;
  const data = await api('/open-pos?acctno=' + encodeURIComponent(state.vendor.acctno));
  state.openPos = data.pos || [];
  const bill = String(state.vendor.acctno || '').toUpperCase();
  const pool = (data.po_vendor_pool || []).map(a => String(a||'').toUpperCase()).filter(Boolean);
  const hint = el('vendorPoHint');
  if(hint){
    const siblings = pool.filter(a => a !== bill);
    if(siblings.length){
      hint.hidden = false;
      hint.textContent = 'บิลลง ' + bill + ' · ดึง PO ร่วมกับ ' + siblings.join(', ') + ' (ตัดค้างรับจาก PO เดิม)';
    }else{
      hint.hidden = true;
      hint.textContent = '';
    }
  }
  const box = el('openPos');
  box.innerHTML = '';
  state.openPos.forEach(po=>{
    const id = String(po.po_docno || '');
    const poVendor = String(po.vendor || '').toUpperCase();
    const cross = poVendor && poVendor !== bill
      ? (' · PO จาก ' + poVendor)
      : '';
    const row = document.createElement('div');
    row.className = 'row' + (state.selectedPos.has(id) ? ' on' : '');
    row.innerHTML = `<label style="display:flex;gap:10px;align-items:flex-start;flex:1;cursor:pointer">
        <input type="checkbox" ${state.selectedPos.has(id)?'checked':''}/>
        <div style="flex:1"><div><strong>${esc(id)}</strong></div>
        <div class="meta">ค้างรับ ${po.line_count||0} รายการ · ${(po.qty_total||0).toLocaleString('th-TH')} ชิ้น${po.docdate ? ' · ' + esc(po.docdate) : ''}${esc(cross)}</div></div>
      </label>
      ${renderPoLines(po)}`;
    const cb = row.querySelector('input[type=checkbox]');
    cb.onchange = ()=>{
      if(cb.checked) state.selectedPos.add(id); else state.selectedPos.delete(id);
      row.classList.toggle('on', cb.checked);
      el('btnUsePos').disabled = state.selectedPos.size === 0;
    };
    row.querySelectorAll('button[data-photo]').forEach(btn=>{
      btn.onclick = (e)=>{ e.preventDefault(); e.stopPropagation(); openPhoto(btn.dataset.photo); };
    });
    box.appendChild(row);
  });
  el('btnUsePos').disabled = state.selectedPos.size === 0;
  if(!state.openPos.length) box.innerHTML = '<div class="meta">ไม่มี PO ค้างรับของเจ้าหนี้นี้</div>';
}

function lineFromOpen(ln){
  const q = Number(ln.qty||0);
  const cost = Number(ln.cost || ln.costlast || 0);
  const pack = packFields(ln);
  const ui = String(ln.ui || pack.ui1 || '').trim();
  return {
    iclow_id: ln.iclow_id, bcode: ln.bcode, descr: ln.descr || '',
    brand: ln.brand || '', model: ln.model || '',
    pcode: ln.pcode || '', mcode: ln.mcode || '',
    photo: ln.photo || '', location1: ln.location1 || '', code1: ln.code1 || '',
    price1: ln.price1 != null ? Number(ln.price1) : null,
    qtyoh2: ln.qtyoh2 != null && ln.qtyoh2 !== '' ? Number(ln.qtyoh2) : null,
    qty: q, bill_qty: q, received_qty: q, open_qty: q, variance_action: null,
    ui, ui1: pack.ui1, ui2: pack.ui2, mtp2: pack.mtp2, mtp: mtpForUi({...pack, ui}, ui),
    cost: cost, po_cost: cost,
    bill_price: null, line_total: null, drv: 'price', disc_type: 'pct', disc_value: 0, price_auto: cost > 0,
    po_docno: ln.hq_po_docno || ln.docno || '',
    po_vendor: String(ln.vendor || '').trim(),
    status: 'ok', flags: [],
    selected: true, verified: false, po_seq: null
  };
}
/* Keep draft lines in original PO stamp order and number them 1..n for review. */
function assignPoSeq(){
  const poLines = state.draftLines.filter(ln => ln.iclow_id && !ln.manual);
  const manual = state.draftLines.filter(ln => !(ln.iclow_id && !ln.manual));
  poLines.sort((a, b)=>{
    const pa = String(a.po_docno || '');
    const pb = String(b.po_docno || '');
    if(pa !== pb) return pa.localeCompare(pb, 'th');
    return Number(a.iclow_id || 0) - Number(b.iclow_id || 0);
  });
  state.draftLines = poLines.concat(manual);
  state.draftLines.forEach((ln, i)=>{ ln.po_seq = i + 1; });
}

async function useSelectedPos(){
  if(!state.vendor || !state.selectedPos.size) return;
  const po = [...state.selectedPos].map(encodeURIComponent).join(',');
  try{
    const data = await api('/open-lines?acctno=' + encodeURIComponent(state.vendor.acctno) + '&po=' + po);
    state.openLines = data.lines || [];
    if(state.confirmed){ state.draftLines = []; state.receiptId = null; state.pimasBillno = null; resetConfirmedState(); }
    /* keep items added via + เพิ่มสินค้า (in-PO and off-PO) next to the pulled PO lines */
    const kept = state.draftLines.filter(l => l.manual);
    const pulled = state.openLines.map(lineFromOpen)
      .filter(l => !kept.some(k => k.iclow_id && Number(k.iclow_id) === Number(l.iclow_id)));
    state.draftLines = pulled.concat(kept);
    assignPoSeq();
    state.lineFilter = 'all';
    if(!state.draftLines.length){
      showBanner('PO ที่เลือกไม่มีรายการค้างรับ', true);
      return;
    }
    state.poPulled = true;
    openDraft();
    showBanner('ดึง ' + state.draftLines.length + ' รายการจาก ' + state.selectedPos.size + ' PO — คีย์ราคาตามบิลแล้วยืนยัน');
  }catch(e){ showBanner(e.message||String(e), true); }
}

/* ---- + เพิ่มสินค้า: shared PARTS9 search / product form / BCODE allocation ----
   (src/parts9_explorer/product_form.py is the same form the explorer uses) */
const $ = (id)=> document.getElementById(id);
const CAN_SEE_COST = true;            /* receiving staff already see cost on this page */
const CATEGORY_LABELS = {};
const PF_CATEGORIES_URL = '/hq-receive/api/categories';
const PF_PRODUCT_URL = '/hq-receive/api/product/';
const COPY_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/></svg>';
function setEditMsg(id, text, ok){
  const m = $(id);
  if(!m) return;
  m.className = 'edit-msg' + (text ? (ok ? ' ok' : ' err') : '');
  m.textContent = text || '';
}
async function apiJson(url, opts){
  const r = await fetch(url, {credentials:'same-origin', ...(opts||{})});
  let d = {};
  try{ d = await r.json(); }catch(e){}
  if(!r.ok) throw new Error(d.detail || d.message || ('HTTP ' + r.status));
  return d;
}
document.addEventListener('click', (ev)=>{
  const b = ev.target.closest && ev.target.closest('[data-copy]');
  if(!b) return;
  const v = b.getAttribute('data-copy') || '';
  if(v && navigator.clipboard) navigator.clipboard.writeText(v).catch(()=>{});
});
/*__PRODUCT_FORM_JS__*/

/* a new bill starts when the operator adds items after the previous one was confirmed */
function beginNewBillIfConfirmed(){
  if(!state.confirmed) return;
  state.draftLines = [];
  state.receiptId = null;
  state.pimasBillno = null;
  resetConfirmedState();
  resetBillFields();
}
function packFields(p){
  /* Primary unit = PARTS9 UI1 only. Never invent names (ชิ้น/หน่วย) and never treat a
     chosen pack UI2 (ลัง/กล่อง) as UI1 when the real primary is missing. */
  const ui2 = String(p.ui2 || '').trim();
  const mtp2 = Number(p.mtp2);
  let ui1 = String(p.ui1 || '').trim();
  if(!ui1){
    const ui = String(p.ui || '').trim();
    /* Legacy single-unit payloads only expose `ui` (= UI1). Skip when `ui` is the pack. */
    if(ui && (!ui2 || ui !== ui2)) ui1 = ui;
  }
  return {
    ui1,
    ui2,
    mtp2: (mtp2 > 1 && ui2 && ui2 !== ui1) ? mtp2 : null,
  };
}
function mtpForUi(ln, ui){
  const asked = String(ui || ln.ui || '').trim();
  const ui2 = String(ln.ui2 || '').trim();
  const mtp2 = Number(ln.mtp2);
  if(asked && ui2 && asked === ui2 && mtp2 > 1) return mtp2;
  return 1;
}
function ensureLinePack(ln){
  const pack = packFields(ln);
  if(!String(ln.ui1 || '').trim() && pack.ui1) ln.ui1 = pack.ui1;
  if(!String(ln.ui2 || '').trim() && pack.ui2) ln.ui2 = pack.ui2;
  if(!(Number(ln.mtp2) > 1) && pack.mtp2) ln.mtp2 = pack.mtp2;
  if(!String(ln.ui || '').trim() && pack.ui1) ln.ui = pack.ui1;
  if(!(Number(ln.mtp) > 0)) ln.mtp = mtpForUi(ln, ln.ui);
  return ln;
}
function lineFromProduct(p, flags){
  const cost = Number(p.costlast || p.cost || 0) || 0;   /* latest cost, shown as the price hint */
  const pack = packFields(p);
  /* Show PARTS9 unit as-is (e.g. "หน่วย"); never invent ชิ้น when the card is blank. */
  const ui = String(p.ui || pack.ui1 || '').trim();
  return {
    iclow_id: null, bcode: p.bcode, descr: p.descr || '',
    brand: p.brand || '', model: p.model || '', pcode: p.pcode || '', mcode: p.mcode || '',
    photo: p.photo || '', location1: p.location1 || '', code1: p.code1 || '',
    price1: p.price1 != null && p.price1 !== '' ? Number(p.price1) : null,
    qtyoh2: p.qtyoh2 != null && p.qtyoh2 !== '' ? Number(p.qtyoh2) : null,
    qty: 1, bill_qty: 1, received_qty: 1, open_qty: null, variance_action: null,
    ui, ui1: pack.ui1, ui2: pack.ui2, mtp2: pack.mtp2, mtp: mtpForUi(pack, ui),
    cost: cost, po_cost: cost,
    bill_price: null, line_total: null, drv: 'price', disc_type: 'pct', disc_value: 0, price_auto: cost > 0,
    po_docno: '', status: 'ok', flags: flags || [], manual: true,
    selected: true, verified: false, po_seq: null
  };
}
function addDraftLine(ln){
  beginNewBillIfConfirmed();
  state.draftLines.push(ln);
  assignPoSeq();
  state.acceptRounding = false;
  openDraft();
}
/* ของแถม / ราคาพิเศษ: the same item again as its own bill line (10 @ x + 1 @ 0, 5 @ x + 1 @ 50%).
   Never linked to a PO, so ค้างรับ is cut only by the paid line. */
function promoLineFrom(src){
  const {_c, line_no, ...rest} = src;
  return {
    ...rest,
    iclow_id: null, po_docno: '', po_vendor: '', open_qty: null, po_close_remaining: false,
    qty: 1, bill_qty: 1, received_qty: 1, free_qty: 0, quarantine_qty: 0, is_free_separate: false,
    variance_action: null, drv: 'price', bill_price: 0, line_total: null, price_auto: false,
    disc_type: 'pct', disc_value: 0, status: 'ok', hold_reason: null, flags: [],
    manual: true, promo: true, selected: true, verified: false, po_seq: null
  };
}
function isPromoLine(ln){
  if(ln.promo) return true;
  return ln.drv === 'total' ? ln.line_total === 0 : ln.bill_price === 0;
}
function addPromoLine(idx){
  const src = state.draftLines[idx];
  if(!src) return;
  const ln = promoLineFrom(src);
  state.draftLines.splice(idx + 1, 0, ln);
  assignPoSeq();
  state.acceptRounding = false;
  if(state.lineFilter && state.lineFilter !== 'pending') state.lineFilter = 'all';
  renderDraft();
  const inp = document.querySelector('#draftLines input[data-k="bill_qty"][data-i="' + state.draftLines.indexOf(ln) + '"]');
  if(inp){ inp.scrollIntoView({block:'center'}); inp.focus(); inp.select(); }
}
/* off-PO add: never carries iclow_id, so ICLOW ค้างรับ is untouched when the bill posts */
function addDirect(p){
  beginNewBillIfConfirmed();
  const dup = state.draftLines.find(l => !l.iclow_id && l.bcode === p.bcode && !isPromoLine(l));
  if(dup){
    dup.bill_qty = Number(dup.bill_qty||0) + 1;
    dup.received_qty = Number(dup.received_qty||0) + 1;
    dup.qty = dup.bill_qty;
    openDraft();
    return 'เพิ่มจำนวน ' + p.bcode + ' เป็น ' + dup.bill_qty + ' (ไม่ผูก PO)';
  }
  addDraftLine(lineFromProduct(p));
  return 'เพิ่ม ' + p.bcode + ' เข้าบิลแล้ว (ไม่ผูก PO)';
}
function addWithPo(p, openRow){
  const id = Number(openRow.iclow_id);
  if(state.draftLines.some(l => Number(l.iclow_id) === id)) return 'รายการ PO นี้อยู่ในบิลแล้ว';
  const ln = lineFromOpen(openRow);
  ln.manual = true;
  if(!ln.photo) ln.photo = p.photo || '';
  addDraftLine(ln);
  return 'เพิ่ม ' + p.bcode + ' เข้าบิลแล้ว · ผูก PO ' + (ln.po_docno || '');
}

function openAddProductDlg(){
  if(!state.vendor){ showBanner('เลือกเจ้าหนี้ก่อน', true); return; }
  el('apVendor').textContent = 'เจ้าหนี้: ' + (state.vendor.name||state.vendor.acctno) + ' (' + state.vendor.acctno + ') — ค้นหาสินค้าที่มี/ไม่มี PO แล้วเพิ่มเข้าบิล';
  setEditMsg('apMsg', '');
  if(!el('addProductDlg').open) el('addProductDlg').showModal();
  el('apQ').focus();
}
async function searchAddProducts(){
  const q = el('apQ').value.trim();
  if(!q){ setEditMsg('apMsg', 'พิมพ์คำค้นก่อน', false); return; }
  setEditMsg('apMsg', 'กำลังค้นหา…', true);
  try{
    const data = await api('/product-search?q=' + encodeURIComponent(q) + '&acctno=' + encodeURIComponent(state.vendor.acctno));
    state.addHits = data.products || [];
    renderAddHits();
    if(data.error) setEditMsg('apMsg', String(data.error), false);
    else if(!state.addHits.length) setEditMsg('apMsg', 'ไม่พบสินค้า — กด "สร้างสินค้าใหม่" ถ้ายังไม่มีรหัส', false);
    else setEditMsg('apMsg', '');
  }catch(e){ setEditMsg('apMsg', e.message || String(e), false); }
}
function renderAddHits(){
  const box = el('apList');
  box.innerHTML = '';
  (state.addHits || []).forEach((p, i)=>{
    const row = document.createElement('div');
    row.className = 'row';
    const bits = productBits(p);
    const poLines = p.open_po_lines || [];
    const poBtns = poLines.map((o, j)=>{
      const inDraft = state.draftLines.some(l => Number(l.iclow_id) === Number(o.iclow_id));
      const doc = o.hq_po_docno || o.docno || '';
      return `<button type="button" data-po="${j}" ${inDraft?'disabled':''}>${inDraft?'อยู่ในบิลแล้ว · ':'ผูก PO '}${esc(doc)} · ค้าง ${Number(o.qty||0).toLocaleString('th-TH')}${p.ui?' '+esc(p.ui):''}</button>`;
    }).join('');
    row.innerHTML = `${thumbHtml(p)}
      <div class="hit" style="flex:1;min-width:0">
        <div><strong>${esc(p.bcode)}</strong> ${esc(p.descr)}</div>
        ${bits ? `<div class="meta">${esc(bits)}</div>` : ''}
        <div class="meta">คงเหลือ ${p.qtyoh2 != null ? Number(p.qtyoh2).toLocaleString('th-TH') : '—'}${p.costlast ? ' · ทุนล่าสุด ' + money(p.costlast) : ''}${p.open_qty ? ' · ค้างรับ PO ' + Number(p.open_qty).toLocaleString('th-TH') : ' · ไม่มี PO ค้างรับของเจ้าหนี้นี้'}</div>
        <div class="acts">${poBtns}
          <button type="button" class="ghost" data-direct>${poLines.length ? 'เพิ่มโดยไม่ผูก PO' : '+ เพิ่มเข้าบิล'}</button>
          <button type="button" class="linkish" data-copy-new>คัดลอกสร้างรหัสใหม่</button>
        </div>
      </div>`;
    row.querySelectorAll('button[data-photo]').forEach(btn=>{
      btn.onclick = (e)=>{ e.preventDefault(); openPhoto(btn.dataset.photo); };
    });
    row.querySelectorAll('button[data-po]').forEach(btn=>{
      btn.onclick = ()=>{ const msg = addWithPo(p, poLines[Number(btn.dataset.po)]); renderAddHits(); setEditMsg('apMsg', msg, true); };
    });
    row.querySelector('[data-direct]').onclick = ()=>{ const msg = addDirect(p); renderAddHits(); setEditMsg('apMsg', msg, true); };
    row.querySelector('[data-copy-new]').onclick = ()=> openNewProductDlg({copyFrom: p.bcode});
    box.appendChild(row);
  });
}

function closeNewProductDlg(){ if(el('newProductDlg').open) el('newProductDlg').close(); }
function openNewProductDlg(opts){
  opts = opts || {};
  if(!state.vendor){ showBanner('เลือกเจ้าหนี้ก่อน', true); return; }
  el('npHost').innerHTML = productFormHtml('np', {mode:'new'});
  setEditMsg('npMsg', '');
  el('npSave').disabled = false;
  wireProductForm('np', 'npMsg');
  pfSet('np', 'Vendor', state.vendor.acctno);   /* default vendor = the bill being keyed */
  if(!el('newProductDlg').open) el('newProductDlg').showModal();
  if(opts.copyFrom){
    el('npCopyBox').hidden = false;
    el('npCopySrc').value = opts.copyFrom;
    pfCopyFrom('np', opts.copyFrom).then(()=>{
      if(!pfVal('np', 'Vendor')) pfSet('np', 'Vendor', state.vendor.acctno);
    });
  }else{
    $('npCategory').focus();
  }
}
async function createNewProduct(){
  const body = pfRead('np');
  if(!body.category){ setEditMsg('npMsg', 'เลือกหมวดสินค้าก่อนสร้างสินค้า', false); return; }
  if(!body.descr){ setEditMsg('npMsg', 'กรอกชื่อสินค้า', false); return; }
  if(!body.vendor) body.vendor = state.vendor.acctno;
  const seen = new Set([normPartNo(body.pcode), normPartNo(body.mcode)].filter(Boolean));
  for(const x of body.extra_numbers){
    const k = normPartNo(x);
    if(seen.has(k)){ el('npMore').open = true; setEditMsg('npMsg', 'เบอร์ซ้ำในรหัสสินค้าเดียวกัน: ' + x, false); return; }
    seen.add(k);
  }
  const btn = el('npSave');
  btn.disabled = true;
  try{
    setEditMsg('npMsg', 'กำลังสร้าง…', true);
    const data = await api('/products/new', {method:'POST', body: JSON.stringify(body)});
    const p = data.product || {};
    const cost = Number(p.costlast || p.cost || body.cost || 0);
    /* straight onto the bill — no second search */
    addDraftLine(lineFromProduct({
      bcode: p.bcode, descr: p.descr || body.descr, brand: p.brand || body.brand, model: p.model || body.model,
      pcode: p.pcode || body.pcode, mcode: p.mcode || body.mcode, location1: p.location1 || body.location1,
      code1: p.code1 || body.code1, price1: p.price1 || body.price1 || null,
      ui: p.ui || body.ui, ui1: p.ui || body.ui, costlast: cost
    }, ['new_product']));
    closeNewProductDlg();
    setEditMsg('apMsg', 'สร้างรหัส ' + p.bcode + ' แล้ว — เพิ่มเข้าบิลเรียบร้อย', true);
    showBanner('สร้างรหัส ' + p.bcode + ' แล้ว — ใส่ในรายการรับเข้า');
  }catch(e){
    btn.disabled = false;
    setEditMsg('npMsg', e.message || 'สร้างไม่สำเร็จ', false);
  }
}

/* Same shape as PARTS9 จัดการสินค้า fill — kept here because product_form.py hosts create helpers only. */
function pfValuesForEdit(p){
  const pr = p.prices || {};
  const v = {
    bcode: p.bcode, category: (String(p.bcode || '').match(/^\d{2}/) || [''])[0], ui: p.ui1 || '',
    descr: p.descr, model: p.model, brand: p.brand, pcode: p.pcode, mcode: p.mcode,
    vendor: p.vendor, code1: p.code1, cost: CAN_SEE_COST ? p.costlast : '',
    size1: p.size1, size2: p.size2, size3: p.size3,
    price1: pr.PRICE1, location1: p.location1, qtymin: p.qtymin,
    remarks: p.remarks_text || '', extra_numbers: (p.extra_numbers || []).filter(Boolean),
  };
  for(let n = 2; n <= 5; n++) v['price'+n] = pr['PRICE'+n];
  return v;
}
function closeEditProductDlg(){
  if(el('editProductDlg').open) el('editProductDlg').close();
  state.editIdx = null;
  state.editProduct = null;
}
async function openEditProduct(idx){
  const ln = state.draftLines[idx];
  if(!ln || !ln.bcode){ showBanner('ไม่มีรหัสสินค้า', true); return; }
  state.editIdx = idx;
  setEditMsg('epMsg', 'กำลังโหลดข้อมูลสินค้า…', true);
  el('epHost').innerHTML = '';
  el('btnSaveProduct').disabled = true;
  if(!el('editProductDlg').open) el('editProductDlg').showModal();
  try{
    const d = await apiJson(PF_PRODUCT_URL + encodeURIComponent(ln.bcode) + '?site=hq');
    if(!d.product) throw new Error('ไม่พบสินค้า ' + ln.bcode + ' ใน HQ');
    const p = d.product;
    state.editProduct = p;
    el('epHost').innerHTML = productFormHtml('ep', {mode:'edit'});
    wireProductForm('ep', 'epMsg');
    pfFill('ep', pfValuesForEdit(p));
    const copyNew = $('epCopyToNew');
    if(copyNew) copyNew.onclick = ()=>{
      closeEditProductDlg();
      openNewProductDlg({copyFrom: ln.bcode});
    };
    el('btnSaveProduct').disabled = false;
    setEditMsg('epMsg', '');
  }catch(e){
    setEditMsg('epMsg', e.message || 'โหลดข้อมูลไม่สำเร็จ', false);
  }
}

async function saveEditProduct(){
  const idx = state.editIdx;
  const ln = state.draftLines[idx];
  const p = state.editProduct;
  if(ln == null || !p){ closeEditProductDlg(); return; }
  const bcode = ln.bcode;
  /* Diff-only body — same save rules as PARTS9 จัดการสินค้า. Never rewrite bill qty/price/discount. */
  const body = {site: 'hq'};
  const orig = pfValuesForEdit(p);
  const same = (a, b) => String(a == null ? '' : a).trim() === String(b == null ? '' : b).trim();
  [['descr','Descr'],['pcode','Pcode'],['mcode','Mcode'],['brand','Brand'],['model','Model'],
   ['location1','Loc'],['code1','Code1']].forEach(([k, f])=>{
    const v = pfVal('ep', f);
    if(!same(v, orig[k])) body[k] = v;
  });
  Object.assign(body, pfChangedSizes('ep'));
  for(let n = 1; n <= 5; n++){
    const raw = pfVal('ep', 'Price'+n);
    const had = orig['price'+n];
    const hadVal = had != null && had !== '';
    if(raw !== ''){ if(!hadVal || Number(raw) !== Number(had)) body['price'+n] = Number(raw); }
    else if(hadVal && n > 1) body['price'+n] = null;
  }
  const remarks = (($('epRemarks')||{}).value || '').trim();
  if(remarks !== String(p.remarks_text || '').trim()) body.remarks = remarks;
  const extras = pfExtras('ep');
  const norms = [normPartNo(pfVal('ep', 'Pcode')), normPartNo(pfVal('ep', 'Mcode'))].filter(Boolean);
  const seen = new Set(norms);
  for(const x of extras){
    const k = normPartNo(x);
    if(seen.has(k)){ $('epMore').open = true; setEditMsg('epMsg', 'เบอร์ซ้ำในรหัสสินค้าเดียวกัน: ' + x, false); return; }
    seen.add(k);
  }
  if(JSON.stringify(extras) !== JSON.stringify((p.extra_numbers || []).filter(Boolean))) body.extra_numbers = extras;
  if(CAN_SEE_COST && pfVal('ep', 'Cost') !== '' && Number(pfVal('ep', 'Cost')) !== Number(p.costlast || 0)) body.cost = Number(pfVal('ep', 'Cost'));
  const newL = pfReadL('ep');
  const oldL = orig.qtymin != null && orig.qtymin !== '' ? Number(orig.qtymin) : 0;
  const lChanged = Number(newL) !== Number(oldL);
  if(Object.keys(body).length === 1 && !lChanged){
    setEditMsg('epMsg', 'ยังไม่ได้แก้ข้อมูลช่องใด', false);
    return;
  }
  const btn = el('btnSaveProduct');
  btn.disabled = true;
  setEditMsg('epMsg', 'กำลังบันทึก…', true);
  try{
    if(Object.keys(body).length > 1){
      await api('/products/' + encodeURIComponent(bcode), {
        method:'PUT', body: JSON.stringify(body)
      });
    }
    if(lChanged){
      await api('/products/' + encodeURIComponent(bcode) + '/qtymin', {
        method:'POST', body: JSON.stringify({site:'hq', qtymin: Number(newL)})
      });
    }
    /* Refresh catalog display fields only — leave bill qty / bill_price / disc / totals alone.
       Do not touch po_cost (auto bill-price hint) so keyed amounts stay put. */
    if(body.descr != null) ln.descr = body.descr;
    if(body.brand != null) ln.brand = body.brand;
    if(body.model != null) ln.model = body.model;
    if(body.pcode != null) ln.pcode = body.pcode;
    if(body.mcode != null) ln.mcode = body.mcode;
    if(body.location1 != null) ln.location1 = body.location1;
    if(body.code1 != null) ln.code1 = body.code1;
    if(body.price1 != null) ln.price1 = Number(body.price1);
    closeEditProductDlg();
    renderDraft();
    showBanner('อัปเดต ' + bcode + ' ในระบบแล้ว — กลับมาคีย์บิลต่อได้');
  }catch(e){
    btn.disabled = false;
    setEditMsg('epMsg', e.message || 'บันทึกไม่สำเร็จ', false);
  }
}

function openDraft(){
  state.recvStep = 3;
  if(state.selectedPos.size || state.draftLines.some(ln => ln.iclow_id && !ln.manual)){
    state.poPulled = true;
  }else if(state.draftLines.length){
    state.poPulled = true; /* สินค้านอก PO — ย่อขั้นเลือก PO เป็นสรุป */
  }
  syncRecvSteps();
  el('draftResult').textContent = '';
  el('draftErr').hidden = true;
  if(!el('receiveDate').value) el('receiveDate').value = todayDmy();
  syncDocType();
  renderDraft();
}

function qtyDiff(ln){
  const bill = Number(ln.bill_qty != null ? ln.bill_qty : ln.qty || 0);
  const recv = Number(ln.received_qty != null ? ln.received_qty : bill);
  return Math.round((bill - recv) * 10000) / 10000;
}
function hasVariance(ln){
  return Math.abs(qtyDiff(ln)) > 0.0001;
}
function varianceSelect(ln, idx){
  if(!hasVariance(ln) || ln.status === 'hold') return '<span class="meta">—</span>';
  const v = ln.variance_action || '';
  return `<select data-var="${idx}" style="min-width:8.5rem;font-size:12px">
    <option value="">เลือก…</option>
    <option value="credit_note" ${v==='credit_note'?'selected':''}>ทำใบลดหนี้</option>
    <option value="wait_rest" ${v==='wait_rest'?'selected':''}>รอของตามมา</option>
    <option value="change_product" ${v==='change_product'?'selected':''}>เปลี่ยนสินค้า</option>
  </select>`;
}

function numVal(raw){
  const n = Number(String(raw||'').replace(/,/g,'').trim());
  return Number.isFinite(n) ? n : 0;
}

function refreshVarianceCell(idx){
  const ln = state.draftLines[idx];
  if(!ln) return;
  const cell = document.querySelector(`[data-vardiff="${idx}"]`);
  if(!cell) return;
  const diff = qtyDiff(ln);
  cell.innerHTML = `${hasVariance(ln)?('<span class="chip mismatch">'+(diff>0?'ขาด ':'เกิน ')+Math.abs(diff)+'</span>'):'—'}<div style="margin-top:4px">${varianceSelect(ln, idx)}</div>`;
  const sel = cell.querySelector('select[data-var]');
  if(sel){
    sel.addEventListener('change', ()=>{
      const v = sel.value || null;
      ln.variance_action = v;
      if(v === 'change_product'){
        ln.status = 'hold';
        ln.hold_reason = 'เปลี่ยนสินค้า';
      } else if(ln.status === 'hold' && ln.hold_reason === 'เปลี่ยนสินค้า'){
        ln.status = 'ok';
        ln.hold_reason = null;
      }
      renderDraft();
    });
  }
}

function fmtPrice(n){
  if(n == null || n === '' || !Number.isFinite(Number(n))) return '';
  return String(Math.round(Number(n)*10000)/10000);
}
function fmtMoneyIn(n){
  if(n == null || n === '' || !Number.isFinite(Number(n))) return '';
  return Number(n).toFixed(2);
}
function rawNum(raw){
  const t = String(raw ?? '').replace(/,/g,'').trim();
  if(t === '') return null;
  const n = Number(t);
  return Number.isFinite(n) ? n : null;
}
const STATUS_LABEL = {ok:'ครบ'};

/* ราคา/หน่วย เริ่มต้น = ทุนล่าสุด (ทุนหลังหักส่วนลดแล้ว, ไม่รวม VAT) ปรับตามรูปแบบ VAT ของบิล:
   บิลรวม VAT → ทุน × 1.07 ; แยก VAT / Non-VAT → ทุนตรง ๆ ไม่ดึงส่วนลดเดิมมาหักซ้ำ
   หน่วยใหญ่ (MTP>1) คูณอัตราแปลงให้เป็นราคาต่อหน่วยที่เลือก
   เติมเฉพาะช่องที่พนักงานยังไม่ได้กรอก (price_auto) — แก้ราคา/ยอดแล้วจะไม่ถูกเขียนทับ */
function autoPriceFor(cost, mtp){
  const c = Number(cost || 0);
  if(!(c > 0)) return null;
  const factor = Number(mtp) > 1 ? Number(mtp) : 1;
  const f = vatModeValue() === 'inclusive' ? 1.07 : 1;
  return Math.round(c * factor * f * 10000) / 10000;
}
function applyAutoPrices(){
  state.draftLines.forEach(ln=>{
    ensureLinePack(ln);
    if(!ln.price_auto) return;
    if(ln.drv !== 'price' || ln.line_total != null){ ln.price_auto = false; return; }
    ln.bill_price = autoPriceFor(ln.po_cost, ln.mtp);
    if(ln.bill_price == null) ln.price_auto = false;
  });
}
function unitPickHtml(ln, idx){
  ensureLinePack(ln);
  const ui1 = String(ln.ui1 || ln.ui || '').trim();
  const ui2 = String(ln.ui2 || '').trim();
  const mtp2 = Number(ln.mtp2);
  const current = String(ln.ui || ui1 || '').trim();
  if(!ui1 || !ui2 || !(mtp2 > 1) || ui1 === ui2){
    return `<span>${esc(current || '—')}</span>`;
  }
  const smallOn = current === ui1 || !current ? ' on' : '';
  const largeOn = current === ui2 ? ' on' : '';
  const stockHint = Number(ln.mtp) > 1
    ? `<span class="unit-stock">= ${(Number(ln.received_qty||ln.bill_qty||0) * Number(ln.mtp)).toLocaleString('th-TH')}${ui1 ? ' ' + esc(ui1) : ''}</span>`
    : '';
  return `<div class="unit-pick" role="group" aria-label="หน่วย ${esc(ln.bcode || '')}">
    <button type="button" class="unit${smallOn}" data-unit="${idx}" data-u="${esc(ui1)}">${esc(ui1)}</button>
    <button type="button" class="unit${largeOn}" data-unit="${idx}" data-u="${esc(ui2)}">${esc(ui2)} ×${esc(String(mtp2))}</button>
  </div>${stockHint}`;
}
function setLineUnit(idx, ui){
  const ln = state.draftLines[idx];
  if(!ln) return;
  ensureLinePack(ln);
  const next = String(ui || '').trim();
  if(!next || next === String(ln.ui || '').trim()) return;
  const oldMtp = Number(ln.mtp) > 0 ? Number(ln.mtp) : 1;
  const newMtp = mtpForUi(ln, next);
  if(!(newMtp > 0) || newMtp === oldMtp && next === ln.ui) return;
  /* Keep primary stock constant when switching หน่วย ↔ ลัง. */
  const scale = oldMtp / newMtp;
  const convert = (v)=>{
    const n = Number(v);
    if(!Number.isFinite(n)) return v;
    const x = n * scale;
    return Math.abs(x - Math.round(x)) < 1e-9 ? Math.round(x) : Math.round(x * 10000) / 10000;
  };
  ln.ui = next;
  ln.mtp = newMtp;
  ln.bill_qty = convert(ln.bill_qty);
  ln.received_qty = convert(ln.received_qty);
  ln.qty = ln.bill_qty;
  if(ln.open_qty != null) ln.open_qty = convert(ln.open_qty);
  if(ln.free_qty) ln.free_qty = convert(ln.free_qty);
  if(ln.drv === 'price' && ln.bill_price != null){
    ln.bill_price = Math.round(Number(ln.bill_price) * (newMtp / oldMtp) * 10000) / 10000;
    ln.price_auto = false;
  }
  ln.verified = true;
  if(ln.status === 'mismatch') ln.status = 'ok';
  state.acceptRounding = false;
  renderDraft();
  userChanged();
}
function vatBasisChanged(){
  syncDocType();
  applyAutoPrices();
  if(!el('draftPanel').hidden) renderDraft(); else userChanged();
}

function renderDraft(){
  applyAutoPrices();
  const body = el('draftLines');
  body.innerHTML = '';
  const filter = state.lineFilter || 'all';
  state.draftLines.forEach((ln, idx)=>{
    if(ln.bill_qty == null) ln.bill_qty = Number(ln.qty||0);
    if(ln.received_qty == null) ln.received_qty = Number(ln.bill_qty||0);
    if(!ln.drv) ln.drv = 'price';
    if(!ln.disc_type) ln.disc_type = 'pct';
    if(ln.disc_value == null) ln.disc_value = 0;
    if(ln.po_seq == null) ln.po_seq = idx + 1;
    if(filter !== 'all' && lineReviewKind(ln) !== filter) return;
    const tr = document.createElement('tr');
    const st = ln.status || 'ok';
    const selected = isSelected(ln);
    const verified = isVerified(ln);
    tr.className = [
      !selected ? 'line-skip' : '',
      selected && verified ? 'line-verified' : '',
      st === 'hold' ? 'line-hold' : '',
    ].filter(Boolean).join(' ');
    const bits = productBits(ln);
    const c = ln._c || {};
    const priceVal = ln.drv === 'price' ? fmtPrice(ln.bill_price) : (ln.line_total == null ? '' : fmtPrice(c.bill_price));
    const totalVal = ln.drv === 'total' ? fmtMoneyIn(ln.line_total) : (ln.bill_price == null ? '' : fmtMoneyIn(c.line_total));
    const ph = ln.po_cost ? ((ln.po_docno ? 'PO ' : 'ทุนล่าสุด ') + fmtPrice(ln.po_cost)) : '';
    tr.innerHTML = `<td><input type="checkbox" data-sel="${idx}" ${selected?'checked':''} title="ติ๊กออก = ไม่มีในบิลนี้ (ยังค้างรับใน PO)" aria-label="เลือกรับ ${esc(ln.bcode||'')}"/></td>
      <td class="num line-seq">${esc(ln.po_seq)}</td>
      <td><button type="button" class="btn-verify ${verified?'on':''}" data-verify="${idx}" ${!selected?'disabled':''} title="${verified?'ยกเลิกยืนยันตรวจ':'ยืนยันตรวจรายการ (ใช้ได้แม้ไม่แก้ค่า)'}" aria-label="ยืนยันตรวจ ${esc(ln.bcode||'')}">✓</button></td>
      <td>
        <div style="display:flex;gap:8px;align-items:flex-start">
          ${thumbHtml(ln)}
          <div><strong>${esc(ln.bcode||'')}</strong>${ln.open_qty!=null?' · ค้าง '+ln.open_qty:''}${hqOhBit(ln)}
            <div class="meta">${esc(ln.po_docno||'')}${ln.po_vendor && state.vendor && String(ln.po_vendor).toUpperCase() !== String(state.vendor.acctno||'').toUpperCase() ? ' · PO จาก ' + esc(ln.po_vendor) : ''}${ln.flags&&ln.flags.includes('new_product')?' · สินค้าใหม่':''}${ln.promo?' · แถม/ราคาพิเศษ':''}</div>
          </div>
        </div>
      </td>
      <td>${esc(ln.descr||'')}${bits?`<div class="meta">${esc(bits)}</div>`:''}
        <div style="margin-top:4px"><button type="button" class="linkish" data-edit="${idx}">จัดการสินค้า</button></div>
      </td>
      <td class="num"><input data-k="bill_qty" data-i="${idx}" type="text" inputmode="decimal" value="${ln.bill_qty}"/></td>
      <td class="num"><input data-k="received_qty" data-i="${idx}" type="text" inputmode="decimal" value="${ln.received_qty}"/></td>
      <td>${unitPickHtml(ln, idx)}</td>
      <td class="num"><input data-k="bill_price" data-i="${idx}" type="text" inputmode="decimal" placeholder="${esc(ph)}" value="${priceVal}"/></td>
      <td class="num"><input data-k="disc_value" data-i="${idx}" type="text" inputmode="decimal" style="width:5rem" title="ส่วนลดหลายขั้น เช่น 1+0.50 หรือ 10+5+2 (เลือก %)" value="${esc(String(ln.disc_value||0))}"/>
        <select data-k="disc_type" data-i="${idx}" style="padding:6px 4px;border-radius:8px"><option value="baht" ${ln.disc_type==='baht'?'selected':''}>฿</option><option value="pct" ${ln.disc_type==='pct'?'selected':''}>%</option></select></td>
      <td class="num"><input data-k="line_total" data-i="${idx}" type="text" inputmode="decimal" value="${totalVal}"/></td>
      <td class="num" data-ucost="${idx}">—</td>
      <td data-vardiff="${idx}"></td>
      <td><span class="chip ${st}">${esc(STATUS_LABEL[st]||st)}</span></td>
      <td>
        <button type="button" class="ghost" data-promo="${idx}" title="เพิ่มสินค้าเดิมอีกบรรทัด ราคา 0 (ของแถม) หรือใส่ราคาพิเศษ — ไม่ผูก PO และไม่เปลี่ยนทุนสินค้า">+ แถม/ราคาพิเศษ</button>
        <button type="button" class="ghost" data-hold="${idx}">${st==='hold'?'ปลดพัก':'พัก'}</button>
        <button type="button" class="ghost" data-skip="${idx}" title="${state.amendId ? 'นำรายการออกจากบิล (คืนสต็อก/คืนค้างรับ PO)' : 'ไม่รับรอบนี้ คงค้างรับ'}">${state.amendId ? 'ลบรายการ' : 'ไม่รับ'}</button>
      </td>`;
    body.appendChild(tr);
    refreshVarianceCell(idx);
  });
  const REVIEW_KEYS = new Set(['bill_qty','received_qty','bill_price','line_total','disc_value','disc_type']);
  const onEdit = (inp)=>{
    const i = Number(inp.dataset.i); const k = inp.dataset.k;
    const ln = state.draftLines[i];
    if(k === 'bill_price'){ ln.bill_price = rawNum(inp.value); ln.drv = 'price'; ln.price_auto = false; }
    else if(k === 'line_total'){ ln.line_total = rawNum(inp.value); ln.drv = 'total'; ln.price_auto = false; }
    else if(k === 'disc_type'){ ln.disc_type = inp.value; }
    else if(k === 'disc_value'){ const t = String(inp.value||'').trim(); ln.disc_value = t.includes('+') ? t : Math.max(0, numVal(t)); }  /* "1+0.50" = หลายขั้น เก็บตามที่กรอก */
    else{
      ln[k] = numVal(inp.value);
      ln.qty = Number(ln.bill_qty||0);
      if(!hasVariance(ln)) ln.variance_action = null;
      refreshVarianceCell(i);
      /* pack unit: refresh "= N <UI1>" hint under the picker (UI1 from PARTS9 only) */
      if((k === 'bill_qty' || k === 'received_qty') && Number(ln.mtp) > 1){
        const hint = inp.closest('tr') && inp.closest('tr').querySelector('.unit-stock');
        if(hint){
          const ui1 = String(ln.ui1 || '').trim();
          hint.textContent = '= ' + (Number(ln.received_qty||ln.bill_qty||0) * Number(ln.mtp)).toLocaleString('th-TH') + (ui1 ? ' ' + ui1 : '');
        }
      }
    }
    if(REVIEW_KEYS.has(k)) ln.verified = true;
    if(ln.status==='mismatch') ln.status='ok';
    /* pending/skip filters must drop the row once review kind changes */
    if(REVIEW_KEYS.has(k) && state.lineFilter && state.lineFilter !== 'all' && state.lineFilter !== 'verified'){
      syncSelectAll();
      userChanged();
      renderDraft();
      return;
    }
    const row = inp.closest('tr');
    if(row && isSelected(ln) && isVerified(ln)){
      row.classList.add('line-verified');
      const vb = row.querySelector('button[data-verify]');
      if(vb) vb.classList.add('on');
    }
    syncSelectAll();
    userChanged();
  };
  body.querySelectorAll('input[data-k]').forEach(inp=> inp.addEventListener('input', ()=> onEdit(inp)));
  body.querySelectorAll('select[data-k]').forEach(sel=> sel.addEventListener('change', ()=> onEdit(sel)));
  body.querySelectorAll('button[data-unit]').forEach(btn=>{
    btn.addEventListener('click', ()=> setLineUnit(Number(btn.dataset.unit), btn.dataset.u));
  });
  body.querySelectorAll('input[data-sel]').forEach(cb=>{
    cb.addEventListener('change', ()=>{
      state.draftLines[Number(cb.dataset.sel)].selected = cb.checked;
      state.acceptRounding = false;
      syncSelectAll();
      renderDraft();
    });
  });
  body.querySelectorAll('button[data-verify]').forEach(btn=>{
    btn.addEventListener('click', ()=>{
      const i = Number(btn.dataset.verify);
      const ln = state.draftLines[i];
      if(!isSelected(ln)) return;
      ln.verified = !isVerified(ln);
      state.acceptRounding = false;
      renderDraft();
    });
  });
  syncSelectAll();
  body.querySelectorAll('button[data-promo]').forEach(btn=>{
    btn.addEventListener('click', ()=> addPromoLine(Number(btn.dataset.promo)));
  });
  body.querySelectorAll('button[data-hold]').forEach(btn=>{
    btn.addEventListener('click', ()=>{
      const i = Number(btn.dataset.hold);
      state.draftLines[i].status = state.draftLines[i].status === 'hold' ? 'ok' : 'hold';
      state.acceptRounding = false;
      renderDraft();
    });
  });
  body.querySelectorAll('button[data-skip]').forEach(btn=>{
    btn.addEventListener('click', ()=>{
      const i = Number(btn.dataset.skip);
      state.draftLines.splice(i, 1);
      assignPoSeq();
      state.acceptRounding = false;
      renderDraft();
    });
  });
  body.querySelectorAll('button[data-edit]').forEach(btn=>{
    btn.addEventListener('click', ()=> openEditProduct(Number(btn.dataset.edit)));
  });
  body.querySelectorAll('button[data-photo]').forEach(btn=>{
    btn.addEventListener('click', (e)=>{ e.preventDefault(); openPhoto(btn.dataset.photo); });
  });
  recompute();
}

/* ---- money: every figure comes from POST /api/calc (src/hq_receive/calc.py),
   the same engine that saves and posts the receipt ---- */
let calcSeq = 0;
let calcTimer = null;
let lastCalc = null;

function userChanged(){
  state.acceptRounding = false;
  recompute();
}
function apiLine(ln){
  const {_c, ...rest} = ln;
  const byTotal = ln.drv === 'total';
  return {
    ...rest,
    cost: 0, discount: 0, amount: 0,
    entry_mode: byTotal ? 'total' : 'price',
    bill_price: byTotal ? null : Number(ln.bill_price || 0),
    line_total: byTotal ? Number(ln.line_total || 0) : null,
    line_discount_type: ln.disc_type || 'baht',
    line_discount_value: typeof ln.disc_value === 'string' ? ln.disc_value : Number(ln.disc_value || 0),
  };
}
/* ส่วนลดท้ายบิลหลายขั้น: ช่องแรก (billDiscount) + แถวที่เพิ่มด้วยปุ่ม; แต่ละขั้นคิดจากยอดหลังหักขั้นก่อน */
function discountChain(){
  const first = {type: el('billDiscType').value, value: Math.max(0, numVal(el('billDiscount').value))};
  const rows = [...document.querySelectorAll('#extraDiscounts .xdisc')].map(r => ({
    type: r.querySelector('select').value,
    value: Math.max(0, numVal(r.querySelector('input').value)),
  }));
  return rows.length ? [first, ...rows] : [];
}
function addDiscountRow(type, value){
  const row = document.createElement('div');
  row.className = 'xdisc';
  row.style.cssText = 'display:flex;gap:6px;align-items:center';
  row.innerHTML = `<input type="text" inputmode="decimal" value="${value||0}" style="width:6.5rem;text-align:right"/>
    <select><option value="baht">บาท</option><option value="pct">%</option></select>
    <button type="button" class="ghost" style="padding:4px 8px" title="ลบส่วนลดขั้นนี้">✕</button>`;
  row.querySelector('select').value = type === 'pct' ? 'pct' : 'baht';
  row.querySelector('input').addEventListener('input', userChanged);
  row.querySelector('select').addEventListener('change', userChanged);
  row.querySelector('button').onclick = ()=>{ row.remove(); userChanged(); };
  el('extraDiscounts').appendChild(row);
  return row;
}
function headerBody(){
  const billNet = rawNum(el('billNet').value);
  return {
    doc_type: el('docType').value,
    vat_mode: vatModeValue(),
    header_discount_type: el('billDiscType').value,
    header_discount_value: Math.max(0, numVal(el('billDiscount').value)),
    header_discounts: discountChain(),
    bill_net: billNet,
    accept_rounding: !!state.acceptRounding,
  };
}
/* ติ๊กเลือกรายการที่มากับบิลนี้ — รายการที่ไม่เลือกไม่ถูกคำนวณ/บันทึก/ตัดสต็อก และยังค้างรับใน PO */
function isSelected(ln){ return ln.selected !== false; }
function isVerified(ln){ return ln.verified === true; }
/* review kind is independent of hold: skip = ไม่เลือกรับ, verified/pending only when selected */
function lineReviewKind(ln){
  if(!isSelected(ln)) return 'skip';
  return isVerified(ln) ? 'verified' : 'pending';
}
function lineReviewCounts(){
  const n = state.draftLines.length;
  let verified = 0, pending = 0, skip = 0;
  state.draftLines.forEach(ln=>{
    const k = lineReviewKind(ln);
    if(k === 'verified') verified++;
    else if(k === 'pending') pending++;
    else skip++;
  });
  return {all: n, verified, pending, skip};
}
function selectedLines(){ return state.draftLines.filter(isSelected); }
function unverifiedSelected(){ return selectedLines().filter(ln => !isVerified(ln)); }
function syncSelectAll(){
  const all = el('selAll');
  if(!all) return;
  const counts = lineReviewCounts();
  const n = counts.all;
  const k = selectedLines().length;
  all.checked = n > 0 && k === n;
  all.indeterminate = k > 0 && k < n;
  const s = el('selSummary');
  if(s){
    s.textContent = n
      ? `ทั้งหมด ${counts.all} · ตรวจแล้ว ${counts.verified} · ยังไม่ตรวจ ${counts.pending} · ไม่รับรอบนี้ ${counts.skip} — รายการที่ไม่ติ๊กยังค้างรับใน PO`
      : '';
  }
  const filt = el('lineFilter');
  if(filt){
    filt.querySelectorAll('[data-n]').forEach(span=>{
      const key = span.getAttribute('data-n');
      span.textContent = String(counts[key] != null ? counts[key] : 0);
    });
    filt.querySelectorAll('button[data-lf]').forEach(btn=>{
      btn.classList.toggle('on', btn.dataset.lf === (state.lineFilter || 'all'));
    });
  }
}
function unpricedLines(){
  return selectedLines().filter(ln => ln.status !== 'hold' && Number(ln.bill_qty||0) > 0 &&
    (ln.drv === 'total' ? ln.line_total == null : ln.bill_price == null));
}
function refreshLocal(){
  let needVariance = false;
  state.draftLines.forEach((ln, idx)=>{
    if(isSelected(ln) && ln.status !== 'hold' && hasVariance(ln) && !ln.variance_action) needVariance = true;
  });
  const hint = el('varianceHint');
  if(hint){ hint.hidden = !needVariance && !selectedLines().some(ln => ln.status!=='hold' && hasVariance(ln)); }
}
function warnUnverifiedLines(){
  const pending = unverifiedSelected();
  if(!pending.length) return true;
  const sample = pending.slice(0, 8).map(ln => (ln.po_seq != null ? ln.po_seq + '. ' : '') + (ln.bcode || '')).join(', ');
  const more = pending.length > 8 ? ' …' : '';
  return window.confirm(
    `ยังมี ${pending.length} รายการที่เลือกรับแต่ยังไม่ได้ตรวจสอบ\n${sample}${more}\n\nต้องการดำเนินการต่อหรือไม่?`
  );
}
function recompute(){
  refreshLocal();
  clearTimeout(calcTimer);
  calcTimer = setTimeout(()=> runCalc().catch(e=> showCalcError(e)), 150);
}
async function runCalc(){
  clearTimeout(calcTimer);
  syncDocType();
  const picked = selectedLines();
  if(!picked.length){
    applyCalc({lines:[], subtotal_bill:0, discount_bill:0, beforetax:0, vat:0, net:0, net_adjust:0,
      bill_net: rawNum(el('billNet').value), bill_net_diff:null, max_net_adjust:1.0});
    return lastCalc;
  }
  const seq = ++calcSeq;
  const res = await api('/calc', {method:'POST', body: JSON.stringify({
    ...headerBody(), lines: picked.map(apiLine)})});
  if(seq !== calcSeq) return lastCalc;
  res._picked = picked;   /* calc lines follow the selected subset, not the full table */
  applyCalc(res);
  return res;
}
function showCalcError(e){
  lastCalc = null;
  el('netCheck').className = 'note bad';
  el('netCheck').textContent = 'คำนวณยอดไม่สำเร็จ: ' + (e.message || e);
}
function setIfIdle(inp, val){
  if(inp && document.activeElement !== inp) inp.value = val;
}
function applyCalc(res){
  lastCalc = res;
  (res.lines||[]).forEach((cl, k)=>{
    const ln = (res._picked || state.draftLines)[k];
    const idx = state.draftLines.indexOf(ln);
    if(!ln || idx < 0 || !cl || cl.line_total == null) return;
    ln._c = cl;
    const uc = document.querySelector(`[data-ucost="${idx}"]`);
    if(uc) uc.textContent = ln.status === 'hold' ? '—'
      : Number(cl.unit_cost_4dp||0).toLocaleString('th-TH',{minimumFractionDigits:2,maximumFractionDigits:4});
    if(ln.drv === 'price'){
      setIfIdle(document.querySelector(`input[data-k="line_total"][data-i="${idx}"]`),
        ln.bill_price == null ? '' : fmtMoneyIn(cl.line_total));
    }else{
      setIfIdle(document.querySelector(`input[data-k="bill_price"][data-i="${idx}"]`),
        ln.line_total == null ? '' : fmtPrice(cl.bill_price));
    }
  });
  const nonVat = res.vat_mode === 'non_vat' || el('docType').value === 'non_vat';
  el('sumSub').textContent = money(res.subtotal_bill);
  el('sumDisc').textContent = money(res.discount_bill);
  const steps = res.discount_steps || [];
  el('discLabel').textContent = steps.length > 1
    ? 'ส่วนลดรวม (' + steps.map(x => money(x)).join(' + ') + ')' : 'ส่วนลด';
  el('sumBase').textContent = money(res.beforetax);
  el('sumVat').textContent = nonVat ? '—' : money(res.vat);
  el('sumNet').textContent = money(res.net);
  el('topNet').textContent = money(res.net);
  const adj = Number(res.net_adjust||0);
  el('adjRow').hidden = !adj;
  el('sumAdj').textContent = (adj > 0 ? '+' : '') + adj.toFixed(2);
  renderNetCheck(res);
}
function netState(res){
  /* ok | empty | rounding | mismatch */
  if(!res || res.bill_net == null) return {kind:'empty'};
  const diff = Number(res.bill_net_diff);
  if(Math.abs(diff) < 0.005) return {kind:'ok', diff:0};
  const max = Number(res.max_net_adjust || 1.0);
  return {kind: Math.abs(diff) <= max + 1e-9 ? 'rounding' : 'mismatch', diff};
}
function renderNetCheck(res){
  const box = el('netCheck');
  const chip = el('topNetChip');
  const acc = el('btnAcceptRounding');
  const ns = netState(res);
  acc.hidden = ns.kind !== 'rounding';
  let cls = 'note', msg = '', chipTxt = '', chipCls = 'chip hold';
  const adj = Number((res||{}).net_adjust||0);
  if(ns.kind === 'empty'){
    msg = 'กรอกยอดสุทธิตามบิลบริษัท เพื่อเทียบกับยอดที่ระบบคำนวณก่อนยืนยันรับเข้า';
    chipTxt = 'รอกรอกยอดตามบิล';
  }else if(ns.kind === 'ok'){
    cls = 'note ok';
    msg = adj ? `ตรงกับบิลบริษัท · ปรับเศษสตางค์ ${adj>0?'+':''}${adj.toFixed(2)} แล้ว` : 'ยอดตรงกับบิลบริษัท';
    chipTxt = 'ตรงกับบิล'; chipCls = 'chip ok';
  }else{
    cls = 'note bad';
    const d = ns.diff;
    msg = `ยอดไม่ตรงกับบิลบริษัท · ระบบ ${money(res.net)} · บิล ${money(res.bill_net)} · ต่าง ${d>0?'+':''}${d.toFixed(2)} — ยืนยันรับเข้าไม่ได้`;
    if(ns.kind === 'rounding') msg += ' · ต่างไม่เกินเศษสตางค์ กด "ปรับเศษสตางค์ตามบิล" หากเป็นการปัดของบิล';
    else msg += ' · ตรวจราคา จำนวน ส่วนลด และประเภท VAT';
    chipTxt = 'ยอดไม่ตรง'; chipCls = 'chip mismatch';
    if(ns.kind === 'rounding') acc.textContent = `ปรับเศษสตางค์ตามบิล (${d>0?'+':''}${d.toFixed(2)})`;
  }
  box.className = cls;
  box.textContent = msg;
  chip.className = chipCls;
  chip.textContent = chipTxt;
}

function draftPayload(){
  const billIso = dmyToIso(el('vendorBillDate').value);
  if(billIso === undefined) throw new Error('วันที่บิลไม่ถูกต้อง — ใช้รูปแบบ DD/MM/YYYY');
  const recvIso = dmyToIso(el('receiveDate').value);
  if(recvIso === undefined) throw new Error('วันที่รับไม่ถูกต้อง — ใช้รูปแบบ DD/MM/YYYY');
  return {
    vendor_acctno: state.vendor.acctno,
    vendor_name: state.vendor.name || state.vendor.acctno,
    vendor_billno: setVendorBillno(el('vendorBillno').value),
    vendor_bill_date: billIso,
    receive_date: recvIso,
    pay_method: el('payMethod').value,
    receiver: USER,
    ...headerBody(),
    extraction_id: state.extractionId,
    lines: selectedLines().map(apiLine),
  };
}

async function saveDraft(opts){
  el('draftErr').hidden = true;
  clearVendorBillFieldErrors();
  /* confirm/amend already warned in validateBillForPost — skip the second dialog */
  if(!(opts && opts.skipVerifyWarn) && !warnUnverifiedLines()) return null;
  try{
    const body = draftPayload();
    let data;
    if(state.receiptId) data = await api('/receipts/' + state.receiptId, {method:'PUT', body: JSON.stringify(body)});
    else { data = await api('/receipts', {method:'POST', body: JSON.stringify(body)}); state.receiptId = data.receipt_id; }
    el('draftResult').textContent = 'บันทึกร่างแล้ว · ' + (data.short_id || data.receipt_id);
    return data;
  }catch(e){ el('draftErr').hidden=false; el('draftErr').textContent=e.message||String(e); return null; }
}

function draftError(msg){
  el('draftErr').hidden = false;
  el('draftErr').textContent = msg;
}

function clearVendorBillFieldErrors(){
  ['vendorBillno','vendorBillDate'].forEach(id=>{
    const inp = el(id);
    if(inp) inp.classList.remove('field-invalid');
  });
  ['vendorBillnoErr','vendorBillDateErr'].forEach(id=>{
    const box = el(id);
    if(!box) return;
    box.hidden = true;
    box.textContent = '';
  });
}
function setVendorBillFieldError(inputId, errId, msg){
  const inp = el(inputId);
  const box = el(errId);
  if(inp) inp.classList.add('field-invalid');
  if(box){ box.hidden = false; box.textContent = msg; }
}
/* บังคับเลขที่บิล/วันที่บิลก่อนยืนยัน (ร่างยังว่างได้) — delivery_note ใช้เลข/วันที่ใบส่งของช่องเดิม */
function validateVendorBillHeader(){
  clearVendorBillFieldErrors();
  const billno = setVendorBillno(el('vendorBillno').value);
  const billIso = dmyToIso(el('vendorBillDate').value);
  const pendingTax = el('docType').value === 'delivery_note';
  const noMsg = pendingTax ? 'กรุณากรอกเลขที่ใบส่งของ' : 'กรุณากรอกเลขที่บิลเจ้าหนี้';
  const dateMsg = pendingTax ? 'กรุณากรอกวันที่ใบส่งของ' : 'กรุณากรอกวันที่บิล';
  let first = null;
  if(!billno){
    setVendorBillFieldError('vendorBillno', 'vendorBillnoErr', noMsg);
    first = first || el('vendorBillno');
  }
  if(billIso === null){
    setVendorBillFieldError('vendorBillDate', 'vendorBillDateErr', dateMsg);
    first = first || el('vendorBillDate');
  }else if(billIso === undefined){
    setVendorBillFieldError('vendorBillDate', 'vendorBillDateErr', 'วันที่บิลไม่ถูกต้อง — ใช้รูปแบบ DD/MM/YYYY');
    first = first || el('vendorBillDate');
  }
  if(first){
    try{ first.scrollIntoView({behavior:'smooth', block:'center'}); }catch(_){}
    try{ first.focus(); }catch(_){}
    return false;
  }
  return true;
}

/* ตรวจก่อนยืนยัน/บันทึกการแก้ไข: รายการ ส่วนต่างจำนวน ราคา และยอดตรงบิลบริษัท — คืนค่า calc หรือ null */
async function validateBillForPost(){
  if(!validateVendorBillHeader()) return null;
  if(!selectedLines().length){ draftError('ยังไม่ได้เลือกรายการสินค้าที่รับเข้า — ติ๊กเลือกอย่างน้อย 1 รายการ'); return null; }
  if(!warnUnverifiedLines()) return null;
  const unresolved = selectedLines().filter(ln =>
    ln.status !== 'hold' && hasVariance(ln) && !ln.variance_action
  );
  if(unresolved.length){
    draftError('มีรายการที่จำนวนบิล≠รับจริง — เลือกทำใบลดหนี้ / รอของตามมา / เปลี่ยนสินค้าก่อนยืนยัน');
    return null;
  }
  const unpriced = unpricedLines();
  if(unpriced.length){
    draftError('ยังไม่ได้ใส่ราคา: ' + unpriced.map(ln => ln.bcode).join(', ') + ' — คีย์ราคา/หน่วยหรือยอดรวม (ใส่ 0 ถ้าไม่มีราคา) หรือพักรายการ');
    return null;
  }
  /* ยอดต้องตรงบิลบริษัทก่อนยืนยัน — คำนวณใหม่จาก server ทุกครั้ง */
  let calc;
  try{ calc = await runCalc(); }catch(e){ draftError('คำนวณยอดไม่สำเร็จ: ' + (e.message||e)); return null; }
  const ns = netState(calc);
  if(ns.kind === 'empty'){ draftError('กรอกยอดสุทธิตามบิลบริษัทก่อนยืนยันรับเข้า'); return null; }
  if(ns.kind !== 'ok'){
    draftError(`ยอดไม่ตรงกับบิลบริษัท (ระบบ ${money(calc.net)} · บิล ${money(calc.bill_net)}) — แก้ไขหรือปรับเศษสตางค์ก่อนยืนยัน`);
    return null;
  }
  return calc;
}

async function confirmDraft(){
  el('draftErr').hidden = true;
  const calc = await validateBillForPost();
  if(!calc) return;
  try{
    const saved = await saveDraft({skipVerifyWarn: true});
    if(!saved) return;
    if(Math.abs(Number(saved.net||0) - Number(calc.bill_net)) > 0.004){
      draftError(`ยอดที่บันทึก (${money(saved.net)}) ไม่ตรงกับบิล (${money(calc.bill_net)}) — ยกเลิกการยืนยัน`);
      return;
    }
    const data = await api('/receipts/' + state.receiptId + '/confirm', {method:'POST', body:'{}'});
    const w = data.write || {};
    const cn = data.credit_note || w.credit_note || {};
    let msg = w.dry_run
      ? 'Dry-run ผ่าน (ยังไม่เขียน PARTS9) — เปิด HQ_RECEIVE_PIMAS_WRITE_ENABLED เมื่อพร้อม'
      : ('รับเข้าแล้ว · บิล ' + (w.kcw_billno || w.pimas_billno));
    msg += ' · ยอดสุทธิ ' + money(calc.net);
    if(w.cn_billno || cn.cn_billno) msg += ' · ใบลดหนี้ ' + (w.cn_billno || cn.cn_billno);
    if((data.warnings||[]).length) msg += ' · ' + data.warnings.join(' · ');
    el('draftResult').textContent = msg;
    showBanner(msg, !!w.dry_run);
    state.pimasBillno = w.pimas_billno || null;
    const stickers = data.sticker_lines || selectedLines()
      .filter(ln => ln.status !== 'hold' && Number(ln.received_qty != null ? ln.received_qty : ln.qty) > 0)
      .map(ln => ({
        bcode: ln.bcode,
        qty: Math.max(0, Math.round(Number(ln.received_qty != null ? ln.received_qty : ln.qty)||0)),
        descr: ln.descr||'', selected:true
      }));
    state.stickerSource = (stickers||[]).filter(ln => Number(ln.qty)>0)
      .map(ln => ({...ln, selected: true, qty: Math.max(0, Math.round(Number(ln.qty)||0))}));
    state.stickerReceiptId = state.receiptId;
    state.stickerBillno = state.pimasBillno;
    /* ปุ่มไปพิมพ์บาร์โค้ดแสดงเมื่อรับเข้าสำเร็จ (dry-run ยังไม่ถือว่ารับเข้า) */
    el('btnToStickers').hidden = w.dry_run || state.stickerSource.length === 0;
    if(!w.dry_run){
      state.confirmed = true;
      el('btnConfirm').disabled = true;
      el('btnSaveDraft').disabled = true;
      el('btnCancelBill').disabled = true;
    }
    if(cn && (cn.status === 'awaiting_vendor_doc' || (w.credit_note||{}).is_vat)){
      /* keep receive panel; operator handles it in the รอจัดการ tab */
    }
  }catch(e){ draftError(e.message||String(e)); }
}

/* ---- แก้ไขบิลที่ยืนยันแล้ว: โหลดบิลเดิมกลับมาที่หน้าคีย์สินค้า แล้ว POST /receipts/{id}/amend ---- */
function syncAmendMode(){
  const on = !!state.amendId;
  el('amendBar').hidden = !on;
  ['btnConfirm','btnSaveDraft','btnCancelBill'].forEach(id=> el(id).hidden = on);
  el('btnAmend').hidden = !on;
  el('btnCancelAmend').hidden = !on;
  if(on){
    el('btnToStickers').hidden = true;
    state.recvStep = 3;
    state.poPulled = true;
  }
  syncRecvSteps();
}
function lineFromReceipt(r, ln){
  const hasInc = ln.entry_total_inc_vat != null, hasEx = ln.entry_total_ex_vat != null;
  const total = hasInc ? ln.entry_total_inc_vat : (hasEx ? ln.entry_total_ex_vat : null);
  const discText = ln.line_discount_text ? String(ln.line_discount_text) : '';
  const discValue = ln.line_discount_value != null ? ln.line_discount_value : (ln.discount || 0);
  const billQty = ln.bill_qty != null ? Number(ln.bill_qty) : Number(ln.qty||0);
  const pack = packFields(ln);
  const ui = String(ln.ui || pack.ui1 || '').trim();
  const mtp = Number(ln.mtp) > 0 ? Number(ln.mtp) : mtpForUi({...pack, ui}, ui);
  return {
    line_no: ln.line_no, iclow_id: ln.iclow_id || null, bcode: ln.bcode, descr: ln.descr || '',
    ui, ui1: pack.ui1, ui2: pack.ui2, mtp2: pack.mtp2, mtp,
    qtyoh2: ln.qtyoh2 != null && ln.qtyoh2 !== '' ? Number(ln.qtyoh2) : null,
    qty: billQty, bill_qty: billQty,
    received_qty: ln.received_qty != null ? Number(ln.received_qty) : billQty,
    free_qty: Number(ln.free_qty||0), quarantine_qty: Number(ln.quarantine_qty||0),
    po_close_remaining: !!ln.po_close_remaining, is_free_separate: !!ln.is_free_separate,
    variance_action: ln.variance_action || null,
    status: ln.status || 'ok', hold_reason: ln.hold_reason || null,
    po_docno: ln.po_docno || '', open_qty: null, po_cost: null, flags: [],
    cost: Number(ln.cost||0),
    drv: total != null ? 'total' : 'price',
    line_total: total != null ? Number(total) : null,
    bill_price: total != null ? null : Number(ln.cost||0),
    disc_type: String(ln.line_discount_type||'').toLowerCase().startsWith('p') ? 'pct' : 'baht',
    disc_value: discText || Number(discValue||0),
    selected: true, verified: true, po_seq: null,
  };
}
async function unlockThenEdit(receiptId){
  const reason = window.prompt('เหตุผลการปลดล็อกแก้ไขบิล (จำเป็น)', '') || '';
  if(!reason.trim()){ showBanner('ต้องระบุเหตุผลการปลดล็อก', true); return; }
  await api('/receipts/' + encodeURIComponent(receiptId) + '/unlock', {
    method:'POST', body: JSON.stringify({reason: reason.trim()}),
  });
  showBanner('ปลดล็อกแล้ว — กำลังเปิดหน้าคีย์เพื่อแก้ไข');
  await resumeEditing(receiptId);
}
/* The banner sits behind the open bill dialog: close it so the refusal is readable. */
function failFromHistoryDlg(err){
  el('historyDlg').close();
  showBanner(err.message||String(err), true);
}
/* Vendor bill number and date: no unlock; KBN, money, stock, receive date and payment stay. */
async function editVendorBillno(r){
  const old = String(r.vendor_billno || r.pimas_billno || '').trim();
  const raw = window.prompt('เลขที่บิลเจ้าหนี้ที่ถูกต้อง (เดิม ' + old + ')', old);
  if(raw == null) return;
  const next = normalizeVendorBillno(raw);
  if(!next) throw new Error('กรอกเลขที่บิลเจ้าหนี้');
  const oldDate = isoToDmy(r.vendor_bill_date);
  const rawDate = window.prompt('วันที่บิลเจ้าหนี้ วว/ดด/ปปปป (ไม่แก้ให้กดตกลง)', oldDate);
  if(rawDate == null) return;
  const iso = dmyToIso(rawDate);
  if(iso === undefined || iso === null) throw new Error('วันที่บิลเจ้าหนี้ไม่ถูกต้อง — ใช้รูปแบบ วว/ดด/ปปปป');
  const newDate = isoToDmy(iso) || oldDate;
  if(next === old && next === String(r.pimas_billno || '').trim() && newDate === oldDate){
    throw new Error('เลขที่บิลและวันที่บิลเหมือนเดิม');
  }
  const cut = scrubVendorBillnoRaw(raw).length > VENDOR_BILLNO_MAX ? '\n(ตัดเหลือ 13 ตัวท้าย)' : '';
  if(!window.confirm((next === old ? 'เลขที่บิล ' + old + ' (ไม่เปลี่ยน)' : 'แก้เลขที่บิล ' + old + ' → ' + next + cut)
    + (newDate === oldDate ? '' : '\nวันที่บิล ' + (oldDate || '-') + ' → ' + newDate)
    + '\n\nเลข ' + (r.kcw_billno || 'KBN') + ' วันที่รับสินค้า ยอดเงิน VAT สต็อก ต้นทุน และการวางบิล/ชำระเงินไม่เปลี่ยน'
    + ' · ใบวางบิล ใบสำคัญจ่าย ใบลดหนี้ และรายงานภาษีจะอ้างอิงข้อมูลใหม่')) return;
  const data = await api('/receipts/' + encodeURIComponent(r.receipt_id) + '/vendor-billno', {
    method:'POST', body: JSON.stringify({vendor_billno: next, vendor_bill_date: iso}),
  });
  if(!data.dry_run && state.amendId === r.receipt_id) resetToVendorSelect();
  el('historyDlg').close();
  showBanner((data.dry_run ? [] : ['แก้ข้อมูลเอกสารแล้ว · ' + next + (newDate ? ' · ' + newDate : '')]).concat(data.warnings||[]).join(' · '), !!(data.warnings||[]).length);
  await loadHistory().catch(()=>{});
}
/* Vendor credit-note number/date only: the KCCN, money and stock stay. */
async function editVendorCnNo(cn, after){
  const old = String(cn.vendor_cn_no || '').trim();
  const raw = window.prompt('เลขที่ใบลดหนี้เจ้าหนี้ที่ถูกต้อง (เดิม ' + old + ')', old);
  if(raw == null) return;
  const next = normalizeVendorBillno(raw);
  if(!next) throw new Error('กรอกเลขที่ใบลดหนี้จากเจ้าหนี้');
  const oldDate = isoToDmy(cn.vendor_cn_date);
  const rawDate = window.prompt('วันที่ใบลดหนี้ วว/ดด/ปปปป (ไม่แก้ให้กดตกลง)', oldDate);
  if(rawDate == null) return;
  const iso = dmyToIso(rawDate);
  if(iso === undefined) throw new Error('วันที่ใบลดหนี้ไม่ถูกต้อง — ใช้รูปแบบ วว/ดด/ปปปป');
  const newDate = isoToDmy(iso) || oldDate;
  if(next === old && newDate === oldDate) throw new Error('เลขที่และวันที่ใบลดหนี้เหมือนเดิม');
  const cut = scrubVendorBillnoRaw(raw).length > VENDOR_BILLNO_MAX ? '\n(ตัดเหลือ 13 ตัวท้าย)' : '';
  if(!window.confirm((next === old ? 'เลขที่ใบลดหนี้ ' + old + ' (ไม่เปลี่ยน)' : 'แก้เลขที่ใบลดหนี้ ' + old + ' → ' + next + cut)
    + (newDate === oldDate ? '' : '\nวันที่ ' + (oldDate || '-') + ' → ' + newDate)
    + '\n\nยอดเงิน สต็อก และบิลซื้อที่อ้างอิงไม่เปลี่ยน')) return;
  const data = await api('/credit-notes/' + encodeURIComponent(cn.credit_note_id) + '/vendor-doc/edit', {
    method:'POST', body: JSON.stringify({vendor_cn_no: next, vendor_cn_date: iso}),
  });
  const warn = data.warnings || [];
  showBanner((data.dry_run ? [] : ['แก้ใบลดหนี้แล้ว · ' + next]).concat(warn).join(' · '), !!warn.length);
  if(after) await after();
}
async function lockEditing(receiptId){
  if(!window.confirm('ล็อกบิลกลับเป็นรับเข้าแล้วโดยไม่บันทึกการแก้ไข?')) return;
  await api('/receipts/' + encodeURIComponent(receiptId) + '/lock', {method:'POST', body:'{}'});
  showBanner('ล็อกบิลกลับแล้ว');
  if(state.amendId === receiptId) resetToVendorSelect();
  el('historyDlg').close();
  await loadHistory().catch(()=>{});
}
async function resumeEditing(receiptId){
  if(state.amendId || (state.draftLines.length && !state.confirmed)){
    if(!window.confirm('มีบิลที่กำลังคีย์อยู่ — การแก้ไขบิลจะล้างข้อมูลที่คีย์ไว้ ต้องการดำเนินการต่อหรือไม่?')) return;
  }
  const r = await api('/receipts/' + encodeURIComponent(receiptId));
  if(r.status !== 'editing') throw new Error('เปิดแก้ไขได้เฉพาะบิลที่ปลดล็อกแล้ว');
  resetToVendorSelect();
  state.vendor = {acctno: r.vendor_acctno, name: r.vendor_name || r.vendor_acctno};
  state.amendOriginalVendor = {acctno: r.vendor_acctno, name: r.vendor_name || r.vendor_acctno};
  state.amendId = r.receipt_id;
  state.receiptId = r.receipt_id;
  state.pimasBillno = r.pimas_billno || null;
  state.extractionId = r.extraction_id || null;
  state.recvStep = 3;
  state.poPulled = true;
  el('amendBill').textContent = histBillNo(r) || r.short_id || '';
  el('amendReason').value = r.unlock_reason || '';
  el('docType').value = (r.doc_type === 'non_vat' || r.vat_mode === 'non_vat') ? 'non_vat' : (r.doc_type === 'delivery_note' ? 'delivery_note' : 'tax_invoice');
  el('priceBasis').value = r.vat_mode === 'exclusive' ? 'exclusive' : 'inclusive';
  setVendorBillno(r.vendor_billno || '');
  el('vendorBillDate').value = isoToDmy(r.vendor_bill_date);
  el('receiveDate').value = isoToDmy(r.receive_date) || todayDmy();
  el('payMethod').value = r.pay_method === 'cash' ? 'cash' : 'credit';
  el('extraDiscounts').innerHTML = '';
  const chain = Array.isArray(r.header_discounts) && r.header_discounts.length > 1 ? r.header_discounts : null;
  if(chain){
    el('billDiscType').value = chain[0].type === 'pct' ? 'pct' : 'baht';
    el('billDiscount').value = chain[0].value || 0;
    chain.slice(1).forEach(c => addDiscountRow(c.type, c.value));
  }else{
    el('billDiscType').value = String(r.header_discount_type||'').toLowerCase().startsWith('p') ? 'pct' : 'baht';
    el('billDiscount').value = r.header_discount_value || 0;
  }
  el('billNet').value = r.bill_net != null ? fmtMoneyIn(r.bill_net) : '';
  state.acceptRounding = Number(r.net_adjust||0) !== 0;
  state.draftLines = (r.lines||[]).map(ln => lineFromReceipt(r, ln));
  state.selectedPos = new Set(state.draftLines.map(ln => String(ln.po_docno||'').trim()).filter(Boolean));
  assignPoSeq();
  state.confirmed = false;
  state.lineFilter = 'all';
  el('btnConfirm').disabled = false; el('btnSaveDraft').disabled = false; el('btnCancelBill').disabled = false;
  el('draftErr').hidden = true;
  syncAmendMode();
  el('historyDlg').close();
  setTab('receive');
  openDraft();
  syncAmendMode();
  showBanner('แก้ไขบิล ' + (histBillNo(r) || '') + ' — แก้แล้วกด "บันทึกการแก้ไขบิล" (ระบบปรับสต็อก/ยอดเจ้าหนี้เฉพาะส่วนต่าง)');
}
/* Legacy alias used nowhere after unlock flow; keep name for any leftover handlers. */
async function startAmend(receiptId){ return resumeEditing(receiptId); }
async function undoPutawayForAmend(lines, reason){
  const names = lines.map(b => '• รายการที่ ' + b.line_no + ' ' + (b.bcode||'') + ' จัดเก็บแล้ว ' + money(b.stored_qty)).join('\n');
  if(!window.confirm('รายการต่อไปนี้จัดเก็บเข้าที่แล้ว จึงแก้ไขบิลไม่ได้:\n' + names
    + '\n\nยกเลิกการจัดเก็บรายการเหล่านี้แล้วบันทึกการแก้ไขบิลต่อ?\n(ไม่กระทบสต็อก — หลังแก้บิลให้ไปจัดเก็บรายการที่ถูกต้องใหม่)')) return false;
  await api('/receipts/' + encodeURIComponent(state.amendId) + '/putaway/undo', {
    method:'POST', body: JSON.stringify({line_nos: lines.map(b => b.line_no), reason: 'แก้ไขบิล: ' + reason}),
  });
  return true;
}
async function submitAmend(confirmed=false){
  el('draftErr').hidden = true;
  if(!state.amendId) return;
  if(state.amendSaving) return; /* block double-click / overlapping save */
  const reason = el('amendReason').value.trim();
  if(!reason){ draftError('ระบุเหตุผลการแก้ไขบิล'); el('amendReason').focus(); return; }
  const calc = await validateBillForPost();
  if(!calc) return;
  if(!confirmed){
    const orig = state.amendOriginalVendor || {};
    const vendorMoved = state.vendor && String(state.vendor.acctno||'') !== String(orig.acctno||'');
    let msg = 'ยืนยันบันทึกการแก้ไขบิล ' + (state.pimasBillno || '') + '?\nระบบจะแก้บิลเดิมในระบบเก่า (เลขที่เดิม) ปรับสต็อก/ยอดเจ้าหนี้เฉพาะส่วนต่าง และบันทึกประวัติผู้แก้ไข';
    if(vendorMoved){
      msg += '\n\nเปลี่ยนเจ้าหนี้เป็น ' + vendorLabel(state.vendor)
        + ' — ยอดเจ้าหนี้/ภาษีซื้อจะย้ายไปรหัสใหม่ สต็อกและทุนไม่เปลี่ยน'
        + '\nแฟ้มสินค้าและรายการรอสั่งซื้อที่ยังเป็นเจ้าหนี้เดิมจะย้ายตาม ถ้าบิลนี้เป็นบิลซื้อล่าสุด (PO ที่สั่งแล้วไม่เปลี่ยน)';
    }
    if(!window.confirm(msg)) return;
  }
  state.amendSaving = true;
  el('btnAmend').disabled = true;
  el('btnCancelAmend').disabled = true;
  try{
    const body = {...draftPayload(), reason};
    const data = await api('/receipts/' + encodeURIComponent(state.amendId) + '/amend', {method:'POST', body: JSON.stringify(body)});
    const w = data.write || {};
    let msg = data.dry_run
      ? 'Dry-run ผ่าน (ยังไม่เขียน PARTS9 และยังไม่บันทึกการแก้ไข) — เปิด HQ_RECEIVE_PIMAS_WRITE_ENABLED เมื่อพร้อม'
      : ('แก้ไขบิลแล้ว · ' + (w.pimas_billno || state.pimasBillno || '') + ' · ' + (data.changes||[]).length + ' การเปลี่ยนแปลง');
    msg += ' · ยอดสุทธิ ' + money(calc.net);
    if((data.warnings||[]).length) msg += ' · ' + data.warnings.join(' · ');
    el('draftResult').textContent = msg;
    showBanner(msg, !!data.dry_run);
    if(data.dry_run) return;
    state.stickerSource = (data.sticker_lines||[]).filter(ln => Number(ln.qty)>0)
      .map(ln => ({...ln, selected: true, qty: Math.max(0, Math.round(Number(ln.qty)||0))}));
    state.stickerReceiptId = state.amendId;
    state.stickerBillno = state.pimasBillno;
    state.receiptId = state.amendId;
    state.amendId = null;
    state.amendOriginalVendor = null;
    state.confirmed = true;
    el('btnConfirm').disabled = true; el('btnSaveDraft').disabled = true; el('btnCancelBill').disabled = true;
    syncAmendMode();
    el('btnToStickers').hidden = state.stickerSource.length === 0;
    loadStatusBar();
  }catch(e){
    const blocked = e.code === 'amend_putaway' ? ((e.data||{}).putaway_lines || []) : [];
    if(blocked.length && !confirmed){
      try{
        if(await undoPutawayForAmend(blocked, reason)){
          state.amendSaving = false;
          return submitAmend(true);
        }
      }catch(e2){ draftError(e2.message||String(e2)); return; }
    }
    draftError(e.message||String(e));
  }finally{
    state.amendSaving = false;
    if(state.amendId){
      el('btnAmend').disabled = false;
      el('btnCancelAmend').disabled = false;
    }
  }
}
async function cancelAmend(){
  if(!window.confirm('ยกเลิกการแก้ไขบิล? ข้อมูลที่แก้ไว้จะไม่ถูกบันทึก')) return;
  const rid = state.amendId;
  if(rid && CAN_UNLOCK){
    try{
      await api('/receipts/' + encodeURIComponent(rid) + '/lock', {method:'POST', body:'{}'});
      showBanner('ล็อกบิลกลับเป็นรับเข้าแล้ว');
    }catch(e){ showBanner(e.message||String(e), true); }
  }
  resetToVendorSelect();
  setTab('history');
  loadHistory().catch(()=>{});
}
const LEGACY_PAGE_SIZE = 30;
const legacyState = { page: 1, pageSize: LEGACY_PAGE_SIZE, total: 0, loadedQ: '' };
function renderLegacyPager(){
  const pager = el('legacyPager');
  const btns = el('legacyPagerBtns');
  const info = el('legacyPageInfo');
  if(!pager || !btns || !info) return;
  const total = Number(legacyState.total || 0);
  const size = Number(legacyState.pageSize || LEGACY_PAGE_SIZE);
  const pages = Math.max(1, Math.ceil(total / size) || 1);
  if(legacyState.page > pages) legacyState.page = pages;
  if(legacyState.page < 1) legacyState.page = 1;
  const page = legacyState.page;
  const from = total ? (page - 1) * size + 1 : 0;
  const to = Math.min(page * size, total);
  info.textContent = total
    ? `แสดง ${from}-${to} จาก ${total} รายการ · หน้า ${page}/${pages}`
    : '0 รายการ';
  pager.hidden = total <= 0;
  const prev = `<button type="button" class="ghost" data-p="${page-1}" ${page<=1?'disabled':''}>ก่อนหน้า</button>`;
  const next = `<button type="button" class="ghost" data-p="${page+1}" ${page>=pages?'disabled':''}>ถัดไป</button>`;
  const nums = histPageItems(page, pages).map(n => n === '…'
    ? `<span style="padding:0 .2rem;color:var(--muted)">…</span>`
    : `<button type="button" class="ghost ${n===page?'on':''}" data-p="${n}">${n}</button>`
  ).join('');
  btns.innerHTML = prev + nums + next;
  btns.querySelectorAll('button[data-p]').forEach(btn=>{
    btn.onclick = ()=>{
      const p = Number(btn.dataset.p);
      if(p >= 1 && p <= pages && p !== legacyState.page){
        loadLegacyBills({page: p}).catch(e=> showBanner(e.message, true));
      }
    };
  });
}
async function loadLegacyBills({page} = {}){
  if(!CAN_UNLOCK) return;
  const q = (el('legacyQ').value || '').trim();
  const kind = (el('legacyKind') && el('legacyKind').value) || 'purchase';
  if(page != null) legacyState.page = Math.max(1, Number(page) || 1);
  const params = new URLSearchParams({
    page: String(legacyState.page),
    page_size: String(LEGACY_PAGE_SIZE),
    kind,
  });
  if(q) params.set('q', q);
  const data = await api('/legacy-bills?' + params.toString());
  const rows = data.bills || [];
  legacyState.loadedQ = q;
  legacyState.total = Number(data.total || 0);
  legacyState.page = Number(data.page || legacyState.page) || 1;
  legacyState.pageSize = Number(data.page_size || LEGACY_PAGE_SIZE) || LEGACY_PAGE_SIZE;
  const box = el('legacyList');
  box.innerHTML = '';
  el('legacyEmpty').hidden = rows.length > 0;
  el('legacyEmpty').textContent = legacyState.total
    ? 'ไม่พบรายการที่ค้นหา'
    : 'ไม่พบบิลที่ยังไม่ได้นำเข้า';
  renderLegacyPager();
  rows.forEach(b=>{
    const tr = document.createElement('tr');
    const kindLabel = b.kind_label || ({purchase:'บิลซื้อ', claim:'บิลเคลม', return:'บิลคืนสินค้า'}[b.kind] || b.kind || '-');
    const ref = b.kind === 'purchase'
      ? (b.vendor_billno || '-')
      : ((b.source_pimas_billno ? ('อ้างอิง ' + b.source_pimas_billno) : '') || b.vendor_billno || '-');
    tr.innerHTML = `<td class="nowrap">${esc(isoToDmy(b.vendor_bill_date)||'-')}</td>
      <td class="nowrap">${esc(kindLabel)}</td>
      <td class="nowrap"><strong>${esc(b.pimas_billno||'')}</strong></td>
      <td>${esc((b.vendor_acctno||'') + (b.vendor_name ? ' · ' + b.vendor_name : ''))}</td>
      <td class="nowrap">${esc(ref)}</td>
      <td class="num">${money(b.net)}</td>
      <td><button type="button" data-adopt>นำเข้า</button></td>`;
    tr.querySelector('[data-adopt]').onclick = async ()=>{
      const bn = b.pimas_billno || '';
      let msg = 'นำเข้าบิล ' + bn + ' จาก PARTS9?\n(เฉพาะบิลนี้ — ไม่ดึงย้อนหลังทั้งก้อน)';
      if(b.kind === 'claim'){
        msg = 'นำเข้าบิลเคลม ' + bn + '?\nคงเลขบิลเดิมและบิลซื้ออ้างอิง · ไม่ตัดสต็อกซ้ำ · ติดตามรับของเคลมต่อในระบบใหม่';
      }else if(b.kind === 'return'){
        msg = 'นำเข้าบิลคืนสินค้า ' + bn + '?\nคงเลขบิลเดิมและบิลซื้ออ้างอิง · ไม่ตัดสต็อก/เจ้าหนี้/ภาษีซ้ำ';
      }else{
        msg = 'นำเข้าบิลซื้อ ' + bn + ' จาก PARTS9 เข้าสู่ระบบรับเข้า?\n(ไม่แก้สต็อก — แค่สร้างประวัติเพื่อปลดล็อกแก้ไขได้)';
      }
      if(!window.confirm(msg)) return;
      try{
        const res = await api('/legacy-bills/adopt', {method:'POST', body: JSON.stringify({pimas_billno: b.pimas_billno, vendor_acctno: b.vendor_acctno || ''})});
        if(res.kind === 'claim'){
          showBanner('นำเข้าบิลเคลมแล้ว · ' + (res.wn_billno || bn) + ' · ดูที่รอจัดการ → เคลมสินค้า');
        }else if(res.kind === 'return'){
          showBanner('นำเข้าบิลคืนแล้ว · ' + (res.cn_billno || bn) + ' · ดูที่ใบลดหนี้ / รอจัดการ');
        }else{
          showBanner(['นำเข้าแล้ว · KBN ' + ((res.kcw_billno)||'') + ' · ปลดล็อกแก้ไขได้จากประวัติ', ...(res.warnings||[])].join(' · '), !!(res.warnings||[]).length);
        }
        await loadLegacyBills().catch(()=>{});
      }catch(err){
        const data = err.data || {};
        if((err.code === 'already_adopted' || err.code === 'duplicate_vendor_bill') && data.receipt_id){
          const st = data.status_label || data.status || '';
          const open = window.confirm(
            (err.message || 'บิลนี้มีในระบบรับเข้าแล้ว') +
            (st ? '\nสถานะ: ' + st : '') +
            '\n\nเปิดดูบิลเดิมในประวัติ?'
          );
          showBanner(err.message || 'บิลนี้มีในระบบรับเข้าแล้ว', true);
          await loadLegacyBills().catch(()=>{});
          if(open){
            setTab('history');
            openHistoryDetail({receipt_id: data.receipt_id}).catch(e=> showBanner(e.message||String(e), true));
          }
          return;
        }
        showBanner(err.message||String(err), true);
      }
    };
    box.appendChild(tr);
  });
}
function fmtDt(iso){
  const d = new Date(iso);
  return isNaN(d) ? String(iso||'') : d.toLocaleString('th-TH');
}
function amendVal(field, v){
  if(v == null || v === '') return '-';
  if(/date$/.test(field)) return isoToDmy(v) || String(v);
  if(typeof v === 'number') return Number(v).toLocaleString('th-TH',{maximumFractionDigits:4});
  return String(v);
}
function amendChangeText(c){
  if(c.scope === 'header') return `${c.label}: ${amendVal(c.field, c.old)} → ${amendVal(c.field, c.new)}`;
  if(c.action === 'added') return `เพิ่มรายการ ${c.bcode}`;
  if(c.action === 'removed') return `ลบรายการ ${c.bcode}`;
  return `${c.bcode} ${c.label}: ${amendVal(c.field, c.old)} → ${amendVal(c.field, c.new)}`;
}
function renderAmendLog(list){
  const box = el('hdAmendLog');
  if(!list || !list.length){ box.innerHTML = ''; return; }
  box.className = 'amend-log';
  box.innerHTML = '<strong>ประวัติการแก้ไข</strong>' + list.map(a => {
    /* API normalizes to a list; still guard so legacy object-shaped changes never crash detail. */
    const changes = Array.isArray(a.changes) ? a.changes : [];
    const preview = changes.slice(0, 2).map(c => amendChangeText(c));
    if(changes.length > 2) preview.push('+' + (changes.length - 2) + ' รายการ');
    const ch = changes.map(c => `<li>${esc(amendChangeText(c))}</li>`).join('');
    const parts9 = (a.parts9 && typeof a.parts9 === 'object') ? a.parts9 : {};
    const stock = (Array.isArray(parts9.stock_changes) ? parts9.stock_changes : []).map(s => `${esc(s.bcode)} ${Number(s.delta)>0?'+':''}${histQty(s.delta)}`).join(', ');
    const po = (Array.isArray(parts9.po_changes) ? parts9.po_changes : []).map(p => `${esc(p.po_docno||'')} ${esc(p.bcode)} ${histQty(p.old_qty)} → ${histQty(p.new_qty)}`).join(', ');
    const head = `${esc(fmtDt(a.amended_at))} · ผู้แก้ไข ${esc(a.amended_by||'-')}${a.reason ? ' · เหตุผล: ' + esc(a.reason) : ''}`;
    return `<details>
      <summary><div class="amend-sum"><div>
        <div class="meta">${head}</div>
        <div class="meta" style="margin-top:2px">${esc(preview.join(' · ') || 'ดูรายละเอียด')}</div>
      </div></div></summary>
      <div class="amend-detail">
        <ul style="margin:0 0 0 18px;padding:0">${ch || '<li class="meta">ไม่มีการเปลี่ยนแปลงที่บันทึก</li>'}</ul>
        ${stock ? `<div class="meta">ปรับสต็อก: ${stock}</div>` : ''}
        ${po ? `<div class="meta">ปรับค้างรับ PO: ${po}</div>` : ''}
      </div>
    </details>`;
  }).join('');
}

/* back to the vendor picker with an empty bill (nothing is written to PARTS9) */
function resetToVendorSelect(){
  state.vendor = null;
  state.selectedPos = new Set();
  state.openPos = [];
  state.openLines = [];
  state.draftLines = [];
  state.receiptId = null;
  state.amendId = null;
  state.amendOriginalVendor = null;
  state.extractionId = null;
  state.pimasBillno = null;
  state.acceptRounding = false;
  state.lineFilter = 'all';
  state.recvStep = 1;
  state.poPulled = false;
  lastCalc = null;
  resetConfirmedState();
  resetBillFields();
  el('draftErr').hidden = true;
  el('aiMeta').textContent = '';
  el('invoiceFile').value = '';
  el('vendorQ').value = '';
  el('vendorResults').classList.add('hidden');
  el('vendorResults').innerHTML = '';
  syncAmendMode();
  syncRecvSteps();
}

async function cancelBill(){
  if(state.confirmed) return;
  const saved = !!state.receiptId;
  const msg = saved
    ? 'ยืนยันยกเลิกบิลนี้?\nบิลร่างที่บันทึกไว้จะเปลี่ยนสถานะเป็น "ยกเลิก" และยืนยันรับเข้าหรือพิมพ์บาร์โค้ดไม่ได้อีก\n(ไม่กระทบสต็อก PO ทุน เจ้าหนี้ และไม่ลบรหัสสินค้าใหม่ที่สร้างแล้ว)'
    : 'ยืนยันยกเลิกบิลนี้?\nข้อมูลที่คีย์ไว้จะถูกล้างและกลับไปหน้าเลือกเจ้าหนี้\n(ไม่ลบรหัสสินค้าใหม่ที่สร้างแล้ว)';
  if(!window.confirm(msg)) return;
  el('draftErr').hidden = true;
  try{
    if(saved) await api('/receipts/' + encodeURIComponent(state.receiptId) + '/cancel', {method:'POST', body:'{}'});
    resetToVendorSelect();
    showBanner(saved ? 'ยกเลิกบิลร่างแล้ว' : 'ล้างข้อมูลบิลแล้ว — เลือกเจ้าหนี้ใหม่');
  }catch(e){ draftError(e.message||String(e)); }
}

async function runExtract(){
  if(!state.vendor) return;
  const f = el('invoiceFile').files[0];
  if(!f){ showBanner('เลือกไฟล์รูปบิลก่อน', true); return; }
  const fd = new FormData();
  fd.append('file', f);
  fd.append('vendor_acctno', state.vendor.acctno);
  try{
    const data = await api('/invoices/extract', {method:'POST', body: fd});
    state.extractionId = data.extraction_id;
    const s = data.structured || {};
    const billCut = s.vendor_billno ? setVendorBillno(s.vendor_billno) : '';
    if(s.bill_date) el('vendorBillDate').value = isoToDmy(s.bill_date) || s.bill_date;
    if(Number(s.discount||0)){ el('billDiscount').value = s.discount; el('billDiscType').value = 'baht'; }
    if(Number(s.vat||0) > 0 && el('docType').value === 'non_vat') el('docType').value = 'tax_invoice';
    state.acceptRounding = false;
    syncDocType();
    el('aiMeta').textContent = 'อ่านหัวบิลแล้ว · เลขบิล ' + (billCut || s.vendor_billno || '-') +
      ' · conf ' + ((data.confidence||0)*100).toFixed(0) + '%' +
      ((s.warnings||[]).length ? ' · ' + s.warnings.join('; ') : '');
    showBanner('เติมหัวบิลจาก AI แล้ว — รายการสินค้าให้เลือกจาก PO');
    if(state.draftLines.length) openDraft();
  }catch(e){ showBanner(e.message||String(e), true); }
}

function updateStickerSelState(){
  const n = state.stickerSource.length;
  const sel = state.stickerSource.filter(ln => ln.selected).length;
  el('stickerSelBar').hidden = n === 0;
  el('stickerSelAll').checked = n > 0 && sel === n;
  el('stickerSelCount').textContent = `เลือก ${sel}/${n} รายการ`;
}

function renderStickerLines(){
  const box = el('stickerLines');
  box.innerHTML = '';
  if(!state.stickerSource.length){
    box.innerHTML = '<div class="meta">ยังไม่ได้เลือกบิล — เลือกจากรายการรอพิมพ์ ประวัติการพิมพ์ หรือแท็บประวัติ</div>';
    updateStickerSelState();
    return;
  }
  const tbl = document.createElement('table');
  tbl.className = 'sticker-tbl';
  const multiBill = new Set(state.stickerSource.map(ln => ln.receipt_id || '')).size > 1;
  tbl.innerHTML = '<thead><tr><th style="width:2rem"></th>' + (multiBill ? '<th>บิล</th>' : '') + '<th>รหัสสินค้า</th><th>รายละเอียด</th><th class="num">จำนวน</th></tr></thead><tbody></tbody>';
  const tb = tbl.querySelector('tbody');
  state.stickerSource.forEach((ln, idx)=>{
    const row = document.createElement('tr');
    row.className = ln.selected ? 'on' : '';
    row.innerHTML = `<td><input type="checkbox" ${ln.selected?'checked':''}/></td>
      ${multiBill ? `<td class="nowrap">${esc(ln.pimas_billno || '')}</td>` : ''}
      <td class="nowrap"><strong>${esc(ln.bcode)}</strong></td>
      <td>${esc(ln.descr||'')}</td>
      <td class="num"><input type="number" min="1" value="${ln.qty}" data-q="${idx}"/></td>`;
    const cb = row.querySelector('input[type=checkbox]');
    cb.onchange = ()=>{ ln.selected = cb.checked; row.classList.toggle('on', cb.checked); updateStickerSelState(); };
    row.querySelector('input[type=number]').oninput = (e)=>{ ln.qty = Math.max(1, Number(e.target.value||1)); };
    tb.appendChild(row);
  });
  box.appendChild(tbl);
  updateStickerSelState();
}

function setStickerSource(lines, receiptId, billno){
  state.stickerReceiptId = receiptId || null;
  state.stickerBillno = billno || null;
  state.stickerSource = (lines||[])
    .map(ln => ({bcode: ln.bcode, descr: ln.descr||'', selected: true,
      receipt_id: receiptId || null, pimas_billno: billno || null,
      qty: Math.max(1, Math.round(Number(ln.qty)||0))}))
    .filter(ln => ln.bcode);
  el('stickerPreview').hidden = true;
  renderStickerLines();
}

/* รวมรายการจากบิลที่ติ๊กในแท็บรอพิมพ์ — keeps edits (tick / qty) already made per bill+item */
function rebuildStickerFromPendingSel(){
  const prev = {};
  state.stickerSource.forEach(ln => { prev[(ln.receipt_id||'') + '|' + ln.bcode] = ln; });
  const bills = state.stickerPending.filter(r => state.stickerPendingSel.includes(r.receipt_id));
  state.stickerReceiptId = bills.length === 1 ? bills[0].receipt_id : null;
  state.stickerBillno = bills.length === 1 ? bills[0].pimas_billno : null;
  const out = [];
  bills.forEach(r => (r.lines||[]).forEach(ln => {
    if(!ln.bcode) return;
    const old = prev[r.receipt_id + '|' + ln.bcode];
    out.push(old || {bcode: ln.bcode, descr: ln.descr||'', selected: true,
      receipt_id: r.receipt_id, pimas_billno: r.pimas_billno || r.short_id || null,
      qty: Math.max(1, Math.round(Number(ln.qty)||0))});
  }));
  state.stickerSource = out;
  el('stickerPreview').hidden = true;
  renderStickerLines();
}

/* Barcode tab bill column: vendor bill no. (เลขที่บิลเจ้าหนี้), falling back to the BN number */
function stickerBillLabel(r){ return r.vendor_billno || r.pimas_billno || r.short_id || r.receipt_id || ''; }
function stickerMatches(r){
  const q = (el('stickerQ').value || '').trim().toLowerCase();
  if(!q) return true;
  return [r.vendor_billno, r.pimas_billno, r.short_id, r.vendor_acctno, r.vendor_name, r.printer_model, r.action]
    .join(' ').toLowerCase().includes(q);
}

/* รอพิมพ์: confirmed receipts with no print job yet (same rule as the top status bar) */
function setStickerSub(name){
  document.querySelectorAll('#stickerSubtabs button').forEach(b=> b.classList.toggle('on', b.dataset.sub === name));
  el('stickerPending').hidden = name !== 'pending';
  el('stickerJobs').hidden = name !== 'jobs';
}
function updateStickerSubLabels(){
  el('subPending').textContent = 'รอพิมพ์' + (state.stickerPending.length ? ` (${state.stickerPending.length})` : '');
}
async function loadStickerPending(){
  const data = await api('/stickers/pending');
  state.stickerPending = data.receipts || [];
  const ids = state.stickerPending.map(r => r.receipt_id);
  const keep = state.stickerPendingSel.filter(id => ids.includes(id));
  const pruned = keep.length !== state.stickerPendingSel.length;
  state.stickerPendingSel = keep;
  if(pruned) rebuildStickerFromPendingSel();
  updateStickerSubLabels();
  renderStickerPending();
}
function renderStickerPending(){
  const box = el('stickerPending');
  box.innerHTML = '';
  if(!state.stickerPending.length){
    box.innerHTML = '<div class="meta">ไม่มีบิลรอพิมพ์บาร์โค้ด</div>';
    return;
  }
  const tbl = document.createElement('table');
  tbl.className = 'sticker-tbl';
  tbl.innerHTML = '<thead><tr><th style="width:2rem"><input type="checkbox" id="pendingSelAll" title="เลือกทั้งหมด"/></th><th>รหัสบริษัท</th><th>เลขที่บิลเจ้าหนี้</th><th class="num">รายการ</th><th></th></tr></thead><tbody></tbody>';
  const tb = tbl.querySelector('tbody');
  const selAll = tbl.querySelector('#pendingSelAll');
  const visible = state.stickerPending.filter(stickerMatches);
  const syncSelAll = ()=>{
    const n = visible.length, k = visible.filter(r => state.stickerPendingSel.includes(r.receipt_id)).length;
    const total = state.stickerPending.length, sel = state.stickerPendingSel.length;
    selAll.checked = n > 0 && k === n;
    selAll.indeterminate = k > 0 && k < n;
    el('pendingSelCount').textContent = sel ? `เลือก ${sel}/${total} บิล` : '';
  };
  selAll.onchange = ()=>{
    const vis = new Set(visible.map(r => r.receipt_id));
    const set = new Set(state.stickerPendingSel);
    vis.forEach(id => selAll.checked ? set.add(id) : set.delete(id));
    state.stickerPendingSel = state.stickerPending.map(r => r.receipt_id).filter(id => set.has(id));
    rebuildStickerFromPendingSel();
    loadStickerPending().catch(()=>{});
  };
  if(!visible.length){
    box.innerHTML = '<div class="meta">ไม่พบรายการที่ค้นหา</div>';
    return;
  }
  visible.forEach(r=>{
    const row = document.createElement('tr');
    const checked = state.stickerPendingSel.includes(r.receipt_id);
    row.className = checked || r.receipt_id === state.stickerReceiptId ? 'on' : '';
    row.innerHTML = `<td><input type="checkbox" class="bill-sel" ${checked?'checked':''}/></td>
      <td class="nowrap">${esc(r.vendor_acctno||'')}</td>
      <td class="nowrap"><strong>${esc(stickerBillLabel(r))}</strong></td>
      <td class="num">${r.lines.length}</td>
      <td><div class="acts"><button type="button" class="ghost mini-btn">เลือกบิลนี้</button></div></td>`;
    row.querySelector('.bill-sel').onchange = (e)=>{
      const set = new Set(state.stickerPendingSel);
      if(e.target.checked) set.add(r.receipt_id); else set.delete(r.receipt_id);
      state.stickerPendingSel = state.stickerPending.map(x => x.receipt_id).filter(id => set.has(id));
      row.classList.toggle('on', e.target.checked);
      rebuildStickerFromPendingSel();
      syncSelAll();
    };
    row.querySelector('button').onclick = ()=>{
      state.stickerPendingSel = [r.receipt_id];
      setStickerSource(r.lines, r.receipt_id, r.pimas_billno);
      loadStickerJobs().catch(()=>{});
      loadStickerPending().catch(()=>{});
    };
    tb.appendChild(row);
  });
  box.appendChild(tbl);
  syncSelAll();
}

// Same localStorage keys as the transfer service, so the remembered printer is shared.
function savedPrinterModel(){ try{ return localStorage.getItem('kcw_sticker_model') || ''; }catch(_e){ return ''; } }
function savedPrinterHost(){ try{ return localStorage.getItem('kcw_sticker_host') || ''; }catch(_e){ return ''; } }
function rememberPrinter(){
  try{
    localStorage.setItem('kcw_sticker_model', el('printerModel').value);
    localStorage.setItem('kcw_sticker_host', el('printerHost').value.trim());
  }catch(_e){}
}

function selectedStickers(){
  return state.stickerSource.filter(ln => ln.selected).map(ln => {
    const o = {bcode: ln.bcode, qty: ln.qty, descr: ln.descr||''};
    if(ln.receipt_id){ o.receipt_id = ln.receipt_id; o.pimas_billno = ln.pimas_billno || null; }
    return o;
  });
}

async function previewStickers(){
  const lines = selectedStickers();
  if(!lines.length){ showBanner('เลือกสินค้าอย่างน้อย 1 รายการ', true); return; }
  const data = await api('/stickers/preview', {method:'POST', body: JSON.stringify({
    lines, printer_model: el('printerModel').value
  })});
  if(data.preview_png_b64){
    el('stickerPreview').src = 'data:image/png;base64,' + data.preview_png_b64;
    el('stickerPreview').hidden = false;
  }
}

async function printStickers(action){
  const lines = selectedStickers();
  if(!lines.length){ showBanner('เลือกสินค้าอย่างน้อย 1 รายการ', true); return; }
  rememberPrinter();
  const body = {
    lines, action, printer_model: el('printerModel').value,
    printer_host: el('printerHost').value.trim(),
    receipt_id: state.stickerReceiptId, pimas_billno: state.stickerBillno
  };
  if(action === 'download'){
    const res = await api('/stickers/print', {method:'POST', body: JSON.stringify(body)});
    const blob = await res.blob();
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'kcw-hq-receive-stickers.prn';
    a.click();
    showBanner('ดาวน์โหลด .prn แล้ว');
  }else{
    const result = await api('/stickers/print', {method:'POST', body: JSON.stringify(body)});
    if(!result || !result.printed) throw new Error('พิมพ์ไม่สำเร็จ');
    showBanner('พิมพ์แล้ว ' + (result.copies||'') + ' ดวง');
  }
  loadStickerJobs().catch(()=>{});
  loadStickerPending().catch(()=>{});
  loadStatusBar();
}

/* ประวัติการพิมพ์: every job (all bills) so any past print can be re-printed */
async function loadStickerJobs(){
  const data = await api('/stickers/jobs');
  state.stickerJobsAll = data.jobs || [];
  renderStickerJobs();
}
function renderStickerJobs(){
  const box = el('stickerJobs');
  box.innerHTML = '';
  const jobs = state.stickerJobsAll.filter(stickerMatches);
  if(!jobs.length){
    box.innerHTML = '<div class="meta">' + (state.stickerJobsAll.length ? 'ไม่พบรายการที่ค้นหา' : 'ยังไม่มีประวัติการพิมพ์') + '</div>';
    return;
  }
  box.insertAdjacentHTML('beforeend', '<div class="meta" style="margin-bottom:6px">กด "พิมพ์ซ้ำ" เพื่อเลือกรายการเดิมกลับมา (ไม่กระทบสต็อก)</div>');
  const tbl = document.createElement('table');
  tbl.className = 'sticker-tbl';
  tbl.innerHTML = '<thead><tr><th>รหัสบริษัท</th><th>เลขที่บิลเจ้าหนี้</th><th>วันที่</th><th>การพิมพ์</th><th class="num">แผ่น</th><th class="num">รายการ</th><th>เครื่องพิมพ์</th><th></th></tr></thead><tbody></tbody>';
  const tb = tbl.querySelector('tbody');
  jobs.forEach(j=>{
    const row = document.createElement('tr');
    const nLines = (j.lines||[]).length;
    const jid = String(j.job_id||'');
    row.innerHTML = `<td class="nowrap">${esc(j.vendor_acctno||'')}</td>
      <td class="nowrap"><strong>${esc(stickerBillLabel(j) || '-')}</strong></td>
      <td class="nowrap">${esc(isoToDmy(String(j.created_at||'').slice(0,10)) || String(j.created_at||'').slice(0,10))}</td>
      <td><span class="chip" title="${esc(jid)}">${esc(j.action)}</span></td>
      <td class="num">${j.copies||0}</td>
      <td class="num">${nLines}</td>
      <td class="nowrap">${esc(j.printer_model||'')}</td>
      <td><div class="acts">${nLines ? '<button type="button" class="ghost mini-btn">พิมพ์ซ้ำ</button>' : ''}</div></td>`;
    const btn = row.querySelector('button');
    if(btn) btn.onclick = ()=>{
      state.stickerPendingSel = [];
      setStickerSource(j.lines, j.receipt_id, j.pimas_billno);
      showBanner('เลือกรายการจากงานพิมพ์เดิมแล้ว — ปรับจำนวนแล้วกดพิมพ์ได้');
      loadStickerPending().catch(()=>{});
    };
    tb.appendChild(row);
  });
  box.appendChild(tbl);
}

const HIST_STATUS = {draft:'ร่าง', dry_run:'ร่าง (ทดสอบ)', editing:'ปลดล็อกแก้ไข', confirming:'กำลังยืนยัน', confirmed:'รับเข้าแล้ว', canceled:'ยกเลิก'};
const HIST_DOC_TYPE = {tax_invoice:'บิล VAT', delivery_note:'บิลรอใบกำกับภาษี', non_vat:'บิลไม่มี VAT', claim_receive:'รับของเคลม'};
const STORE_STATUS = {none:'ไม่ต้องจัดเก็บ', waiting:'รอจัดเก็บ', partial:'จัดเก็บบางส่วน', done:'จัดเก็บแล้ว'};
const HIST_PAGE_SIZE = 30;
const histState = {
  rows: [], loadedQ: '', page: 1, pageSize: HIST_PAGE_SIZE, total: 0,
  sort: {key: 'date', dir: 'desc'}
};
let histSearchTimer = null;
const HIST_SORT_VAL = {
  date: r => histDate(r),
  bill: r => histBillNo(r),
  vendor: r => String(r.vendor_acctno || '').toLowerCase(),
  vendor_billno: r => String(histVendorBillNo(r) || '').toLowerCase(),
  net: r => Number(r.net || 0),
  status: r => histDisplayStatus(r),
};
function histPageItems(page, pages){
  if(pages <= 1) return [1];
  if(pages <= 7) return [...Array(pages)].map((_, i) => i + 1);
  const items = [1];
  const start = Math.max(2, page - 1);
  const end = Math.min(pages - 1, page + 1);
  if(start > 2) items.push('…');
  for(let i = start; i <= end; i++) items.push(i);
  if(end < pages - 1) items.push('…');
  items.push(pages);
  return items;
}
function renderHistoryPager(){
  const pager = el('historyPager');
  const btns = el('historyPagerBtns');
  const info = el('historyPageInfo');
  const total = Number(histState.total || 0);
  const size = Number(histState.pageSize || HIST_PAGE_SIZE);
  const pages = Math.max(1, Math.ceil(total / size) || 1);
  if(histState.page > pages) histState.page = pages;
  if(histState.page < 1) histState.page = 1;
  const page = histState.page;
  const from = total ? (page - 1) * size + 1 : 0;
  const to = Math.min(page * size, total);
  info.textContent = total
    ? `แสดง ${from}-${to} จาก ${total} รายการ · หน้า ${page}/${pages}`
    : '0 รายการ';
  pager.hidden = total <= 0;
  const prev = `<button type="button" class="ghost" data-p="${page-1}" ${page<=1?'disabled':''}>ก่อนหน้า</button>`;
  const next = `<button type="button" class="ghost" data-p="${page+1}" ${page>=pages?'disabled':''}>ถัดไป</button>`;
  const nums = histPageItems(page, pages).map(n => n === '…'
    ? `<span style="padding:0 .2rem;color:var(--muted)">…</span>`
    : `<button type="button" class="ghost ${n===page?'on':''}" data-p="${n}">${n}</button>`
  ).join('');
  btns.innerHTML = prev + nums + next;
  btns.querySelectorAll('button[data-p]').forEach(btn=>{
    btn.onclick = ()=>{
      const p = Number(btn.dataset.p);
      if(p >= 1 && p <= pages && p !== histState.page){
        loadHistory({page: p}).catch(e=> showBanner(e.message, true));
      }
    };
  });
}
function histStatusLabel(s){ return HIST_STATUS[s] || s || '-'; }
function histWaitingTax(r){
  const st = String(r && r.status || '');
  return (st === 'confirmed' || st === 'editing') && String(r.doc_type || '') === 'delivery_note';
}
function histDisplayStatus(r){
  if(histWaitingTax(r)) return 'รอใบกำกับภาษี';
  return histStatusLabel(r && r.status);
}
/* Bill pay method from the history row only. Unknown or empty stays blank. */
function histPayMethodHtml(r){
  const m = r && r.pay_method;
  if(m === 'credit') return '<span class="chip pay-credit">ลงบัญชี</span>';
  if(m === 'cash') return '<span class="chip pay-cash">ชำระสด</span>';
  return '<span class="hist-pay-none">—</span>';
}
function histBillNo(r){
  // เลข BN column: prefer Supabase kcw_billno (KBN… / legacy BN…) over PARTS9 BILLNO.
  const k = String(r.kcw_billno || '').trim();
  const p = String(r.pimas_billno || '').trim();
  if(/^(KBN|BN)/i.test(k)) return k;
  if(/^(KBN|BN)/i.test(p)) return p;
  return k || p || '';
}
/* Primary bill column: creditor invoice for search/verify; BN stays as link key. */
function histVendorBillNo(r){ return String(r.vendor_billno || '').trim() || histBillNo(r); }
function histDate(r){ return String(r.receive_date || r.confirmed_at || r.updated_at || '').slice(0,10); }
function histCmp(a, b){ return a < b ? -1 : (a > b ? 1 : 0); }
function histVisibleRows(){
  const q = (el('historyQ').value || '').trim().toLowerCase();
  let rows = histState.rows.slice();
  /* Client filter only while typing before the DB search returns (debounce). */
  if(q && q !== histState.loadedQ){
    rows = rows.filter(r => [
      histVendorBillNo(r), histBillNo(r), r.vendor_billno, r.vendor_acctno, r.vendor_name,
      histDisplayStatus(r), histStatusLabel(r.status), r.status, r.doc_type,
      HIST_DOC_TYPE[r.doc_type] || '', isoToDmy(histDate(r)), r.short_id, money(r.net)
    ].join(' ').toLowerCase().includes(q));
  }
  const {key, dir} = histState.sort;
  const sign = dir === 'desc' ? -1 : 1;
  const val = HIST_SORT_VAL[key] || HIST_SORT_VAL.date;
  rows.sort((a, b) => sign * histCmp(val(a), val(b))
    || histCmp(histBillNo(b), histBillNo(a))
    || histCmp(String(b.updated_at||''), String(a.updated_at||'')));
  return rows;
}
function histSortHeaders(){
  document.querySelectorAll('#historyTable th[data-sort]').forEach(th=>{
    const on = th.dataset.sort === histState.sort.key;
    th.querySelector('.sort-arrow').textContent = on ? (histState.sort.dir === 'desc' ? '↓' : '↑') : '';
    th.setAttribute('aria-sort', on ? (histState.sort.dir === 'desc' ? 'descending' : 'ascending') : 'none');
  });
}
function histSetSort(key){
  const s = histState.sort;
  if(s.key === key) s.dir = s.dir === 'asc' ? 'desc' : 'asc';
  else { s.key = key; s.dir = (key === 'date' || key === 'bill' || key === 'net') ? 'desc' : 'asc'; }
  renderHistory();
}
function renderHistory(){
  const box = el('historyList');
  box.innerHTML = '';
  histSortHeaders();
  const rows = histVisibleRows();
  el('historyEmpty').hidden = rows.length > 0;
  el('historyEmpty').textContent = histState.total || histState.rows.length
    ? 'ไม่พบรายการที่ค้นหา'
    : 'ยังไม่มีประวัติ';
  renderHistoryPager();
  rows.forEach(r=>{
    const tr = document.createElement('tr');
    const canceled = r.status === 'canceled';
    const cancelable = r.status === 'draft' || r.status === 'dry_run';
    const resumable = cancelable;
    const editing = r.status === 'editing';
    /* Confirm-stuck has no PARTS9 bill yet; amend-stuck keeps pimas_billno from the original confirm. */
    const recoverable = r.status === 'confirming' && !String(r.pimas_billno || '').trim();
    const label = histVendorBillNo(r) || histBillNo(r) || r.short_id || r.receipt_id;
    const waitingTax = histWaitingTax(r);
    const chip = waitingTax ? 'hold' : (r.status==='confirmed' ? 'ok' : (canceled ? 'canceled' : 'hold'));
    tr.innerHTML = `<td class="nowrap">${esc(isoToDmy(histDate(r)) || '-')}</td>
      <td class="nowrap"><strong>${esc(histVendorBillNo(r) || '-')}</strong></td>
      <td title="${esc(r.vendor_name||'')}">${esc(r.vendor_acctno || '-')}</td>
      <td class="nowrap">${esc(histBillNo(r) || '-')}</td>
      <td class="num">${money(r.net)}<span class="hist-pay-inline">${histPayMethodHtml(r)}</span></td>
      <td class="hist-pay">${histPayMethodHtml(r)}</td>
      <td><span class="chip ${chip}">${esc(histDisplayStatus(r))}</span></td>
      <td><div class="acts"><button type="button" class="ghost" data-view>ดู</button>
        ${resumable ? '<button type="button" data-resume>ทำรายการต่อ</button>' : ''}
        ${editing ? '<button type="button" data-resume-edit>ทำรายการต่อ</button>' : ''}
        ${canceled ? '' : '<button type="button" class="ghost" data-bc>บาร์โค้ด</button>'}
        ${recoverable ? '<button type="button" data-recover>กู้บิล</button>' : ''}
        ${cancelable ? '<button type="button" class="danger" data-cancel>ยกเลิกบิล</button>' : ''}</div></td>`;
    tr.querySelector('[data-view]').onclick = (e)=>{ e.stopPropagation(); openHistoryDetail(r).catch(err=> showBanner(err.message||String(err), true)); };
    const resumeBtn = tr.querySelector('[data-resume]');
    if(resumeBtn) resumeBtn.onclick = (e)=>{ e.stopPropagation(); resumeDraft(r.receipt_id).catch(err=> showBanner(err.message||String(err), true)); };
    const resumeEditBtn = tr.querySelector('[data-resume-edit]');
    if(resumeEditBtn) resumeEditBtn.onclick = (e)=>{ e.stopPropagation(); resumeEditing(r.receipt_id).catch(err=> showBanner(err.message||String(err), true)); };
    const recoverBtn = tr.querySelector('[data-recover]');
    if(recoverBtn) recoverBtn.onclick = (e)=>{ e.stopPropagation(); recoverConfirming(r.receipt_id).catch(err=> showBanner(err.message||String(err), true)); };
    const cancelBtn = tr.querySelector('[data-cancel]');
    if(cancelBtn) cancelBtn.onclick = async (e)=>{
      e.stopPropagation();
      if(!window.confirm('ยืนยันยกเลิกบิลร่าง ' + label + '?\nบิลที่ยกเลิกแล้วจะยืนยันรับเข้าหรือพิมพ์บาร์โค้ดไม่ได้\n(ไม่กระทบสต็อก PO ทุน เจ้าหนี้)')) return;
      try{
        await api('/receipts/' + encodeURIComponent(r.receipt_id) + '/cancel', {method:'POST', body:'{}'});
        if(state.receiptId === r.receipt_id) resetToVendorSelect();
        showBanner('ยกเลิกบิลร่าง ' + label + ' แล้ว');
        loadHistory().catch(err=> showBanner(err.message, true));
      }catch(err){ showBanner(err.message||String(err), true); }
    };
    const bcBtn = tr.querySelector('[data-bc]');
    if(bcBtn) bcBtn.onclick = async (e)=>{
      e.stopPropagation();
      try{
        const full = await api('/receipts/' + r.receipt_id);
        /* sticker tab keeps its own receipt context: never touch the open draft */
        state.stickerPendingSel = [];
        state.stickerReceiptId = r.receipt_id;
        state.stickerBillno = r.pimas_billno;
        state.stickerSource = (full.lines||[]).filter(ln => ln.status !== 'hold' && Number(ln.received_qty != null ? ln.received_qty : ln.qty || 0) > 0)
          .map(ln => {
            const q = Number(ln.received_qty != null ? ln.received_qty : ln.qty || 0);
            return {bcode: ln.bcode, qty: Math.max(0, Math.round(q)), descr: ln.descr||'', selected:true};
          })
          .filter(ln => Number(ln.qty)>0);
        setTab('stickers');
      }catch(err){ showBanner(err.message||String(err), true); }
    };
    box.appendChild(tr);
  });
}
async function loadHistory({page} = {}){
  const q = (el('historyQ').value || '').trim();
  if(page != null) histState.page = Math.max(1, Number(page) || 1);
  const params = new URLSearchParams({
    page: String(histState.page),
    page_size: String(HIST_PAGE_SIZE),
  });
  /* Empty q = newest page only. Non-empty q searches the full receipts table. */
  if(q) params.set('q', q);
  const data = await api('/history?' + params.toString());
  histState.rows = data.receipts || [];
  histState.loadedQ = q.toLowerCase();
  histState.total = Number(data.total || 0);
  histState.page = Number(data.page || histState.page) || 1;
  histState.pageSize = Number(data.page_size || HIST_PAGE_SIZE) || HIST_PAGE_SIZE;
  renderHistory();
}
function scheduleHistorySearch(){
  /* New search / filter always restarts at page 1. */
  histState.page = 1;
  renderHistory();
  clearTimeout(histSearchTimer);
  histSearchTimer = setTimeout(()=> loadHistory({page: 1}).catch(e=> showBanner(e.message, true)), 300);
}
function histQty(n){ return Number(n||0).toLocaleString('th-TH',{maximumFractionDigits:4}); }
function histLineDiscount(ln){
  if(ln.line_discount_text) return String(ln.line_discount_text) + (String(ln.line_discount_type||'').toLowerCase().startsWith('p') ? '%' : '');
  const v = Number(ln.line_discount_value != null && ln.line_discount_value !== '' ? ln.line_discount_value : ln.discount || 0);
  if(!v) return '-';
  return String(ln.line_discount_type||'').toLowerCase().startsWith('p') ? histQty(v) + '%' : money(v);
}
let returnState = { receiptId: null, lines: [], isVat: false, mode: 'return' };
let claimRecvState = { claimId: null, lines: [], stickerReceiptId: null, stickerBillno: null, stickerLines: [] };

function resetClaimRecvDlg(){
  claimRecvState = { claimId: null, lines: [], stickerReceiptId: null, stickerBillno: null, stickerLines: [] };
  el('claimRecvForm').hidden = false;
  el('claimRecvSuccess').hidden = true;
  el('claimRecvErr').hidden = true;
  el('claimRecvPrintBc').hidden = true;
  el('claimRecvSubmit').disabled = false;
}

function openClaimDnFill(row, claimId, dnBillno){
  const panel = row.querySelector('[data-dn-panel]');
  if(!panel) return;
  if(!panel.hidden && panel.dataset.dn === dnBillno){ panel.hidden = true; return; }
  panel.dataset.dn = dnBillno;
  panel.hidden = false;
  panel.innerHTML = `<div class="bar">
    <input data-dnno placeholder="เลขที่ใบรับของเคลมเจ้าหนี้" style="flex:1;min-width:8rem"/>
    <input data-dndate type="date"/>
    <button type="button" data-dn-save>บันทึก</button>
  </div>
  <div class="meta" style="margin-top:4px">KCDN ชั่วคราว ${esc(dnBillno)} — เปลี่ยนเฉพาะ BILLNO · เก็บเลขภายในใน REMARKS</div>`;
  panel.querySelector('[data-dn-save]').onclick = async ()=>{
    const no = panel.querySelector('[data-dnno]').value.trim();
    const dt = isoKeyedToCe(panel.querySelector('[data-dndate]').value);
    if(!no){ showBanner('กรอกเลขที่ใบรับของเคลมจากเจ้าหนี้', true); return; }
    try{
      await api('/claims/' + encodeURIComponent(claimId) + '/vendor-dn', {
        method:'POST', body: JSON.stringify({dn_billno: dnBillno, vendor_dn_no: no, vendor_dn_date: dt})});
      showBanner('บันทึกเลข DN เจ้าหนี้แล้ว · ' + no);
      panel.hidden = true;
      if(state.historyDetailId) openHistoryDetail(state.historyDetailId).catch(()=>{});
      loadQueue().catch(()=>{});
    }catch(e){ showBanner(e.message||String(e), true); }
  };
}

async function afterCnEdit(){
  el('historyDlg').close();
  await loadHistory().catch(()=>{});
  await loadQueue().catch(()=>{});
}
function renderReturnHistory(returns, claims){
  const box = el('hdReturns');
  if(!box) return;
  const retRows = returns || [];
  const claimRows = claims || [];
  if(!retRows.length && !claimRows.length){ box.innerHTML = ''; return; }
  box.innerHTML = '';
  if(retRows.length){
    const wrap = document.createElement('div');
    wrap.innerHTML = '<strong>ประวัติคืนสินค้า</strong><div class="list" style="margin-top:6px"></div>';
    const list = wrap.querySelector('.list');
    retRows.forEach(cn => {
      const after = money(cn.aftertax);
      const reason = cn.reason ? esc(cn.reason) : '-';
      const canceled = cn.status === 'canceled';
      const st = canceled ? 'ยกเลิก' : (cn.status === 'awaiting_vendor_doc' ? 'รอเอกสาร' : (cn.status === 'completed' ? 'ครบแล้ว' : (cn.status||'')));
      const vendorBit = cn.vendor_cn_no
        ? (' · เลขเจ้าหนี้ ' + esc(cn.vendor_cn_no) + (cn.vendor_cn_date ? ' (' + isoToDmy(cn.vendor_cn_date) + ')' : ''))
        : '';
      const cancelBit = canceled && cn.cancel_reason ? (' · เหตุผลยกเลิก: ' + esc(cn.cancel_reason)) : '';
      const row = document.createElement('div');
      row.className = 'row';
      row.style.marginTop = '4px';
      row.innerHTML = `<div style="flex:1"><strong>${esc(cn.cn_billno||'-')}</strong>
        <div class="meta">${esc(st)}${vendorBit} · สุทธิ ${after} · ${reason}${cancelBit}</div>
        <div class="act"><div class="bar" style="margin-top:8px">
          <button type="button" data-cn-view>ดูรายละเอียด</button>
          ${canceled ? '' : '<button type="button" data-cn-print>พิมพ์เอกสาร</button>'}
          ${cn.can_edit_vendor_doc ? '<button type="button" class="ghost" data-cn-fixno>แก้เลขที่ใบลดหนี้</button>' : ''}
          ${cn.can_convert_to_claim ? '<button type="button" class="ghost" data-cn-claim>เปลี่ยนเป็นเคลม</button>' : ''}
          ${CAN_UNLOCK && cn.can_cancel ? '<button type="button" class="danger" data-cn-cancel>ยกเลิกใบลดหนี้</button>' : ''}
        </div></div></div>`;
      wireCnViewPrint(row, cn.credit_note_id);
      const cnFixBtn = row.querySelector('[data-cn-fixno]');
      if(cnFixBtn) cnFixBtn.onclick = ()=> editVendorCnNo(cn, afterCnEdit).catch(failFromHistoryDlg);
      const cnCancelBtn = row.querySelector('[data-cn-cancel]');
      if(cnCancelBtn) cnCancelBtn.onclick = ()=> openCnCancelDlg(cn.credit_note_id).catch(e=> showBanner(e.message||String(e), true));
      const cnClaimBtn = row.querySelector('[data-cn-claim]');
      if(cnClaimBtn) cnClaimBtn.onclick = ()=> openReturnClaimDlg(cn.credit_note_id).catch(e=> showBanner(e.message||String(e), true));
      list.appendChild(row);
    });
    box.appendChild(wrap);
  }
  if(claimRows.length){
    const wrap = document.createElement('div');
    wrap.style.marginTop = retRows.length ? '12px' : '0';
    wrap.innerHTML = '<strong>ประวัติเคลม</strong><div class="list" style="margin-top:6px"></div>';
    const list = wrap.querySelector('.list');
    claimRows.forEach(c => {
      const openQty = (c.lines||[]).reduce((s,ln)=> s + claimLineOpen(ln), 0);
      const credited = (c.lines||[]).some(ln => Number(ln.qty_credited||0) > 0);
      const st = c.status === 'open' ? 'รอรับของ' : (c.status === 'partial' ? 'รับบางส่วน' : (c.status === 'closed' ? (credited ? 'ปิดด้วยใบลดหนี้' : 'ครบแล้ว') : (c.status||'')));
      const recs = (c.receives||[]).filter(r => r && r.dn_billno);
      const dnBits = recs.map(r => {
        const vend = r.vendor_dn_no ? (' → ' + esc(r.vendor_dn_no)) : ' (รอเลข DN เจ้าหนี้)';
        return esc(r.dn_billno) + vend;
      }).join(' · ');
      const needDn = recs.filter(r => !String(r.vendor_dn_no||'').trim());
      const row = document.createElement('div');
      row.className = 'row';
      row.style.marginTop = '4px';
      const bcBtns = recs.map(r =>
        `<button type="button" class="ghost" data-claim-bc="${esc(r.receipt_id||'')}" data-claim-id="${esc(c.claim_id||'')}" data-claim-dn="${esc(r.dn_billno||'')}">พิมพ์บาร์โค้ด ${esc(r.dn_billno||'')}</button>`
      ).join('');
      row.innerHTML = `<div style="flex:1"><strong>${esc(c.wn_billno||'-')}</strong>
        <div class="meta">${esc(st)} · ค้างรับ ${histQty(openQty)} · ${c.reason ? esc(c.reason) : '-'}${dnBits ? ' · DN ' + dnBits : ''}</div>
        <div class="act"><div class="bar" style="margin-top:8px">
          <button type="button" data-claim-view>ดูรายละเอียด</button>
          <button type="button" data-claim-print>พิมพ์เอกสาร</button>
          ${openQty > 0 ? '<button type="button" data-claim-recv>รับของเคลม</button><button type="button" class="ghost" data-claim-credit>เปลี่ยนเป็นคืนสินค้า</button>' : ''}
          ${bcBtns}
          ${needDn.map(r => `<button type="button" data-dn-fill="${esc(r.dn_billno)}">กรอกเลข DN ${esc(r.dn_billno)}</button>`).join('')}
        </div>
        <div data-dn-panel hidden style="margin-top:8px"></div>
        </div></div>`;
      wireClaimViewPrint(row, c.claim_id);
      wireClaimBarcodeBtns(row);
      const btn = row.querySelector('[data-claim-recv]');
      if(btn) btn.onclick = ()=> openClaimRecvDlg(c.claim_id).catch(e=> showBanner(e.message||String(e), true));
      const creditBtn = row.querySelector('[data-claim-credit]');
      if(creditBtn) creditBtn.onclick = ()=> openClaimCreditDlg(c.claim_id).catch(e=> showBanner(e.message||String(e), true));
      row.querySelectorAll('[data-dn-fill]').forEach(b => {
        b.onclick = ()=> openClaimDnFill(row, c.claim_id, b.getAttribute('data-dn-fill'));
      });
      list.appendChild(row);
    });
    box.appendChild(wrap);
  }
}

function retUnitCost(ln){
  return ln.unit_cost_4dp != null ? Number(ln.unit_cost_4dp) : Number(ln.cost||0);
}
function retMode(){
  return (el('retModeClaim') && el('retModeClaim').checked) ? 'claim' : 'return';
}
function syncRetModeUi(){
  const mode = retMode();
  returnState.mode = mode;
  const isClaim = mode === 'claim';
  el('retNote').textContent = isClaim
    ? 'ตัดสต็อก KCWN/7KCWN (ไม่ลดหนี้) · รอรับของแทน · ทุนจากบิลเดิม — ไม่แก้ไขบิลรับเข้า'
    : 'ตัดสต็อกและสร้างใบลดหนี้ (KCCN / 7KCCN) อ้างอิง BN เดิม — เลือกบรรทัดจากบิลซื้อ ราคาก่อน VAT ตามบิลซื้อ แก้ไม่ได้';
  el('retReasonLbl').textContent = isClaim ? 'เหตุผลการเคลม *' : 'เหตุผลการคืน *';
  el('retReopenWrap').hidden = isClaim;
  el('retSubmit').textContent = isClaim ? 'ยืนยันเคลม' : 'ยืนยันคืนสินค้า';
  if(el('retPriceHead')) el('retPriceHead').textContent = isClaim ? 'ทุนจากบิลเดิม' : 'ราคาจากบิลซื้อ';
  retUpdateTotals();
}
/* unit cost is per primary unit; the return qty is in the bill's unit (ลัง) */
function retBillPrice(ln){
  const mtp = Number(ln.mtp) > 0 ? Number(ln.mtp) : 1;
  return retUnitCost(ln) * mtp;
}
function retLineAmount(ln){ return Math.round(Number(ln.return_qty||0) * retBillPrice(ln) * 100) / 100; }
function retUpdateTotals(){
  const isClaim = retMode() === 'claim';
  let before = 0;
  (returnState.lines||[]).forEach(ln=>{
    if(Number(ln.return_qty||0) > 0) before += retLineAmount(ln);
  });
  before = Math.round(before*100)/100;
  if(isClaim){
    el('retTotals').innerHTML =
      `<div><span>มูลค่าต้นทุนอ้างอิง</span><span>${money(before)}</span></div>`
      + `<div class="net"><span>ยอดเจ้าหนี้</span><span>${money(0)}</span></div>`;
    return;
  }
  const tax = returnState.isVat ? Math.round(before*0.07*100)/100 : 0;
  const after = Math.round((before+tax)*100)/100;
  el('retTotals').innerHTML =
    `<div><span>ยอดก่อน VAT</span><span>${money(before)}</span></div>`
    + `<div><span>VAT</span><span>${money(tax)}</span></div>`
    + `<div class="net"><span>ยอดคืนรวม VAT</span><span>${money(after)}</span></div>`;
}
function openReturnDlg(data){
  const h = data.receipt || {};
  returnState.receiptId = h.receipt_id;
  returnState.isVat = Number(h.tax||0) > 0 || ['inclusive','exclusive'].includes(String(h.vat_mode||'')) || Number(h.vat||0) > 0;
  returnState.lines = (data.lines||[]).filter(ln => Number(ln.returnable_qty||0) > 0).map(ln => ({
    ...ln,
    return_qty: 0,
    selected: false,
  }));
  el('retTitle').textContent = 'คืน / เคลม · ' + (histBillNo(h) || h.short_id || '');
  el('retModeReturn').checked = true;
  el('retReason').value = '';
  el('retReopenPo').checked = false;
  el('retErr').hidden = true;
  syncRetModeUi();
  const body = el('retLines');
  body.innerHTML = '';
  returnState.lines.forEach((ln, idx)=>{
    const tr = document.createElement('tr');
    const maxQ = Number(ln.returnable_qty||0);
    tr.innerHTML = `<td><input type="checkbox" data-ret-sel="${idx}"/></td>
      <td><strong>${esc(ln.bcode||'')}</strong><div class="meta">บรรทัด ${esc(ln.line_no ?? '')} · ${esc(ln.descr||'')}${retUnitCost(ln) > 0 ? '' : ' · ของแถม'}</div></td>
      <td class="num">${histQty(ln.received_qty != null ? ln.received_qty : ln.qty)}</td>
      <td class="num">${histQty(ln.returned_qty)}</td>
      <td class="num">${histQty(ln.claim_open_qty)}</td>
      <td class="num">${histQty(maxQ)}</td>
      <td class="num"><input type="number" min="0" step="any" max="${maxQ}" value="0" data-ret-qty="${idx}" style="width:5rem;text-align:right"/></td>
      <td class="num" data-ret-price="${idx}">${retBillPrice(ln).toLocaleString('th-TH',{minimumFractionDigits:2,maximumFractionDigits:4})}</td>`;
    body.appendChild(tr);
    const sel = tr.querySelector('[data-ret-sel]');
    const qtyInp = tr.querySelector('[data-ret-qty]');
    sel.onchange = ()=>{
      ln.selected = sel.checked;
      if(sel.checked && !(Number(ln.return_qty)>0)){
        ln.return_qty = maxQ;
        qtyInp.value = String(maxQ);
      }
      if(!sel.checked){ ln.return_qty = 0; qtyInp.value = '0'; }
      retUpdateTotals();
    };
    qtyInp.oninput = ()=>{
      let q = Number(qtyInp.value||0);
      if(q < 0) q = 0;
      if(q > maxQ) q = maxQ;
      ln.return_qty = q;
      ln.selected = q > 0;
      sel.checked = q > 0;
      retUpdateTotals();
    };
  });
  if(!returnState.lines.length) body.innerHTML = '<tr><td colspan="8" class="meta">ไม่มีรายการที่คืน/เคลมได้</td></tr>';
  syncRetModeUi();
  retUpdateTotals();
  el('returnDlg').showModal();
}
async function submitReturn(){
  const err = el('retErr');
  err.hidden = true;
  const mode = retMode();
  const reason = el('retReason').value.trim();
  if(!reason){
    err.textContent = mode === 'claim' ? 'กรอกเหตุผลการเคลม' : 'กรอกเหตุผลการคืนสินค้า';
    err.hidden = false; return;
  }
  const chosen = returnState.lines.filter(ln => ln.selected && Number(ln.return_qty||0) > 0);
  if(mode !== 'claim' && chosen.length && !(chosen.reduce((s, ln)=> s + retLineAmount(ln), 0) > 0)){
    err.textContent = 'รายการที่เลือกเป็นของแถม (ราคา 0) ไม่มียอดให้ลดหนี้ — เลือกรายการที่จ่ายเงินร่วมด้วย หรือใช้ เคลม';
    err.hidden = false; return;
  }
  const lines = chosen.map(ln => ({ line_no: Number(ln.line_no), qty: Number(ln.return_qty) }));
  if(!lines.length){
    err.textContent = mode === 'claim' ? 'เลือกรายการและจำนวนที่ต้องการเคลม' : 'เลือกรายการและจำนวนที่ต้องการคืน';
    err.hidden = false; return;
  }
  el('retSubmit').disabled = true;
  try{
    const path = mode === 'claim' ? '/claim' : '/return';
    const body = mode === 'claim'
      ? { lines, reason }
      : { lines, reason, reopen_po: !!el('retReopenPo').checked };
    const data = await api('/receipts/' + encodeURIComponent(returnState.receiptId) + path, {
      method:'POST',
      body: JSON.stringify(body),
    });
    const warn = (data.warnings||[]).join(' · ');
    let msg;
    if(mode === 'claim'){
      const c = data.claim || {};
      msg = (c.wn_billno ? ('เคลมแล้ว · ' + c.wn_billno) : 'บันทึกการเคลมแล้ว');
    }else{
      const cn = data.credit_note || {};
      msg = (cn.cn_billno ? ('คืนสินค้าแล้ว · ' + cn.cn_billno) : 'บันทึกการคืนสินค้าแล้ว');
    }
    showBanner(msg + (warn ? ' · ' + warn : ''));
    el('returnDlg').close();
    el('historyDlg').close();
    await loadHistory();
    if(returnState.receiptId){
      await openHistoryDetail({ receipt_id: returnState.receiptId, pimas_billno: (data.receipt||{}).pimas_billno });
    }
  }catch(e){
    err.textContent = e.message || String(e);
    err.hidden = false;
  }finally{
    el('retSubmit').disabled = false;
  }
}

function claimLineOpen(ln){
  return Math.max(0, Number(ln.qty_claimed||0) - Number(ln.qty_received||0) - Number(ln.qty_credited||0));
}
const claimCreditState = { claimId: null, lines: [] };
function resetClaimCreditDlg(){
  claimCreditState.claimId = null;
  claimCreditState.lines = [];
  el('claimCreditLines').innerHTML = '';
  el('claimCreditReason').value = '';
  el('claimCreditErr').hidden = true;
  el('claimCreditSubmit').disabled = false;
}
async function openClaimCreditDlg(claimId){
  const data = await api('/claims/' + encodeURIComponent(claimId));
  const c = data.claim || {};
  resetClaimCreditDlg();
  claimCreditState.claimId = c.claim_id;
  claimCreditState.lines = (c.lines||[]).map(ln => {
    const openQ = claimLineOpen(ln);
    return { ...ln, open_qty: openQ, credit_qty: 0, selected: false };
  }).filter(ln => Number(ln.open_qty) > 0);
  el('claimCreditTitle').textContent = 'เปลี่ยนเคลมเป็นคืนสินค้า · ' + (c.wn_billno || '');
  el('claimCreditHead').textContent = queueBits([
    c.source_pimas_billno ? ('บิลซื้อ ' + c.source_pimas_billno) : '',
    c.vendor_name || c.vendor_acctno || '',
    c.reason || '',
  ]);
  el('claimCreditReason').value = c.reason || 'บริษัทออกใบลดหนี้แทนการส่งของทดแทน';
  const body = el('claimCreditLines');
  body.innerHTML = '';
  claimCreditState.lines.forEach((ln, idx)=>{
    const tr = document.createElement('tr');
    const maxQ = Number(ln.open_qty||0);
    const cost = Number(ln.unit_cost||0);
    tr.innerHTML = `<td><input type="checkbox" data-cc-sel="${idx}"/></td>
      <td><strong>${esc(ln.bcode||'')}</strong><div class="meta">${esc(ln.descr||'')}</div></td>
      <td class="num">${histQty(ln.qty_claimed)}</td>
      <td class="num">${histQty(ln.qty_received)}</td>
      <td class="num">${histQty(maxQ)}</td>
      <td class="num"><input type="number" min="0" step="any" max="${maxQ}" value="0" data-cc-qty="${idx}" style="width:5rem;text-align:right"/></td>
      <td class="num">${cost.toLocaleString('th-TH',{minimumFractionDigits:2,maximumFractionDigits:4})}</td>`;
    body.appendChild(tr);
    const sel = tr.querySelector('[data-cc-sel]');
    const qtyInp = tr.querySelector('[data-cc-qty]');
    sel.onchange = ()=>{
      ln.selected = sel.checked;
      if(sel.checked && !(Number(ln.credit_qty)>0)){ ln.credit_qty = maxQ; qtyInp.value = String(maxQ); }
      if(!sel.checked){ ln.credit_qty = 0; qtyInp.value = '0'; }
    };
    qtyInp.oninput = ()=>{
      let q = Number(qtyInp.value||0);
      if(q < 0) q = 0;
      if(q > maxQ) q = maxQ;
      ln.credit_qty = q;
      ln.selected = q > 0;
      sel.checked = q > 0;
    };
  });
  if(!claimCreditState.lines.length) body.innerHTML = '<tr><td colspan="7" class="meta">ไม่มีจำนวนเคลมค้าง</td></tr>';
  el('claimCreditDlg').showModal();
}
async function submitClaimCredit(){
  const err = el('claimCreditErr');
  err.hidden = true;
  const reason = String(el('claimCreditReason').value||'').trim();
  const lines = claimCreditState.lines
    .filter(ln => ln.selected && Number(ln.credit_qty||0) > 0)
    .map(ln => ({ line_no: Number(ln.line_no), qty: Number(ln.credit_qty) }));
  if(!lines.length){ err.textContent = 'ระบุจำนวนที่เปลี่ยนเป็นคืนสินค้า'; err.hidden = false; return; }
  if(!reason){ err.textContent = 'กรอกเหตุผล'; err.hidden = false; return; }
  el('claimCreditSubmit').disabled = true;
  try{
    const data = await api('/claims/' + encodeURIComponent(claimCreditState.claimId) + '/credit-note', {
      method:'POST',
      body: JSON.stringify({ lines, reason }),
    });
    const warn = (data.warnings||[]).join(' · ');
    const cn = data.cn_billno || ((data.credit_note||{}).cn_billno) || '';
    showBanner((cn ? ('ปิดเคลมด้วยใบลดหนี้ · ' + cn + ' · ไม่ตัดสต็อกซ้ำ') : 'บันทึกใบลดหนี้แล้ว') + (warn ? ' · ' + warn : ''));
    el('claimCreditDlg').close();
    if(el('historyDlg').open) el('historyDlg').close();
    await loadQueue().catch(()=>{});
    await loadHistory().catch(()=>{});
    await loadStatusBar().catch(()=>{});
  }catch(e){
    err.textContent = e.message || String(e);
    err.hidden = false;
    el('claimCreditSubmit').disabled = false;
  }
}
let returnClaimState = { id: null };
function resetReturnClaimDlg(){
  returnClaimState = { id: null };
  el('returnClaimErr').hidden = true;
  el('returnClaimErr').textContent = '';
  el('returnClaimSubmit').disabled = false;
  el('returnClaimLines').innerHTML = '';
  el('returnClaimReason').value = '';
}
async function openReturnClaimDlg(creditNoteId){
  resetReturnClaimDlg();
  const data = await api('/credit-notes/' + encodeURIComponent(creditNoteId));
  const cn = data.credit_note || {};
  if(String(cn.kind||'') !== 'return' || String(cn.vendor_cn_no||'').trim() || String(cn.status||'') === 'canceled'){
    throw new Error('ใบนี้เปลี่ยนเป็นเคลมไม่ได้');
  }
  returnClaimState = { id: creditNoteId };
  el('returnClaimTitle').textContent = 'เปลี่ยนคืนสินค้าเป็นเคลม · ' + (cn.cn_billno || '');
  el('returnClaimHead').textContent = queueBits([
    cn.source_pimas_billno ? ('บิลซื้อ ' + cn.source_pimas_billno) : '',
    cn.vendor_name || cn.vendor_acctno || '',
    cn.reason || '',
  ]);
  el('returnClaimReason').value = cn.reason || '';
  const body = el('returnClaimLines');
  body.innerHTML = '';
  (cn.lines||[]).forEach(ln => {
    if(!ln || !ln.bcode || !(Number(ln.qty||0) > 0)) return;
    const tr = document.createElement('tr');
    tr.innerHTML = `<td><strong>${esc(ln.bcode||'')}</strong><div class="meta">${esc(ln.descr||'')}</div></td>
      <td class="num">${histQty(ln.qty)}</td>`;
    body.appendChild(tr);
  });
  if(!body.children.length) body.innerHTML = '<tr><td colspan="2" class="meta">ไม่มีรายการ</td></tr>';
  el('returnClaimDlg').showModal();
}
async function submitReturnClaim(){
  const err = el('returnClaimErr');
  err.hidden = true;
  const reason = String(el('returnClaimReason').value||'').trim();
  if(!reason){ err.textContent = 'กรอกเหตุผลการเคลม'; err.hidden = false; return; }
  if(!returnClaimState.id){ err.textContent = 'ไม่พบใบลดหนี้'; err.hidden = false; return; }
  el('returnClaimSubmit').disabled = true;
  try{
    const data = await api('/credit-notes/' + encodeURIComponent(returnClaimState.id) + '/claim', {
      method:'POST',
      body: JSON.stringify({ reason }),
    });
    const warn = (data.warnings||[]).join(' · ');
    const wn = data.wn_billno || ((data.claim||{}).wn_billno) || '';
    showBanner((wn ? ('เปลี่ยนเป็นเคลม · ' + wn) : 'เปลี่ยนเป็นเคลมแล้ว') + (warn ? ' · ' + warn : ''));
    el('returnClaimDlg').close();
    if(el('historyDlg').open) el('historyDlg').close();
    await loadQueue().catch(()=>{});
    await loadHistory().catch(()=>{});
    await loadStatusBar().catch(()=>{});
  }catch(e){
    err.textContent = e.message || String(e);
    err.hidden = false;
    el('returnClaimSubmit').disabled = false;
  }
}
let cnCancelState = { id: null };
function resetCnCancelDlg(){
  cnCancelState = { id: null };
  el('cnCancelErr').hidden = true;
  el('cnCancelErr').textContent = '';
  el('cnCancelSubmit').disabled = false;
  el('cnCancelReason').value = '';
}
async function openCnCancelDlg(creditNoteId){
  if(!CAN_UNLOCK) throw new Error('ยกเลิกใบลดหนี้ได้เฉพาะ admin หรือ exec');
  resetCnCancelDlg();
  const data = await api('/credit-notes/' + encodeURIComponent(creditNoteId));
  const cn = data.credit_note || {};
  if(String(cn.status||'') === 'canceled') throw new Error('ใบลดหนี้นี้ยกเลิกแล้ว');
  if(String(cn.vendor_cn_no||'').trim()) throw new Error('กรอกเลขใบลดหนี้เจ้าหนี้แล้ว — ยกเลิกไม่ได้');
  cnCancelState = { id: creditNoteId };
  el('cnCancelTitle').textContent = 'ยกเลิกใบลดหนี้ · ' + (cn.cn_billno || '');
  el('cnCancelHead').textContent = queueBits([
    cn.source_pimas_billno ? ('บิลซื้อ ' + cn.source_pimas_billno) : '',
    cn.vendor_name || cn.vendor_acctno || '',
    cn.reason || '',
  ]);
  el('cnCancelDlg').showModal();
}
async function submitCnCancel(){
  const err = el('cnCancelErr');
  err.hidden = true;
  const reason = String(el('cnCancelReason').value||'').trim();
  if(!reason){ err.textContent = 'กรอกเหตุผลการยกเลิกใบลดหนี้'; err.hidden = false; return; }
  if(!cnCancelState.id){ err.textContent = 'ไม่พบใบลดหนี้'; err.hidden = false; return; }
  el('cnCancelSubmit').disabled = true;
  try{
    const data = await api('/credit-notes/' + encodeURIComponent(cnCancelState.id) + '/cancel', {
      method:'POST',
      body: JSON.stringify({ reason }),
    });
    const warn = (data.warnings||[]).join(' · ');
    const cn = data.cn_billno || ((data.credit_note||{}).cn_billno) || '';
    showBanner((cn ? ('ยกเลิกใบลดหนี้ · ' + cn) : 'ยกเลิกใบลดหนี้แล้ว') + (warn ? ' · ' + warn : ''));
    el('cnCancelDlg').close();
    if(el('historyDlg').open) el('historyDlg').close();
    await loadQueue().catch(()=>{});
    await loadHistory().catch(()=>{});
    await loadStatusBar().catch(()=>{});
  }catch(e){
    err.textContent = e.message || String(e);
    err.hidden = false;
    el('cnCancelSubmit').disabled = false;
  }
}

async function openClaimRecvDlg(claimId){
  const data = await api('/claims/' + encodeURIComponent(claimId));
  const c = data.claim || {};
  resetClaimRecvDlg();
  claimRecvState.claimId = c.claim_id;
  claimRecvState.lines = (c.lines||[]).map(ln => {
    const openQ = claimLineOpen(ln);
    return { ...ln, open_qty: openQ, recv_qty: 0, selected: false };
  }).filter(ln => Number(ln.open_qty) > 0);
  el('claimRecvTitle').textContent = 'รับของเคลม · ' + (c.wn_billno || '');
  el('claimRecvHead').textContent = queueBits([
    c.source_pimas_billno ? ('บิลซื้อ ' + c.source_pimas_billno) : '',
    c.vendor_name || c.vendor_acctno || '',
    c.reason || '',
  ]);
  const body = el('claimRecvLines');
  body.innerHTML = '';
  claimRecvState.lines.forEach((ln, idx)=>{
    const tr = document.createElement('tr');
    const maxQ = Number(ln.open_qty||0);
    tr.innerHTML = `<td><input type="checkbox" data-cr-sel="${idx}"/></td>
      <td><strong>${esc(ln.bcode||'')}</strong><div class="meta">${esc(ln.descr||'')}</div></td>
      <td class="num">${histQty(ln.qty_claimed)}</td>
      <td class="num">${histQty(ln.qty_received)}</td>
      <td class="num">${histQty(maxQ)}</td>
      <td class="num"><input type="number" min="0" step="any" max="${maxQ}" value="0" data-cr-qty="${idx}" style="width:5rem;text-align:right"/></td>
      <td class="num">${Number(ln.unit_cost||0).toLocaleString('th-TH',{minimumFractionDigits:2,maximumFractionDigits:4})}</td>`;
    body.appendChild(tr);
    const sel = tr.querySelector('[data-cr-sel]');
    const qtyInp = tr.querySelector('[data-cr-qty]');
    sel.onchange = ()=>{
      ln.selected = sel.checked;
      if(sel.checked && !(Number(ln.recv_qty)>0)){ ln.recv_qty = maxQ; qtyInp.value = String(maxQ); }
      if(!sel.checked){ ln.recv_qty = 0; qtyInp.value = '0'; }
    };
    qtyInp.oninput = ()=>{
      let q = Number(qtyInp.value||0);
      if(q < 0) q = 0;
      if(q > maxQ) q = maxQ;
      ln.recv_qty = q;
      ln.selected = q > 0;
      sel.checked = q > 0;
    };
  });
  if(!claimRecvState.lines.length) body.innerHTML = '<tr><td colspan="7" class="meta">ไม่มีจำนวนค้างรับ</td></tr>';
  el('claimRecvDlg').showModal();
}
function showClaimRecvSuccess(data){
  const dn = data.dn_billno || '';
  const stickers = (data.sticker_lines || []).filter(ln => Number(ln.qty) > 0);
  claimRecvState.stickerReceiptId = data.receipt_id || null;
  claimRecvState.stickerBillno = dn || null;
  claimRecvState.stickerLines = stickers;
  el('claimRecvForm').hidden = true;
  el('claimRecvSuccess').hidden = false;
  el('claimRecvTitle').textContent = 'รับของเคลมสำเร็จ' + (dn ? (' · ' + dn) : '');
  const copies = stickers.reduce((s, ln) => s + Math.max(0, Math.round(Number(ln.qty)||0)), 0);
  el('claimRecvSuccessMsg').textContent = dn
    ? ('รับของเคลมแล้ว · ' + dn + (copies ? (' · พิมพ์ได้ ' + copies + ' ดวงตามจำนวนที่รับรอบนี้') : '') + ' — กรอกเลข DN เจ้าหนี้ได้ที่ รอจัดการ → รอเลข DN')
    : 'บันทึกรับของเคลมแล้ว';
  el('claimRecvPrintBc').hidden = !(claimRecvState.stickerReceiptId && stickers.length);
}
async function submitClaimRecv(){
  const err = el('claimRecvErr');
  err.hidden = true;
  const lines = claimRecvState.lines
    .filter(ln => ln.selected && Number(ln.recv_qty||0) > 0)
    .map(ln => ({ line_no: Number(ln.line_no), qty: Number(ln.recv_qty), bcode: ln.bcode }));
  if(!lines.length){ err.textContent = 'ระบุจำนวนที่รับของเคลม'; err.hidden = false; return; }
  el('claimRecvSubmit').disabled = true;
  try{
    const data = await api('/claims/' + encodeURIComponent(claimRecvState.claimId) + '/receive', {
      method:'POST',
      body: JSON.stringify({ lines }),
    });
    const warn = (data.warnings||[]).join(' · ');
    const dnMsg = data.dn_billno
      ? ('รับของเคลมแล้ว · ' + data.dn_billno + ' — กรอกเลข DN เจ้าหนี้ได้ที่ รอจัดการ → รอเลข DN')
      : 'บันทึกรับของเคลมแล้ว';
    showBanner(dnMsg + (warn ? ' · ' + warn : ''));
    if(el('historyDlg').open) el('historyDlg').close();
    await loadQueue().catch(()=>{});
    await loadHistory().catch(()=>{});
    await loadStatusBar().catch(()=>{});
    showClaimRecvSuccess(data);
  }catch(e){
    err.textContent = e.message || String(e);
    err.hidden = false;
    el('claimRecvSubmit').disabled = false;
  }
}

async function recoverConfirming(receiptId){
  if(!window.confirm(
    'กู้บิลที่ค้างสถานะกำลังยืนยัน?\n'
    + 'ระบบจะตรวจ PARTS9 ก่อน — ถ้าบันทึกแล้วจะซิงค์เป็นรับเข้าแล้ว\n'
    + 'ถ้ายังไม่บันทึกจะปลดเป็นร่างให้คีย์/ยืนยันต่อ (ไม่ซ้ำสต็อก/เจ้าหนี้)'
  )) return;
  const data = await api('/receipts/' + encodeURIComponent(receiptId) + '/recover', {method:'POST', body:'{}'});
  const msg = data.message || (data.action === 'synced_confirmed' ? 'ซิงค์รับเข้าแล้ว' : 'ปลดเป็นร่างแล้ว');
  showBanner(msg);
  await loadHistory().catch(()=>{});
  if(data.action === 'released_to_draft' && data.receipt){
    await resumeDraft(data.receipt.receipt_id || receiptId);
  }
}

async function resumeDraft(receiptId){
  if(state.amendId || (state.draftLines.length && !state.confirmed)){
    if(!window.confirm('มีบิลที่กำลังคีย์อยู่ — การเปิดบิลร่างนี้จะล้างข้อมูลที่คีย์ไว้ ต้องการดำเนินการต่อหรือไม่?')) return;
  }
  const r = await api('/receipts/' + encodeURIComponent(receiptId));
  if(r.status !== 'draft' && r.status !== 'dry_run'){
    throw new Error('เปิดต่อได้เฉพาะบิลร่าง');
  }
  resetToVendorSelect();
  state.vendor = {acctno: r.vendor_acctno, name: r.vendor_name || r.vendor_acctno};
  state.receiptId = r.receipt_id;
  state.extractionId = r.extraction_id || null;
  state.amendId = null;
  state.pimasBillno = null;
  state.confirmed = false;
  state.recvStep = 3;
  state.poPulled = true;
  el('docType').value = (r.doc_type === 'non_vat' || r.vat_mode === 'non_vat') ? 'non_vat' : (r.doc_type === 'delivery_note' ? 'delivery_note' : 'tax_invoice');
  el('priceBasis').value = r.vat_mode === 'exclusive' ? 'exclusive' : 'inclusive';
  setVendorBillno(r.vendor_billno || '');
  el('vendorBillDate').value = isoToDmy(r.vendor_bill_date);
  el('receiveDate').value = isoToDmy(r.receive_date) || todayDmy();
  el('payMethod').value = r.pay_method === 'cash' ? 'cash' : 'credit';
  el('extraDiscounts').innerHTML = '';
  const chain = Array.isArray(r.header_discounts) && r.header_discounts.length > 1 ? r.header_discounts : null;
  if(chain){
    el('billDiscType').value = chain[0].type === 'pct' ? 'pct' : 'baht';
    el('billDiscount').value = chain[0].value || 0;
    chain.slice(1).forEach(c => addDiscountRow(c.type, c.value));
  }else{
    el('billDiscType').value = String(r.header_discount_type||'').toLowerCase().startsWith('p') ? 'pct' : 'baht';
    el('billDiscount').value = r.header_discount_value || 0;
  }
  el('billNet').value = r.bill_net != null ? fmtMoneyIn(r.bill_net) : '';
  state.acceptRounding = Number(r.net_adjust||0) !== 0;
  state.draftLines = (r.lines||[]).map(ln => lineFromReceipt(r, ln));
  state.selectedPos = new Set(state.draftLines.map(ln => String(ln.po_docno||'').trim()).filter(Boolean));
  assignPoSeq();
  state.lineFilter = 'all';
  el('btnConfirm').disabled = false; el('btnSaveDraft').disabled = false; el('btnCancelBill').disabled = false;
  el('draftErr').hidden = true;
  syncAmendMode();
  el('historyDlg').close();
  setTab('receive');
  openDraft();
  loadOpenPos().catch(()=>{});
  showBanner('เปิดบิลร่าง ' + (r.short_id || '') + ' แล้ว — ตรวจรายการแล้วกดยืนยันรับเข้าได้');
}

async function openHistoryDetail(r){
  /* viewing is read-only: GET only; never touches stock / PO / cost / AP (editing goes through unlock → resumeEditing) */
  const data = await api('/receipts/' + encodeURIComponent(r.receipt_id) + '/detail');
  const h = data.receipt || {};
  const confirmed = h.status === 'confirmed';
  const editing = h.status === 'editing';
  const resumable = h.status === 'draft' || h.status === 'dry_run';
  el('hdTitle').textContent = 'รายละเอียดบิลรับสินค้า ' + (histBillNo(h) || histBillNo(r) || h.short_id || '');
  el('hdNote').textContent = confirmed
    ? (histWaitingTax(h)
      ? (data.tax_invoice_matched
        ? 'บิลรอใบกำกับภาษี — จับคู่ใบกำกับแล้ว (เอกสาร VAT แยกจาก GR) · ปลดล็อกแก้ไข/คืนสินค้าตามสิทธิ์'
        : 'บิลรอใบกำกับภาษี — จับคู่ใบกำกับได้ที่แท็บรอจัดการ (อย่าเปลี่ยนประเภทบิล) · หรือปลดล็อกแก้ไข/คืนสินค้าตามสิทธิ์')
      : (data.can_unlock
        ? 'บิลที่ยืนยันรับเข้าแล้ว — กด "ปลดล็อกแก้ไข" (admin/exec) เพื่อให้คีย์แก้ได้ · หรือ "คืนสินค้า" เพื่อตัดสต็อก+ใบลดหนี้'
        : 'บิลที่ยืนยันรับเข้าแล้ว — การดูไม่เปลี่ยนแปลงสต็อก PO ทุน หรือเจ้าหนี้ · ปลดล็อกแก้ไขได้เฉพาะ admin/exec'))
    : (editing
      ? 'บิลปลดล็อกแก้ไขแล้ว — กด "ทำรายการต่อ" เพื่อคีย์แก้ แล้วบันทึกการแก้ไข (ปรับ PARTS9 เฉพาะส่วนต่าง)'
      : (data.can_recover
        ? 'บิลค้างสถานะกำลังยืนยัน — กด "กู้บิลค้างยืนยัน" เพื่อตรวจ PARTS9 แล้วปลดเป็นร่างหรือซิงค์รับเข้า (ไม่ซ้ำสต็อก/เจ้าหนี้)'
        : (resumable
          ? 'บิลร่าง — กด "ทำรายการต่อ" เพื่อกลับไปคีย์และยืนยันบิลเดิม (ไม่สร้างบิลใหม่)'
          : 'ดูอย่างเดียว — ไม่เปลี่ยนแปลงสต็อก PO ทุน หรือเจ้าหนี้')));
  el('hdResume').hidden = !(resumable || data.can_resume_edit);
  el('hdResume').textContent = editing || data.can_resume_edit ? 'ทำรายการต่อ' : 'ทำรายการต่อ';
  el('hdResume').onclick = ()=> (editing || data.can_resume_edit
    ? resumeEditing(h.receipt_id || r.receipt_id)
    : resumeDraft(h.receipt_id || r.receipt_id)).catch(err=> showBanner(err.message||String(err), true));
  el('hdBillno').hidden = !data.can_edit_billno;
  el('hdBillno').onclick = ()=> editVendorBillno(h).catch(failFromHistoryDlg);
  el('hdUnlock').hidden = !data.can_unlock;
  el('hdUnlock').onclick = ()=> unlockThenEdit(h.receipt_id || r.receipt_id).catch(err=> showBanner(err.message||String(err), true));
  el('hdLock').hidden = !data.can_lock;
  el('hdLock').onclick = ()=> lockEditing(h.receipt_id || r.receipt_id).catch(err=> showBanner(err.message||String(err), true));
  el('hdAmend').hidden = true;
  el('hdRecover').hidden = !data.can_recover;
  el('hdRecover').onclick = ()=> recoverConfirming(h.receipt_id || r.receipt_id).catch(err=> showBanner(err.message||String(err), true));
  el('hdReturn').hidden = !(data.can_return || data.can_claim);
  el('hdReturn').onclick = ()=> openReturnDlg(data);
  renderAmendLog(data.amendments);
  renderReturnHistory(data.returns, data.claims);
  const vatMode = {inclusive:'รวม VAT', exclusive:'แยก VAT', non_vat:'ไม่มี VAT'}[h.vat_mode] || (h.vat_mode || '-');
  const docTypeLabel = HIST_DOC_TYPE[h.doc_type] || h.doc_type || '-';
  const statusLabel = data.status_label || histDisplayStatus(h);
  const fields = [
    ['เลขที่บิลเจ้าหนี้', histVendorBillNo(h) || '-'],
    ['เลข BN', histBillNo(h) || '-'],
    ['สถานะ', statusLabel],
    ['ประเภทบิล', docTypeLabel],
    ['วันที่รับ', isoToDmy(h.receive_date) || '-'],
    ['เจ้าหนี้', ((h.vendor_acctno||'') + (h.vendor_name ? ' · ' + h.vendor_name : '')) || '-'],
    ['วันที่บิลเจ้าหนี้', isoToDmy(h.vendor_bill_date) || '-'],
    ['ผู้รับเข้า', h.receiver || h.created_by || '-'],
    ['VAT', vatMode],
    ['PO', (h.po_docnos||[]).join(', ') || '-'],
    ['หมายเหตุ', h.notes || '-'],
  ];
  el('hdHead').innerHTML = fields.map(([k,v])=> `<div><span class="meta">${esc(k)}</span><div>${esc(v)}</div></div>`).join('');
  const body = el('hdLines');
  body.innerHTML = '';
  (data.lines||[]).forEach(ln=>{
    const tr = document.createElement('tr');
    const unitCost = ln.unit_cost_4dp != null ? ln.unit_cost_4dp : ln.cost;
    const billQty = ln.bill_qty != null ? ln.bill_qty : ln.qty;
    const recvQty = ln.received_qty != null ? ln.received_qty : billQty;
    const total = ln.line_total_2dp != null ? ln.line_total_2dp : (ln.entry_total_inc_vat != null ? ln.entry_total_inc_vat : ln.amount);
    const price = Number(billQty) > 0 && total != null ? Number(total) / Number(billQty) : unitCost;
    const hold = ln.status === 'hold';
    const retBits = [];
    if(Number(ln.returned_qty||0) > 0) retBits.push('คืนแล้ว ' + histQty(ln.returned_qty));
    if(Number(ln.claim_open_qty||0) > 0) retBits.push('เคลมค้าง ' + histQty(ln.claim_open_qty));
    else if(Number(ln.claimed_qty||0) > 0) retBits.push('เคลมแล้ว ' + histQty(ln.claimed_qty));
    if(Number(ln.returnable_qty||0) > 0) retBits.push('ทำได้ ' + histQty(ln.returnable_qty));
    const retMeta = retBits.length ? (' · ' + retBits.join(' / ')) : '';
    tr.innerHTML = `<td>${esc(ln.line_no ?? '')}</td>
      <td><strong>${esc(ln.bcode||'')}</strong><div class="meta">${esc(ln.descr||'')}${hold ? ' · <span class="chip hold">ค้างตรวจ' + (ln.hold_reason ? ': ' + esc(ln.hold_reason) : '') + '</span>' : ''}${retMeta}</div></td>
      <td class="num">${histQty(billQty)}</td>
      <td class="num">${histQty(ln.free_qty)}</td>
      <td class="num">${histQty(recvQty)}</td>
      <td>${esc(ln.ui||'')}</td>
      <td class="num">${price != null ? money(price) : '-'}</td>
      <td class="num">${histLineDiscount(ln)}</td>
      <td class="num">${unitCost != null ? Number(unitCost).toLocaleString('th-TH',{minimumFractionDigits:2,maximumFractionDigits:4}) : '-'}</td>
      <td class="num">${money(total)}</td>
      <td class="num">${ln.line_vat_2dp != null ? money(ln.line_vat_2dp) : '-'}</td>
      <td>${esc(ln.po_docno||'-')}</td>
      <td><span class="chip ${ln.store_status==='done'?'ok':(ln.store_status==='none'?'':'hold')}">${esc(STORE_STATUS[ln.store_status]||'-')}</span>${ln.store_status==='partial' ? `<div class="meta">${histQty(ln.stored_qty)} / ${histQty(ln.storable_qty)}</div>` : ''}</td>`;
    body.appendChild(tr);
  });
  if(!(data.lines||[]).length) body.innerHTML = '<tr><td colspan="13" class="meta">ไม่มีรายการสินค้า</td></tr>';
  const tot = [['ยอดก่อนส่วนลด', h.subtotal], ['ส่วนลด', h.discount], ['VAT', h.vat]];
  el('hdTotals').innerHTML = tot.map(([k,v])=> `<div><span>${esc(k)}</span><span>${money(v)}</span></div>`).join('')
    + `<div class="net"><span>ยอดสุทธิ</span><span>${money(h.net)}</span></div>`;
  el('historyDlg').showModal();
}

el('vendorQ').addEventListener('input', ()=>{
  clearTimeout(vendorTimer);
  vendorTimer = setTimeout(()=> searchVendors().catch(e=> showBanner(e.message, true)), 280);
});
el('vendorQ').addEventListener('keydown', e=>{
  if(e.key==='Enter'){ e.preventDefault(); clearTimeout(vendorTimer); searchVendors().catch(err=> showBanner(err.message, true)); }
  if(e.key==='Escape'){ el('vendorResults').classList.add('hidden'); }
});
document.addEventListener('click', (e)=>{
  if(!e.target.closest || !e.target.closest('.combo')) el('vendorResults').classList.add('hidden');
});
el('btnEditVendor').onclick = ()=> beginEditVendor();
el('btnCancelEditVendor').onclick = ()=> cancelEditVendor();
el('btnEditPo').onclick = ()=> beginEditPo();
el('btnBackToPo').onclick = ()=> beginEditPo();
el('btnResumeKeying').onclick = ()=>{
  if(!state.draftLines.length){ showBanner('ยังไม่มีรายการคีย์ไว้ — ดึงจาก PO หรือเพิ่มสินค้าก่อน', true); return; }
  state.poPulled = true;
  openDraft();
};
el('btnReloadPos').onclick = ()=> loadOpenPos().catch(e=> showBanner(e.message, true));
el('btnUsePos').onclick = ()=> useSelectedPos();
el('btnNewProduct').onclick = ()=> openAddProductDlg();
el('btnDraftNewProduct').onclick = ()=> openAddProductDlg();
el('apGo').onclick = ()=> searchAddProducts();
el('apQ').addEventListener('keydown', e=>{ if(e.key==='Enter'){ e.preventDefault(); searchAddProducts(); }});
el('apCreate').onclick = ()=> openNewProductDlg();
el('apClose').onclick = ()=> el('addProductDlg').close();
el('npSave').onclick = ()=> createNewProduct();
el('npCancel').onclick = ()=> closeNewProductDlg();
el('btnSaveProduct').onclick = ()=> saveEditProduct();
el('btnCancelEditProduct').onclick = ()=> closeEditProductDlg();
el('photoOverlay').onclick = ()=> closePhoto();
el('btnExtract').onclick = ()=> runExtract();
el('btnSaveDraft').onclick = ()=> saveDraft();
el('btnConfirm').onclick = ()=> confirmDraft();
el('btnAmend').onclick = ()=> submitAmend();
el('btnCancelAmend').onclick = ()=> cancelAmend().catch(e=> showBanner(e.message||String(e), true));
el('selAll').onchange = ()=>{
  const on = el('selAll').checked;
  state.draftLines.forEach(ln => { ln.selected = on; });
  state.acceptRounding = false;
  renderDraft();
};
el('lineFilter').onclick = (e)=>{
  const btn = e.target.closest('button[data-lf]');
  if(!btn) return;
  state.lineFilter = btn.dataset.lf || 'all';
  renderDraft();
};
el('btnCancelBill').onclick = ()=> cancelBill();
el('btnToStickers').onclick = ()=> setTab('stickers');
document.querySelectorAll('#stickerSubtabs button').forEach(b=> b.addEventListener('click', ()=> setStickerSub(b.dataset.sub)));
el('stickerSelAll').onchange = (e)=>{
  state.stickerSource.forEach(ln => { ln.selected = e.target.checked; });
  renderStickerLines();
};
el('btnHistory').onclick = ()=> loadHistory().catch(e=> showBanner(e.message, true));
el('historyQ').addEventListener('input', scheduleHistorySearch);
document.querySelectorAll('#historySubtabs button').forEach(b=>{
  b.addEventListener('click', ()=> setHistorySub(b.dataset.sub));
});
if(CAN_UNLOCK){
  el('subHistLegacy').hidden = false;
  el('btnLegacySearch').onclick = ()=>{
    legacyState.page = 1;
    loadLegacyBills({page: 1}).catch(e=> showBanner(e.message, true));
  };
  if(el('legacyKind')){
    el('legacyKind').onchange = ()=>{
      legacyState.page = 1;
      loadLegacyBills({page: 1}).catch(e=> showBanner(e.message, true));
    };
  }
  el('legacyQ').addEventListener('keydown', e=>{
    if(e.key==='Enter'){ e.preventDefault(); el('btnLegacySearch').click(); }
  });
}
el('stickerQ').addEventListener('input', ()=>{ renderStickerPending(); renderStickerJobs(); });
document.querySelectorAll('#historyTable th[data-sort]').forEach(th=>{
  th.onclick = ()=> histSetSort(th.dataset.sort);
});
el('hdClose').onclick = ()=> el('historyDlg').close();
el('retCancel').onclick = ()=> el('returnDlg').close();
el('retSubmit').onclick = ()=> submitReturn().catch(e=> showBanner(e.message||String(e), true));
el('retModeReturn').onchange = ()=> syncRetModeUi();
el('retModeClaim').onchange = ()=> syncRetModeUi();
el('claimRecvCancel').onclick = ()=> el('claimRecvDlg').close();
el('claimRecvDone').onclick = ()=> el('claimRecvDlg').close();
el('claimRecvPrintBc').onclick = ()=>{
  const rid = claimRecvState.stickerReceiptId;
  const bill = claimRecvState.stickerBillno;
  const lines = claimRecvState.stickerLines || [];
  el('claimRecvDlg').close();
  openClaimReceiveStickers(rid, bill, lines).catch(e=> showBanner(e.message||String(e), true));
};
el('claimRecvSubmit').onclick = ()=> submitClaimRecv().catch(e=> showBanner(e.message||String(e), true));
el('claimRecvDlg').addEventListener('close', ()=> resetClaimRecvDlg());
el('claimCreditCancel').onclick = ()=> el('claimCreditDlg').close();
el('claimCreditSubmit').onclick = ()=> submitClaimCredit().catch(e=> showBanner(e.message||String(e), true));
el('claimCreditDlg').addEventListener('close', ()=> resetClaimCreditDlg());
el('returnClaimCancel').onclick = ()=> el('returnClaimDlg').close();
el('returnClaimSubmit').onclick = ()=> submitReturnClaim().catch(e=> showBanner(e.message||String(e), true));
el('cnCancelBack').onclick = ()=> el('cnCancelDlg').close();
el('cnCancelSubmit').onclick = ()=> submitCnCancel().catch(e=> showBanner(e.message||String(e), true));
el('returnClaimDlg').addEventListener('close', ()=> resetReturnClaimDlg());
el('cnDocClose').onclick = ()=> closeCnDocModal();
el('cnDocDlg').addEventListener('close', ()=>{ el('cnDocFrame').src = 'about:blank'; cnDocState = { id: null, kind: 'credit_note' }; });
el('cnDocPrint').onclick = ()=>{
  if(!cnDocState.id) return;
  const url = cnDocState.kind === 'claim'
    ? claimPrintUrl(cnDocState.id)
    : cnPrintUrl(cnDocState.id);
  window.open(url, '_blank', 'noopener');
};
document.querySelectorAll('#queueKinds button').forEach(btn=>{
  btn.addEventListener('click', ()=>{
    setQueueKind(btn.dataset.qkind || '');
    loadQueue({page: 1}).catch(e=> showBanner(e.message, true));
  });
});
el('queueStatus').onchange = ()=> loadQueue({page: 1}).catch(e=> showBanner(e.message, true));
el('queueQ').addEventListener('input', ()=>{
  clearTimeout(queueSearchTimer);
  queueSearchTimer = setTimeout(
    ()=> loadQueue({page: 1}).catch(e=> showBanner(e.message, true)),
    300
  );
});
el('btnPreview').onclick = ()=> previewStickers().catch(e=> showBanner(e.message, true));
el('btnPrintDl').onclick = ()=> printStickers('download').catch(e=> showBanner(e.message, true));
el('btnPrintLan').onclick = ()=> printStickers('print').catch(e=> showBanner(e.message, true));
el('vendorBillno').addEventListener('input', ()=>{ onVendorBillnoInput(); clearVendorBillFieldErrors(); userChanged(); });
el('vendorBillno').addEventListener('paste', ()=> setTimeout(()=>{ onVendorBillnoInput(); clearVendorBillFieldErrors(); userChanged(); }, 0));
el('vendorBillno').addEventListener('blur', ()=>{ setVendorBillno(el('vendorBillno').value); });
el('vendorBillDate').addEventListener('input', ()=>{ clearVendorBillFieldErrors(); userChanged(); });
el('billDiscount').addEventListener('input', userChanged);
el('billDiscType').addEventListener('change', userChanged);
el('btnAddDisc').onclick = ()=>{ addDiscountRow('pct', 0).querySelector('input').focus(); userChanged(); };
el('billNet').addEventListener('input', userChanged);
el('docType').addEventListener('change', ()=>{ state.acceptRounding = false; clearVendorBillFieldErrors(); vatBasisChanged(); });
el('priceBasis').addEventListener('change', ()=>{ state.acceptRounding = false; vatBasisChanged(); });
el('btnAcceptRounding').onclick = ()=>{
  state.acceptRounding = true;
  runCalc().catch(e=> showCalcError(e));
};
document.querySelectorAll('input[data-dmy]').forEach(inp=>{
  inp.addEventListener('input', ()=> maskDmy(inp));
});
if (el('btnQueue')) el('btnQueue').onclick = ()=> loadQueue().catch(e=> showBanner(e.message, true));
loadStatusBar();
el('btnConfirm').addEventListener('click', ()=> setTimeout(loadStatusBar, 800));

(async function init(){
  try{
    const meta = await api('/meta');
    if(!meta.write_enabled) showBanner('โหมดปลอดภัย: ยังไม่เขียน PIMAS จนกว่าจะเปิด HQ_RECEIVE_PIMAS_WRITE_ENABLED');
    if(meta.sticker_printer_model) el('printerModel').value = meta.sticker_printer_model;
    const cfg = await api('/stickers/config');
    if(cfg.default_host) el('printerHost').value = cfg.default_host;
    if(savedPrinterModel()) el('printerModel').value = savedPrinterModel();
    if(savedPrinterHost()) el('printerHost').value = savedPrinterHost();
    el('printerModel').onchange = el('printerHost').onchange = rememberPrinter;
    el('printerHost').oninput = rememberPrinter;
    fetch('/tools/prn-printer/version', {credentials:'same-origin'})
      .then(r=>r.ok?r.json():null)
      .then(v=>{ if(v && v.version) el('prnHelperVer').textContent = '· v'+v.version; })
      .catch(()=>{});
    syncRecvSteps();
    /* Deep-link from pay-notes ดูบิลซื้อ: ?tab=history&q=BILLNO&open=1 */
    const sp = new URLSearchParams(location.search || '');
    const deepTab = (sp.get('tab') || '').trim().toLowerCase();
    const deepQ = (sp.get('q') || sp.get('billno') || '').trim();
    const deepOpen = sp.get('open') === '1' || sp.get('open') === 'true';
    if(deepTab === 'history' || deepQ){
      if(deepQ) el('historyQ').value = deepQ;
      setTab('history');
      await loadHistory({page: 1});
      if(deepOpen && histState.rows.length){
        const qLow = deepQ.toLowerCase();
        const exact = histState.rows.find(r => [
          r.pimas_billno, r.vendor_billno, r.kcw_billno, r.short_id
        ].some(v => String(v || '').trim().toLowerCase() === qLow))
          || (histState.rows.length === 1 ? histState.rows[0] : null);
        if(exact) await openHistoryDetail(exact).catch(()=>{});
      }
    }
  }catch(e){ showBanner(e.message || String(e), true); }
})();
</script>
</body>
</html>
"""
