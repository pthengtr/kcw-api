from __future__ import annotations

import hashlib
import json

from src.parts9_explorer.product_form import PRODUCT_FORM_CSS, PRODUCT_FORM_JS
from src.parts9_explorer.query import CATEGORY_LABELS, CODE1_LABELS, SIZE_LABELS

APP = "parts9-explorer"
SESSION_COOKIE = "kcw_parts9_explorer"
_HTML = r"""<!doctype html>
<html lang="th" data-theme="dark">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"/>
<meta name="theme-color" content="#0c1014" id="themeColor"/>
<title>ค้นหา</title>
<script>
(function () {
  try {
    var t = localStorage.getItem("kcw.parts9.theme");
    if (t !== "light" && t !== "dark") {
      t = window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
    }
    document.documentElement.setAttribute("data-theme", t);
  } catch (e) {}
})();
</script>
<link rel="preconnect" href="https://fonts.googleapis.com"/>
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin/>
<link href="https://fonts.googleapis.com/css2?family=Prompt:ital,wght@0,300;0,400;0,500;0,600;0,700;1,400&display=swap" rel="stylesheet"/>
<style>
:root {
  --acc:#65B5AE; --acc-soft:#203B3D; --rec-bg:#38291E; --rec-fg:#E4AA70; --ok:#3ecf8e; --down:#e25c5c; --warn:#e6b450; --pend:#f0a35a;
  --on-acc:#102D2C;
  --shell-max:1560px;
  --field-h:2.45rem; --field-pad-y:.48rem; --field-pad-x:.7rem;
  --field-radius:.45rem; --field-font:.95rem;
  --filter-h:2.05rem; --filter-font:.8rem; --filter-pad-y:.28rem; --filter-pad-x:.5rem;
}
html[data-theme="dark"] {
  color-scheme: dark;
  --acc:#65B5AE; --on-acc:#102D2C; --acc-soft:#203B3D; --rec-bg:#38291E; --rec-fg:#E4AA70;
  --bg:#0c1014; --header:rgba(12,16,20,.96); --card:#161d26; --line:#2a3542;
  --text:#e8eef4; --muted:#8b9aab; --heading:#c5d0da; --chip:#243040; --inset:#0a0e12;
  --detail-bg:#0c1014;
  --si:#7ec8ff; --pi:#f0c36e; --po:#9ad7b5; --pv:#d7a6ff; --rv:#8fe3d2;
  --st-pend-bg:#3a2a18; --st-ok-bg:#163328; --st-no-bg:#3a1c1c; --st-wait-bg:#2a3140;
}
html[data-theme="light"] {
  color-scheme: light;
  --acc:#176D70; --on-acc:#FFFFFF; --acc-soft:#E4F1EF; --rec-bg:#FAF0E5; --rec-fg:#934B1E;
  --bg:#f4f6f8; --header:rgba(255,255,255,.96); --card:#ffffff; --line:#d5dde6;
  --text:#1b2430; --muted:#5b6b7c; --heading:#334155; --chip:#e8eef4; --inset:#eef2f6;
  --detail-bg:#f4f6f8;
  --si:#1565c0; --pi:#b45309; --po:#0f7a4a; --pv:#7c3aed; --rv:#0f766e;
  --st-pend-bg:#fff3e0; --st-ok-bg:#e8f6ee; --st-no-bg:#fde8e8; --st-wait-bg:#e8eef4;
}
* { box-sizing:border-box; }
body { margin:0; font-family: Prompt, ui-sans-serif, system-ui, sans-serif; background:var(--bg); color:var(--text); }
header { position:sticky; top:0; z-index:5; background:var(--header); border-bottom:1px solid var(--line); padding:.45rem .75rem .5rem; }
.shell {
  width:100%; max-width:var(--shell-max); margin-left:auto; margin-right:auto;
  min-width:0;
}
header .shell { overflow-x:clip; }
.brand { display:flex; align-items:center; justify-content:space-between; gap:.5rem; margin:0 0 .35rem; }
.brand-title { flex:1; min-width:0; }
.brand-actions { display:flex; gap:.3rem; align-items:center; flex-shrink:0; }
.search-summary { font-size:.74rem; color:var(--muted); margin:.15rem 0 0; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; display:none; }
header.search-collapsed .search-summary { display:block; }
button.search-toggle { font-size:.78rem; padding:.35rem .55rem; white-space:nowrap; }
h1 { font-size:.95rem; margin:0; letter-spacing:.02em; font-weight:650; }
.row { display:flex; gap:.35rem; flex-wrap:wrap; align-items:center; }
.search-form { display:grid; gap:.35rem; align-items:end; grid-template-columns:minmax(0,1fr); max-width:100%; }
.search-main { min-width:0; width:100%; max-width:100%; display:flex; flex-direction:column; gap:.3rem; }
.search-main #productFilters { display:none; }
.search-main.mode-product #productFilters { display:grid; }
.product-filters { gap:.3rem; grid-template-columns:1fr; width:100%; }
@media (min-width:560px) {
  .product-filters { grid-template-columns:minmax(0,11rem) minmax(0,11rem); }
}
.search-main #codeSizePanel { display:none; }
.search-main.mode-code-size #q { display:none; }
.search-main.mode-code-size #codeSizePanel { display:flex; }
.search-actions { display:flex; flex-wrap:wrap; gap:.3rem; align-items:center; max-width:100%; }
#site { min-width:4.25rem; max-width:5.25rem; flex:0 0 auto; }
#searchBtn { flex:1; min-width:4.75rem; white-space:nowrap; }
#newProductBtn { white-space:nowrap; flex:0 0 auto; }
input[type=search], .field-inp, #code1, #site, #searchBtn {
  font: inherit; font-size:var(--field-font); line-height:1.25;
  min-height:var(--field-h); padding:var(--field-pad-y) var(--field-pad-x);
  border-radius:var(--field-radius); border:1px solid var(--line); background:var(--inset); color:var(--text);
}
#category, #sort {
  font: inherit; font-size:var(--filter-font); line-height:1.2;
  min-height:var(--filter-h); padding:var(--filter-pad-y) var(--filter-pad-x);
  border-radius:var(--field-radius); border:1px solid var(--line); background:var(--inset); color:var(--text);
}
input[type=search], .field-inp, #code1, #category, #sort, #site { width:100%; }
button, select { font: inherit; font-size:.84rem; padding:.4rem .55rem; border-radius:.4rem; border:1px solid var(--line); background:var(--chip); color:var(--text); }
#searchBtn { background:var(--acc); border-color:var(--acc); color:var(--on-acc); font-weight:650; font-size:var(--field-font); }
input[type=search] { -webkit-appearance:none; appearance:none; }
#q {
  width:100%; min-width:0; font-size:1rem; font-weight:500;
  min-height:2.65rem; padding:.55rem .8rem; border-radius:.5rem;
  border-color:color-mix(in srgb, var(--acc) 28%, var(--line));
  background:var(--card);
}
button.primary { background:var(--acc); border-color:var(--acc); color:var(--on-acc); font-weight:650; }
button#newProductBtn, button#manageProductBtn {
  background:transparent; border-color:var(--acc); color:var(--acc); font-weight:600;
}
button#newProductBtn:hover, button#manageProductBtn:hover { background:var(--acc-soft); }
button.theme { min-width:2.35rem; padding:.35rem .5rem; }
button#saveLQ { background:#21865D; border-color:#21865D; color:#fff; }
.code-size-panel { flex-direction:column; gap:.25rem; width:100%; }
.code-size-fields { display:grid; gap:.3rem; align-items:end; width:100%; grid-template-columns:1fr; }
.code-field { min-width:0; }
.size-fields { display:grid; gap:.3rem; grid-template-columns:1fr; min-width:0; }
.field { display:flex; flex-direction:column; gap:.12rem; min-width:0; }
.field-lbl { font-size:.68rem; color:var(--muted); line-height:1.15; }
.size-slot[hidden] { display:none !important; }
.code-size-hint { font-size:.72rem; margin:0; color:var(--muted); line-height:1.3; }
button.primary:disabled { opacity:.45; cursor:not-allowed; }
@media (min-width:560px) {
  .search-form { grid-template-columns:minmax(0,1fr) auto; }
  .search-actions { flex-wrap:nowrap; }
  #searchBtn { flex:0 0 auto; min-width:4.75rem; }
  .code-size-fields { grid-template-columns:1fr 1fr; }
  .code-field { grid-column:1 / -1; }
  .size-fields { grid-column:1 / -1; grid-template-columns:repeat(3,1fr); }
}
@media (min-width:768px) {
  .code-size-fields { grid-template-columns:minmax(8rem,1fr) repeat(3,minmax(4rem,1fr)); }
  .code-field { grid-column:auto; }
  .size-fields { display:contents; grid-column:auto; grid-template-columns:none; }
}
@media (min-width:880px) {
  .search-form { gap:.4rem; }
  .code-size-fields { grid-template-columns:minmax(9rem,1.05fr) repeat(3,minmax(4.5rem,1fr)); }
}
@media (max-width:879px) {
  .search-actions { width:100%; }
  label.chk { flex:0 1 auto; }
  header.search-collapsed { padding-bottom:.4rem; }
  header.search-collapsed .search-panel { display:none; }
  button.search-toggle { display:inline-flex; }
}
@media (min-width:880px) {
  button.search-toggle { display:none; }
  .search-summary { display:none !important; }
}
@media (max-width:559px) {
  .search-actions { width:100%; }
  #searchBtn { flex:1 1 auto; }
  #newProductBtn { flex:1 1 auto; }
}
.modes { display:flex; gap:.25rem; overflow-x:auto; padding:.1rem 0; margin-top:.35rem; -webkit-overflow-scrolling:touch; }
.modes button { white-space:nowrap; padding:.32rem .58rem; font-size:.74rem; border-radius:.35rem; }
.modes button.on { background:var(--acc-soft); border-color:var(--acc-soft); color:var(--acc); font-weight:700; }
.status-row { margin-top:.3rem; gap:.3rem; }
.status-row .badge { font-size:.66rem; padding:.1rem .35rem; }
.status-row .who { font-size:.7rem; margin-top:0; }
.badge { font-size:.72rem; padding:.15rem .45rem; border-radius:.4rem; background:var(--chip); color:var(--muted); }
.badge.ok { color:var(--ok); } .badge.down { color:var(--down); }
.badge.si { color:var(--si); } .badge.pi { color:var(--pi); } .badge.po { color:var(--po); }
.badge.pv { color:var(--pv); } .badge.rv { color:var(--rv); } .badge.iclow { color:var(--pend); }
.badge.ap { color:var(--acc); }
.badge.pending { background:var(--st-pend-bg); color:var(--pend); }
.badge.received { background:var(--st-ok-bg); color:var(--ok); }
.badge.canceled { background:var(--st-no-bg); color:var(--down); }
.badge.to_order { background:var(--st-wait-bg); color:var(--muted); }
.badge.should_order { background:var(--st-pend-bg); color:var(--pend); }
.badge.dead_stock { background:var(--st-no-bg); color:var(--down); }
.badge.in_iclow { background:var(--st-ok-bg); color:var(--ok); }
.ap-panels { display:grid; gap:1rem; margin-top:.75rem; }
@media (min-width:880px) { .ap-panels { grid-template-columns:1fr 1fr; } }
.ap-panel { background:var(--card); border:1px solid var(--line); border-radius:.75rem; padding:.7rem .75rem; }
.ap-panel h3 { margin:.1rem 0 .5rem; font-size:.95rem; }
.ap-filters { display:flex; flex-wrap:wrap; gap:.3rem; margin:0 0 .55rem; }
.ap-filters button { font-size:.75rem; padding:.28rem .55rem; border-radius:999px; }
.ap-filters button.on { background:var(--acc-soft); border-color:var(--acc-soft); color:var(--acc); }
.ap-line { cursor:pointer; }
.ap-line:hover { background:var(--inset); }
main {
  display:grid; grid-template-columns:1fr;
  max-width:var(--shell-max); margin:0 auto; width:100%;
  min-height:calc(100vh - 7rem);
}
@media (min-width:880px) {
  main {
    /* Product search: list 70 / detail 30 by default; applySplit() sets the user's own ratio. */
    grid-template-columns:minmax(0,var(--list-fr,70fr)) 9px minmax(0,var(--detail-fr,30fr));
    /* Subtract the launcher strip too, or the page itself scrolls and the table head slides under the header. */
    height:calc(100vh - var(--hdr-h, 8.5rem) - var(--kcw-shell-h, 0px));
    min-height:0;
  }
  /* Documents / AP read their tables in the detail pane, so they keep the wider detail. */
  main.docs-view { grid-template-columns:minmax(0,1fr) clamp(280px, 38vw, 560px); }
  main.detail-collapsed { grid-template-columns:1fr; }
  main.detail-collapsed .detail { display:none; }
  .pane-split {
    display:block; cursor:col-resize; touch-action:none; position:relative; border-right:1px solid var(--line);
  }
  .pane-split::after {
    content:""; position:absolute; top:50%; left:3px; width:3px; height:2.6rem; margin-top:-1.3rem;
    border-radius:3px; background:var(--muted); opacity:.55;
  }
  .pane-split:hover, .pane-split:focus-visible, .pane-split.on { background:var(--acc-soft); outline:none; }
  main.docs-view .pane-split, main.detail-collapsed .pane-split { display:none; }
  main.detail-collapsed .list { border-right:0; }
  .list { overflow:auto; min-height:0; min-width:0; }
  main.docs-view .list { border-right:1px solid var(--line); }
  .detail { overflow:auto; min-height:0; min-width:0; }
}
@media (max-width:879px) { .pane-split { display:none; } }
.list, .detail { padding:.5rem .7rem 1.25rem; }
main:not(.docs-view) .list { padding-top:0; }  /* the sticky toolbar starts at the pane edge */
.detail { background:var(--detail-bg); container:detail / inline-size; }
body.col-dragging { cursor:col-resize; user-select:none; -webkit-user-select:none; }
@media (max-width:879px) {
  .detail { border-top:1px solid var(--line); }
}
.list-toolbar {
  display:flex; align-items:center; justify-content:space-between; gap:.5rem;
  /* Fixed height: the sticky table head sits right under it (top: --list-bar-h). */
  --list-bar-h:2.4rem; height:var(--list-bar-h);
  margin:0; position:sticky; top:0; z-index:3; background:var(--bg);
}
.list-toolbar .meta { margin:0; white-space:nowrap; }
.list-toolbar button { white-space:nowrap; font-size:.74rem; padding:.28rem .55rem; }
.col-menu {
  position:fixed; z-index:30; width:15rem; max-width:calc(100vw - 16px); overflow:auto;
  background:var(--card); border:1px solid var(--line); border-radius:.65rem; padding:.7rem .8rem;
  box-shadow:0 10px 28px rgba(16,24,40,.22);
}
.col-menu[hidden] { display:none; }
.col-menu strong { font-size:.88rem; }
.col-menu label { display:flex; align-items:center; gap:.5rem; font-size:.86rem; padding:.28rem 0; cursor:pointer; }
.col-menu label.locked { color:var(--muted); cursor:default; }
.col-menu input { width:1.05rem; height:1.05rem; margin:0; }
.col-menu p { margin:.35rem 0 .5rem; font-size:.74rem; line-height:1.4; color:var(--muted); }
.col-menu button { width:100%; }
.detail-toggle { display:none; font-size:.74rem; padding:.3rem .5rem; white-space:nowrap; }
@media (min-width:880px) { .detail-toggle { display:inline-flex; } }
.card {
  display:flex; gap:.75rem; padding:.7rem; margin-bottom:.5rem;
  background:var(--card); border:1px solid var(--line); border-radius:.65rem;
  text-align:left; width:100%; cursor:pointer; color:inherit;
}
.card.active, .result-sel.active {
  outline:none;
  background:var(--acc-soft);
  box-shadow:inset 3px 0 0 var(--acc);
}
.card .card-body { min-width:0; flex:1; }
.card .card-name { font-size:.9rem; line-height:1.35; margin:.1rem 0 .2rem; }
.card .card-line { font-size:.78rem; color:var(--muted); line-height:1.4; margin:.05rem 0; }
.card .card-line .lbl { color:var(--heading); font-weight:600; }
.card .card-price { font-size:.84rem; font-weight:700; color:var(--text); margin:.2rem 0 .1rem; font-variant-numeric:tabular-nums; }
.card .card-stock { font-size:.78rem; color:var(--muted); line-height:1.4; margin:.05rem 0; font-variant-numeric:tabular-nums; }
.card .card-stock .lbl { color:var(--heading); font-weight:600; }
.thumb { width:64px; height:64px; object-fit:cover; border-radius:.45rem; background:var(--inset); flex-shrink:0; }
/* Desktop product table */
.results-table-wrap {
  /* Avoid overflow-x here — it makes this wrap the sticky scrollport so th top:1.6rem covers row 1. */
  display:none; width:100%; max-width:100%; min-width:0;
}
.results-cards { display:flex; flex-direction:column; gap:.35rem; margin-top:.1rem; }
@media (min-width:880px) {
  .results-table-wrap { display:block; }
  .results-cards { display:none; }
  /* Pane too narrow for the chosen columns: cards, never a crushed or sideways-scrolling table. */
  .list.as-cards .results-table-wrap { display:none; }
  .list.as-cards .results-cards { display:flex; }
}
.results-table {
  /* Always exactly the pane width; applyCols() shares it out (th width = var(--w-<column>)). */
  width:100%; border-collapse:separate; border-spacing:0; font-size:.78rem;
  table-layout:fixed;
}
.results-table th, .results-table td {
  border-bottom:1px solid var(--line); padding:.24rem .34rem; text-align:left; vertical-align:top;
  line-height:1.3;
}
.results-table th {
  position:sticky; top:2.4rem; z-index:2;
  background:var(--bg); color:var(--muted); font-weight:500; font-size:.7rem;
  letter-spacing:.01em; vertical-align:bottom;
}
/* Drag the line between two heads to resize them. On the left edge: รหัสสินค้า is always first. */
.results-table .col-grip {
  position:absolute; left:-5px; top:0; bottom:0; width:10px; cursor:col-resize; touch-action:none; z-index:1;
}
.results-table .col-grip::after { content:""; position:absolute; left:4px; top:20%; bottom:20%; width:1px; background:var(--line); }
.results-table .col-grip:hover::after, .results-table .col-grip.on::after { left:3px; top:0; bottom:0; width:3px; background:var(--acc); }
.hide-descr [data-c=descr], .hide-model [data-c=model], .hide-brand [data-c=brand], .hide-pcode [data-c=pcode],
.hide-mcode [data-c=mcode], .hide-price [data-c=price], .hide-qty_hq [data-c=qty_hq], .hide-qty_syp [data-c=qty_syp] { display:none; }
.results-table th.sortable { cursor:pointer; user-select:none; }
.results-table th.sortable:hover { color:var(--text); }
.results-table th.sortable .sort-ico { display:inline-block; margin-left:.3rem; opacity:.35; font-size:.7rem; }
.results-table th.sortable.sorted { color:var(--text); }
.results-table th.sortable.sorted .sort-ico { opacity:1; }
.sort-reset { font-size:.72rem; padding:.15rem .5rem; margin-left:auto; }
.results-table .num { text-align:right; font-variant-numeric:tabular-nums; }
.results-table tr.result-sel { cursor:pointer; }
/* Soft zebra on the row itself so the tint runs edge-to-edge.
   Exclude .active — zebra used to beat .active (higher specificity via
   tbody + :nth-child), so even rows lost the blue selection highlight. */
.results-table tbody tr.result-sel:nth-child(even):not(.active) {
  background:color-mix(in srgb, var(--text) 3%, var(--bg));
}
.results-table tbody tr.result-sel:nth-child(even):not(.active) td { background:transparent; }
.results-table tr.result-sel:hover:not(.active) td { background:var(--inset); }
/* Active must win over zebra/hover for every row (odd and even). */
.results-table tbody tr.result-sel.active td,
.results-table tbody tr.result-sel.active:hover td {
  background:var(--acc-soft);
}
.results-table tbody tr.result-sel.active {
  outline:none;
  box-shadow:none;
  background:var(--acc-soft);
}
.results-table tbody tr.result-sel.active td:first-child { box-shadow:inset 3px 0 0 var(--acc); }
/* Long text wraps in full; rows grow instead of clipping. */
.results-table .cell-code, .results-table .cell-name,
.results-table .cell-model, .results-table .cell-brand,
.results-table .cell-pcode, .results-table .cell-mcode {
  word-break:break-word; overflow-wrap:anywhere;
}
.results-table .cell-code { font-weight:500; }
.results-table .cell-name { font-weight:400; }
.results-table .cell-pcode, .results-table .cell-mcode {
  font-variant-numeric:tabular-nums; font-weight:400;
}
.results-table .cell-price {
  font-weight:600; font-size:.86rem; color:var(--text); font-variant-numeric:tabular-nums;
  white-space:nowrap;
}
.results-table .cell-stock {
  font-variant-numeric:tabular-nums; font-weight:400; white-space:normal; overflow-wrap:anywhere;
}
.results-table .cell-stock .qty { display:block; font-size:.82rem; font-weight:500; }
.results-table .cell-stock .loc {
  display:block; color:var(--muted); font-size:.7rem; font-weight:400; margin-top:0;
  white-space:normal; word-break:break-word; overflow-wrap:anywhere;
}
.copy-btn {
  display:inline-flex; align-items:center; justify-content:center; width:20px; height:20px;
  padding:0; margin:0 4px 0 2px; border:0; border-radius:5px; background:transparent;
  color:var(--acc); cursor:pointer; vertical-align:-3px; touch-action:manipulation;
  -webkit-tap-highlight-color:transparent; flex:0 0 auto;
}
.copy-btn:hover, .copy-btn:active { background:color-mix(in srgb, var(--acc) 18%, transparent); }
.copy-btn svg { width:13px; height:13px; pointer-events:none; }
/* Do-not-restock (L = -1) marker: muted orange Ban icon, same line as code + copy. */
.ban-ico {
  display:inline-flex; align-items:center; justify-content:center; width:18px; height:18px;
  color:#c58a4a; flex:0 0 auto; cursor:help; touch-action:manipulation;
  -webkit-tap-highlight-color:transparent; border-radius:5px;
}
.ban-ico svg { width:14px; height:14px; pointer-events:none; }
.ban-ico:focus-visible { outline:2px solid #c58a4a; outline-offset:1px; }
.code-line { display:flex; align-items:center; gap:2px; flex-wrap:nowrap; min-width:0; }
.code-line .code-txt { min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.code-line .copy-btn { margin:0 0 0 2px; vertical-align:baseline; }
#copyToast {
  position:fixed; left:50%; bottom:calc(84px + env(safe-area-inset-bottom)); transform:translateX(-50%);
  z-index:200; background:rgba(15,23,42,.9); color:#fff; border-radius:999px; padding:8px 16px;
  font-size:13px; font-weight:600; pointer-events:none; max-width:90vw;
}
#copyToast[hidden] { display:none; }
/* Mobile / tablet compact cards */
.card.compact {
  display:grid; grid-template-columns:1fr auto; gap:.15rem .55rem;
  padding:.5rem .6rem; margin:0; border-radius:.5rem;
}
.card.compact .c-head {
  grid-column:1 / -1; display:flex; align-items:center; gap:.3rem; flex-wrap:wrap;
  font-size:.82rem; font-weight:600;
}
.card.compact .card-name {
  grid-column:1 / -1; font-size:.84rem; font-weight:400; margin:0;
  overflow-wrap:anywhere; line-height:1.3;
}
.card.compact .c-meta { font-size:.72rem; color:var(--muted); line-height:1.35; min-width:0; }
.card.compact .c-remark, .results-table .cell-remark {
  font-size:.72rem; color:var(--muted); line-height:1.35; margin-top:.12rem;
  word-break:break-word; overflow-wrap:anywhere;
}
.card.compact .c-remark mark, .results-table .cell-remark mark,
.remark-hit mark {
  background:color-mix(in srgb, var(--acc) 28%, transparent);
  color:inherit; padding:0 .1em; border-radius:.15rem;
}
.card.compact .c-price {
  display:flex; flex-direction:column; align-items:flex-end; gap:.05rem;
  text-align:right; align-self:start; white-space:nowrap;
  font-variant-numeric:tabular-nums; line-height:1.2;
}
.card.compact .c-price-lbl {
  font-size:.68rem; font-weight:400; color:var(--muted);
}
.card.compact .c-price-val {
  font-size:.95rem; font-weight:700; color:var(--text);
}
.card.compact .c-stock {
  grid-column:1 / -1; display:grid; grid-template-columns:1fr 1fr; gap:.2rem .45rem;
  margin-top:.12rem; font-size:.74rem; font-variant-numeric:tabular-nums; line-height:1.3;
}
.card.compact .c-stock .lbl { font-weight:600; color:var(--heading); }
.card.compact .c-stock .loc { color:var(--muted); }
.meta { font-size:.8rem; color:var(--muted); }
.kv-line { font-size:.82rem; color:var(--text); line-height:1.4; margin:.08rem 0; }
.kv-line .lbl { color:var(--muted); font-weight:600; margin-right:.25rem; }
.prices { display:flex; flex-wrap:wrap; gap:.25rem .3rem; margin-top:.15rem; align-items:baseline; }
.prices > span { font-size:.75rem; background:var(--inset); padding:.12rem .35rem; border-radius:.35rem; }
.prices .price-main {
  flex:1 1 100%; font-variant-numeric:tabular-nums;
  background:transparent; padding:.05rem 0; color:var(--text); line-height:1.2;
  display:flex; flex-direction:column; align-items:flex-start; gap:.05rem;
}
.prices .price-main .price-lbl {
  font-size:.75rem; font-weight:400; color:var(--muted);
}
.prices .price-main .price-val {
  font-size:1.2rem; font-weight:750; color:var(--text);
}
.prices .price-sec {
  font-size:.72rem; color:var(--muted);
  display:inline-flex; flex-direction:column; gap:.02rem;
}
.prices .price-sec .price-lbl { font-weight:400; }
.prices .price-sec .price-val { font-weight:600; color:var(--text); }
.photos { display:flex; gap:.4rem; overflow-x:auto; margin:.5rem 0; }
.photos img { height:120px; border-radius:.45rem; background:var(--inset); }
table { width:100%; border-collapse:collapse; font-size:.84rem; }
th, td { border-bottom:1px solid var(--line); padding:.35rem .25rem; text-align:left; vertical-align:top; }
td.num, th.num { text-align:right; font-variant-numeric:tabular-nums; }
.who { font-size:.75rem; color:var(--muted); margin-top:.35rem; }
.empty { color:var(--muted); padding:1rem 0; }
label.chk {
  font-size:.74rem; color:var(--muted); display:inline-flex; gap:.28rem; align-items:center;
  white-space:nowrap; flex:0 0 auto; line-height:1.2; min-height:var(--filter-h);
}
label.chk input { margin:0; flex-shrink:0; }
/* Modern Teal: checkbox/radio, links, search clear (X) and field focus follow --acc (light #176D70 / dark #65B5AE). */
input[type=checkbox], input[type=radio] { accent-color:var(--acc); }
a, a:visited { color:var(--acc); }
input[type=search]::-webkit-search-cancel-button {
  -webkit-appearance:none; appearance:none; cursor:pointer;
  height:.9rem; width:.9rem; margin-left:.35rem;
  background-color:var(--acc);
  -webkit-mask:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Cpath d='M3 3l10 10M13 3L3 13' stroke='black' stroke-width='2' stroke-linecap='round'/%3E%3C/svg%3E") center/contain no-repeat;
  mask:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Cpath d='M3 3l10 10M13 3L3 13' stroke='black' stroke-width='2' stroke-linecap='round'/%3E%3C/svg%3E") center/contain no-repeat;
}
input:not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit]):focus,
input[type=search]:focus, #q:focus, select:focus, textarea:focus {
  outline:none; border-color:var(--acc);
  box-shadow:0 0 0 3px color-mix(in srgb, var(--acc) 28%, transparent);
}
.kpis { display:grid; grid-template-columns:repeat(2,1fr); gap:.45rem; margin:.2rem 0 .8rem; }
@media (min-width:560px) { .kpis { grid-template-columns:repeat(4,1fr);} }
.kpi { background:var(--card); border:1px solid var(--line); border-radius:.55rem; padding:.55rem .65rem; }
.kpi .n { font-size:1.2rem; font-weight:700; font-variant-numeric:tabular-nums; letter-spacing:.01em; }
.kpi .l { font-size:.72rem; color:var(--muted); margin-top:.1rem; }
.kpi.warn .n { color:var(--pend); }
.kpi.ok .n { color:var(--ok); }
.detail-overview { margin:0 0 .45rem; padding:0; background:transparent; border:0; }
.detail-overview h2 { margin:0; letter-spacing:.01em; font-size:1.05rem; }
.detail-stack { display:flex; flex-direction:column; gap:10px; }
.detail-card {
  background:var(--card); border:1px solid var(--line); border-radius:.65rem;
  padding:.7rem .75rem;
}
.detail-card-title {
  margin:0 0 .45rem; font-size:.82rem; font-weight:700; color:var(--heading);
  letter-spacing:.01em;
}
.detail-card-sub h3 { margin:.55rem 0 .3rem; }
.detail-card-sub h3:first-child { margin-top:0; }
.detail-card-main h2 { margin:0; letter-spacing:.01em; font-size:1.05rem; }
.detail-main-row {
  display:grid; gap:.45rem .65rem; grid-template-columns:1fr; align-items:start;
}
/* Top: info + prices left, photos right (max 40%). No photos -> single full-width column. */
@media (min-width:520px) {
  .detail-main-row.has-photos { grid-template-columns:minmax(0,1fr) minmax(0,40%); }
  .detail-main-row.has-photos > .photos-view { grid-column:2; grid-row:1; }
}
.detail-main-full { min-width:0; }
.detail-main-body { min-width:0; }
.detail-main-body .prices { margin:.05rem 0 .3rem; }
.detail-head {
  display:flex; flex-wrap:wrap; align-items:center; gap:.3rem .4rem; margin:0 0 .15rem;
}
.detail-title { font-size:.95rem; font-weight:600; line-height:1.3; margin:0 0 .2rem; }
.detail-facts-inline {
  display:flex; flex-wrap:wrap; gap:.05rem .65rem; font-size:.78rem; color:var(--muted); margin:0 0 .3rem;
}
.detail-facts-inline span .lbl { color:var(--heading); font-weight:600; margin-right:.2rem; }
.detail-more {
  border-top:1px solid var(--line); padding-top:.3rem; margin:.25rem 0 .35rem;
}
.detail-sec-lbl {
  margin:.3rem 0 .15rem; font-size:.7rem; font-weight:700; color:var(--muted);
}
.stock-kpis { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:.45rem; margin:.1rem 0 0; width:100%; }
.stock-kpis > .stock-kpi:only-child { grid-column:1 / -1; }
@media (max-width:519px) { .stock-kpi { padding:.45rem .4rem; } }
.stock-kpi {
  background:var(--inset); border:1px solid var(--line); border-radius:.6rem;
  padding:.55rem .6rem; min-width:0;
}
.stock-kpi .n { font-size:.95rem; font-weight:750; font-variant-numeric:tabular-nums; letter-spacing:.01em; line-height:1.2; }
.stock-kpi .l { font-size:.7rem; color:var(--muted); margin-bottom:.12rem; font-weight:650; }
.stock-kpi .u { font-size:.7rem; font-weight:500; color:var(--muted); margin-left:.2rem; }
.stock-kpi .loc {
  font-size:.78rem; color:var(--heading); font-weight:650; margin-top:.18rem; line-height:1.3;
  overflow-wrap:anywhere;
}
.stock-kpi.flag { border-color:var(--pend); }
.badge.oem-y { background:var(--st-ok-bg); color:var(--ok); }
.badge.oem-n { background:var(--st-wait-bg); color:var(--muted); }
.photos-view { display:flex; flex-wrap:nowrap; gap:.3rem; overflow-x:auto; margin:0; min-width:0; max-width:100%; padding-bottom:.15rem; }
.photos-view img {
  width:96px; height:96px; object-fit:cover; border-radius:.35rem; background:var(--inset); display:block;
}
.photo-thumb-btn {
  padding:0; border:0; background:transparent; border-radius:.35rem;
  cursor:zoom-in; line-height:0; flex:none;
}
.photo-thumb-btn:focus-visible { outline:2px solid var(--acc); outline-offset:2px; }
.photo-slot img[data-photo] { cursor:zoom-in; }
#photo-overlay {
  position:fixed; inset:0; z-index:60;
  background:rgba(0,0,0,.78);
  display:flex; align-items:center; justify-content:center;
  padding:3rem 1rem 1rem;
}
#photo-overlay[hidden] { display:none; }
#photo-overlay img {
  max-width:min(960px,100%); max-height:calc(100vh - 5.5rem);
  object-fit:contain; border-radius:.55rem; background:var(--card);
}
#photo-close {
  position:absolute; top:.75rem; right:.75rem; min-height:2.4rem;
  width:auto; border:0; border-radius:.5rem; background:var(--card);
  color:var(--acc); font-weight:700; padding:.45rem .85rem;
  box-shadow:0 1px 4px rgba(0,0,0,.25); cursor:pointer;
}
/* Product Insight dashboard — aligned to kcw_product_insight_dashboard_v12 reference */
.insight-wrap { margin:0 0 .75rem; }
.pi-head {
  display:flex; justify-content:space-between; gap:.75rem; align-items:flex-start;
  margin:0 0 .65rem;
}
.pi-head h2 { margin:0 0 .2rem; font-size:1.2rem; letter-spacing:.01em; }
.pi-head .pi-sub { margin:0; color:var(--muted); font-size:.82rem; line-height:1.35; }
.pi-status {
  background:var(--st-ok-bg); color:var(--ok); border:1px solid color-mix(in srgb, var(--ok) 35%, var(--line));
  padding:.45rem .7rem; border-radius:.65rem; font-weight:800; font-size:.82rem; white-space:nowrap;
}
.pi-status.warn { background:var(--st-pend-bg); color:var(--pend); border-color:color-mix(in srgb, var(--pend) 35%, var(--line)); }
.pi-status.bad { background:var(--st-no-bg); color:var(--down); border-color:color-mix(in srgb, var(--down) 35%, var(--line)); }
.pi-status.order { background:var(--st-wait-bg); color:var(--acc); border-color:color-mix(in srgb, var(--acc) 35%, var(--line)); }
.pi-card {
  background:var(--card); border:1px solid var(--line); border-radius:.9rem;
  padding:.8rem .85rem; box-shadow:0 1px 2px rgba(16,24,40,.04); margin:0 0 .65rem;
}
.pi-card h3 { margin:0 0 .55rem; font-size:1rem; color:var(--text); }
.fifo-head { display:flex; align-items:center; justify-content:space-between; gap:.5rem; margin:0 0 .55rem; }
.fifo-head h3 { margin:0; }
.fifo-info { position:relative; }
.fifo-info summary {
  list-style:none; cursor:pointer; width:1.4rem; height:1.4rem; border-radius:999px;
  border:1px solid var(--line); background:var(--inset); color:var(--muted);
  font:800 .78rem/1 inherit; display:inline-flex; align-items:center; justify-content:center;
}
.fifo-info summary::-webkit-details-marker { display:none; }
.fifo-info[open] summary { color:var(--text); border-color:var(--acc); }
.fifo-bubble {
  position:absolute; right:0; top:1.75rem; z-index:6; width:min(24rem, 80vw);
  background:var(--card); color:var(--text); border:1px solid var(--line); border-radius:.75rem;
  box-shadow:0 10px 28px rgba(16,24,40,.18); padding:.7rem .8rem;
  font-size:.75rem; font-weight:500; line-height:1.45; text-align:left;
}
.fifo-bubble p { margin:0 0 .5rem; }
.fifo-bubble p:last-child { margin:0; }
.fifo-bubble strong { display:block; margin-bottom:.12rem; }
.pi-summary-row {
  display:flex; gap:.75rem; justify-content:space-between; align-items:center;
}
.pi-summary-main { font-size:.88rem; color:var(--muted); line-height:1.45; }
.pi-summary-main strong { color:var(--text); }
.pi-mini { display:flex; gap:.4rem; flex-wrap:wrap; justify-content:flex-end; }
.pi-mini-tag {
  background:var(--inset); border:1px solid var(--line); border-radius:.55rem;
  padding:.35rem .5rem; font-size:.72rem; color:var(--muted);
}
.pi-grid-main {
  display:grid; grid-template-columns:minmax(0,1.55fr) minmax(240px,.85fr); gap:.65rem;
  margin:0 0 .65rem;
}
.pi-grid-two {
  display:grid; grid-template-columns:1fr 1fr; gap:.65rem; margin:0 0 .65rem;
}
.pi-sales-head {
  display:flex; justify-content:space-between; gap:.5rem; align-items:center; margin:0 0 .5rem;
}
.pi-sales-head h3 { margin:0; }
.pi-badge {
  display:inline-flex; align-items:center; padding:.25rem .5rem; border-radius:999px;
  font-size:.72rem; font-weight:800;
}
.pi-badge.down { background:var(--st-no-bg); color:var(--down); }
.pi-badge.up { background:var(--st-ok-bg); color:var(--ok); }
.pi-badge.flat { background:var(--chip); color:var(--muted); }
.pi-kpis {
  display:grid; grid-template-columns:repeat(4,1fr); gap:.4rem; margin:0 0 .5rem;
}
.pi-kpi {
  background:var(--inset); border:1px solid var(--line); border-radius:.55rem; padding:.45rem .5rem;
}
.pi-kpi .label { color:var(--muted); font-size:.68rem; margin-bottom:.1rem; }
.pi-kpi .value { font-weight:800; font-size:.88rem; font-variant-numeric:tabular-nums; }
.pi-chart-wrap { border-top:1px solid var(--line); padding-top:.4rem; overflow-x:auto; }
.pi-chart-title {
  display:flex; justify-content:space-between; gap:.5rem; color:var(--muted); font-size:.68rem; margin-bottom:.15rem;
}
.pi-sales-chart { width:100%; min-width:520px; height:auto; display:block; }
.pi-stock-grid { display:grid; grid-template-columns:1fr 1fr; gap:.4rem; }
.pi-metric {
  background:var(--inset); border:1px solid var(--line); border-radius:.55rem; padding:.55rem .6rem;
}
.pi-metric .label { color:var(--muted); font-size:.68rem; margin-bottom:.1rem; }
.pi-metric .value { font-weight:800; font-size:.95rem; font-variant-numeric:tabular-nums; }
.pi-metric .note { color:var(--muted); font-size:.65rem; margin-top:.15rem; }
.pi-card table { width:100%; border-collapse:collapse; font-size:.82rem; }
.pi-card th, .pi-card td { padding:.4rem .35rem; border-bottom:1px solid var(--line); text-align:left; vertical-align:middle; }
.pi-card th { color:var(--muted); background:var(--inset); font-weight:700; }
.pi-card tr:last-child td { border-bottom:none; }
.pi-card .num { text-align:right; font-variant-numeric:tabular-nums; }
.pi-reco {
  margin-top:.5rem; padding:.45rem .55rem; border-radius:.55rem;
  background:var(--rec-bg); color:var(--rec-fg); font-size:.78rem; font-weight:700;
}
.pi-syp {
  display:flex; align-items:center; justify-content:space-between; gap:.75rem;
}
.pi-syp-stats { display:flex; gap:.4rem; flex-wrap:wrap; }
.pi-syp .pi-metric { min-width:7.5rem; }
.pi-ai { margin:0; }
.pi-ai p { margin:0; color:var(--muted); font-size:.88rem; line-height:1.5; }
.pi-ai p strong { color:var(--text); }
.pi-foot { margin:.35rem 0 0; color:var(--muted); font-size:.68rem; text-align:center; line-height:1.4; }
/* Insight / ประวัติ / สั่งซื้อ / ต้นทุน — aligned to hq-po trade history */
.hist-panel { margin:0; }
.detail-card .hist-tabs button { background:var(--inset); }
.hist-chrome {
  display:flex; flex-wrap:wrap; gap:.45rem; align-items:center;
  justify-content:space-between; margin:0 0 .55rem;
}
.toggle.hist-site {
  display:inline-flex; gap:.25rem; background:var(--inset); border:1px solid var(--line);
  border-radius:.65rem; padding:.2rem;
}
.toggle.hist-site button {
  min-height:2rem; min-width:3.2rem; padding:.35rem .7rem; border:0; border-radius:.5rem;
  background:transparent; color:var(--muted); font:700 .8rem/1 inherit; cursor:pointer;
}
.toggle.hist-site button.on { background:var(--acc-soft); color:var(--acc); }
.hist-tabs {
  display:flex; gap:.35rem; flex-wrap:wrap; margin:0 0 .65rem;
}
.hist-tabs button {
  min-height:2.1rem; padding:.4rem .75rem; border-radius:.65rem;
  border:1px solid var(--line); background:var(--card); color:var(--muted);
  font:700 .82rem/1 inherit; cursor:pointer;
}
.hist-tabs button.on {
  background:var(--acc-soft); color:var(--acc); border-color:var(--acc-soft);
}
.hist-tabs button[hidden] { display:none !important; }
.ikpis { display:grid; grid-template-columns:1fr 1fr; gap:.45rem; margin:.35rem 0 .55rem; }
@media (min-width:520px) { .ikpis { grid-template-columns:repeat(3,1fr);} }
.ikpi {
  background:var(--inset); border:1px solid var(--line); border-radius:.6rem; padding:.55rem .6rem;
}
.ikpi .l { color:var(--muted); font-size:.7rem; margin-bottom:.12rem; }
.ikpi .v { font-weight:750; font-size:.95rem; font-variant-numeric:tabular-nums; }
.ibars { display:flex; align-items:flex-end; gap:.25rem; height:7rem; margin:.35rem 0 .55rem; overflow-x:auto; }
.ibar { flex:1 0 auto; display:flex; flex-direction:column; align-items:center; justify-content:flex-end; min-width:1.15rem; height:100%; }
.ibar span { display:block; width:100%; max-width:1.15rem; background:var(--acc); border-radius:.3rem .3rem 0 0; }
.ibar .ibar-qty { font-weight:700; font-size:.62rem; line-height:1.1; color:var(--heading); margin-bottom:.15rem; font-variant-numeric:tabular-nums; white-space:nowrap; }
.ibar em { font-style:normal; font-size:.62rem; color:var(--muted); margin-top:.15rem; }
.hist-rec {
  margin:0 0 .55rem; padding:.65rem .75rem; border-radius:.7rem;
  background:var(--rec-bg); color:var(--rec-fg);
  font-weight:700; line-height:1.45; font-size:.88rem;
}
.hist-rec.warn { background:var(--st-pend-bg); color:var(--pend); }
.hist-rec.ok { background:var(--st-ok-bg); color:var(--ok); }
.hist-rec.bad { background:var(--st-no-bg); color:var(--down); }
.hist-rec .hist-rec-main { display:flex; gap:.5rem; justify-content:space-between; align-items:flex-start; flex-wrap:wrap; }
.hist-rec .hist-rec-sub { margin-top:.35rem; font-weight:500; font-size:.8rem; opacity:.92; }
.order-compare {
  display:grid; gap:.45rem; grid-template-columns:1fr; margin:0 0 .55rem;
}
@media (min-width:520px) { .order-compare { grid-template-columns:1fr 1fr; } }
.order-compare .ikpi .note { color:var(--muted); font-size:.68rem; margin-top:.2rem; font-weight:500; }
.hist-table { width:100%; border-collapse:collapse; font-size:.82rem; }
.hist-table th, .hist-table td {
  padding:.5rem .35rem; border-bottom:1px solid var(--line);
  text-align:left; vertical-align:top;
}
.hist-table th { color:var(--muted); font-weight:700; background:var(--inset); }
.hist-table .num { text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }
.bill-link {
  border:0; background:transparent; color:var(--acc); font-weight:700;
  padding:0; text-decoration:underline; font-size:inherit; cursor:pointer;
}
.hist-more-btn {
  display:block; width:100%; min-height:2.4rem; margin-top:.65rem;
  border:1px solid var(--acc); border-radius:.65rem; background:var(--card);
  color:var(--acc); font-weight:700; font-size:.82rem; cursor:pointer;
}
.hist-back {
  border:0; background:transparent; color:var(--acc); font-weight:700;
  padding:0; margin:0 0 .55rem; cursor:pointer; font-size:.82rem;
}
.hist-empty { color:var(--muted); font-size:.88rem; padding:.35rem 0; }
@media (max-width:900px) {
  .pi-grid-main, .pi-grid-two { grid-template-columns:1fr; }
  .pi-kpis { grid-template-columns:1fr 1fr; }
  .pi-summary-row { align-items:flex-start; flex-direction:column; }
  .pi-mini { justify-content:flex-start; }
}
@media (max-width:560px) {
  .pi-head { flex-direction:column; }
  .pi-status { white-space:normal; }
  .pi-stock-grid { grid-template-columns:1fr 1fr; }
  .pi-syp { align-items:flex-start; flex-direction:column; }
  .pi-syp .pi-metric { min-width:0; width:100%; }
}
/* 7-column cost tables in a narrow detail pane: each row becomes labelled values that wrap. */
@container detail (max-width:560px) {
  .pi-kpis { grid-template-columns:1fr 1fr; }
  .wide-table thead { display:none; }
  .wide-table tr { display:flex; flex-wrap:wrap; gap:.1rem .8rem; padding:.45rem .2rem; border-bottom:1px solid var(--line); }
  .wide-table td, .wide-table td.num { display:block; border:0; padding:0; text-align:left; overflow-wrap:anywhere; }
  .wide-table td::before { content:attr(data-l) " "; color:var(--muted); font-size:.7rem; }
}
.linkish { color:var(--acc); cursor:pointer; text-decoration:underline; background:none; border:0; padding:0; font:inherit; }
h2 { font-size:1.15rem; margin:.15rem 0 .4rem; }
h3 { font-size:.95rem; margin:1rem 0 .35rem; color:var(--heading); }
.edit-bar { display:flex; flex-wrap:wrap; gap:.4rem; align-items:center; margin:.55rem 0 .15rem; }
.edit-bar button { font-size:.8rem; padding:.4rem .65rem; }
.edit-panel {
  background:var(--inset); border:1px solid var(--line); border-radius:.65rem;
  padding:.7rem .75rem; margin:.55rem 0 .2rem;
}
.edit-grid { display:grid; gap:.45rem; grid-template-columns:1fr; }
@media (min-width:560px) { .edit-grid { grid-template-columns:1fr 1fr; } }
.edit-grid .span2 { grid-column:1 / -1; }
.edit-grid input, .edit-grid select { width:100%; font:inherit; font-size:.9rem;
  min-height:2.4rem; padding:.45rem .6rem; border-radius:.5rem; border:1px solid var(--line);
  background:var(--card); color:var(--text); }
.edit-actions { display:flex; flex-wrap:wrap; gap:.4rem; margin-top:.55rem; }
.edit-actions .danger {
  margin-left:auto; background:#7f1d1d; border-color:#991b1b; color:#fecaca;
}
.edit-msg { font-size:.8rem; margin:.35rem 0 0; min-height:1.1em; }
.edit-msg.ok { color:var(--ok); } .edit-msg.err { color:var(--down); }
.order-row { display:flex; flex-wrap:wrap; gap:.45rem; align-items:end; margin:.5rem 0 .15rem; }
.order-row .field { flex:1; min-width:5.5rem; }
.order-row input { width:100%; font:inherit; font-size:.9rem; min-height:2.4rem;
  padding:.45rem .6rem; border-radius:.5rem; border:1px solid var(--line);
  background:var(--inset); color:var(--text); }
.photo-manage { display:flex; flex-wrap:wrap; gap:.5rem; margin:.55rem 0 .2rem; }
.photo-slot {
  width:7.5rem; background:var(--inset); border:1px solid var(--line); border-radius:.55rem;
  padding:.4rem; text-align:center;
}
.photo-slot img { width:100%; height:5.5rem; object-fit:cover; border-radius:.4rem; background:var(--card); }
.photo-slot .slot-lbl { font-size:.7rem; color:var(--muted); margin:.25rem 0; }
.photo-slot button { font-size:.72rem; padding:.28rem .4rem; width:100%; margin-top:.2rem; }
.photo-slot input[type=file] { font-size:.68rem; width:100%; }
.dlg-backdrop {
  position:fixed; inset:0; background:rgba(0,0,0,.55); z-index:40;
  display:flex; align-items:flex-start; justify-content:center; padding:1.25rem .75rem;
  overflow:auto;
}
.dlg {
  width:min(32rem,100%); background:var(--card); border:1px solid var(--line);
  border-radius:.85rem; padding:1rem; margin-top:1rem;
}
.dlg h2 { margin:0 0 .75rem; font-size:1.05rem; }
.dlg .edit-grid { margin-bottom:.5rem; }
/*__PRODUCT_FORM_CSS__*/
</style>
</head>
<body>
<header id="hdr">
  <div class="shell">
  <div class="brand">
    <div class="brand-title">
      <h1>ค้นหา</h1>
      <p class="search-summary" id="searchSummary" aria-live="polite"></p>
    </div>
    <div class="brand-actions">
      <button type="button" class="detail-toggle" id="detailToggle" onclick="toggleDetailPane()">ซ่อนรายละเอียด</button>
      <button type="button" class="search-toggle" id="searchToggle" aria-expanded="true" aria-controls="searchPanel">ซ่อน</button>
      <button type="button" class="theme" id="themeBtn" aria-label="สลับธีม">มืด</button>
    </div>
  </div>
  <div class="search-panel" id="searchPanel">
  <form class="search-form" id="f" onsubmit="go(event); return false;">
    <div class="search-main">
      <input id="q" type="search" enterkeyhint="search" autocomplete="off" placeholder="รหัสสินค้า / เบอร์แท้ / เบอร์โรงงาน / หมายเหตุ / ชื่อย่อ ACODE / ที่เก็บ / I K C ซีล 31 46 / ยี่ห้อ" autofocus />
      <div class="product-filters" id="productFilters">
        <label class="field" id="categoryField" for="category">
          <span class="field-lbl">หมวดสินค้า</span>
          <select id="category" aria-label="หมวดสินค้า">
            <option value="">— ทุกหมวด —</option>
          </select>
        </label>
        <input type="hidden" id="sort" value="relevance" />
      </div>
      <div id="codeSizePanel" class="code-size-panel" aria-hidden="true">
        <div class="code-size-fields">
          <label class="field code-field" for="code1">
            <span class="field-lbl">ประเภท</span>
            <select id="code1" aria-label="ประเภทชิ้นส่วน">
              <option value="">— เลือกประเภท —</option>
            </select>
          </label>
          <div class="size-fields" id="sizeFields" aria-live="polite">
            <label class="field size-slot" data-slot="1" hidden><span class="field-lbl size-lbl"></span><input class="field-inp size-inp" type="text" inputmode="decimal" autocomplete="off" enterkeyhint="next"/></label>
            <label class="field size-slot" data-slot="2" hidden><span class="field-lbl size-lbl"></span><input class="field-inp size-inp" type="text" inputmode="decimal" autocomplete="off" enterkeyhint="next"/></label>
            <label class="field size-slot" data-slot="3" hidden><span class="field-lbl size-lbl"></span><input class="field-inp size-inp" type="text" inputmode="decimal" autocomplete="off" enterkeyhint="search"/></label>
          </div>
        </div>
        <p class="code-size-hint" id="codeSizeHint">เลือกประเภทชิ้นส่วน แล้วกรอกขนาด (กรอกบางช่องก็ค้นได้)</p>
      </div>
    </div>
    <div class="search-actions">
      <select id="site" aria-label="สาขา">
        <option value="hq" __HQSEL__>HQ</option>
        <option value="syp" __SYPSEL__>SYP</option>
      </select>
      <button class="primary" type="submit" id="searchBtn">ค้นหา</button>
      <button type="button" id="newProductBtn" title="สร้างสินค้าใหม่ใน ICMAS (HQ)">+ สินค้าใหม่</button>
      <label class="chk"><input type="checkbox" id="skip" checked autocomplete="off"/> รวมไม่สั่งเพิ่ม</label>
      <label class="chk" title="ติ๊กออกเพื่อค้นหาสินค้าทั้งหมด"><input type="checkbox" id="shoponly" checked autocomplete="off"/> เฉพาะร้าน</label>
    </div>
  </form>
  <div class="modes" id="modes">
    <button type="button" data-k="all">ทั้งหมด</button>
    <button type="button" data-k="product" class="on">สินค้า</button>
    <button type="button" data-k="code_size">รหัส+ขนาด</button>
    <button type="button" data-k="si">SI บิลขาย</button>
    <button type="button" data-k="pi">PI บิลซื้อ</button>
    <button type="button" data-k="po">PO สั่งซื้อ</button>
    <button type="button" data-k="pv">PV จ่าย</button>
    <button type="button" data-k="rv">RV รับ</button>
    <button type="button" data-k="iclow">ICLOW ค้างรับ</button>
    <button type="button" data-k="ap">เจ้าหนี้ AP</button>
  </div>
  <div class="row status-row">
    <span class="badge __HQBADGE__">HQ SQL __HQSQL__</span>
    <span class="badge __SYPBADGE__">SYP SQL __SYPSQL__</span>
    <span class="who">__USER__</span>
  </div>
  </div>
  </div>
</header>
<main id="mainPane" class="shell">
  <section class="list" id="list"><div class="empty">เลือกประเภทด้านบน แล้วพิมพ์ค้นหา</div></section>
  <div class="pane-split" id="paneSplit" role="separator" aria-orientation="vertical" aria-label="ปรับความกว้างตารางและรายละเอียด" title="ลากเพื่อปรับความกว้างสองฝั่ง" tabindex="0"></div>
  <section class="detail" id="detail"></section>
</main>
<div class="col-menu" id="colMenu" role="dialog" aria-label="ตั้งค่าคอลัมน์" hidden></div>
<div id="copyToast" role="status" aria-live="polite" hidden></div>
<div id="photo-overlay" hidden>
  <button type="button" id="photo-close">ปิด</button>
  <img id="photo-img" alt="รูปสินค้า"/>
</div>
<script>
const $ = (id) => document.getElementById(id);
const CAN_SEE_COST = __CAN_SEE_COST__;
const CAN_DELETE_PRODUCT = __CAN_DELETE_PRODUCT__;
const PF_CATEGORIES_URL = "/parts9/api/categories";
const PF_PRODUCT_URL = "/parts9/api/product/";
const MODES = [
  {id:"all", label:"ทั้งหมด"},
  {id:"product", label:"สินค้า"},
  {id:"code_size", label:"รหัส+ขนาด"},
  {id:"si", label:"SI บิลขาย"},
  {id:"pi", label:"PI บิลซื้อ"},
  {id:"po", label:"PO สั่งซื้อ"},
  {id:"pv", label:"PV จ่าย"},
  {id:"rv", label:"RV รับ"},
  {id:"iclow", label:"ICLOW ค้างรับ"},
  {id:"ap", label:"เจ้าหนี้ AP"},
];
const PLACE = {
  all: "รหัส / เบอร์แท้ PCODE / เบอร์โรงงาน MCODE / ชื่อย่อ นมฮPT ลป / ที่เก็บ / I K ซีล 31 46 / PO เลขบิล",
  product: "รหัสสินค้า / เบอร์แท้ / เบอร์โรงงาน / ชื่อย่อ ACODE / ที่เก็บ / I K C ซีล 31 46 / ยี่ห้อ",
  code_size: "ประเภท + ขนาด — C หรือ ซีล 31×46×7 · I นอก 72 หนา 17",
  si: "เลขบิลขาย เช่น 8K69-0013225",
  pi: "เลขบิลซื้อ / เลขโน้ต / เลขใบสำคัญจ่าย",
  po: "เลขใบสั่งซื้อ เช่น PO6905-392",
  pv: "เลขใบสำคัญจ่าย KCPN / P… หรือเลขโน้ต",
  rv: "เลขใบสำคัญรับ RC / RVI",
  iclow: "เลข PO / รหัสสินค้า / ผู้ขาย — ว่าง = สรุปค้างรับ",
  ap: "รหัสเจ้าหนี้ / ชื่อ เช่น CRRK หรือ ชัยรุ่งเรือง — ว่าง = รายชื่อตัวอย่าง",
};
const STATUS_TH = {pending:"ค้างรับ", received:"รับแล้ว", canceled:"ยกเลิก", to_order:"รอสั่ง", OK:"ครบ", PARTIAL:"บางส่วน", UNCOSTED:"ไม่มีต้นทุน", HQ:"ต้นทุน HQ"};
const ORDER_STATUS_TH = {
  should_order: "ควรสั่ง",
  no_order_needed: "ไม่ต้องสั่ง",
  caution: "ระวัง",
  dead_stock: "สินค้าตาย",
  pending_insight: "รอ insight",
};
const COL_TH = {
  JOURTYPE:"ประเภทสมุด", VOUCED:"ผ่านใบสำคัญ", VOUCDATE:"วันที่ใบสำคัญ", VOUCNO:"เลขใบสำคัญ",
  NOTED:"ผ่านโน้ต", NOTEDATE:"วันที่โน้ต", NOTENO:"เลขโน้ต", RCPTNO:"เลขใบเสร็จ",
  ACCTNO:"รหัสบัญชี", ACCTNAME:"ชื่อบัญชี", BILLCNT:"จำนวนบิล", BILLAMT:"ยอดบิล",
  CHKAMT:"ยอดเช็ค", CASHAMT:"ยอดเงินสด", NETAMT:"ยอดสุทธิ", PAYAMT:"ยอดจ่าย",
  PAID:"ชำระแล้ว", CANCELED:"ยกเลิก", BILLNO:"เลขบิล", BILLDATE:"วันที่บิล",
  AFTERTAX:"ยอดหลังภาษี", CASHED:"รับเงินสด", SALE:"พนักงานขาย", PO:"เลข PO",
  BILLTYPE:"ประเภทบิล", REMARKS:"หมายเหตุ", VOUCNO1:"ใบสำคัญ 1", VOUCNO2:"ใบสำคัญ 2",
  DOCNO:"เลขเอกสาร", DOCDATE:"วันที่เอกสาร", BILLED:"ออกบิลแล้ว", VENDOR:"ผู้ขาย",
  DESCR:"รายละเอียด", DETAIL:"รายละเอียด", RCVDNO:"เลขใบรับ", RCVDDATE:"วันที่รับ",
  CHKNO:"เลขเช็ค", CHKDATE:"วันที่เช็ค", BANKNAME:"ธนาคาร", PAYTYPE:"ประเภทจ่าย",
  STATUS:"สถานะ", CARDNAME:"ชื่อบัตร", ORDERED:"สั่งแล้ว", RECEIVED:"รับแล้ว",
  LINE:"ลำดับ", BCODE:"รหัสสินค้า", QTY:"จำนวน", UI:"หน่วย", PRICE:"ราคา", AMOUNT:"จำนวนเงิน",
  FIFO_UNIT:"ต้นทุน FIFO", FIFO_EXT:"ต้นทุนรวม", FIFO_STATUS:"สถานะต้นทุน", MARGIN:"กำไร",
  VS_LAST:"เทียบล่าสุด", VS_AVG:"เทียบซื้อ 12 ด.",
  status:"สถานะ",
  PRICE1:"ราคา 1", PRICE2:"ราคา 2", PRICE3:"ราคา 3", PRICE4:"ราคา 4", PRICE5:"ราคา 5",
  PRICEM1:"ราคาสมาชิก 1", PRICEM2:"ราคาสมาชิก 2", PRICEM3:"ราคาสมาชิก 3",
  PRICEM4:"ราคาสมาชิก 4", PRICEM5:"ราคาสมาชิก 5"
};
const MONEY_KEYS = new Set(["PRICE","AMOUNT","CHKAMT","AFTERTAX","BILLAMT","NETAMT","CASHAMT","PAYAMT","FIFO_UNIT","FIFO_EXT"]);
const CODE1_LABELS = __CODE1_LABELS_JSON__;
const SIZE_LABELS = __SIZE_LABELS_JSON__;
const CATEGORY_LABELS = __CATEGORY_LABELS_JSON__;
const SORT_COLS = {
  bcode:"รหัสสินค้า", descr:"ชื่อสินค้า", model:"รุ่น", brand:"ยี่ห้อ",
  pcode:"เบอร์แท้", mcode:"เบอร์โรงงาน", price:"ราคาขาย",
  qty_hq:"HQ", qty_syp:"SYP"
};
// Numeric columns start descending (biggest first); text columns start ascending.
const SORT_NUMERIC = new Set(["price", "qty_hq", "qty_syp"]);
function parseSort(v) {
  const m = /^(.*?)(_desc)?$/.exec(v || "");
  const key = m ? m[1] : "";
  if (!SORT_COLS[key]) return { key: "", dir: "" };
  return { key: key, dir: m[2] ? "desc" : "asc" };
}
function sortLabelFor(v) {
  const st = parseSort(v);
  return st.key ? SORT_COLS[st.key] + (st.dir === "asc" ? " ▲" : " ▼") : "";
}
function sortTh(key, label, cls) {
  const st = parseSort($("sort") ? $("sort").value : "");
  const on = st.key === key;
  const ico = on ? (st.dir === "asc" ? "▲" : "▼") : "↕";
  return "<th class='sortable"+(on ? " sorted" : "")+" "+cls+"' data-sort='"+key+"' data-c='"+key+"' tabindex='0' role='button'"
    +" style='width:var(--w-"+key+")'"
    +" aria-sort='"+(on ? (st.dir === "asc" ? "ascending" : "descending") : "none")+"'"
    +" title='คลิกเพื่อเรียงลำดับ'>"+label+"<span class='sort-ico'>"+ico+"</span>"
    +(key === "bcode" ? "" : "<span class='col-grip' data-grip='"+key+"' title='ลากเพื่อปรับความกว้าง'></span>")+"</th>";
}
function toggleProductSort(key) {
  const inp = $("sort");
  if (!inp) return;
  const st = parseSort(inp.value);
  let dir;
  if (st.key === key) dir = st.dir === "asc" ? "desc" : "asc";
  else dir = SORT_NUMERIC.has(key) ? "desc" : "asc";
  inp.value = key + (dir === "desc" ? "_desc" : "");
  updateSearchSummary();
  if (currentQuery()) go();
}
function resetProductSort() {
  const inp = $("sort");
  if (!inp || inp.value === "relevance") return;
  inp.value = "relevance";
  updateSearchSummary();
  if (currentQuery()) go();
}
let KIND = "product";
let ITEMS = [];
let DOCS = [];
let SUMMARY = null;
let APS = [];
let AP_DETAIL = null;
let AP_FILTER = "should_order";
function esc(s) {
  return String(s == null ? "" : s).replace(/[&<>"']/g, function(c) {
    if (c === "&") return "&amp;";
    if (c === "<") return "&lt;";
    if (c === ">") return "&gt;";
    if (c === '"') return "&quot;";
    return "&#39;";
  });
}
const COPY_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/></svg>';
// tag: "button" in table rows; "span" inside the mobile card (a <button>, no nested buttons).
const BAN_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M5.6 5.6l12.8 12.8"/></svg>';
// L = -1 marker: muted-orange Ban icon; hover shows title, tap shows a toast (see handleBanEvent).
function noRestockIconHtml() {
  return "<span class='ban-ico' role='img' tabindex='0' data-tip='ไม่สั่งเพิ่ม' title='ไม่สั่งเพิ่ม' aria-label='ไม่สั่งเพิ่ม'>"+BAN_ICON+"</span>";
}
function copyBtnHtml(code, tag) {
  const c = String(code == null ? "" : code).trim();
  if (!c) return "";
  const t = tag || "button";
  return "<"+t+(t === "button" ? " type='button'" : " role='button' tabindex='0'")
    +" class='copy-btn' data-copy='"+esc(c)+"' title='คัดลอกรหัส' aria-label='คัดลอกรหัส "+esc(c)+"'>"+COPY_ICON+"</"+t+">";
}
let copyToastTimer = 0;
function showCopyToast(text) {
  const el = $("copyToast");
  if (!el) return;
  el.textContent = text;
  el.hidden = false;
  clearTimeout(copyToastTimer);
  copyToastTimer = setTimeout(function() { el.hidden = true; }, 1500);
}
function copyTextFallback(text) {
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.cssText = "position:fixed;top:0;left:0;opacity:0;font-size:16px";
  document.body.appendChild(ta);
  ta.focus();
  ta.select();
  ta.setSelectionRange(0, text.length);
  let ok = false;
  try { ok = document.execCommand("copy"); } catch (_) { ok = false; }
  document.body.removeChild(ta);
  return ok;
}
async function copyCode(text) {
  let ok = false;
  if (navigator.clipboard && window.isSecureContext) {
    try { await navigator.clipboard.writeText(text); ok = true; } catch (_) { ok = false; }
  }
  if (!ok) ok = copyTextFallback(text);
  showCopyToast(ok ? "คัดลอกรหัสแล้ว" : "คัดลอกไม่สำเร็จ");
}
// Capture phase: copy only — do not open the product detail row/card handler.
function handleCopyEvent(e) {
  const btn = e.target.closest && e.target.closest("[data-copy]");
  if (!btn) return false;
  e.preventDefault();
  e.stopPropagation();
  copyCode(btn.getAttribute("data-copy") || "");
  return true;
}
// Capture phase: tapping the Ban icon shows its label (touch has no hover) and does not open the row.
function handleBanEvent(e) {
  const el = e.target.closest && e.target.closest(".ban-ico");
  if (!el) return false;
  e.preventDefault();
  e.stopPropagation();
  showCopyToast(el.getAttribute("data-tip") || "ไม่สั่งเพิ่ม");
  return true;
}
function normPartToken(s) {
  return String(s == null ? "" : s).replace(/[-\s]+/g, "").toUpperCase();
}
function highlightRemark(text, query) {
  const raw = String(text == null ? "" : text);
  if (!raw) return "";
  const q = String(query == null ? "" : query).trim();
  if (!q) return esc(raw);
  const terms = q.split(/\s+/).filter(Boolean);
  // Prefer longest term first so overlapping part-number hits stay coherent.
  terms.sort((a, b) => b.length - a.length);
  const upper = raw.toUpperCase();
  const normHay = normPartToken(raw);
  const ranges = [];
  function addRange(start, end) {
    if (start < 0 || end <= start) return;
    for (const r of ranges) {
      if (!(end <= r[0] || start >= r[1])) return;
    }
    ranges.push([start, end]);
  }
  function mapNormHit(hit, nLen) {
    let origStart = -1, origEnd = -1, seen = 0;
    for (let oi = 0; oi < raw.length; oi++) {
      if (/[-\s]/.test(raw[oi])) continue;
      if (seen === hit && origStart < 0) origStart = oi;
      seen++;
      if (seen === hit + nLen) { origEnd = oi + 1; break; }
    }
    if (origStart >= 0 && origEnd > origStart) addRange(origStart, origEnd);
  }
  for (const term of terms) {
    const lit = term.toUpperCase();
    let from = 0;
    while (from < upper.length) {
      const i = upper.indexOf(lit, from);
      if (i < 0) break;
      addRange(i, i + term.length);
      from = i + term.length;
    }
    // Also match ignoring hyphens/spaces (same flexibility as part-number search).
    const nTerm = normPartToken(term);
    if (nTerm.length >= 2) {
      let ni = 0;
      while (ni < normHay.length) {
        const hit = normHay.indexOf(nTerm, ni);
        if (hit < 0) break;
        mapNormHit(hit, nTerm.length);
        ni = hit + nTerm.length;
      }
    }
  }
  if (!ranges.length) return esc(raw);
  ranges.sort((a, b) => a[0] - b[0]);
  let out = "", cursor = 0;
  for (const [a, b] of ranges) {
    out += esc(raw.slice(cursor, a)) + "<mark>" + esc(raw.slice(a, b)) + "</mark>";
    cursor = b;
  }
  out += esc(raw.slice(cursor));
  return out;
}
function remarksHitHtml(p) {
  if (!p || !p.matched_via_remarks) return "";
  const rem = String(p.remarks || "").trim();
  if (!rem) return "";
  const q = (typeof currentQuery === "function") ? currentQuery() : (($("q") && $("q").value) || "");
  return "<div class='remark-hit cell-remark c-remark'>หมายเหตุ "
    + highlightRemark(rem, q) + "</div>";
}
function colTh(k) { return COL_TH[k] || k; }
function money(v) {
  const n = Number(String(v == null ? "" : v).replace(/,/g,""));
  if (!isFinite(n) || String(v).trim() === "") return esc(v || "");
  return n.toLocaleString("th-TH", {minimumFractionDigits: 2, maximumFractionDigits: 2});
}
function qty(v) {
  const n = Number(String(v == null ? "" : v).replace(/,/g,""));
  if (!isFinite(n) || String(v).trim() === "") return esc(v || "");
  return n.toLocaleString("th-TH", {maximumFractionDigits: 2});
}
function fmtPrices(p) {
  if (!p) return "";
  const entries = Object.entries(p);
  const main = entries.find(([k]) => k === "PRICE1");
  const rest = entries.filter(([k]) => k !== "PRICE1");
  // Keep label and amount in separate spans so "ราคาขาย 1" + "1,000"
  // is not read as "11,000". Always show บาท; do not change price values.
  function priceAmt(v) {
    return Number(v).toLocaleString("th-TH")+" บาท";
  }
  let html = "";
  if (main) {
    // Match list-card wording so staff recognize PRICE1 as ราคาขาย 1.
    html += "<span class='price-main'><span class='price-lbl'>ราคาขาย 1</span>"
      +"<span class='price-val'>"+priceAmt(main[1])+"</span></span>";
  }
  html += rest.map(([k,v]) =>
    "<span class='price-sec'><span class='price-lbl'>"+esc(colTh(k))+"</span>"
      +"<span class='price-val'>"+priceAmt(v)+"</span></span>"
  ).join("");
  return html;
}
function codeBits(p) {
  const bits = [];
  if (p.code1) bits.push((p.code1_label ? p.code1+" "+p.code1_label : p.code1));
  if (p.acode) bits.push("ชื่อย่อ "+p.acode);
  if (p.pcode) bits.push("แท้ "+p.pcode);
  if (p.mcode) bits.push("โรงงาน "+p.mcode);
  if (p.brand || p.model) {
    const bm = [p.brand, p.model].filter(Boolean).join(" ");
    if (bm) bits.push(bm);
  }
  return bits.length ? "<div class='meta'>"+esc(bits.join(" · "))+"</div>" : "";
}
function sizeBits(p) {
  const line = p.size_display || "";
  return line ? "<div class='meta'>"+esc(line)+"</div>" : "";
}
function locBits(p) {
  const hq = (p.location_hq || "").trim();
  const syp = (p.location_syp || "").trim();
  const cur = (p.location || "").trim();
  if (hq || syp) {
    const bits = [];
    if (hq) bits.push("HQ "+hq);
    if (syp) bits.push("SYP "+syp);
    return "<div class='meta'>ที่เก็บ "+esc(bits.join(" · "))+"</div>";
  }
  return cur ? "<div class='meta'>ที่เก็บ "+esc(cur)+"</div>" : "";
}
function kvLine(label, value) {
  const v = String(value == null ? "" : value).trim();
  if (!v) return "";
  return "<div class='kv-line'><span class='lbl'>"+esc(label)+"</span>"+esc(v)+"</div>";
}
function cardLine(label, value) {
  const v = String(value == null ? "" : value).trim();
  if (!v) return "";
  return "<div class='card-line'><span class='lbl'>"+esc(label)+"</span> "+esc(v)+"</div>";
}
function companyName(p) {
  return String((p && (p.vendor_name || p.vendor)) || "").trim();
}
function oemBadge(p) {
  const label = String((p && p.oem_label) || "").trim();
  if (!label) return "";
  const cls = label === "แท้" ? "oem-y" : (label === "ไม่แท้" ? "oem-n" : "");
  return " <span class='badge "+cls+"'>"+esc(label)+"</span>";
}
function branchStockLocLine(branch, qtyVal, loc, unit) {
  const hasQty = qtyVal != null && qtyVal !== "";
  const locText = String(loc || "").trim();
  if (!hasQty && !locText) return "";
  const bits = [];
  if (hasQty) bits.push(qty(qtyVal) + (unit ? " "+unit : ""));
  if (locText) bits.push(locText);
  return "<div class='card-stock'><span class='lbl'>"+esc(branch)+"</span> "+esc(bits.join(" · "))+"</div>";
}
function productStockFields(p) {
  const unit = String(p.ui1 || "").trim();
  const qtyHq = p.qtyoh2_hq != null ? p.qtyoh2_hq : (String(p.site||"").toUpperCase()==="HQ" ? p.qtyoh2 : null);
  const qtySyp = p.qtyoh2_syp != null ? p.qtyoh2_syp : (String(p.site||"").toUpperCase()==="SYP" ? p.qtyoh2 : null);
  const locHq = (p.location_hq || "").trim();
  const locSyp = (p.location_syp || "").trim();
  const price1 = (p.prices && p.prices.PRICE1 != null) ? p.prices.PRICE1 : null;
  return { unit: unit, qtyHq: qtyHq, qtySyp: qtySyp, locHq: locHq, locSyp: locSyp, price1: price1 };
}
function stockCellHtml(qtyVal, loc, unit) {
  const hasQty = qtyVal != null && qtyVal !== "";
  const locText = String(loc || "").trim();
  if (!hasQty && !locText) return "—";
  const q = hasQty ? (qty(qtyVal) + (unit ? " "+esc(unit) : "")) : "—";
  // Line 1: on-hand qty; line 2: full location (CSS .loc { display:block }, no ellipsis).
  return "<span class='qty'>"+q+"</span>"
    + (locText ? "<span class='loc'>"+esc(locText)+"</span>" : "");
}
function compactStockHtml(branch, qtyVal, loc, unit) {
  const hasQty = qtyVal != null && qtyVal !== "";
  const locText = String(loc || "").trim();
  if (!hasQty && !locText) return "";
  return "<div><span class='lbl'>"+esc(branch)+"</span> "
    + (hasQty ? esc(qty(qtyVal)+(unit ? " "+unit : "")) : "—")
    + (locText ? " <span class='loc'>"+esc(locText)+"</span>" : "")
    + "</div>";
}
function markActiveResult(i) {
  document.querySelectorAll(".result-sel").forEach(el => el.classList.remove("active"));
  document.querySelectorAll(".card").forEach(el => el.classList.remove("active"));
  if (i == null) return;
  document.querySelectorAll('.result-sel[data-pi="'+i+'"]').forEach(el => el.classList.add("active"));
  const legacy = document.getElementById("c"+i);
  if (legacy) legacy.classList.add("active");
}
// Long lists ("CXZ,FVM240,EXZ275") wrap after a separator instead of inside a code.
function wrapText(s) { return esc(s).replace(/[,/+]/g, "$&<wbr>"); }
function productRowHtml(p, i) {
  const s = productStockFields(p);
  const priceTxt = s.price1 != null ? Number(s.price1).toLocaleString("th-TH") : "—";
  const remHtml = remarksHitHtml(p);
  const nameCell = wrapText(p.descr||"—") + (remHtml || "");
  return "<tr class='result-sel' data-pi='"+i+"' onclick='showP("+i+")'>"
    +"<td data-c='bcode' class='cell-code'><div class='code-line'><span class='code-txt' title='"+esc(p.bcode||"")+"'>"+esc(p.bcode)+"</span>"
    +copyBtnHtml(p.bcode)+(p.do_not_restock ? noRestockIconHtml() : "")+"</div></td>"
    +"<td data-c='descr' class='cell-name' title='"+esc(p.descr||"")+"'>"+nameCell+"</td>"
    +"<td data-c='model' class='cell-model' title='"+esc(p.model||"")+"'>"+wrapText(p.model)+"</td>"
    +"<td data-c='brand' class='cell-brand' title='"+esc(p.brand||"")+"'>"+wrapText(p.brand)+"</td>"
    +"<td data-c='pcode' class='cell-pcode' title='"+esc(p.pcode||"")+"'>"+wrapText(p.pcode)+"</td>"
    +"<td data-c='mcode' class='cell-mcode' title='"+esc(p.mcode||"")+"'>"+wrapText(p.mcode)+"</td>"
    +"<td data-c='price' class='num cell-price'>"+priceTxt+"</td>"
    +"<td data-c='qty_hq' class='cell-stock'>"+stockCellHtml(s.qtyHq, s.locHq, s.unit)+"</td>"
    +"<td data-c='qty_syp' class='cell-stock'>"+stockCellHtml(s.qtySyp, s.locSyp, s.unit)+"</td>"
    +"</tr>";
}
function productCardHtml(p, i) {
  const s = productStockFields(p);
  const metaBits = [];
  if (p.model && colOn("model")) metaBits.push(p.model);
  if (p.brand && colOn("brand")) metaBits.push(p.brand);
  const codes = [];
  if (p.pcode && colOn("pcode")) codes.push("แท้ "+p.pcode);
  if (p.mcode && colOn("mcode")) codes.push("โรงงาน "+p.mcode);
  const stockHq = compactStockHtml("HQ", s.qtyHq, s.locHq, s.unit);
  const stockSyp = compactStockHtml("SYP", s.qtySyp, s.locSyp, s.unit);
  let stock = (colOn("qty_hq") ? stockHq : "") + (colOn("qty_syp") ? stockSyp : "");
  if (!stockHq && !stockSyp && p.qtyoh2 != null) {
    stock = "<div><span class='lbl'>คงเหลือ</span> "+esc(qty(p.qtyoh2)+(s.unit ? " "+s.unit : ""))+"</div>";
  }
  // Keep "ราคาขาย 1" label for list price (PRICE1) so staff recognize the field.
  // Mobile card: label + amount on separate lines (small muted / bold larger), right-aligned.
  const priceHtml = !colOn("price") ? "" : s.price1 != null
    ? "<div class='c-price'><span class='c-price-lbl'>ราคาขาย 1</span>"
      +"<span class='c-price-val'>"+Number(s.price1).toLocaleString("th-TH")+" บาท</span></div>"
    : "<div class='c-price'>—</div>";
  return "<button type='button' class='card compact result-sel' data-pi='"+i+"' id='c"+i+"' onclick='showP("+i+")'>"
    +"<div class='c-head'><strong>"+esc(p.bcode)+"</strong>"+copyBtnHtml(p.bcode, "span")
    +(p.do_not_restock ? noRestockIconHtml() : "")+"</div>"
    +(colOn("descr") ? "<div class='card-name'>"+esc(p.descr||"—")+"</div>" : "")
    +"<div class='c-meta'>"
    +(metaBits.length ? esc(metaBits.join(" · ")) : "")
    +(metaBits.length && codes.length ? "<br/>" : "")
    +(codes.length ? esc(codes.join(" · ")) : "")
    +"</div>"
    +(remarksHitHtml(p) || "")
    +priceHtml
    +(stock ? "<div class='c-stock'>"+stock+"</div>" : "")
    +"</button>";
}
function productResultsHtml(products) {
  if (!products || !products.length) return "";
  const rows = products.map((p, i) => productRowHtml(p, i)).join("");
  const cards = products.map((p, i) => productCardHtml(p, i)).join("");
  return "<div class='results-table-wrap'><table class='results-table'>"
    +"<thead><tr>"
    +sortTh("bcode","รหัสสินค้า","col-code")+sortTh("descr","ชื่อสินค้า","col-name")
    +sortTh("model","รุ่น","col-model")+sortTh("brand","ยี่ห้อ","col-brand")
    +sortTh("pcode","เบอร์แท้","col-pcode")+sortTh("mcode","เบอร์โรงงาน","col-mcode")
    +sortTh("price","ราคาขาย","num col-price")
    +sortTh("qty_hq","HQ","col-stock")+sortTh("qty_syp","SYP","col-stock")
    +"</tr></thead><tbody>"+rows+"</tbody></table></div>"
    +"<div class='results-cards'>"+cards+"</div>";
}
function listToolbarHtml(nProducts) {
  const label = nProducts
    ? ("สินค้า "+nProducts.toLocaleString("th-TH")+" รายการ")
    : "";
  const sortLbl = sortLabelFor($("sort") ? $("sort").value : "");
  const reset = sortLbl
    ? "<button type='button' class='sort-reset' id='sortReset' title='กลับเป็นเรียงแบบตรงที่สุด'>เรียง "+esc(sortLbl)+" · ✕ ตรงที่สุด</button>"
    : "";
  return "<div class='list-toolbar'><div class='meta' id='listCount'>"+esc(label)+"</div>"+reset
    +"<button type='button' id='colBtn' aria-haspopup='dialog'>⚙ ตั้งค่าคอลัมน์</button></div>";
}
// Product list layout: shown columns, their widths and the two-pane ratio, remembered per user.
// w = share of the table at the default 70%, min = px below which the text gets hard to read.
const COLS = [
  {k:"bcode", label:"รหัสสินค้า", w:120, min:118, locked:true},
  {k:"descr", label:"ชื่อสินค้า", w:178, min:110},
  {k:"model", label:"รุ่น", w:116, min:62},
  {k:"brand", label:"ยี่ห้อ", w:66, min:54},
  {k:"pcode", label:"เบอร์แท้", w:102, min:74},
  {k:"mcode", label:"เบอร์โรงงาน", w:96, min:74},
  {k:"price", label:"ราคาขาย", w:72, min:70},
  {k:"qty_hq", label:"สต็อก HQ", w:80, min:66},
  {k:"qty_syp", label:"สต็อก SYP", w:80, min:66},
];
const LAYOUT_KEY = "kcw.parts9.layout.v1:" + __USER_KEY__;
const SPLIT_DEFAULT = 70, SPLIT_PX = 9, DETAIL_MIN_PX = 280, SCROLLBAR_PX = 17;
let layout = loadLayout();
function loadLayout() {
  const out = {split: SPLIT_DEFAULT, hidden: [], w: {}};
  try {
    const d = JSON.parse(localStorage.getItem(LAYOUT_KEY)) || {};
    if (d.split >= 20 && d.split <= 90) out.split = d.split;
    COLS.forEach(c => {
      if (!c.locked && Array.isArray(d.hidden) && d.hidden.includes(c.k)) out.hidden.push(c.k);
      if (d.w && d.w[c.k] > 0 && isFinite(d.w[c.k])) out.w[c.k] = d.w[c.k];
    });
  } catch (e) {}
  return out;
}
function saveLayout() {
  try { localStorage.setItem(LAYOUT_KEY, JSON.stringify(layout)); } catch (e) {}
}
function colOn(k) { return !layout.hidden.includes(k); }
function shownCols() { return COLS.filter(c => colOn(c.k)); }
function colShare(c) { return layout.w[c.k] || c.w; }
function colsMinPx() { return shownCols().reduce((sum, c) => sum + c.min, 0); }
function listPadPx() {
  const st = getComputedStyle($("list"));
  return parseFloat(st.paddingLeft) + parseFloat(st.paddingRight);
}
// Share the room between the shown columns, lifting any that would fall below its minimum.
function fitCols(room) {
  const px = {};
  let rest = shownCols();
  for (;;) {
    const sum = rest.reduce((t, c) => t + colShare(c), 0);
    const small = rest.filter(c => colShare(c) / sum * room < c.min);
    if (!small.length || small.length === rest.length) {
      rest.forEach(c => { px[c.k] = colShare(c) / sum * room; });
      return px;
    }
    small.forEach(c => { px[c.k] = c.min; room -= c.min; });
    rest = rest.filter(c => !small.includes(c));
  }
}
function applyCols() {
  const list = $("list");
  COLS.forEach(c => list.classList.toggle("hide-"+c.k, !colOn(c.k)));
  if (!list.clientWidth) return;
  const room = list.clientWidth - listPadPx();
  list.classList.toggle("as-cards", room < colsMinPx());
  const px = fitCols(room);
  Object.keys(px).forEach(k => list.style.setProperty("--w-"+k, (px[k] / room * 100).toFixed(3)+"%"));
}
// Keep both panes readable: the table gets its minimum when the screen can afford it.
function clampSplit(listPx, total) {
  const max = total - DETAIL_MIN_PX;
  const need = colsMinPx() + listPadPx() + SCROLLBAR_PX;
  return Math.min(Math.max(listPx, need <= max ? need : 0), max);
}
function applySplit() {
  const main = $("mainPane");
  const total = main.clientWidth - SPLIT_PX;
  if (!(total > 0) || isMobileLayout()) return;
  const listPx = clampSplit(total * layout.split / 100, total);
  main.style.setProperty("--list-fr", listPx+"fr");
  main.style.setProperty("--detail-fr", (total - listPx)+"fr");
  $("paneSplit").setAttribute("aria-valuenow", Math.round(listPx / total * 100));
}
function applyLayout() { applySplit(); applyCols(); }
function moveSplit(listPx) {
  const total = $("mainPane").clientWidth - SPLIT_PX;
  layout.split = Math.min(90, Math.max(20, clampSplit(listPx, total) / total * 100));
  applyLayout();
}
// Follow the pointer until released; done() saves.
function dragX(e, grip, move) {
  e.preventDefault();
  const x0 = e.clientX;
  const onMove = (ev) => move(ev.clientX - x0);
  const end = () => {
    grip.removeEventListener("pointermove", onMove);
    grip.classList.remove("on");
    document.body.classList.remove("col-dragging");
    saveLayout();
  };
  grip.setPointerCapture(e.pointerId);
  grip.classList.add("on");
  document.body.classList.add("col-dragging");
  grip.addEventListener("pointermove", onMove);
  grip.addEventListener("lostpointercapture", end, {once: true});
}
// Moving a line only trades width between its two columns, so the table never outgrows the pane.
function startColDrag(e, grip) {
  const cols = shownCols();
  const at = cols.findIndex(c => c.k === grip.dataset.grip);
  if (at < 1) return;
  const px = fitCols($("list").clientWidth - listPadPx());
  const left = cols[at - 1], right = cols[at];
  const l0 = px[left.k], r0 = px[right.k];
  // Same scale as before, so hidden columns come back at their old proportion.
  const scale = cols.reduce((t, c) => t + colShare(c), 0) / cols.reduce((t, c) => t + px[c.k], 0);
  dragX(e, grip, (dx) => {
    const d = Math.min(Math.max(dx, left.min - l0), r0 - right.min);
    cols.forEach(c => { layout.w[c.k] = px[c.k] * scale; });
    layout.w[left.k] = (l0 + d) * scale;
    layout.w[right.k] = (r0 - d) * scale;
    applyCols();
  });
}
function drawColMenu() {
  $("colMenu").innerHTML = "<strong>แสดงคอลัมน์</strong>"
    +COLS.map(c => "<label"+(c.locked ? " class='locked'" : "")+"><input type='checkbox' data-col='"+c.k+"'"
      +(colOn(c.k) ? " checked" : "")+(c.locked ? " disabled" : "")+"/>"+esc(c.label)+"</label>").join("")
    +"<p>ลากเส้นแบ่งที่หัวตารางหรือแถบกลางจอเพื่อปรับความกว้าง ระบบจำค่าของคุณไว้ในเครื่องนี้</p>"
    +"<button type='button' id='colReset'>คืนค่าเริ่มต้น</button>";
}
function openColMenu(btn) {
  const menu = $("colMenu");
  drawColMenu();
  menu.hidden = false;
  const r = btn.getBoundingClientRect();
  const top = Math.max(8, Math.min(r.bottom + 4, window.innerHeight - menu.offsetHeight - 8));
  menu.style.top = top+"px";
  menu.style.maxHeight = (window.innerHeight - 16)+"px";
  menu.style.left = Math.max(8, r.right - menu.offsetWidth)+"px";
}
function closeColMenu() { $("colMenu").hidden = true; }
function columnsChanged() {
  saveLayout();
  applyLayout();
  const cards = document.querySelector("#list .results-cards");
  if (!cards) return;
  cards.innerHTML = ITEMS.map((p, i) => productCardHtml(p, i)).join("");
  if (detailCtx.idx != null) markActiveResult(detailCtx.idx);
}
let detailCollapsed = false;
const DETAIL_COLLAPSE_KEY = "kcw.parts9.detailCollapsed";
function setDetailCollapsed(v) {
  detailCollapsed = !!v;
  const main = $("mainPane");
  if (main) main.classList.toggle("detail-collapsed", detailCollapsed);
  try { localStorage.setItem(DETAIL_COLLAPSE_KEY, detailCollapsed ? "1" : "0"); } catch (e) {}
  const btn = $("detailToggle");
  if (btn) btn.textContent = detailCollapsed ? "แสดงรายละเอียด" : "ซ่อนรายละเอียด";
}
function toggleDetailPane() {
  setDetailCollapsed(!detailCollapsed);
  if (!detailCollapsed && detailCtx && detailCtx.idx != null) {
    markActiveResult(detailCtx.idx);
  }
}
function syncHdrHeight() {
  const hdr = $("hdr");
  if (!hdr) return;
  document.documentElement.style.setProperty("--hdr-h", hdr.offsetHeight + "px");
}
function imgErr(el) {
  el.style.display = "none";
  const btn = el.closest && el.closest(".photo-thumb-btn");
  if (btn) btn.style.display = "none";
}
function openPhoto(url) {
  const overlay = $("photo-overlay");
  const img = $("photo-img");
  if (!overlay || !img || !url) return;
  img.alt = "รูปสินค้า";
  img.src = url;
  overlay.hidden = false;
}
function closePhoto() {
  const overlay = $("photo-overlay");
  const img = $("photo-img");
  if (!overlay || overlay.hidden) return;
  overlay.hidden = true;
  if (img) img.removeAttribute("src");
}
const SEARCH_PANEL_KEY = "kcw.parts9.searchPanel";
function isMobileLayout() { return window.matchMedia("(max-width:879px)").matches; }
function searchSummaryText() {
  const mode = (MODES.find((m) => m.id === KIND) || {}).label || KIND;
  const q = currentQuery();
  const site = $("site") ? $("site").options[$("site").selectedIndex].text : "";
  const cat = $("category");
  const catLabel = cat && cat.value ? (CATEGORY_LABELS[cat.value] || cat.value) : "";
  const sort = $("sort");
  const sortLabel = sortLabelFor(sort ? sort.value : "");
  const parts = [mode];
  if (catLabel) parts.push(catLabel);
  if (sortLabel) parts.push("เรียง "+sortLabel);
  if (q) parts.push(q);
  if (site) parts.push(site);
  return parts.join(" · ");
}
function updateSearchSummary() {
  const el = $("searchSummary");
  if (el) el.textContent = searchSummaryText();
}
function setSearchPanelOpen(open) {
  const hdr = $("hdr");
  const btn = $("searchToggle");
  if (!hdr || !btn) return;
  if (!isMobileLayout()) {
    hdr.classList.remove("search-collapsed");
    btn.setAttribute("aria-expanded", "true");
    btn.textContent = "ซ่อน";
    syncHdrHeight();
    return;
  }
  const show = !!open;
  hdr.classList.toggle("search-collapsed", !show);
  btn.setAttribute("aria-expanded", show ? "true" : "false");
  btn.textContent = show ? "ซ่อน" : "ค้นหา";
  updateSearchSummary();
  try { localStorage.setItem(SEARCH_PANEL_KEY, show ? "1" : "0"); } catch (e) {}
  syncHdrHeight();
}
function collapseSearchPanelIfMobile() {
  if (isMobileLayout()) setSearchPanelOpen(false);
}
function expandSearchPanel() {
  setSearchPanelOpen(true);
}
function isCodeSizeMode() { return KIND === "code_size"; }
function isProductMode() { return KIND === "all" || KIND === "product" || KIND === "code_size"; }
function initCategorySelect() {
  const sel = $("category");
  if (!sel) return;
  Object.keys(CATEGORY_LABELS).sort().forEach((code) => {
    const opt = document.createElement("option");
    opt.value = code;
    opt.textContent = code + " — " + CATEGORY_LABELS[code];
    sel.appendChild(opt);
  });
}
function initCode1Select() {
  const sel = $("code1");
  if (!sel) return;
  Object.keys(CODE1_LABELS).sort().forEach((letter) => {
    const opt = document.createElement("option");
    opt.value = letter;
    opt.textContent = letter + " — " + CODE1_LABELS[letter];
    sel.appendChild(opt);
  });
}
function resetCodeSizeForm() {
  const sel = $("code1");
  if (sel) sel.value = "";
  document.querySelectorAll("#sizeFields .size-slot").forEach((slot) => {
    slot.hidden = true;
    const inp = slot.querySelector(".size-inp");
    if (inp) inp.value = "";
  });
  const hint = $("codeSizeHint");
  if (hint) hint.hidden = false;
  const panel = $("codeSizePanel");
  if (panel) panel.setAttribute("aria-hidden", "true");
}
function setDocsView(on) {
  $("mainPane").classList.toggle("docs-view", on);
  applyLayout();
}
function toggleSearchChrome() {
  const main = document.querySelector(".search-main");
  const panel = $("codeSizePanel");
  const q = $("q");
  if (!main || !panel || !q) return;
  main.classList.toggle("mode-product", isProductMode());
  setDocsView(!isProductMode());
  if (isCodeSizeMode()) {
    main.classList.add("mode-code-size");
    panel.setAttribute("aria-hidden", "false");
    q.setAttribute("aria-hidden", "true");
    updateSearchButton();
  } else {
    main.classList.remove("mode-code-size");
    panel.setAttribute("aria-hidden", "true");
    q.setAttribute("aria-hidden", "false");
    resetCodeSizeForm();
    const btn = $("searchBtn");
    if (btn) btn.disabled = false;
  }
}
function renderSizeFields(code) {
  const labels = SIZE_LABELS[code] || [null, null, null];
  document.querySelectorAll("#sizeFields .size-slot").forEach((slot) => {
    const idx = parseInt(slot.dataset.slot, 10) - 1;
    const lbl = labels[idx];
    const inp = slot.querySelector(".size-inp");
    const lblEl = slot.querySelector(".size-lbl");
    if (lbl) {
      slot.hidden = false;
      lblEl.textContent = lbl;
      inp.setAttribute("aria-label", lbl + " ขนาด");
      inp.placeholder = lbl;
    } else {
      slot.hidden = true;
      inp.value = "";
    }
  });
  const hint = $("codeSizeHint");
  if (hint) hint.hidden = !!code;
  updateSearchButton();
  if (code) {
    const first = document.querySelector("#sizeFields .size-slot:not([hidden]) .size-inp");
    if (first) first.focus();
  }
}
function codeSizeValid() {
  const code = ($("code1") && $("code1").value) || "";
  if (!code) return false;
  return Array.from(document.querySelectorAll("#sizeFields .size-inp")).some((inp) => {
    const slot = inp.closest(".size-slot");
    return slot && !slot.hidden && inp.value.trim();
  });
}
function buildCodeSizeQuery() {
  const code = (($("code1") && $("code1").value) || "").trim();
  if (!code) return "";
  const labels = SIZE_LABELS[code] || [];
  const parts = [code];
  document.querySelectorAll("#sizeFields .size-slot").forEach((slot) => {
    if (slot.hidden) return;
    const idx = parseInt(slot.dataset.slot, 10) - 1;
    const lbl = labels[idx];
    const val = slot.querySelector(".size-inp").value.trim();
    if (lbl && val) parts.push(lbl, val);
  });
  return parts.join(" ");
}
function updateSearchButton() {
  const btn = $("searchBtn");
  if (!btn) return;
  btn.disabled = isCodeSizeMode() && !codeSizeValid();
}
function currentQuery() {
  if (isCodeSizeMode()) return buildCodeSizeQuery();
  return $("q").value.trim();
}
function setKind(k) {
  KIND = k;
  document.querySelectorAll("#modes button").forEach(b => b.classList.toggle("on", b.dataset.k === k));
  toggleSearchChrome();
  if (!isCodeSizeMode()) $("q").placeholder = PLACE[k] || PLACE.all;
  if (isMobileLayout()) setSearchPanelOpen(true);
  updateSearchSummary();
  if (k === "iclow" || k === "ap" || currentQuery()) go();
  else if (k === "code_size") {
    resetSearch();
    $("list").innerHTML = "<div class='empty'>เลือกประเภทชิ้นส่วน แล้วกรอกขนาด (กรอกบางช่องก็ค้นได้)</div>";
    $("detail").innerHTML = "";
  }
  else { resetSearch(); $("list").innerHTML = "<div class='empty'>พิมพ์ค้นหาด้านบน</div>"; $("detail").innerHTML = ""; }
}
function drawModes() {
  document.querySelectorAll("#modes button").forEach(b => b.classList.toggle("on", b.dataset.k === KIND));
}
let _t = null;
// Slow responses may arrive after the user moved on. Every request keeps the generation it
// started with and is dropped when that generation is no longer current.
let searchGen = 0;  // list pane: bumped by each search / mode change
let detailGen = 0;  // detail pane: bumped by each selection (not by a re-render of the same one)
function resetDetail() {
  detailGen += 1;
  histGen += 1;
  histBcode = "";
  detailCtx = {idx: null, product: null, movement: null, fifo: null};
  closeManageDlg();
  return detailGen;
}
function resetSearch() {
  clearTimeout(_t);
  searchGen += 1;
  resetDetail();
  return searchGen;
}
function scheduleGo() {
  clearTimeout(_t);
  // Live typing must not auto-hide the mobile search panel.
  _t = setTimeout(() => go(null, { collapse: false }), 380);
}
async function go(ev, opts) {
  if (ev && typeof ev.preventDefault === "function") ev.preventDefault();
  const collapse = !!(opts && opts.collapse) || !!(ev && ev.type === "submit");
  const q = currentQuery();
  const site = $("site").value;
  const skip = $("skip").checked ? "1" : "0";
  const shopOnly = $("shoponly").checked ? "1" : "0";
  if (!q && KIND !== "iclow" && KIND !== "ap") return false;
  const gen = resetSearch();
  $("list").innerHTML = "<div class='empty'>กำลังค้น…</div>";
  $("detail").innerHTML = "";
  try {
    if (KIND === "ap") {
      const r = await fetch("/parts9/api/ap/search?site="+encodeURIComponent(site)+"&q="+encodeURIComponent(q));
      const data = await r.json();
      if (gen !== searchGen) return false;
      if (!r.ok) {
        $("list").innerHTML = "<div class='empty'>"+esc(data.detail || ("HTTP "+r.status))+"</div>";
        return false;
      }
      renderApSearch(data, { collapse });
      return false;
    }
    let url = "/parts9/api/search?site="+encodeURIComponent(site)+"&include_skip="+skip+"&shop_only="+shopOnly+"&kind="+encodeURIComponent(KIND)+"&q="+encodeURIComponent(q);
    const cat = $("category");
    if (cat && cat.value && isProductMode()) url += "&category="+encodeURIComponent(cat.value);
    const sort = $("sort");
    if (sort && sort.value && sort.value !== "relevance" && isProductMode()) {
      url += "&sort="+encodeURIComponent(sort.value);
    }
    const r = await fetch(url);
    const data = await r.json();
    if (gen !== searchGen) return false;
    if (!r.ok) {
      $("list").innerHTML = "<div class='empty'>"+esc(data.detail || ("HTTP "+r.status))+"</div>";
      return false;
    }
    render(data, { collapse });
  } catch (e) {
    if (gen !== searchGen) return false;
    $("list").innerHTML = "<div class='empty'>ค้นไม่สำเร็จ "+esc(e && e.message ? e.message : e)+"</div>";
  }
  return false;
}
function stBadge(st) {
  const k = st || "";
  return "<span class='badge "+esc(k)+"'>"+esc(STATUS_TH[k] || k)+"</span>";
}
function render(data, opts) {
  const products = data.products || [];
  DOCS = data.documents || (data.document ? [data.document] : []);
  ITEMS = products;
  SUMMARY = data.iclow_summary || null;
  if (!products.length && !DOCS.length && !SUMMARY) {
    $("list").innerHTML = "<div class='empty'>ไม่พบ "+esc(data.error||"")+"</div>";
    $("detail").innerHTML = "";
    return;
  }
  setDocsView(!products.length);
  let html = "";
  if (products.length) html += listToolbarHtml(products.length);
  if (SUMMARY && KIND === "iclow") {
    html += "<button class='card' onclick='showSummary()'><div><strong>สรุปค้างรับ "+esc(SUMMARY.site||"")+"</strong>"
      +"<div class='meta'>ค้างรับ "+esc((SUMMARY.totals||{}).pending_lines)+" บรรทัด · "
      +esc((SUMMARY.totals||{}).pending_pos)+" ใบ PO</div></div></button>";
  }
  DOCS.forEach((d,i) => {
    const h = d.header || {};
    const counts = (d.iclow && d.iclow.counts) || {};
    const extra = d.kind === "iclow"
      ? ("ค้างรับ "+(counts.pending||0)+" · รับแล้ว "+(counts.received||0))
      : (h.ACCTNAME || h.VENDOR || "");
    const when = h.BILLDATE||h.DOCDATE||h.VOUCDATE||h.NOTEDATE||"";
    const noteBit = (h.NOTENO && h.NOTENO !== (d.docno||"")) ? (" · โน้ต "+h.NOTENO) : "";
    html += "<button class='card' id='d"+i+"' onclick='showDoc("+i+")'><div>"
      +"<span class='badge "+esc(d.kind)+"'>"+esc(d.kind_label || d.kind)+"</span> "
      +"<strong>"+esc(d.docno || h.BILLNO||h.DOCNO||h.VOUCNO||h.NOTENO||"")+"</strong>"
      +"<div class='meta'>"+esc(extra)+" · "+esc(when)+esc(noteBit)+"</div></div></button>";
  });
  html += productResultsHtml(products);
  $("list").innerHTML = html || "<div class='empty'>ไม่พบ</div>";
  if (KIND === "iclow" && SUMMARY && !DOCS.length) showSummary();
  else if (DOCS.length && !products.length) showDoc(0);
  else if (products[0]) showP(0);
  else if (DOCS.length) showDoc(0);
  updateSearchSummary();
  syncHdrHeight();
  // Only collapse on explicit search submit / Enter — not live typing debounce.
  if (opts && opts.collapse && (products.length || DOCS.length || SUMMARY)) collapseSearchPanelIfMobile();
}
function kvTable(obj) {
  const skip = new Set(["ID"]);
  return "<table>"+Object.keys(obj).filter(k => !skip.has(k) && String(obj[k]||"").trim() !== "").map(k =>
    "<tr><th>"+esc(colTh(k))+"</th><td>"+(MONEY_KEYS.has(k) ? money(obj[k]) : esc(obj[k]))+"</td></tr>"
  ).join("")+"</table>";
}
function lineTable(rows, cols) {
  if (!rows || !rows.length) return "<p class='meta'>ไม่มีบรรทัด</p>";
  const use = cols || Object.keys(rows[0]);
  const head = use.map(c => {
    const num = (c === "FIFO_UNIT" || c === "FIFO_EXT" || c === "MARGIN" || c === "VS_LAST" || c === "VS_AVG");
    return "<th"+(num ? " class='num'" : "")+">"+esc(colTh(c))+"</th>";
  }).join("");
  const body = rows.map((row, i) => "<tr>"+use.map(c => {
    let v = row[c] || "";
    if (c === "LINE") return "<td>"+(i+1)+"</td>";
    if (c === "status" || c === "FIFO_STATUS") return "<td>"+(row[c] ? stBadge(row[c]) : "—")+"</td>";
    if (c === "MARGIN" || c === "VS_LAST" || c === "VS_AVG") {
      const n = Number(row[c]);
      if (row[c] == null || row[c] === "" || !isFinite(n)) return "<td class='num'>—</td>";
      const sign = (c !== "MARGIN" && n > 0) ? "+" : "";
      return "<td class='num'>"+sign+n.toLocaleString("th-TH", {maximumFractionDigits: 1})+"%</td>";
    }
    if (c === "BCODE" && v) return "<td><button class='linkish' data-jump='product' data-q='"+esc(v)+"'>"+esc(v)+"</button></td>";
    if (c === "QTY") return "<td>"+qty(v)+"</td>";
    if (c === "FIFO_UNIT" || c === "FIFO_EXT") return "<td class='num'>"+(row[c] == null || row[c] === "" ? "—" : money(row[c]))+"</td>";
    if (MONEY_KEYS.has(c)) return "<td>"+money(v)+"</td>";
    return "<td>"+esc(v)+"</td>";
  }).join("")+"</tr>").join("");
  return "<table><thead><tr>"+head+"</tr></thead><tbody>"+body+"</tbody></table>";
}
function jumpProduct(bcode) {
  KIND = "product";
  drawModes();
  toggleSearchChrome();
  $("q").placeholder = PLACE.product;
  $("q").value = bcode;
  go();
}
function jumpIclow(q) {
  KIND = "iclow";
  drawModes();
  toggleSearchChrome();
  $("q").placeholder = PLACE.iclow;
  $("q").value = q;
  go();
}
function jumpAp(acctno) {
  KIND = "ap";
  drawModes();
  toggleSearchChrome();
  $("q").placeholder = PLACE.ap;
  $("q").value = acctno || "";
  updateSearchSummary();
  Promise.resolve(go(null, { collapse: true })).then(() => {
    const i = APS.findIndex(a => a.acctno === acctno);
    if (i >= 0) showAp(i);
  });
}
function renderApSearch(data, opts) {
  APS = data.accounts || [];
  AP_DETAIL = null;
  if (!APS.length) {
    $("list").innerHTML = "<div class='empty'>ไม่พบเจ้าหนี้ "+esc(data.error||"")+"</div>";
    $("detail").innerHTML = "";
    return;
  }
  let html = "";
  APS.forEach((a, i) => {
    html += "<button class='card' id='ap"+i+"' onclick='showAp("+i+")'><div>"
      +"<span class='badge ap'>AP</span> <strong>"+esc(a.acctno)+"</strong>"
      +"<div class='meta'>"+esc(a.acctname||"")+(a.phone ? " · "+esc(a.phone) : "")+"</div></div></button>";
  });
  $("list").innerHTML = html;
  if (opts && opts.collapse && isMobileLayout()) setSearchPanelOpen(false);
  if (APS.length === 1) showAp(0);
}
async function showAp(i) {
  const a = APS[i];
  if (!a) return;
  document.querySelectorAll(".list .card").forEach(c => c.classList.remove("active"));
  const el = $("ap"+i); if (el) el.classList.add("active");
  const gen = resetDetail();
  const site = $("site").value;
  $("detail").innerHTML = "<div class='empty'>กำลังโหลดแนะนำสั่งซื้อ…</div>";
  try {
    const r = await fetch("/parts9/api/ap/"+encodeURIComponent(a.acctno)+"?site="+encodeURIComponent(site)+"&days=365");
    const data = await r.json();
    if (gen !== detailGen) return;
    if (!r.ok) {
      $("detail").innerHTML = "<div class='empty'>"+esc(data.detail || ("HTTP "+r.status))+"</div>";
      return;
    }
    AP_DETAIL = data;
    AP_FILTER = "should_order";
    renderApDetail();
  } catch (e) {
    if (gen !== detailGen) return;
    $("detail").innerHTML = "<div class='empty'>โหลดไม่สำเร็จ "+esc(e && e.message ? e.message : e)+"</div>";
  }
}
function setApFilter(f) {
  AP_FILTER = f;
  renderApDetail();
}
function stBadgeOrder(st) {
  const k = st || "";
  return "<span class='badge "+esc(k)+"'>"+esc(ORDER_STATUS_TH[k] || k)+"</span>";
}
function renderApDetail() {
  const data = AP_DETAIL;
  if (!data) return;
  const acc = data.account || {};
  const ac = data.ai_counts || {};
  const ic = data.iclow_counts || {};
  const filters = [
    ["should_order", "ควรสั่ง "+(ac.should_order||0)],
    ["all", "ทั้งหมด "+(ac.total||0)],
    ["pending_insight", "รอ insight "+(ac.pending_insight||0)],
    ["caution", "ระวัง "+(ac.caution||0)],
  ];
  let aiRows = data.ai_lines || [];
  if (AP_FILTER !== "all") aiRows = aiRows.filter(x => x.order_status === AP_FILTER);
  const aiTable = !aiRows.length
    ? "<div class='empty'>ไม่มีรายการในตัวกรองนี้</div>"
    : "<div class='table-wrap'><table><thead><tr>"
      +"<th>รหัส</th><th>สถานะ</th><th>สต็อก</th><th>สั่ง</th><th>ซื้อ12ด.</th></tr></thead><tbody>"
      + aiRows.map(ln => {
          const badges = stBadgeOrder(ln.order_status)
            + (ln.in_iclow ? " <span class='badge in_iclow'>มีใน ICLOW</span>" : "");
          const oh = qty(ln.qtyoh_total);
          const ord = ln.order_status === "should_order"
            ? (qty(ln.order_qty_now != null ? ln.order_qty_now : ln.suggested_order_qty) + " " + esc(ln.order_unit||""))
            : "—";
          return "<tr class='ap-line' onclick='jumpProduct("+JSON.stringify(ln.bcode)+")'>"
            +"<td><strong>"+esc(ln.bcode)+"</strong><div class='meta'>"+esc((ln.descr||"").slice(0,48))+"</div>"
            +(ln.summary ? "<div class='meta'>"+esc(String(ln.summary).slice(0,72))+"</div>" : "")
            +"</td>"
            +"<td>"+badges+"</td>"
            +"<td>"+oh+"</td>"
            +"<td>"+ord+"</td>"
            +"<td>"+qty(ln.buy_qty)+"</td></tr>";
        }).join("")
      +"</tbody></table></div>";

  const icLines = (data.iclow_lines || []).filter(x => x.status === "to_order" || x.status === "pending");
  const icTable = !icLines.length
    ? "<div class='empty'>ไม่มี ICLOW รอสั่ง/ค้างรับ</div>"
    : "<div class='table-wrap'><table><thead><tr>"
      +"<th>สถานะ</th><th>PO</th><th>รหัส</th><th>จำนวน</th></tr></thead><tbody>"
      + icLines.map(ln => "<tr class='ap-line' onclick='jumpProduct("+JSON.stringify(ln.bcode)+")'>"
        +"<td>"+stBadge(ln.status)+"</td>"
        +"<td>"+esc(ln.docno)+"<div class='meta'>"+esc(ln.docdate||"")+"</div></td>"
        +"<td><strong>"+esc(ln.bcode)+"</strong><div class='meta'>"+esc((ln.descr||"").slice(0,40))+"</div></td>"
        +"<td>"+qty(ln.qty)+" "+esc(ln.ui||"")+"</td></tr>").join("")
      +"</tbody></table></div>";

  $("detail").innerHTML =
    "<div class='detail-overview'>"
    +"<div class='meta'>เจ้าหนี้ AP</div>"
    +"<h2>"+esc(acc.acctno||"")+"</h2>"
    +"<p class='descr'>"+esc(acc.acctname||"")+"</p>"
    +(acc.phone ? "<div class='meta'>โทร "+esc(acc.phone)+"</div>" : "")
    +"<div class='meta'>snap "+esc(data.snap_id||"—")
      +(data.snap_error ? " · "+esc(data.snap_error) : "")
      +" · ทับซ้อนควรสั่ง+ICLOW "+esc((data.overlap_bcodes||[]).length)+"</div>"
    +"</div>"
    +"<div class='kpis'>"
    +"<div class='kpi warn'><div class='n'>"+esc(ac.should_order||0)+"</div><div class='l'>AI ควรสั่ง</div></div>"
    +"<div class='kpi'><div class='n'>"+esc(ac.pending_insight||0)+"</div><div class='l'>รอ insight</div></div>"
    +"<div class='kpi warn'><div class='n'>"+esc(ic.to_order||0)+"</div><div class='l'>ICLOW รอสั่ง</div></div>"
    +"<div class='kpi'><div class='n'>"+esc(ic.pending||0)+"</div><div class='l'>ICLOW ค้างรับ</div></div>"
    +"</div>"
    +"<div class='ap-panels'>"
    +"<div class='ap-panel'><h3>AI แนะนำสั่ง</h3>"
    +"<div class='ap-filters'>"
    + filters.map(([k,lab]) =>
        "<button type='button' class='"+(AP_FILTER===k?"on":"")+"' onclick='setApFilter("+JSON.stringify(k)+")'>"+esc(lab)+"</button>"
      ).join("")
    +"</div>"
    + aiTable
    +"</div>"
    +"<div class='ap-panel'><h3>ICLOW ของเจ้าหนี้นี้</h3>"
    +(data.iclow_error ? "<div class='empty'>"+esc(data.iclow_error)+"</div>" : icTable)
    +"</div></div>";
}
function showSummary() {
  markActiveResult(null);
  document.querySelectorAll(".card").forEach(el => el.classList.remove("active"));
  const s = SUMMARY;
  if (!s) return;
  resetDetail();
  const t = s.totals || {};
  const vendors = s.vendors || [];
  const recent = s.recent_pending || [];
  $("detail").innerHTML =
    "<h2>สรุปค้างรับ · "+esc(s.site)+"</h2>"
    +"<p class='meta'>ORDERED=Y · ยังไม่ RECEIVED · ไม่ยกเลิก — ตามรายงาน PARTS9</p>"
    +"<div class='kpis'>"
    +"<div class='kpi warn'><div class='n'>"+qty(t.pending_lines||0)+"</div><div class='l'>บรรทัดค้างรับ</div></div>"
    +"<div class='kpi warn'><div class='n'>"+qty(t.pending_pos||0)+"</div><div class='l'>ใบ PO ค้างรับ</div></div>"
    +(CAN_SEE_COST ? "<div class='kpi'><div class='n'>"+money(t.pending_amount)+"</div><div class='l'>มูลค่าค้างรับ</div></div>" : "")
    +"<div class='kpi ok'><div class='n'>"+qty(t.received_lines||0)+"</div><div class='l'>บรรทัดรับแล้ว</div></div>"
    +"</div>"
    +"<div class='meta'>รอสั่งซื้อ "+qty(t.to_order_lines||0)+" · ยกเลิก "+qty(t.canceled_lines||0)+" · ทั้งตาราง "+qty(t.total_lines||0)+"</div>"
    +"<h3>ผู้ขายค้างรับสูงสุด</h3>"
    +(vendors.length ? "<table><thead><tr><th>ผู้ขาย</th><th>ชื่อ</th><th>บรรทัด</th>"+(CAN_SEE_COST ? "<th>มูลค่า</th>" : "")+"</tr></thead><tbody>"
      +vendors.map(v => "<tr><td><button class='linkish' data-jump='iclow' data-q='"+esc(v.VENDOR)+"'>"+esc(v.VENDOR)+"</button></td>"
        +"<td>"+esc(v.ACCTNAME)+"</td><td>"+qty(v.lines)+"</td>"+(CAN_SEE_COST ? "<td>"+money(v.amount)+"</td>" : "")+"</tr>").join("")
      +"</tbody></table>" : "<p class='meta'>—</p>")
    +"<h3>ค้างรับล่าสุด</h3>"
    +lineTable(recent, CAN_SEE_COST ? ["DOCNO","DOCDATE","VENDOR","BCODE","DESCR","QTY","UI","AMOUNT"] : ["DOCNO","DOCDATE","VENDOR","BCODE","DESCR","QTY","UI"]);
}
function showDoc(i) {
  const doc = DOCS[i];
  if (!doc) return;
  resetDetail();
  markActiveResult(null);
  document.querySelectorAll(".card").forEach(el => el.classList.remove("active"));
  const el = document.getElementById("d"+i); if (el) el.classList.add("active");
  const h = doc.header || {};
  const rows = doc.lines || [];
  const ic = doc.iclow;
  let extra = "";
  if (doc.po) extra += "<p class='meta'>ผูก PO <button class='linkish' data-jump='po' data-q='"+esc(doc.po)+"'>"+esc(doc.po)+"</button></p>";
  const bills = doc.bills || [];
  if (bills.length) {
    extra += "<h3>บิลซื้อที่เกี่ยวข้อง</h3>";
    bills.forEach(function(b) {
      const bh = b.header || {};
      extra += "<p class='meta'><button class='linkish' data-jump='pi' data-q='"+esc(b.docno || bh.BILLNO || "")+"'>"+esc(b.docno || bh.BILLNO || "")+"</button>"
        +" · "+esc(bh.BILLDATE||"")+" · "+money(bh.AFTERTAX)+" · "+esc(bh.ACCTNAME||"")+"</p>"
        +lineTable(b.lines || [], CAN_SEE_COST ? ["LINE","BCODE","DETAIL","QTY","UI","PRICE","AMOUNT"] : ["LINE","BCODE","DETAIL","QTY","UI"]);
    });
  }
  const vouchers = doc.vouchers || [];
  if (vouchers.length) {
    extra += "<h3>โน้ต / ใบสำคัญจ่าย</h3><table><thead><tr><th>เลขที่</th><th>วันที่</th><th>โน้ต</th><th>ยอดบิล</th><th>สถานะ</th></tr></thead><tbody>";
    extra += vouchers.map(function(v) {
      const vh = v.header || {};
      const no = v.docno || vh.VOUCNO || vh.NOTENO || "";
      const dt = vh.VOUCDATE || vh.NOTEDATE || "";
      const st = vh.VOUCNO ? "voucher" : "note";
      return "<tr><td><button class='linkish' data-jump='pv' data-q='"+esc(no)+"'>"+esc(no)+"</button></td>"
        +"<td>"+esc(dt)+"</td><td>"+esc(vh.NOTENO||"")+"</td><td>"+money(vh.BILLAMT)+"</td><td>"+esc(st)+"</td></tr>";
    }).join("")+"</tbody></table>";
  }
  if (ic && ic.counts) {
    extra += "<p>"+stBadge("pending")+" "+(ic.counts.pending||0)+" "
      +stBadge("received")+" "+(ic.counts.received||0)+" "
      +stBadge("canceled")+" "+(ic.counts.canceled||0)+"</p>";
  }
  const lineCols = rows[0] && rows[0].status
    ? (CAN_SEE_COST ? ["status","BCODE","DESCR","QTY","UI","AMOUNT","RCVDNO","RCVDDATE"] : ["status","BCODE","DESCR","QTY","UI","RCVDNO","RCVDDATE"])
    : (CAN_SEE_COST || doc.kind === "si" || doc.kind === "pv" || doc.kind === "rv" ? null : ["LINE","BCODE","DETAIL","QTY","UI"]);
  $("detail").innerHTML = "<h2><span class='badge "+esc(doc.kind)+"'>"+esc(doc.kind_label||doc.kind)+"</span> "+esc(doc.docno)+"</h2>"
    +kvTable(h)+extra
    +"<h3>บรรทัด</h3>"+lineTable(rows, lineCols)
    +(ic && ic.lines && doc.kind === "po" ? "<h3>ICLOW ของใบนี้</h3>"+lineTable(ic.lines, CAN_SEE_COST ? ["status","BCODE","DESCR","QTY","UI","AMOUNT","RCVDNO"] : ["status","BCODE","DESCR","QTY","UI","RCVDNO"]) : "");
}
function jumpKind(kind, qv) {
  KIND = kind;
  drawModes();
  toggleSearchChrome();
  if (!isCodeSizeMode()) $("q").placeholder = PLACE[kind] || PLACE.all;
  $("q").value = qv;
  go();
}
function jumpPo(docno) { jumpKind("po", docno); }
function renderFifo(fifo) {
  if (!fifo) return "";
  if (!fifo.found) return "<p class='meta'>ยังไม่มีต้นทุน FIFO</p>";
  const p = fifo.product || {};
  const yearly = fifo.yearly || [];
  function nOrNull(v) {
    if (v == null || v === "") return null;
    const n = Number(v);
    return isFinite(n) ? n : null;
  }
  function moneyOrDash(v) {
    const n = nOrNull(v);
    return n == null ? "—" : money(n);
  }
  function qtyOrDash(v) {
    const n = nOrNull(v);
    return n == null ? "—" : qty(n);
  }
  function sharePct(v) {
    const n = nOrNull(v);
    return n == null ? "—" : (n * 100).toLocaleString("th-TH", {maximumFractionDigits: 1}) + "%";
  }
  function vsPct(v) {
    const n = nOrNull(v);
    if (n == null) return "—";
    const sign = n > 0 ? "+" : "";
    return sign + n.toLocaleString("th-TH", {maximumFractionDigits: 1}) + "%";
  }
  const windowLabel = p.history_window === "5y" ? "หน้าต่าง 5 ปี" : (p.history_window === "full" ? "ทั้งประวัติ" : "");
  const complete = p.cost_complete ? "ต้นทุนครบ" : "ต้นทุนไม่ครบ";
  const covered = qtyOrDash(p.on_hand_covered_qty) + " / " + qtyOrDash(p.on_hand_qty);
  let meta = complete;
  if (windowLabel) meta += " · " + windowLabel;
  if (p.qtyoh2_stale) meta += " · QTYOH2 ไม่ตรงบัญชี";
  if (fifo.rebuilt_at) meta += " · สร้างเมื่อ " + fifo.rebuilt_at;
  const yearRows = yearly.map(row => "<tr><td data-l='ปี'>"+esc(row.year)+"</td>"
    +"<td class='num' data-l='ต้นทุน FIFO'>"+moneyOrDash(row.unit_cost)+"</td>"
    +"<td class='num' data-l='จำนวนขาย HQ'>"+qtyOrDash(row.units)+"</td>"
    +"<td class='num' data-l='ต้นทุนรวม'>"+moneyOrDash(row.ext_cost)+"</td>"
    +"<td class='num' data-l='ไม่มีต้นทุน'>"+sharePct(row.uncosted_share)+"</td>"
    +"<td class='num' data-l='เทียบล่าสุด'>"+vsPct(row.vs_costlast_pct)+"</td>"
    +"<td class='num' data-l='เทียบซื้อ 12 ด.'>"+vsPct(row.vs_costavg_pct)+"</td></tr>").join("");
  const bench = fifo.benchmarks || {};
  const vsHand = bench.vs_on_hand || {};
  const benchRows = [
    ["ต้นทุนล่าสุด", "COSTLAST บนสินค้า", bench.costlast, vsHand.costlast_pct],
    ["ซื้อเฉลี่ย 12 เดือน", "บิลซื้อผู้ขาย 365 วัน", bench.insight_avg_buy, vsHand.insight_avg_buy_pct]
  ].map(function(item) {
    return "<tr><td>"+esc(item[0])+"<div class='meta'>"+esc(item[1])+"</div></td>"
      +"<td class='num'>"+moneyOrDash(item[2])+"</td>"
      +"<td class='num'>"+vsPct(item[3])+"</td></tr>";
  }).join("");
  const shared = fifo.shared_cost
    ? "<p class='meta fifo-note'>SYP ใช้ต้นทุนเฉลี่ยรายปีของ HQ เพราะของซื้อเข้าที่ HQ</p>"
    : "";
  const info = "<details class='fifo-info'><summary aria-label='คำอธิบายต้นทุน'>ⓘ</summary>"
    +"<div class='fifo-bubble'>"
    +"<p><strong>FIFO</strong>ใบโอน TF, 3TF, TFV, 3TFV, CNTF, 3CNTF ไม่เป็นทั้งชั้นรับและรายการขาย "
    +"ต้นทุนต่อหน่วย = ยอดเงินสุทธิ ÷ (จำนวน × ตัวคูณหน่วย) ถ้าบิลรวม VAT 7% จะเอา 100/107 ก่อน "
    +"ของคงเหลือใช้ใบรับล่าสุด ของที่ขายใช้ใบรับที่เก่ากว่า โดยขายใบเก่าก่อน</p>"
    +"<p><strong>ซื้อเฉลี่ย 12 เดือน</strong>Σ(ราคา × จำนวน) ÷ Σจำนวน "
    +"จากบรรทัดบิลซื้อผู้ขาย ใน 365 วันย้อนจากวัน insight รวมวันนั้น "
    +"ไม่รวมใบโอน ใช้ราคาบนบรรทัดตามที่บันทึก ไม่ถอด VAT และไม่คูณตัวคูณหน่วย</p>"
    +"<p><strong>ทำไมไม่เท่ากัน</strong>12 เดือนคือราคาซื้อช่วงหลัง "
    +"FIFO ของรายการขายคือต้นทุนใบรับเก่าที่ขายนั้นใช้ไป ของซื้อล่าสุดถูกกันไว้เป็นสต็อกคงเหลือ "
    +"เทียบ FIFO = (FIFO − ต้นทุนเดิม) ÷ ต้นทุนเดิม</p>"
    +"</div></details>";
  return "<section class='pi-card'><div class='fifo-head'><h3>ต้นทุน FIFO</h3>"+info+"</div>"
    +"<div class='pi-kpis'>"
    +"<div class='pi-kpi'><div class='label'>ต้นทุนคงเหลือ</div><div class='value'>"+moneyOrDash(p.on_hand_unit_cost)+"</div></div>"
    +"<div class='pi-kpi'><div class='label'>มูลค่าคงเหลือ</div><div class='value'>"+moneyOrDash(p.on_hand_value)+"</div></div>"
    +"<div class='pi-kpi'><div class='label'>ครอบคลุม</div><div class='value'>"+covered+"</div></div>"
    +"<div class='pi-kpi'><div class='label'>ไม่ได้จัดชั้น</div><div class='value'>"+qtyOrDash(p.unassigned_qty)+"</div></div>"
    +"</div>"
    +"<p class='meta' style='margin:.15rem 0 .55rem'>"+esc(meta)+"</p>"
    +"<table><thead><tr><th>ต้นทุนเดิม</th><th class='num'>ต่อหน่วย</th><th class='num'>เทียบ FIFO คงเหลือ</th></tr></thead><tbody>"
    +benchRows+"</tbody></table>"
    +"<p class='meta'>เทียบ FIFO = (FIFO − ต้นทุนเดิม) / ต้นทุนเดิม</p>"
    +"<table class='wide-table'><thead><tr><th>ปี</th><th class='num'>ต้นทุน FIFO</th><th class='num'>จำนวนขาย HQ</th><th class='num'>ต้นทุนรวม</th><th class='num'>ไม่มีต้นทุน</th><th class='num'>เทียบล่าสุด</th><th class='num'>เทียบซื้อ 12 ด.</th></tr></thead><tbody>"
    +yearRows+"</tbody></table>"
    +shared+"</section>";
}
function bustPhoto(url) {
  if (!url) return "";
  const sep = url.indexOf("?") >= 0 ? "&" : "?";
  return url + sep + "v=" + Date.now();
}
/** Slot 1..5 from a catalog photo URL; 0 when unknown. Photos are shared by BCODE (HQ+SYP). */
function photoSlotOf(url, bcode) {
  const code = String(bcode || "").trim();
  const path = String(url || "").split("?")[0];
  if (!code || !path) return 0;
  const escCode = code.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const m = path.match(new RegExp(escCode + "(?:_([2-5]))?\\.jpg$", "i"));
  if (!m) return 0;
  return m[1] ? Number(m[1]) : 1;
}
/** Same-origin proxy so SYP LAN can display photos when supabase.co is unreachable from the browser. */
function explorerPhotoSrc(bcode, slot, fallbackUrl) {
  const code = String(bcode || "").trim();
  const n = Number(slot) || 0;
  if (code && n >= 1 && n <= 5) {
    return "/parts9/api/products/"+encodeURIComponent(code)+"/photos/"+n+"?v="+Date.now();
  }
  return bustPhoto(fallbackUrl || "");
}
function photoSlotUrls(p) {
  const code = String((p && p.bcode) || "").trim();
  const slots = ["", "", "", "", ""];
  (p && p.photos || []).forEach((url, i) => {
    if (!url) return;
    let slot = photoSlotOf(url, code);
    if (!slot) slot = i + 1;
    if (slot >= 1 && slot <= 5 && !slots[slot - 1]) slots[slot - 1] = url;
  });
  return slots;
}
function setEditMsg(id, text, ok) {
  const el = $(id);
  if (!el) return;
  el.className = "edit-msg" + (text ? (ok ? " ok" : " err") : "");
  el.textContent = text || "";
}
async function apiJson(url, opts) {
  const r = await fetch(url, opts);
  let d = {};
  try { d = await r.json(); } catch (e) {}
  if (!r.ok) {
    const err = new Error(d.detail || d.message || ("HTTP " + r.status));
    err.status = r.status;
    err.body = d;
    throw err;
  }
  return d;
}
function renderPhotosView(p) {
  const slotUrls = photoSlotUrls(p);
  if (!slotUrls.some(Boolean)) return "";
  const bcode = p.bcode || "";
  return "<div class='photos-view'>"+slotUrls.map((url, i) => {
    if (!url) return "";
    const src = explorerPhotoSrc(bcode, i + 1, url);
    return "<button type='button' class='photo-thumb-btn' data-photo='"+esc(src)+"' aria-label='ขยายรูปสินค้า'>"
      +"<img src='"+esc(src)+"' alt='' onerror='imgErr(this)'/>"
      +"</button>";
  }).join("")+"</div>";
}
function renderPhotoManage(p) {
  const slotUrls = photoSlotUrls(p);
  const bcode = p.bcode || "";
  const slots = [];
  for (let i = 1; i <= 5; i++) {
    const url = slotUrls[i - 1] || "";
    const src = url ? explorerPhotoSrc(bcode, i, url) : "";
    slots.push(
      "<div class='photo-slot' data-slot='"+i+"'>"
      +(url
        ? "<img src='"+esc(src)+"' data-photo='"+esc(src)+"' alt='' onerror='imgErr(this)' title='คลิกเพื่อขยาย'/>"
        : "<div class='meta' style='height:5.5rem;display:flex;align-items:center;justify-content:center'>ว่าง</div>")
      +"<div class='slot-lbl'>รูป "+i+"</div>"
      +"<input type='file' accept='image/*' data-upload-slot='"+i+"'/>"
      +(url ? "<button type='button' data-del-slot='"+i+"'>ลบ</button>" : "")
      +"</div>"
    );
  }
  return "<div class='photo-manage'>"+slots.join("")+"</div><div class='edit-msg' id='photoMsg'></div>";
}
function renderOrderPanel(p) {
  const waiting = p.waiting || null;
  const L = p.qtymin != null ? Number(p.qtymin) : "";
  const blocked = Number.isFinite(L) && L < 0;
  const G = p.qtyget != null ? p.qtyget : "";
  let waitHtml = "";
  if (waiting && waiting.iclow_id) {
    waitHtml = "<div class='order-row'>"
      +"<div class='field'><span class='field-lbl'>รอสั่ง #"+esc(waiting.iclow_id)+"</span>"
      +"<input id='waitQty' type='number' min='0.01' step='any' value='"+esc(waiting.qty != null ? waiting.qty : "")+"'/></div>"
      +"<button type='button' class='primary' id='saveWaitQty'>บันทึกจำนวน</button>"
      +"</div>";
  } else {
    waitHtml = "<div class='order-row'>"
      +"<div class='field'><span class='field-lbl'>จำนวนใส่รอสั่ง</span>"
      +"<input id='newWaitQty' type='number' min='0.01' step='any' placeholder='ว่าง = ใช้ล็อต/L'/></div>"
      +"<button type='button' class='primary' id='putWaiting'>ใส่รอสั่งซื้อ</button>"
      +"</div>";
  }
  // Saves follow the search branch, not the history panel's own HQ/SYP toggle above — say which.
  return "<div class='edit-panel' id='orderPanel'>"
    +"<div class='meta'>L / ล็อต / รอสั่ง บันทึกลงสาขา "+esc(rowSite(p).toUpperCase())+"</div>"
    +"<div class='order-row'>"
    +"<div class='field'><span class='field-lbl'>จุดสั่ง L ที่ตั้งไว้ (QTYMIN)</span>"
    +"<input id='editL' type='number' min='0' step='any' value='"+esc(blocked ? -1 : (L > 0 ? L : (L === 0 ? 0 : "")))+"'"
    +(blocked ? " readonly title='ไม่สั่งเพิ่ม (L = -1)'" : "")+"/></div>"
    +"<div class='field'><span class='field-lbl'>ล็อตสั่ง QTYGET</span>"
    +"<input id='editGet' type='number' min='0' step='any' value='"+esc(G)+"'/></div>"
    +"<button type='button' id='saveLQ'>บันทึก L / ล็อต</button>"
    +"</div>"
    +"<label class='chk' style='margin:.15rem 0 .35rem'><input type='checkbox' id='editNoReorder'"
    +(blocked ? " checked" : "")+"/> ไม่สั่งเพิ่ม (L = -1)</label>"
    +waitHtml
    +"<div class='edit-msg' id='orderMsg'></div>"
    +"</div>";
}
function priceSlotHas(p, n) {
  const v = p.prices && p.prices["PRICE"+n];
  return v != null && v !== "";
}
// Edit mode shows the product's current values (never the create-mode defaults).
function pfValuesForEdit(p) {
  const pr = p.prices || {};
  const v = {
    bcode: p.bcode, category: (String(p.bcode || "").match(/^\d{2}/) || [""])[0], ui: p.ui1 || "",
    descr: p.descr, model: p.model, brand: p.brand, pcode: p.pcode, mcode: p.mcode,
    vendor: p.vendor, code1: p.code1, cost: CAN_SEE_COST ? p.costlast : "",
    size1: p.size1, size2: p.size2, size3: p.size3,
    price1: pr.PRICE1, location1: p.location1, qtymin: p.qtymin,
    remarks: p.remarks_text || "", extra_numbers: (p.extra_numbers || []).filter(Boolean),
  };
  for (let n = 2; n <= 5; n++) v["price"+n] = pr["PRICE"+n];
  return v;
}
// Branch a product row was loaded from (HQ / SYP). Every write sends it; the server refuses
// a write without a branch, so an SYP edit can never be saved into HQ.
function rowSite(p) {
  const s = String((p && p.site) || ($("site") && $("site").value) || "").toLowerCase();
  return s === "syp" ? "syp" : "hq";
}
function closeManageDlg() {
  const el = $("manageProductDlg");
  if (el) el.remove();
}
async function openManageDlg(p, idx) {
  const gen = detailGen;
  const site = rowSite(p);
  // Central product data (name / numbers / prices / note / extra numbers) always comes from HQ;
  // only the location (and L / QTYGET / รอสั่ง) belong to the selected branch.
  // Search rows lack the full note / extra numbers — load detail first so saving can't blank them.
  let central = p;
  if (site !== "hq" || p.remarks_text === undefined) {
    try {
      const d = await apiJson("/parts9/api/product/"+encodeURIComponent(p.bcode)+"?site=hq");
      if (gen !== detailGen) return;
      if (!d.product) throw new Error("ไม่พบสินค้า "+p.bcode+" ใน HQ");
      central = d.product;
      // Photos / extra numbers / remarks are shared by BCODE — keep the open row in sync
      // even when editing SYP location/L so the detail pane shows the same catalog photos.
      const shared = {
        photos: d.product.photos,
        extra_numbers: d.product.extra_numbers,
        remarks_text: d.product.remarks_text
      };
      if (site === "hq") {
        p = Object.assign({}, p, d.product);
        if (idx != null && ITEMS[idx]) ITEMS[idx] = Object.assign({}, ITEMS[idx], d.product);
      } else {
        p = Object.assign({}, p, shared);
        if (idx != null && ITEMS[idx]) ITEMS[idx] = Object.assign({}, ITEMS[idx], shared);
      }
    } catch (e) {
      if (gen !== detailGen) return;
      alert("โหลดข้อมูลสินค้าไม่สำเร็จ: " + (e.message || ""));
      return;
    }
  }
  // Location + L belong to the selected branch; keep search-row values when already loaded.
  let siteLoc = p.location1;
  let siteL = p.qtymin;
  if (site !== "hq" && (siteLoc === undefined || siteL === undefined)) {
    try {
      const d = await apiJson("/parts9/api/product/"+encodeURIComponent(p.bcode)+"?site="+encodeURIComponent(site));
      if (gen !== detailGen) return;
      if (d.product) {
        if (siteLoc === undefined) siteLoc = d.product.location1;
        if (siteL === undefined) siteL = d.product.qtymin;
      }
    } catch (e) {
      if (gen !== detailGen) return;
      alert("โหลดที่เก็บ/L "+site.toUpperCase()+" ไม่สำเร็จ: " + (e.message || ""));
      return;
    }
  }
  p = Object.assign({}, central, {
    location1: siteLoc != null ? siteLoc : "",
    qtymin: siteL != null ? siteL : central.qtymin,
    site: site
  });
  closeManageDlg();
  const dlg = document.createElement("div");
  dlg.id = "manageProductDlg";
  dlg.className = "dlg-backdrop";
  dlg.innerHTML = "<div class='dlg' role='dialog' aria-label='จัดการสินค้า' style='width:min(40rem,100%)'>"
    +"<h2 id='manageTitle'>จัดการสินค้า · "+esc(site.toUpperCase())+"</h2>"
    +"<div class='pf-hint' style='margin:-.2rem 0 .4rem'>รหัส "+esc(p.bcode)+" · ที่เก็บและค่า L บันทึกลงสาขา "+esc(site.toUpperCase())+" · ข้อมูลอื่นดึง/บันทึกที่ HQ (เฉพาะช่องที่แก้)</div>"
    +productFormHtml("mp", {mode: "edit", photosHtml: renderPhotoManage(p)})
    +"<div class='edit-actions'><button type='button' class='primary' id='saveEdit'>บันทึกข้อมูล</button>"
    +"<button type='button' id='cancelEdit'>ปิด</button>"
    +(CAN_DELETE_PRODUCT
      ? "<button type='button' class='danger' id='deleteProductBtn' title='ลบรหัสที่สร้างผิด (ตรวจสต็อก/ประวัติ HQ+SYP)'>ลบรหัสสินค้า</button>"
      : "")
    +"</div>"
    +"<div class='edit-msg' id='editMsg'></div>"
    +"</div>";
  document.body.appendChild(dlg);
  dlg.addEventListener("click", (ev) => { if (ev.target === dlg) closeManageDlg(); });
  wireProductForm("mp", "editMsg");
  pfFill("mp", pfValuesForEdit(p));
  wireManageDlg(p, idx);
}
function applyOrderNoReorder() {
  const box = $("editNoReorder"), inp = $("editL");
  if (!box || !inp) return;
  if (box.checked) {
    if (inp.dataset.prevL == null) inp.dataset.prevL = inp.value;
    inp.value = "-1";
    inp.readOnly = true;
    inp.title = "ไม่สั่งเพิ่ม (L = -1)";
  } else {
    const prev = inp.dataset.prevL;
    inp.value = (prev != null && prev !== "" && Number(prev) >= 0) ? prev : "";
    delete inp.dataset.prevL;
    inp.readOnly = false;
    inp.title = "";
  }
}
function wireOrderPanel(p, idx) {
  const bcode = p.bcode;
  const site = rowSite(p);
  const gen = detailGen;
  // The save may finish after another product was opened: never report it on that product's panel.
  const say = (text, ok) => {
    if (gen === detailGen) setEditMsg("orderMsg", text, ok);
    else if (!ok) alert("รหัส "+bcode+": "+text);
  };
  const noReorder = $("editNoReorder");
  if (noReorder) noReorder.addEventListener("change", applyOrderNoReorder);
  const saveLQ = $("saveLQ");
  if (saveLQ) saveLQ.onclick = async () => {
    say("กำลังบันทึก…", true);
    try {
      const blocked = !!(($("editNoReorder")||{}).checked);
      const L = blocked ? -1 : ($("editL")||{}).value;
      const G = ($("editGet")||{}).value;
      if (blocked || (L !== "" && L != null)) {
        await apiJson("/parts9/api/products/"+encodeURIComponent(bcode)+"/qtymin", {
          method: "POST", headers: {"Content-Type":"application/json"},
          body: JSON.stringify({site: site, qtymin: Number(L)})
        });
      }
      if (G !== "" && G != null) {
        await apiJson("/parts9/api/products/"+encodeURIComponent(bcode)+"/qtyget", {
          method: "POST", headers: {"Content-Type":"application/json"},
          body: JSON.stringify({site: site, qtyget: Number(G)})
        });
      }
      say("บันทึก L / ล็อตแล้ว", true);
      refreshProductDetail(bcode, idx, {keepHist: true});
    } catch (e) {
      say(e.message || "บันทึกไม่สำเร็จ", false);
    }
  };
  const putWaiting = $("putWaiting");
  if (putWaiting) putWaiting.onclick = async () => {
    if (putWaiting.disabled) return;
    putWaiting.disabled = true;
    say("กำลังใส่รอสั่ง…", true);
    const raw = ($("newWaitQty")||{}).value;
    const body = {site: site};
    if (raw !== "" && raw != null) body.qty = Number(raw);
    try {
      const d = await apiJson("/parts9/api/products/"+encodeURIComponent(bcode)+"/waiting", {
        method: "POST", headers: {"Content-Type":"application/json"},
        body: JSON.stringify(body)
      });
      say("ใส่รอสั่งแล้ว #"+d.iclow_id, true);
      refreshProductDetail(bcode, idx, {keepHist: true});
    } catch (e) {
      putWaiting.disabled = false;
      say(e.message || "ใส่รอสั่งไม่สำเร็จ", false);
      if (e.body && e.body.iclow_id) refreshProductDetail(bcode, idx, {keepHist: true});
    }
  };
  const saveWaitQty = $("saveWaitQty");
  if (saveWaitQty) saveWaitQty.onclick = async () => {
    const waiting = p.waiting || {};
    if (!waiting.iclow_id) return;
    say("กำลังบันทึกจำนวน…", true);
    try {
      await apiJson("/parts9/api/waiting/"+encodeURIComponent(waiting.iclow_id), {
        method: "PATCH", headers: {"Content-Type":"application/json"},
        body: JSON.stringify({site: site, qty: Number(($("waitQty")||{}).value)})
      });
      say("บันทึกจำนวนแล้ว", true);
      refreshProductDetail(bcode, idx, {keepHist: true});
    } catch (e) {
      say(e.message || "บันทึกไม่สำเร็จ", false);
    }
  };
}
function wireManageDlg(p, idx) {
  const bcode = p.bcode;
  const site = rowSite(p);
  const gen = detailGen;
  const dlg = $("manageProductDlg");
  // A request may finish after this dialog was closed: never report it in another product's dialog.
  const say = (id, text, ok) => {
    if (dlg.isConnected) setEditMsg(id, text, ok);
    else if (!ok) alert("รหัส "+bcode+": "+text);
  };
  const cancel = $("cancelEdit");
  if (cancel) cancel.onclick = closeManageDlg;
  const copyNew = $("mpCopyToNew");
  if (copyNew) copyNew.onclick = () => openNewProductDlg({copyFrom: bcode});
  const delBtn = $("deleteProductBtn");
  if (delBtn) delBtn.onclick = async () => {
    say("editMsg", "กำลังตรวจสต็อกและประวัติ HQ/SYP…", true);
    try {
      const check = await apiJson("/parts9/api/products/"+encodeURIComponent(bcode)+"/delete-check");
      if (!dlg.isConnected) return;
      if (!check.can_delete) {
        say("editMsg", (check.blockers || []).join("; ") || "ลบไม่ได้", false);
        return;
      }
      if (!confirm("ลบรหัส "+bcode+" จาก ICMAS (HQ และ SYP)?\\nใช้ได้เฉพาะเมื่อไม่มีสต็อกและไม่มีประวัติธุรกรรม")) return;
      const typed = prompt("พิมพ์รหัสสินค้า "+bcode+" เพื่อยืนยันการลบ");
      if (typed == null) return;
      if (String(typed).trim().toUpperCase() !== String(bcode).trim().toUpperCase()) {
        say("editMsg", "รหัสไม่ตรง — ยกเลิกการลบ", false);
        return;
      }
      say("editMsg", "กำลังลบ…", true);
      await apiJson("/parts9/api/products/"+encodeURIComponent(bcode), {method: "DELETE"});
      dlg.remove();
      if (gen !== detailGen) { alert("ลบรหัส "+bcode+" แล้ว"); return; }
      resetDetail();
      if (idx != null && ITEMS[idx] && String(ITEMS[idx].bcode) === String(bcode)) ITEMS.splice(idx, 1);
      else {
        const at = ITEMS.findIndex(it => String(it.bcode) === String(bcode));
        if (at >= 0) ITEMS.splice(at, 1);
      }
      const detail = $("detail");
      if (detail) detail.innerHTML = "<div class='empty'>ลบรหัส "+esc(bcode)+" แล้ว</div>";
      const list = $("list");
      if (list) {
        list.innerHTML = (ITEMS.length ? listToolbarHtml(ITEMS.length) : "")
          + productResultsHtml(ITEMS)
          || "<div class='empty'>ลบรหัส "+esc(bcode)+" แล้ว</div>";
      }
      alert("ลบรหัส "+bcode+" แล้ว");
    } catch (e) {
      say("editMsg", e.message || "ลบไม่สำเร็จ", false);
    }
  };
  const saveEdit = $("saveEdit");
  if (saveEdit) saveEdit.onclick = async () => {
    say("editMsg", "กำลังบันทึก…", true);
    // Only fields the user actually changed are sent (values were loaded from HQ, location from
    // this branch), so a save can never overwrite central data with a stale or branch-specific copy.
    // L is branch-local like location: saved via /qtymin for the selected HQ/SYP site.
    const body = {site: site};
    const orig = pfValuesForEdit(p);
    const same = (a, b) => String(a == null ? "" : a).trim() === String(b == null ? "" : b).trim();
    [["descr","Descr"],["pcode","Pcode"],["mcode","Mcode"],["brand","Brand"],["model","Model"],
     ["location1","Loc"],["code1","Code1"]].forEach(([k, f]) => {
      const v = pfVal("mp", f);
      if (!same(v, orig[k])) body[k] = v;
    });
    Object.assign(body, pfChangedSizes("mp"));
    // PRICE1–5: filled + changed → set, cleared → null (only if it had a value).
    for (let n = 1; n <= 5; n++) {
      const raw = pfVal("mp", "Price"+n);
      const had = orig["price"+n];
      const hadVal = had != null && had !== "";
      if (raw !== "") { if (!hadVal || Number(raw) !== Number(had)) body["price"+n] = Number(raw); }
      else if (hadVal && n > 1) body["price"+n] = null;
    }
    const remarks = (($("mpRemarks")||{}).value || "").trim();
    if (remarks !== String(p.remarks_text || "").trim()) body.remarks = remarks;
    const extras = pfExtras("mp");
    const norms = [normPartNo(pfVal("mp", "Pcode")), normPartNo(pfVal("mp", "Mcode"))].filter(Boolean);
    const seen = new Set(norms);
    for (const x of extras) {
      const k = normPartNo(x);
      if (seen.has(k)) {
        $("mpMore").open = true;
        say("editMsg", "เบอร์ซ้ำในรหัสสินค้าเดียวกัน: "+x, false);
        return;
      }
      seen.add(k);
    }
    if (JSON.stringify(extras) !== JSON.stringify((p.extra_numbers || []).filter(Boolean))) body.extra_numbers = extras;
    if (CAN_SEE_COST && pfVal("mp", "Cost") !== "" && Number(pfVal("mp", "Cost")) !== Number(p.costlast || 0)) body.cost = Number(pfVal("mp", "Cost"));
    const newL = pfReadL("mp");
    const oldL = orig.qtymin != null && orig.qtymin !== "" ? Number(orig.qtymin) : 0;
    const lChanged = Number(newL) !== Number(oldL);
    if (Object.keys(body).length === 1 && !lChanged) {
      say("editMsg", "ยังไม่ได้แก้ข้อมูลช่องใด", false);
      return;
    }
    try {
      if (Object.keys(body).length > 1) {
        await apiJson("/parts9/api/products/"+encodeURIComponent(bcode), {
          method: "PUT", headers: {"Content-Type":"application/json"},
          body: JSON.stringify(body)
        });
      }
      if (lChanged) {
        await apiJson("/parts9/api/products/"+encodeURIComponent(bcode)+"/qtymin", {
          method: "POST", headers: {"Content-Type":"application/json"},
          body: JSON.stringify({site: site, qtymin: Number(newL)})
        });
      }
      say("editMsg", "บันทึกแล้ว", true);
      dlg.remove();
      refreshProductDetail(bcode, idx, {keepHist: true});
    } catch (e) {
      say("editMsg", e.message || "บันทึกไม่สำเร็จ", false);
      // Part of the save went through: tell the user explicitly and refresh what did change.
      if (e.body && e.body.partial) {
        if (dlg.isConnected) alert(e.message);  // closed dialog: say() already alerted
        refreshProductDetail(bcode, idx, {keepHist: true});
      }
    }
  };
  document.querySelectorAll("#manageProductDlg [data-upload-slot]").forEach(inp => {
    inp.onchange = async () => {
      const file = inp.files && inp.files[0];
      if (!file) return;
      say("photoMsg", "กำลังอัปโหลด…", true);
      const fd = new FormData();
      fd.append("file", file);
      try {
        const r = await fetch("/parts9/api/products/"+encodeURIComponent(bcode)+"/images", {method:"POST", body: fd});
        const d = await r.json();
        if (!r.ok) throw new Error(d.detail || d.message || "อัปโหลดไม่สำเร็จ");
        say("photoMsg", "อัปโหลดแล้ว", true);
        dlg.remove();
        refreshProductDetail(bcode, idx, {keepHist: true, reopenManage: true});
      } catch (e) {
        say("photoMsg", e.message || "อัปโหลดไม่สำเร็จ", false);
      }
    };
  });
  document.querySelectorAll("#manageProductDlg [data-del-slot]").forEach(btn => {
    btn.onclick = async () => {
      const slot = Number(btn.getAttribute("data-del-slot"));
      if (!confirm("ลบรูปช่อง "+slot+" ?")) return;
      say("photoMsg", "กำลังลบ…", true);
      try {
        await apiJson("/parts9/api/products/"+encodeURIComponent(bcode)+"/images", {
          method: "DELETE", headers: {"Content-Type":"application/json"},
          body: JSON.stringify({slot: slot})
        });
        say("photoMsg", "ลบแล้ว", true);
        dlg.remove();
        refreshProductDetail(bcode, idx, {keepHist: true, reopenManage: true});
      } catch (e) {
        say("photoMsg", e.message || "ลบไม่สำเร็จ", false);
      }
    };
  });
}
function refreshProductDetail(bcode, idx, opts) {
  opts = opts || {};
  // Saved product is no longer the open one — leave the current list and detail alone.
  if (idx == null || detailCtx.idx !== idx || String((detailCtx.product || {}).bcode) !== String(bcode)) return;
  const gen = detailGen;
  fetch("/parts9/api/product/"+encodeURIComponent(bcode)+"?site="+encodeURIComponent($("site").value))
    .then(r => r.json()).then(d => {
      if (gen !== detailGen) return;
      if (d.product && ITEMS[idx]) {
        ITEMS[idx] = Object.assign({}, ITEMS[idx], d.product);
        showP(idx, {
          skipFetch: true,
          movement: d.movement,
          insight: d.insight,
          fifo: d.fifo,
          keepHist: !!opts.keepHist,
          reopenManage: !!opts.reopenManage
        });
      }
    }).catch(() => {});
}
function showP(i, opts) {
  opts = opts || {};
  const p = ITEMS[i];
  if (!p) return;
  if (!opts.skipFetch) resetDetail();
  const gen = detailGen;
  markActiveResult(i);
  // Row still from the other branch (switched with the search box cleared): its L / รอสั่ง and its
  // save target are that branch's, so show nothing that can be saved until this branch has loaded.
  if (!opts.skipFetch && p.site && rowSite(p) !== $("site").value) {
    detailCtx.idx = i;  // switching again reloads this row
    $("detail").innerHTML = "<div class='empty'>กำลังโหลด…</div>";
    fetch("/parts9/api/product/"+encodeURIComponent(p.bcode)+"?site="+encodeURIComponent($("site").value))
      .then(r => r.json()).then(d => {
        if (gen !== detailGen) return;
        if (!d.product) throw new Error(d.detail || d.error || "ไม่พบสินค้า");
        ITEMS[i] = Object.assign({}, p, d.product);
        showP(i, {skipFetch: true, movement: d.movement, insight: d.insight, fifo: d.fifo});
      }).catch(e => {
        if (gen !== detailGen) return;
        $("detail").innerHTML = "<div class='empty'>โหลดรหัส "+esc(p.bcode)+" ไม่สำเร็จ "+esc(e && e.message ? e.message : e)+"</div>";
      });
    return;
  }
  if (detailCollapsed && !isMobileLayout()) setDetailCollapsed(false);
  const sizes = p.size_display || "";
  const locHq = (p.location_hq || "").trim();
  const locSyp = (p.location_syp || "").trim();
  const qtyHq = p.qtyoh2_hq != null ? p.qtyoh2_hq : (String(p.site||"").toUpperCase()==="HQ" ? p.qtyoh2 : null);
  const qtySyp = p.qtyoh2_syp != null ? p.qtyoh2_syp : (String(p.site||"").toUpperCase()==="SYP" ? p.qtyoh2 : null);
  const qtyTotal = (qtyHq != null || qtySyp != null)
    ? (Number(qtyHq || 0) + Number(qtySyp || 0))
    : (p.qtyoh2 != null ? p.qtyoh2 : null);
  const unitLbl = esc(p.ui1 || "");
  function stockCard(label, val, loc, flag) {
    const n = (val == null || val === "") ? "—" : qty(val);
    const u = (val != null && val !== "" && unitLbl) ? "<span class='u'>"+unitLbl+"</span>" : "";
    const locText = String(loc || "").trim();
    return "<div class='stock-kpi"+(flag ? " flag" : "")+"'><div class='l'>"+esc(label)+"</div>"
      +"<div class='n'>"+n+u+"</div>"
      +(locText ? "<div class='loc'>ที่เก็บ "+esc(locText)+"</div>" : "")
      +"</div>";
  }
  let stockHtml = "<div class='detail-sec-lbl'>สต็อกคงเหลือ</div>";
  if (qtyHq != null || qtySyp != null || locHq || locSyp) {
    stockHtml += "<div class='stock-kpis'>"
      +stockCard("HQ", qtyHq, locHq, !!p.do_not_restock)
      +stockCard("SYP", qtySyp, locSyp, false)
      +stockCard("รวมบริษัท", qtyTotal, "", false)
      +"</div>";
  } else {
    stockHtml += "<div class='stock-kpis'>"
      +stockCard("QTYOH2", p.qtyoh2, p.location || "", !!p.do_not_restock)
      +"</div>";
  }
  if (p.do_not_restock) stockHtml += "<p class='meta' style='margin:.25rem 0 0'>ไม่สั่งเพิ่ม (L-1)</p>";
  const waitBadge = (p.waiting && p.waiting.iclow_id)
    ? " <span class='badge to_order'>รอสั่ง #"+esc(p.waiting.iclow_id)+"</span>"
    : "";
  const mtp2 = (p.mtp2 != null && Number(p.mtp2) > 0) ? p.mtp2 : null;
  const ui2 = String(p.ui2 || "").trim();
  const packLine = (ui2 && mtp2 != null)
    ? kvLine("จำนวนบรรจุ", qty(mtp2) + (p.ui1 ? " "+p.ui1 : "") + " / "+ui2)
    : "";
  const inlineFacts = [];
  if (p.model) inlineFacts.push("<span><span class='lbl'>รุ่น</span>"+esc(p.model)+"</span>");
  if (p.brand) inlineFacts.push("<span><span class='lbl'>ยี่ห้อ</span>"+esc(p.brand)+"</span>");
  // OEM badge stays in detail-head only; skip duplicate "สถานะ" line.
  const moreFacts = kvLine("ชื่อบริษัท", companyName(p))
    + kvLine("เบอร์แท้", p.pcode)
    + kvLine("เบอร์โรงงาน", p.mcode)
    + kvLine("เบอร์เพิ่มเติม", (p.extra_numbers || []).join(", "))
    + kvLine("ชื่อย่อ", p.acode)
    + kvLine("ขนาด", sizes)
    + kvLine("หน่วย", p.ui1)
    + (ui2 ? kvLine("หน่วยใหญ่", ui2) : "")
    + packLine;
  detailCtx = {
    idx: i,
    product: p,
    movement: opts.skipFetch ? (opts.movement || null) : null,
    fifo: opts.skipFetch ? (opts.fifo || null) : null
  };
  // Reorder/lot live under Tab การสั่งซื้อ — omit from main detail.
  // Right pane = 3 cards: main product / substitutes / insight+history.
  const photosHtml = renderPhotosView(p);
  $("detail").innerHTML = "<div class='detail-stack'>"
    +"<div class='detail-card detail-card-main'>"
    +"<div class='detail-main-row"+(photosHtml ? " has-photos" : "")+"'>"
    +"<div class='detail-main-body'>"
    +"<div class='detail-head'><h2>"+esc(p.bcode)+"</h2>"+waitBadge+oemBadge(p)
    +(p.do_not_restock?" <span class='badge'>ไม่สั่งเพิ่ม</span>":"")
    +"</div>"
    +"<div class='detail-title'>"+esc(p.descr||"—")+"</div>"
    +(inlineFacts.length ? "<div class='detail-facts-inline'>"+inlineFacts.join("")+"</div>" : "")
    +"<div class='prices'>"+(fmtPrices(p.prices) || "<span class='meta'>—</span>")+"</div>"
    +"</div>"
    +photosHtml
    +"</div>"
    +"<div class='detail-main-full'>"
    +stockHtml
    +(moreFacts ? "<div class='detail-more'><div class='detail-sec-lbl'>รายละเอียดสินค้าอื่น ๆ</div>"+moreFacts+"</div>" : "")
    +"<div class='edit-bar'><button type='button' class='primary' id='manageProductBtn'>จัดการสินค้า</button></div>"
    +"</div>"
    +"</div>"
    +"<div class='detail-card detail-card-sub'>"
    +"<div class='detail-card-title'>สินค้าทดแทน</div>"
    +"<div id='subPanel'></div>"
    +"</div>"
    +"<div class='detail-card hist-panel'>"
    +"<div class='detail-card-title'>Insight และประวัติ</div>"
    +"<div class='hist-chrome'>"
    +"<div class='toggle hist-site' id='histSite'>"
    +"<button type='button' id='histHq'>HQ</button>"
    +"<button type='button' id='histSyp'>SYP</button>"
    +"</div></div>"
    +"<div class='hist-tabs' id='histTabs'>"
    +"<button type='button' data-hist-tab='insight'>Insight</button>"
    +"<button type='button' data-hist-tab='purchase'>ประวัติซื้อ</button>"
    +"<button type='button' data-hist-tab='sales'>ประวัติขาย</button>"
    +"<button type='button' data-hist-tab='order'>การสั่งซื้อ</button>"
    +(CAN_SEE_COST ? "<button type='button' data-hist-tab='cost'>ต้นทุน</button>" : "")
    +"</div>"
    +"<div id='histBody'></div>"
    +"</div>"
    +"</div>";
  const manageBtn = $("manageProductBtn");
  if (manageBtn) manageBtn.onclick = () => openManageDlg(p, i);
  if (isMobileLayout() && !opts.skipFetch) {
    const detailEl = $("detail");
    if (detailEl) detailEl.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  const live = {
    qtyHq: qtyHq, qtySyp: qtySyp, ui1: p.ui1, doNotRestock: !!p.do_not_restock,
    descr: p.descr || "", bcode: p.bcode, qtymin: p.qtymin, qtyget: p.qtyget
  };
  if (opts.keepHist) {
    histLive = live;
    histBcode = p.bcode;
    syncHistChrome();
    renderHistBody();
    if (opts.reopenManage) openManageDlg(ITEMS[i] || p, i);
  } else {
    resetHistPanel(p.bcode, live);
  }
  loadSubPanels(p.bcode);
  function applyDetailPayload(d) {
    detailCtx.movement = (d && d.movement) || null;
    detailCtx.fifo = (d && d.fifo) || null;
    if (d && insightFitsHist(d.insight)) histCache.insight = d.insight;
    if (histTab === "order" || histTab === "cost" || (histTab === "insight" && histCache.insight && !histCache.bill)) {
      renderHistBody();
    }
  }
  if (opts.skipFetch) {
    applyDetailPayload(opts);
    if (!histCache.insight && histTab === "insight") loadHistTab();
    return;
  }
  fetch("/parts9/api/product/"+encodeURIComponent(p.bcode)+"?site="+encodeURIComponent($("site").value))
    .then(r => r.json()).then(d => {
      if (gen !== detailGen) return;
      if (d.product) {
        ITEMS[i] = Object.assign({}, p, d.product);
        showP(i, {skipFetch: true, movement: d.movement, insight: d.insight, fifo: d.fifo, keepHist: !!opts.keepHist});
        return;
      }
      applyDetailPayload(d);
      if (!(d && d.insight) && histTab === "insight") loadHistTab();
    }).catch(() => {});
}
function thMonthLabel(ym) {
  const TH_MO = ["ม.ค.","ก.พ.","มี.ค.","เม.ย.","พ.ค.","มิ.ย.","ก.ค.","ส.ค.","ก.ย.","ต.ค.","พ.ย.","ธ.ค."];
  const m = parseInt(String(ym).slice(5,7), 10);
  const y = String(ym).slice(2,4);
  if (!m || m < 1 || m > 12) return esc(ym);
  return TH_MO[m-1] + " " + y;
}
function buildSalesChart(series, avgLine, unit) {
  if (!series || !series.length) return "";
  const vals = series.map(s => Number(s.qty) || 0);
  const maxV = Math.max(avgLine || 0, ...vals, 1);
  const niceMax = Math.ceil(maxV / 50) * 50 || 50;
  const W = 760, H = 230, L = 44, R = 742, top = 24, bot = 192;
  const n = series.length;
  function yOf(v) { return bot - (Math.max(0, v) / niceMax) * (bot - top); }
  function xOf(i) { return n <= 1 ? (L+R)/2 : L + (i / (n-1)) * (R - L); }
  const ticks = [];
  const step = niceMax <= 100 ? 25 : (niceMax <= 250 ? 50 : Math.ceil(niceMax / 5 / 50) * 50);
  for (let t = 0; t <= niceMax + 0.01; t += step) {
    const y = yOf(t);
    ticks.push("<line x1='"+L+"' y1='"+y.toFixed(1)+"' x2='"+R+"' y2='"+y.toFixed(1)+"' stroke='currentColor' stroke-opacity='.12' stroke-width='1'/>"
      +"<text x='"+(L-8)+"' y='"+(y+3).toFixed(1)+"' text-anchor='end' font-size='10' fill='currentColor' fill-opacity='.45'>"+t+"</text>");
  }
  let avgSvg = "";
  if (avgLine != null && avgLine > 0) {
    const ay = yOf(avgLine);
    avgSvg = "<line x1='"+L+"' y1='"+ay.toFixed(1)+"' x2='"+R+"' y2='"+ay.toFixed(1)+"' stroke='currentColor' stroke-opacity='.4' stroke-width='1.2' stroke-dasharray='5 4'/>"
      +"<text x='"+R+"' y='"+(ay-6).toFixed(1)+"' text-anchor='end' font-size='10' fill='currentColor' fill-opacity='.55'>เฉลี่ย "+esc(fmtChartQty(avgLine))+"/"+esc(unit || "เดือน")+"</text>";
  }
  const pts = series.map((s,i) => xOf(i).toFixed(1)+","+yOf(vals[i]).toFixed(1)).join(" ");
  const dots = series.map((s,i) => {
    const x = xOf(i), y = yOf(vals[i]);
    return "<circle cx='"+x.toFixed(1)+"' cy='"+y.toFixed(1)+"' r='3.2' fill='currentColor'/>"
      +"<text x='"+x.toFixed(1)+"' y='"+(y-8).toFixed(1)+"' text-anchor='middle' font-size='10' font-weight='700' fill='currentColor' fill-opacity='.7'>"+esc(fmtChartQty(vals[i]))+"</text>"
      +"<text x='"+x.toFixed(1)+"' y='219' text-anchor='middle' font-size='9.5' fill='currentColor' fill-opacity='.45'>"+thMonthLabel(s.ym)+"</text>";
  }).join("");
  const first = series[0].ym, last = series[series.length-1].ym;
  return "<div class='pi-chart-wrap'><div class='pi-chart-title'>"
    +"<span>ยอดขายรายเดือน · "+thMonthLabel(first)+" – "+thMonthLabel(last)+"</span>"
    +"<span>หน่วย: "+esc(unit || "")+"</span></div>"
    +"<svg class='pi-sales-chart' viewBox='0 0 "+W+" "+H+"' aria-label='กราฟยอดขายรายเดือน'>"
    +ticks.join("")+avgSvg
    +"<polyline points='"+pts+"' fill='none' stroke='currentColor' stroke-width='2.5' stroke-linecap='round' stroke-linejoin='round'/>"
    +dots+"</svg></div>";
}
function fmtChartQty(n) {
  if (n == null) return "—";
  const rounded = (Math.abs(n - Math.round(n)) < 0.05) ? Math.round(n) : Math.round(n * 10) / 10;
  return rounded.toLocaleString("th-TH", { maximumFractionDigits: 1 });
}
const HIST_MONTHS = 12;
const HIST_PAGE = 10;
let histGen = 0;
let histBcode = "";
let histSite = "hq";
let histTab = "insight";
let histListLimit = HIST_PAGE;
let histLive = null;
let histCache = {insight:null, purchase:null, sales:null, bill:null};
let detailCtx = {idx:null, product:null, movement:null, fifo:null};
function histMoney(n) {
  if (n == null || n === "") return "—";
  const text = money(n);
  return text || "—";
}
function histQty(n) {
  if (n == null || n === "") return "—";
  return qty(n) || "—";
}
function partyLabel(row) {
  const name = String((row && row.acctname) || "").trim();
  const acct = String((row && row.acctno) || "").trim();
  if (name && acct && name !== acct) return name + " · " + acct;
  return name || acct || "—";
}
function histMoreBtn(total, shown) {
  if (total <= shown) return "";
  return "<button type='button' class='hist-more-btn' data-hist-more>ดูเพิ่มเติม</button>";
}
function purchaseRowsHtml(data, limit) {
  const rows = (data && data.rows) || [];
  if (!rows.length) return "<div class='hist-empty'>ไม่พบประวัติซื้อ</div>";
  const shown = Math.max(HIST_PAGE, Number(limit) || HIST_PAGE);
  const view = rows.slice(0, shown);
  return "<table class='hist-table'><thead><tr>"
    +"<th>วันที่</th><th>เลขบิล</th><th>เจ้าหนี้</th><th class='num'>จำนวน</th>"
    +(CAN_SEE_COST ? "<th class='num'>ทุน/หน่วย</th>" : "")
    +"</tr></thead><tbody>"
    +view.map(row => {
      const label = row.bill_label || row.vendor_billno || row.billno || "—";
      const bn = String(row.billno || "");
      const legacyBn = /^BN\d{9}$/i.test(bn) && label !== bn;
      const tip = legacyBn ? (" title=\"BN "+esc(bn)+"\"") : "";
      return "<tr>"
      +"<td>"+esc(row.billdate || "—")+"</td>"
      +"<td><button type='button' class='bill-link' data-bill-kind='purchase' data-billno='"+esc(row.billno || "")+"'"+tip+">"+esc(label)+"</button></td>"
      +"<td>"+esc(partyLabel(row))+"</td>"
      +"<td class='num'>"+esc(histQty(row.qty))+"</td>"
      +(CAN_SEE_COST ? "<td class='num'>"+esc(histMoney(row.unit_cost))+"</td>" : "")
      +"</tr>";
    }).join("")
    +"</tbody></table>"+histMoreBtn(rows.length, view.length);
}
function salesRowsHtml(data, limit) {
  const rows = (data && data.rows) || [];
  if (!rows.length) return "<div class='hist-empty'>ไม่พบประวัติขาย</div>";
  const shown = Math.max(HIST_PAGE, Number(limit) || HIST_PAGE);
  const view = rows.slice(0, shown);
  const costNote = CAN_SEE_COST
    ? "<p class='meta' style='margin:0 0 .45rem'>กำไรใช้ต้นทุน ณ วันที่ขาย (ซื้อล่าสุดก่อนวันขาย) ไม่ใช่ต้นทุนล่าสุดบนสินค้า</p>"
    : "";
  return costNote+"<table class='hist-table"+(CAN_SEE_COST ? " wide-table" : "")+"'><thead><tr>"
    +"<th>วันที่</th><th>เลขบิล</th><th>ลูกค้า</th><th class='num'>จำนวน</th><th class='num'>ราคาขาย</th>"
    +(CAN_SEE_COST ? "<th class='num'>ต้นทุน</th><th class='num'>กำไร</th>" : "")
    +"</tr></thead><tbody>"
    +view.map(row => "<tr>"
      +"<td data-l='วันที่'>"+esc(row.billdate || "—")+"</td>"
      +"<td data-l='เลขบิล'><button type='button' class='bill-link' data-bill-kind='sales' data-billno='"+esc(row.billno || "")+"'>"+esc(row.billno || "—")+"</button></td>"
      +"<td data-l='ลูกค้า'>"+esc(partyLabel(row))+"</td>"
      +"<td class='num' data-l='จำนวน'>"+esc(histQty(row.qty))+"</td>"
      +"<td class='num' data-l='ราคาขาย'>"+esc(histMoney(row.price))+"</td>"
      +(CAN_SEE_COST
        ? "<td class='num' data-l='ต้นทุน'>"+esc(histMoney(row.cost))+"</td><td class='num' data-l='กำไร'>"+esc(histMoney(row.profit))+"</td>"
        : "")
      +"</tr>").join("")
    +"</tbody></table>"+histMoreBtn(rows.length, view.length);
}
function billDetailHtml(data) {
  if (!data) return "<div class='hist-empty'>ไม่พบรายละเอียดบิล</div>";
  const lines = data.lines || [];
  const focus = String(data.focus_bcode || "").trim();
  const billLabel = data.bill_label || data.vendor_billno || data.billno || "—";
  const bn = String(data.billno || "");
  const bnTip = (/^BN\d{9}$/i.test(bn) && billLabel !== bn)
    ? (" · BN "+esc(bn)) : "";
  const note = String(data.noteno || "").trim();
  const noteTip = (note && note !== billLabel) ? (" · โน้ต "+esc(note)) : "";
  const head = esc(data.billdate || "—")+" · "+esc(billLabel)+bnTip+noteTip
    +"<div class='meta'>"+esc(partyLabel(data))+"</div>";
  const showCost = CAN_SEE_COST && data.kind === "sales";
  const showBuyPrice = CAN_SEE_COST || data.kind === "sales";
  const body = lines.length
    ? "<table class='hist-table"+(showCost ? " wide-table" : "")+"'><thead><tr><th>รหัส</th><th>รายละเอียด</th><th class='num'>จำนวน</th>"
      +(showBuyPrice ? "<th class='num'>"+(data.kind === "sales" ? "ราคา" : "ทุน/หน่วย")+"</th><th class='num'>รวม</th>" : "")
      +(showCost ? "<th class='num'>ต้นทุน</th><th class='num'>กำไร</th>" : "")
      +"</tr></thead><tbody>"
      +lines.map(line => {
        const on = focus && String(line.bcode || "") === focus ? " style='background:var(--inset)'" : "";
        const moneyCols = showBuyPrice
          ? "<td class='num' data-l='ราคา'>"+esc(histMoney(data.kind === "sales" ? line.price : line.unit_cost))+"</td><td class='num' data-l='รวม'>"+esc(histMoney(line.amount))+"</td>"
          : "";
        const extra = showCost
          ? "<td class='num' data-l='ต้นทุน'>"+esc(histMoney(line.cost))+"</td><td class='num' data-l='กำไร'>"+esc(histMoney(line.profit))+"</td>"
          : "";
        return "<tr"+on+"><td data-l='รหัส'><button class='linkish' data-jump='product' data-q='"+esc(line.bcode || "")+"'>"+esc(line.bcode || "—")+"</button></td>"
          +"<td data-l='รายละเอียด'>"+esc(line.detail || "")+"</td>"
          +"<td class='num' data-l='จำนวน'>"+esc(histQty(line.qty))+(line.ui ? " "+esc(line.ui) : "")+"</td>"
          +moneyCols+extra+"</tr>";
      }).join("")
      +"</tbody></table>"
    : "<div class='hist-empty'>ไม่มีรายการในบิลนี้</div>";
  return "<button type='button' class='hist-back' data-bill-back>← กลับรายการ</button>"
    +"<div class='pi-card'><strong>รายละเอียดบิล</strong><div style='margin-top:.35rem'>"+head+"</div></div>"
    +body;
}
function syncHistChrome() {
  const hqBtn = $("histHq");
  const sypBtn = $("histSyp");
  if (hqBtn) hqBtn.classList.toggle("on", histSite !== "syp");
  if (sypBtn) sypBtn.classList.toggle("on", histSite === "syp");
  const tabs = $("histTabs");
  if (!tabs) return;
  tabs.querySelectorAll("[data-hist-tab]").forEach(btn => {
    btn.classList.toggle("on", btn.getAttribute("data-hist-tab") === histTab);
  });
}
function orderTabHtml(p) {
  const m = (detailCtx && detailCtx.movement) || {};
  const ins = histCache.insight || {};
  const i = ins.insight || {};
  const pol = ins.policy || {};
  const der = i.derived || {};
  const dash = i.dashboard || der.dashboard || {};
  const stk = dash.stock || {};
  const ic = i.icmas || {};
  const fl = der.flags || {};
  function numOrNull(v) {
    if (v == null || v === "") return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  }
  function pick() {
    for (let k = 0; k < arguments.length; k++) {
      if (arguments[k] != null && arguments[k] !== "") return arguments[k];
    }
    return null;
  }
  const setL = numOrNull(p && p.qtymin);
  const recL = numOrNull(pick(stk.reorder_point, ic.rec_qtymin, pol.rec_qtymin, fl.rec_qtymin));
  const compare = "<div class='order-compare'>"
    +"<div class='ikpi'><div class='l'>จุดสั่ง L ที่ตั้งไว้</div><div class='v'>"+esc(histQty(setL))+"</div>"
    +"<div class='note'>ค่าใน PARTS9 (QTYMIN)</div></div>"
    +"<div class='ikpi'><div class='l'>จุดสั่งที่ระบบแนะนำ</div><div class='v'>"+esc(histQty(recL))+"</div>"
    +"<div class='note'>จาก Insight / Safety Stock</div></div>"
    +"</div>";
  let iclow = "";
  if (m.iclow && m.iclow.length) {
    iclow = "<h3>ICLOW / PO ของสินค้านี้</h3>"
      +lineTable(m.iclow, CAN_SEE_COST
        ? ["DOCNO","DOCDATE","ORDERED","RECEIVED","CANCELED","RCVDNO","QTY","AMOUNT"]
        : ["DOCNO","DOCDATE","ORDERED","RECEIVED","CANCELED","RCVDNO","QTY"]);
  } else {
    iclow = "<h3>ICLOW / PO ของสินค้านี้</h3><p class='meta'>ยังไม่มีรายการ หรือกำลังโหลด…</p>";
  }
  return compare+renderOrderPanel(p || {})+iclow;
}
function costTabHtml(p) {
  if (!CAN_SEE_COST) return "<div class='hist-empty'>ไม่มีสิทธิ์ดูต้นทุน</div>";
  const fifo = detailCtx && detailCtx.fifo;
  const costlast = p && p.costlast != null ? p.costlast : null;
  const bench = (fifo && fifo.benchmarks) || {};
  const avgBuy = bench.insight_avg_buy != null ? bench.insight_avg_buy : null;
  return "<div class='ikpis'>"
    +"<div class='ikpi'><div class='l'>ต้นทุนล่าสุด</div><div class='v'>"+esc(histMoney(costlast))+"</div></div>"
    +"<div class='ikpi'><div class='l'>ต้นทุนเฉลี่ย (ซื้อ 12 ด.)</div><div class='v'>"+esc(histMoney(avgBuy))+"</div></div>"
    +"</div>"
    +"<p class='meta' style='margin:0 0 .55rem'>กำไรในประวัติขายใช้ต้นทุน ณ วันที่ขาย ไม่ใช่ต้นทุนล่าสุดด้านบน</p>"
    +(fifo ? renderFifo(fifo) : "<div class='hist-empty'>กำลังโหลดต้นทุน FIFO…</div>");
}
function renderHistBody() {
  const host = $("histBody");
  if (!host) return;
  syncHistChrome();
  if (histCache.bill) {
    host.innerHTML = billDetailHtml(histCache.bill);
    return;
  }
  if (histTab === "insight") {
    if (!histCache.insight) {
      host.innerHTML = "<div class='hist-empty'>กำลังโหลด Insight…</div>";
      return;
    }
    host.innerHTML = insightHtml(histCache.insight, histLive || {});
    return;
  }
  if (histTab === "purchase") {
    if (!histCache.purchase) {
      host.innerHTML = "<div class='hist-empty'>กำลังโหลดประวัติซื้อ…</div>";
      return;
    }
    host.innerHTML = purchaseRowsHtml(histCache.purchase, histListLimit);
    return;
  }
  if (histTab === "sales") {
    if (!histCache.sales) {
      host.innerHTML = "<div class='hist-empty'>กำลังโหลดประวัติขาย…</div>";
      return;
    }
    host.innerHTML = salesRowsHtml(histCache.sales, histListLimit);
    return;
  }
  if (histTab === "order") {
    const p = (detailCtx && detailCtx.product) || {};
    host.innerHTML = orderTabHtml(p);
    if (detailCtx && detailCtx.idx != null) wireOrderPanel(p, detailCtx.idx);
    return;
  }
  if (histTab === "cost") {
    host.innerHTML = costTabHtml((detailCtx && detailCtx.product) || {});
    return;
  }
  host.innerHTML = "";
}
function resetHistPanel(bcode, live) {
  histGen += 1;
  histBcode = String(bcode || "").trim();
  histTab = "insight";
  histListLimit = HIST_PAGE;
  histLive = live || null;
  histSite = (($("site") && $("site").value) || histSite || "hq").toLowerCase() === "syp" ? "syp" : "hq";
  histCache = {insight:null, purchase:null, sales:null, bill:null};
  syncHistChrome();
  renderHistBody();
  loadHistTab();
}
// Insight is per branch: the product payload follows the search branch, the panel its own HQ/SYP toggle.
function insightFitsHist(ins) {
  return !!ins && (!ins.site || String(ins.site).toLowerCase() === histSite);
}
async function loadHistTab() {
  if (!histBcode) return;
  const gen = ++histGen;
  const code = histBcode;
  const site = histSite;
  const tab = histTab;
  histCache.bill = null;
  syncHistChrome();
  renderHistBody();
  try {
    if (tab === "insight") {
      if (!histCache.insight) {
        const res = await fetch("/parts9/api/insight/"+encodeURIComponent(code)+"?site="+encodeURIComponent(site));
        const data = await res.json().catch(() => ({}));
        if (gen !== histGen) return;
        if (!res.ok) throw new Error(data.message || data.detail || "โหลด Insight ไม่ได้");
        histCache.insight = data;
      }
    } else if (tab === "purchase") {
      if (!histCache.purchase) {
        const res = await fetch("/parts9/api/history/"+encodeURIComponent(code)+"/purchases?site="+encodeURIComponent(site)+"&months=0");
        const data = await res.json().catch(() => ({}));
        if (gen !== histGen) return;
        if (!res.ok) throw new Error(data.message || data.detail || "โหลดประวัติซื้อไม่ได้");
        histCache.purchase = data;
      }
    } else if (tab === "sales") {
      if (!histCache.sales) {
        const res = await fetch("/parts9/api/history/"+encodeURIComponent(code)+"/sales?site="+encodeURIComponent(site)+"&months=0");
        const data = await res.json().catch(() => ({}));
        if (gen !== histGen) return;
        if (!res.ok) throw new Error(data.message || data.detail || "โหลดประวัติขายไม่ได้");
        histCache.sales = data;
      }
    } else if (tab === "order" || tab === "cost") {
      if ((!detailCtx.movement || (tab === "cost" && !detailCtx.fifo)) && code) {
        const res = await fetch("/parts9/api/product/"+encodeURIComponent(code)+"?site="+encodeURIComponent($("site").value));
        const data = await res.json().catch(() => ({}));
        if (gen !== histGen) return;
        if (!res.ok) throw new Error(data.message || data.detail || "โหลดรายละเอียดไม่ได้");
        if (data.product && detailCtx.idx != null && ITEMS[detailCtx.idx]) {
          ITEMS[detailCtx.idx] = Object.assign({}, ITEMS[detailCtx.idx], data.product);
          detailCtx.product = ITEMS[detailCtx.idx];
        }
        detailCtx.movement = data.movement || null;
        detailCtx.fifo = data.fifo || null;
        if (insightFitsHist(data.insight)) histCache.insight = data.insight;
      }
    }
    if (gen !== histGen) return;
    renderHistBody();
  } catch (err) {
    if (gen !== histGen) return;
    const host = $("histBody");
    if (host) host.innerHTML = "<div class='hist-empty'>"+esc(err.message || "โหลดไม่ได้")+"</div>";
  }
}
async function openBillDetail(kind, billno) {
  const no = String(billno || "").trim();
  if (!no || !histBcode) return;
  const gen = ++histGen;
  const host = $("histBody");
  if (host) host.innerHTML = "<div class='hist-empty'>กำลังโหลดรายละเอียดบิล…</div>";
  try {
    const res = await fetch("/parts9/api/history/bills/"+encodeURIComponent(kind)+"/"+encodeURIComponent(no)
      +"?site="+encodeURIComponent(histSite)+"&bcode="+encodeURIComponent(histBcode));
    const data = await res.json().catch(() => ({}));
    if (gen !== histGen) return;
    if (!res.ok) throw new Error(data.message || data.detail || "โหลดรายละเอียดบิลไม่ได้");
    histCache.bill = data;
    renderHistBody();
  } catch (err) {
    if (gen !== histGen) return;
    if (host) host.innerHTML = "<div class='hist-empty'>"+esc(err.message || "โหลดรายละเอียดบิลไม่ได้")+"</div>";
  }
}
function insightHtml(ins, live) {
  const st = (ins && ins.status) || "no_movement";
  if (st === "working") return "<div class='hist-empty'>กำลังสร้าง insight…</div>";
  if (st === "no_movement" || !ins || !ins.insight) return "<div class='hist-empty'>ไม่มีการเคลื่อนไหวใน 5 ปี</div>";
  const i = ins.insight || {};
  const pol = ins.policy || {};
  const der = i.derived || {};
  const dash = i.dashboard || der.dashboard || {};
  const sales = dash.sales || {};
  const pm = dash.price_margin || {};
  const stk = dash.stock || {};
  const purch = i.purchase || {};
  const ic = i.icmas || {};
  const mg = i.margin || {};
  const fl = der.flags || {};
  const dem = der.demand || {};
  const holdBlk = der.holding || {};
  const od = der.order || {};
  const mgDer = der.margin || {};
  const stBlk = der.stock || {};
  live = live || {};
  function numOrNull(v) {
    if (v == null || v === "") return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  }
  function pick() {
    for (let k = 0; k < arguments.length; k++) {
      if (arguments[k] != null && arguments[k] !== "") return arguments[k];
    }
    return null;
  }
  function qtyWithUnit(n, unit) {
    if (n == null) return "—";
    return esc(histQty(n)) + (unit ? " " + esc(unit) : "");
  }
  const unit = String(pick(stk.unit, purch.order_unit, pol.order_unit, live.ui1, od.ui1, "") || "");
  const qtyHq = numOrNull(pick(live.qtyHq, stk.hq, stBlk.qtyoh_hq, pol.qtyoh_hq));
  const qtySyp = numOrNull(pick(live.qtySyp, stk.syp, stBlk.qtyoh_syp, pol.qtyoh_syp));
  const qtyTotal = (qtyHq != null || qtySyp != null)
    ? (qtyHq || 0) + (qtySyp || 0)
    : numOrNull(pick(live.company, stk.total, stBlk.company_qtyoh));
  const target = numOrNull(pick(stk.target, i.safe_holding_qty, pol.safe_holding_qty, holdBlk.safe_holding_qty));
  const reorderRec = numOrNull(pick(stk.reorder_point, ic.rec_qtymin, pol.rec_qtymin, fl.rec_qtymin));
  const setL = numOrNull(pick(live.qtymin, ic.qtymin, pol.qtymin));
  const lot = numOrNull(pick(stk.suggested_lot, purch.suggested_order_qty, pol.suggested_order_qty, od.order_qty));
  const gap = (qtyTotal != null && target != null && target > qtyTotal) ? (target - qtyTotal) : null;
  const suggest = numOrNull(pick(lot, gap));
  const coverWeeks = numOrNull(pick(pol.suggested_cover_weeks, holdBlk.cover_weeks, i.suggested_cover_weeks));
  const coverDays = coverWeeks != null ? Math.round(coverWeeks * 7) : null;
  const avg3 = numOrNull(pick(sales.avg_3m, dem.monthly_from_90d));
  const avg12 = numOrNull(pick(sales.avg_12m, dem.monthly_from_12m, i.typical_monthly_qty, pol.typical_monthly_qty));
  const avgBuy = numOrNull(pick(pm.avg_buy, mgDer.avg_buy_12m));
  const avgSell = numOrNull(pick(pm.avg_sell, mgDer.avg_sell_12m));
  const marginPct = numOrNull(pick(pm.margin_pct, mgDer.realized_pct_12m, pol.margin_pct_12m, mg.list_pct, pol.margin_pct_list));
  const dead = pick(dash.dead_stock, i.dead_stock, pol.dead_stock, fl.dead_stock);
  let orderStatus = "caution";
  if (dead === "yes") orderStatus = "dead_stock";
  else if (live.doNotRestock) orderStatus = "caution";
  else if (qtyTotal != null && target != null && qtyTotal >= target) orderStatus = "no_order_needed";
  else if (qtyTotal != null && reorderRec != null && qtyTotal <= reorderRec) orderStatus = "should_order";
  else if (qtyTotal != null && target != null && qtyTotal < target) orderStatus = "should_order";
  const statusMap = {
    no_order_needed: ["ok", "ยังไม่ต้องสั่ง"],
    should_order: ["", "ควรสั่งเพิ่ม"],
    caution: ["warn", "ระวัง"],
    dead_stock: ["bad", "Dead Stock"]
  };
  const stInfo = statusMap[orderStatus] || ["warn", orderStatus];
  const recClass = stInfo[0] ? " " + stInfo[0] : "";
  let summaryMain = "";
  if (qtyTotal != null && target != null) {
    const cmp = qtyTotal >= target ? "สูงกว่าหรือเท่า" : "ต่ำกว่า";
    summaryMain = "สต็อกปัจจุบัน " + histQty(qtyTotal) + " " + cmp + " Safety Stock " + histQty(target)
      + (coverDays != null ? " (ประมาณ " + coverDays + " วัน)" : "");
  } else if (qtyTotal != null) {
    summaryMain = "สต็อกปัจจุบัน " + histQty(qtyTotal);
  } else {
    summaryMain = stInfo[1];
  }
  const aiText = String(pick(i.ai_action, ins.summary, i.summary, "") || "").trim();
  const recText = orderStatus === "should_order"
    ? ("ควรสั่งเพิ่ม " + (suggest != null ? histQty(suggest) : "—") + (unit ? " " + unit : ""))
    : stInfo[1];
  const tech = "<details class='fifo-info' style='display:inline-block;vertical-align:middle;margin-left:.35rem'>"
    +"<summary aria-label='รายละเอียดทางเทคนิคของ AI'>ⓘ</summary>"
    +"<div class='fifo-bubble'>"
    +"<p><strong>Safety Stock</strong>เป้าสต็อกรวมบริษัท ≈ ยอดขายเฉลี่ยรายเดือน × สัปดาห์ครอบคลุม ÷ 4.345</p>"
    +"<p><strong>จุดสั่งแนะนำ</strong>rec_qtymin จาก Insight — คนละค่ากับ L ที่ตั้งไว้ใน PARTS9</p>"
    +"<p><strong>รุ่น</strong>"+esc(ins.prompt_version || "—")+" · generated "+esc(ins.generated_at||"—")
    +" · facts_as_of "+esc(ins.facts_as_of||"—")
    +(ins.model_id ? " · "+esc(ins.model_id) : "")+"</p>"
    +(aiText ? "<p><strong>สรุปดิบ</strong>"+esc(aiText)+"</p>" : "")
    +"</div></details>";
  const series = (ins.monthly_sales || []).slice(-HIST_MONTHS);
  const maxBar = Math.max(1, ...series.map(s => Number(s.qty) || 0));
  const bars = series.length
    ? "<div class='ibars'>"+series.map(s => {
        const n = Number(s.qty) || 0;
        const h = Math.max(2, Math.round(n / maxBar * 64));
        return "<div class='ibar' title='"+esc(histQty(n))+"'><b class='ibar-qty'>"+esc(histQty(n))+"</b><span style='height:"+h+"px'></span><em>"+esc(String(s.ym || "").slice(5))+"</em></div>";
      }).join("")+"</div>"
    : "<div class='meta'>ยังไม่มีกราฟยอดขาย</div>";
  const kpi = (label, value) => "<div class='ikpi'><div class='l'>"+esc(label)+"</div><div class='v'>"+value+"</div></div>";
  const marginBlock = CAN_SEE_COST
    ? ("<h3>ราคา / Margin</h3><div class='ikpis'>"
      +kpi("ราคาซื้อเฉลี่ย", esc(histMoney(avgBuy)))
      +kpi("ราคาขายเฉลี่ย", esc(histMoney(avgSell)))
      +kpi("Margin", marginPct == null ? "—" : esc(histQty(marginPct)) + "%")
      +"</div>")
    : "";
  return "<div class='hist-rec"+recClass+"'><div class='hist-rec-main'><div>"+esc(recText)+tech+"</div></div>"
    +"<div class='hist-rec-sub'>"+esc(summaryMain)
    +(aiText && aiText !== recText ? " · "+esc(aiText.slice(0, 160)) : "")
    +"</div></div>"
    +"<h3>ยอดขายเฉลี่ย</h3>"
    +"<div class='ikpis'>"+kpi("เฉลี่ย 3 เดือน", qtyWithUnit(avg3, unit))+kpi("เฉลี่ย 12 เดือน", qtyWithUnit(avg12, unit))+"</div>"
    +"<h3>จุดสั่ง / Safety Stock</h3>"
    +"<div class='ikpis'>"
    +kpi("L ที่ตั้งไว้", qtyWithUnit(setL, unit))
    +kpi("จุดสั่งแนะนำ", qtyWithUnit(reorderRec, unit))
    +kpi("Safety Stock", qtyWithUnit(target, unit) + (coverDays != null ? "<div class='note' style='font-size:.68rem;color:var(--muted);font-weight:500;margin-top:.15rem'>ประมาณ "+esc(String(coverDays))+" วัน</div>" : ""))
    +kpi("แนะนำสั่ง", qtyWithUnit(suggest, unit))
    +"</div>"
    +"<h3>กราฟยอดขายย้อนหลัง "+HIST_MONTHS+" เดือน · "+esc(histSite.toUpperCase())+"</h3>"
    +bars
    +marginBlock;
}
function fmtSuggestEvidence(p) {
  const raw = (p && p.evidence || "").trim();
  if (!raw) return "";
  return raw
    .replace(/PCODE↔PCODE=/gi, "แท้=แท้ ")
    .replace(/PCODE↔MCODE=/gi, "แท้=โรงงาน ")
    .replace(/MCODE↔MCODE=/gi, "โรงงาน=โรงงาน ")
    .replace(/MCODE↔PCODE=/gi, "โรงงาน=แท้ ")
    .replace(/\bPCODE=/gi, "แท้ ")
    .replace(/\bMCODE=/gi, "โรงงาน ")
    .replace(/\bCODE1=/gi, "รหัส ")
    .replace(/\bSIZE=/gi, "ขนาด ");
}
function peerLine(p, badge) {
  const hq = p.hq_qtyoh2 != null ? qty(p.hq_qtyoh2) : "—";
  const syp = p.syp_qtyoh2 != null ? qty(p.syp_qtyoh2) : "—";
  const l1 = p.hq_l1 ? " <span class='badge'>ไม่สั่งเพิ่ม</span>" : "";
  const src = badge || p.source_label || p.source || "";
  const srcHtml = src ? " <span class='badge'>"+esc(src)+"</span>" : "";
  const evid = fmtSuggestEvidence(p);
  const evidHtml = evid ? " · "+esc(evid) : "";
  return "<div class='meta'><button class='linkish' data-jump='product' data-q='"+esc(p.bcode)+"'>"+esc(p.bcode)+"</button>"
    +srcHtml+" "+esc((p.descr||"").slice(0,40))+l1+evidHtml+" · HQ "+hq+" / SYP "+syp+"</div>";
}
function loadSubPanels(bcode) {
  const el = $("subPanel");
  if (!el) return;
  el.innerHTML = "<p class='meta'>โหลดทดแทน…</p>";
  Promise.all([
    fetch("/parts9/api/substitutes/suggest/"+encodeURIComponent(bcode)).then(r=>r.json()).catch(()=>({suggestions:[]})),
    fetch("/parts9/api/substitutes/by-bcode/"+encodeURIComponent(bcode)).then(r=>r.json()).catch(()=>({peers:[]})),
  ]).then(([sug, cat]) => {
    let html = "";
    const peers = cat.peers || [];
    const confirmed = new Set(peers.map(p => String(p.bcode || "").trim()).filter(Boolean));
    // Confirmed group members belong only under กลุ่มสินค้าทดแทน — drop from แนะนำ.
    const suggestions = (sug.suggestions || []).filter(p => !confirmed.has(String(p.bcode || "").trim()));
    if (suggestions.length) {
      html += "<h3>แนะนำทดแทน (ยังไม่ยืนยัน)</h3>"
        + suggestions.map(p => peerLine(p)).join("")
        + "<p class='meta'><a href='/parts9/substitutes?bcode="+encodeURIComponent(bcode)+"'>ยืนยันเข้ากลุ่มทดแทน…</a></p>";
    }
    if (peers.length) {
      html += "<h3>กลุ่มสินค้าทดแทน</h3>"
        + peers.map(p => peerLine(p, "กลุ่ม")).join("")
        + "<p class='meta'><a href='/parts9/substitutes?bcode="+encodeURIComponent(bcode)+"'>จัดการกลุ่ม</a></p>";
    } else if (!suggestions.length) {
      html += "<p class='meta'>ยังไม่มีแนะนำ/กลุ่มทดแทน · <a href='/parts9/substitutes?bcode="+encodeURIComponent(bcode)+"'>สร้างกลุ่ม</a></p>";
    } else {
      html += "<p class='meta'><a href='/parts9/substitutes?bcode="+encodeURIComponent(bcode)+"'>จัดการกลุ่มทดแทน</a></p>";
    }
    el.innerHTML = html;
  }).catch(() => { el.innerHTML = ""; });
}
$("modes").addEventListener("click", (ev) => {
  const b = ev.target.closest("button[data-k]");
  if (b) setKind(b.dataset.k);
});
document.addEventListener("click", (ev) => {
  const t = ev.target;
  if (!t) return;
  const shot = t.closest ? t.closest("[data-photo]") : null;
  if (shot) {
    ev.preventDefault();
    ev.stopPropagation();
    openPhoto(shot.getAttribute("data-photo") || "");
    return;
  }
  if (t.id === "photo-overlay" || t.id === "photo-close" || (t.closest && t.closest("#photo-close"))) {
    closePhoto();
    return;
  }
  if (ev.target.closest("#histHq")) {
    if (!histBcode || histSite === "hq") return;
    histSite = "hq";
    histListLimit = HIST_PAGE;
    histCache = {insight:null, purchase:null, sales:null, bill:null};
    loadHistTab();
    return;
  }
  if (ev.target.closest("#histSyp")) {
    if (!histBcode || histSite === "syp") return;
    histSite = "syp";
    histListLimit = HIST_PAGE;
    histCache = {insight:null, purchase:null, sales:null, bill:null};
    loadHistTab();
    return;
  }
  const histBtn = ev.target.closest("#histTabs [data-hist-tab]");
  if (histBtn) {
    const tab = histBtn.getAttribute("data-hist-tab") || "insight";
    if (!histBcode) return;
    if (!CAN_SEE_COST && tab === "cost") return;
    if (tab === histTab && !histCache.bill) return;
    histTab = tab;
    histListLimit = HIST_PAGE;
    histCache.bill = null;
    loadHistTab();
    return;
  }
  const more = ev.target.closest("[data-hist-more]");
  if (more) {
    histListLimit += HIST_PAGE;
    renderHistBody();
    return;
  }
  const billBack = ev.target.closest("[data-bill-back]");
  if (billBack) {
    histCache.bill = null;
    renderHistBody();
    return;
  }
  const bill = ev.target.closest("[data-billno]");
  if (bill) {
    openBillDetail(bill.getAttribute("data-bill-kind") || "sales", bill.getAttribute("data-billno") || "");
    return;
  }
  const b = ev.target.closest("[data-jump]");
  if (!b) return;
  const kind = b.getAttribute("data-jump");
  const qv = b.getAttribute("data-q") || "";
  if (kind === "product") jumpProduct(qv);
  else if (kind === "iclow") jumpIclow(qv);
  else jumpKind(kind, qv);
});
$("searchToggle").addEventListener("click", () => {
  const hdr = $("hdr");
  if (!hdr) return;
  setSearchPanelOpen(hdr.classList.contains("search-collapsed"));
});
window.addEventListener("resize", () => {
  if (!isMobileLayout()) setSearchPanelOpen(true);
  else updateSearchSummary();
  syncHdrHeight();
});
$("site").addEventListener("change", () => {
  updateSearchSummary();
  if (currentQuery() || KIND==="iclow" || KIND==="ap") go();
  else if (detailCtx.idx != null) showP(detailCtx.idx);  // search box cleared: reload for this branch
});
$("q").addEventListener("input", scheduleGo);
$("q").addEventListener("search", (e) => go(e, { collapse: true }));
$("skip").addEventListener("change", () => { if (currentQuery()) go(); });
$("shoponly").addEventListener("change", () => { if (currentQuery()) go(); });
$("category").addEventListener("change", () => {
  updateSearchSummary();
  if (currentQuery()) go();
});
$("list").addEventListener("pointerdown", (e) => {
  const grip = e.target.closest && e.target.closest(".col-grip");
  if (grip && e.button === 0) startColDrag(e, grip);
});
$("list").addEventListener("click", (e) => {
  if (e.target.closest && e.target.closest(".col-grip")) return;  // resizing must not sort
  const colBtn = e.target.closest && e.target.closest("#colBtn");
  if (colBtn) {
    if ($("colMenu").hidden) openColMenu(colBtn); else closeColMenu();
    return;
  }
  const th = e.target.closest && e.target.closest("th[data-sort]");
  if (th) { toggleProductSort(th.dataset.sort); return; }
  if (e.target.closest && e.target.closest("#sortReset")) resetProductSort();
});
$("list").addEventListener("keydown", (e) => {
  const th = e.target.closest && e.target.closest("th[data-sort]");
  if (th && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); toggleProductSort(th.dataset.sort); }
});
$("colMenu").addEventListener("change", (e) => {
  const k = e.target.dataset.col;
  if (!k) return;
  layout.hidden = layout.hidden.filter(x => x !== k);
  if (!e.target.checked) layout.hidden.push(k);
  columnsChanged();
});
$("colMenu").addEventListener("click", (e) => {
  if (!e.target.closest("#colReset")) return;
  layout = {split: SPLIT_DEFAULT, hidden: [], w: {}};
  drawColMenu();
  columnsChanged();
});
document.addEventListener("pointerdown", (e) => {
  if (!e.target.closest("#colMenu") && !e.target.closest("#colBtn")) closeColMenu();
});
$("paneSplit").addEventListener("pointerdown", (e) => {
  if (e.button !== 0) return;
  const w0 = $("list").offsetWidth;
  dragX(e, $("paneSplit"), (dx) => moveSplit(w0 + dx));
});
$("paneSplit").addEventListener("keydown", (e) => {
  const step = {ArrowLeft: -20, ArrowRight: 20}[e.key];
  if (!step) return;
  e.preventDefault();
  moveSplit($("list").offsetWidth + step);
  saveLayout();
});
if (window.ResizeObserver) {
  const watch = new ResizeObserver(applyLayout);
  watch.observe($("mainPane"));
  watch.observe($("list"));
  new ResizeObserver(syncHdrHeight).observe($("hdr"));
}
$("code1").addEventListener("change", () => {
  renderSizeFields($("code1").value);
  if (codeSizeValid()) scheduleGo();
  else {
    resetSearch();
    $("list").innerHTML = "<div class='empty'>เลือกประเภทชิ้นส่วน แล้วกรอกขนาด (กรอกบางช่องก็ค้นได้)</div>";
    $("detail").innerHTML = "";
  }
});
document.querySelectorAll("#sizeFields .size-inp").forEach((inp) => {
  inp.addEventListener("input", () => {
    updateSearchButton();
    if (codeSizeValid()) scheduleGo();
  });
  inp.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" && codeSizeValid()) go(ev, { collapse: true });
  });
});
const THEME_KEY = "kcw.parts9.theme";
function currentTheme() {
  const t = document.documentElement.getAttribute("data-theme");
  return t === "light" ? "light" : "dark";
}
function applyTheme(t) {
  const theme = t === "light" ? "light" : "dark";
  document.documentElement.setAttribute("data-theme", theme);
  try { localStorage.setItem(THEME_KEY, theme); } catch (e) {}
  const btn = $("themeBtn");
  if (btn) {
    btn.textContent = theme === "light" ? "สว่าง" : "มืด";
    btn.setAttribute("aria-label", theme === "light" ? "สลับเป็นธีมมืด" : "สลับเป็นธีมสว่าง");
  }
  const meta = document.getElementById("themeColor");
  if (meta) meta.setAttribute("content", theme === "light" ? "#f4f6f8" : "#0c1014");
}
document.addEventListener("click", handleCopyEvent, true);
document.addEventListener("click", handleBanEvent, true);
document.addEventListener("keydown", function(e) {
  if (e.key !== "Enter" && e.key !== " ") return;
  // Real <button>s already fire click; only the span variant needs key handling.
  const t = e.target;
  if (t && t.tagName === "SPAN" && t.hasAttribute && t.hasAttribute("data-copy")) handleCopyEvent(e);
  else if (t && t.classList && t.classList.contains("ban-ico")) handleBanEvent(e);
}, true);
$("themeBtn").addEventListener("click", () => applyTheme(currentTheme() === "light" ? "dark" : "light"));
applyTheme(currentTheme());
initCategorySelect();
initCode1Select();
toggleSearchChrome();
drawModes();
updateSearchSummary();
syncHdrHeight();
try {
  if (isMobileLayout() && localStorage.getItem(SEARCH_PANEL_KEY) === "0") setSearchPanelOpen(false);
} catch (e) {}
try {
  if (!isMobileLayout() && localStorage.getItem(DETAIL_COLLAPSE_KEY) === "1") setDetailCollapsed(true);
} catch (e) {}
window.addEventListener("load", syncHdrHeight);

/*__PRODUCT_FORM_JS__*/
function closeNewProductDlg() {
  const el = $("newProductDlg");
  if (el) el.remove();
}
function openNewProductDlg(opts) {
  opts = opts || {};
  closeManageDlg();
  closeNewProductDlg();
  const dlg = document.createElement("div");
  dlg.id = "newProductDlg";
  dlg.className = "dlg-backdrop";
  dlg.innerHTML = "<div class='dlg' role='dialog' aria-label='สร้างสินค้าใหม่' style='width:min(40rem,100%)'>"
    +"<h2>สร้างสินค้าใหม่ (HQ)</h2>"
    +productFormHtml("np", {mode: "new"})
    +"<div class='edit-actions'>"
    +"<button type='button' class='primary' id='npSave'>สร้าง</button>"
    +"<button type='button' id='npCancel'>ยกเลิก</button></div>"
    +"<div class='edit-msg' id='npMsg'></div></div>";
  document.body.appendChild(dlg);
  dlg.addEventListener("click", (ev) => { if (ev.target === dlg) closeNewProductDlg(); });
  wireProductForm("np", "npMsg");
  $("npCancel").onclick = closeNewProductDlg;
  $("npSave").onclick = async () => {
    const body = pfRead("np");
    if (!body.category) { setEditMsg("npMsg", "เลือกหมวดสินค้าก่อนสร้างสินค้า", false); return; }
    if (!body.descr) { setEditMsg("npMsg", "กรอกชื่อสินค้า", false); return; }
    const seen = new Set([normPartNo(body.pcode), normPartNo(body.mcode)].filter(Boolean));
    for (const x of body.extra_numbers) {
      const k = normPartNo(x);
      if (seen.has(k)) {
        $("npMore").open = true;
        setEditMsg("npMsg", "เบอร์ซ้ำในรหัสสินค้าเดียวกัน: "+x, false);
        return;
      }
      seen.add(k);
    }
    const saveBtn = $("npSave");
    saveBtn.disabled = true;
    try {
      setEditMsg("npMsg", "กำลังสร้าง…", true);
      const d = await apiJson("/parts9/api/products", {
        method: "POST", headers: {"Content-Type":"application/json"},
        body: JSON.stringify(body)
      });
      // Show the system-generated code; closing opens the new product in search.
      const code = d.bcode || "";
      pfSetBcode("np", code);
      setEditMsg("npMsg", "สร้างสินค้าสำเร็จ — รหัสสินค้า "+code, true);
      saveBtn.hidden = true;
      $("npCancel").textContent = "ปิดและค้นหาสินค้า";
      $("npCancel").onclick = () => {
        closeNewProductDlg();
        KIND = "product";
        drawModes();
        toggleSearchChrome();
        $("q").value = code;
        go();
      };
    } catch (e) {
      saveBtn.disabled = false;
      setEditMsg("npMsg", e.message || "สร้างไม่สำเร็จ", false);
    }
  };
  if (opts.copyFrom) {
    $("npCopyBox").hidden = false;
    $("npCopySrc").value = opts.copyFrom;
    pfCopyFrom("np", opts.copyFrom);
  } else {
    $("npCategory").focus();
  }
}
const newProductBtn = $("newProductBtn");
if (newProductBtn) newProductBtn.addEventListener("click", () => openNewProductDlg());
document.addEventListener("keydown", (ev) => {
  if (ev.key === "Escape") { closePhoto(); closeColMenu(); }
});
</script>
</body>
</html>
"""


def _sql_badge_text(probe: dict) -> str:
    if probe.get("ok"):
        return str(probe.get("server") or "ok")
    return "down"


def page(
    *,
    user_name: str,
    site: str,
    probes: dict,
    can_see_cost: bool = False,
    can_delete_product: bool = False,
    user_key: str = "",
) -> str:
    # Opaque per-user suffix for browser-stored layout; several staff share one PC.
    layout_user = hashlib.sha256(user_key.encode("utf-8")).hexdigest()[:16]
    hq = probes.get("hq") or {}
    syp = probes.get("syp") or {}
    return (
        _HTML.replace("/*__PRODUCT_FORM_CSS__*/", PRODUCT_FORM_CSS)
        .replace("/*__PRODUCT_FORM_JS__*/", PRODUCT_FORM_JS)
        .replace("__CODE1_LABELS_JSON__", json.dumps(CODE1_LABELS, ensure_ascii=False))
        .replace("__SIZE_LABELS_JSON__", json.dumps(SIZE_LABELS, ensure_ascii=False))
        .replace("__CATEGORY_LABELS_JSON__", json.dumps(CATEGORY_LABELS, ensure_ascii=False))
        .replace("__USER_KEY__", json.dumps(layout_user))
        .replace("__USER__", user_name or "")
        .replace("__HQSEL__", "selected" if site.lower()=="hq" else "")
        .replace("__SYPSEL__", "selected" if site.lower()=="syp" else "")
        .replace("__HQBADGE__", "ok" if hq.get("ok") else "down")
        .replace("__SYPBADGE__", "ok" if syp.get("ok") else "down")
        .replace("__HQSQL__", _sql_badge_text(hq))
        .replace("__SYPSQL__", _sql_badge_text(syp))
        .replace("__CAN_SEE_COST__", "true" if can_see_cost else "false")
        .replace("__CAN_DELETE_PRODUCT__", "true" if can_delete_product else "false")
    )


_SUBS_MANAGE_HTML = """<!DOCTYPE html>
<html lang="th">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>กลุ่มทดแทน — ค้นหา</title>
<style>
:root { --bg:#0c1014; --text:#e8eef4; --muted:#9aa7b5; --line:#243040; --chip:#1a2430; --acc:#3d8bfd; --on-acc:#fff; --inset:#141c26; }
body { margin:0; font:15px/1.45 system-ui,sans-serif; background:var(--bg); color:var(--text); }
header { padding:.75rem 1rem; border-bottom:1px solid var(--line); display:flex; gap:.75rem; align-items:center; flex-wrap:wrap; }
header a { color:var(--acc); text-decoration:none; }
main { padding:1rem; max-width:52rem; margin:0 auto; }
label { display:block; font-size:.8rem; color:var(--muted); margin-bottom:.25rem; }
input, button, textarea { font:inherit; padding:.55rem .7rem; border-radius:.45rem; border:1px solid var(--line); background:var(--chip); color:var(--text); }
button.primary { background:var(--acc); border-color:var(--acc); color:var(--on-acc); font-weight:600; }
.row { display:flex; gap:.5rem; flex-wrap:wrap; align-items:end; margin-bottom:.75rem; }
.row > * { flex:1; min-width:8rem; }
.meta { color:var(--muted); font-size:.85rem; }
.card { background:var(--inset); border:1px solid var(--line); border-radius:.55rem; padding:.75rem; margin:.75rem 0; }
.badge { font-size:.72rem; padding:.1rem .4rem; border-radius:.35rem; background:var(--chip); color:var(--muted); }
.member { display:flex; justify-content:space-between; gap:.5rem; padding:.4rem 0; border-bottom:1px solid var(--line); }
.member:last-child { border-bottom:0; }
.error { color:#f87171; }
.ok { color:#4ade80; }
</style>
</head>
<body>
<header>
  <a href="/parts9/">← ค้นหา</a>
  <strong>กลุ่มทดแทน</strong>
  <span class="meta">__USER__</span>
</header>
<main>
  <form id="loadForm" class="row">
    <div>
      <label for="bcode">รหัสสินค้า (BCODE)</label>
      <input id="bcode" name="bcode" value="__BCODE__" autocomplete="off" required/>
    </div>
    <div style="flex:0">
      <label>&nbsp;</label>
      <button class="primary" type="submit">โหลด</button>
    </div>
  </form>
  <p id="msg" class="meta"></p>
  <div id="panel"></div>
</main>
<script>
const API = "/parts9/api/substitutes";
const BY_BCODE = "/parts9/api/substitutes/by-bcode/";
function $(id){ return document.getElementById(id); }
function esc(s){ return String(s??"").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;"); }
function stockLine(m){
  const hq = m.hq_qtyoh2 != null ? m.hq_qtyoh2 : "—";
  const syp = m.syp_qtyoh2 != null ? m.syp_qtyoh2 : "—";
  const l1 = m.hq_l1 ? " · ไม่สั่งเพิ่ม" : "";
  return "HQ "+hq+" / SYP "+syp+l1;
}
async function loadSuggest(bcode){
  const r = await fetch(API+"/suggest/"+encodeURIComponent(bcode));
  if(!r.ok) return [];
  const d = await r.json();
  return d.suggestions || [];
}
async function loadByBcode(bcode){
  const r = await fetch(BY_BCODE+encodeURIComponent(bcode));
  if(!r.ok) throw new Error("โหลดไม่สำเร็จ");
  return r.json();
}
function render(data, suggestions){
  const bcode = ($("bcode").value||"").trim();
  const group = data.group;
  const peers = data.peers || [];
  const members = (group && group.members) || [];
  const confirmed = new Set(
    [...peers, ...members].map(m => String(m.bcode || "").trim()).filter(Boolean)
  );
  // Hide already-confirmed peers from แนะนำทดแทน (ยังไม่ยืนยัน).
  const pending = (suggestions || []).filter(s => !confirmed.has(String(s.bcode || "").trim()));
  let html = "";
  if(pending.length){
    html += "<div class='card'><h3 style='margin:.2rem 0'>แนะนำทดแทน (ยังไม่ยืนยัน)</h3>"
      + pending.map(s => {
          const evid = (s.evidence||"").trim()
            .replace(/PCODE↔PCODE=/gi, "แท้=แท้ ")
            .replace(/PCODE↔MCODE=/gi, "แท้=โรงงาน ")
            .replace(/MCODE↔MCODE=/gi, "โรงงาน=โรงงาน ")
            .replace(/MCODE↔PCODE=/gi, "โรงงาน=แท้ ")
            .replace(/\bPCODE=/gi, "แท้ ")
            .replace(/\bMCODE=/gi, "โรงงาน ")
            .replace(/\bCODE1=/gi, "รหัส ")
            .replace(/\bSIZE=/gi, "ขนาด ");
          return "<div class='member'><div><strong>"+esc(s.bcode)+"</strong> "
            +"<span class='badge'>"+esc(s.source_label||s.source||"")+"</span><div class='meta'>"
            +esc(s.descr||"")+(evid ? " · "+esc(evid) : "")+" · "+stockLine(s)+"</div></div>"
            +"<button type='button' data-promote='"+esc(s.bcode)+"'>เพิ่มเข้ากลุ่ม</button></div>";
        }).join("")
      +"</div>";
  }
  if(!group){
    html += "<div class='card'><p>ยังไม่มีกลุ่มทดแทนที่ยืนยันสำหรับ <strong>"+esc(bcode)+"</strong></p>"
      +"<div class='row'><div><label>ชื่อกลุ่ม (ถ้ามี)</label><input id='newName'/></div>"
      +"<div><label>หมายเหตุ</label><input id='newNote'/></div></div>"
      +"<div class='row'><div><label>สมาชิกเริ่มต้น (คั่นด้วย comma)</label>"
      +"<input id='newMembers' value='"+esc(bcode)+"'/></div></div>"
      +"<button class='primary' type='button' id='createBtn'>สร้างกลุ่ม</button></div>";
  } else {
    html += "<div class='card'><div class='meta'>group "+esc(group.group_id)+"</div>"
      +"<div class='row'><div><label>ชื่อ</label><input id='gName' value='"+esc(group.name||"")+"'/></div>"
      +"<div><label>หมายเหตุ</label><input id='gNote' value='"+esc(group.note||"")+"'/></div>"
      +"<div style='flex:0'><label>&nbsp;</label><button type='button' id='saveMeta'>บันทึก</button></div></div>"
      +"<h3>สมาชิก</h3>"
      + members.map(m => "<div class='member'><div><strong>"+esc(m.bcode)+"</strong> "
        +"<div class='meta'>"+esc(m.descr||"")+" · "+stockLine(m)+"</div></div>"
        +"<button type='button' data-remove='"+esc(m.bcode)+"'>ลบ</button></div>").join("")
      +"<div class='row' style='margin-top:.75rem'><div><label>เพิ่ม BCODE</label>"
      +"<input id='addBcode'/></div><div style='flex:0'><label>&nbsp;</label>"
      +"<button class='primary' type='button' id='addBtn'>เพิ่ม</button></div></div>"
      +"<p class='meta'><button type='button' id='delGroup' style='margin-top:.5rem'>ลบทั้งกลุ่ม</button></p></div>";
  }
  $("panel").innerHTML = html;
  const createBtn = $("createBtn");
  if(createBtn) createBtn.onclick = async () => {
    const members = ($("newMembers").value||"").split(/[,\\s]+/).filter(Boolean).map(b=>({bcode:b}));
    const r = await fetch(API+"/groups", {method:"POST", headers:{"Content-Type":"application/json"},
      body: JSON.stringify({name:$("newName").value||null, note:$("newNote").value||null, members})});
    const d = await r.json();
    if(!r.ok){ $("msg").innerHTML = "<span class='error'>"+esc(d.detail||d.error||"สร้างไม่สำเร็จ")+"</span>"; return; }
    $("msg").innerHTML = "<span class='ok'>สร้างกลุ่มแล้ว</span>";
    refresh();
  };
  const saveMeta = $("saveMeta");
  if(saveMeta) saveMeta.onclick = async () => {
    const r = await fetch(API+"/groups/"+encodeURIComponent(group.group_id), {method:"PATCH",
      headers:{"Content-Type":"application/json"},
      body: JSON.stringify({name:$("gName").value, note:$("gNote").value})});
    if(!r.ok){ const d=await r.json(); $("msg").innerHTML="<span class='error'>"+esc(d.detail||"บันทึกไม่สำเร็จ")+"</span>"; return; }
    $("msg").innerHTML = "<span class='ok'>บันทึกแล้ว</span>";
  };
  const addBtn = $("addBtn");
  if(addBtn) addBtn.onclick = async () => {
    const code = ($("addBcode").value||"").trim();
    if(!code) return;
    const r = await fetch(API+"/groups/"+encodeURIComponent(group.group_id)+"/members", {method:"POST",
      headers:{"Content-Type":"application/json"}, body: JSON.stringify({bcode:code})});
    const d = await r.json();
    if(!r.ok){ $("msg").innerHTML="<span class='error'>"+esc(d.detail||d.error||"เพิ่มไม่สำเร็จ")+"</span>"; return; }
    $("msg").innerHTML = "<span class='ok'>เพิ่ม "+esc(code)+" แล้ว</span>";
    refresh();
  };
  document.querySelectorAll("[data-remove]").forEach(btn => {
    btn.onclick = async () => {
      const code = btn.getAttribute("data-remove");
      const r = await fetch(API+"/groups/"+encodeURIComponent(group.group_id)+"/members/"+encodeURIComponent(code), {method:"DELETE"});
      if(!r.ok){ const d=await r.json(); $("msg").innerHTML="<span class='error'>"+esc(d.detail||"ลบไม่สำเร็จ")+"</span>"; return; }
      refresh();
    };
  });
  document.querySelectorAll("[data-promote]").forEach(btn => {
    btn.onclick = async () => {
      const peer = btn.getAttribute("data-promote");
      if(!group){
        const r = await fetch(API+"/groups", {method:"POST", headers:{"Content-Type":"application/json"},
          body: JSON.stringify({members:[{bcode:bcode},{bcode:peer}], note:"from suggestion"})});
        const d = await r.json();
        if(!r.ok){ $("msg").innerHTML="<span class='error'>"+esc(d.detail||"สร้างไม่สำเร็จ")+"</span>"; return; }
      } else {
        const r = await fetch(API+"/groups/"+encodeURIComponent(group.group_id)+"/members", {method:"POST",
          headers:{"Content-Type":"application/json"}, body: JSON.stringify({bcode:peer})});
        const d = await r.json();
        if(!r.ok){ $("msg").innerHTML="<span class='error'>"+esc(d.detail||"เพิ่มไม่สำเร็จ")+"</span>"; return; }
      }
      $("msg").innerHTML = "<span class='ok'>ยืนยัน "+esc(peer)+" เข้ากลุ่มแล้ว</span>";
      refresh();
    };
  });
  const delGroup = $("delGroup");
  if(delGroup) delGroup.onclick = async () => {
    if(!confirm("ลบทั้งกลุ่ม?")) return;
    const r = await fetch(API+"/groups/"+encodeURIComponent(group.group_id), {method:"DELETE"});
    if(!r.ok){ const d=await r.json(); $("msg").innerHTML="<span class='error'>"+esc(d.detail||"ลบไม่สำเร็จ")+"</span>"; return; }
    $("msg").innerHTML = "<span class='ok'>ลบกลุ่มแล้ว</span>";
    refresh();
  };
}
async function refresh(){
  const bcode = ($("bcode").value||"").trim();
  if(!bcode) return;
  $("msg").textContent = "กำลังโหลด…";
  try {
    const [data, suggestions] = await Promise.all([loadByBcode(bcode), loadSuggest(bcode)]);
    $("msg").textContent = "";
    render(data, suggestions);
  } catch(e) {
    $("msg").innerHTML = "<span class='error'>"+esc(e.message||e)+"</span>";
  }
}
$("loadForm").addEventListener("submit", (ev) => { ev.preventDefault(); refresh(); });
if(($("bcode").value||"").trim()) refresh();
</script>
</body>
</html>
"""


def substitutes_manage_page(*, user_name: str, bcode: str = "") -> str:
    return (
        _SUBS_MANAGE_HTML.replace("__USER__", user_name or "")
        .replace("__BCODE__", bcode or "")
    )
