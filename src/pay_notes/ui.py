from __future__ import annotations

import html as html_lib
import json
import re

from src.pay_notes.company_banks import (
    DEFAULT_PAY_BANK_KEY,
    VENDOR_PREFIX_7_PAY_BANK_KEY,
    list_company_pay_accounts,
)
from src.pay_notes.pay_confirm import embed_pay_confirm

APP = "pay-notes"
SESSION_COOKIE = "kcw_pay_notes"


def initials(name: str) -> str:
    who = (name or "operator").strip()
    if not who:
        return "OP"
    parts = [p for p in re.split(r"\s+", who) if p]
    if len(parts) >= 2 and parts[0][0].isascii() and parts[1][0].isascii():
        return (parts[0][0] + parts[1][0]).upper()
    if who[0].isascii():
        return who[:2].upper()
    return who[:2]


def page(
    *,
    user_name: str = "",
    site: str = "HQ",
    write_enabled: bool = False,
    ai_enabled: bool = False,
) -> str:
    who = (user_name or "operator").strip()
    site_u = (site or "HQ").upper()
    write_flag = "true" if write_enabled else "false"
    ai_flag = "true" if ai_enabled else "false"
    company_pay = list_company_pay_accounts()
    return (
        embed_pay_confirm(_HTML)
        .replace("__USER_JSON__", json.dumps(who, ensure_ascii=False))
        .replace("__USER__", html_lib.escape(who))
        .replace("__SITE__", site_u)
        .replace("__WRITE__", write_flag)
        .replace("__AI__", ai_flag)
        .replace("__INITIALS__", html_lib.escape(initials(who)))
        .replace("__COMPANY_PAY_JSON__", json.dumps(company_pay, ensure_ascii=False))
        .replace("__DEFAULT_PAY_BANK__", json.dumps(DEFAULT_PAY_BANK_KEY))
        .replace("__VENDOR_PREFIX_7_PAY_BANK__", json.dumps(VENDOR_PREFIX_7_PAY_BANK_KEY))
    )


_HTML = r"""<!doctype html>
<html lang="th" data-theme="light">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"/>
<meta name="color-scheme" content="light dark"/>
<meta name="theme-color" content="#f3f5f9" id="themeColor"/>
<title>ชำระเจ้าหนี้</title>
<script>
(function () {
  try {
    var t = localStorage.getItem("kcw.pay_notes.theme");
    if (t !== "light" && t !== "dark") t = "light";
    document.documentElement.setAttribute("data-theme", t);
  } catch (e) {}
})();
</script>
<link href="https://fonts.googleapis.com/css2?family=Prompt:wght@400;500;600;700&display=swap" rel="stylesheet"/>
<style>
:root {
  /* AP (ชำระเจ้าหนี้) brand accent — Header / Active Tab / primary buttons */
  --acc:#315C83; --acc-soft:#e6eef5; --on-acc:#fff;
  --ok:#15803d; --ok-bg:#dcfce7;
  --warn:#c2410c; --warn-bg:#ffedd5;
  --down:#dc2626; --down-bg:#fee2e2;
  --soon:#15803d; --soon-bg:#dcfce7;
  --proof:#a16207; --proof-bg:#fef3c7;
  --shadow:0 1px 2px rgba(16,24,40,.06), 0 4px 12px rgba(16,24,40,.04);
  --space-page-x:1.15rem;
  --space-page-b:2.5rem;
  --space-card:1rem;
  --space-stack:.85rem;
}
html[data-theme="dark"] {
  color-scheme: dark;
  --bg:#0c1014; --card:#161d26; --line:#2a3542; --text:#e8eef4; --muted:#8b9aab;
  --chip:#243040; --inset:#0a0e12; --acc-soft:#1e2f42;
  --ok-bg:#163024; --warn-bg:#3a2718; --down-bg:#3a1c1c; --soon-bg:#163024; --proof-bg:#3a3018;
  --shadow:none; --head:#0c1014;
}
html[data-theme="light"] {
  color-scheme: light;
  --bg:#f3f5f9; --card:#ffffff; --line:#e6eaf0; --text:#1b2430; --muted:#6b7c8f;
  --chip:#f3f5f8; --inset:#f7f9fc; --head:#ffffff;
}
* { box-sizing:border-box; }
body { margin:0; font-family:Prompt,sans-serif; background:var(--bg); color:var(--text); }
button, input, select, textarea { font:inherit; }
button { cursor:pointer; }
a { color:var(--acc); }
.hidden { display:none !important; }
header {
  position:sticky; top:0; z-index:5; background:var(--head);
  border-bottom:2px solid var(--acc); padding:.85rem var(--space-page-x) 0;
}
.topbar { display:flex; align-items:center; justify-content:space-between; gap:.75rem; }
h1 { margin:0; font-size:1.2rem; font-weight:700; letter-spacing:-.01em; color:var(--acc); }
.crumb { font-size:.78rem; color:var(--muted); margin-top:.15rem; }
.avatar {
  width:2.15rem; height:2.15rem; border-radius:50%; border:0;
  background:var(--acc-soft); color:var(--acc); font-weight:700; font-size:.78rem;
  flex:0 0 auto;
}
html[data-theme="dark"] .avatar { background:var(--acc-soft); color:#8eb0d0; }
.tabs-wrap {
  display:flex; flex-direction:column; gap:.35rem;
  margin-top:.7rem; width:100%;
}
.tabs {
  display:flex; gap:.5rem; width:100%;
  overflow-x:visible; scroll-snap-type:none;
}
.tabs::-webkit-scrollbar { display:none; }
.tabs button {
  appearance:none; background:none; border:0; border-bottom:2px solid transparent;
  color:var(--muted); padding:.45rem .5rem .7rem; font-weight:500; font-size:.95rem;
  flex:1 1 0; min-width:0; text-align:center; white-space:normal; line-height:1.25;
  display:flex; align-items:center; justify-content:center;
}
.tabs .t-short { display:none; }
.tabs button.on { color:var(--acc); font-weight:600; border-bottom-color:var(--acc); }
.tabs-tools {
  border-top:1px solid var(--line); padding-top:.2rem;
}
.tabs-tools button { font-size:.88rem; padding:.4rem .45rem .55rem; }
main { max-width:1120px; margin:0 auto; padding:var(--space-page-y) var(--space-page-x) var(--space-page-b); }
.panel { display:none; }
.panel.on { display:block; }
.panel-intro { margin:0 0 var(--space-stack); font-size:.82rem; color:var(--muted); line-height:1.4; }
.card {
  background:var(--card); border:1px solid var(--line); border-radius:.85rem;
  box-shadow:var(--shadow); padding:var(--space-card);
}
.card + .card, .kpis + .card, .card + .kpis { margin-top:var(--space-stack); }
.card-table { padding:0; overflow:hidden; }
.card-table .table-wrap th:first-child,
.card-table .table-wrap td:first-child { padding-left:var(--space-card); }
.card-table .table-wrap th:last-child,
.card-table .table-wrap td:last-child { padding-right:var(--space-card); }
.card-table .empty { padding:1.25rem var(--space-card); }
.toolbar { display:flex; gap:.55rem; flex-wrap:wrap; align-items:center; }
.grow { flex:1 1 16rem; min-width:12rem; }
.field {
  position:relative; display:flex; align-items:center; gap:.35rem;
  background:var(--card); border:1px solid var(--line); border-radius:.65rem;
  padding:.15rem .7rem; min-height:2.55rem; color:var(--muted);
}
.field input, .field select {
  border:0; background:transparent; color:var(--text); width:100%;
  padding:.4rem .15rem; outline:none; min-width:0;
}
.field .ico { flex:0 0 auto; display:flex; opacity:.7; }
.btn {
  display:inline-flex; align-items:center; justify-content:center; gap:.4rem;
  border:1px solid var(--line); background:var(--card); color:var(--text);
  border-radius:.65rem; padding:.5rem .9rem; min-height:2.55rem; font-weight:500;
  width:auto; white-space:nowrap;
}
.btn.primary { background:var(--acc); border-color:var(--acc); color:var(--on-acc); font-weight:600; }
.btn.ghost { background:var(--chip); }
.btn.soft { background:var(--acc-soft); border-color:transparent; color:var(--acc); }
.btn.sm { min-height:2.05rem; padding:.3rem .7rem; font-size:.82rem; border-radius:.5rem; }
.btn.outline { color:var(--acc); border-color:#a8c0d4; background:var(--card); }
.btn.danger {
  color:var(--down); border-color:#fecaca; background:var(--card);
}
.btn.danger:hover { background:var(--down-bg); }
.btn.block { width:100%; }
/* Gray only for disabled / secondary — clear clickable vs not */
.btn:disabled, .btn[disabled],
.pager button:disabled, .pager button[disabled] {
  background:var(--chip) !important; border-color:var(--line) !important;
  color:var(--muted) !important; cursor:not-allowed; opacity:1;
}
.edit-actions {
  display:flex; gap:.55rem; flex-wrap:wrap; margin-top:.85rem;
}
.edit-actions .btn { flex:1 1 10rem; }
.kpis { display:grid; gap:.65rem; grid-template-columns:repeat(4, 1fr); margin:.85rem 0; }
.kpi {
  display:flex; gap:.7rem; align-items:flex-start; text-align:left;
  border:1px solid var(--line); border-radius:.85rem; padding:.85rem .9rem;
  background:var(--card); box-shadow:var(--shadow); width:100%;
}
.kpi.on { outline:2px solid var(--acc); }
.kpi .mark {
  width:2.1rem; height:2.1rem; border-radius:.65rem; display:flex; align-items:center; justify-content:center; flex:0 0 auto;
}
.kpi b { display:block; font-size:.9rem; font-weight:600; }
.kpi span { display:block; font-size:.75rem; color:var(--muted); margin-top:.15rem; }
.kpi-all { background:var(--acc-soft); border-color:transparent; }
.kpi-all .mark { background:var(--acc-soft); color:var(--acc); }
.kpi-overdue { background:var(--down-bg); border-color:transparent; }
.kpi-overdue .mark { background:#fecaca; color:var(--down); }
.kpi-today { background:var(--warn-bg); border-color:transparent; }
.kpi-today .mark { background:#fed7aa; color:var(--warn); }
.kpi-soon { background:var(--soon-bg); border-color:transparent; }
.kpi-soon .mark { background:#bbf7d0; color:var(--soon); }
.table-wrap { overflow:auto; -webkit-overflow-scrolling:touch; }
.mob-cards { --card-pad:.65rem; }
table { width:100%; border-collapse:collapse; min-width:40rem; }
th, td { padding:.85rem .75rem; text-align:left; border-bottom:1px solid var(--line); font-size:.9rem; }
th { font-size:.75rem; color:var(--muted); font-weight:600; letter-spacing:.02em; }
th.sortable { cursor:pointer; user-select:none; white-space:nowrap; }
th.sortable:hover { color:var(--text); }
th.sortable:focus-visible { outline:2px solid var(--acc); outline-offset:-2px; }
th.sortable .sort-ico { display:inline-block; margin-left:.3rem; opacity:.35; font-size:.7rem; }
th.sortable.sorted { color:var(--text); }
th.sortable.sorted .sort-ico { opacity:1; }
td.num, th.num { text-align:right; font-variant-numeric:tabular-nums; }
.linkish {
  background:none; border:0; color:var(--acc); font-weight:600; padding:0; width:auto;
}
.badge {
  display:inline-flex; align-items:center; justify-content:center;
  border-radius:999px; padding:.18rem .65rem; font-size:.75rem; font-weight:600; white-space:nowrap;
}
.b-pending { background:var(--warn-bg); color:var(--warn); }
.b-overdue { background:var(--down-bg); color:var(--down); }
.b-paid { background:var(--ok-bg); color:var(--ok); }
.b-today { background:var(--warn-bg); color:var(--warn); }
.b-soon { background:var(--soon-bg); color:var(--soon); }
.b-wait { background:var(--proof-bg); color:var(--proof); }
.b-done { background:var(--ok-bg); color:var(--ok); }
.b-cheque { background:var(--soon-bg); color:var(--soon); }
.b-transfer { background:var(--chip); color:var(--muted); }
.note-reuse-badge {
  display:inline-flex; align-items:center; margin-left:.35rem;
  border-radius:999px; padding:.12rem .5rem; font-size:.68rem; font-weight:700;
  background:#fff3e0; color:#b45309; border:1px solid #f5c78a; vertical-align:middle;
}
.note-reuse-hint {
  margin:.65rem 0 0; padding:.55rem .7rem; border-radius:.55rem;
  background:#fff8eb; border:1px solid #f0d88a; color:#8a5a00; font-size:.84rem; line-height:1.45;
}
.note-kss-id { font-size:.78rem; color:var(--muted); margin-top:.2rem; }
.table-foot {
  display:flex; justify-content:space-between; align-items:center; gap:.75rem 1rem; flex-wrap:wrap;
  padding:.7rem var(--space-card) .8rem; font-size:.8rem; color:var(--muted);
  border-top:1px solid var(--line); min-height:2.75rem;
}
.table-foot-meta {
  flex:1 1 12rem; min-width:0; display:flex; align-items:center; gap:.65rem;
  flex-wrap:wrap; line-height:1.35;
}
.table-foot-nav {
  flex:0 0 auto; display:flex; align-items:center; gap:.55rem;
  flex-wrap:wrap; margin-left:auto;
}
.page-size {
  display:inline-flex; align-items:center; gap:.35rem;
  font-size:inherit; color:var(--muted); white-space:nowrap; margin:0;
}
.page-size-select { width:auto; padding:.25rem .4rem; min-height:2rem; }
.pager { display:flex; gap:.3rem; align-items:center; }
.pager button {
  min-width:2rem; height:2rem; padding:0 .45rem; border-radius:.45rem;
  border:1px solid var(--line); background:var(--card); color:var(--text);
}
.pager button.on { border-color:var(--acc); color:var(--acc); font-weight:700; }
.hint {
  display:flex; align-items:center; gap:.4rem; font-size:.8rem; color:var(--muted);
  margin:0; line-height:1.35;
}
.empty { text-align:center; color:var(--muted); padding:1.6rem .8rem; }
.err { color:var(--down); font-size:.85rem; margin:.35rem 0; }
.ok { color:var(--ok); font-size:.85rem; }
.row-actions { display:flex; gap:.4rem; justify-content:flex-end; flex-wrap:wrap; }
.step { display:flex; gap:.85rem; margin:0 0 1.15rem; }
.step-num {
  width:1.7rem; height:1.7rem; border-radius:50%; background:var(--acc); color:#fff;
  display:flex; align-items:center; justify-content:center; font-weight:700; font-size:.85rem; flex:0 0 auto; margin-top:.1rem;
}
.step-body { flex:1; min-width:0; }
.step h3 { margin:0 0 .55rem; font-size:.98rem; }
.step h3 .sub { font-weight:400; color:var(--muted); font-size:.82rem; }
.grid-3 { display:grid; grid-template-columns:repeat(3, 1fr); gap:.65rem; }
.bank-editor { margin-top:.45rem; }
.bank-actions { display:flex; flex-wrap:wrap; gap:.4rem; margin-top:.4rem; }
.bank-form { margin-top:.5rem; padding:.65rem; border:1px solid var(--line); border-radius:10px; background:var(--card); }
.bank-form h4 { margin:0 0 .45rem; font-size:.88rem; }
.grid-2 { display:grid; grid-template-columns:1fr 1fr; gap:.65rem; }
label.lbl { display:block; font-size:.78rem; color:var(--muted); margin:0 0 .25rem; }
.inp, .area {
  width:100%; border:1px solid var(--line); background:var(--inset); color:var(--text);
  border-radius:.55rem; padding:.5rem .65rem; outline:none;
}
.area { min-height:4rem; resize:vertical; }
.combo { position:relative; }
.combo-list {
  position:absolute; left:0; right:0; top:calc(100% + 4px); z-index:6;
  background:var(--card); border:1px solid var(--line); border-radius:.55rem;
  box-shadow:var(--shadow); max-height:16rem; overflow:auto;
}
.combo-list button {
  display:block; width:100%; text-align:left; border:0; background:none;
  padding:.55rem .75rem; color:var(--text);
}
.combo-list button:hover { background:var(--acc-soft); }
.picked {
  margin-top:.45rem; display:inline-flex; align-items:center; gap:.4rem;
  background:var(--acc-soft); color:var(--acc); border-radius:999px; padding:.2rem .7rem; font-size:.82rem; font-weight:600;
}
.bill-head, .bill-foot {
  display:flex; justify-content:space-between; align-items:center; gap:.5rem; flex-wrap:wrap;
  font-size:.82rem; color:var(--muted); margin-bottom:.4rem;
}
.bill-foot { margin:0; padding:.55rem .75rem; background:var(--chip); border-radius:0 0 .55rem .55rem; }
.seg { display:inline-flex; background:var(--chip); border-radius:.5rem; padding:.15rem; gap:.15rem; }
.seg button {
  border:0; background:transparent; color:var(--muted); border-radius:.4rem;
  padding:.35rem .7rem; width:auto; font-weight:500;
}
.seg button.on { background:var(--acc); color:#fff; font-weight:600; }
.disc-layout { display:grid; grid-template-columns:1.1fr .9fr; gap:1rem; align-items:start; }
.disc-sum {
  background:var(--inset); border-radius:.65rem; padding:.7rem .85rem;
}
.pay-line { display:flex; justify-content:space-between; gap:.5rem; margin:.2rem 0; font-size:.9rem; }
.pay-net { margin-top:.35rem; padding-top:.4rem; border-top:1px solid var(--line); font-weight:700; }
.drop {
  border:1.5px dashed var(--line); border-radius:.75rem; padding:1.4rem 1rem; text-align:center;
  background:var(--inset); color:var(--muted); cursor:pointer;
}
.drop.drag { border-color:var(--acc); background:var(--acc-soft); color:var(--acc); }
.thumbs { display:flex; gap:.4rem; flex-wrap:wrap; margin-top:.5rem; }
.thumbs img { width:72px; height:72px; object-fit:cover; border-radius:.4rem; border:1px solid var(--line); }
.thumb-item { position:relative; display:inline-flex; }
.thumb-item .thumb-del {
  position:absolute; top:-.3rem; right:-.3rem; width:1.35rem; height:1.35rem; padding:0;
  border-radius:999px; border:1px solid var(--line); background:var(--card); color:var(--down, #b91c1c);
  font-size:.7rem; line-height:1; cursor:pointer; display:inline-flex; align-items:center; justify-content:center;
}
.thumb-item .thumb-del:disabled { opacity:.35; cursor:not-allowed; color:var(--muted); }
.file-chip {
  display:inline-flex; align-items:center; gap:.3rem; padding:.35rem .55rem;
  border:1px solid var(--line); border-radius:.45rem; font-size:.78rem; background:var(--card);
}
.create-head { display:flex; justify-content:space-between; align-items:flex-start; gap:.75rem; margin-bottom:1rem; }
.create-head h2 { margin:.1rem 0 0; font-size:1.15rem; }
.create-mode { display:inline-flex; background:var(--chip); border-radius:.55rem; padding:.15rem; gap:.15rem; margin-bottom:.75rem; }
.create-mode button {
  border:0; background:transparent; color:var(--muted); border-radius:.4rem;
  padding:.4rem .85rem; width:auto; font-weight:500; font-size:.82rem;
}
.create-mode button.on { background:var(--acc); color:#fff; font-weight:600; }
.wizard-nav {
  display:flex; justify-content:space-between; align-items:center; gap:.5rem;
  margin-bottom:1rem; padding:.55rem .75rem; background:var(--inset); border-radius:.55rem;
}
.wizard-nav .muted { font-size:.82rem; }
.wizard-hidden { display:none !important; }
.ai-panel {
  margin:.65rem 0; padding:.65rem .75rem; border-radius:.55rem; border:1px solid var(--line);
  background:var(--inset); font-size:.84rem;
}
.ai-ok { color:var(--ok, #0a7); border-color:rgba(0,160,100,.25); background:rgba(0,160,100,.06); }
.ai-warn { color:var(--warn, #b45309); border-color:rgba(180,83,9,.25); background:rgba(180,83,9,.06); }
.ai-warn label { display:flex; align-items:flex-start; gap:.45rem; cursor:pointer; font-size:.84rem; }
.ai-line-table { width:100%; border-collapse:collapse; font-size:.8rem; margin-top:.45rem; }
.ai-line-table th, .ai-line-table td { padding:.35rem .4rem; border-bottom:1px solid var(--line); text-align:left; }
.ai-line-table .num { text-align:right; }
.dlg {
  border:0; border-radius:.9rem; background:var(--card); color:var(--text);
  padding:0; max-width:40rem; width:calc(100% - 2rem);
  max-height:min(92dvh, 46rem); overflow:auto; box-shadow:0 16px 40px rgba(16,24,40,.18);
}
#dlgDetail[open] {
  max-width:min(58rem, calc(100% - 2rem));
  max-height:min(94dvh, 54rem);
  display:flex; flex-direction:column; overflow:hidden;
}
#dlgDetail .dlg-body { overflow:auto; flex:1 1 auto; min-height:0; }
#dlgDetail .dlg-head, #dlgDetail .dlg-foot { flex:0 0 auto; }
dialog.dlg:not([open]) { display:none !important; }
.det-bills { min-width:28rem; }
.det-bills .bill-row td { font-weight:600; }
.det-sum {
  background:var(--inset); border-radius:.65rem; padding:.7rem .85rem; margin-top:.55rem;
}
#printSheet { display:none; }
.dlg::backdrop { background:rgba(15,23,42,.45); }
.dlg-head {
  display:flex; justify-content:space-between; align-items:center;
  padding:1rem 1.1rem .4rem;
}
.dlg-head h2 { margin:0; font-size:1.05rem; }
.dlg-x { border:0; background:none; color:var(--muted); font-size:1.2rem; width:auto; padding:.2rem .4rem; }
.dlg-body { padding:.4rem 1.1rem 1.1rem; }
.dlg-foot {
  display:flex; justify-content:flex-end; gap:.45rem; padding:0 1.1rem 1.1rem;
}
.dlg-foot .btn.foot-left { margin-right:auto; }
.sum-box {
  display:grid; grid-template-columns:1fr 1fr; gap:.35rem 1.2rem;
  background:var(--acc-soft); border-radius:.7rem; padding:.85rem .95rem; margin:.4rem 0 1rem;
  font-size:.88rem;
}
.sum-box .k { color:var(--muted); font-size:.75rem; }
.sum-box .v { margin-top:.1rem; }
#payBankLine { white-space:pre-line; }
.sum-box .net .k, .sum-box .net .v { font-weight:700; }
.sum-box .net .v { color:var(--acc); }
.methods { display:grid; grid-template-columns:repeat(3, 1fr); gap:.45rem; margin:.25rem 0 .75rem; }
.methods-2 { grid-template-columns:repeat(2, 1fr); max-width:22rem; }
.grid-3 .methods-2 { max-width:none; }
.method {
  border:1px solid var(--line); background:var(--card); border-radius:.65rem;
  padding:.65rem .4rem; color:var(--muted); display:flex; flex-direction:column; align-items:center; gap:.25rem;
}
.method.on { border-color:var(--acc); color:var(--acc); background:var(--acc-soft); font-weight:600; }
.date-hint { font-size:.72rem; color:var(--muted); margin:.1rem 0 .35rem; }
.remark {
  margin:.4rem 0 0; padding:.45rem .55rem; border-radius:.45rem;
  border:1px dashed var(--line); background:var(--inset); font-size:.88rem; white-space:pre-wrap;
}
.remark-form .remark-ap {
  display:flex; align-items:center; min-height:2.4rem; padding:.45rem .65rem;
  background:var(--inset); border:1px solid var(--line); border-radius:.45rem; font-weight:600;
}
.remark-form .remark-extra-wrap { margin-top:.45rem; }
.remark-form .remark-extra-wrap.hidden { display:none; }
.remark-preview { margin-top:.35rem; font-style:italic; }
input[type="date"] { min-height:2.4rem; cursor:pointer; }
.sec-title { display:flex; justify-content:space-between; align-items:baseline; gap:.5rem; margin-bottom:.7rem; }
.sec-title h2 { margin:0; font-size:1.05rem; }
.muted { color:var(--muted); font-size:.82rem; }
.toggle { display:flex; align-items:center; gap:.35rem; font-size:.82rem; color:var(--muted); }
@media (max-width: 834px) {
  .tabs-wrap { margin-top:.6rem; gap:.3rem; }
  .tabs-flow {
    display:grid; grid-template-columns:repeat(4, minmax(0, 1fr)); gap:.35rem;
    overflow-x:visible; scroll-snap-type:none;
  }
  .tabs-tools {
    display:grid; grid-template-columns:1fr 1fr; gap:.35rem;
    border-top:0; padding-top:0;
  }
  .tabs button {
    flex:unset; min-width:0; text-align:center; white-space:normal;
    font-size:.78rem; line-height:1.2; padding:.5rem .3rem;
    border-bottom:0; border-radius:.55rem; background:var(--chip);
    min-height:2.35rem; display:flex; align-items:center; justify-content:center;
  }
  .tabs button.on {
    background:var(--acc-soft); color:var(--acc); font-weight:600;
    box-shadow:inset 0 0 0 1px rgba(47,107,255,.25);
  }
  .tabs-tools button { font-size:.76rem; min-height:2.1rem; }
  .tabs .t-full { display:none; }
  .tabs .t-short { display:inline; }
}
@media (min-width: 835px) and (max-width: 1399px) {
  .tabs-wrap { margin-top:.6rem; gap:.3rem; }
  .tabs {
    display:flex; gap:.4rem;
    overflow-x:visible; scroll-snap-type:none;
  }
  .tabs button {
    flex:1 1 0; min-width:0; text-align:center; white-space:normal;
    font-size:.8rem; line-height:1.2; padding:.48rem .35rem;
    border-bottom:0; border-radius:.55rem; background:var(--chip);
    min-height:2.35rem; display:flex; align-items:center; justify-content:center;
  }
  .tabs button.on {
    background:var(--acc-soft); color:var(--acc); font-weight:600;
    box-shadow:inset 0 0 0 1px rgba(47,107,255,.25);
  }
  .tabs-tools { border-top:0; padding-top:0; }
  .tabs .t-full { display:none; }
  .tabs .t-short { display:inline; }
}
@media (min-width: 1000px) and (max-width: 1399px) {
  .tabs button { font-size:.84rem; padding:.5rem .45rem; }
  .tabs-tools button { font-size:.82rem; }
  .tabs .t-full { display:inline; }
  .tabs .t-short { display:none; }
}
@media (max-width: 900px) {
  :root { --space-page-x:.85rem; --space-page-y:1rem; --space-page-b:2rem; --space-card:.9rem; --space-stack:.7rem; }
  .kpis, .grid-3, .disc-layout, .sum-box { grid-template-columns:1fr 1fr; }
  header { padding:.75rem var(--space-page-x) 0; }
}
@media (max-width: 640px) {
  :root { --space-page-x:.55rem; --space-page-y:.55rem; --space-page-b:calc(1.25rem + env(safe-area-inset-bottom)); --space-card:.6rem; --space-stack:.45rem; }
  body { padding: env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left); }
  header {
    padding:.5rem var(--space-page-x) 0;
    padding-top:max(.5rem, env(safe-area-inset-top));
  }
  h1 { font-size:1rem; line-height:1.2; }
  #pageCrumb {
    display:-webkit-box; -webkit-line-clamp:1; -webkit-box-orient:vertical;
    overflow:hidden; line-height:1.3; max-height:1.3em; font-size:.72rem;
  }
  .tabs-wrap { gap:.25rem; margin-top:.45rem; }
  .tabs { gap:.25rem; }
  .tabs button { font-size:.72rem; padding:.42rem .2rem; min-height:2.05rem; border-radius:.5rem; }
  .tabs-tools button { min-height:1.95rem; font-size:.7rem; }
  .panel-intro { margin:0 0 .35rem; font-size:.74rem; line-height:1.35; }
  .card { padding:.55rem .6rem; border-radius:.65rem; }
  .card.card-table { padding:0; }
  .card + .picked { margin:.35rem 0 var(--space-stack); }
  .card + .card, .kpis + .card, .card + .kpis { margin-top:.45rem; }
  .card.toolbar { padding:.4rem .5rem; }
  .field {
    min-height:2rem; padding:0 .45rem; border-radius:.5rem; gap:.25rem;
  }
  .field input, .field select {
    padding:.2rem .1rem; font-size:.84rem; line-height:1.25;
  }
  .field .ico svg { width:14px; height:14px; }
  .inp, .area, select.inp {
    padding:.32rem .5rem; font-size:.84rem; line-height:1.25;
    min-height:2rem; border-radius:.5rem;
  }
  .area { min-height:2.6rem; }
  input[type="date"] { min-height:2rem; }
  label.lbl { font-size:.72rem; margin:0 0 .12rem; }
  .toolbar {
    flex-direction:row; flex-wrap:wrap; align-items:center; gap:.35rem;
  }
  .toolbar .field.grow, .toolbar .combo.grow {
    flex:1 1 100%; width:100%; min-width:0;
  }
  .toolbar .field:not(.grow) {
    flex:1 1 7.5rem; width:auto; min-width:0;
  }
  .toolbar .btn {
    flex:0 0 auto; width:auto; min-height:2rem;
    padding:.28rem .55rem; font-size:.76rem; justify-content:center;
  }
  .toolbar .field[style*="min-width"] {
    min-width:0 !important; width:auto; flex:1 1 7.5rem;
  }
  .toolbar .field:not(.grow) input[type="date"],
  .toolbar .field:not(.grow) select {
    flex:1 1 5.5rem; min-width:0;
  }
  .combo-list button { padding:.4rem .55rem; font-size:.84rem; }
  .step { gap:.4rem; margin:0 0 .65rem; }
  .step-num { width:1.45rem; height:1.45rem; font-size:.78rem; margin-top:.05rem; }
  .step h3 { margin:0 0 .3rem; font-size:.9rem; }
  .step h3 .sub { font-size:.76rem; }
  .create-head { margin-bottom:.45rem; gap:.45rem; }
  .create-head h2 { font-size:1rem; }
  .grid-3, .grid-2, .disc-layout, .sum-box, .methods { grid-template-columns:1fr; gap:.4rem; }
  .methods.methods-2 { grid-template-columns:1fr 1fr; max-width:none; }
  .kpis { grid-template-columns:1fr 1fr; gap:.35rem; margin:.4rem 0; }
  .kpi { padding:.4rem .5rem; gap:.4rem; border-radius:.6rem; }
  .kpi .mark { width:1.55rem; height:1.55rem; border-radius:.45rem; font-size:.72rem; }
  .kpi b { font-size:.78rem; }
  .kpi span { font-size:.66rem; margin-top:.08rem; }
  .btn { min-height:2.25rem; padding:.38rem .7rem; font-size:.84rem; }
  .btn.sm { min-height:2rem; padding:.28rem .55rem; font-size:.78rem; }
  .btn.block, .row-actions .btn, .dlg-foot .btn { min-height:2.45rem; }
  .row-actions { flex-direction:column; align-items:stretch; width:100%; }
  .row-actions .btn { width:100%; justify-content:center; }
  .create-head { flex-direction:column; }
  .create-head .btn { align-self:flex-start; }
  .seg { display:flex; width:100%; }
  .seg button { flex:1; padding:.35rem .3rem; font-size:.74rem; min-height:2rem; }
  .bill-head, .bill-foot { flex-direction:column; align-items:flex-start; gap:.25rem; margin-bottom:.3rem; }
  .bill-foot { padding:.4rem .55rem; }
  .date-hint { font-size:.68rem; margin:.05rem 0 .2rem; }
  .drop { padding:.75rem .55rem; border-radius:.6rem; }
  .drop > div:first-child { font-size:1.1rem !important; margin-bottom:.1rem !important; }
  .picked { margin-top:.3rem; padding:.15rem .55rem; font-size:.76rem; }
  .table-foot { flex-direction:column; align-items:stretch; gap:.5rem; padding:.5rem var(--space-card) .65rem; font-size:.74rem; min-height:0; }
  .table-foot-meta { flex:unset; justify-content:center; text-align:center; }
  .table-foot-nav { margin-left:0; justify-content:center; }
  .pager { justify-content:center; flex-wrap:wrap; }
  .pager button { min-width:2.1rem; height:2.1rem; }
  .dlg {
    width:100%; max-width:none; margin:0;
    max-height:100dvh; border-radius:1rem 1rem 0 0;
    align-self:flex-end;
  }
  .dlg-foot { flex-direction:column-reverse; }
  .dlg-foot .btn { width:100%; justify-content:center; }
  .dlg-foot .btn.foot-left { margin-right:0; }
  .sec-title { flex-direction:column; align-items:flex-start; gap:.2rem; margin-bottom:.45rem; }
  .sec-title h2 { font-size:.95rem; }
  .sec-title .toolbar { width:100%; }
  .mob-cards table { min-width:0; }
  .mob-cards thead { display:none; }
  .mob-cards tbody tr {
    display:block; border:1px solid var(--line); border-radius:.65rem;
    margin-bottom:.5rem; padding:var(--card-pad) .6rem; background:var(--inset);
    box-shadow:var(--shadow);
  }
  .mob-cards tbody tr:last-child { margin-bottom:0; }
  .mob-cards tbody td {
    display:flex; justify-content:space-between; align-items:flex-start;
    gap:.55rem; padding:.3rem 0; border:0; font-size:.84rem;
  }
  .mob-cards tbody td::before {
    content:attr(data-label); color:var(--muted); font-size:.7rem;
    font-weight:600; flex:0 0 38%; line-height:1.3;
  }
  .mob-cards tbody td[data-label=""]::before,
  .mob-cards tbody td.td-actions::before { display:none; }
  .mob-cards tbody td.td-actions {
    display:block; padding-top:.4rem; margin-top:.25rem;
    border-top:1px solid var(--line);
  }
  .mob-cards tbody td.num { text-align:right; }
  .mob-cards tbody td.num .linkish { margin-left:auto; }
  .mob-cards tbody td:has(input[type=checkbox]) {
    justify-content:flex-start; align-items:center; gap:.5rem;
  }
  .mob-cards tbody td:has(input[type=checkbox])::before {
    content:'เลือก'; display:block;
  }
  .mob-cards .empty, .mob-cards .err { display:block; padding:.75rem; }
  dialog.dlg { margin:auto 0 0; }
}
@media (max-width: 380px) {
  .kpis { grid-template-columns:1fr; }
  .tabs button { font-size:.68rem; }
}
@media print {
  @page { size: A4 portrait; margin: 10mm 9mm; }
  html, body { background:#fff !important; }
  body > *:not(#printSheet) { display:none !important; }
  #printSheet {
    display:block !important; position:static; width:100%;
    color:#111; background:#fff; font-family: "Prompt", "TH Sarabun New", sans-serif;
    -webkit-print-color-adjust: exact; print-color-adjust: exact;
  }
}
.pv { font-size:11pt; color:#111; }
.pv-top { display:flex; justify-content:space-between; align-items:flex-start; gap:12px; }
.pv-logo {
  font-weight:800; font-size:28pt; color:#c41e3a; letter-spacing:-.03em; line-height:1;
  font-family: Impact, "Arial Black", Prompt, sans-serif;
}
.pv-co { font-size:9.5pt; line-height:1.35; }
.pv-co-name { font-weight:700; font-size:12pt; margin:.15rem 0 .1rem; }
.pv-title-wrap { text-align:right; min-width:14rem; }
.pv-title {
  display:inline-block; background:#f5d76e; font-weight:800; font-size:13pt;
  padding:.28rem .7rem; border:1px solid #111; letter-spacing:.01em;
}
.pv-month { margin-top:.45rem; font-size:10.5pt; }
.pv-meta {
  display:grid; grid-template-columns:1fr 1fr; gap:.2rem 1.2rem;
  margin:.7rem 0 .5rem; font-size:11pt; border-top:1px solid #111; padding-top:.45rem;
}
.pv-meta .span2 { grid-column:1 / -1; }
.pv-table { width:100%; border-collapse:collapse; margin-top:.15rem; font-size:10pt; }
.pv-table th, .pv-table td { border:1px solid #111; padding:.22rem .35rem; vertical-align:top; }
.pv-table th { font-weight:700; text-align:center; background:#f7f7f7; font-size:9.5pt; }
.pv-table .num { text-align:right; font-variant-numeric:tabular-nums; }
.pv-table .item { font-size:9pt; }
.pv-table .bill td { font-weight:600; background:#f3f3f3; }
.pv-foot { display:flex; justify-content:space-between; gap:1rem; margin-top:.55rem; align-items:flex-start; }
.pv-words { flex:1; font-size:10.5pt; padding-top:.35rem; }
.pv-tot { min-width:16rem; font-size:11pt; }
.pv-tot .row { display:flex; justify-content:space-between; gap:1rem; padding:.12rem 0; }
.pv-tot .n { font-variant-numeric:tabular-nums; }
.pv-tot .pv-net { font-weight:800; border-top:1px solid #111; margin-top:.12rem; padding-top:.28rem; }
.pv-tot .pv-net .n { color:#c41e3a; }
.pv-pay { margin-top:.7rem; display:flex; justify-content:space-between; gap:1rem; align-items:flex-start; }
.pv-checks { font-size:11pt; }
.pv-amt-red { color:#c41e3a; font-weight:800; font-size:13pt; font-variant-numeric:tabular-nums; }
.pv-paytbl { border-collapse:collapse; font-size:10pt; min-width:22rem; }
.pv-paytbl th, .pv-paytbl td { border:1px solid #111; padding:.2rem .4rem; vertical-align:top; }
.pv-paytbl td.pv-bank { white-space:pre-line; }
.pv-sign { display:flex; justify-content:space-between; margin-top:1.6rem; font-size:10.5pt; }
.pv-sign .col { width:48%; }
.pv-sign .line { border-bottom:1px dotted #333; min-height:1.6rem; margin:.15rem 0 .35rem; }
/* Billing note only — same three-box footer as the full tax invoice, without signature images. */
.pv-sign3 {
  display:grid; grid-template-columns:1fr 1fr 1fr; gap:16px;
  margin-top:28px; font-size:12px;
  break-inside:avoid; page-break-inside:avoid;
}
.pv-sign3 section { min-width:0; }
.pv-sign3 h3 { margin:0 0 4px; font-size:12px; font-weight:700; text-align:center; line-height:1.35; }
.pv-sign3 .hand { min-height:36px; height:52px; }
.pv-sign3 .sig-fields {
  display:grid; grid-template-columns:max-content minmax(0, 1fr);
  column-gap:12px; row-gap:7px; align-items:end;
}
.pv-sign3 .sig-fields > span:nth-child(odd) { color:#344054; font-weight:650; white-space:nowrap; }
.pv-sign3 .sig-fields .line { border-bottom:1px solid #111; min-height:1.15rem; }
/*__PAY_CONFIRM_CSS__*/
</style>
</head>
<body>
<header>
  <div class="topbar">
    <div>
      <h1 id="pageTitle">ชำระเจ้าหนี้ · __SITE__</h1>
      <div class="crumb" id="pageCrumb">__USER__ · HQ only</div>
    </div>
    <button type="button" class="avatar" id="themeBtn" title="สลับธีม" aria-label="สลับธีม">__INITIALS__</button>
  </div>
  <div class="tabs-wrap">
    <nav class="tabs tabs-flow" aria-label="ขั้นตอนงาน">
      <button type="button" id="tabCreate" class="on"><span class="t-full">1. สร้าง</span><span class="t-short">1. สร้าง</span></button>
      <button type="button" id="tabPending"><span class="t-full">2. รอชำระ</span><span class="t-short">2. รอจ่าย</span></button>
      <button type="button" id="tabAwaitProof"><span class="t-full">3. รอแนบหลักฐาน</span><span class="t-short">3. หลักฐาน</span></button>
      <button type="button" id="tabVoucher"><span class="t-full">4. ใบสำคัญจ่าย</span><span class="t-short">4. สำคัญจ่าย</span></button>
    </nav>
    <nav class="tabs tabs-tools" aria-label="เมนูเสริม">
      <button type="button" id="tabCashBuy"><span class="t-full">จ่ายบิลซื้อสด</span><span class="t-short">จ่ายซื้อสด</span></button>
      <button type="button" id="tabByAp"><span class="t-full">ค้นหาตามเจ้าหนี้</span><span class="t-short">ค้นหาเจ้าหนี้</span></button>
    </nav>
  </div>
</header>
<main>
  <section id="panelCreate" class="panel on">
    <div class="card">
      <div class="create-head">
        <div>
          <div class="crumb muted">ขั้นที่ 1 · สร้างใบวางบิล</div>
          <h2>สร้างใบวางบิล · __SITE__</h2>
        </div>
      </div>

      <div class="create-mode" id="createModeToggle">
        <button type="button" data-mode="manual" class="on" id="btnModeManual">กรอกเอง</button>
        <button type="button" data-mode="assist" id="btnModeAssist">ช่วยอ่านเอกสาร</button>
      </div>
      <div class="wizard-nav hidden" id="wizardNav">
        <span class="muted" id="wizardProgress">ขั้น 1/5</span>
        <div style="display:flex;gap:.4rem">
          <button type="button" class="btn sm ghost" id="btnWizardBack">ย้อนกลับ</button>
          <button type="button" class="btn sm primary" id="btnWizardNext">ถัดไป</button>
        </div>
      </div>

        <div class="step wizard-block" data-assist-step="1" id="wizardStepVendor">
          <div class="step-num">1</div>
          <div class="step-body">
            <h3>เลือกเจ้าหนี้</h3>
            <div class="combo">
              <div class="field">
                <span class="ico"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.2-3.2"/></svg></span>
                <input id="vendorQ" placeholder="ค้นหา รหัส / ชื่อเจ้าหนี้" autocomplete="off"/>
              </div>
              <div id="vendorResults" class="combo-list hidden"></div>
            </div>
            <div id="pickedVendor" class="picked hidden"></div>
          </div>
        </div>

        <div class="step wizard-block hidden" data-assist-step="2" id="wizardScanBlock">
          <div class="step-num">2</div>
          <div class="step-body">
            <h3>สแกนเอกสารจากเจ้าหนี้</h3>
            <p class="date-hint">อ่านเลขบิลและยอดจากใบวางบิล/statement · หลายหน้าจะอ่านทีละหน้าแล้วรวมรายการ · ไฟล์นี้จะเป็นเอกสารอ้างอิงและอัปโหลดอัตโนมัติเมื่อบันทึก · กด × เพื่อเอาหน้าที่ดึงผิดออก</p>
            <div class="drop" id="dropScan" tabindex="0">
              <div style="font-size:1.4rem;margin-bottom:.25rem">📄</div>
              <div>คลิกหรือลากเอกสารมาวางที่นี่</div>
              <div class="date-hint">JPG, PNG, PDF (ไม่เกิน 10 MB) · สูงสุด 5 ไฟล์</div>
            </div>
            <input id="scanFiles" class="hidden" type="file" accept="image/jpeg,image/png,image/jpg,application/pdf" multiple/>
            <div class="thumbs" id="scanThumbs"></div>
            <div id="scanStatus" class="muted" style="margin-top:.45rem"></div>
            <button type="button" class="btn sm ghost hidden" id="btnScanSkip" style="margin-top:.45rem">ข้ามไปเลือกบิลเอง</button>
          </div>
        </div>

        <div class="step wizard-block" data-assist-step="5" id="wizardStepDetails">
          <div class="step-num">2</div>
          <div class="step-body">
            <h3>ข้อมูลใบวางบิล</h3>
            <div class="grid-3">
              <div>
                <label class="lbl" for="noteno">เลขที่ใบวางบิล</label>
                <input class="inp" id="noteno" maxlength="15" placeholder="สูงสุด 15 ตัวอักษร"/>
              </div>
              <div>
                <label class="lbl" for="dueDate">วันครบกำหนดชำระ</label>
                <input class="inp date-ce" id="dueDate" type="date" lang="en" inputmode="none"/>
              </div>
              <div>
                <label class="lbl" for="bankSelect">บัญชีธนาคารปลายทาง</label>
                <select class="inp" id="bankSelect"><option value="">— เลือกบัญชี —</option></select>
              </div>
            </div>
            <p class="date-hint">แตะวันที่เพื่อเปิดปฏิทิน · ใช้ปี ค.ศ. เช่น 2026</p>
            <div style="margin:.55rem 0 .15rem">
              <label class="lbl">วิธีชำระ</label>
              <div class="methods methods-2" role="group" aria-label="วิธีชำระ">
                <button type="button" class="method on" id="notePayTransfer" data-pay-method="transfer">🏦<span>โอนเงิน</span></button>
                <button type="button" class="method" id="notePayCheque" data-pay-method="cheque">✎<span>เช็ค</span></button>
              </div>
              <p class="date-hint">บางเจ้าหนี้รับเฉพาะเช็ค ไม่ให้โอน</p>
            </div>
            <div class="bank-editor" id="createBankEditor">
              <div class="bank-actions">
                <button type="button" class="btn sm ghost" id="btnAddBank">เพิ่มบัญชี</button>
                <button type="button" class="btn sm ghost" id="btnEditBank" disabled>แก้ไขบัญชีที่เลือก</button>
              </div>
              <div class="bank-form hidden" id="createBankForm">
                <h4 id="createBankFormTitle">เพิ่มบัญชี</h4>
                <div class="grid-3">
                  <div><label class="lbl" for="newBankName">ธนาคาร</label><input class="inp" id="newBankName" placeholder="เช่น กสิกรไทย"/></div>
                  <div><label class="lbl" for="newAcctName">ชื่อบัญชี</label><input class="inp" id="newAcctName"/></div>
                  <div><label class="lbl" for="newAcctNo">เลขบัญชี</label><input class="inp" id="newAcctNo"/></div>
                  <div><label class="lbl" for="newBankBranch">สาขา</label><input class="inp" id="newBankBranch"/></div>
                  <div>
                    <label class="lbl" for="newAcctType">ประเภทบัญชี</label>
                    <select class="inp" id="newAcctType">
                      <option value="SAVINGS">ออมทรัพย์</option>
                      <option value="CHECKING">กระแสรายวัน</option>
                      <option value="OTHER">อื่นๆ</option>
                    </select>
                  </div>
                  <label class="toggle" style="align-self:end">
                    <input type="checkbox" id="newBankDefault"/>
                    ตั้งเป็นค่าเริ่มต้น
                  </label>
                </div>
                <p class="date-hint">เช่น กสิกรไทย, ไทยพาณิชย์, กรุงไทย, กรุงเทพ, กรุงศรีอยุธยา, ออมสิน</p>
                <div class="bank-actions">
                  <button type="button" class="btn sm" id="btnSaveBank">บันทึกบัญชี</button>
                  <button type="button" class="btn sm ghost" id="btnCancelBank">ยกเลิก</button>
                </div>
              </div>
            </div>
            <div class="remark-form" id="noteRemarkWrap" style="margin-top:.65rem">
              <label class="lbl">หมายเหตุ (optional)</label>
              <div class="grid-2" style="margin-bottom:.35rem">
                <div>
                  <label class="lbl muted">รหัสเจ้าหนี้</label>
                  <div class="remark-ap" id="noteRemarkAp">—</div>
                </div>
                <div>
                  <label class="lbl" for="noteBillMonth">บิลเดือน</label>
                  <input class="inp" id="noteBillMonth" type="month"/>
                </div>
              </div>
              <label class="toggle" style="margin:.15rem 0 .35rem">
                <input type="checkbox" id="noteRemarkExtraToggle"/>
                เพิ่มหมายเหตุเพิ่มเติม
              </label>
              <div class="remark-extra-wrap hidden" id="noteRemarkExtraWrap">
                <textarea class="area" id="noteRemarkExtra" maxlength="200" rows="2" placeholder="เช่น รอใบลดหนี้ / นัดโอนวันศุกร์"></textarea>
              </div>
              <p class="date-hint remark-preview" id="noteRemarkPreview">เก็บในระบบชำระเจ้าหนี้เท่านั้น · ไม่เขียนลง KSS</p>
            </div>
            <div style="margin-top:.65rem" id="noteKbizWrap">
              <label class="lbl" for="kbizDatetime">เตือนโอน KBIZ (optional)</label>
              <input class="inp" id="kbizDatetime" type="datetime-local" step="60"/>
              <p class="date-hint">วันเวลาที่ต้องการเตือนโอนผ่าน KBIZ · เก็บใน reminder เท่านั้น</p>
            </div>
          </div>
        </div>

        <div class="step wizard-block" data-assist-step="3" id="wizardStepBills">
          <div class="step-num">3</div>
          <div class="step-body">
            <div class="bill-head">
              <h3 style="margin:0">เลือกบิล <span class="sub">(เลือกได้มากกว่า 1 บิล)</span></h3>
              <div class="toggle">
                <input type="checkbox" checked disabled/>
                แสดงบิลที่ยังไม่ถูกวางบิลเท่านั้น
                <button type="button" class="linkish" id="btnRefreshBills">รีเฟรช</button>
              </div>
            </div>
            <div id="aiLineMatch" class="ai-panel hidden"></div>
            <div id="billMatchAckWrap" class="ai-panel ai-warn hidden">
              <label>
                <input type="checkbox" id="billMatchAck"/>
                ยืนยันว่าตรวจบิลแล้ว
              </label>
            </div>
            <div class="bank-actions" style="margin:0 0 .4rem">
              <button type="button" class="btn sm" id="btnSelectAllBills" disabled>เลือกทั้งหมด</button>
              <button type="button" class="btn sm ghost" id="btnClearAllBills" disabled>ยกเลิกการเลือกทั้งหมด</button>
            </div>
            <div class="table-wrap mob-cards" style="border:1px solid var(--line); border-radius:.55rem .55rem 0 0">
              <table>
                <thead>
                  <tr>
                    <th style="width:2.4rem"></th>
                    <th>เลขที่บิล</th>
                    <th>วันที่</th>
                    <th class="num">ยอดค้างชำระ (บาท)</th>
                  </tr>
                </thead>
                <tbody id="billList"></tbody>
              </table>
            </div>
            <div class="bill-foot">
              <span id="billSelectStatus">เลือก 0 บิล</span>
              <strong id="billSelectTotal">ยอดรวม 0.00 บาท</strong>
            </div>
          </div>
        </div>

        <div class="step wizard-block" data-assist-step="4" id="wizardStepDiscount">
          <div class="step-num">4</div>
          <div class="step-body">
            <h3>ส่วนลด (ถ้ามี)</h3>
            <div class="disc-layout">
              <div>
                <div class="seg" role="group" aria-label="ประเภทส่วนลด">
                  <button type="button" class="on" id="discModeAmount" data-mode="amount">จำนวนเงิน (บาท)</button>
                  <button type="button" id="discModePercent" data-mode="percent">% จากยอดรวม</button>
                </div>
                <label class="lbl" id="discInputLabel" for="discInput" style="margin-top:.65rem">ส่วนลด (บาท)</label>
                <input class="inp" id="discInput" type="number" inputmode="decimal" step="0.01" value="0.00"/>
              </div>
              <div class="disc-sum">
                <div class="pay-line"><span>ยอดรวมก่อนส่วนลด</span><strong id="discBillAmt">0.00</strong></div>
                <div class="pay-line"><span>ส่วนลด</span><strong id="discResolved">0.00</strong></div>
                <div class="pay-line pay-net"><span>ยอดสุทธิ</span><strong id="discNetAmt">0.00</strong></div>
              </div>
            </div>
          </div>
        </div>

        <div class="step wizard-block" data-assist-step="6" id="wizardStepUpload">
          <div class="step-num">5</div>
          <div class="step-body">
            <h3>เอกสารแนบ</h3>
            <div class="drop" id="dropBill" tabindex="0">
              <div style="font-size:1.4rem;margin-bottom:.25rem">☁</div>
              <div>คลิกหรือลากไฟล์มาวางที่นี่</div>
              <div class="date-hint">รองรับไฟล์ JPG, PNG, PDF (ขนาดไม่เกิน 10 MB) · กด × เพื่อลบรูปที่แนบผิด</div>
            </div>
            <input id="billImages" class="hidden" type="file" accept="image/jpeg,image/png,image/jpg,application/pdf" multiple/>
            <div class="thumbs" id="billThumbs"></div>
          </div>
        </div>

        <button type="button" class="btn primary block" id="btnCreateNote">บันทึกใบวางบิล</button>
        <div id="createMsg"></div>
    </div>
  </section>

  <section id="panelEdit" class="panel hidden">
    <div class="card">
      <div class="create-head">
        <div>
          <div class="crumb muted" id="editCrumb">แก้ไขใบวางบิล</div>
          <h2 id="editTitle">แก้ไขใบวางบิล</h2>
        </div>
        <button type="button" class="btn ghost" id="btnCancelEdit">ยกเลิก</button>
      </div>
      <div class="grid-3" style="margin-bottom:.85rem">
        <div><label class="lbl">เจ้าหนี้</label><input class="inp" id="editVendor" readonly/></div>
        <div><label class="lbl">เลขที่ใบวางบิล</label><input class="inp" id="editNoteno" readonly/></div>
        <div id="editReuseWrap" class="note-reuse-hint hidden" style="margin-top:.35rem"></div>
        <div>
          <label class="lbl" for="editDueDate">วันครบกำหนดชำระ</label>
          <input class="inp date-ce" id="editDueDate" type="date" lang="en" inputmode="none"/>
        </div>
      </div>
      <div class="grid-3" style="margin-bottom:.85rem">
        <div>
          <label class="lbl">วิธีชำระ</label>
          <div class="methods methods-2" role="group" aria-label="วิธีชำระ">
            <button type="button" class="method on" id="editPayTransfer" data-pay-method="transfer">🏦<span>โอนเงิน</span></button>
            <button type="button" class="method" id="editPayCheque" data-pay-method="cheque">✎<span>เช็ค</span></button>
          </div>
        </div>
        <div>
          <label class="lbl" for="editBankSelect">บัญชีธนาคารปลายทาง</label>
          <select class="inp" id="editBankSelect"><option value="">— เลือกบัญชี —</option></select>
          <div class="bank-editor" id="editBankEditor">
            <div class="bank-actions">
              <button type="button" class="btn sm ghost" id="btnEditAddBank">เพิ่มบัญชี</button>
              <button type="button" class="btn sm ghost" id="btnEditEditBank" disabled>แก้ไขบัญชีที่เลือก</button>
            </div>
            <div class="bank-form hidden" id="editBankForm">
              <h4 id="editBankFormTitle">เพิ่มบัญชี</h4>
              <div class="grid-3">
                <div><label class="lbl" for="editNewBankName">ธนาคาร</label><input class="inp" id="editNewBankName" placeholder="เช่น กสิกรไทย"/></div>
                <div><label class="lbl" for="editNewAcctName">ชื่อบัญชี</label><input class="inp" id="editNewAcctName"/></div>
                <div><label class="lbl" for="editNewAcctNo">เลขบัญชี</label><input class="inp" id="editNewAcctNo"/></div>
                <div><label class="lbl" for="editNewBankBranch">สาขา</label><input class="inp" id="editNewBankBranch"/></div>
                <div>
                  <label class="lbl" for="editNewAcctType">ประเภทบัญชี</label>
                  <select class="inp" id="editNewAcctType">
                    <option value="SAVINGS">ออมทรัพย์</option>
                    <option value="CHECKING">กระแสรายวัน</option>
                    <option value="OTHER">อื่นๆ</option>
                  </select>
                </div>
                <label class="toggle" style="align-self:end">
                  <input type="checkbox" id="editNewBankDefault"/>
                  ตั้งเป็นค่าเริ่มต้น
                </label>
              </div>
              <p class="date-hint">เช่น กสิกรไทย, ไทยพาณิชย์, กรุงไทย, กรุงเทพ, กรุงศรีอยุธยา, ออมสิน</p>
              <div class="bank-actions">
                <button type="button" class="btn sm" id="btnEditSaveBank">บันทึกบัญชี</button>
                <button type="button" class="btn sm ghost" id="btnEditCancelBank">ยกเลิก</button>
              </div>
            </div>
          </div>
        </div>
        <div id="editKbizWrap">
          <label class="lbl" for="editKbizDatetime">เตือนโอน KBIZ (optional)</label>
          <input class="inp" id="editKbizDatetime" type="datetime-local" step="60"/>
        </div>
        <div class="remark-form" id="editRemarkWrap">
          <label class="lbl">หมายเหตุ</label>
          <div class="grid-2" style="margin-bottom:.35rem">
            <div>
              <label class="lbl muted">รหัสเจ้าหนี้</label>
              <div class="remark-ap" id="editRemarkAp">—</div>
            </div>
            <div>
              <label class="lbl" for="editBillMonth">บิลเดือน</label>
              <input class="inp" id="editBillMonth" type="month"/>
            </div>
          </div>
          <label class="toggle" style="margin:.15rem 0 .35rem">
            <input type="checkbox" id="editRemarkExtraToggle"/>
            เพิ่มหมายเหตุเพิ่มเติม
          </label>
          <div class="remark-extra-wrap hidden" id="editRemarkExtraWrap">
            <textarea class="area" id="editRemarkExtra" maxlength="200" rows="2" placeholder="เช่น รอใบลดหนี้ / นัดโอนวันศุกร์"></textarea>
          </div>
          <p class="date-hint remark-preview" id="editRemarkPreview"></p>
        </div>
      </div>
      <div class="bill-head">
        <h3 style="margin:0">เลือกบิล</h3>
        <button type="button" class="linkish" id="btnRefreshEditBills">รีเฟรช</button>
      </div>
      <div class="table-wrap mob-cards" style="border:1px solid var(--line); border-radius:.55rem .55rem 0 0;margin-bottom:0">
        <table>
          <thead><tr><th style="width:2.4rem"></th><th>เลขที่บิล</th><th>วันที่</th><th class="num">ยอด (บาท)</th></tr></thead>
          <tbody id="editBillList"></tbody>
        </table>
      </div>
      <div class="bill-foot" style="margin-bottom:.85rem">
        <span id="editBillSelectStatus">เลือก 0 บิล</span>
        <strong id="editBillSelectTotal">ยอดรวม 0.00 บาท</strong>
      </div>
      <div class="disc-layout" style="margin-bottom:.85rem">
        <div>
          <div class="seg" role="group">
            <button type="button" class="on" id="editDiscModeAmount">จำนวนเงิน (บาท)</button>
            <button type="button" id="editDiscModePercent">% จากยอดรวม</button>
          </div>
          <label class="lbl" id="editDiscInputLabel" for="editDiscInput" style="margin-top:.65rem">ส่วนลด (บาท)</label>
          <input class="inp" id="editDiscInput" type="number" step="0.01" value="0.00"/>
        </div>
        <div class="disc-sum">
          <div class="pay-line"><span>ยอดรวมก่อนส่วนลด</span><strong id="editDiscBillAmt">0.00</strong></div>
          <div class="pay-line"><span>ส่วนลด</span><strong id="editDiscResolved">0.00</strong></div>
          <div class="pay-line pay-net"><span>ยอดสุทธิ</span><strong id="editDiscNetAmt">0.00</strong></div>
        </div>
      </div>
      <label class="lbl">เอกสารแนบ</label>
      <div class="drop" id="dropEditBill" tabindex="0">
        <div style="font-size:1.4rem;margin-bottom:.25rem">☁</div>
        <div>คลิกหรือลากไฟล์มาวางที่นี่</div>
        <div class="date-hint">รองรับไฟล์ JPG, PNG, PDF (ขนาดไม่เกิน 10 MB) · กด × เพื่อลบรูปที่แนบผิด</div>
      </div>
      <input id="editBillImages" class="hidden" type="file" accept="image/jpeg,image/png,image/jpg,application/pdf" multiple/>
      <div class="thumbs" id="editBillThumbs"></div>
      <div class="edit-actions">
        <button type="button" class="btn primary" id="btnSaveEdit">บันทึกการแก้ไข</button>
        <button type="button" class="btn danger" id="btnCancelNote">ยกเลิกใบวางบิล</button>
      </div>
      <div id="editMsg"></div>
    </div>
  </section>

  <section id="panelPending" class="panel">
    <p class="panel-intro">ขั้นที่ 2 · รอบันทึกการจ่าย · แก้ไขบิล/ส่วนลดได้</p>
    <div class="card toolbar">
      <div class="field grow">
        <span class="ico"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.2-3.2"/></svg></span>
        <input id="pfQ" placeholder="ค้นหาเจ้าหนี้ / เลขใบวางบิล" autocomplete="off"/>
      </div>
      <div class="field" style="min-width:11rem">
        <span class="ico"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M8 3v4M16 3v4M3 10h18"/></svg></span>
        <input id="pfDue" class="date-ce" type="date" lang="en" inputmode="none" aria-label="กำหนดชำระ"/>
      </div>
      <div class="field" style="min-width:9.5rem">
        <input id="pfBillMonth" type="month" class="inp" aria-label="บิลเดือน" title="กรองตามบิลเดือน"/>
      </div>
      <div class="field" style="min-width:9.5rem">
        <select id="pfMethod" aria-label="วิธีชำระ">
          <option value="">วิธีชำระ: ทั้งหมด</option>
          <option value="transfer">โอนเงิน</option>
          <option value="cheque">เช็ค</option>
        </select>
      </div>
      <button type="button" class="btn soft" id="btnRefreshPending">↻ รีเฟรช</button>
    </div>
    <div class="kpis">
      <button type="button" class="kpi kpi-all on" data-bucket="all">
        <span class="mark">▤</span>
        <span><b>รอชำระทั้งหมด</b><span id="kpiAll">0 รายการ · 0.00 บาท</span></span>
      </button>
      <button type="button" class="kpi kpi-overdue" data-bucket="overdue">
        <span class="mark">!</span>
        <span><b>เกินกำหนด</b><span id="kpiOverdue">0 รายการ · 0.00 บาท</span></span>
      </button>
      <button type="button" class="kpi kpi-today" data-bucket="today">
        <span class="mark">▦</span>
        <span><b>ครบกำหนดวันนี้</b><span id="kpiToday">0 รายการ · 0.00 บาท</span></span>
      </button>
      <button type="button" class="kpi kpi-soon" data-bucket="soon">
        <span class="mark">◷</span>
        <span><b>ใกล้ครบกำหนด</b><span id="kpiSoon">0 รายการ · 0.00 บาท</span></span>
      </button>
    </div>
    <div class="card card-table">
      <div class="table-wrap mob-cards">
        <table>
          <thead>
            <tr>
              <th class="sortable" data-psort="acctno" tabindex="0" role="button" aria-sort="none" title="คลิกเพื่อเรียงลำดับ">รหัสเจ้าหนี้<span class="sort-ico">↕</span></th>
              <th class="sortable" data-psort="noteno" tabindex="0" role="button" aria-sort="none" title="คลิกเพื่อเรียงลำดับ">เลขใบวางบิล<span class="sort-ico">↕</span></th>
              <th class="num sortable" data-psort="amount" tabindex="0" role="button" aria-sort="none" title="คลิกเพื่อเรียงลำดับ">ยอดที่ต้องจ่าย<span class="sort-ico">↕</span></th>
              <th class="sortable sorted" data-psort="due" tabindex="0" role="button" aria-sort="ascending" title="คลิกเพื่อเรียงลำดับ">กำหนดชำระ<span class="sort-ico">▲</span></th>
              <th class="sortable" data-psort="kbiz" tabindex="0" role="button" aria-sort="none" title="คลิกเพื่อเรียงลำดับ">เตือนโอน KBIZ<span class="sort-ico">↕</span></th>
              <th class="sortable" data-psort="method" tabindex="0" role="button" aria-sort="none" title="คลิกเพื่อเรียงลำดับ">วิธีชำระ<span class="sort-ico">↕</span></th>
              <th class="sortable" data-psort="remark" tabindex="0" role="button" aria-sort="none" title="คลิกเพื่อเรียงลำดับ">หมายเหตุ<span class="sort-ico">↕</span></th>
              <th class="sortable" data-psort="status" tabindex="0" role="button" aria-sort="none" title="คลิกเพื่อเรียงลำดับ">สถานะ<span class="sort-ico">↕</span></th>
              <th></th>
            </tr>
          </thead>
          <tbody id="pendingBody"></tbody>
        </table>
      </div>
      <div id="pendingEmpty" class="empty hidden">ยังไม่มีรายการรอชำระ</div>
      <div class="table-foot">
        <div class="table-foot-meta">
          <p class="hint">ⓘ บันทึกการจ่ายแล้วจะย้ายไปแท็บรอแนบหลักฐาน</p>
        </div>
        <div class="table-foot-nav">
          <div class="pager" id="pendingPager"></div>
        </div>
      </div>
    </div>
  </section>

  <section id="panelCashBuy" class="panel">
    <div class="seg" id="cashBuySeg" role="group" aria-label="จ่ายบิลซื้อสด" style="margin-bottom:.65rem">
      <button type="button" class="on" data-cb-sub="pending" id="cbSubPending">รอจ่าย</button>
      <button type="button" data-cb-sub="history" id="cbSubHistory">ประวัติซื้อสด</button>
    </div>
    <div id="cashBuyPendingBlock">
      <p class="panel-intro">บิลซื้อสดที่รอบันทึกบัญชีธนาคารและวันที่โอน · ไม่ต้องปลดล็อกบิลสินค้า · บันทึกแล้วไปแนบสลิปที่แท็บรอแนบหลักฐาน</p>
      <div class="card toolbar">
        <div class="field grow">
          <span class="ico"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.2-3.2"/></svg></span>
          <input id="cbQ" placeholder="ค้นหาเจ้าหนี้ / เลขบิล" autocomplete="off"/>
        </div>
        <button type="button" class="btn soft" id="btnRefreshCashBuy">↻ รีเฟรช</button>
        <button type="button" class="btn primary" id="btnOpenCashSettle" disabled>บันทึกการชำระ</button>
      </div>
      <div class="card card-table">
        <div class="table-wrap mob-cards">
          <table>
            <thead>
              <tr>
                <th></th>
                <th>รหัสเจ้าหนี้</th>
                <th>ชื่อเจ้าหนี้</th>
                <th>เลขที่บิล</th>
                <th>วันที่บิล</th>
                <th class="num">ยอด (บาท)</th>
              </tr>
            </thead>
            <tbody id="cashBuyBody"></tbody>
          </table>
        </div>
        <div id="cashBuyEmpty" class="empty hidden">ไม่มีบิลซื้อสดที่รอบันทึก</div>
        <div class="table-foot">
          <div class="table-foot-meta" id="cashBuyStatus">เลือก 0 บิล · ยอดรวม 0.00</div>
          <div class="table-foot-nav">
            <div class="pager" id="cashBuyPager"></div>
          </div>
        </div>
      </div>
    </div>
    <div id="cashBuyHistoryBlock" class="hidden">
      <p class="panel-intro">บิลซื้อสดที่ชำระแล้วจากระบบใหม่และ PARTS9 · รวมรายการที่ไม่มีใบสำคัญจ่าย</p>
      <div class="card toolbar" style="flex-wrap:wrap">
        <div class="field grow">
          <span class="ico"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.2-3.2"/></svg></span>
          <input id="cbHistQ" placeholder="รหัสเจ้าหนี้ / ชื่อบริษัท / เลขบิล" autocomplete="off"/>
        </div>
        <div class="field" style="min-width:9.5rem">
          <input id="cbHistFrom" type="date" class="inp date-ce" lang="en" inputmode="none" aria-label="วันที่บิลตั้งแต่" title="วันที่บิลตั้งแต่"/>
        </div>
        <div class="field" style="min-width:9.5rem">
          <input id="cbHistTo" type="date" class="inp date-ce" lang="en" inputmode="none" aria-label="วันที่บิลถึง" title="วันที่บิลถึง"/>
        </div>
        <button type="button" class="btn soft" id="btnSearchCashHist">ค้นหา</button>
        <button type="button" class="btn soft" id="btnRefreshCashHist">↻ รีเฟรช</button>
      </div>
      <div class="card card-table">
        <div class="table-wrap mob-cards">
          <table>
            <thead>
              <tr>
                <th>รหัสเจ้าหนี้</th>
                <th>ชื่อเจ้าหนี้</th>
                <th>เลขบิล</th>
                <th>วันที่บิล</th>
                <th class="num">ยอด (บาท)</th>
                <th>วันที่ชำระ</th>
                <th>ผู้บันทึก</th>
                <th>บัญชีที่จ่าย</th>
                <th>ใบสำคัญจ่าย</th>
                <th>สถานะ</th>
                <th></th>
              </tr>
            </thead>
            <tbody id="cashHistBody"></tbody>
          </table>
        </div>
        <div id="cashHistEmpty" class="empty hidden">ไม่พบประวัติซื้อสด</div>
        <div class="table-foot">
          <div class="table-foot-meta">
            <span id="cashHistCount">แสดง 0 รายการ</span>
            <span class="muted" id="cashHistTotal">ทั้งหมด 0 รายการ</span>
          </div>
          <div class="table-foot-nav">
            <label class="page-size">แสดงต่อหน้า
              <select id="cbHistSize" class="inp page-size-select">
                <option value="25" selected>25</option>
                <option value="50">50</option>
                <option value="100">100</option>
              </select>
            </label>
            <div class="pager" id="cashHistPager"></div>
          </div>
        </div>
      </div>
    </div>
  </section>

  <section id="panelAwaitProof" class="panel">
    <p class="panel-intro">ขั้นที่ 3 · บันทึกการจ่ายแล้ว · รออัปโหลดหลักฐาน · โอนไม่สำเร็จใช้ปุ่มยกเลิกการชำระ</p>
    <div class="card toolbar">
      <div class="field grow">
        <span class="ico"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.2-3.2"/></svg></span>
        <input id="afQ" placeholder="ค้นหาเลขใบสำคัญจ่าย / เจ้าหนี้ / เลขใบวางบิล" autocomplete="off"/>
      </div>
      <button type="button" class="btn soft" id="btnRefreshAwaitProof">↻ รีเฟรช</button>
      <div class="field" style="min-width:9.5rem">
        <input id="afBillMonth" type="month" class="inp" aria-label="บิลเดือน" title="กรองตามบิลเดือน"/>
      </div>
    </div>
    <div class="card card-table">
      <div class="table-wrap mob-cards">
        <table>
          <thead>
            <tr>
              <th>เลขใบสำคัญจ่าย</th>
              <th>รหัสเจ้าหนี้</th>
              <th>เลขใบวางบิล</th>
              <th>วันที่จ่าย</th>
              <th>หมายเหตุ</th>
              <th class="num">ยอดจ่าย</th>
              <th>วิธีชำระ</th>
              <th></th>
            </tr>
          </thead>
          <tbody id="awaitProofBody"></tbody>
        </table>
      </div>
      <div id="awaitProofEmpty" class="empty hidden">ไม่มีรายการรอแนบหลักฐาน</div>
      <div class="table-foot">
        <div class="table-foot-meta" id="awaitProofCount">แสดง 0 รายการ</div>
        <div class="table-foot-nav">
          <div class="pager" id="awaitProofPager"></div>
        </div>
      </div>
    </div>
  </section>

  <section id="panelVoucher" class="panel">
    <p class="panel-intro">ขั้นที่ 4 · มีหลักฐานครบแล้ว · ดูรูปบิลและหลักฐานชำระ</p>
    <div class="card toolbar">
      <div class="field grow">
        <span class="ico"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.2-3.2"/></svg></span>
        <input id="vfQ" placeholder="เลขใบสำคัญจ่าย / รหัสเจ้าหนี้ / เลขใบวางบิล" autocomplete="off"/>
      </div>
      <div class="field" style="min-width:12rem">
        <span class="ico"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M8 3v4M16 3v4M3 10h18"/></svg></span>
        <input id="vfFrom" class="date-ce" type="date" lang="en" inputmode="none" aria-label="ตั้งแต่"/>
        <span>–</span>
        <input id="vfTo" class="date-ce" type="date" lang="en" inputmode="none" aria-label="ถึง"/>
      </div>
      <div class="field" style="min-width:9.5rem">
        <select id="vfMethod" aria-label="วิธีชำระ">
          <option value="">วิธีชำระ: ทั้งหมด</option>
          <option value="transfer">โอนเงิน</option>
          <option value="cheque">เช็ค</option>
          <option value="cash">เงินสด</option>
        </select>
      </div>
      <button type="button" class="btn ghost" id="btnClearVoucherFilters">↻ ล้างตัวกรอง</button>
      <div class="field" style="min-width:9.5rem">
        <input id="vfBillMonth" type="month" class="inp" aria-label="บิลเดือน" title="กรองตามบิลเดือน"/>
      </div>
    </div>
    <div class="card card-table">
      <div class="table-wrap mob-cards">
        <table>
          <thead>
            <tr>
              <th>เลขใบสำคัญจ่าย</th>
              <th>รหัสเจ้าหนี้</th>
              <th>เลขใบวางบิล</th>
              <th>วันที่จ่าย</th>
              <th>หมายเหตุ</th>
              <th class="num">ยอดจ่าย (บาท)</th>
              <th>วิธีชำระ</th>
              <th></th>
            </tr>
          </thead>
          <tbody id="voucherBody"></tbody>
        </table>
      </div>
      <div id="voucherEmpty" class="empty hidden">ยังไม่มีใบสำคัญจ่าย</div>
      <div class="table-foot">
        <div class="table-foot-meta">
          <span id="voucherCount">แสดง 0 รายการ</span>
          <span class="muted" id="voucherTotal">ทั้งหมด 0 รายการ</span>
        </div>
        <div class="table-foot-nav">
          <label class="page-size">แสดงต่อหน้า
            <select id="vfSize" class="inp page-size-select">
              <option value="10">10</option>
              <option value="20">20</option>
              <option value="50">50</option>
            </select>
          </label>
          <div class="pager" id="voucherPager"></div>
        </div>
      </div>
    </div>
  </section>

  <section id="panelByAp" class="panel">
    <p class="panel-intro">ค้นหารายการใบวางบิล / ใบสำคัญจ่ายตามเจ้าหนี้</p>
    <div class="card toolbar">
      <div class="combo grow">
        <div class="field">
          <span class="ico"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="11" cy="11" r="7"/><path d="M20 20l-3.2-3.2"/></svg></span>
          <input id="byApVendorQ" placeholder="ค้นหาเจ้าหนี้ (รหัส / ชื่อ)" autocomplete="off"/>
        </div>
        <div id="byApVendorResults" class="combo-list hidden"></div>
      </div>
      <button type="button" class="btn soft" id="btnRefreshByAp">↻ รีเฟรช</button>
      <div class="field" style="min-width:9.5rem">
        <input id="byApBillMonth" type="month" class="inp" aria-label="บิลเดือน" title="กรองตามบิลเดือน"/>
      </div>
    </div>
    <div id="byApPicked" class="picked hidden"></div>
    <div class="card card-table">
      <div class="table-wrap mob-cards">
        <table>
          <thead>
            <tr>
              <th>เลขใบวางบิล</th>
              <th>เลขใบสำคัญจ่าย</th>
              <th class="num">ยอดสุทธิ</th>
              <th>กำหนดชำระ</th>
              <th>หมายเหตุ</th>
              <th>สถานะ</th>
              <th></th>
            </tr>
          </thead>
          <tbody id="byApBody"></tbody>
        </table>
      </div>
      <div id="byApEmpty" class="empty hidden">เลือกเจ้าหนี้เพื่อดูรายการ</div>
      <div class="table-foot">
        <div class="table-foot-meta" id="byApCount">แสดง 0 รายการ</div>
        <div class="table-foot-nav">
          <div class="pager" id="byApPager"></div>
        </div>
      </div>
    </div>
  </section>
</main>

<dialog id="dlgCashBuy" class="dlg">
  <div class="dlg-head">
    <h2>บันทึกจ่ายบิลซื้อสด</h2>
    <button type="button" class="dlg-x" id="btnCloseCashBuy" data-pay-close aria-label="ปิด">×</button>
  </div>
  <div class="dlg-body">
    <div class="sum-box">
      <div><div class="k">รหัสเจ้าหนี้</div><div class="v" id="cbSettleAcct">—</div></div>
      <div><div class="k">ชื่อเจ้าหนี้</div><div class="v" id="cbSettleName">—</div></div>
      <div><div class="k">จำนวนบิล</div><div class="v" id="cbSettleCount">0</div></div>
      <div class="net"><div class="k">ยอดรวม</div><div class="v" id="cbSettleAmt">0.00</div></div>
    </div>
    <div id="cbSettleBills" class="muted" style="margin:.35rem 0 .65rem;font-size:.85rem"></div>
    <div>
      <label class="lbl" for="cbVendorBank">บัญชีธนาคารปลายทาง (เจ้าหนี้)</label>
      <select class="inp" id="cbVendorBank"><option value="">— เลือกบัญชี —</option></select>
      <div class="bank-actions" style="margin-top:.35rem">
        <button type="button" class="btn sm ghost" id="btnCbAddBank">เพิ่มบัญชี</button>
      </div>
      <div class="bank-form hidden" id="cbBankForm">
        <h4>เพิ่มบัญชีเจ้าหนี้</h4>
        <div class="grid-2">
          <div><label class="lbl" for="cbNewBankName">ธนาคาร</label><input class="inp" id="cbNewBankName" placeholder="เช่น กสิกรไทย"/></div>
          <div><label class="lbl" for="cbNewAcctName">ชื่อบัญชี</label><input class="inp" id="cbNewAcctName"/></div>
          <div><label class="lbl" for="cbNewAcctNo">เลขบัญชี</label><input class="inp" id="cbNewAcctNo"/></div>
          <div><label class="lbl" for="cbNewBankBranch">สาขา</label><input class="inp" id="cbNewBankBranch"/></div>
        </div>
        <div class="bank-actions">
          <button type="button" class="btn sm" id="btnCbSaveBank">บันทึกบัญชี</button>
          <button type="button" class="btn sm ghost" id="btnCbCancelBank">ยกเลิก</button>
        </div>
      </div>
    </div>
    <div style="margin-top:.65rem">
      <label class="lbl" for="cbPayBank">บัญชีต้นทาง (บริษัท)</label>
      <select class="inp" id="cbPayBank"></select>
    </div>
    <div style="margin-top:.65rem">
      <label class="lbl" for="cbChkdate">วันที่โอน</label>
      <input class="inp date-ce" id="cbChkdate" type="date" lang="en" inputmode="none"/>
    </div>
    <div style="margin-top:.65rem">
      <label class="lbl" for="cbRemarkExtra">หมายเหตุ (ถ้ามี)</label>
      <input class="inp" id="cbRemarkExtra" maxlength="120" placeholder="เช่น สั่งแล้วโอนเลย"/>
    </div>
    <div id="cbSettleMsg"></div>
  </div>
  <div class="dlg-foot pay-foot">
    <button type="button" class="btn ghost" id="btnCancelCashBuy" data-pay-close>ยกเลิก</button>
    <button type="button" class="btn primary" id="btnConfirmCashBuy" data-pay-save>บันทึก · ไปแนบสลิป</button>
  </div>
</dialog>

<dialog id="dlgPay" class="dlg">
  <div class="dlg-head">
    <h2>บันทึกการจ่าย</h2>
    <button type="button" class="dlg-x" id="btnClosePay" data-pay-close aria-label="ปิด">×</button>
  </div>
  <div class="dlg-body">
    <div class="sum-box">
      <div><div class="k">รหัสเจ้าหนี้</div><div class="v" id="payAcct">—</div></div>
      <div><div class="k">ยอดบิล</div><div class="v" id="payBillAmt">0.00</div></div>
      <div><div class="k">เลขใบวางบิล</div><div class="v" id="payNote">—</div></div>
      <div><div class="k">ส่วนลด (จากใบวางบิล)</div><div class="v" id="payDiscountAmt">0.00</div></div>
      <div id="payExtraSumWrap"><div class="k">ส่วนลดเพิ่มเติม (วันชำระ)</div><div class="v" id="payExtraAmt">0.00</div></div>
      <div id="payActualSumWrap"><div class="k">ยอดจ่ายจริง</div><div class="v" id="payActualAmt">0.00</div></div>
      <div><div class="k">บัญชีปลายทาง</div><div class="v" id="payBankLine">—</div></div>
      <div class="net"><div class="k">ยอดสุทธิ</div><div class="v" id="payNetAmt">0.00</div></div>
    </div>
    <!--__PAY_DISCOUNT_FIELD__-->
    <h3 style="margin:.2rem 0 .45rem;font-size:.95rem">ข้อมูลการจ่าย</h3>
    <label class="lbl">วิธีชำระ</label>
    <div class="methods" role="group" aria-label="วิธีชำระ">
      <button type="button" class="method on" id="settleTransfer" data-settle="transfer">🏦<span>โอนเงิน</span></button>
      <button type="button" class="method" id="settleCheque" data-settle="cheque">✎<span>เช็ค</span></button>
      <button type="button" class="method" id="settleCash" data-settle="cash">💵<span>เงินสด</span></button>
    </div>
    <div class="grid-2">
      <div>
        <label class="lbl" for="payChkamt">จำนวนเงินที่จ่าย (บาท)</label>
        <input class="inp" id="payChkamt" type="number" inputmode="decimal" step="0.01" min="0"/>
      </div>
      <div>
        <label class="lbl" for="payChkdate">วันที่จ่าย</label>
        <input class="inp date-ce" id="payChkdate" type="date" lang="en" inputmode="none"/>
      </div>
    </div>
    <div id="payChknoWrap" class="hidden" style="margin-top:.65rem">
      <label class="lbl" id="payChknoLabel" for="payChkno">เลขที่เช็ค</label>
      <input class="inp" id="payChkno" maxlength="15"/>
    </div>
    <div id="payBankWrap" style="margin-top:.65rem">
      <label class="lbl" for="payBankSelect">บัญชีที่ใช้จ่าย</label>
      <select class="inp" id="payBankSelect"></select>
    </div>
    <div id="payMsg"></div>
  </div>
  <div class="dlg-foot pay-foot">
    <button type="button" class="btn ghost" id="btnCancelPay" data-pay-close>ยกเลิก</button>
    <button type="button" class="btn primary" id="btnConfirmPay" data-pay-save>บันทึกการจ่าย</button>
  </div>
</dialog>

<!--__PAY_CONFIRM_DIALOG__-->

<dialog id="dlgDetail" class="dlg">
  <div class="dlg-head">
    <h2 id="detTitle">รายละเอียด</h2>
    <button type="button" class="dlg-x" id="btnCloseDetail" aria-label="ปิด">×</button>
  </div>
  <div class="dlg-body">
    <div id="detMeta" class="muted"></div>
    <div id="detReuseWrap" class="note-reuse-hint hidden"></div>
    <div id="detRemark"></div>
    <div id="detDueWrap" class="hidden" style="margin-top:.75rem">
      <label class="lbl">วันครบกำหนดชำระ</label>
      <div style="display:flex;gap:.4rem;align-items:center;flex-wrap:wrap">
        <span id="detDueView"></span>
        <button type="button" class="linkish" id="detDueEdit">แก้ไข</button>
        <input type="date" class="inp date-ce hidden" id="detDueInput" lang="en" inputmode="none" style="width:auto"/>
        <button type="button" class="btn sm primary hidden" id="detDueSave">บันทึก</button>
        <button type="button" class="linkish hidden" id="detDueCancel">ยกเลิก</button>
      </div>
    </div>
    <div id="detPayMethodWrap" style="margin-top:.55rem">
      <label class="lbl">วิธีชำระ</label>
      <div id="detPayMethodView">—</div>
    </div>
    <div id="detKbizWrap" class="hidden" style="margin-top:.75rem">
      <label class="lbl">เตือนโอน KBIZ</label>
      <div id="detKbizView" class="muted"></div>
    </div>
    <div id="detBills"></div>
    <div id="detBillSum"></div>
    <h3 style="margin:1rem 0 .4rem;font-size:.95rem">รูปใบวางบิล</h3>
    <div class="thumbs" id="detBillThumbs"></div>
    <div id="detProofWrap" class="hidden">
      <h3 style="margin:1rem 0 .4rem;font-size:.95rem">หลักฐานชำระ</h3>
      <div class="thumbs" id="detProofThumbs"></div>
      <div id="detUploadWrap" class="hidden" style="margin-top:.55rem">
        <label class="lbl" id="detUploadLabel">อัปโหลดหลักฐาน</label>
        <div class="drop" id="dropProof" tabindex="0">
          <div style="font-size:1.4rem;margin-bottom:.25rem">☁</div>
          <div id="detUploadHint">คลิกหรือลากไฟล์มาวางที่นี่</div>
          <div class="date-hint">รองรับไฟล์ JPG, PNG, PDF (ขนาดไม่เกิน 10 MB) · ต้องมีอย่างน้อย 1 รูป</div>
        </div>
        <input id="detProofFiles" class="hidden" type="file" accept="image/jpeg,image/png,image/jpg,application/pdf" multiple/>
        <div id="detProofVerify" class="ai-panel hidden" style="margin-top:.55rem"></div>
        <div id="proofMismatchAckWrap" class="ai-panel ai-warn hidden" style="margin-top:.55rem">
          <label class="ai-warn">
            <input type="checkbox" id="proofMismatchAck"/>
            ยืนยันว่ายอดสลิปถูกต้อง (AI อ่านผิด)
          </label>
        </div>
        <button type="button" class="btn primary hidden" id="btnProofDone" style="margin-top:.55rem">เสร็จสิ้น</button>
      </div>
    </div>
  </div>
  <div class="dlg-foot">
    <button type="button" class="btn danger foot-left hidden" id="detCancelNoteBtn">ยกเลิกใบวางบิล</button>
    <button type="button" class="btn ghost" id="btnCloseDetail2">ปิด</button>
    <button type="button" class="btn danger hidden" id="detCancelPayBtn">ยกเลิกการชำระ</button>
    <button type="button" class="btn outline hidden" id="detEditNoteBtn">แก้ไข</button>
    <button type="button" class="btn outline" id="btnPrintDetail">พิมพ์</button>
    <button type="button" class="btn primary hidden" id="detPayBtn">บันทึกการจ่าย</button>
  </div>
</dialog>

<dialog id="dlgCancelPay" class="dlg">
  <div class="dlg-head">
    <h2>ยกเลิกการชำระ</h2>
    <button type="button" class="dlg-x" id="btnCloseCancelPay" aria-label="ปิด">×</button>
  </div>
  <div class="dlg-body">
    <p id="cancelPayMeta" class="muted" style="margin:0 0 .75rem"></p>
    <p class="hint" style="margin:0 0 .75rem">ใบสำคัญจ่ายเดิมจะถูกยกเลิก · ใบวางบิลและยอดค้างกลับไปหน้ารอชำระ · ระบุเหตุผลก่อนยืนยัน</p>
    <label class="lbl" for="cancelPayReason">เหตุผลการยกเลิก <span style="color:var(--down)">*</span></label>
    <textarea class="inp" id="cancelPayReason" rows="3" maxlength="500" placeholder="เช่น โอนเงินไม่สำเร็จ / ยอดผิด / เลือกบัญชีผิด" style="resize:vertical;min-height:4.5rem"></textarea>
    <div id="cancelPayMsg"></div>
  </div>
  <div class="dlg-foot">
    <button type="button" class="btn ghost" id="btnCancelPayDlgClose">ปิด</button>
    <button type="button" class="btn danger" id="btnConfirmCancelPay">ยืนยันยกเลิกการชำระ</button>
  </div>
</dialog>

<div id="printSheet" aria-hidden="true"></div>

<script>
const WRITE_ENABLED = __WRITE__;
const AI_ENABLED = __AI__;
const USER_NAME = __USER_JSON__;
const SITE = "__SITE__";
const PAGE_SIZE = 10;
const DUE_SOON_DAYS = 7;
const MAX_FILE_BYTES = 10 * 1024 * 1024;
const ASSIST_MAX_STEP = 5;

let picked = null;
let uploadedPaths = [];
let createBillImages = [];
let payTarget = null;
let discMode = 'amount';
let editDiscMode = 'amount';
let settleMethod = 'transfer';
let notePayMethod = 'transfer';
let editPayMethod = 'transfer';
let pendingRows = [];
let awaitProofRows = [];
let voucherRows = [];
let byApRows = [];
let byApVendor = null;
let pendingPage = 1;
let awaitProofPage = 1;
let voucherPage = 1;
let byApPage = 1;
let voucherPageSize = 10;
let awaitProofBoard = {total: 0, pages: 1};
let voucherBoard = {total: 0, total_all: 0, pages: 1};
let awaitProofSeq = 0;
let voucherSeq = 0;
let pendingBucket = 'all';
let pendingSort = {key: 'due', dir: 'asc'};
const PENDING_SORT_KEYS = new Set(['acctno', 'noteno', 'amount', 'due', 'kbiz', 'method', 'remark', 'status']);
let detailRow = null;
let detailPayload = null;
let createMode = 'manual';
let wizardStep = 1;
let scanResult = null;
let scanRefFiles = [];
let proofVerifyResult = null;
let proofPendingComplete = false;
let editTarget = null;
let editReturnTab = 'pending';

function $(id) { return document.getElementById(id); }
function esc(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => (
    {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]
  ));
}
function fmtMoney(n) {
  return Number(n || 0).toLocaleString('th-TH', {minimumFractionDigits:2, maximumFractionDigits:2});
}
/** When discount_mode is percent, show both % and baht; amount mode stays baht-only. */
function formatDiscountLabel(rem, amount, opts) {
  const disc = Number(amount != null ? amount : ((rem || {}).discount_amount || 0));
  const mode = String((rem || {}).discount_mode || 'amount').toLowerCase();
  if (mode === 'percent') {
    const pct = Number((rem || {}).discount_input || 0);
    const pctTxt = Number.isInteger(pct) ? String(pct) : String(pct);
    const body = `${pctTxt}% (${fmtMoney(disc)} บาท)`;
    return (opts && opts.withPrefix) ? (`ส่วนลด ${body}`) : body;
  }
  return fmtMoney(disc);
}
function formatBankDisplay(text) {
  const s = String(text || '').replace(/\s+#\s*$/, '').trim();
  if (!s || s.includes('\n')) return s;
  const dashed = s.match(/^(.*\S)\s+#\s*(\d{3}-\d-\d{4,6}-\d)\s*$/)
    || s.match(/^(.*\S)\s+(\d{3}-\d-\d{4,6}-\d)\s*$/);
  if (dashed) return dashed[1] + '\n' + dashed[2];
  const hashed = s.match(/^(.*\S)\s+#\s*(\S+)\s*$/);
  if (hashed) return hashed[1] + '\n' + hashed[2];
  return s;
}
function fmtTokens(n) {
  return Number(n || 0).toLocaleString('en-US');
}
function scanUsageText(usage) {
  if (!usage) return '';
  const inTok = Number(usage.input_tokens || 0);
  const outTok = Number(usage.output_tokens || 0);
  const totalTok = Number(usage.total_tokens || (inTok + outTok));
  if (!totalTok) return '';
  return ` · โทเคน in ${fmtTokens(inTok)} · out ${fmtTokens(outTok)} · รวม ${fmtTokens(totalTok)}`;
}
function fmtDate(iso, short) {
  const s = String(iso || '').slice(0, 10);
  if (!s || s.length < 10) return '—';
  const [y, m, d] = s.split('-');
  return short ? `${d}/${m}/${y.slice(2)}` : `${d}/${m}/${y}`;
}
function fmtDateTime(iso) {
  const s = String(iso || '').trim();
  if (!s) return '—';
  const d = new Date(s);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString('th-TH', {
    dateStyle: 'short', timeStyle: 'short', hour12: false, timeZone: 'Asia/Bangkok',
  });
}
function bangkokTodayISO() {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Bangkok', year: 'numeric', month: '2-digit', day: '2-digit',
  }).format(new Date());
}
function toDatetimeLocal(iso) {
  const s = String(iso || '').trim();
  if (!s) return '';
  const d = new Date(s);
  if (Number.isNaN(d.getTime())) return '';
  const pad = n => String(n).padStart(2, '0');
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
function remKbiz(r) { return String(((r.reminder || {}).kbiz_datetime) || '').trim(); }
function noteSortKey(r) {
  const stored = String((r && r.noteno) || '');
  const shown = String((r && r.noteno_display) || '');
  return shown || displayNoteno(stored);
}
function compareNoteNo(a, b) {
  const da = noteSortKey(a);
  const db = noteSortKey(b);
  const seqOf = (s) => {
    const i = s.lastIndexOf('-');
    if (i < 0) return null;
    const tail = s.slice(i + 1);
    return /^\d+$/.test(tail) ? { head: s.slice(0, i), seq: Number(tail) } : null;
  };
  const pa = seqOf(da);
  const pb = seqOf(db);
  if (pa && pb && pa.head === pb.head && pa.seq !== pb.seq) return pa.seq - pb.seq;
  const byDisp = da.localeCompare(db);
  if (byDisp) return byDisp;
  const byStored = String((a && a.noteno) || '').localeCompare(String((b && b.noteno) || ''));
  if (byStored) return byStored;
  return String((a && a.acctno) || '').localeCompare(String((b && b.acctno) || ''));
}
function compareKbiz(a, b) {
  const ka = remKbiz(a);
  const kb = remKbiz(b);
  const ta = ka ? Date.parse(ka) : NaN;
  const tb = kb ? Date.parse(kb) : NaN;
  const ha = !Number.isNaN(ta);
  const hb = !Number.isNaN(tb);
  if (ha !== hb) return ha ? -1 : 1;
  if (ha && hb && ta !== tb) return ta < tb ? -1 : 1;
  return 0;
}
function pendingStatusRank(r) {
  const b = dueBucket(remDue(r));
  if (b === 'overdue') return 0;
  if (b === 'today') return 1;
  if (b === 'soon') return 2;
  return 3;
}
function comparePending(a, b) {
  const dirMul = pendingSort.dir === 'desc' ? -1 : 1;
  const key = pendingSort.key;
  let primary = 0;
  if (key === 'acctno') primary = String(a.acctno || '').localeCompare(String(b.acctno || ''));
  else if (key === 'noteno') primary = compareNoteNo(a, b);
  else if (key === 'amount') primary = pendingNet(a) - pendingNet(b);
  else if (key === 'kbiz') primary = compareKbiz(a, b);
  else if (key === 'method') primary = String(noteSettleMethod(a)).localeCompare(String(noteSettleMethod(b)));
  else if (key === 'remark') primary = String(formatRemarkShort(a)).localeCompare(String(formatRemarkShort(b)), 'th');
  else if (key === 'status') primary = pendingStatusRank(a) - pendingStatusRank(b);
  else primary = String(remDue(a)).localeCompare(String(remDue(b)));
  if (primary) return primary * dirMul;
  const due = String(remDue(a)).localeCompare(String(remDue(b)));
  if (due) return due;
  const acct = String(a.acctno || '').localeCompare(String(b.acctno || ''));
  if (acct) return acct;
  return compareNoteNo(a, b);
}
function renderPendingSortIcons() {
  document.querySelectorAll('th[data-psort]').forEach(th => {
    const on = th.dataset.psort === pendingSort.key;
    th.classList.toggle('sorted', on);
    th.setAttribute('aria-sort', on ? (pendingSort.dir === 'asc' ? 'ascending' : 'descending') : 'none');
    const ico = th.querySelector('.sort-ico');
    if (ico) ico.textContent = on ? (pendingSort.dir === 'asc' ? '▲' : '▼') : '↕';
  });
}
function persistPendingSort() {
  try { localStorage.setItem('kcw.pay_notes.pendingSort', JSON.stringify(pendingSort)); } catch (e) {}
}
function restorePendingSort() {
  try {
    const raw = localStorage.getItem('kcw.pay_notes.pendingSort');
    if (!raw) return;
    if (raw === 'kbiz') { pendingSort = {key: 'kbiz', dir: 'asc'}; return; }
    if (raw === 'due') { pendingSort = {key: 'due', dir: 'asc'}; return; }
    const parsed = JSON.parse(raw);
    if (parsed && PENDING_SORT_KEYS.has(parsed.key) && (parsed.dir === 'asc' || parsed.dir === 'desc')) {
      pendingSort = {key: parsed.key, dir: parsed.dir};
    }
  } catch (e) {}
}
function togglePendingSort(key) {
  if (!PENDING_SORT_KEYS.has(key)) return;
  if (pendingSort.key === key) pendingSort.dir = pendingSort.dir === 'asc' ? 'desc' : 'asc';
  else pendingSort = {key, dir: 'asc'};
  persistPendingSort();
  pendingPage = 1;
  renderPending();
}
function kbizPendingCell(r) {
  const raw = remKbiz(r);
  if (!raw) return '<span class="muted">—</span>';
  const day = raw.slice(0, 10);
  const today = bangkokTodayISO();
  let cls = '';
  if (/^\d{4}-\d{2}-\d{2}$/.test(day)) {
    if (day < today) cls = 'b-overdue';
    else if (day === today) cls = 'b-today';
  }
  const label = fmtDateTime(raw);
  return cls ? `<span class="badge ${cls}">${esc(label)}</span>` : esc(label);
}
function todayISO() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;
}
function addDaysISO(iso, days) {
  const [y, m, d] = iso.split('-').map(Number);
  const dt = new Date(y, m - 1, d);
  dt.setDate(dt.getDate() + days);
  return `${dt.getFullYear()}-${String(dt.getMonth()+1).padStart(2,'0')}-${String(dt.getDate()).padStart(2,'0')}`;
}
function remDue(r) { return String(((r.reminder || {}).due_date) || '').slice(0, 10); }
function netAmt(r) {
  if (r.stage === 'voucher' || r.stage === 'await_proof' || r.voucno) {
    return Number(r.NETAMT != null ? r.NETAMT : r.BILLAMT || 0);
  }
  const disc = Number((r.reminder || {}).discount_amount || 0);
  return Math.max(0, Number(r.BILLAMT || 0) - disc);
}
function dueBucket(due) {
  const today = todayISO();
  if (!due) return 'later';
  if (due < today) return 'overdue';
  if (due === today) return 'today';
  if (due <= addDaysISO(today, DUE_SOON_DAYS)) return 'soon';
  return 'later';
}
function workflowBadge(r) {
  const st = r.workflow_status || '—';
  if (r.stage === 'await_proof') return `<span class="badge b-wait">${esc(st)}</span>`;
  if (r.stage === 'voucher') return `<span class="badge b-done">${esc(st)}</span>`;
  const ps = pendingStatus(r);
  return `<span class="badge ${ps.cls}">${esc(st || ps.label)}</span>`;
}
function pendingStatus(r) {
  const b = dueBucket(remDue(r));
  if (b === 'overdue') return {cls:'b-overdue', label:'เกินกำหนด', bucket:'overdue'};
  if (b === 'today') return {cls:'b-today', label:'ครบกำหนดวันนี้', bucket:'today'};
  if (b === 'soon') return {cls:'b-soon', label:'ใกล้ครบกำหนด', bucket:'soon'};
  return {cls:'b-pending', label:'รอชำระ', bucket:'later'};
}
function settleLabel(m) {
  return m === 'cheque' ? 'เช็ค' : (m === 'cash' ? 'เงินสด' : (m === 'transfer' ? 'โอนเงิน' : '—'));
}
function noteSettleMethod(r) {
  const rem = (r && r.reminder) || {};
  const m = String((r && r.settle_method) || rem.settle_method || '').trim().toLowerCase();
  if (m === 'cheque' || m === 'cash' || m === 'transfer') return m;
  return 'transfer';
}
function settleBadge(m) {
  const method = (m || '').trim().toLowerCase();
  if (method === 'cheque') return `<span class="badge b-cheque">เช็ค</span>`;
  if (method === 'cash') return `<span class="badge b-pending">เงินสด</span>`;
  if (method === 'transfer') return `<span class="badge b-transfer">โอนเงิน</span>`;
  return '—';
}
function keyOf(r) { return `${r.acctno}|${r.noteno}`; }
function displayNoteno(stored) {
  const s = String(stored || '');
  const m = s.match(/^(.+)_(\d+)$/);
  return m ? m[1] : s;
}
function notenoReuseMeta(r) {
  if (!r) return { reused: false, display: '', badge: '', hint: '', stored: '', kss: '' };
  const stored = String(r.noteno || '');
  if (r.is_reused_label != null) {
    return {
      reused: !!r.is_reused_label,
      display: r.noteno_display || displayNoteno(stored),
      badge: r.reuse_badge || '',
      hint: r.reuse_hint || '',
      stored,
      kss: stored,
      round: r.reuse_round || null,
    };
  }
  const display = displayNoteno(stored);
  const m = stored.match(/^(.+)_(\d+)$/);
  const reused = !!m;
  const round = reused ? Number(m[2]) + 1 : 1;
  return {
    reused,
    display,
    badge: reused ? `ใช้ซ้ำ·รอบ ${round}` : '',
    hint: reused ? `เลขใบวางบิล ${display} เคยถูกใช้ใน KSS แล้ว ระบบบันทึกเป็น ${stored} (รอบที่ ${round})` : '',
    stored,
    kss: stored,
    round,
  };
}
function notenoCellHtml(r) {
  const m = notenoReuseMeta(r);
  const badge = m.reused
    ? `<span class="note-reuse-badge" title="${esc(m.hint)}">${esc(m.badge || 'ใช้ซ้ำ')}</span>`
    : '';
  return `${esc(m.display)}${badge}`;
}
function renderNotenoReuseHint(el, r) {
  if (!el) return;
  const m = notenoReuseMeta(r);
  if (!m.reused) {
    el.classList.add('hidden');
    el.innerHTML = '';
    return;
  }
  el.classList.remove('hidden');
  el.innerHTML = `${esc(m.hint)}<div class="note-kss-id">KSS NOTENO: <code>${esc(m.kss)}</code></div>`;
}

function noteQs(acctno, noteno) {
  return `?acctno=${encodeURIComponent(acctno)}&noteno=${encodeURIComponent(noteno)}`;
}

async function api(path, opts) {
  const r = await fetch('/pay-notes/api' + path, opts || {});
  const j = await r.json().catch(() => ({}));
  if (!r.ok) {
    const err = new Error(j.detail || j.error || r.statusText);
    err.code = j.code || '';
    throw err;
  }
  return j;
}

async function confirmUnmappedOrThrow(err) {
  if (err && err.code === 'staff_unmapped') {
    const ok = confirm(err.message + '\\n\\nยืนยันออกเอกสารด้วยชื่อ LINE ชั่วคราวหรือไม่?');
    if (ok) return true;
  }
  throw err;
}

function wireDatePicker(el) {
  if (!el || el.dataset.dateWired === '1') return;
  el.dataset.dateWired = '1';
  el.setAttribute('lang', 'en');
  el.setAttribute('inputmode', 'none');
  el.classList.add('date-ce');
  const open = () => { try { if (typeof el.showPicker === 'function') el.showPicker(); } catch (_) {} };
  el.addEventListener('pointerdown', open);
  el.addEventListener('focus', open);
  el.addEventListener('keydown', (e) => {
    if (e.key === 'Tab' || e.key === 'Escape' || e.key === 'Enter') return;
    e.preventDefault();
    open();
  });
}
function wireDatePickers(root) {
  (root || document).querySelectorAll('input[type="date"]').forEach(wireDatePicker);
}

function applyTheme(t) {
  const next = t === 'dark' ? 'dark' : 'light';
  document.documentElement.setAttribute('data-theme', next);
  const meta = $('themeColor');
  if (meta) meta.setAttribute('content', next === 'light' ? '#f3f5f9' : '#0c1014');
  try { localStorage.setItem('kcw.pay_notes.theme', next); } catch (e) {}
}
$('themeBtn').onclick = () => {
  applyTheme(document.documentElement.getAttribute('data-theme') === 'dark' ? 'light' : 'dark');
};
applyTheme(document.documentElement.getAttribute('data-theme') || 'light');

function setCrumb(tab, extra) {
  const flow = 'สร้าง → รอชำระ → รอแนบหลักฐาน → ใบสำคัญจ่าย';
  const base = `${USER_NAME} · HQ only · ${flow}`;
  const labels = {
    create: 'สร้างใบวางบิล',
    cashbuy: 'จ่ายบิลซื้อสด',
    pending: 'รอชำระ',
    awaitproof: 'รอแนบหลักฐาน',
    voucher: 'ใบสำคัญจ่าย',
    byap: 'ค้นหาตามเจ้าหนี้',
    edit: 'แก้ไขใบวางบิล',
  };
  $('pageCrumb').textContent = extra ? `${base} → ${extra}` : (labels[tab] ? `${base} → ${labels[tab]}` : base);
}

function showEditPanel(on) {
  document.querySelectorAll('main > .panel').forEach(p => p.classList.remove('on'));
  $('panelEdit').classList.toggle('hidden', !on);
  $('panelEdit').classList.toggle('on', on);
  document.querySelectorAll('header .tabs button').forEach(b => b.classList.remove('on'));
}

function closeDialogs() {
  ['dlgPayConfirm', 'dlgDetail', 'dlgPay', 'dlgCashBuy'].forEach((id) => {
    const el = $(id);
    if (el && typeof el.close === 'function' && el.open) el.close();
  });
}

function showTab(name) {
  closeDialogs();
  showEditPanel(false);
  const map = {
    create: 'Create', cashbuy: 'CashBuy', pending: 'Pending', awaitproof: 'AwaitProof',
    voucher: 'Voucher', byap: 'ByAp',
  };
  Object.keys(map).forEach(k => {
    $('tab' + map[k]).classList.toggle('on', name === k);
    $('panel' + map[k]).classList.toggle('on', name === k);
  });
  $('pageTitle').textContent = `ชำระเจ้าหนี้ · ${SITE}`;
  setCrumb(name);
  if (name === 'create' && !$('dueDate').value) $('dueDate').value = todayISO();
  if (name === 'cashbuy') {
    if (cashBuySub === 'history') loadCashHist();
    else loadCashBuy();
  }
  if (name === 'pending') loadPending();
  if (name === 'awaitproof') loadAwaitProof();
  if (name === 'voucher') loadVouchers();
  if (name === 'byap') loadByAp();
  try { history.replaceState(null, '', name === 'create' ? '#' : '#' + name); } catch (e) {}
}
$('tabCreate').onclick = () => showTab('create');
$('tabCashBuy').onclick = () => showTab('cashbuy');
$('tabPending').onclick = () => showTab('pending');
$('tabAwaitProof').onclick = () => showTab('awaitproof');
$('tabVoucher').onclick = () => showTab('voucher');
$('tabByAp').onclick = () => showTab('byap');
$('btnCancelEdit').onclick = () => { editTarget = null; showTab(editReturnTab); };

function pageItems(page, pages) {
  if (pages <= 1) return [1];
  if (pages <= 7) return [...Array(pages)].map((_, i) => i + 1);
  const items = [1];
  const start = Math.max(2, page - 1);
  const end = Math.min(pages - 1, page + 1);
  if (start > 2) items.push('…');
  for (let i = start; i <= end; i++) items.push(i);
  if (end < pages - 1) items.push('…');
  items.push(pages);
  return items;
}
function renderPager(el, page, pages, onPage) {
  if (!el) return;
  const prev = `<button type="button" data-p="${page-1}" ${page<=1?'disabled':''}>&lt;</button>`;
  const next = `<button type="button" data-p="${page+1}" ${page>=pages?'disabled':''}>&gt;</button>`;
  const nums = pageItems(page, pages).map(n => n === '…'
    ? `<span style="padding:0 .2rem">…</span>`
    : `<button type="button" data-p="${n}" class="${n===page?'on':''}">${n}</button>`
  ).join('');
  el.innerHTML = prev + nums + next;
  el.querySelectorAll('button[data-p]').forEach(btn => {
    btn.onclick = () => {
      const p = Number(btn.dataset.p);
      if (p >= 1 && p <= pages) onPage(p);
    };
  });
}
function pageRangeText(board, page, size, shown) {
  const start = (page - 1) * size;
  return board.total ? `แสดง ${start + 1} - ${start + shown} จาก ${board.total} รายการ` : 'แสดง 0 รายการ';
}
function debounce(fn, ms) {
  let timer = null;
  return () => { clearTimeout(timer); timer = setTimeout(fn, ms); };
}
function slicePage(rows, page, size) {
  const pages = Math.max(1, Math.ceil(rows.length / size) || 1);
  const p = Math.min(Math.max(1, page), pages);
  const start = (p - 1) * size;
  return { rows: rows.slice(start, start + size), page: p, pages, start, end: Math.min(start + size, rows.length), total: rows.length };
}

let cashBuyRows = [];
let cashBuyPage = 1;
const CASH_BUY_PAGE_SIZE = 40;
let cashBuySelected = new Set(); // BILLNO keys scoped by acct|billno
let cashBuySettleAcct = null;
let cashBuySub = 'pending';
let cashHistRows = [];
let cashHistPage = 1;
let cashHistPages = 1;
let cashHistTotal = 0;
let cashHistSize = 25;

function setCashBuySub(name) {
  cashBuySub = name === 'history' ? 'history' : 'pending';
  document.querySelectorAll('#cashBuySeg [data-cb-sub]').forEach(b => {
    b.classList.toggle('on', b.dataset.cbSub === cashBuySub);
  });
  $('cashBuyPendingBlock')?.classList.toggle('hidden', cashBuySub !== 'pending');
  $('cashBuyHistoryBlock')?.classList.toggle('hidden', cashBuySub !== 'history');
  if (cashBuySub === 'history') {
    wireDatePickers($('cashBuyHistoryBlock'));
    loadCashHist();
  } else {
    loadCashBuy();
  }
}
document.querySelectorAll('#cashBuySeg [data-cb-sub]').forEach(b => {
  b.addEventListener('click', () => setCashBuySub(b.dataset.cbSub));
});

function cashBuyKey(row) {
  return `${String(row.ACCTNO || '').trim()}|${String(row.BILLNO || '').trim()}`;
}
function filteredCashBuy() {
  const q = ($('cbQ')?.value || '').trim().toLowerCase();
  if (!q) return cashBuyRows.slice();
  return cashBuyRows.filter(r => {
    const hay = `${r.ACCTNO || ''} ${r.ACCTNAME || ''} ${r.BILLNO || ''}`.toLowerCase();
    return hay.includes(q);
  });
}
function cashBuySelection() {
  const keys = [...cashBuySelected];
  const rows = cashBuyRows.filter(r => cashBuySelected.has(cashBuyKey(r)));
  const acct = rows.length ? String(rows[0].ACCTNO || '').trim() : '';
  const total = rows.reduce((s, r) => s + (Number(r.AFTERTAX) || 0), 0);
  return { keys, rows, acct, total };
}
function syncCashBuyStatus() {
  const { rows, total } = cashBuySelection();
  const el = $('cashBuyStatus');
  if (el) el.textContent = `เลือก ${rows.length} บิล · ยอดรวม ${fmtMoney(total)}`;
  const btn = $('btnOpenCashSettle');
  if (btn) btn.disabled = !WRITE_ENABLED || rows.length === 0;
}
function renderCashBuy() {
  const all = filteredCashBuy();
  const empty = $('cashBuyEmpty');
  if (empty) empty.classList.toggle('hidden', all.length > 0);
  const sliced = slicePage(all, cashBuyPage, CASH_BUY_PAGE_SIZE);
  cashBuyPage = sliced.page;
  renderPager($('cashBuyPager'), sliced.page, sliced.pages, (p) => { cashBuyPage = p; renderCashBuy(); });
  const selAcct = cashBuySelection().acct;
  $('cashBuyBody').innerHTML = sliced.rows.map(r => {
    const key = cashBuyKey(r);
    const acct = String(r.ACCTNO || '').trim();
    const lockedOther = selAcct && acct !== selAcct && !cashBuySelected.has(key);
    return `<tr>
      <td data-label=""><input type="checkbox" data-key="${esc(key)}" ${cashBuySelected.has(key) ? 'checked' : ''} ${lockedOther ? 'disabled' : ''} aria-label="เลือก ${esc(r.BILLNO)}"/></td>
      <td data-label="รหัสเจ้าหนี้">${esc(r.ACCTNO || '')}</td>
      <td data-label="ชื่อเจ้าหนี้">${esc(r.ACCTNAME || '')}</td>
      <td data-label="เลขที่บิล">${esc(r.BILLNO || '')}</td>
      <td data-label="วันที่บิล">${fmtDate(r.BILLDATE)}</td>
      <td class="num" data-label="ยอด (บาท)">${fmtMoney(r.AFTERTAX)}</td>
    </tr>`;
  }).join('') || `<tr><td colspan="6" class="empty">${all.length ? 'ไม่มีในหน้านี้' : 'ไม่มีบิลซื้อสดที่รอบันทึก'}</td></tr>`;
  $('cashBuyBody').querySelectorAll('input[type=checkbox][data-key]').forEach(cb => {
    cb.addEventListener('change', () => {
      const key = cb.dataset.key;
      if (cb.checked) {
        const row = cashBuyRows.find(r => cashBuyKey(r) === key);
        const acct = row ? String(row.ACCTNO || '').trim() : '';
        const cur = cashBuySelection().acct;
        if (cur && acct && cur !== acct) {
          cb.checked = false;
          alert('เลือกบิลเจ้าหนี้เดียวกันเท่านั้น');
          return;
        }
        cashBuySelected.add(key);
      } else {
        cashBuySelected.delete(key);
      }
      syncCashBuyStatus();
      renderCashBuy();
    });
  });
  syncCashBuyStatus();
}
async function loadCashBuy() {
  $('cashBuyBody').innerHTML = `<tr><td colspan="6" class="empty">กำลังโหลด…</td></tr>`;
  try {
    cashBuyRows = await api('/cash-buy/bills');
    cashBuySelected = new Set([...cashBuySelected].filter(k => cashBuyRows.some(r => cashBuyKey(r) === k)));
    cashBuyPage = 1;
    renderCashBuy();
  } catch (e) {
    $('cashBuyBody').innerHTML = `<tr><td colspan="6" class="err">${esc(e.message)}</td></tr>`;
  }
}
$('btnRefreshCashBuy')?.addEventListener('click', () => loadCashBuy());
$('cbQ')?.addEventListener('input', () => { cashBuyPage = 1; renderCashBuy(); });

function cashHistProofCell(r) {
  const imgs = Array.isArray(r.payment_images) ? r.payment_images : [];
  if (!imgs.length) return r.voucno ? '<span class="muted">—</span>' : '<span class="muted">—</span>';
  const first = imgs[0];
  const url = first.url || first.public_url || '';
  if (!url) return `<span class="muted">${imgs.length} รูป</span>`;
  return `<a href="${esc(url)}" target="_blank" rel="noopener">${imgs.length > 1 ? imgs.length + ' รูป' : 'ดูหลักฐาน'}</a>`;
}
function renderCashHist() {
  const empty = $('cashHistEmpty');
  if (empty) empty.classList.toggle('hidden', cashHistRows.length > 0);
  if ($('cashHistCount')) $('cashHistCount').textContent = `แสดง ${cashHistRows.length} รายการ`;
  if ($('cashHistTotal')) $('cashHistTotal').textContent = `ทั้งหมด ${cashHistTotal} รายการ`;
  renderPager($('cashHistPager'), cashHistPage, cashHistPages, (p) => {
    cashHistPage = p;
    loadCashHist({ keepPage: true });
  });
  $('cashHistBody').innerHTML = cashHistRows.map(r => {
    const billno = String(r.BILLNO || '').trim();
    const acct = String(r.ACCTNO || '').trim();
    const vouc = String(r.voucno || r.VOUCNO2 || '').trim();
    const status = r.pay_status || 'ชำระแล้ว';
    const badge = !vouc ? 'b-pending' : (r.has_proof ? 'b-done' : 'b-wait');
    return `<tr>
      <td data-label="รหัสเจ้าหนี้">${esc(acct)}</td>
      <td data-label="ชื่อเจ้าหนี้">${esc(r.ACCTNAME || '')}</td>
      <td data-label="เลขบิล">${esc(billno)}</td>
      <td data-label="วันที่บิล">${fmtDate(r.BILLDATE)}</td>
      <td class="num" data-label="ยอด (บาท)">${fmtMoney(r.AFTERTAX)}</td>
      <td data-label="วันที่ชำระ">${r.pay_date ? fmtDate(r.pay_date) : '—'}</td>
      <td data-label="ผู้บันทึก">${esc(r.issuer_label || '—')}</td>
      <td data-label="บัญชีที่จ่าย">${esc(r.pay_bank_label || '—')}</td>
      <td data-label="ใบสำคัญจ่าย">${vouc ? `${esc(vouc)} · ${cashHistProofCell(r)}` : '<span class="muted">ไม่มี</span>'}</td>
      <td data-label="สถานะ"><span class="badge ${badge}">${esc(status)}</span></td>
      <td data-label=""><button type="button" class="btn sm soft" data-open-recv="${esc(billno)}" data-acct="${esc(acct)}">ดูบิลซื้อ</button></td>
    </tr>`;
  }).join('') || `<tr><td colspan="11" class="empty">${cashHistTotal ? 'ไม่มีในหน้านี้' : 'ไม่พบประวัติซื้อสด'}</td></tr>`;
  $('cashHistBody').querySelectorAll('[data-open-recv]').forEach(btn => {
    btn.addEventListener('click', () => openHqReceiveBill(btn.dataset.openRecv, btn.dataset.acct));
  });
}
async function loadCashHist({ keepPage } = {}) {
  if (!keepPage) cashHistPage = 1;
  cashHistSize = Number(($('cbHistSize')?.value || '25')) || 25;
  const q = ($('cbHistQ')?.value || '').trim();
  const dateFrom = ($('cbHistFrom')?.value || '').trim();
  const dateTo = ($('cbHistTo')?.value || '').trim();
  const params = new URLSearchParams({
    page: String(cashHistPage),
    page_size: String(cashHistSize),
  });
  if (q) params.set('q', q);
  if (dateFrom) params.set('date_from', dateFrom);
  if (dateTo) params.set('date_to', dateTo);
  $('cashHistBody').innerHTML = `<tr><td colspan="11" class="empty">กำลังโหลด…</td></tr>`;
  try {
    const data = await api('/cash-buy/history?' + params.toString());
    cashHistRows = data.items || [];
    cashHistTotal = Number(data.total || 0);
    cashHistPage = Number(data.page || cashHistPage) || 1;
    cashHistPages = Number(data.pages || 1) || 1;
    cashHistSize = Number(data.page_size || cashHistSize) || 25;
    if ($('cbHistSize')) $('cbHistSize').value = String(cashHistSize);
    renderCashHist();
  } catch (e) {
    $('cashHistBody').innerHTML = `<tr><td colspan="11" class="err">${esc(e.message)}</td></tr>`;
  }
}
async function openHqReceiveBill(billno, acctno) {
  const bn = String(billno || '').trim();
  if (!bn) { alert('ไม่มีเลขบิล'); return; }
  try {
    const res = await fetch('/pay-notes/_shell/switch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      credentials: 'same-origin',
      body: JSON.stringify({ service_id: 'hq-receive' }),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.message || data.error || 'เปิดคีย์สินค้าเข้าไม่สำเร็จ');
    let url = data.url || '/hq-receive/';
    const join = url.includes('?') ? '&' : '?';
    const extra = new URLSearchParams({ tab: 'history', q: bn, open: '1' });
    if (acctno) extra.set('acctno', String(acctno).trim());
    window.open(url + join + extra.toString(), '_blank', 'noopener');
  } catch (e) {
    alert(e.message || 'เปิดคีย์สินค้าเข้าไม่สำเร็จ');
  }
}
$('btnRefreshCashHist')?.addEventListener('click', () => loadCashHist());
$('btnSearchCashHist')?.addEventListener('click', () => loadCashHist());
$('cbHistSize')?.addEventListener('change', () => loadCashHist());
$('cbHistQ')?.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') { e.preventDefault(); loadCashHist(); }
});

async function loadCashVendorBanks(acctno, selectedId) {
  const banks = await api('/banks?acctno=' + encodeURIComponent(acctno));
  renderBankOptions($('cbVendorBank'), banks, selectedId);
  return banks;
}
function initCashPayBankSelect(acctno) {
  const sel = $('cbPayBank');
  if (!sel) return;
  sel.innerHTML = (COMPANY_PAY_ACCOUNTS || []).map(a =>
    `<option value="${esc(a.key)}">${esc(a.label)}</option>`
  ).join('');
  sel.value = defaultPayBankForAcct(acctno);
}
async function openCashSettle() {
  if (!WRITE_ENABLED) { alert('KSS write ปิดอยู่'); return; }
  if (reopenIfPaySaving('dlgCashBuy')) return;
  const { rows, acct, total } = cashBuySelection();
  if (!rows.length) { alert('เลือกบิลอย่างน้อย 1'); return; }
  cashBuySettleAcct = { acctno: acct, acctname: String(rows[0].ACCTNAME || '').trim(), rows, total };
  $('cbSettleAcct').textContent = acct;
  $('cbSettleName').textContent = cashBuySettleAcct.acctname || '—';
  $('cbSettleCount').textContent = String(rows.length);
  $('cbSettleAmt').textContent = fmtMoney(total);
  $('cbSettleBills').textContent = rows.map(r => r.BILLNO).join(', ');
  $('cbChkdate').value = todayISO();
  $('cbRemarkExtra').value = '';
  $('cbSettleMsg').innerHTML = '';
  $('cbBankForm').classList.add('hidden');
  initCashPayBankSelect(acct);
  try {
    await loadCashVendorBanks(acct);
  } catch (e) {
    $('cbSettleMsg').innerHTML = `<p class="err">${esc(e.message)}</p>`;
  }
  wireDatePickers($('dlgCashBuy'));
  $('dlgCashBuy').showModal();
}
$('btnOpenCashSettle')?.addEventListener('click', () => openCashSettle());
$('btnCloseCashBuy')?.addEventListener('click', () => $('dlgCashBuy').close());
$('btnCancelCashBuy')?.addEventListener('click', () => $('dlgCashBuy').close());
$('btnCbAddBank')?.addEventListener('click', () => {
  $('cbBankForm').classList.remove('hidden');
  $('cbNewBankName').value = '';
  $('cbNewAcctName').value = '';
  $('cbNewAcctNo').value = '';
  $('cbNewBankBranch').value = '';
});
$('btnCbCancelBank')?.addEventListener('click', () => $('cbBankForm').classList.add('hidden'));
$('btnCbSaveBank')?.addEventListener('click', async () => {
  if (!cashBuySettleAcct) return;
  const name = $('cbNewBankName').value.trim();
  const holder = $('cbNewAcctName').value.trim();
  const number = $('cbNewAcctNo').value.trim();
  if (!name || !holder || !number) { alert('กรอกธนาคาร ชื่อบัญชี และเลขบัญชี'); return; }
  try {
    const saved = await api('/banks', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        acctno: cashBuySettleAcct.acctno,
        bank_name: name,
        bank_account_name: holder,
        bank_account_number: number,
        bank_branch: $('cbNewBankBranch').value.trim(),
        account_type: 'savings',
        is_default: true,
      }),
    });
    await loadCashVendorBanks(cashBuySettleAcct.acctno, saved.bank_id);
    $('cbBankForm').classList.add('hidden');
  } catch (e) {
    alert(e.message || 'บันทึกบัญชีไม่สำเร็จ');
  }
});
$('btnConfirmCashBuy')?.addEventListener('click', async () => {
  if (!WRITE_ENABLED) { $('cbSettleMsg').innerHTML = '<p class="err">KSS write ปิดอยู่</p>'; return; }
  if (!cashBuySettleAcct || isPaySaving('dlgCashBuy')) return;
  const bankId = $('cbVendorBank').value.trim();
  if (!bankId) { $('cbSettleMsg').innerHTML = '<p class="err">เลือกบัญชีปลายทาง</p>'; return; }
  const chkdate = $('cbChkdate').value.trim();
  if (!chkdate) { $('cbSettleMsg').innerHTML = '<p class="err">กรอกวันที่โอน</p>'; return; }
  const payBank = $('cbPayBank').value.trim();
  if (!payBank) { $('cbSettleMsg').innerHTML = '<p class="err">เลือกบัญชีต้นทาง</p>'; return; }
  const billnos = cashBuySettleAcct.rows.map(r => String(r.BILLNO || '').trim()).filter(Boolean);
  const payload = {
    acctno: cashBuySettleAcct.acctno,
    acctname: cashBuySettleAcct.acctname,
    billnos,
    bank_id: bankId,
    pay_bank: payBank,
    chkdate,
    settle_method: 'transfer',
    remark_extra: ($('cbRemarkExtra').value || '').trim() || null,
  };
  $('cbSettleMsg').innerHTML = '';
  const ok = await confirmPay({
    title: 'ยืนยันบันทึกจ่ายบิลซื้อสด',
    rows: [
      ['รหัสเจ้าหนี้', payload.acctno],
      ['เลขใบวางบิล', 'ระบบออกเลขให้หลังบันทึก'],
      ['เลขบิล', billnos.join(', ')],
      ['วิธีชำระ', settleLabel(payload.settle_method)],
    ],
    amountLabel: 'ยอดเงิน',
    amount: cashBuySettleAcct.total,
    note: 'กดยืนยันเมื่อจ่ายเงินจริงแล้วเท่านั้น',
    okLabel: 'ยืนยันบันทึกการจ่าย',
  });
  if (!ok) return;
  setPayState('dlgCashBuy', 'saving');
  try {
    $('cbSettleMsg').innerHTML = '<p class="muted">กำลังบันทึก…</p>';
    const res = await api('/cash-buy/settle', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload),
    });
    cashBuySelected = new Set();
    cashBuySettleAcct = null;
    $('cbSettleMsg').innerHTML = `<p class="ok">บันทึกแล้ว · ${esc(res.voucno || '')} · ไปแนบสลิป</p>`;
    setTimeout(() => { setPayState('dlgCashBuy', ''); $('dlgCashBuy').close(); showTab('awaitproof'); }, 700);
  } catch (e) {
    setPayState('dlgCashBuy', '');
    $('cbSettleMsg').innerHTML = `<p class="err">${esc(e.message)}</p>`;
  }
});

async function loadPending() {
  $('pendingBody').innerHTML = `<tr><td colspan="9" class="empty">กำลังโหลด…</td></tr>`;
  try {
    pendingRows = await api('/pending');
    renderPending();
  } catch (e) {
    $('pendingBody').innerHTML = `<tr><td colspan="9" class="err">${esc(e.message)}</td></tr>`;
  }
}
function pendingNet(r) {
  return Math.max(0, Number(r.BILLAMT || 0) - Number((r.reminder || {}).discount_amount || 0));
}
function filteredPending() {
  const q = ($('pfQ').value || '').trim().toLowerCase();
  const due = ($('pfDue').value || '').trim();
  const billMonth = ($('pfBillMonth').value || '').trim();
  const method = ($('pfMethod') && $('pfMethod').value) || '';
  let rows = pendingRows.filter(r => {
    const st = pendingStatus(r);
    if (pendingBucket !== 'all' && st.bucket !== pendingBucket) return false;
    if (due && remDue(r) !== due) return false;
    if (billMonth && remBillMonth(r) !== billMonth) return false;
    if (method && noteSettleMethod(r) !== method) return false;
    if (q) {
      const hay = [r.acctno, r.acctname, r.noteno, remDue(r), remarkSearchHay(r), settleLabel(noteSettleMethod(r))].map(x => String(x||'').toLowerCase()).join(' ');
      if (!hay.includes(q)) return false;
    }
    return true;
  });
  rows.sort(comparePending);
  return rows;
}
function renderKpis() {
  const groups = {all: pendingRows, overdue: [], today: [], soon: []};
  pendingRows.forEach(r => {
    const b = pendingStatus(r).bucket;
    if (groups[b]) groups[b].push(r);
  });
  const line = (rows) => `${rows.length} รายการ · ${fmtMoney(rows.reduce((s, r) => s + pendingNet(r), 0))} บาท`;
  $('kpiAll').textContent = line(groups.all);
  $('kpiOverdue').textContent = line(groups.overdue);
  $('kpiToday').textContent = line(groups.today);
  $('kpiSoon').textContent = line(groups.soon);
  document.querySelectorAll('.kpi[data-bucket]').forEach(el => {
    el.classList.toggle('on', el.dataset.bucket === pendingBucket);
  });
}
function renderPending() {
  renderKpis();
  renderPendingSortIcons();
  const all = filteredPending();
  const pg = slicePage(all, pendingPage, PAGE_SIZE);
  pendingPage = pg.page;
  $('pendingEmpty').classList.toggle('hidden', pg.total !== 0);
  $('pendingBody').innerHTML = pg.rows.map(r => {
    const st = pendingStatus(r);
    return `<tr>
      <td data-label="รหัสเจ้าหนี้">${esc(r.acctno)}</td>
      <td data-label="เลขใบวางบิล">${notenoCellHtml(r)}</td>
      <td class="num" data-label="ยอดที่ต้องจ่าย">${fmtMoney(pendingNet(r))} บาท</td>
      <td data-label="กำหนดชำระ">${fmtDate(remDue(r))}</td>
      <td data-label="เตือนโอน KBIZ">${kbizPendingCell(r)}</td>
      <td data-label="วิธีชำระ">${settleBadge(noteSettleMethod(r))}</td>
      <td data-label="หมายเหตุ">${esc(formatRemarkShort(r))}</td>
      <td data-label="สถานะ"><span class="badge ${st.cls}">${st.label}</span></td>
      <td class="td-actions" data-label=""><div class="row-actions">
        <button type="button" class="btn sm outline" data-open="${esc(keyOf(r))}">ดู</button>
      </div></td>
    </tr>`;
  }).join('');
  renderPager($('pendingPager'), pg.page, pg.pages, p => { pendingPage = p; renderPending(); });
}
document.querySelectorAll('.kpi[data-bucket]').forEach(btn => {
  btn.onclick = () => { pendingBucket = btn.dataset.bucket; pendingPage = 1; renderPending(); };
});
$('btnRefreshPending').onclick = loadPending;
restorePendingSort();
renderPendingSortIcons();
['pfQ','pfDue','pfBillMonth','pfMethod'].forEach(id => {
  const el = $(id);
  if (!el) return;
  const ev = (el.type === 'date' || el.type === 'month' || el.tagName === 'SELECT') ? 'change' : 'input';
  el.addEventListener(ev, () => { pendingPage = 1; renderPending(); });
});
document.querySelectorAll('th[data-psort]').forEach(th => {
  th.addEventListener('click', () => togglePendingSort(th.dataset.psort));
  th.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); togglePendingSort(th.dataset.psort); }
  });
});
$('pendingBody').addEventListener('click', (e) => {
  const open = e.target.closest('[data-open]');
  if (open) openDetailByKey(open.dataset.open, {canPay: true});
});

async function loadAwaitProof() {
  const seq = ++awaitProofSeq;
  $('awaitProofEmpty').classList.add('hidden');
  $('awaitProofBody').innerHTML = `<tr><td colspan="8" class="empty">กำลังโหลด…</td></tr>`;
  const params = new URLSearchParams({
    proof: 'awaiting', page: String(awaitProofPage), page_size: String(PAGE_SIZE),
    q: ($('afQ').value || '').trim(), bill_month: ($('afBillMonth').value || '').trim(),
  });
  try {
    const board = await api('/vouchered?' + params.toString());
    if (seq !== awaitProofSeq) return; // a newer search / page request is on its way
    awaitProofBoard = board;
    awaitProofRows = board.items;
    awaitProofPage = board.page;
    renderAwaitProof();
  } catch (e) {
    if (seq !== awaitProofSeq) return;
    $('awaitProofBody').innerHTML = `<tr><td colspan="8" class="err">${esc(e.message)}</td></tr>`;
  }
}
function renderAwaitProof() {
  $('awaitProofEmpty').classList.toggle('hidden', awaitProofBoard.total !== 0);
  $('awaitProofCount').textContent = pageRangeText(awaitProofBoard, awaitProofPage, PAGE_SIZE, awaitProofRows.length);
  $('awaitProofBody').innerHTML = awaitProofRows.map(r => `<tr>
    <td data-label="เลขใบสำคัญจ่าย"><button type="button" class="linkish" data-open="${esc(keyOf(r))}">${esc(r.voucno || '—')}</button></td>
    <td data-label="รหัสเจ้าหนี้">${esc(r.acctno)}</td>
    <td data-label="เลขใบวางบิล">${notenoCellHtml(r)}</td>
    <td data-label="วันที่จ่าย">${fmtDate(voucDate(r))}</td>
    <td data-label="หมายเหตุ">${esc(formatRemarkShort(r))}</td>
    <td class="num" data-label="ยอดจ่าย">${fmtMoney(r.NETAMT != null ? r.NETAMT : r.BILLAMT)}</td>
    <td data-label="วิธีชำระ">${esc(settleLabel(r.settle_method))}</td>
    <td class="td-actions" data-label=""><div class="row-actions">
      <button type="button" class="btn sm primary" data-open="${esc(keyOf(r))}" data-upload="1">แนบหลักฐาน</button>
      ${WRITE_ENABLED ? `<button type="button" class="btn sm danger" data-cancel-pay="${esc(keyOf(r))}">ยกเลิกการชำระ</button>` : ''}
    </div></td>
  </tr>`).join('');
  renderPager($('awaitProofPager'), awaitProofPage, awaitProofBoard.pages, p => { awaitProofPage = p; loadAwaitProof(); });
}
$('btnRefreshAwaitProof').onclick = loadAwaitProof;
$('afQ').addEventListener('input', debounce(() => { awaitProofPage = 1; loadAwaitProof(); }, 280));
$('afBillMonth')?.addEventListener('change', () => { awaitProofPage = 1; loadAwaitProof(); });
$('awaitProofBody').addEventListener('click', (e) => {
  const cancelPay = e.target.closest('[data-cancel-pay]');
  if (cancelPay) {
    openCancelPayByKey(cancelPay.dataset.cancelPay, {row: rowIn(awaitProofRows, cancelPay.dataset.cancelPay)});
    return;
  }
  const open = e.target.closest('[data-open]');
  if (open) openDetailByKey(open.dataset.open, {
    awaitProof: true, canUpload: !!open.dataset.upload, row: rowIn(awaitProofRows, open.dataset.open),
  });
});

async function loadVouchers() {
  const seq = ++voucherSeq;
  $('voucherEmpty').classList.add('hidden');
  $('voucherBody').innerHTML = `<tr><td colspan="8" class="empty">กำลังโหลด…</td></tr>`;
  const params = new URLSearchParams({
    proof: 'done', page: String(voucherPage), page_size: String(voucherPageSize),
    q: ($('vfQ').value || '').trim(), bill_month: ($('vfBillMonth').value || '').trim(),
    date_from: ($('vfFrom').value || '').trim(), date_to: ($('vfTo').value || '').trim(),
    method: $('vfMethod').value,
  });
  try {
    const board = await api('/vouchered?' + params.toString());
    if (seq !== voucherSeq) return; // a newer search / page request is on its way
    voucherBoard = board;
    voucherRows = board.items;
    voucherPage = board.page;
    renderVouchers();
  } catch (e) {
    if (seq !== voucherSeq) return;
    $('voucherBody').innerHTML = `<tr><td colspan="8" class="err">${esc(e.message)}</td></tr>`;
  }
}
function voucDate(r) { return String(r.VOUCDATE || '').slice(0, 10); }
function renderVouchers() {
  $('voucherTotal').textContent = `ทั้งหมด ${voucherBoard.total_all} รายการ`;
  $('voucherEmpty').classList.toggle('hidden', voucherBoard.total !== 0);
  $('voucherCount').textContent = pageRangeText(voucherBoard, voucherPage, voucherPageSize, voucherRows.length);
  $('voucherBody').innerHTML = voucherRows.map(r => `<tr>
    <td data-label="เลขใบสำคัญจ่าย"><button type="button" class="linkish" data-open="${esc(keyOf(r))}">${esc(r.voucno || '—')}</button></td>
    <td data-label="รหัสเจ้าหนี้">${esc(r.acctno)}</td>
    <td data-label="เลขใบวางบิล">${notenoCellHtml(r)}</td>
    <td data-label="วันที่จ่าย">${fmtDate(voucDate(r))}</td>
    <td data-label="หมายเหตุ">${esc(formatRemarkShort(r))}</td>
    <td class="num" data-label="ยอดจ่าย">${fmtMoney(r.NETAMT != null ? r.NETAMT : r.BILLAMT)}</td>
    <td data-label="วิธีชำระ">${esc(settleLabel(r.settle_method))}</td>
    <td class="td-actions" data-label=""><div class="row-actions">
      <button type="button" class="btn sm outline" data-open="${esc(keyOf(r))}">ดู</button>
      ${WRITE_ENABLED ? `<button type="button" class="btn sm outline" data-open="${esc(keyOf(r))}" data-upload="1">อัปเดตรูป</button>` : ''}
      <button type="button" class="btn sm outline" data-print="${esc(keyOf(r))}">พิมพ์</button>
    </div></td>
  </tr>`).join('');
  renderPager($('voucherPager'), voucherPage, voucherBoard.pages, p => { voucherPage = p; loadVouchers(); });
}
function clearVoucherFilters() {
  $('vfQ').value = ''; $('vfFrom').value = ''; $('vfTo').value = '';
  $('vfMethod').value = ''; $('vfBillMonth').value = '';
  voucherPage = 1; loadVouchers();
}
$('btnClearVoucherFilters').onclick = clearVoucherFilters;
$('vfSize').onchange = () => { voucherPageSize = Number($('vfSize').value || 10); voucherPage = 1; loadVouchers(); };
['vfQ','vfFrom','vfTo','vfMethod','vfBillMonth'].forEach(id => {
  const el = $(id);
  const reload = () => { voucherPage = 1; loadVouchers(); };
  const picks = el.tagName === 'SELECT' || el.type === 'date' || el.type === 'month';
  el.addEventListener(picks ? 'change' : 'input', picks ? reload : debounce(reload, 280));
});
$('voucherBody').addEventListener('click', (e) => {
  const printBtn = e.target.closest('[data-print]');
  if (printBtn) {
    openDetailByKey(printBtn.dataset.print, {voucher: true, print: true, row: rowIn(voucherRows, printBtn.dataset.print)});
    return;
  }
  const open = e.target.closest('[data-open]');
  if (open) openDetailByKey(open.dataset.open, {
    voucher: true, canUpload: !!open.dataset.upload, row: rowIn(voucherRows, open.dataset.open),
  });
});

async function loadByAp() {
  if (!byApVendor) {
    $('byApBody').innerHTML = '';
    $('byApEmpty').classList.remove('hidden');
    $('byApEmpty').textContent = 'เลือกเจ้าหนี้เพื่อดูรายการ';
    $('byApCount').textContent = 'แสดง 0 รายการ';
    $('byApPager').innerHTML = '';
    return;
  }
  $('byApBody').innerHTML = `<tr><td colspan="7" class="empty">กำลังโหลด…</td></tr>`;
  try {
    byApRows = await api('/notes?acctno=' + encodeURIComponent(byApVendor.acctno));
    renderByAp();
  } catch (e) {
    $('byApBody').innerHTML = `<tr><td colspan="7" class="err">${esc(e.message)}</td></tr>`;
  }
}
function filteredByAp() {
  const billMonth = ($('byApBillMonth').value || '').trim();
  if (!billMonth) return byApRows;
  return byApRows.filter(r => remBillMonth(r) === billMonth);
}
function renderByAp() {
  const all = filteredByAp();
  const pg = slicePage(all, byApPage, PAGE_SIZE);
  byApPage = pg.page;
  $('byApEmpty').classList.toggle('hidden', pg.total !== 0);
  $('byApCount').textContent = pg.total ? `แสดง ${pg.start + 1} - ${pg.end} จาก ${pg.total} รายการ` : 'แสดง 0 รายการ';
  $('byApBody').innerHTML = pg.rows.map(r => {
    const actions = r.is_editable
      ? `<button type="button" class="btn sm outline" data-edit="${esc(keyOf(r))}">แก้ไข</button>
         ${WRITE_ENABLED ? `<button type="button" class="btn sm danger" data-cancel="${esc(keyOf(r))}">ยกเลิก</button>` : ''}
         <button type="button" class="btn sm outline" data-open="${esc(keyOf(r))}">ดู</button>`
      : `<button type="button" class="btn sm outline" data-open="${esc(keyOf(r))}">ดู</button>`;
    return `<tr>
      <td data-label="เลขใบวางบิล">${notenoCellHtml(r)}</td>
      <td data-label="เลขใบสำคัญจ่าย">${esc(r.voucno || '—')}</td>
      <td class="num" data-label="ยอดสุทธิ">${fmtMoney(netAmt(r))}</td>
      <td data-label="กำหนดชำระ">${fmtDate(remDue(r), true)}</td>
      <td data-label="หมายเหตุ">${esc(formatRemarkShort(r))}</td>
      <td data-label="สถานะ">${workflowBadge(r)}</td>
      <td class="td-actions" data-label=""><div class="row-actions">${actions}</div></td>
    </tr>`;
  }).join('');
  renderPager($('byApPager'), pg.page, pg.pages, p => { byApPage = p; renderByAp(); });
}
$('btnRefreshByAp').onclick = loadByAp;
$('byApBillMonth')?.addEventListener('change', () => { byApPage = 1; renderByAp(); });
$('byApBody').addEventListener('click', (e) => {
  const edit = e.target.closest('[data-edit]');
  if (edit) { openEditNote(edit.dataset.edit, 'byap'); return; }
  const cancel = e.target.closest('[data-cancel]');
  if (cancel) { cancelNoteByKey(cancel.dataset.cancel, 'byap'); return; }
  const open = e.target.closest('[data-open]');
  if (open) openDetailByKey(open.dataset.open);
});

let byApVendorTimer = null;
async function searchByApVendors() {
  const q = $('byApVendorQ').value.trim();
  if (!q) { $('byApVendorResults').classList.add('hidden'); return; }
  $('byApVendorResults').classList.remove('hidden');
  $('byApVendorResults').innerHTML = '<div class="muted" style="padding:.6rem">กำลังค้นหา…</div>';
  try {
    const rows = await api('/vendors?q=' + encodeURIComponent(q));
    $('byApVendorResults').innerHTML = rows.map(v =>
      `<button type="button" data-acct="${esc(v.acctno)}" data-name="${esc(v.acctname)}">${esc(v.acctno)} — ${esc(v.acctname)}</button>`
    ).join('') || '<div class="muted" style="padding:.6rem">ไม่พบ</div>';
    $('byApVendorResults').querySelectorAll('button[data-acct]').forEach(b => {
      b.onclick = () => pickByApVendor(b.dataset.acct, b.dataset.name);
    });
  } catch (e) { $('byApVendorResults').innerHTML = `<div class="err" style="padding:.6rem">${esc(e.message)}</div>`; }
}
function pickByApVendor(acctno, acctname) {
  byApVendor = {acctno, acctname};
  $('byApPicked').textContent = `${acctno} — ${acctname}`;
  $('byApPicked').classList.remove('hidden');
  $('byApVendorResults').classList.add('hidden');
  byApPage = 1;
  loadByAp();
}
$('byApVendorQ').addEventListener('input', () => {
  clearTimeout(byApVendorTimer);
  byApVendorTimer = setTimeout(searchByApVendors, 280);
});

function rowIn(rows, key) { return rows.find(r => keyOf(r) === key); }
function findRow(key) {
  const all = [...pendingRows, ...awaitProofRows, ...voucherRows, ...byApRows];
  return all.find(r => keyOf(r) === key);
}
function thumbsHtml(images, opts) {
  opts = opts || {};
  const list = (images || []).filter(x => x && (x.url || x.path));
  if (!list.length) return opts.emptyHtml != null ? opts.emptyHtml : '<p class="muted">ไม่มีรูป</p>';
  const canDelete = !!opts.canDelete;
  const allowLast = !!opts.allowDeleteLast;
  return list.map(img => {
    const url = esc(img.url || '');
    const name = String(img.name || img.path || '');
    const path = esc(img.path || '');
    let body = '';
    if (/\.pdf$/i.test(name)) body = `<a class="file-chip" href="${url}" target="_blank" rel="noopener">${esc(name)}</a>`;
    else body = url ? `<a href="${url}" target="_blank" rel="noopener"><img src="${url}" alt=""/></a>` : '';
    if (!body) return '';
    if (!canDelete || !img.path) return body;
    const lastOnly = !allowLast && list.length <= 1;
    const title = lastOnly ? 'ต้องมีอย่างน้อย 1 รูป' : 'ลบรูปนี้';
    return `<span class="thumb-item">${body}<button type="button" class="thumb-del" data-del-path="${path}" title="${esc(title)}" aria-label="${esc(title)}" ${lastOnly ? 'disabled' : ''}>×</button></span>`;
  }).join('');
}
function billMonthLabel(bills) {
  const months = [];
  (bills || []).forEach(b => {
    const s = String(b.BILLDATE || '').slice(0, 7);
    if (s.length === 7 && !months.includes(s)) months.push(s);
  });
  months.sort();
  const fmt = (ym) => {
    const [y, m] = ym.split('-');
    return `${Number(m)}/${y}`;
  };
  if (!months.length) return '';
  if (months.length === 1) return fmt(months[0]);
  return `${fmt(months[0])} – ${fmt(months[months.length - 1])}`;
}
function suggestBillMonthYm(bills) {
  const months = [];
  (bills || []).forEach(b => {
    const s = String(b.BILLDATE || '').slice(0, 7);
    if (s.length === 7 && !months.includes(s)) months.push(s);
  });
  months.sort();
  return months.length ? months[months.length - 1] : '';
}
const _REMARK_RE = /^(.+?)-บิลเดือน\s+(\d{1,2})\/(\d{4})(?:\s*\/\s*(.+))?$/;
function parseRemark(rem) {
  rem = rem || {};
  let billMonth = String(rem.bill_month || '').slice(0, 7);
  let remarkExtra = String(rem.remark_extra || '').trim();
  if (!billMonth && rem.remark) {
    const m = String(rem.remark).trim().match(_REMARK_RE);
    if (m) {
      billMonth = `${m[3]}-${String(m[2]).padStart(2, '0')}`;
      if (!remarkExtra && m[4]) remarkExtra = m[4].trim();
    } else if (!remarkExtra) {
      remarkExtra = String(rem.remark || '').trim();
    }
  }
  return { billMonth, remarkExtra };
}
function composeRemarkPreview(acctno, billMonth, remarkExtra) {
  const acct = String(acctno || '').trim();
  const extra = String(remarkExtra || '').trim();
  if (billMonth) {
    const [y, m] = billMonth.split('-');
    const label = `${acct}-บิลเดือน ${Number(m)}/${y}`;
    return extra ? `${label} / ${extra}` : label;
  }
  return extra;
}
function getRemarkEls(prefix) {
  return {
    ap: $(prefix + 'RemarkAp'),
    month: $(prefix + 'BillMonth'),
    extraToggle: $(prefix + 'RemarkExtraToggle'),
    extraWrap: $(prefix + 'RemarkExtraWrap'),
    extra: $(prefix + 'RemarkExtra'),
    preview: $(prefix + 'RemarkPreview'),
  };
}
function syncRemarkPreview(prefix, acctno) {
  const els = getRemarkEls(prefix);
  if (!els.preview) return;
  const composed = composeRemarkPreview(acctno, els.month?.value || '', els.extra?.value || '');
  els.preview.textContent = composed
    ? `ตัวอย่าง: ${composed}`
    : 'เก็บในระบบชำระเจ้าหนี้เท่านั้น · ไม่เขียนลง KSS';
}
function fillRemarkForm(prefix, rem, acctno) {
  const els = getRemarkEls(prefix);
  const parsed = parseRemark(rem);
  if (els.ap) els.ap.textContent = acctno || '—';
  if (els.month) els.month.value = parsed.billMonth || '';
  const hasExtra = !!parsed.remarkExtra;
  if (els.extraToggle) els.extraToggle.checked = hasExtra;
  if (els.extraWrap) els.extraWrap.classList.toggle('hidden', !hasExtra);
  if (els.extra) els.extra.value = parsed.remarkExtra || '';
  syncRemarkPreview(prefix, acctno);
}
function readRemarkForm(prefix) {
  const els = getRemarkEls(prefix);
  const billMonth = (els.month?.value || '').trim();
  const remarkExtra = els.extraToggle?.checked ? (els.extra?.value || '').trim() : '';
  return { bill_month: billMonth || null, remark_extra: remarkExtra };
}
function resetRemarkForm(prefix, acctno) {
  fillRemarkForm(prefix, {}, acctno || '');
}
function remBillMonth(r) {
  const bm = (r.reminder || {}).bill_month;
  return bm ? String(bm).slice(0, 7) : '';
}
function formatBillMonthDisplay(ym) {
  if (!ym || ym.length < 7) return '';
  const [y, m] = ym.split('-');
  return `${Number(m)}/${y}`;
}
function formatRemarkShort(r) {
  const rem = r.reminder || {};
  const acctno = r.acctno || '';
  const bm = remBillMonth(r);
  if (bm) {
    const extra = String(rem.remark_extra || '').trim();
    const base = `${acctno} ${formatBillMonthDisplay(bm)}`;
    return extra ? `${base} / ${extra.slice(0, 24)}${extra.length > 24 ? '…' : ''}` : base;
  }
  const text = String(rem.remark || '').trim();
  if (!text) return '—';
  return text.length > 40 ? `${text.slice(0, 40)}…` : text;
}
function remarkSearchHay(r) {
  const rem = r.reminder || {};
  const bm = remBillMonth(r);
  return [
    r.acctno, rem.remark, rem.remark_extra,
    bm, formatBillMonthDisplay(bm),
  ].map(x => String(x || '').toLowerCase()).join(' ');
}
function wireRemarkForm(prefix, acctnoGetter) {
  const els = getRemarkEls(prefix);
  const sync = () => syncRemarkPreview(prefix, typeof acctnoGetter === 'function' ? acctnoGetter() : acctnoGetter);
  els.extraToggle?.addEventListener('change', () => {
    if (els.extraWrap) els.extraWrap.classList.toggle('hidden', !els.extraToggle.checked);
    if (!els.extraToggle.checked && els.extra) els.extra.value = '';
    sync();
  });
  els.month?.addEventListener('change', sync);
  els.extra?.addEventListener('input', sync);
}
wireRemarkForm('note', () => picked?.acctno || '');
wireRemarkForm('edit', () => editTarget?.acctno || '');
function renderDetBills(det) {
  const bills = (det && det.bills) || [];
  const due = String(((det.reminder || {}).due_date) || remDue(detailRow || {}) || '').slice(0, 10);
  const totals = (det && det.totals) || {};
  if (!bills.length) {
    $('detBills').innerHTML = '<p class="muted">ไม่พบบิลซื้อในโน้ตนี้</p>';
    $('detBillSum').innerHTML = '';
    return;
  }
  const rows = bills.map(b => `<tr class="bill-row">
      <td data-label="วันที่บิล">${fmtDate(b.BILLDATE)}</td>
      <td data-label="เลขที่บิล">${esc(b.BILLNO)}</td>
      <td class="num" data-label="จำนวนเงิน">${fmtMoney(b.AFTERTAX)}</td>
      <td data-label="กำหนดชำระ">${fmtDate(due)}</td>
    </tr>`).join('');
  $('detBills').innerHTML = `
    <h3 style="margin:1rem 0 .4rem;font-size:.95rem">รายละเอียดบิลซื้อ</h3>
    <div class="table-wrap">
      <table class="det-bills">
        <thead><tr>
          <th>วันที่บิล</th><th>เลขที่บิล</th>
          <th class="num">จำนวนเงิน</th><th>กำหนดชำระ</th>
        </tr></thead>
        <tbody>${rows}</tbody>
      </table>
    </div>`;
  const rem = (det && det.reminder) || (detailRow && detailRow.reminder) || {};
  const extraDisc = Number(totals.pay_discount || 0);
  const disc = Number(extraDisc > 0 ? totals.note_discount : (totals.discount || 0));
  const net = Number(totals.netamt != null ? totals.netamt : 0);
  $('detBillSum').innerHTML = `<div class="det-sum">
    <div class="pay-line"><span>จำนวนบิล</span><strong>${totals.billcnt || bills.length} ฉบับ</strong></div>
    <div class="pay-line"><span>จำนวนเงินรวม</span><strong>${fmtMoney(totals.billamt)}</strong></div>
    <div class="pay-line"><span>ส่วนลด</span><strong>${esc(formatDiscountLabel(rem, disc))}</strong></div>
    ${extraDisc > 0 ? `<div class="pay-line"><span>ส่วนลด ณ วันชำระเงิน</span><strong>${fmtMoney(extraDisc)}</strong></div>` : ''}
    <div class="pay-line pay-net"><span>ยอดสุทธิ</span><strong>${fmtMoney(net)}</strong></div>
    ${totals.paid_amt != null ? `<div class="pay-line"><span>ยอดจ่ายจริง</span><strong>${fmtMoney(totals.paid_amt)}</strong></div>` : ''}
    ${totals.net_text ? `<div class="muted" style="margin-top:.35rem">${esc(totals.net_text)}</div>` : ''}
  </div>`;
}
function billingNoteSigns(issuerName, issuerDate) {
  const box = (title, name, dateText) => `<section>
      <h3>${esc(title)}</h3>
      <div class="hand"></div>
      <div class="sig-fields">
        <span>ลายมือชื่อ</span><span class="line"></span>
        <span>ชื่อ</span><span class="line">${name ? esc(name) : ''}</span>
        <span>วันที่</span><span class="line">${dateText ? esc(dateText) : ''}</span>
      </div>
    </section>`;
  return `<div class="pv-sign3">${box('ผู้ออกเอกสาร (ผู้ขาย)', issuerName, issuerDate)}${box('ผู้อนุมัติเอกสาร (ผู้ขาย)', '', '')}${box('ผู้รับเอกสาร (ลูกค้า)', '', '')}</div>`;
}
function fillPrintSheet(det, row) {
  const header = (det && det.header) || {};
  const bills = (det && det.bills) || [];
  const rem = (det && det.reminder) || (row && row.reminder) || {};
  const totals = (det && det.totals) || {};
  const payments = (det && det.payments) || [];
  const voucno = String((row && row.voucno) || header.voucno || '').trim();
  const noteno = String((row && row.noteno) || header.noteno || '').trim();
  const acctno = String((row && row.acctno) || header.acctno || '').trim();
  const acctname = String((row && row.acctname) || header.acctname || '').trim();
  const due = String(rem.due_date || remDue(row || {}) || '').slice(0, 10);
  const docDate = String(voucno ? (header.VOUCDATE || (row && row.VOUCDATE) || header.NOTEDATE) : (header.NOTEDATE || todayISO())).slice(0, 10);
  const title = voucno ? 'ใบสำคัญจ่าย / PAYMENT VOUCHER' : 'ใบวางบิล / BILLING NOTE';
  const docno = voucno || noteno;
  const month = billMonthLabel(bills);
  const extraDisc = Number(totals.pay_discount || 0);
  const disc = Number(extraDisc > 0 ? totals.note_discount : (totals.discount || 0));
  const billamt = Number(totals.billamt != null ? totals.billamt : 0);
  const net = Number(totals.netamt != null ? totals.netamt : Math.max(0, billamt - disc));
  const billcnt = totals.billcnt || bills.length;
  const words = totals.net_text || '';
  const remarkNote = String(rem.remark || '').trim();
  const bodyRows = bills.map(b => {
    const billRemark = String(b.REMARKS || '').trim() || remarkNote;
    return `<tr>
      <td>${esc(fmtDate(b.BILLDATE))}</td>
      <td>${esc(b.BILLNO || '')}</td>
      <td class="num">${fmtMoney(b.AFTERTAX)}</td>
      <td>${esc(fmtDate(due))}</td>
      <td>${esc(billRemark)}</td>
    </tr>`;
  });
  if (!bodyRows.length) {
    bodyRows.push('<tr><td colspan="5" style="text-align:center;color:#666">ไม่พบบิลซื้อ</td></tr>');
  }
  const settle = (row && row.settle_method)
    || ((row && row.reminder) || {}).settle_method
    || (payments[0] && payments[0].settle_method)
    || rem.settle_method
    || '';
  const isCash = settle === 'cash';
  const isChequeOrTransfer = settle === 'cheque' || settle === 'transfer' || (!isCash && !!voucno);
  const payLines = payments.length ? payments : (voucno ? [{
    CHKNO: settle === 'transfer' ? 'โอน' : (settle === 'cash' ? 'เงินสด' : ''),
    CHKDATE: docDate,
    BANKNAME: (() => {
      const bank = rem.vendor_bank || {};
      return [bank.bank_name, bank.bank_account_name, bank.bank_account_number ? ('# ' + bank.bank_account_number) : '']
        .filter(Boolean).join(' ');
    })(),
    CHKAMT: net,
    settle_method: settle,
  }] : []);
  const payRows = payLines.map(p => {
    const kind = p.settle_method === 'cash' ? 'เงินสด' : (String(p.CHKNO || '').trim() || 'โอน');
    return `<tr>
      <td>${esc(kind)}</td>
      <td class="pv-amt-red">${esc(fmtDate(p.CHKDATE || docDate))}</td>
      <td class="pv-bank">${esc(formatBankDisplay(p.BANKNAME || '')).replace(/\n/g, '<br>')}</td>
      <td class="num pv-amt-red">${fmtMoney(p.CHKAMT != null ? p.CHKAMT : net)}</td>
    </tr>`;
  }).join('');
  // Billing note: three wet-sign boxes. Payment vouchers keep the two-column footer.
  const issuerStored = String(rem.issuer_label || '').trim();
  const issuerDateIso = String(header.NOTEDATE || (row && row.NOTEDATE) || '').slice(0, 10);
  const issuerDate = (issuerDateIso.length === 10 && issuerDateIso.charAt(4) === '-' && issuerDateIso.charAt(7) === '-')
    ? fmtDate(issuerDateIso) : '';
  const signBlock = voucno
    ? `<div class="pv-sign">
        <div class="col">ผู้รับเงิน / เช็ค<div class="line"></div>วันที่<div class="line"></div></div>
        <div class="col" style="text-align:right">ผู้จัดทำ<div class="line">${esc(issuerStored || USER_NAME || '')}</div></div>
      </div>`
    : billingNoteSigns(issuerStored, issuerDate);
  $('printSheet').innerHTML = `
    <div class="pv">
      <div class="pv-top">
        <div class="pv-co">
          <div class="pv-logo">KCW</div>
          <div class="pv-co-name">บริษัท เกียรติชัยอะไหล่ยนต์ 2007 จำกัด</div>
          <div>305 ม.1 ต.ชุมแสง อ.วังจันทร์ จ.ระยอง 21210</div>
          <div>โทร. 038-666078</div>
        </div>
        <div class="pv-title-wrap">
          <div class="pv-title">${esc(title)}</div>
          <div class="pv-month">บิลเดือน ${esc(month || '…………………………')}</div>
        </div>
      </div>
      <div class="pv-meta">
        <div>รหัสบัญชี &nbsp; <b>${esc(acctno)}</b></div>
        <div>ชื่อบัญชี &nbsp; <b>${esc(acctname)}</b></div>
        <div>วันที่ &nbsp; <b>${esc(fmtDate(docDate))}</b></div>
        <div>เลขที่ &nbsp; <b>${esc(docno)}</b></div>
        <div class="span2">เลขที่ใบวางบิล &nbsp; <b>${esc(displayNoteno(noteno))}</b></div>
      </div>
      <table class="pv-table">
        <thead>
          <tr>
            <th>วันที่บิล</th>
            <th>เลขที่บิล</th>
            <th>จำนวนเงิน</th>
            <th>วันที่ครบกำหนด</th>
            <th>หมายเหตุ</th>
          </tr>
        </thead>
        <tbody>${bodyRows.join('')}</tbody>
      </table>
      <div class="pv-foot">
        <div class="pv-words">${esc(billcnt)} ฉบับ<br/>${esc(words)}</div>
        <div class="pv-tot">
          <div class="row"><span>จำนวนเงินรวม</span><span class="n">${fmtMoney(billamt)}</span></div>
          <div class="row"><span>ส่วนลด</span><span class="n">${esc(formatDiscountLabel(rem, disc))}</span></div>
          ${extraDisc > 0 ? `<div class="row"><span>ส่วนลด ณ วันชำระเงิน</span><span class="n">${fmtMoney(extraDisc)}</span></div>` : ''}
          <div class="row pv-net"><span>ยอดสุทธิ</span><span class="n">${fmtMoney(net)}</span></div>
        </div>
      </div>
      <div class="pv-pay">
        <div class="pv-checks">
          <div>${isCash ? '☑' : '☐'} เงินสด</div>
          <div style="margin-top:.35rem">${isChequeOrTransfer ? '☑' : '☐'} เช็ค / โอน
            ${voucno ? `<span class="pv-amt-red" style="margin-left:.6rem">${fmtMoney(net)}</span>` : ''}
          </div>
        </div>
        ${voucno && payRows ? `<table class="pv-paytbl">
          <thead><tr><th>โอน/เช็ค</th><th>ลงวันที่</th><th>ธนาคาร</th><th>จำนวนเงิน</th></tr></thead>
          <tbody>${payRows}</tbody>
        </table>` : ''}
      </div>
      ${signBlock}
    </div>`;
}
function printDetail() {
  if (!detailPayload) { alert('กำลังโหลดรายละเอียด'); return; }
  fillPrintSheet(detailPayload, detailRow || {});
  window.print();
}

async function openDetailByKey(key, opts) {
  opts = opts || {};
  const row = opts.row || findRow(key);
  if (!row) return;
  detailRow = row;
  detailPayload = null;
  const rem = row.reminder || {};
  $('detTitle').textContent = row.voucno ? `ใบสำคัญจ่าย ${row.voucno}` : `ใบวางบิล ${notenoReuseMeta(row).display}`;
  $('detMeta').textContent = `${row.acctno} · ${row.acctname || ''} · ${notenoReuseMeta(row).display}`;
  renderNotenoReuseHint($('detReuseWrap'), row);
  const remark = String(rem.remark || '').trim();
  $('detRemark').innerHTML = remark ? `<div class="remark">${esc(remark)}</div>` : '';
  const kbiz = remKbiz(row);
  $('detKbizWrap').classList.toggle('hidden', !kbiz);
  $('detKbizView').textContent = kbiz ? fmtDateTime(kbiz) : '';
  const canEditDue = row.is_editable === true;
  $('detDueWrap').classList.toggle('hidden', !remDue(row));
  $('detDueView').textContent = remDue(row) || '—';
  $('detDueEdit').classList.add('hidden');
  $('detDueInput').classList.add('hidden');
  $('detDueSave').classList.add('hidden');
  $('detDueCancel').classList.add('hidden');
  const payMethod = noteSettleMethod(row);
  if ($('detPayMethodView')) $('detPayMethodView').innerHTML = settleBadge(payMethod);
  if ($('detPayMethodWrap')) $('detPayMethodWrap').classList.remove('hidden');
  $('detPayBtn').classList.toggle('hidden', !(opts.canPay && canEditDue && WRITE_ENABLED));
  $('detEditNoteBtn')?.classList.toggle('hidden', !canEditDue);
  $('detCancelNoteBtn')?.classList.toggle('hidden', !(canEditDue && WRITE_ENABLED));
  $('detProofWrap').classList.toggle('hidden', !row.voucno);
  const isAwaitProof = row.stage === 'await_proof' || (!!row.voucno && !row.has_proof);
  const isDoneVoucher = row.stage === 'voucher' || !!row.has_proof;
  $('detCancelPayBtn')?.classList.toggle('hidden', !(WRITE_ENABLED && isAwaitProof && !isDoneVoucher));
  const canUpload = WRITE_ENABLED && !!row.voucno && (opts.canUpload || isAwaitProof);
  $('detUploadWrap').classList.toggle('hidden', !canUpload);
  if ($('detUploadLabel')) {
    $('detUploadLabel').textContent = isDoneVoucher ? 'อัปเดตหลักฐาน' : 'อัปโหลดหลักฐาน';
  }
  if ($('detUploadHint')) {
    $('detUploadHint').textContent = isDoneVoucher
      ? 'อัปโหลดรูปใหม่เพื่อเพิ่ม/แทนที่ · ลบได้แต่ต้องเหลืออย่างน้อย 1 รูป'
      : 'คลิกหรือลากไฟล์มาวางที่นี่';
  }
  $('detBills').innerHTML = '<p class="muted">กำลังโหลดบิลซื้อ…</p>';
  $('detBillSum').innerHTML = '';
  $('detBillThumbs').innerHTML = 'กำลังโหลด…';
  // Board rows carry no image list; the detail request below fills it in.
  $('detProofThumbs').innerHTML = row.payment_images || !row.voucno
    ? thumbsHtml(row.payment_images, {canDelete: canUpload})
    : 'กำลังโหลด…';
  if (!opts.keepVerify) {
    proofVerifyResult = null;
    proofPendingComplete = false;
    $('detProofVerify')?.classList.add('hidden');
    $('proofMismatchAckWrap')?.classList.add('hidden');
    $('btnProofDone')?.classList.add('hidden');
    if ($('proofMismatchAck')) $('proofMismatchAck').checked = false;
  }
  const dlg = $('dlgDetail');
  if (!dlg.open) dlg.showModal();
  try {
    const det = await api(`/notes${noteQs(row.acctno, row.noteno)}`);
    detailPayload = det;
    renderDetBills(det);
    renderNotenoReuseHint($('detReuseWrap'), {...row, ...det});
    const canEditBills = WRITE_ENABLED && row.is_editable === true;
    $('detBillThumbs').innerHTML = thumbsHtml(det.bill_images || [], {
      canDelete: canEditBills,
      allowDeleteLast: true,
    });
    if (det.payment_images) {
      $('detProofThumbs').innerHTML = thumbsHtml(det.payment_images, {canDelete: canUpload});
    }
    fillPrintSheet(det, row);
    if (opts.print) printDetail();
  } catch (e) {
    $('detBills').innerHTML = `<p class="err">${esc(e.message)}</p>`;
    $('detBillThumbs').innerHTML = `<p class="err">${esc(e.message)}</p>`;
    if (row.voucno && !row.payment_images) $('detProofThumbs').innerHTML = `<p class="err">${esc(e.message)}</p>`;
  }
}
$('detPayBtn').onclick = () => {
  if (!detailRow) return;
  const bank = (detailRow.reminder || {}).vendor_bank || {};
  $('dlgDetail').close();
  openPay(
    detailRow.acctno, detailRow.noteno, detailRow.BILLAMT,
    (detailRow.reminder || {}).discount_amount || 0,
    `${bank.bank_name || ''} ${bank.bank_account_name || ''} # ${bank.bank_account_number || ''}`
  );
};
$('detEditNoteBtn')?.addEventListener('click', () => {
  if (!detailRow) return;
  $('dlgDetail').close();
  openEditNote(keyOf(detailRow), detailRow.stage === 'pending' ? 'pending' : 'byap');
});
$('detCancelNoteBtn')?.addEventListener('click', () => {
  if (!detailRow) return;
  cancelNoteByKey(keyOf(detailRow), detailRow.stage === 'pending' ? 'pending' : 'byap', {
    closeDetail: true,
  });
});
$('detCancelPayBtn')?.addEventListener('click', () => {
  if (!detailRow) return;
  openCancelPayByKey(keyOf(detailRow), {closeDetail: true, row: detailRow});
});

let cancelPayTarget = null;
let cancelPayCloseDetail = false;
function openCancelPayByKey(key, opts) {
  opts = opts || {};
  if (!WRITE_ENABLED) { alert('KSS write ปิดอยู่'); return; }
  const row = opts.row || findRow(key);
  if (!row) { alert('ไม่พบรายการ'); return; }
  const isAwait = row.stage === 'await_proof' || (!!row.voucno && !row.has_proof);
  if (!isAwait || row.has_proof) {
    alert('ยกเลิกการชำระได้เฉพาะรายการที่รอแนบหลักฐาน');
    return;
  }
  cancelPayTarget = row;
  cancelPayCloseDetail = !!opts.closeDetail;
  const label = notenoReuseMeta(row).display || row.noteno;
  $('cancelPayMeta').textContent = `${row.acctno} · ใบวางบิล ${label} · ใบสำคัญจ่าย ${row.voucno || '—'}`;
  $('cancelPayReason').value = '';
  $('cancelPayMsg').innerHTML = '';
  $('btnConfirmCancelPay').disabled = false;
  if (opts.closeDetail) {
    try { $('dlgDetail').close(); } catch (_) {}
  }
  $('dlgCancelPay').showModal();
}
function closeCancelPayDlg() {
  try { $('dlgCancelPay').close(); } catch (_) {}
  cancelPayTarget = null;
  cancelPayCloseDetail = false;
}
$('btnCloseCancelPay')?.addEventListener('click', closeCancelPayDlg);
$('btnCancelPayDlgClose')?.addEventListener('click', closeCancelPayDlg);
$('btnConfirmCancelPay')?.addEventListener('click', async () => {
  if (!cancelPayTarget || !WRITE_ENABLED) return;
  const reason = ($('cancelPayReason').value || '').trim();
  if (!reason) {
    $('cancelPayMsg').innerHTML = '<p class="err">กรุณาระบุเหตุผลการยกเลิก</p>';
    $('cancelPayReason').focus();
    return;
  }
  $('btnConfirmCancelPay').disabled = true;
  $('cancelPayMsg').innerHTML = '<p class="muted">กำลังยกเลิก…</p>';
  try {
    await api('/vouchers/cancel', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        acctno: cancelPayTarget.acctno,
        noteno: cancelPayTarget.noteno,
        reason,
      }),
    });
    const acct = cancelPayTarget.acctno;
    closeCancelPayDlg();
    detailRow = null;
    await Promise.all([loadPending(), loadAwaitProof(), loadVouchers()]);
    if (byApVendor?.acctno === acct) await loadByAp();
    showTab('pending');
  } catch (e) {
    $('btnConfirmCancelPay').disabled = false;
    $('cancelPayMsg').innerHTML = `<p class="err">${esc(e.message || 'ยกเลิกไม่สำเร็จ')}</p>`;
  }
});

async function deleteStoredBillImage(acctno, noteno, path) {
  if (!acctno || !noteno || !path) return null;
  if (!confirm('ลบรูปใบวางบิลนี้?')) return null;
  const qs = new URLSearchParams({acctno, noteno, path});
  const r = await fetch('/pay-notes/api/images/bill?' + qs.toString(), {method:'DELETE'});
  const j = await r.json().catch(() => ({}));
  if (!r.ok) {
    const msg = j.code === 'already_vouchered'
      ? 'บันทึกการจ่ายแล้ว ลบรูปใบวางบิลไม่ได้'
      : (j.detail || j.error || 'ลบไม่สำเร็จ');
    throw new Error(msg);
  }
  return j;
}
$('detBillThumbs').addEventListener('click', async (e) => {
  const btn = e.target.closest('[data-del-path]');
  if (!btn || btn.disabled) return;
  e.preventDefault();
  e.stopPropagation();
  if (!detailRow || detailRow.is_editable !== true || !WRITE_ENABLED) return;
  try {
    const j = await deleteStoredBillImage(detailRow.acctno, detailRow.noteno, btn.dataset.delPath);
    if (!j) return;
    $('detBillThumbs').innerHTML = thumbsHtml(j.remaining || [], {
      canDelete: true,
      allowDeleteLast: true,
    });
    if (detailPayload) detailPayload.bill_images = j.remaining || [];
  } catch (err) {
    alert(err.message || 'ลบไม่สำเร็จ');
  }
});
function wireDropZone(dropEl, inputEl, onFiles) {
  if (!dropEl || !inputEl) return;
  dropEl.onclick = () => inputEl.click();
  dropEl.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); inputEl.click(); }
  });
  dropEl.addEventListener('dragover', (e) => { e.preventDefault(); dropEl.classList.add('drag'); });
  dropEl.addEventListener('dragleave', () => dropEl.classList.remove('drag'));
  dropEl.addEventListener('drop', async (e) => {
    e.preventDefault(); dropEl.classList.remove('drag');
    await onFiles(e.dataTransfer.files);
  });
  inputEl.onchange = async (ev) => {
    await onFiles(ev.target.files);
    ev.target.value = '';
  };
}
function applyDetailProof(images) {
  const hasProof = images.length > 0;
  detailRow = {
    ...detailRow,
    payment_images: images,
    has_proof: hasProof,
    stage: hasProof ? 'voucher' : 'await_proof',
    workflow_status: hasProof ? 'ใบสำคัญจ่าย' : 'รอแนบหลักฐาน',
  };
}
async function uploadProofFiles(files) {
  if (!detailRow || !detailRow.voucno) return;
  const wasDone = !!detailRow.has_proof || detailRow.stage === 'voucher';
  let lastFile = null;
  for (const file of files) {
    if (file.size > MAX_FILE_BYTES) { alert(`${file.name} เกิน 10 MB`); continue; }
    lastFile = file;
    const fd = new FormData();
    fd.append('voucno', detailRow.voucno);
    fd.append('file', file);
    const r = await fetch('/pay-notes/api/images/payment', {method:'POST', body: fd});
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { alert(j.detail || j.error); return; }
  }
  // The voucher may be on any page of the boards, so read its own proof status.
  const [images] = await Promise.all([
    api('/images/payment?voucno=' + encodeURIComponent(detailRow.voucno)).catch(() => null),
    loadAwaitProof(),
    loadVouchers(),
  ]);
  if (images) applyDetailProof(images);
  const fresh = detailRow;

  let verifyResult = null;
  if (AI_ENABLED && lastFile && !wasDone) {
    try {
      const vfd = new FormData();
      vfd.append('voucno', detailRow.voucno);
      vfd.append('file', lastFile);
      const vr = await fetch('/pay-notes/api/ai/verify-payment', {method:'POST', body: vfd});
      verifyResult = await vr.json().catch(() => ({}));
      if (!vr.ok) verifyResult = null;
    } catch (_) { verifyResult = null; }
  }

  if (wasDone) {
    openDetailByKey(keyOf(fresh), {voucher: true, canUpload: true, row: fresh});
    return;
  }

  if (fresh.has_proof) {
    if (verifyResult) {
      renderProofVerify(verifyResult);
      openDetailByKey(keyOf(fresh), {awaitProof: true, canUpload: true, keepVerify: true, row: fresh});
      if (verifyResult.match) {
        setTimeout(() => completeProofFlow(fresh), 300);
      }
      return;
    }
    $('dlgDetail').close();
    showTab('voucher');
    openDetailByKey(keyOf(fresh), {voucher: true, row: fresh});
  } else {
    openDetailByKey(keyOf(fresh), {awaitProof: true, canUpload: true, row: fresh});
  }
}
async function deleteProofImage(path) {
  if (!detailRow || !detailRow.voucno || !path) return;
  if (!confirm('ลบรูปหลักฐานนี้?')) return;
  const qs = new URLSearchParams({voucno: detailRow.voucno, path});
  const r = await fetch('/pay-notes/api/images/payment?' + qs.toString(), {method:'DELETE'});
  const j = await r.json().catch(() => ({}));
  if (!r.ok) {
    alert(j.error === 'cannot remove last payment image'
      ? 'ต้องมีอย่างน้อย 1 รูปหลักฐาน'
      : (j.detail || j.error || 'ลบไม่สำเร็จ'));
    return;
  }
  applyDetailProof(j.remaining || []);
  await Promise.all([loadAwaitProof(), loadVouchers()]);
  openDetailByKey(keyOf(detailRow), detailRow.has_proof
    ? {voucher: true, canUpload: true, row: detailRow}
    : {awaitProof: true, canUpload: true, row: detailRow});
}
function tryCloseDetail() {
  if (proofPendingComplete && !proofCanComplete()) {
    alert('กรุณายืนยันว่ายอดสลิปถูกต้อง (AI อ่านผิด) ก่อนปิด');
    return;
  }
  $('dlgDetail').close();
}
$('btnCloseDetail').onclick = tryCloseDetail;
$('btnCloseDetail2').onclick = tryCloseDetail;
$('btnPrintDetail').onclick = printDetail;
$('dlgDetail').addEventListener('click', (e) => {
  if (e.target === $('dlgDetail')) tryCloseDetail();
});
wireDropZone($('dropProof'), $('detProofFiles'), uploadProofFiles);
$('detProofThumbs').addEventListener('click', (e) => {
  const btn = e.target.closest('[data-del-path]');
  if (!btn || btn.disabled) return;
  e.preventDefault();
  e.stopPropagation();
  deleteProofImage(btn.dataset.delPath);
});


const COMPANY_PAY_ACCOUNTS = __COMPANY_PAY_JSON__;
const DEFAULT_PAY_BANK = __DEFAULT_PAY_BANK__;
const VENDOR_PREFIX_7_PAY_BANK = __VENDOR_PREFIX_7_PAY_BANK__;

function defaultPayBankForAcct(acctno) {
  const acct = String(acctno || '').trim();
  if (acct.startsWith('7')) return VENDOR_PREFIX_7_PAY_BANK || 'kbank_72355';
  return DEFAULT_PAY_BANK || (COMPANY_PAY_ACCOUNTS[0] && COMPANY_PAY_ACCOUNTS[0].key) || '';
}

function initPayBankSelect() {
  const sel = $('payBankSelect');
  if (!sel) return;
  sel.innerHTML = (COMPANY_PAY_ACCOUNTS || []).map(a =>
    `<option value="${esc(a.key)}">${esc(a.label)}</option>`
  ).join('');
  sel.value = DEFAULT_PAY_BANK || (COMPANY_PAY_ACCOUNTS[0] && COMPANY_PAY_ACCOUNTS[0].key) || '';
}

function setSettleMethod(method) {
  settleMethod = method === 'cheque' ? 'cheque' : (method === 'cash' ? 'cash' : 'transfer');
  ['transfer','cheque','cash'].forEach(m => {
    const el = $('settle' + m.charAt(0).toUpperCase() + m.slice(1));
    if (el) el.classList.toggle('on', settleMethod === m);
  });
  $('payChknoWrap').classList.toggle('hidden', settleMethod !== 'cheque');
  $('payBankWrap').classList.toggle('hidden', settleMethod === 'cash');
  if (settleMethod === 'transfer') {
    if (!$('payChkno').value.trim() || $('payChkno').dataset.auto === '1') {
      $('payChkno').value = 'โอน';
      $('payChkno').dataset.auto = '1';
    }
  } else if ($('payChkno').value.trim() === 'โอน' || $('payChkno').dataset.auto === '1') {
    $('payChkno').value = '';
    $('payChkno').dataset.auto = '1';
  }
}
$('settleTransfer').onclick = () => setSettleMethod('transfer');
$('settleCheque').onclick = () => setSettleMethod('cheque');
$('settleCash').onclick = () => setSettleMethod('cash');
$('payChkno').addEventListener('input', () => { $('payChkno').dataset.auto = '0'; });

function setNotePayMethod(method, which) {
  const target = which === 'edit' ? 'edit' : 'note';
  const value = method === 'cheque' ? 'cheque' : 'transfer';
  if (target === 'edit') editPayMethod = value;
  else notePayMethod = value;
  const prefix = target === 'edit' ? 'editPay' : 'notePay';
  ['Transfer', 'Cheque'].forEach(name => {
    const el = $(prefix + name);
    if (el) el.classList.toggle('on', (name === 'Cheque' ? 'cheque' : 'transfer') === value);
  });
  const kbizWrap = $(target === 'edit' ? 'editKbizWrap' : 'noteKbizWrap');
  if (kbizWrap) kbizWrap.classList.toggle('hidden', value === 'cheque');
  if (value === 'cheque') {
    const kbiz = $(target === 'edit' ? 'editKbizDatetime' : 'kbizDatetime');
    if (kbiz) kbiz.value = '';
  }
}
$('notePayTransfer')?.addEventListener('click', () => setNotePayMethod('transfer', 'note'));
$('notePayCheque')?.addEventListener('click', () => setNotePayMethod('cheque', 'note'));
$('editPayTransfer')?.addEventListener('click', () => setNotePayMethod('transfer', 'edit'));
$('editPayCheque')?.addEventListener('click', () => setNotePayMethod('cheque', 'edit'));

/*__PAY_CONFIRM_JS__*/
function payActualAmount() { return Number($('payChkamt').value || 0); }
function onPayNetChanged() {}
function openPay(acct, note, billamt, discount, bankname) {
  if (reopenIfPaySaving('dlgPay')) return;
  const bill = Number(billamt || 0);
  const disc = Number(discount || 0);
  const net = Math.max(0, bill - disc);
  payTarget = {acctno: acct, noteno: note, billamt: bill, discount: disc, netamt: net};
  const row = pendingRows.find(r => r.acctno === acct && r.noteno === note)
    || findRow(`${acct}|${note}`);
  $('payAcct').textContent = acct;
  $('payNote').textContent = displayNoteno(note);
  $('payBillAmt').textContent = fmtMoney(bill);
  $('payDiscountAmt').textContent = formatDiscountLabel((row || {}).reminder || {}, disc);
  $('payNetAmt').textContent = fmtMoney(net);
  $('payBankLine').textContent = formatBankDisplay(bankname) || '— ไม่พบบัญชีธนาคาร —';
  $('payChkamt').value = net.toFixed(2);
  $('payChkdate').value = todayISO();
  $('payBankSelect').value = defaultPayBankForAcct(acct);
  $('payMsg').innerHTML = '';
  $('payChkno').dataset.auto = '1';
  const intended = row ? noteSettleMethod(row) : 'transfer';
  setSettleMethod(intended === 'cheque' ? 'cheque' : (intended === 'cash' ? 'cash' : 'transfer'));
  resetPayDiscount();
  wireDatePickers($('dlgPay'));
  $('dlgPay').showModal();
}
$('btnClosePay').onclick = () => $('dlgPay').close();
$('btnCancelPay').onclick = () => $('dlgPay').close();
$('btnConfirmPay').onclick = async () => {
  if (!WRITE_ENABLED) { $('payMsg').innerHTML = '<p class="err">KSS write ปิดอยู่</p>'; return; }
  if (!payTarget || isPaySaving('dlgPay')) return;
  const chkno = settleMethod === 'transfer' ? ($('payChkno').value.trim() || 'โอน')
    : settleMethod === 'cash' ? $('payChkno').value.trim()
    : $('payChkno').value.trim();
  const chkamt = Number($('payChkamt').value || 0);
  if (settleMethod === 'cheque' && !chkno) {
    $('payMsg').innerHTML = '<p class="err">กรอกเลขที่เช็ค</p>'; return;
  }
  if (chkamt <= 0 && payTarget.netamt > 0) {
    $('payMsg').innerHTML = '<p class="err">กรอกจำนวนเงินที่จ่าย</p>'; return;
  }
  const payload = {
    acctno: payTarget.acctno, noteno: payTarget.noteno,
    settle_method: settleMethod, chkno, chkamt,
    pay_discount: payExtraValue(),
    chkdate: $('payChkdate').value,
    pay_bank: $('payBankSelect').value.trim()
  };
  if (!checkPayDiscount()) return;
  $('payMsg').innerHTML = '';
  const ok = await confirmPay({
    title: 'ยืนยันบันทึกการจ่าย',
    rows: [
      ['รหัสเจ้าหนี้', payload.acctno],
      ['เลขใบวางบิล', displayNoteno(payload.noteno)],
      ['วิธีชำระ', settleLabel(settleMethod) + (settleMethod === 'cheque' ? ` · เลขที่ ${chkno}` : '')],
      ...payDiscountConfirmRows(),
    ],
    amountLabel: 'ยอดเงิน',
    amount: chkamt,
    note: payDiscountConfirmNote('กดยืนยันเมื่อจ่ายเงินจริงแล้วเท่านั้น'),
    okLabel: 'ยืนยันบันทึกการจ่าย',
  });
  if (!ok) return;
  setPayState('dlgPay', 'saving');
  try {
    const res = await api('/vouchers', {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify(payload)
    });
    $('payMsg').innerHTML = `<p class="ok">บันทึกแล้ว · ${esc(res.voucno)}</p>`;
    setTimeout(() => { setPayState('dlgPay', ''); $('dlgPay').close(); showTab('awaitproof'); }, 700);
  } catch (e) {
    setPayState('dlgPay', '');
    $('payMsg').innerHTML = `<p class="err">${esc(e.message)}</p>`;
  }
};

let vendorTimer = null;
async function searchVendors() {
  const q = $('vendorQ').value.trim();
  if (!q) { $('vendorResults').classList.add('hidden'); return; }
  $('vendorResults').classList.remove('hidden');
  $('vendorResults').innerHTML = '<div class="muted" style="padding:.6rem">กำลังค้นหา…</div>';
  try {
    const rows = await api('/vendors?q=' + encodeURIComponent(q));
    $('vendorResults').innerHTML = rows.map(v =>
      `<button type="button" data-acct="${esc(v.acctno)}" data-name="${esc(v.acctname)}">${esc(v.acctno)} — ${esc(v.acctname)}</button>`
    ).join('') || '<div class="muted" style="padding:.6rem">ไม่พบ</div>';
    $('vendorResults').querySelectorAll('button[data-acct]').forEach(b => {
      b.onclick = () => pickVendor(b.dataset.acct, b.dataset.name);
    });
  } catch (e) { $('vendorResults').innerHTML = `<div class="err" style="padding:.6rem">${esc(e.message)}</div>`; }
}
$('vendorQ').addEventListener('input', () => {
  clearTimeout(vendorTimer);
  vendorTimer = setTimeout(searchVendors, 280);
});
$('vendorQ').addEventListener('keydown', (e) => {
  if (e.key === 'Enter') { e.preventDefault(); searchVendors(); }
});
document.addEventListener('click', (e) => {
  if (!e.target.closest('.combo')) {
    $('vendorResults').classList.add('hidden');
    $('byApVendorResults').classList.add('hidden');
  }
});

async function pickVendor(acctno, acctname) {
  picked = {acctno, acctname};
  $('vendorQ').value = `${acctno} — ${acctname}`;
  $('pickedVendor').textContent = `${acctno} — ${acctname}`;
  $('pickedVendor').classList.remove('hidden');
  $('vendorResults').classList.add('hidden');
  fillRemarkForm('note', {}, acctno);
  if (!$('dueDate').value) $('dueDate').value = todayISO();
  uploadedPaths = [];
  createBillImages = [];
  $('billThumbs').innerHTML = '';
  scanResult = null;
  scanRefFiles = [];
  if ($('scanThumbs')) $('scanThumbs').innerHTML = '';
  $('aiLineMatch')?.classList.add('hidden');
  $('billMatchAckWrap')?.classList.add('hidden');
  if ($('billMatchAck')) $('billMatchAck').checked = false;
  await loadBanks();
  await loadBills();
  if (createMode === 'assist' && AI_ENABLED) {
    wizardStep = 2;
    applyCreateMode();
  }
}

let createBanks = [];
let editBanks = [];
let createBankMode = 'add';
let editBankMode = 'add';

function bankLabel(b) {
  return `${b.bank_name || ''} — ${b.bank_account_name || ''} · ${b.bank_account_number || ''}${b.is_default ? ' ★' : ''}`;
}
function renderBankOptions(select, rows, selectedId) {
  const list = rows || [];
  if (!list.length) {
    select.innerHTML = '<option value="">— เพิ่มบัญชี —</option>';
    return '';
  }
  select.innerHTML = list.map(b =>
    `<option value="${esc(b.bank_id)}">${esc(bankLabel(b))}</option>`
  ).join('');
  const preferred = selectedId && list.some(b => String(b.bank_id) === String(selectedId))
    ? selectedId
    : (list.find(b => b.is_default) || list[0]).bank_id;
  select.value = preferred;
  return preferred || '';
}
function syncBankEditBtn(select, btn) {
  if (!btn) return;
  btn.disabled = !(select && select.value);
}
function openBankForm(prefix, mode, row) {
  const form = $(prefix === 'edit' ? 'editBankForm' : 'createBankForm');
  const title = $(prefix === 'edit' ? 'editBankFormTitle' : 'createBankFormTitle');
  const name = $(prefix === 'edit' ? 'editNewBankName' : 'newBankName');
  const holder = $(prefix === 'edit' ? 'editNewAcctName' : 'newAcctName');
  const number = $(prefix === 'edit' ? 'editNewAcctNo' : 'newAcctNo');
  const branch = $(prefix === 'edit' ? 'editNewBankBranch' : 'newBankBranch');
  const type = $(prefix === 'edit' ? 'editNewAcctType' : 'newAcctType');
  const def = $(prefix === 'edit' ? 'editNewBankDefault' : 'newBankDefault');
  if (prefix === 'edit') editBankMode = mode; else createBankMode = mode;
  title.textContent = mode === 'edit' ? 'แก้ไขบัญชีที่เลือก' : 'เพิ่มบัญชี';
  name.value = row ? (row.bank_name || '') : '';
  holder.value = row ? (row.bank_account_name || '') : '';
  number.value = row ? (row.bank_account_number || '') : '';
  branch.value = row ? (row.bank_branch || '') : '';
  type.value = row && ['CHECKING','SAVINGS','OTHER'].includes(row.account_type) ? row.account_type : 'OTHER';
  def.checked = !!(row && row.is_default);
  form.classList.remove('hidden');
  name.focus();
}
function closeBankForm(prefix) {
  $(prefix === 'edit' ? 'editBankForm' : 'createBankForm').classList.add('hidden');
}
function readBankForm(prefix) {
  const name = $(prefix === 'edit' ? 'editNewBankName' : 'newBankName').value.trim();
  const holder = $(prefix === 'edit' ? 'editNewAcctName' : 'newAcctName').value.trim();
  const number = $(prefix === 'edit' ? 'editNewAcctNo' : 'newAcctNo').value.trim();
  if (!name || !holder || !number) {
    alert('กรอกธนาคาร ชื่อบัญชี และเลขบัญชี');
    return null;
  }
  return {
    bank_name: name,
    bank_account_name: holder,
    bank_account_number: number,
    bank_branch: $(prefix === 'edit' ? 'editNewBankBranch' : 'newBankBranch').value.trim(),
    account_type: $(prefix === 'edit' ? 'editNewAcctType' : 'newAcctType').value,
    is_default: $(prefix === 'edit' ? 'editNewBankDefault' : 'newBankDefault').checked,
  };
}
async function saveBankForm(prefix) {
  const acctno = prefix === 'edit' ? (editTarget && editTarget.acctno) : (picked && picked.acctno);
  if (!acctno) { alert('เลือกเจ้าหนี้ก่อน'); return; }
  const select = $(prefix === 'edit' ? 'editBankSelect' : 'bankSelect');
  const mode = prefix === 'edit' ? editBankMode : createBankMode;
  const fields = readBankForm(prefix);
  if (!fields) return;
  const payload = { acctno, ...fields };
  let saved;
  if (mode === 'edit') {
    if (!select.value) { alert('เลือกบัญชีที่จะแก้ไข'); return; }
    saved = await api('/banks?bank_id=' + encodeURIComponent(select.value), {
      method: 'PATCH',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload),
    });
  } else {
    saved = await api('/banks', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify(payload),
    });
  }
  const keep = (saved && saved.bank_id) || select.value;
  if (prefix === 'edit') await loadEditBanks(keep);
  else await loadBanks(keep);
  closeBankForm(prefix);
}

async function loadBanks(selectedId) {
  if (!picked) return;
  createBanks = await api('/banks?acctno=' + encodeURIComponent(picked.acctno));
  renderBankOptions($('bankSelect'), createBanks, selectedId);
  syncBankEditBtn($('bankSelect'), $('btnEditBank'));
}
async function loadEditBanks(selectedId) {
  if (!editTarget) return;
  editBanks = await api('/banks?acctno=' + encodeURIComponent(editTarget.acctno));
  renderBankOptions($('editBankSelect'), editBanks, selectedId);
  syncBankEditBtn($('editBankSelect'), $('btnEditEditBank'));
}

async function loadBills() {
  if (!picked) {
    $('billList').innerHTML = `<tr><td colspan="4" class="empty">เลือกเจ้าหนี้ก่อน</td></tr>`;
    updateBillSelectStatus();
    return;
  }
  $('billList').innerHTML = `<tr><td colspan="4" class="empty">กำลังโหลดบิล…</td></tr>`;
  try {
    const rows = await api('/bills?acctno=' + encodeURIComponent(picked.acctno));
    $('billList').innerHTML = rows.map(b =>
      `<tr>
        <td data-label=""><input type="checkbox" value="${esc(b.BILLNO)}" data-amt="${Number(b.AFTERTAX)||0}" data-billdate="${esc(String(b.BILLDATE||'').slice(0,10))}" aria-label="เลือกบิล ${esc(b.BILLNO)}"/></td>
        <td data-label="เลขที่บิล">${esc(b.BILLNO)}</td>
        <td data-label="วันที่">${fmtDate(b.BILLDATE)}</td>
        <td class="num" data-label="ยอด (บาท)">${fmtMoney(b.AFTERTAX)}</td>
      </tr>`
    ).join('') || `<tr><td colspan="4" class="empty">ไม่มีบิลว่าง (บิลที่ผูกโน้ตแล้วจะไม่แสดง)</td></tr>`;
    $('billList').querySelectorAll('input[type=checkbox]').forEach(cb => {
      cb.addEventListener('change', updateBillSelectStatus);
    });
  } catch (e) {
    $('billList').innerHTML = `<tr><td colspan="4" class="err">${esc(e.message)}</td></tr>`;
  }
  updateBillSelectStatus();
}
function selectedBillTotal() {
  const checked = [...$('billList').querySelectorAll('input[type=checkbox]:checked')];
  return { n: checked.length, total: checked.reduce((s, cb) => s + (Number(cb.dataset.amt) || 0), 0) };
}
function selectableBillBoxes() {
  return [...$('billList').querySelectorAll('input[type=checkbox]')].filter(cb => !cb.disabled);
}
function setAllBillsSelected(on) {
  selectableBillBoxes().forEach(cb => { cb.checked = on; });
  updateBillSelectStatus();
}
$('btnSelectAllBills').onclick = () => setAllBillsSelected(true);
$('btnClearAllBills').onclick = () => setAllBillsSelected(false);
function resolveDiscAmount(bill) {
  const raw = Number($('discInput').value || 0);
  if (discMode === 'percent') return Math.round(bill * Math.min(raw, 100) / 100 * 100) / 100;
  return Math.round(raw * 100) / 100;
}
function syncDiscPreview() {
  const { total } = selectedBillTotal();
  const disc = resolveDiscAmount(total);
  $('discBillAmt').textContent = fmtMoney(total);
  $('discResolved').textContent = fmtMoney(disc);
  $('discNetAmt').textContent = fmtMoney(Math.max(0, total - disc));
  $('discResolved').style.color = (disc - total > 1e-9) ? 'var(--down)' : '';
}
function setDiscMode(mode) {
  discMode = mode === 'percent' ? 'percent' : 'amount';
  $('discModeAmount').classList.toggle('on', discMode === 'amount');
  $('discModePercent').classList.toggle('on', discMode === 'percent');
  $('discInputLabel').textContent = discMode === 'percent' ? 'ส่วนลด (%)' : 'ส่วนลด (บาท)';
  $('discInput').max = discMode === 'percent' ? '100' : '';
  syncDiscPreview();
}
$('discModeAmount').onclick = () => setDiscMode('amount');
$('discModePercent').onclick = () => setDiscMode('percent');
$('discInput').addEventListener('input', syncDiscPreview);
function updateBillSelectStatus() {
  const { n, total } = selectedBillTotal();
  $('billSelectStatus').textContent = `เลือก ${n} บิล`;
  $('billSelectTotal').textContent = `ยอดรวม ${fmtMoney(total)} บาท`;
  $('btnSelectAllBills').disabled = selectableBillBoxes().every(cb => cb.checked);
  $('btnClearAllBills').disabled = n === 0;
  syncDiscPreview();
  updateWizardNextState();
  if (!$('noteBillMonth').value) {
    const bills = [...$('billList').querySelectorAll('input:checked')].map(cb => ({ BILLDATE: cb.dataset.billdate }));
    const ym = suggestBillMonthYm(bills);
    if (ym) {
      $('noteBillMonth').value = ym;
      syncRemarkPreview('note', picked?.acctno || '');
    }
  }
}

function billMatchNeedsAck() {
  if (!scanResult) return false;
  const badLines = (scanResult.lines || []).some(ln => ln.status !== 'matched');
  const totalBad = scanResult.total_match === false;
  return badLines || totalBad || (scanResult.unmatched || []).length || (scanResult.ambiguous || []).length;
}

function renderAiLineMatch(result) {
  const box = $('aiLineMatch');
  if (!box) return;
  if (!result || !(result.lines || []).length) {
    box.classList.add('hidden');
    box.innerHTML = '';
    return;
  }
  const rows = (result.lines || []).map(ln => {
    const ex = ln.extracted || {};
    const m = ln.matched;
    const kssBill = m ? esc(m.billno) : '—';
    const kssAmt = m ? fmtMoney(m.aftertax) : '—';
    const reason = m ? esc(m.match_label || m.match || '') : esc(ln.status || '');
    const st = m ? '✓' : '⚠';
    return `<tr>
      <td>${esc(ex.billno || '—')}</td>
      <td class="num">${fmtMoney(ex.amount)}</td>
      <td>${kssBill}</td>
      <td class="num">${kssAmt}</td>
      <td>${reason}</td>
      <td>${st}</td>
    </tr>`;
  }).join('');
  const docTotal = result.document_total != null ? result.document_total : result.extracted_total;
  const selTotal = result.selected_total;
  const totalCls = result.total_match ? 'ai-ok' : 'ai-warn';
  let tokenInfo = '';
  if (result.usage) {
    const usage = result.usage;
    tokenInfo = `
      <div style="margin-top:.45rem">
        <strong>โทเคน:</strong>
        in ${fmtTokens(usage.input_tokens || 0)} · 
        out ${fmtTokens(usage.output_tokens || 0)} · 
        รวม ${fmtTokens(usage.total_tokens || 0)}
      </div>
    `;
  }
  box.className = `ai-panel ${totalCls}`;
  box.innerHTML = `
    <div><strong>ผลการจับคู่จากเอกสาร</strong></div>
    <table class="ai-line-table">
      <thead><tr>
        <th>เอกสาร</th><th class="num">ยอดเอกสาร</th>
        <th>บิล KSS</th><th class="num">ยอด KSS</th>
        <th>วิธีจับคู่</th><th></th>
      </tr></thead>
      <tbody>${rows}</tbody>
    </table>
    <div style="margin-top:.45rem">ยอดเอกสาร (ก่อนส่วนลด) <strong>${fmtMoney(docTotal)}</strong>
      · ยอดเลือก <strong>${fmtMoney(selTotal)}</strong></div>
    ${tokenInfo}
    ${(result.unmatched || []).length ? `<div class="ai-warn" style="margin-top:.35rem">ไม่พบในระบบ: ${(result.unmatched||[]).map(esc).join(', ')}</div>` : ''}
  `;
  box.classList.remove('hidden');
}

function applyScanResult(result) {
  scanResult = result;
  renderAiLineMatch(result);
  const auto = new Set(result.auto_selected_billnos || []);
  $('billList').querySelectorAll('input[type=checkbox]').forEach(cb => {
    if (auto.has(cb.value)) cb.checked = true;
  });
  updateBillSelectStatus();
  $('billMatchAckWrap').classList.toggle('hidden', createMode !== 'assist' || !billMatchNeedsAck());
  if ($('billMatchAck')) $('billMatchAck').checked = false;
}

let scanPreviewUrls = [];
function renderScanRefPreview(files) {
  const box = $('scanThumbs');
  if (!box) return;
  scanPreviewUrls.forEach(url => URL.revokeObjectURL(url));
  scanPreviewUrls = [];
  const list = Array.isArray(files) ? files : (files ? [files] : []);
  if (!list.length) { box.innerHTML = ''; return; }
  box.innerHTML = list.map((file, idx) => {
    let body = '';
    if (file.type && file.type.startsWith('image/')) {
      const url = URL.createObjectURL(file);
      scanPreviewUrls.push(url);
      body = `<img src="${esc(url)}" alt="เอกสารอ้างอิง"/>`;
    } else {
      body = `<span class="file-chip">${esc(file.name)}</span>`;
    }
    return `<span class="thumb-item">${body}<button type="button" class="thumb-del" data-scan-idx="${idx}" title="เอาไฟล์นี้ออก" aria-label="เอาไฟล์นี้ออก">×</button></span>`;
  }).join('');
}
$('scanThumbs')?.addEventListener('click', (e) => {
  const btn = e.target.closest('[data-scan-idx]');
  if (!btn) return;
  e.preventDefault();
  e.stopPropagation();
  const idx = Number(btn.dataset.scanIdx);
  if (!Number.isInteger(idx) || idx < 0 || idx >= scanRefFiles.length) return;
  const name = scanRefFiles[idx] && scanRefFiles[idx].name ? scanRefFiles[idx].name : 'ไฟล์นี้';
  if (!confirm(`เอา ${name} ออกจากเอกสารที่จะแนบ?`)) return;
  scanRefFiles = scanRefFiles.filter((_, i) => i !== idx);
  renderScanRefPreview(scanRefFiles);
  if (!scanRefFiles.length) {
    $('scanStatus').textContent = 'เอาเอกสารออกแล้ว · สแกนใหม่หรือข้ามไปเลือกบิลเอง';
    $('btnScanSkip')?.classList.remove('hidden');
  } else {
    $('scanStatus').textContent = `เหลือเอกสาร ${scanRefFiles.length} ไฟล์ที่จะแนบเมื่อบันทึก · บิลที่เลือกไว้ยังอยู่ ตรวจก่อนบันทึก`;
  }
});

async function scanBillDocument(files) {
  if (!picked) { alert('เลือกเจ้าหนี้ก่อน'); return false; }
  if (!files || files.length === 0) return false;
  
  // Check file limits
  if (files.length > 5) {
    alert('สูงสุด 5 ไฟล์ต่อการอ่านเอกสาร');
    return false;
  }
  
  // Validate each file
  for (const file of files) {
    if (file.size > MAX_FILE_BYTES) { 
      alert(`${file.name} เกิน 10 MB`); 
      return false; 
    }
  }
  
  $('scanStatus').textContent = files.length > 1
    ? `กำลังอ่านรายการบิลทีละหน้า (${files.length} หน้า)…`
    : 'กำลังอ่านรายการบิล…';
  $('btnScanSkip').classList.add('hidden');
  const fd = new FormData();
  fd.append('acctno', picked.acctno);
  
  // Upload all files to the server's API
  for (const file of files) {
    fd.append('files', file);
  }
  
  try {
    const r = await fetch('/pay-notes/api/ai/scan-bills', {method:'POST', body: fd});
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.detail || j.error || r.statusText);
    
    scanRefFiles = [...files];
    renderScanRefPreview(scanRefFiles);
    await loadBills();
    applyScanResult(j);
    
    const fileCount = scanRefFiles.length;
    let statusMessage = `อ่านได้ ${(j.lines||[]).length} รายการ · จับคู่ ${(j.auto_selected_billnos||[]).length} บิล`;
    
    if (fileCount > 1) {
      statusMessage += ` จากไฟล์ ${fileCount} เอกสาร`;
    }
    
    statusMessage += ` · จะแนบเอกสารเมื่อบันทึก`;
    statusMessage += scanUsageText(j.usage);
    
    $('scanStatus').textContent = statusMessage;
    
    if (createMode === 'assist') wizardStep = 3;
    applyCreateMode();
    return true;
  } catch (e) {
    scanRefFiles = [];
    renderScanRefPreview([]);
    $('scanStatus').innerHTML = `<span class="err">${esc(e.message)}</span>`;
    $('btnScanSkip').classList.remove('hidden');
    return false;
  }
}

function applyCreateMode() {
  const assist = createMode === 'assist' && AI_ENABLED;
  $('createModeToggle')?.classList.toggle('hidden', !AI_ENABLED);
  $('wizardNav')?.classList.toggle('hidden', !assist);
  $('btnModeManual')?.classList.toggle('on', createMode === 'manual' || !AI_ENABLED);
  $('btnModeAssist')?.classList.toggle('on', assist);
  $('wizardScanBlock')?.classList.toggle('hidden', !assist);
  $('wizardStepUpload')?.classList.toggle('hidden', assist);
  document.querySelectorAll('.wizard-block').forEach(el => {
    const n = Number(el.dataset.assistStep || 0);
    if (!assist) {
      el.classList.remove('wizard-hidden');
    } else {
      el.classList.toggle('wizard-hidden', n !== wizardStep);
    }
  });
  $('btnCreateNote').classList.toggle('hidden', assist && wizardStep < ASSIST_MAX_STEP);
  $('wizardProgress').textContent = `ขั้น ${wizardStep}/${ASSIST_MAX_STEP}`;
  $('btnWizardBack').classList.toggle('hidden', wizardStep <= 1);
  $('btnWizardNext').classList.toggle('hidden', wizardStep >= ASSIST_MAX_STEP);
  updateWizardNextState();
  try { localStorage.setItem('kcw.pay_notes.create_mode', createMode); } catch (e) {}
}

function updateWizardNextState() {
  if (createMode !== 'assist' || !AI_ENABLED) return;
  let blocked = false;
  if (wizardStep === 1 && !picked) blocked = true;
  if (wizardStep === 3 && billMatchNeedsAck() && !($('billMatchAck') && $('billMatchAck').checked)) blocked = true;
  $('btnWizardNext').disabled = blocked;
}

function setCreateMode(mode) {
  if (mode === 'assist' && !AI_ENABLED) return;
  createMode = mode === 'assist' ? 'assist' : 'manual';
  if (createMode === 'assist') wizardStep = picked ? Math.max(wizardStep, 1) : 1;
  applyCreateMode();
}

$('btnModeManual').onclick = () => setCreateMode('manual');
$('btnModeAssist').onclick = () => setCreateMode('assist');
$('btnWizardBack').onclick = () => {
  if (wizardStep > 1) { wizardStep -= 1; applyCreateMode(); }
};
$('btnWizardNext').onclick = () => {
  if (wizardStep === 1 && !picked) { alert('เลือกเจ้าหนี้ก่อน'); return; }
  if (wizardStep === 2 && !scanRefFiles.length) { alert('สแกนเอกสารก่อน หรือกดข้ามไปเลือกบิลเอง'); return; }
  if (wizardStep < ASSIST_MAX_STEP) { wizardStep += 1; applyCreateMode(); }
};
$('billMatchAck')?.addEventListener('change', updateWizardNextState);
$('btnScanSkip').onclick = () => {
  scanResult = null;
  scanRefFiles = [];
  renderScanRefPreview([]);
  $('aiLineMatch').classList.add('hidden');
  $('billMatchAckWrap').classList.add('hidden');
  wizardStep = 3;
  applyCreateMode();
};
wireDropZone($('dropScan'), $('scanFiles'), scanBillDocument);

function renderProofVerify(result) {
  const box = $('detProofVerify');
  const ackWrap = $('proofMismatchAckWrap');
  const btnDone = $('btnProofDone');
  if (!box) return;
  proofVerifyResult = result;
  if (!result || !AI_ENABLED) {
    box.classList.add('hidden');
    ackWrap?.classList.add('hidden');
    btnDone?.classList.add('hidden');
    return;
  }
  if (result.match) {
    box.className = 'ai-panel ai-ok';
    box.innerHTML = `✓ ยอดสลิปตรงกับยอดชำระ ${fmtMoney(result.expected_amount)} บาท`;
    ackWrap?.classList.add('hidden');
    if ($('proofMismatchAck')) $('proofMismatchAck').checked = false;
    btnDone?.classList.add('hidden');
    proofPendingComplete = false;
  } else {
    box.className = 'ai-panel ai-warn';
    box.innerHTML = `⚠ ยอดสลิป ${fmtMoney(result.extracted_amount)} บาท ไม่ตรงกับยอดชำระ ${fmtMoney(result.expected_amount)} บาท (ต่าง ${fmtMoney(result.difference)})`;
    ackWrap?.classList.remove('hidden');
    if ($('proofMismatchAck')) $('proofMismatchAck').checked = false;
    btnDone?.classList.remove('hidden');
    if (btnDone) btnDone.disabled = true;
    proofPendingComplete = true;
  }
  box.classList.remove('hidden');
}

function proofCanComplete() {
  if (!proofPendingComplete) return true;
  return !!($('proofMismatchAck') && $('proofMismatchAck').checked);
}

function completeProofFlow(fresh) {
  if (!proofCanComplete()) return;
  proofPendingComplete = false;
  $('dlgDetail').close();
  showTab('voucher');
  if (fresh) openDetailByKey(keyOf(fresh), {voucher: true, row: fresh});
}

$('proofMismatchAck')?.addEventListener('change', () => {
  $('btnProofDone').disabled = !proofCanComplete();
});
$('btnProofDone').onclick = () => completeProofFlow(detailRow);

$('btnRefreshBills').onclick = () => loadBills();
$('bankSelect').addEventListener('change', () => {
  syncBankEditBtn($('bankSelect'), $('btnEditBank'));
  if (createBankMode === 'edit') closeBankForm('create');
});
$('btnAddBank').onclick = () => {
  if (!picked) { alert('เลือกเจ้าหนี้ก่อน'); return; }
  openBankForm('create', 'add', null);
};
$('btnEditBank').onclick = () => {
  const row = createBanks.find(b => String(b.bank_id) === String($('bankSelect').value));
  if (!row) return;
  openBankForm('create', 'edit', row);
};
$('btnSaveBank').onclick = async () => {
  try { await saveBankForm('create'); } catch (e) { alert(e.message); }
};
$('btnCancelBank').onclick = () => closeBankForm('create');

function renderCreateBillThumbs() {
  const box = $('billThumbs');
  if (!box) return;
  box.innerHTML = thumbsHtml(createBillImages, {
    canDelete: true,
    allowDeleteLast: true,
    emptyHtml: '',
  });
}
async function uploadBillFiles(files) {
  const noteno = $('noteno').value.trim();
  if (!picked || !noteno) { alert('เลือกเจ้าหนี้และกรอกเลขที่ใบวางบิลก่อน'); return; }
  for (const file of files) {
    if (file.size > MAX_FILE_BYTES) { alert(`${file.name} เกิน 10 MB`); continue; }
    const fd = new FormData();
    fd.append('acctno', picked.acctno);
    fd.append('noteno', noteno);
    fd.append('file', file);
    const r = await fetch('/pay-notes/api/images/bill', {method:'POST', body: fd});
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { alert(j.detail || j.error); continue; }
    uploadedPaths.push(j.path);
    createBillImages.push({path: j.path, url: j.url || '', name: file.name || j.path});
    renderCreateBillThumbs();
  }
}
async function deleteCreateBillImage(path) {
  const noteno = $('noteno').value.trim();
  if (!picked || !noteno || !path) return;
  try {
    const j = await deleteStoredBillImage(picked.acctno, noteno, path);
    if (!j) return;
    createBillImages = createBillImages.filter(img => img.path !== path);
    uploadedPaths = uploadedPaths.filter(p => p !== path);
    renderCreateBillThumbs();
  } catch (e) {
    alert(e.message || 'ลบไม่สำเร็จ');
  }
}
$('billThumbs').addEventListener('click', (e) => {
  const btn = e.target.closest('[data-del-path]');
  if (!btn || btn.disabled) return;
  e.preventDefault();
  e.stopPropagation();
  deleteCreateBillImage(btn.dataset.delPath);
});

async function uploadScanRefBillImages(noteno) {
  if (!scanRefFiles.length || !picked || !noteno) return false;
  for (const file of scanRefFiles) {
    const fd = new FormData();
    fd.append('acctno', picked.acctno);
    fd.append('noteno', noteno);
    fd.append('file', file, file.name || 'scan.jpg');
    const r = await fetch('/pay-notes/api/images/bill', {method:'POST', body: fd});
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(j.detail || j.error || r.statusText);
    uploadedPaths.push(j.path);
    createBillImages.push({path: j.path, url: j.url || '', name: file.name || j.path});
    renderCreateBillThumbs();
  }
  return true;
}
wireDropZone($('dropBill'), $('billImages'), uploadBillFiles);

$('btnCreateNote').onclick = async () => {
  const noteno = $('noteno').value.trim();
  const due = $('dueDate').value;
  const bank_id = $('bankSelect').value;
  const billnos = [...$('billList').querySelectorAll('input:checked')].map(x => x.value);
  $('createMsg').innerHTML = '';
  if (!WRITE_ENABLED) { $('createMsg').innerHTML = '<p class="err">KSS write ปิดอยู่ (PAY_NOTES_WRITE_ENABLED)</p>'; return; }
  if (!picked) { $('createMsg').innerHTML = '<p class="err">เลือกเจ้าหนี้</p>'; return; }
  if (!noteno || !due || !bank_id) { $('createMsg').innerHTML = '<p class="err">กรอกเลขใบวางบิล เลือกวันครบกำหนด และบัญชีธนาคาร</p>'; return; }
  if (!billnos.length) { $('createMsg').innerHTML = '<p class="err">เลือกบิลอย่างน้อย 1</p>'; return; }
  const assist = createMode === 'assist' && AI_ENABLED;
  if (assist && !scanRefFiles.length && !uploadedPaths.length) {
    $('createMsg').innerHTML = '<p class="err">สแกนเอกสารอ้างอิงก่อนบันทึก หรือเปลี่ยนเป็นกรอกเอง</p>';
    return;
  }
  if (!assist && !uploadedPaths.length) {
    $('createMsg').innerHTML = '<p class="err">อัปโหลดเอกสารอย่างน้อย 1</p>';
    return;
  }
  if (assist && scanRefFiles.length && !uploadedPaths.length) {
    $('createMsg').innerHTML = '<p class="muted">กำลังอัปโหลดเอกสารอ้างอิง…</p>';
    try {
      await uploadScanRefBillImages(noteno);
    } catch (e) {
      $('createMsg').innerHTML = `<p class="err">อัปโหลดเอกสารไม่สำเร็จ: ${esc(e.message)}</p>`;
      return;
    }
  }
  if (!uploadedPaths.length) {
    $('createMsg').innerHTML = '<p class="err">อัปโหลดเอกสารอย่างน้อย 1</p>';
    return;
  }
  const { total } = selectedBillTotal();
  if (resolveDiscAmount(total) - total > 1e-9) {
    $('createMsg').innerHTML = '<p class="err">ส่วนลดมากกว่ายอดบิล</p>'; return;
  }
  let confirmUnmapped = false;
  try {
    let res;
    while (true) {
      try {
        res = await api('/notes', {
          method:'POST', headers:{'Content-Type':'application/json'},
          body: JSON.stringify({
            acctno: picked.acctno, acctname: picked.acctname, noteno, due_date: due,
            bank_id, billnos, discount_mode: discMode,
            discount_input: Number($('discInput').value || 0),
            ...readRemarkForm('note'),
            kbiz_datetime: notePayMethod === 'cheque' ? null : (($('kbizDatetime').value || '').trim() || null),
            settle_method: notePayMethod,
            confirm_unmapped: confirmUnmapped
          })
        });
        break;
      } catch (e) {
        await confirmUnmappedOrThrow(e);
        confirmUnmapped = true;
      }
    }
    const rem = res.reminder || {};
    const discShow = Number(rem.discount_amount != null ? rem.discount_amount : resolveDiscAmount(total));
    const netShow = Math.max(0, Number(res.billamt || total) - discShow);
    const noteLabel = esc(res.noteno_display || displayNoteno(res.noteno));
    const discLabel = esc(formatDiscountLabel(rem, discShow, {withPrefix: true}));
    const reuseNote = res.is_reused_label && res.reuse_hint
      ? `<br/><span class="note-reuse-hint" style="display:inline-block;margin-top:.45rem">${esc(res.reuse_hint)}</span>`
      : '';
    const discBit = discShow ? ` · ${discLabel}` : '';
    $('createMsg').innerHTML = `<p class="ok">บันทึกใบวางบิลแล้ว · ${noteLabel}${discBit} · จ่าย ${fmtMoney(netShow)}${reuseNote}</p>`;
    uploadedPaths = [];
    createBillImages = [];
    scanRefFiles = [];
    renderScanRefPreview([]);
    $('billThumbs').innerHTML = '';
    $('discInput').value = '0.00';
    resetRemarkForm('note', picked?.acctno || '');
    $('kbizDatetime').value = '';
    setNotePayMethod('transfer', 'note');
    setDiscMode('amount');
    await loadBills();
    setTimeout(() => { showTab('pending'); }, 600);
  } catch (e) {
    $('createMsg').innerHTML = `<p class="err">${esc(e.message)}</p>`;
    await loadBills();
  }
};

async function openEditNote(key, returnTab) {
  const row = findRow(key) || pendingRows.find(r => keyOf(r) === key);
  if (!row || !row.is_editable) { alert('ใบวางบิลนี้แก้ไขไม่ได้'); return; }
  editTarget = row;
  editReturnTab = returnTab || 'pending';
  showEditPanel(true);
  setCrumb('edit', `${notenoReuseMeta(row).display} · ${row.acctno}`);
  $('editTitle').textContent = `แก้ไขใบวางบิล ${notenoReuseMeta(row).display}`;
  $('editVendor').value = `${row.acctno} — ${row.acctname || ''}`;
  $('editNoteno').value = notenoReuseMeta(row).display;
  renderNotenoReuseHint($('editReuseWrap'), row);
  const rem = row.reminder || {};
  $('editDueDate').value = remDue(row);
  fillRemarkForm('edit', rem, row.acctno);
  $('editKbizDatetime').value = toDatetimeLocal(rem.kbiz_datetime);
  setNotePayMethod(noteSettleMethod(row), 'edit');
  editDiscMode = rem.discount_mode === 'percent' ? 'percent' : 'amount';
  $('editDiscInput').value = rem.discount_input != null ? rem.discount_input : (rem.discount_amount || 0);
  setEditDiscMode(editDiscMode);
  $('editMsg').innerHTML = '';
  $('editBillThumbs').innerHTML = '<p class="muted">กำลังโหลดรูป…</p>';
  if ($('btnCancelNote')) $('btnCancelNote').classList.toggle('hidden', !WRITE_ENABLED);
  closeBankForm('edit');
  await loadEditBanks(rem.bank_id);
  await loadEditBills();
  const det = await api(`/notes${noteQs(row.acctno, row.noteno)}`);
  renderEditBillThumbs(det.bill_images || []);
  wireDatePickers($('panelEdit'));
}
function renderEditBillThumbs(images) {
  const box = $('editBillThumbs');
  if (!box) return;
  box.innerHTML = thumbsHtml(images || [], {
    canDelete: WRITE_ENABLED,
    allowDeleteLast: true,
    emptyHtml: '<p class="muted">ไม่มีรูปใบวางบิล · อัปโหลดรูปที่ถูกต้องได้ด้านบน</p>',
  });
}
async function deleteEditBillImage(path) {
  if (!editTarget || !path || !WRITE_ENABLED) return;
  try {
    const j = await deleteStoredBillImage(editTarget.acctno, editTarget.noteno, path);
    if (!j) return;
    renderEditBillThumbs(j.remaining || []);
  } catch (e) {
    alert(e.message || 'ลบไม่สำเร็จ');
  }
}
$('editBillThumbs').addEventListener('click', (e) => {
  const btn = e.target.closest('[data-del-path]');
  if (!btn || btn.disabled) return;
  e.preventDefault();
  e.stopPropagation();
  deleteEditBillImage(btn.dataset.delPath);
});
async function loadEditBills() {
  if (!editTarget) return;
  $('editBillList').innerHTML = `<tr><td colspan="4" class="empty">กำลังโหลด…</td></tr>`;
  const rows = await api('/bills?acctno=' + encodeURIComponent(editTarget.acctno) + '&noteno=' + encodeURIComponent(editTarget.noteno));
  $('editBillList').innerHTML = rows.map(b =>
    `<tr>
      <td data-label=""><input type="checkbox" value="${esc(b.BILLNO)}" data-amt="${Number(b.AFTERTAX)||0}" data-billdate="${esc(String(b.BILLDATE||'').slice(0,10))}" ${b.attached ? 'checked' : ''} aria-label="เลือกบิล ${esc(b.BILLNO)}"/></td>
      <td data-label="เลขที่บิล">${esc(b.BILLNO)}</td>
      <td data-label="วันที่">${fmtDate(b.BILLDATE)}</td>
      <td class="num" data-label="ยอด (บาท)">${fmtMoney(b.AFTERTAX)}</td>
    </tr>`
  ).join('') || `<tr><td colspan="4" class="empty">ไม่มีบิล</td></tr>`;
  $('editBillList').querySelectorAll('input[type=checkbox]').forEach(cb => cb.addEventListener('change', updateEditBillSelectStatus));
  updateEditBillSelectStatus();
}
function editSelectedBillTotal() {
  const checked = [...$('editBillList').querySelectorAll('input[type=checkbox]:checked')];
  return { n: checked.length, total: checked.reduce((s, cb) => s + (Number(cb.dataset.amt) || 0), 0) };
}
function resolveEditDiscAmount(bill) {
  const raw = Number($('editDiscInput').value || 0);
  if (editDiscMode === 'percent') return Math.round(bill * Math.min(raw, 100) / 100 * 100) / 100;
  return Math.round(raw * 100) / 100;
}
function syncEditDiscPreview() {
  const { total } = editSelectedBillTotal();
  const disc = resolveEditDiscAmount(total);
  $('editDiscBillAmt').textContent = fmtMoney(total);
  $('editDiscResolved').textContent = fmtMoney(disc);
  $('editDiscNetAmt').textContent = fmtMoney(Math.max(0, total - disc));
}
function setEditDiscMode(mode) {
  editDiscMode = mode === 'percent' ? 'percent' : 'amount';
  $('editDiscModeAmount').classList.toggle('on', editDiscMode === 'amount');
  $('editDiscModePercent').classList.toggle('on', editDiscMode === 'percent');
  $('editDiscInputLabel').textContent = editDiscMode === 'percent' ? 'ส่วนลด (%)' : 'ส่วนลด (บาท)';
  syncEditDiscPreview();
}
function updateEditBillSelectStatus() {
  const { n, total } = editSelectedBillTotal();
  $('editBillSelectStatus').textContent = `เลือก ${n} บิล`;
  $('editBillSelectTotal').textContent = `ยอดรวม ${fmtMoney(total)} บาท`;
  syncEditDiscPreview();
  if (!$('editBillMonth').value) {
    const bills = [...$('editBillList').querySelectorAll('input:checked')].map(cb => ({ BILLDATE: cb.dataset.billdate }));
    const ym = suggestBillMonthYm(bills);
    if (ym) {
      $('editBillMonth').value = ym;
      syncRemarkPreview('edit', editTarget?.acctno || '');
    }
  }
}
$('editDiscModeAmount').onclick = () => setEditDiscMode('amount');
$('editDiscModePercent').onclick = () => setEditDiscMode('percent');
$('editDiscInput').addEventListener('input', syncEditDiscPreview);
$('btnRefreshEditBills').onclick = () => loadEditBills();
$('editBankSelect').addEventListener('change', () => {
  syncBankEditBtn($('editBankSelect'), $('btnEditEditBank'));
  if (editBankMode === 'edit') closeBankForm('edit');
});
$('btnEditAddBank').onclick = () => {
  if (!editTarget) return;
  openBankForm('edit', 'add', null);
};
$('btnEditEditBank').onclick = () => {
  const row = editBanks.find(b => String(b.bank_id) === String($('editBankSelect').value));
  if (!row) return;
  openBankForm('edit', 'edit', row);
};
$('btnEditSaveBank').onclick = async () => {
  try { await saveBankForm('edit'); } catch (e) { alert(e.message); }
};
$('btnEditCancelBank').onclick = () => closeBankForm('edit');
async function uploadEditBillFiles(files) {
  if (!editTarget) return;
  let uploaded = 0;
  for (const file of files) {
    if (file.size > MAX_FILE_BYTES) { alert(`${file.name} เกิน 10 MB`); continue; }
    const fd = new FormData();
    fd.append('acctno', editTarget.acctno);
    fd.append('noteno', editTarget.noteno);
    fd.append('file', file);
    const r = await fetch('/pay-notes/api/images/bill', {method:'POST', body: fd});
    const j = await r.json().catch(() => ({}));
    if (!r.ok) { alert(j.detail || j.error); continue; }
    uploaded += 1;
  }
  if (!uploaded) return;
  try {
    const images = await api('/images/bill' + noteQs(editTarget.acctno, editTarget.noteno));
    renderEditBillThumbs(images);
  } catch (e) {
    alert(e.message || 'โหลดรูปไม่สำเร็จ');
  }
}
wireDropZone($('dropEditBill'), $('editBillImages'), uploadEditBillFiles);

$('btnSaveEdit').onclick = async () => {
  if (!editTarget || !WRITE_ENABLED) { $('editMsg').innerHTML = '<p class="err">KSS write ปิดอยู่</p>'; return; }
  const billnos = [...$('editBillList').querySelectorAll('input:checked')].map(x => x.value);
  if (!billnos.length) { $('editMsg').innerHTML = '<p class="err">เลือกบิลอย่างน้อย 1</p>'; return; }
  const { total } = editSelectedBillTotal();
  if (resolveEditDiscAmount(total) - total > 1e-9) {
    $('editMsg').innerHTML = '<p class="err">ส่วนลดมากกว่ายอดบิล</p>'; return;
  }
  try {
    await api(`/notes${noteQs(editTarget.acctno, editTarget.noteno)}`, {
      method:'PATCH', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({
        billnos,
        due_date: $('editDueDate').value,
        bank_id: $('editBankSelect').value,
        ...readRemarkForm('edit'),
        kbiz_datetime: editPayMethod === 'cheque' ? null : (($('editKbizDatetime').value || '').trim() || null),
        settle_method: editPayMethod,
        discount_mode: editDiscMode,
        discount_input: Number($('editDiscInput').value || 0),
      })
    });
    $('editMsg').innerHTML = '<p class="ok">บันทึกแล้ว</p>';
    editTarget = null;
    setTimeout(() => showTab(editReturnTab), 500);
  } catch (e) { $('editMsg').innerHTML = `<p class="err">${esc(e.message)}</p>`; }
};

async function cancelNoteByKey(key, returnTab, opts) {
  opts = opts || {};
  if (!WRITE_ENABLED) { alert('KSS write ปิดอยู่'); return; }
  const row = findRow(key) || pendingRows.find(r => keyOf(r) === key) || (editTarget && keyOf(editTarget) === key ? editTarget : null);
  if (!row) { alert('ไม่พบใบวางบิล'); return; }
  if (row.is_editable === false || (row.voucno || '').trim()) {
    alert('ยกเลิกได้เฉพาะใบวางบิลที่ยังไม่บันทึกการจ่าย');
    return;
  }
  const label = notenoReuseMeta(row).display || row.noteno;
  const ok = confirm(
    `ยกเลิกใบวางบิล ${label} ของ ${row.acctno}?\n\nบิลที่ผูกไว้จะกลับมาเลือกได้ใหม่ · ใบวางบิลจะถูกทำเครื่องหมายยกเลิกใน KSS (ไม่ลบแถว)`
  );
  if (!ok) return;
  try {
    await api(`/notes${noteQs(row.acctno, row.noteno)}`, { method: 'DELETE' });
    if (opts.closeDetail) {
      try { $('dlgDetail').close(); } catch (_) {}
      detailRow = null;
    }
    if (editTarget && keyOf(editTarget) === keyOf(row)) {
      editTarget = null;
      showEditPanel(false);
    }
    await Promise.all([loadPending(), loadAwaitProof(), loadVouchers()]);
    if (byApVendor?.acctno === row.acctno) await loadByAp();
    if (returnTab) showTab(returnTab === 'byap' ? 'byap' : 'pending');
    else showTab('pending');
  } catch (e) {
    alert(e.message || 'ยกเลิกไม่สำเร็จ');
  }
}
$('btnCancelNote')?.addEventListener('click', () => {
  if (!editTarget) return;
  cancelNoteByKey(keyOf(editTarget), editReturnTab || 'pending');
});

wireDatePickers(document);
setDiscMode('amount');
setNotePayMethod('transfer', 'note');
$('billList').innerHTML = `<tr><td colspan="4" class="empty">เลือกเจ้าหนี้ก่อน</td></tr>`;
try {
  const saved = localStorage.getItem('kcw.pay_notes.create_mode');
  if (saved === 'assist' && AI_ENABLED) createMode = 'assist';
} catch (e) {}
applyCreateMode();
initPayBankSelect();
(function boot() {
  const h = (location.hash || '').replace('#','');
  if (h === 'cashbuy' || h === 'cash') showTab('cashbuy');
  else if (h === 'cashbuy-history' || h === 'cashhist') {
    showTab('cashbuy');
    setCashBuySub('history');
  }
  else if (h === 'pending') showTab('pending');
  else if (h === 'awaitproof') showTab('awaitproof');
  else if (h === 'voucher' || h === 'vouchers') showTab('voucher');
  else if (h === 'byap') showTab('byap');
  else showTab('create');
})();
</script>
</body>
</html>
"""
