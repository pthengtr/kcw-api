from __future__ import annotations

import html as html_lib
import json
import re

APP = "kcw-transfer"
SESSION_COOKIE = "kcw_transfer"
_BRANCH_LABELS = {"HQ": "HQ", "SYP": "SYP"}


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
    hq_ship_enabled: bool = False,
    syp_ship_enabled: bool = False,
    hq_receive_enabled: bool = False,
    syp_receive_enabled: bool = False,
    sticker_printer_model: str = "te310",
    sticker_printer_host: str = "",
) -> str:
    who = (user_name or "operator").strip()
    site_u = (site or "HQ").upper()
    ship_on = syp_ship_enabled if site_u == "SYP" else hq_ship_enabled
    recv_on = syp_receive_enabled if site_u == "SYP" else hq_receive_enabled
    other = "HQ" if site_u == "SYP" else "SYP"
    site_label = _BRANCH_LABELS.get(site_u, site_u)
    other_label = _BRANCH_LABELS.get(other, other)
    # HQ = blue, SYP = teal — distinct at a glance on phone / shared screens
    theme_color = "#e8eef8" if site_u == "HQ" else "#e6f5f2"
    model = (sticker_printer_model or "te310").strip() or "te310"
    host = (sticker_printer_host or "").strip()
    return (
        _HTML.replace("__USER_JSON__", json.dumps(who, ensure_ascii=False))
        .replace("__USER__", html_lib.escape(who))
        .replace("__SITE__", site_u)
        .replace("__OTHER__", other)
        .replace("__SITE_LABEL__", site_label)
        .replace("__OTHER_LABEL__", other_label)
        .replace("__THEME_COLOR__", theme_color)
        .replace('__SHIP_WRITE__ === "true"', "true" if ship_on else "false")
        .replace('__RECV_WRITE__ === "true"', "true" if recv_on else "false")
        .replace("__INITIALS__", html_lib.escape(initials(who)))
        .replace("__STICKER_MODEL_JSON__", json.dumps(model, ensure_ascii=False))
        .replace("__STICKER_HOST_JSON__", json.dumps(host, ensure_ascii=False))
    )


_HTML = r"""<!doctype html>
<html lang="th" data-theme="light" data-site="__SITE__">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"/>
<meta name="color-scheme" content="light"/>
<meta name="theme-color" content="__THEME_COLOR__" id="themeColor"/>
<title>โอนสินค้า · __SITE_LABEL__</title>
<link href="https://fonts.googleapis.com/css2?family=Prompt:wght@400;500;600;700&display=swap" rel="stylesheet"/>
<style>
:root{
  --ok:#15803d;--warn:#c2410c;--down:#dc2626;--card:#fff;--line:#e5e9f2;--text:#111827;--muted:#6b7280;
  --shadow:0 1px 2px rgba(16,24,40,.06),0 4px 12px rgba(16,24,40,.04);
  /* defaults = HQ blue */
  --acc:#2563eb;--acc-soft:#dbeafe;--acc-mid:#93c5fd;--acc-pick:#eff6ff;--acc-pick-card:#eff6ff;
  --page-bg:#e8eef8;--hdr-bar:#2563eb;--site-badge-bg:#1e40af;
}
html[data-site="HQ"]{
  --acc:#2563eb;--acc-soft:#dbeafe;--acc-mid:#93c5fd;--acc-pick:#eff6ff;--acc-pick-card:#eff6ff;
  --page-bg:#e8eef8;--hdr-bar:#2563eb;--site-badge-bg:#1e40af;
}
html[data-site="SYP"]{
  --acc:#0f766e;--acc-soft:#ccfbf1;--acc-mid:#5eead4;--acc-pick:#f0fdfa;--acc-pick-card:#f0fdfa;
  --page-bg:#e6f5f2;--hdr-bar:#0f766e;--site-badge-bg:#115e59;
}
*{box-sizing:border-box}body{margin:0;font-family:Prompt,sans-serif;background:var(--page-bg);color:var(--text)}
button{font:inherit;color:var(--text);-webkit-appearance:none;appearance:none}
.hdr{position:sticky;top:0;z-index:20;background:#fff;border-bottom:1px solid var(--line);border-top:3px solid var(--hdr-bar);box-shadow:var(--shadow)}
.hdr-top{display:flex;align-items:center;gap:.65rem;padding:.55rem 1rem .4rem}
.hdr-main{flex:1;min-width:0}
.hdr h1{margin:0;font-size:1.05rem;color:var(--text)}.hdr .sub{font-size:.78rem;color:var(--muted)}
.site-badge{flex:0 0 auto;display:inline-flex;align-items:center;gap:.25rem;padding:.28rem .55rem;border-radius:999px;background:var(--site-badge-bg);color:#fff;font-size:.72rem;font-weight:700;letter-spacing:.02em;line-height:1.2;white-space:nowrap}
.site-badge .code{opacity:.9;font-weight:600}
.back-btn{border:1px solid var(--line);background:#fff;color:var(--text);border-radius:10px;padding:.4rem .7rem;font:inherit;cursor:pointer;white-space:nowrap}
.top-nav{display:flex;gap:.3rem;padding:0 .65rem .55rem;overflow-x:auto;-webkit-overflow-scrolling:touch;scrollbar-width:none}
.top-nav::-webkit-scrollbar{display:none}
.top-nav-btn{flex:1 1 0;min-width:4.5rem;border:1px solid var(--line);background:#fff;color:var(--text);border-radius:10px;padding:.4rem .35rem;font:inherit;font-size:.72rem;font-weight:600;cursor:pointer;text-align:center;line-height:1.25;white-space:nowrap}
.top-nav-btn .nav-count{display:inline-block;margin-left:.2rem;padding:.05rem .35rem;border-radius:999px;background:var(--acc-soft);color:var(--acc);font-size:.65rem;font-weight:700}
.top-nav-btn.on{background:var(--acc);color:#fff;border-color:var(--acc)}
.top-nav-btn.on .nav-count{background:rgba(255,255,255,.25);color:#fff}
.top-nav-group{display:contents}
main{padding:1rem;max-width:1200px;margin:0 auto;width:100%}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:1rem;box-shadow:var(--shadow);margin-bottom:.85rem}
.card:has(.view-table){overflow:visible}
.card-table{padding-bottom:0}
.card-table > .view-table > .table-wrap{margin-top:.5rem}
.card-table > .view-table > .table-wrap:last-child{margin-bottom:0;border-radius:0 0 12px 12px}
.card-table > .view-cards{padding-top:.5rem}
.card-table > .row-actions{margin:1rem}
.table-wrap{
  overflow:auto;
  -webkit-overflow-scrolling:touch;
  max-height:min(58vh,26rem);
  border:1px solid var(--line);
  border-radius:12px;
  background:var(--card);
}
.table-wrap--tall{max-height:min(72vh,34rem)}
.modal .table-wrap{max-height:min(50vh,22rem)}
table{width:100%;border-collapse:separate;border-spacing:0;font-size:.88rem}
thead th{
  position:sticky;
  top:0;
  z-index:2;
  background:#f8fafc;
  box-shadow:0 1px 0 var(--line);
  font-weight:600;
  white-space:nowrap;
}
th,td{padding:.55rem .65rem;border-bottom:1px solid var(--line);text-align:left;vertical-align:middle}
th.num,td.num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
tbody tr:hover td{background:#f8fafc}
tbody tr:last-child td{border-bottom:0}
.badge{display:inline-block;padding:.15rem .5rem;border-radius:999px;font-size:.72rem;font-weight:600}
.b-requested{background:var(--acc-soft);color:var(--acc)}.b-await{background:#ffedd5;color:#c2410c}.b-done{background:#dcfce7;color:#15803d}.b-wave{background:#e0f2fe;color:#0369a1}.b-alert{background:#fee2e2;color:#b91c1c}
.flag-mismatch{color:#b91c1c;font-weight:700}
.qty-mismatch{color:#b91c1c;font-weight:600}
.alert-banner{background:#fef2f2;border:1px solid #fecaca;color:#991b1b;border-radius:8px;padding:.5rem .75rem;margin:.5rem 0;font-size:.85rem}
tr.row-mismatch td{background:#fff7f7}
.item-card.row-mismatch{border-color:#fecaca;background:#fff7f7}
.btn{border:0;border-radius:10px;padding:.55rem 1rem;font-family:inherit;font-weight:600;cursor:pointer;color:var(--text)}
.btn-primary{background:var(--acc);color:#fff}.btn-ghost{background:#fff;border:1px solid var(--line);color:var(--text)}
.btn-tiny{font-size:.78rem;padding:.2rem .45rem;white-space:nowrap}
.btn:disabled{opacity:.45;cursor:not-allowed}
.btn-block{width:100%;text-align:left}
.row-actions{display:flex;gap:.5rem;flex-wrap:wrap;margin-top:.75rem}
.empty{color:var(--muted);text-align:center;padding:2rem 1rem}
#busy{position:fixed;inset:0;background:rgba(255,255,255,.75);display:none;align-items:center;justify-content:center;z-index:50;font-weight:600}
body.busy #busy{display:flex}
.dir{font-size:.75rem;color:var(--muted)}
.qty-input{width:5rem;padding:.35rem .5rem;border:1px solid var(--line);border-radius:8px;font-family:inherit;color:var(--text);background:#fff;color-scheme:light}
.text-input{flex:1;min-width:0;padding:.5rem;border:1px solid var(--line);border-radius:8px;font-family:inherit;color:var(--text);background:#fff;color-scheme:light}
.prep-ship-as{width:7.5rem;max-width:100%;padding:.35rem .5rem;font-size:.82rem}
.search-bar{display:flex;gap:.5rem;align-items:center;margin-bottom:.75rem}
.search-bar .text-input{flex:1}
.tool-section{border:1px solid var(--line);border-radius:12px;padding:.75rem;background:#f8fafc;margin-bottom:.75rem}
.tool-section .tool-title{font-size:.82rem;font-weight:600;margin:0 0 .5rem;color:var(--text)}
.tool-row{display:flex;gap:.5rem;align-items:flex-end;flex-wrap:wrap}
.field{flex:1;min-width:7rem}
.field label{display:block;font-size:.72rem;color:var(--muted);margin-bottom:.25rem}
.field .qty-input,.field .text-input{width:100%}
.unit-select{padding:.35rem .5rem;border:1px solid var(--line);border-radius:8px;font-family:inherit;font-size:.82rem;color:var(--text);background:#fff;color-scheme:light}
.meta{font-size:.72rem;color:var(--muted);line-height:1.35}
.toast{position:fixed;bottom:1rem;left:50%;transform:translateX(-50%);background:#111827;color:#fff;padding:.55rem 1rem;border-radius:10px;font-size:.85rem;z-index:70;display:none;max-width:90vw;text-align:center}
.toast.on{display:block}
.modal-backdrop{position:fixed;inset:0;background:rgba(0,0,0,.35);display:none;align-items:center;justify-content:center;z-index:60;padding:1rem}
.modal-backdrop.on{display:flex}
.modal{background:#fff;border-radius:14px;max-width:640px;width:100%;max-height:90vh;overflow:auto;padding:1rem;box-shadow:var(--shadow)}
.modal h2{margin:0 0 .75rem;font-size:1rem}
#printSheet{
  position:absolute; left:-10000px; top:0; width:5cm;
  overflow:hidden; pointer-events:none; opacity:0;
}
@media print{
  body > *:not(#printSheet){display:none !important}
  #printSheet{
    display:block !important; position:static !important; inset:auto !important; left:auto !important;
    width:auto !important; max-width:none !important; margin:0 !important; padding:16px !important;
    background:#fff !important; color:#000 !important; font-family:Prompt,sans-serif;
    opacity:1 !important; pointer-events:auto !important; overflow:visible !important;
    -webkit-print-color-adjust:exact; print-color-adjust:exact;
  }
  #printSheet table{width:100%; border-collapse:collapse; font-size:11pt}
  #printSheet th,#printSheet td{border:1px solid #ccc; padding:6px 8px; text-align:left}
  #printSheet th.num,#printSheet td.num{text-align:right}
  #printSheet .sig{margin-top:2rem; display:grid; grid-template-columns:1fr 1fr; gap:2rem}
  #printSheet .evidence{display:flex;flex-wrap:wrap;gap:8px;margin-top:8px}
  #printSheet .evidence img{width:3.2cm;height:3.2cm;object-fit:cover;border:1px solid #ccc}
  #printSheet .sig-box{border-top:1px solid #999; padding-top:.5rem; font-size:10pt}
}
.action-grid{display:grid;gap:.85rem}
.action-group{display:grid;gap:.55rem}
.action-group-label{margin:0;font-size:.72rem;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:var(--muted)}
.action-card{border:1px solid var(--line);border-radius:14px;padding:1rem;background:#fff;color:var(--text);cursor:pointer;text-align:left;transition:border-color .15s,box-shadow .15s;width:100%}
.action-card:hover,.action-card:focus{border-color:var(--acc);box-shadow:var(--shadow);outline:none}
.action-card .title{font-size:1rem;font-weight:700;margin:0 0 .25rem;color:var(--text)}
.action-card .desc{font-size:.82rem;color:var(--muted);margin:0;line-height:1.45}
.action-card .count{display:inline-block;margin-top:.55rem;font-size:.75rem;font-weight:600;color:var(--acc);background:var(--acc-soft);padding:.2rem .55rem;border-radius:999px}
.no-stock{color:var(--muted);font-weight:600;font-size:.85rem}
.stock-legend{font-size:.72rem;color:var(--muted);margin:.65rem 0 0;line-height:1.45}
.flow-hint{font-size:.82rem;color:var(--muted);background:#f8fafc;border:1px dashed var(--line);border-radius:12px;padding:.75rem .85rem;margin-bottom:.85rem;line-height:1.5}
.info-toggle{margin:.75rem 0;border:1px solid #fde68a;border-radius:12px;background:#fffbeb;overflow:hidden}
.info-toggle summary{cursor:pointer;padding:.6rem .85rem;font-size:.82rem;font-weight:600;color:#92400e;list-style:none;display:flex;align-items:center;gap:.35rem;user-select:none}
.info-toggle summary::-webkit-details-marker{display:none}
.info-toggle summary::before{content:"▸";font-size:.7rem;transition:transform .15s;flex-shrink:0}
.info-toggle[open] summary::before{transform:rotate(90deg)}
.info-toggle .info-body{padding:.65rem .85rem .75rem;border-top:1px solid #fde68a;font-size:.82rem;color:var(--text);line-height:1.55}
.info-toggle .info-body strong{color:#92400e}
.stk-prn-helper{
  display:flex;align-items:center;justify-content:space-between;gap:.5rem .75rem;flex-wrap:wrap;
  margin:.55rem 0 0;padding:.4rem .65rem;
  border:1px solid var(--line);border-radius:10px;background:#f8fafc;
}
.stk-prn-helper .stk-prn-helper-text{font-size:.72rem;color:var(--muted);line-height:1.35;min-width:0}
.stk-prn-helper a{
  flex:0 0 auto;font-size:.78rem;font-weight:600;color:var(--acc);text-decoration:none;
  padding:.25rem .55rem;border:1px solid #c5d4ce;
  border-radius:999px;background:#fff;white-space:nowrap;
}
.stk-prn-helper a:hover{background:#eef7f3}
.bill-explain{font-size:.82rem;color:var(--text);background:#fffbeb;border:1px solid #fde68a;border-radius:12px;padding:.75rem .85rem;margin:.75rem 0;line-height:1.55}
.bill-explain strong{color:#92400e}
.bill-steps{margin:.45rem 0 0;padding-left:1.15rem}
.bill-steps li{margin:.35rem 0}
.bill-when{font-weight:600}
.bill-none{color:var(--warn);font-weight:500}
.steps{display:flex;gap:.25rem;margin-bottom:.55rem;flex-wrap:nowrap}
.step{flex:1;min-width:0;text-align:center;padding:.28rem .25rem;border-radius:8px;font-size:.68rem;background:#fff;border:1px solid var(--line);color:var(--muted);line-height:1.2}
.step.on{background:var(--acc);color:#fff;border-color:var(--acc);font-weight:600}
.step.done{background:#dcfce7;color:var(--ok);border-color:#bbf7d0}
.step-label{display:none}
.row-clickable{cursor:pointer}
.row-clickable:hover td{background:#f8fafc}
.status-tabs{display:flex;gap:.35rem;margin-bottom:.75rem;flex-wrap:wrap}
.status-tab{border:1px solid var(--line);background:#fff;color:var(--text);border-radius:999px;padding:.4rem .75rem;font-size:.8rem;cursor:pointer;font-family:inherit}
.status-tab.on{background:var(--acc);color:#fff;border-color:var(--acc)}
.seg-tabs{display:flex;gap:.4rem;margin:0 0 .75rem;flex-wrap:wrap}
.seg-tab{border:1px solid var(--line);background:#fff;border-radius:999px;padding:.4rem .8rem;font-family:inherit;font-weight:700;cursor:pointer;color:var(--text)}
.seg-tab.on{background:#5b21b6;color:#fff;border-color:#5b21b6}
.badge-ai{background:#ede9fe;color:#5b21b6;margin-left:.2rem}
.ai-date{display:block;margin-top:.15rem;font-size:.72rem;font-weight:600;color:#6d28d9;white-space:normal}
.ai-note{display:block;margin-top:.15rem;font-size:.72rem;font-weight:700;color:#5b21b6}
tr.row-ai td{background:#f5f3ff}
.item-card.row-ai{border-color:#ddd6fe;background:#f5f3ff}
.pipeline{display:flex;gap:.25rem;align-items:center;font-size:.68rem;color:var(--muted);margin-top:.35rem}
.pipe-dot{width:.45rem;height:.45rem;border-radius:50%;background:#d1d5db;flex-shrink:0}
.pipe-dot.on{background:var(--acc)}.pipe-dot.done{background:var(--ok)}
.view-cards{display:none}
.item-cards{display:flex;flex-direction:column;gap:.55rem}
.item-card{border:1px solid var(--line);border-radius:12px;padding:.75rem .85rem;background:#fff}
.item-card.row-clickable{cursor:pointer;transition:border-color .15s,box-shadow .15s}
.item-card.row-clickable:hover,.item-card.row-clickable:focus-within{border-color:var(--acc);box-shadow:var(--shadow)}
.item-card-head{display:flex;align-items:baseline;justify-content:space-between;gap:.5rem;flex-wrap:wrap;margin-bottom:.35rem}
.item-card-head code{font-size:.92rem}
.item-card-desc{font-size:.85rem;margin-bottom:.5rem;line-height:1.4;color:var(--text)}
.model{font-size:.78rem;color:var(--muted);margin-top:.15rem;line-height:1.35}
.item-card-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.4rem .75rem;margin-bottom:.45rem}
.item-field .lbl{display:block;font-size:.68rem;color:var(--muted);margin-bottom:.12rem}
.item-field .val{font-size:.85rem;line-height:1.35}
.item-field.num .val{text-align:right;font-variant-numeric:tabular-nums}
.item-card-actions{display:flex;gap:.5rem;flex-wrap:wrap;align-items:center;margin-top:.35rem}
.item-card-actions .btn{margin-left:auto}
.item-card-actions .qty-input,.item-card-actions .unit-select{flex:0 0 auto}
.pick-check{width:1.1rem;height:1.1rem;accent-color:var(--acc);cursor:pointer}
tr.row-picked td{background:var(--acc-pick)}
.item-card.row-picked{border-color:var(--acc-mid);background:var(--acc-pick-card)}
.commit-bar{
  position:sticky; bottom:0; z-index:15;
  display:flex; gap:.5rem; flex-wrap:wrap; align-items:center;
  margin:0 -1rem -1rem; padding:.75rem 1rem calc(.75rem + env(safe-area-inset-bottom,0px));
  background:#fff; border-top:1px solid var(--line);
  box-shadow:0 -4px 12px rgba(16,24,40,.06);
}
.commit-bar .commit-meta{flex:1; min-width:8rem; font-size:.82rem; color:var(--muted)}
.commit-bar .commit-meta strong{color:var(--text)}
/* Request pick step: keep Continue on screen. Sticky-in-card was covered by รายการในคำขอ. */
body.request-picking main{padding-bottom:calc(6.25rem + env(safe-area-inset-bottom,0px))}
.request-dock{
  position:fixed; left:0; right:0; bottom:0; z-index:18;
  background:#fff; border-top:1px solid var(--line);
  box-shadow:0 -4px 16px rgba(16,24,40,.10);
  padding:.65rem 1rem calc(.65rem + env(safe-area-inset-bottom,0px));
}
.request-dock .commit-bar{
  position:static; margin:0 auto; padding:0; border:0; box-shadow:none;
  max-width:1200px; background:transparent;
}
.request-dock .btn-primary{min-width:9.5rem}
@media (min-width:900px){
  main{padding:1.25rem 1.5rem}
  .table-wrap table{table-layout:auto}
}
@media (max-width:640px){
  main{padding:.75rem .65rem calc(.85rem + env(safe-area-inset-bottom,0px));padding-left:max(.65rem,env(safe-area-inset-left,0px));padding-right:max(.65rem,env(safe-area-inset-right,0px));min-width:0}
  .hdr-top{padding:.5rem max(.65rem,env(safe-area-inset-left,0px)) .3rem max(.65rem,env(safe-area-inset-right,0px))}
  .hdr h1{font-size:.98rem;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .hdr .sub{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .site-badge{font-size:.65rem;padding:.22rem .45rem;max-width:42vw;overflow:hidden;text-overflow:ellipsis}
  .top-nav{padding:0 max(.5rem,env(safe-area-inset-left,0px)) .5rem max(.5rem,env(safe-area-inset-right,0px));gap:.25rem}
  .top-nav-btn{font-size:.68rem;padding:.38rem .28rem;min-width:4.1rem}
  .card{padding:.85rem .8rem;border-radius:12px;margin-bottom:.65rem;min-width:0}
  .card:not(:has(.view-table)):not(:has(.view-cards)){overflow:hidden}
  .card:has(.view-table){overflow:visible}
  .view-table{display:none !important}
  .view-cards{display:block}
  .item-card{padding:.7rem .75rem;border-radius:10px}
  .item-card-grid{grid-template-columns:1fr 1fr}
  .item-card-actions .btn{width:100%;margin-left:0;text-align:center}
  .item-card-actions:has(.qty-input){justify-content:space-between}
  .item-card-actions .qty-input{flex:1;min-width:0;max-width:5.5rem}
  .item-card-actions .unit-select{flex:1;min-width:0;max-width:6.5rem}
  .table-wrap{-webkit-overflow-scrolling:touch;max-width:100%;max-height:min(52vh,22rem)}
  .table-wrap--tall{max-height:min(65vh,30rem)}
  .modal .table-wrap{max-height:min(42vh,18rem)}
  table{font-size:.8rem}
  th,td{padding:.45rem .5rem;vertical-align:top}
  th{white-space:nowrap}
  td code{word-break:break-all}
  .steps{display:flex;flex-wrap:nowrap;gap:.2rem;margin-bottom:.5rem}
  .step{flex:1;min-width:0;padding:.26rem .2rem;font-size:.65rem}
  .flow-hint,.info-toggle{font-size:.78rem;padding:.55rem .7rem;margin-bottom:.55rem}
  .info-toggle summary{padding:.55rem .75rem;font-size:.78rem}
  .info-toggle .info-body{padding:.55rem .75rem .65rem}
  .action-card{padding:.9rem .85rem}
  .action-card .title{font-size:.95rem}
  .row-actions{gap:.4rem}
  .row-actions .btn{flex:1 1 auto;min-width:0;text-align:center;padding:.55rem .7rem;font-size:.85rem}
  td.row-actions{display:flex;flex-direction:column;gap:.35rem;align-items:stretch;white-space:normal;min-width:4.75rem}
  td.row-actions .btn{width:100%;padding:.42rem .5rem;font-size:.76rem}
  td .btn{padding:.42rem .55rem;font-size:.76rem}
  .pipeline{flex-wrap:wrap;row-gap:.15rem;max-width:9.5rem}
  .tool-row{flex-direction:column;align-items:stretch}
  .tool-row .field{min-width:0;max-width:none!important;width:100%}
  .tool-row .btn{width:100%;margin:0}
  .search-bar{margin-bottom:.65rem}
  .status-tabs{display:flex;gap:.35rem}
  .status-tab{flex:1;text-align:center;padding:.45rem .5rem;font-size:.76rem}
  .qty-input{width:4.25rem;max-width:100%}
  .unit-select{max-width:5.5rem}
  .modal-backdrop{padding:0;align-items:flex-end}
  .modal{border-radius:16px 16px 0 0;max-height:88vh;padding:.9rem .85rem calc(.9rem + env(safe-area-inset-bottom,0px))}
  .toast{bottom:calc(1rem + env(safe-area-inset-bottom,0px));font-size:.8rem}
  body.request-picking .toast{bottom:calc(5.5rem + env(safe-area-inset-bottom,0px))}
  body.request-picking main{padding-bottom:calc(7.25rem + env(safe-area-inset-bottom,0px))}
  .request-dock{padding:.55rem .65rem calc(.55rem + env(safe-area-inset-bottom,0px))}
  .request-dock .commit-bar{gap:.4rem}
  .request-dock .commit-meta{flex:1 1 100%; min-width:0}
  .request-dock .btn{flex:1 1 auto; min-width:0; text-align:center; padding:.5rem .65rem; font-size:.82rem}
  .request-dock .btn-primary{flex:1 1 100%; min-width:0}
  .empty{padding:1.5rem .75rem}
  .bill-steps{padding-left:1rem}
  .sticker-preview{width:min(100%,10rem);height:auto}
}
.success-card{text-align:center;padding:1.25rem 1rem}
.success-card .ok-mark{width:3rem;height:3rem;border-radius:50%;background:#dcfce7;color:var(--ok);display:inline-flex;align-items:center;justify-content:center;font-size:1.6rem;font-weight:700;margin-bottom:.65rem}
.success-card h2{margin:.15rem 0 .35rem;font-size:1.15rem}
.seg{display:flex;gap:.35rem;flex-wrap:wrap}
.seg button{border:1px solid var(--line);background:#fff;border-radius:999px;padding:.4rem .75rem;font:inherit;cursor:pointer}
.seg button.on{background:var(--acc);color:#fff;border-color:var(--acc);font-weight:600}
.sticker-preview-wrap{display:flex;justify-content:center;padding:.75rem;background:#f8fafc;border:1px dashed var(--line);border-radius:12px;margin:.65rem 0}
.sticker-preview{width:5cm;height:3.5cm;object-fit:contain;background:#fff;border:1px solid #d1d5db;box-shadow:var(--shadow);image-rendering:pixelated}
.sticker-line{display:flex;align-items:center;gap:.55rem;padding:.45rem 0;border-bottom:1px solid var(--line)}
.sticker-line:last-child{border-bottom:0}
.sticker-line .grow{flex:1;min-width:0}
.qty-step{display:inline-flex;align-items:center;gap:.2rem}
.qty-step button{width:1.85rem;height:1.85rem;border:1px solid var(--line);background:#fff;border-radius:8px;font:inherit;cursor:pointer;padding:0}
.qty-step .qty-input{width:3.6rem;text-align:center}
.evidence-row{display:flex;flex-wrap:wrap;gap:.45rem;margin:.55rem 0}
.evidence-thumb{padding:0;border:1px solid var(--line);border-radius:10px;background:#fff;line-height:0;cursor:zoom-in}
.evidence-thumb img{width:72px;height:72px;object-fit:cover;border-radius:9px;display:block}
.evidence-thumb-wrap{position:relative;display:inline-block}
.evidence-remove{position:absolute;top:-6px;right:-6px;z-index:2;width:24px;height:24px;border:0;border-radius:999px;background:#b91c1c;color:#fff;font-weight:700;line-height:1;cursor:pointer;box-shadow:0 1px 3px rgba(0,0,0,.25)}
.evidence-edit{margin-top:.35rem}
.prep-photo-input{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}
.prod-thumb-btn{padding:0;border:0;background:transparent;border-radius:10px;flex:none;cursor:zoom-in;line-height:0;vertical-align:middle}
.prod-thumb{width:56px;height:56px;object-fit:cover;border-radius:10px;background:#e2e8f0;display:block}
.prod-thumb--empty{display:inline-block;width:56px;height:56px;border-radius:10px;background:linear-gradient(135deg,#e2e8f0,#f1f5f9);border:1px dashed #cbd5e1;flex:none;vertical-align:middle}
.prod-with-thumb{display:inline-flex;align-items:center;gap:.55rem;max-width:100%}
.prod-with-thumb > span{min-width:0}
.item-card-head .prod-with-thumb,.item-card-head .prod-thumb-btn,.item-card-head .prod-thumb--empty{align-self:flex-start}
#printSheet .prod-thumb{width:1.6cm;height:1.6cm}
#evidenceView{position:fixed;inset:0;z-index:80;background:rgba(15,23,42,.78);display:flex;align-items:center;justify-content:center;padding:48px 16px 16px}
#evidenceView[hidden]{display:none}
#evidenceView img{max-width:min(960px,100%);max-height:calc(100vh - 88px);object-fit:contain;border-radius:12px;background:#fff}
#evidenceClose{position:absolute;top:12px;right:12px;min-height:40px;border:0;border-radius:10px;background:#fff;font-weight:700;padding:8px 14px}
</style>
</head>
<body>
<div id="busy">กำลังดำเนินการ…</div>
<div id="toast" class="toast"></div>
<div id="modalBackdrop" class="modal-backdrop"><div class="modal" id="modalBox"></div></div>
<div id="confirmBackdrop" class="modal-backdrop" style="z-index:65"><div class="modal" id="confirmBox" style="max-width:420px"></div></div>
<div id="printSheet" aria-hidden="true"></div>
<div id="evidenceView" hidden>
  <button type="button" id="evidenceClose">ปิด</button>
  <img id="evidenceImg" alt="รูปสินค้าที่จัด">
</div>
<header class="hdr">
  <div class="hdr-top">
    <button id="btnBack" class="back-btn" style="display:none">← กลับ</button>
    <div class="hdr-main">
      <h1 id="hdrTitle">โอนสินค้า · __SITE_LABEL__</h1>
      <div class="sub" id="hdrSub">__USER__</div>
    </div>
    <span class="site-badge" title="ไซต์ที่เปิดอยู่ตอนนี้"><span class="code">__SITE__</span></span>
  </div>
  <nav class="top-nav" id="topNav" aria-label="เมนูโอนสินค้า">
    <button type="button" class="top-nav-btn" data-nav="request">ขอสินค้า</button>
    <button type="button" class="top-nav-btn" data-nav="receive">รับสินค้า<span class="nav-count" data-count="receive" hidden></span></button>
    <button type="button" class="top-nav-btn" data-nav="prepare">จัดส่งสินค้า<span class="nav-count" data-count="prepare" hidden></span></button>
    <button type="button" class="top-nav-btn" data-nav="status">ติดตามสถานะ</button>
  </nav>
</header>
<main><div id="content" class="empty">กำลังโหลด…</div></main>
<script>
const SITE = "__SITE__";
const OTHER = "__OTHER__";
const SITE_LABEL = "__SITE_LABEL__";
const OTHER_LABEL = "__OTHER_LABEL__";
const BRANCH_LABEL = {HQ:"HQ",SYP:"SYP"};
const SHIP_BILL = "ใบจัดสินค้า";
const RECV_BILL = "ใบรับสินค้า";
const SHIP_WRITE = __SHIP_WRITE__ === "true";
const RECV_WRITE = __RECV_WRITE__ === "true";
const USER = __USER_JSON__;
const STICKER_DEFAULT_MODEL = __STICKER_MODEL_JSON__;
const STICKER_DEFAULT_HOST = __STICKER_HOST_JSON__;
const STICKER_PRINTERS = [
  {id:"te310", label:"TSC TE310 · 300 dpi · 2 คอลัมน์"},
  {id:"ttp244pro", label:"TSC 244 Pro · 203 dpi · 2 คอลัมน์"},
];

let view = "home";
let requestStep = 2;
let orderDirection = SITE === "SYP" ? "to_syp" : "to_hq";
let statusFilter = "active";
let statusSearch = "";
/** Cached list for status view — avoids refetch while typing in search. */
let statusItemsCache = null;
let statusItemsScope = null;
let statusSearchTimer = null;
let editingDraftId = null;
let receiveStep = 1;
let receiveShipment = null;
let prepareStep = 1;
let prepareRequest = null;
let suggestItems = [];
let suggestFilter = "";
let suggestTab = "iclow";
let suggestInsightLoaded = false;
let suggestInsightLoading = false;
let suggestInsightError = "";
let suggestHintsLoaded = false;
/** Local picks on suggest list: bcode → {checked, unit, qty} — survives soft re-renders. */
let suggestPick = {};
let receiveFilter = "";
/** After a successful receive / history reprint: {bill, shortId, lines:[{bcode,descr,qty,selected}]} */
let receivePrintJob = null;
let stickerReturnView = "home";
let toastTimer = null;

const VIEWS = {
  home: {title: "โอนสินค้า · " + SITE_LABEL, sub: USER},
  request: {title: "ขอสินค้าจาก " + OTHER_LABEL, sub: OTHER_LABEL + " → " + SITE_LABEL},
  prepare: {title: "จัดส่งสินค้า", sub: "รายการที่รอจัดออกจาก " + SITE_LABEL},
  receive: {title: "รับสินค้า", sub: "รายการที่รอรับเข้า " + SITE_LABEL},
  status: {title: "ติดตามสถานะ", sub: "คำขอโอนทั้งหมด"},
};

function $(id){return document.getElementById(id)}
function fmtQty(n){
  const x = Number(n);
  if(n === null || n === undefined || n === "" || Number.isNaN(x)) return "—";
  if(Math.abs(x - Math.round(x)) < 1e-9) return String(Math.round(x));
  return x.toLocaleString("th-TH",{maximumFractionDigits:2});
}
function escText(s){
  return String(s==null?"":s)
    .replace(/&/g,"&amp;")
    .replace(/</g,"&lt;")
    .replace(/>/g,"&gt;")
    .replace(/"/g,"&quot;");
}
function fmtQtyUi(qty, ui){
  const q = fmtQty(qty);
  const u = (ui || "").trim();
  if(q === "—") return q;
  return u ? (q + " " + escText(u)) : q;
}
function unitChoices(row){
  const mtp2 = Number(row.mtp2) || 1;
  const ui1 = (row.ui1 || "ชิ้น").trim() || "ชิ้น";
  const ui2 = (row.ui2 || "").trim();
  const out = [{id:"small", label:ui1, factor:1}];
  if(mtp2 > 1 && ui2) out.push({id:"large", label:ui2, factor:mtp2});
  return out;
}
function fmtStockDual(smallQty, row){
  const mtp2 = Number(row.mtp2) || 1;
  const ui1 = (row.ui1 || "").trim();
  const ui2 = (row.ui2 || "").trim();
  const main = fmtQtyUi(smallQty, ui1);
  if(mtp2 > 1 && ui2) return main + `<div class="meta">${fmtQty(smallQty / mtp2)} ${ui2}</div>`;
  return main;
}
/** HQ QTYMIN < 0 (L-1) = HQ ไม่เก็บสต็อก */
function isHqNoStock(row){
  if(!row) return false;
  if(row.hq_no_stock === true || row.hq_no_stock === 1 || row.hq_no_stock === "1") return true;
  const q = Number(row.hq_qtymin);
  return !Number.isNaN(q) && q < 0;
}
function fmtHqStock(row){
  const qtyHtml = fmtStockDual(row && row.hq_qtyoh2, row || {});
  if(isHqNoStock(row)){
    return `<span class="no-stock" title="L-1 · HQ ไม่เก็บสต็อก">ไม่สต็อก</span><br>${qtyHtml}`;
  }
  return qtyHtml;
}
function fmtBranchStock(row, branch){
  const qtyHtml = fmtStockDual(branchQtyoh2(row, branch), row || {});
  if((branch||"").toUpperCase() === "HQ" && isHqNoStock(row)){
    return `<span class="no-stock" title="L-1 · HQ ไม่เก็บสต็อก">ไม่สต็อก</span><br>${qtyHtml}`;
  }
  return qtyHtml;
}
function hqNoStockNoteHtml(){
  return `<p class="stock-legend">ไม่สต็อก = L -1 (HQ ไม่เก็บสต็อก) — ยังแสดงยอดคงเหลือจริง</p>`;
}
function fmtHqStockPlain(row){
  const qty = fmtQty(row && row.hq_qtyoh2);
  if(isHqNoStock(row)) return "ไม่สต็อก · " + qty;
  return qty;
}
function fmtModel(row){
  const m = (row && row.model || "").trim();
  return m ? `<div class="model">รุ่น ${escText(m)}</div>` : "";
}
function fmtBrand(row){
  const b = (row && row.brand || "").trim();
  return b ? `<div class="meta">ยี่ห้อ ${escText(b)}</div>` : "";
}
function fmtOemCodes(row){
  const p = (row && row.pcode || "").trim();
  const m = (row && row.mcode || "").trim();
  if(!p && !m) return "";
  const bits = [];
  if(p) bits.push("เบอร์แท้ "+escText(p));
  if(m) bits.push("เบอร์โรงงาน "+escText(m));
  return `<div class="meta">${bits.join(" · ")}</div>`;
}
function fmtLocation(row){
  const hq = (row && row.location_hq || "").trim();
  const syp = (row && row.location_syp || "").trim();
  if(hq || syp){
    const bits = [];
    if(hq) bits.push("HQ "+escText(hq));
    if(syp) bits.push("SYP "+escText(syp));
    return `<div class="meta">ที่เก็บ ${bits.join(" · ")}</div>`;
  }
  const cur = (row && row.location || "").trim();
  return cur ? `<div class="meta">ที่เก็บ ${escText(cur)}</div>` : "";
}
function fmtSuggestEvidence(p){
  const raw = (p && p.evidence || "").trim();
  if(!raw) return "";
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
function fmtSubsHint(row){
  const peers = row && (Array.isArray(row.suggestions) ? row.suggestions
    : (Array.isArray(row.substitutes) ? row.substitutes : []));
  if(!peers.length) return "";
  const bits = peers.slice(0, 6).map(p=>{
    const src = (p.source_label || p.source || "").trim();
    const badge = src ? `<span class="badge">${escText(src)}</span> ` : "";
    const evid = fmtSuggestEvidence(p);
    const evidBit = evid ? ` · ${escText(evid)}` : "";
    const hq = p.hq_qtyoh2 != null ? p.hq_qtyoh2 : "—";
    const syp = p.syp_qtyoh2 != null ? p.syp_qtyoh2 : "—";
    const l1 = p.hq_l1 ? " L-1" : "";
    return `${badge}${escText(p.bcode)} ${escText(String(p.descr||"").slice(0,28))}${evidBit} (HQ ${escText(hq)} / SYP ${escText(syp)}${l1})`;
  });
  return `<div class="meta" style="color:var(--accent,#c9a227)">แนะนำทดแทน (ตรวจก่อนใช้): ${bits.join(" · ")}</div>`;
}
function fmtDescr(row){
  return `${escText((row && row.descr) || "")}${fmtBrand(row)}${fmtOemCodes(row)}${fmtModel(row)}${fmtLocation(row)}${fmtSubsHint(row)}`;
}
function thumbHtml(row){
  if(!row || !row.photo) return `<span class="prod-thumb--empty" aria-hidden="true"></span>`;
  const label = String(row.bcode||"").trim();
  return `<button type="button" class="prod-thumb-btn" data-product-photo="${escText(row.photo)}" aria-label="ดูรูปสินค้า${label ? " "+escText(label) : ""}"><img class="prod-thumb" alt="" loading="lazy" src="${escText(row.photo)}" onerror="(function(img){var e=document.createElement('span');e.className='prod-thumb--empty';e.setAttribute('aria-hidden','true');var b=img.closest('button');if(b)b.replaceWith(e);})(this)"/></button>`;
}
function bcodeWithThumb(row, extra=""){
  const code = escText((row && row.bcode) || "");
  return `<span class="prod-with-thumb">${thumbHtml(row)}<span><code>${code}</code>${extra||""}</span></span>`;
}
function proposeMeta(row){
  const m = row && row.propose_meta;
  if(!m || typeof m !== "object") return null;
  const qty = Number(m.ai_qty);
  if(!(qty > 0)) return null;
  const source = String(m.source || "").toLowerCase();
  if(source !== "insight" && source !== "both") return null;
  return m;
}
function fmtAnalyzed(value){
  const text = String(value || "").trim();
  if(!text) return "";
  const d = new Date(text);
  if(Number.isNaN(d.getTime())) return "";
  const months = ["ม.ค.","ก.พ.","มี.ค.","เม.ย.","พ.ค.","มิ.ย.","ก.ค.","ส.ค.","ก.ย.","ต.ค.","พ.ย.","ธ.ค."];
  const parts = new Intl.DateTimeFormat("en-GB",{timeZone:"Asia/Bangkok",day:"numeric",month:"numeric",year:"numeric"}).formatToParts(d);
  const day = Number((parts.find(p=>p.type==="day")||{}).value);
  const month = Number((parts.find(p=>p.type==="month")||{}).value);
  const year = (parts.find(p=>p.type==="year")||{}).value;
  if(!day || !month || !year) return "";
  return `${day} ${months[month-1]} ${year}`;
}
function aiBadgeHtml(row){
  return proposeMeta(row) ? `<span class="badge badge-ai">AI</span>` : "";
}
function aiMetaHtml(row){
  const m = proposeMeta(row);
  if(!m) return "";
  const date = fmtAnalyzed(m.generated_at);
  let html = "";
  if(date) html += `<span class="ai-date">วิเคราะห์ ${escText(date)}</span>`;
  if(m.reason) html += `<span class="ai-date">${escText(m.reason)}</span>`;
  if(m.source === "insight") html += `<span class="ai-note">ไม่แตะ ICLOW</span>`;
  return html;
}
function aiQtyCell(row){
  const m = proposeMeta(row);
  if(!m) return "—";
  return `${fmtStockDual(m.ai_qty, row)}${aiMetaHtml(row)}`;
}
function requestLinePayload(l){
  const row = {bcode:l.bcode, qty:l.qty, descr:l.descr||""};
  const m = proposeMeta(l);
  if(m) row.propose_meta = {source:m.source, reason:m.reason||"", ai_qty:Number(m.ai_qty), generated_at:m.generated_at||""};
  return row;
}
function suggestSourceLabel(r){
  const src = r.source || "iclow";
  if(src === "insight") return "AI";
  if(src === "icmas") return "สต๊อกต่ำ";
  return "รอสั่ง";
}
function qtyToSmall(qty, unitId, row){
  const choices = unitChoices(row);
  const picked = choices.find(c=>c.id===unitId) || choices[0];
  return Number(qty||0) * picked.factor;
}
function defaultEntryQty(row){
  const choices = unitChoices(row);
  const small = Number(row.suggest_qty||0);
  if(choices.length > 1 && small >= (Number(row.mtp2)||1)) return {unit:"large", qty: small / (Number(row.mtp2)||1)};
  return {unit:"small", qty: small || 1};
}
function showToast(msg){
  const el = $("toast");
  el.textContent = msg;
  el.classList.add("on");
  if(toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(()=>el.classList.remove("on"), 2600);
}
function uuid(){return crypto.randomUUID ? crypto.randomUUID() : String(Date.now())+"-"+Math.random().toString(16).slice(2)}
function branchLabel(b){
  const u = (b||"").toUpperCase();
  return BRANCH_LABEL[u] || b || "?";
}
function dirLabel(fromB, toB){return branchLabel(fromB)+" → "+branchLabel(toB);}
function shipBillPrefix(fromBranch){
  return (fromBranch||"").toUpperCase()==="SYP" ? "3TF" : "TF";
}
function branchQtyoh2(row, branch){
  const b = (branch||"").toUpperCase();
  if(b === "HQ") return row.hq_qtyoh2;
  if(b === "SYP") return row.syp_qtyoh2;
  return row.from_qtyoh2 ?? row.to_qtyoh2;
}
function receiveBillPrefix(fromBranch, toBranch){
  if((fromBranch||"").toUpperCase()==="SYP" && (toBranch||"").toUpperCase()==="HQ") return "3TF";
  return "TF";
}
function parts9Host(branch){
  const u = (branch||"").toUpperCase();
  return u === "SYP" ? "kss-pc (SYP)" : "KSS (HQ)";
}
function iclowStampApplies(fromB, toB){
  const fb = (fromB||"").toUpperCase();
  const tb = (toB||"").toUpperCase();
  return fb === "HQ" && tb === "SYP";
}
function infoToggleHtml(title, bodyHtml){
  return `<details class="info-toggle"><summary>${title}</summary><div class="info-body">${bodyHtml}</div></details>`;
}
function billTimelineHtml(fromB, toB){
  const fb = (fromB||"HQ").toUpperCase();
  const tb = (toB||"SYP").toUpperCase();
  const shipP = shipBillPrefix(fb);
  const recvP = receiveBillPrefix(fb, tb);
  const submitStep = iclowStampApplies(fb, tb)
    ? `<li><span class="bill-when">ส่งคำขอ</span> — บันทึกคำขอ <code>TRF-…</code> + แสตมป์ ICLOW รอสั่งที่ SYP (<strong>ยังไม่ออกใบ TF</strong> ใน PARTS9)</li>`
    : `<li><span class="bill-when">ส่งคำขอ</span> — บันทึกคำขอ <code>TRF-…</code> เท่านั้น (<strong>ไม่แตะ ICLOW</strong> รอสั่ง — เก็บไว้สั่งซื้อจากเจ้าหนี้)</li>`;
  return infoToggleHtml("ใบ TF ถูกสร้างเมื่อไหร่?", `<ol class="bill-steps">
      ${submitStep}
      <li><span class="bill-when">${branchLabel(fb)} จัดส่ง</span> — สร้าง<strong>${shipP} ${SHIP_BILL}</strong> บน ${parts9Host(fb)} (ตัดสต๊อกออก)</li>
      <li><span class="bill-when">${branchLabel(tb)} รับเข้า</span> — สร้าง<strong>${recvP} ${RECV_BILL}</strong> บน ${parts9Host(tb)} (เพิ่มสต๊อกเข้า)</li>
    </ol>`);
}
function submitBillNoteHtml(fromB, toB){
  const fb = (fromB||OTHER).toUpperCase();
  const tb = (toB||SITE).toUpperCase();
  const shipP = shipBillPrefix(fb);
  const recvP = receiveBillPrefix(fb, tb);
  const iclowLi = iclowStampApplies(fb, tb)
    ? `<li>แสตมป์ ICLOW รอสั่งที่ SYP ว่าสั่งแล้ว (กันสั่งซ้ำในรายการรอสั่ง)</li>`
    : `<li><strong>ไม่แตะ ICLOW</strong> รอสั่ง — เก็บรายการไว้สำหรับสั่งซื้อจากเจ้าหนี้</li>`;
  return infoToggleHtml("ตอนกดยืนยันส่งคำขอ จะเกิดอะไรขึ้น?", `<ul class="bill-steps">
      <li>สร้างคำขอโอน <code>TRF-…</code> (อ้างอิงในระบบ — <strong>ไม่ใช่เลขบิล PARTS9</strong>)</li>
      ${iclowLi}
      <li class="bill-none">ยังไม่ออกใบ TF — ${SHIP_BILL} ${shipP} สร้างตอน ${branchLabel(fb)} จัดส่ง · ${RECV_BILL} ${recvP} สร้างตอน ${branchLabel(tb)} รับเข้า</li>
    </ul>`);
}
function prepareBillNoteHtml(fromB, toB){
  const fb = (fromB||SITE).toUpperCase();
  const tb = (toB||OTHER).toUpperCase();
  const shipP = shipBillPrefix(fb);
  const recvP = receiveBillPrefix(fb, tb);
  return infoToggleHtml("เมื่อยืนยันจัดส่ง ระบบจะ:", `<ul class="bill-steps">
      <li>สร้าง<strong>${shipP} ${SHIP_BILL}</strong> บน ${parts9Host(fb)} ทันที (ตัดสต๊อก ${branchLabel(fb)})</li>
      <li>ยังไม่มีใบรับ — ${branchLabel(tb)} จะออก<strong>${recvP} ${RECV_BILL}</strong> ตอนกดรับเข้า</li>
    </ul>`);
}
function receiveBillNoteHtml(fromB, toB, shipBillno){
  const fb = (fromB||OTHER).toUpperCase();
  const tb = (toB||SITE).toUpperCase();
  const recvP = receiveBillPrefix(fb, tb);
  const shipP = shipBillPrefix(fb);
  const shipRef = shipBillno ? `<code>${shipBillno}</code>` : `${SHIP_BILL} ${shipP} ที่ ${branchLabel(fb)} จัดไป`;
  const iclowLi = iclowStampApplies(fb, tb)
    ? `<li>อัปเดต ICLOW รอสั่งที่ SYP ว่ารับแล้ว</li>`
    : "";
  return infoToggleHtml("เมื่อยืนยันรับเข้า ระบบจะ:", `<ul class="bill-steps">
      <li>สร้าง<strong>${recvP} ${RECV_BILL}</strong> บน ${parts9Host(tb)} (เพิ่มสต๊อก ${branchLabel(tb)})</li>
      <li>อ้างอิงใบจัด ${shipRef}</li>
      ${iclowLi}
    </ul>`);
}
function orderFlowText(){
  return OTHER_LABEL + " จัดส่ง → " + SITE_LABEL + " รับเข้า";
}
function badge(status, fromB){
  const m={draft:"b-requested",requested:"b-requested",prepared:"b-await",received:"b-done",complete:"b-done",cancelled:"b-requested"};
  const fb = branchLabel(fromB||"HQ");
  const t={draft:"ร่าง",requested:"รอ "+fb+" จัด",prepared:"จัดแล้ว",received:"รับแล้ว",complete:"รับแล้ว",cancelled:"ยกเลิก"};
  const cls = m[status]||"b-requested";
  const label = t[status]||status||"-";
  return `<span class="badge ${cls}">${label}</span>`;
}
function pipeline(status){
  const st = status==="complete" ? "received" : status;
  const idx = st==="received" ? 2 : st==="prepared" ? 1 : 0;
  const labels = ["ขอแล้ว","จัดแล้ว","รับแล้ว"];
  return `<div class="pipeline">${labels.map((l,i)=>`<span class="pipe-dot ${i<idx?"done":i===idx?"on":""}"></span><span>${l}</span>`).join("")}</div>`;
}
function lineStatusLabel(ln){
  const status = ln.line_status || ln.status || "";
  const t={open:"รอจัด",prepared:"จัดแล้ว",received:"รับแล้ว",cancelled:"ยกเลิก"};
  return t[status]||status||"-";
}
function fmtDateTime(iso){
  return iso ? String(iso).slice(0,16).replace("T"," ") : "—";
}
function dualView(tableHtml, cardsHtml){
  return `<div class="view-table">${tableHtml}</div><div class="view-cards">${cardsHtml}</div>`;
}
function itemCards(html){ return `<div class="item-cards">${html}</div>`; }
/** dualView keeps both panes in the DOM; only one is visible — read/sync that one. */
function visibleDualPane(root){
  const panes = [...root.querySelectorAll(".view-table, .view-cards")];
  const shown = panes.find(p => getComputedStyle(p).display !== "none");
  return shown || root;
}
function qtyKeyAttr(inp){
  return inp.dataset.shipmentLine || inp.dataset.line || "";
}
function bindSyncedQtyInputs(root, selector){
  root.querySelectorAll(selector).forEach(inp=>{
    inp.oninput = ()=>{
      const key = qtyKeyAttr(inp);
      if(!key) return;
      root.querySelectorAll(selector).forEach(other=>{
        if(other !== inp && qtyKeyAttr(other) === key) other.value = inp.value;
      });
    };
  });
}
/** Collect qty>0 from the visible dualView pane only (hidden twin inputs stay at defaults). */
function collectPositiveQtyMap(root, selector, dataProp){
  const qtyMap = {};
  let any = false;
  visibleDualPane(root).querySelectorAll(selector).forEach(inp=>{
    const key = inp.dataset[dataProp];
    if(!key) return;
    const q = Number(inp.value);
    if(!Number.isFinite(q) || q <= 0) return;
    qtyMap[key] = q;
    any = true;
  });
  return {qtyMap, any};
}
/** Optional ส่งแทน codes from visible pane; same-as-request BCODE is ignored. */
function collectShipAsMap(root, selector, dataProp, lines){
  const byLine = {};
  (lines||[]).forEach(ln=>{ byLine[ln.line_id] = String(ln.bcode||"").trim(); });
  const shipAsMap = {};
  visibleDualPane(root).querySelectorAll(selector).forEach(inp=>{
    const key = inp.dataset[dataProp];
    if(!key) return;
    const alt = String(inp.value||"").trim();
    if(!alt) return;
    if(alt === (byLine[key]||"")) return;
    shipAsMap[key] = alt;
  });
  return shipAsMap;
}
function fmtShipAsConfirm(lineId, shipAsMap){
  const alt = shipAsMap && shipAsMap[lineId];
  if(!alt) return "";
  return `<div class="meta" style="color:var(--accent,#c9a227)">ส่งแทน: <code>${escText(alt)}</code> · ตัดสต็อกรหัสนี้</div>`;
}
function bindDetailRows(container){
  container.querySelectorAll(".row-clickable[data-detail]").forEach(row=>{
    row.onclick = e=>{
      if(e.target.closest("button")) return;
      openRequestDetail(row.dataset.detail);
    };
  });
}
let busyDepth = 0;
function setBusy(on){
  if(on){
    busyDepth++;
    document.body.classList.add("busy");
  }else{
    busyDepth = Math.max(0, busyDepth-1);
    if(!busyDepth) document.body.classList.remove("busy");
  }
}
function showModal(html){
  const box = $("modalBox");
  box.innerHTML = html;
  $("modalBackdrop").classList.add("on");
  const close = ()=>{$("modalBackdrop").classList.remove("on"); box.innerHTML="";};
  $("modalBackdrop").onclick = e=>{if(e.target===$("modalBackdrop")) close();};
  box.querySelectorAll("[data-close]").forEach(b=>b.onclick=close);
  return {close, box};
}
/** In-app confirm — window.confirm is unreliable in LINE WebView. */
function uiConfirm(message){
  return new Promise(resolve=>{
    const layer = $("confirmBackdrop");
    const box = $("confirmBox");
    if(!layer || !box){
      resolve(window.confirm(String(message||"")));
      return;
    }
    box.innerHTML = `<p style="white-space:pre-line;margin:0 0 1rem;line-height:1.5">${escText(message)}</p>
      <div class="row-actions" style="margin:0">
        <button type="button" class="btn btn-ghost" data-no>ยกเลิก</button>
        <button type="button" class="btn btn-primary" data-yes>ยืนยัน</button>
      </div>`;
    layer.classList.add("on");
    const done = (ok)=>{
      layer.classList.remove("on");
      box.innerHTML = "";
      layer.onclick = null;
      resolve(!!ok);
    };
    box.querySelector("[data-no]").onclick = ()=>done(false);
    box.querySelector("[data-yes]").onclick = ()=>done(true);
    layer.onclick = e=>{ if(e.target===layer) done(false); };
  });
}
function clearStatusSearchTimer(){
  if(statusSearchTimer){ clearTimeout(statusSearchTimer); statusSearchTimer = null; }
}
async function api(path, opts){
  const o = Object.assign({}, opts||{});
  const quiet = !!o.quiet;
  delete o.quiet;
  if(!quiet) setBusy(true);
  try{
    const headers = Object.assign({"Content-Type":"application/json"}, o.headers||{});
    const r = await fetch(path, Object.assign({credentials:"same-origin"}, o, {headers}));
    const j = await r.json().catch(()=>({}));
    if(!r.ok){
      const err = new Error(j.error||j.detail||("HTTP "+r.status));
      err.payload = j;
      err.status = r.status;
      throw err;
    }
    return j;
  } finally { if(!quiet) setBusy(false); }
}
async function submitTransferLines(lines, direction){
  let transferId = editingDraftId;
  if(!transferId){
    const d = await api("/transfer/api/requests/draft",{method:"POST",body:JSON.stringify({direction})});
    transferId = d.transfer_id;
  }
  await api("/transfer/api/requests/"+transferId+"/lines",{
    method:"PUT",
    body:JSON.stringify({lines:lines.map(requestLinePayload)}),
  });
  const submitted = await api("/transfer/api/requests/"+transferId+"/submit",{method:"POST",body:"{}"});
  editingDraftId = null;
  return submitted;
}
async function saveDraftLines(lines){
  let transferId = editingDraftId;
  if(!transferId){
    const d = await api("/transfer/api/requests/draft",{method:"POST",body:JSON.stringify({direction:orderDirection})});
    transferId = d.transfer_id;
    editingDraftId = transferId;
  }
  await api("/transfer/api/requests/"+transferId+"/lines",{
    method:"PUT",
    body:JSON.stringify({lines:lines.map(requestLinePayload)}),
  });
  return transferId;
}
async function deleteDraft(transferId){
  if(!(await uiConfirm("ลบร่างนี้?"))) return;
  await api("/transfer/api/requests/"+transferId,{method:"DELETE"});
  if(editingDraftId === transferId) editingDraftId = null;
  showToast("ลบร่างแล้ว");
  render();
}
async function cancelRequest(transferId){
  if(!(await uiConfirm("ยกเลิกคำขอนี้? รายการจะกลับมาขอใหม่ได้ และจะคืนสถานะ ICLOW (ถ้ามี)"))) return;
  try{
    await api("/transfer/api/requests/"+transferId+"/cancel",{method:"POST",body:"{}"});
    showToast("ยกเลิกคำขอแล้ว");
    render();
  }catch(e){
    alert(e.message || "ยกเลิกไม่สำเร็จ");
  }
}
function canCancelRequest(status, toBranch, hasShipments){
  // Requester only; match API — allowed until any ship bill exists.
  if((toBranch||"").toUpperCase() !== SITE) return false;
  if(hasShipments) return false;
  const st = status || "";
  if(["draft","received","complete","cancelled"].includes(st)) return false;
  return true;
}
function apCounterpartyLabel(writingBranch, counterpartyBranch){
  const w = (writingBranch||"").toUpperCase();
  const c = (counterpartyBranch||"").toUpperCase();
  if(w === "HQ" && c === "SYP") return "ACCTNO KCW1 · SYP (AP)";
  if(w === "SYP" && c === "HQ") return "ACCTNO KCW · HQ (AP)";
  return "";
}
function stickerPrinterModel(){
  try{ return localStorage.getItem("kcw_sticker_model") || STICKER_DEFAULT_MODEL || "te310"; }
  catch(_e){ return STICKER_DEFAULT_MODEL || "te310"; }
}
function stickerPrinterHost(){
  try{ return localStorage.getItem("kcw_sticker_host") || STICKER_DEFAULT_HOST || ""; }
  catch(_e){ return STICKER_DEFAULT_HOST || ""; }
}
function setStickerPrinterModel(id){
  try{ localStorage.setItem("kcw_sticker_model", id); }catch(_e){}
}
function setStickerPrinterHost(host){
  try{ localStorage.setItem("kcw_sticker_host", host || ""); }catch(_e){}
}
function stickerLinesFromDetail(detail, {selected}={}){
  const lines = detail.items || detail.lines || [];
  const recvBill = (detail.shipments||[]).map(s=>s.receive_billno).filter(Boolean)[0] || "";
  return {
    bill: recvBill,
    shortId: detail.short_id || detail.transfer_id || "",
    lines: lines.filter(ln=>Number(ln.qty_received||0)>0).map(ln=>({
      bcode: ln.bcode,
      descr: ln.descr || "",
      photo: ln.photo || "",
      qty: Number(ln.qty_received||0),
      selected: selected === true ? true : selected === false ? false : !!ln.selected,
    })),
  };
}
function openStickerPrint(job){
  stickerReturnView = job.returnView || view || "home";
  const pick = job.selectAll === false;
  receivePrintJob = {
    bill: job.bill || "",
    shortId: job.shortId || "",
    lines: (job.lines || []).map(ln=>({
      bcode: ln.bcode,
      descr: ln.descr || "",
      qty: Math.max(1, Math.round(Number(ln.qty || ln.qty_receive || ln.qty_received || 0))),
      selected: pick ? ln.selected === true : ln.selected !== false,
    })).filter(ln=>ln.bcode && ln.qty>0),
  };
  view = "stickers";
  render();
}
function leaveStickerPrint(){
  receivePrintJob = null;
  const back = stickerReturnView || "home";
  stickerReturnView = "home";
  if(back === "receive"){
    view = "receive";
    receiveStep = 1;
    receiveShipment = null;
  }else{
    view = back;
  }
  render();
}
async function openStickerPrintFromTransfer(transferId, {selectAll}={}){
  const detail = await api("/transfer/api/requests/"+transferId+"/lines?enrich=stock");
  const job = stickerLinesFromDetail(detail, {selected: selectAll === true});
  if(!job.lines.length) throw new Error("ยังไม่มีสินค้าที่รับเข้าสำหรับพิมพ์บาร์โค้ด");
  openStickerPrint({...job, selectAll: selectAll === true, returnView: "status"});
}
function stickerCopies(job){
  return (job.lines||[]).filter(l=>l.selected).reduce((n,l)=>n+Number(l.qty||0),0);
}
async function fetchStickerPreview(job, model){
  const lines = (job.lines||[]).filter(l=>l.selected && Number(l.qty)>0).map(l=>({bcode:l.bcode, qty:Number(l.qty), descr:l.descr||""}));
  if(!lines.length) return null;
  return api("/transfer/api/stickers/preview",{
    method:"POST",
    quiet:true,
    body:JSON.stringify({lines, printer_model:model}),
  });
}
async function downloadStickerPrn(job, model){
  const lines = (job.lines||[]).filter(l=>l.selected && Number(l.qty)>0).map(l=>({bcode:l.bcode, qty:Number(l.qty), descr:l.descr||""}));
  if(!lines.length) throw new Error("เลือกอย่างน้อย 1 รายการ");
  setBusy(true);
  try{
    const r = await fetch("/transfer/api/stickers/print",{
      method:"POST",
      credentials:"same-origin",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({lines, printer_model:model, action:"download"}),
    });
    if(!r.ok){
      const j = await r.json().catch(()=>({}));
      throw new Error(j.error||("HTTP "+r.status));
    }
    const blob = await r.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "kcw-stickers-"+(job.bill||job.shortId||"batch")+".prn";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  } finally { setBusy(false); }
}
async function sendStickerPrint(job, model, host){
  const lines = (job.lines||[]).filter(l=>l.selected && Number(l.qty)>0).map(l=>({bcode:l.bcode, qty:Number(l.qty), descr:l.descr||""}));
  if(!lines.length) throw new Error("เลือกอย่างน้อย 1 รายการ");
  return api("/transfer/api/stickers/print",{
    method:"POST",
    body:JSON.stringify({lines, printer_model:model, printer_host:host, action:"print"}),
  });
}
function renderStickerComposer(el, job){
  const model = stickerPrinterModel();
  const host = stickerPrinterHost();
  const copies = stickerCopies(job);
  const rows = (job.lines||[]).map((ln,i)=>`
    <tr class="sticker-row">
      <td><input type="checkbox" class="pick-check stk-sel" data-i="${i}" ${ln.selected?"checked":""}/></td>
      <td>${bcodeWithThumb(ln)}</td>
      <td>${(ln.descr||"").replace(/</g,"&lt;")}</td>
      <td class="num"><span class="qty-step">
        <button type="button" data-stk-delta="${i}" data-d="-1">−</button>
        <input class="qty-input stk-qty" type="number" min="1" max="200" step="1" value="${ln.qty}" data-i="${i}"/>
        <button type="button" data-stk-delta="${i}" data-d="1">+</button>
      </span></td>
    </tr>`).join("");
  const cards = (job.lines||[]).map((ln,i)=>`<div class="item-card">
    <div class="item-card-head">
      <label style="display:flex;align-items:center;gap:.4rem"><input type="checkbox" class="pick-check stk-sel" data-i="${i}" ${ln.selected?"checked":""}/>${bcodeWithThumb(ln)}</label>
    </div>
    <div class="item-card-desc">${(ln.descr||"").replace(/</g,"&lt;")}</div>
    <div class="item-card-actions">
      <span class="meta" style="margin-right:auto">จำนวนดวง</span>
      <span class="qty-step">
        <button type="button" data-stk-delta="${i}" data-d="-1">−</button>
        <input class="qty-input stk-qty" type="number" min="1" max="200" step="1" value="${ln.qty}" data-i="${i}"/>
        <button type="button" data-stk-delta="${i}" data-d="1">+</button>
      </span>
    </div>
  </div>`).join("");
  el.innerHTML = `<div class="card">
      <p><strong>พิมพ์สติ๊กเกอร์บาร์โค้ด</strong>${job.bill?` · ใบรับ <code>${job.bill}</code>`:""}${job.shortId?` · <code>${job.shortId}</code>`:""}</p>
      <p class="meta">ติ๊กสินค้า · 1 ชิ้น = 1 ดวง · 5×3.5 ซม. · ดาวน์โหลด .prn แล้วดับเบิลคลิกเพื่อพิมพ์</p>
      <div class="sticker-preview-wrap"><img id="stkPreview" class="sticker-preview" alt="ตัวอย่างสติ๊กเกอร์" hidden/>
        <p id="stkPreviewMeta" class="meta">กำลังโหลดตัวอย่าง…</p>
      </div>
      <div class="row-actions" style="margin:.35rem 0 .15rem">
        <button class="btn btn-ghost" id="btnStkAll" type="button">เลือกทั้งหมด</button>
        <button class="btn btn-ghost" id="btnStkNone" type="button">ล้าง</button>
      </div>
      ${dualView(
        `<div class="table-wrap table-wrap--tall"><table><thead><tr><th></th><th>รหัส</th><th>รายละเอียด</th><th class="num">ดวง</th></tr></thead><tbody>${rows}</tbody></table></div>`,
        itemCards(cards)
      )}
      <div class="field" style="margin:.75rem 0 .35rem">
        <label>รุ่นเครื่องพิมพ์ (ความละเอียดไฟล์ .prn)</label>
        <div class="seg" id="stkModelSeg">
          ${STICKER_PRINTERS.map(p=>`<button type="button" data-model="${p.id}" class="${p.id===model?"on":""}">${p.label}</button>`).join("")}
        </div>
      </div>
      <details class="info-toggle" id="stkAdvanced">
        <summary>พิมพ์ผ่าน LAN (ทางเลือก)</summary>
        <div class="info-body">
          <p class="meta" style="margin:0 0 .5rem">ส่ง TSPL ตรงเข้าเครื่องบนพอร์ต 9100 — ต้องอยู่ในวง LAN / Tailscale เดียวกับเซิร์ฟเวอร์</p>
          <div class="field" style="margin:.35rem 0">
            <label>IP เครื่องพิมพ์</label>
            <input id="stkHost" class="text-input" type="text" placeholder="เช่น 192.168.1.50" value="${escapeAttr(host)}"/>
          </div>
          <div class="row-actions" style="margin:.5rem 0 0">
            <button class="btn btn-ghost" id="btnStkLan" type="button" ${copies && host?"":"disabled"}>พิมพ์ผ่าน LAN</button>
          </div>
        </div>
      </details>
      <div class="stk-prn-helper" id="stkPrnHelper">
        <span class="stk-prn-helper-text">ครั้งแรกบนเครื่องนี้? ติดตั้งตัวช่วย แล้วดับเบิลคลิกไฟล์ .prn <span id="stkPrnHelperVer"></span></span>
        <a id="btnStkPrnHelperDownload" href="/tools/prn-printer/install.cmd">ดาวน์โหลดตัวติดตั้ง</a>
      </div>
      <div class="commit-bar">
        <div class="commit-meta">จะพิมพ์ <strong id="stkCopyCount">${copies}</strong> ดวง · เลือกแล้ว <strong id="stkSelectedCount">${(job.lines||[]).filter(l=>l.selected).length}</strong> รายการ</div>
        <button class="btn btn-ghost" id="btnStkSkip">ข้าม</button>
        <button class="btn btn-primary" id="btnStkDownload" type="button" ${copies?"":"disabled"}>ดาวน์โหลดไฟล์ .prn</button>
      </div>
    </div>`;
  const syncQty = ()=>{
    const pane = visibleDualPane(el);
    pane.querySelectorAll(".stk-qty").forEach(inp=>{
      const i = Number(inp.dataset.i);
      if(!Number.isFinite(i) || !job.lines[i]) return;
      const q = Math.max(1, Math.min(200, Math.round(Number(inp.value||1))));
      job.lines[i].qty = q;
      el.querySelectorAll(`.stk-qty[data-i="${i}"]`).forEach(other=>{ other.value = q; });
    });
    pane.querySelectorAll(".stk-sel").forEach(inp=>{
      const i = Number(inp.dataset.i);
      if(!Number.isFinite(i) || !job.lines[i]) return;
      job.lines[i].selected = !!inp.checked;
      el.querySelectorAll(`.stk-sel[data-i="${i}"]`).forEach(other=>{ other.checked = inp.checked; });
    });
    const n = stickerCopies(job);
    const selectedN = (job.lines||[]).filter(l=>l.selected).length;
    const meta = el.querySelector("#stkCopyCount");
    if(meta) meta.textContent = n;
    const selMeta = el.querySelector("#stkSelectedCount");
    if(selMeta) selMeta.textContent = selectedN;
    const hostVal = ((el.querySelector("#stkHost")||{}).value || stickerPrinterHost() || "").trim();
    const downloadBtn = el.querySelector("#btnStkDownload");
    if(downloadBtn) downloadBtn.disabled = n<=0;
    const lanBtn = el.querySelector("#btnStkLan");
    if(lanBtn) lanBtn.disabled = n<=0 || !hostVal;
  };
  let previewTimer = null;
  let lastPreviewKey = "";
  const refreshPreview = (force)=>{
    clearTimeout(previewTimer);
    previewTimer = setTimeout(async()=>{
      try{
        const selected = (job.lines||[]).filter(l=>l.selected && Number(l.qty)>0);
        const first = selected[0];
        const key = first ? (stickerPrinterModel()+"|"+first.bcode) : "";
        if(!force && key && key === lastPreviewKey){
          const note = el.querySelector("#stkPreviewMeta");
          if(note) note.hidden = true;
          return;
        }
        if(!key){
          lastPreviewKey = "";
          const img = el.querySelector("#stkPreview");
          const note = el.querySelector("#stkPreviewMeta");
          if(img){ img.hidden = true; img.removeAttribute("src"); }
          if(note){ note.textContent = "เลือกอย่างน้อย 1 รายการเพื่อดูตัวอย่าง"; note.hidden = false; }
          return;
        }
        const data = await fetchStickerPreview(job, stickerPrinterModel());
        lastPreviewKey = key;
        const img = el.querySelector("#stkPreview");
        const note = el.querySelector("#stkPreviewMeta");
        if(data && data.preview_png_b64 && img){
          img.src = "data:image/png;base64,"+data.preview_png_b64;
          img.hidden = false;
          if(note) note.hidden = true;
        }else if(note){
          note.textContent = "เลือกอย่างน้อย 1 รายการเพื่อดูตัวอย่าง";
          note.hidden = false;
        }
      }catch(e){
        const note = el.querySelector("#stkPreviewMeta");
        if(note){ note.textContent = e.message||"โหลดตัวอย่างไม่สำเร็จ"; note.hidden=false; }
      }
    }, 250);
  };
  el.querySelectorAll(".stk-qty, .stk-sel").forEach(inp=>inp.addEventListener("change", ()=>{ syncQty(); refreshPreview(); }));
  el.querySelectorAll("[data-stk-delta]").forEach(btn=>btn.onclick=()=>{
    const i = Number(btn.dataset.stkDelta);
    const d = Number(btn.dataset.d);
    job.lines[i].qty = Math.max(1, Math.min(200, Number(job.lines[i].qty||1)+d));
    el.querySelectorAll(`.stk-qty[data-i="${i}"]`).forEach(inp=>inp.value=job.lines[i].qty);
    syncQty();
    refreshPreview();
  });
  el.querySelector("#stkModelSeg").onclick = e=>{
    const b = e.target.closest("[data-model]");
    if(!b) return;
    setStickerPrinterModel(b.dataset.model);
    el.querySelectorAll("#stkModelSeg button").forEach(x=>x.classList.toggle("on", x===b));
    refreshPreview(true);
  };
  el.querySelector("#btnStkAll").onclick = ()=>{
    job.lines.forEach(l=>l.selected=true);
    el.querySelectorAll(".stk-sel").forEach(inp=>inp.checked=true);
    syncQty();
    refreshPreview();
  };
  el.querySelector("#btnStkNone").onclick = ()=>{
    job.lines.forEach(l=>l.selected=false);
    el.querySelectorAll(".stk-sel").forEach(inp=>inp.checked=false);
    syncQty();
    refreshPreview();
  };
  const hostInput = el.querySelector("#stkHost");
  if(hostInput) hostInput.oninput = hostInput.onchange = e=>{
    setStickerPrinterHost(e.target.value.trim());
    syncQty();
  };
  el.querySelector("#btnStkSkip").onclick = ()=> leaveStickerPrint();
  const downloadBtn = el.querySelector("#btnStkDownload");
  if(downloadBtn) downloadBtn.onclick = async()=>{
    syncQty();
    try{
      await downloadStickerPrn(job, stickerPrinterModel());
      showToast("ดาวน์โหลด .prn แล้ว — ดับเบิลคลิกเพื่อพิมพ์ (ถ้าติดตั้งตัวช่วยแล้ว)");
    }catch(e){ alert(e.message); }
  };
  // PRN helper: one-click download + double-click install
  (function setupPrnHelper(){
    const base = window.location.origin;
    const dl = el.querySelector("#btnStkPrnHelperDownload");
    if(dl) dl.href = base + "/tools/prn-printer/install.cmd";
    const verEl = el.querySelector("#stkPrnHelperVer");
    if(verEl){
      fetch(base + "/tools/prn-printer/version", {credentials:"same-origin"})
        .then(r=>r.ok?r.json():null)
        .then(v=>{
          if(!v || !v.version){ return; }
          verEl.textContent = "· v"+v.version;
        })
        .catch(()=>{});
    }
  })();
  const lanBtn = el.querySelector("#btnStkLan");
  if(lanBtn) lanBtn.onclick = async()=>{
    syncQty();
    const h = hostInput ? hostInput.value.trim() : stickerPrinterHost();
    setStickerPrinterHost(h);
    if(!h){ alert("ยังไม่ได้ตั้งค่าเครื่องบน LAN"); return; }
    try{
      const result = await sendStickerPrint(job, stickerPrinterModel(), h);
      showToast("พิมพ์แล้ว "+(result.copies||copies)+" ดวง");
      leaveStickerPrint();
    }catch(e){ alert(e.message); }
  };
  refreshPreview();
}
function printRequestBill(detail){
  const lines = detail.items || detail.lines || [];
  const fromB = detail.from_branch;
  const toB = detail.to_branch;
  const shortId = detail.short_id || detail.transfer_id || "";
  const shipAp = apCounterpartyLabel(fromB, toB);
  const recvAp = apCounterpartyLabel(toB, fromB);
  const shipBills = (detail.shipments || []).map(s => s.ship_billno || s.tf_billno || "").filter(b => b);
  const recvBills = (detail.shipments || []).map(s => s.receive_billno || "").filter(b => b);
  const rows = lines.map((ln,i)=>`<tr>
    <td class="num">${i+1}</td>
    <td>${bcodeWithThumb(ln)}</td>
    <td>${(ln.descr||"").replace(/</g,"&lt;")}${ln.brand?`<div class="meta">ยี่ห้อ ${String(ln.brand).replace(/</g,"&lt;")}</div>`:""}${(ln.pcode||ln.mcode)?`<div class="meta">${[ln.pcode?`เบอร์แท้ ${String(ln.pcode).replace(/</g,"&lt;")}`:"",ln.mcode?`เบอร์โรงงาน ${String(ln.mcode).replace(/</g,"&lt;")}`:""].filter(Boolean).join(" · ")}</div>`:""}${ln.model?`<div class="meta">รุ่น ${String(ln.model).replace(/</g,"&lt;")}</div>`:""}${ln.location?`<div class="meta">ที่เก็บ ${String(ln.location).replace(/</g,"&lt;")}</div>`:(ln.location_hq||ln.location_syp)?`<div class="meta">ที่เก็บ HQ ${String(ln.location_hq||"—").replace(/</g,"&lt;")} · SYP ${String(ln.location_syp||"—").replace(/</g,"&lt;")}</div>`:""}</td>
    <td class="num">${fmtQty(ln.qty_requested)}</td>
    <td class="num">${fmtQty(ln.qty_prepared)}</td>
    <td class="num">${fmtQty(ln.qty_received)}</td>
  </tr>`).join("");
  $("printSheet").className = "";
  $("printSheet").innerHTML = `
    <h1 style="margin:0 0 .35rem;font-size:18pt">ใบคำขอโอนสินค้า</h1>
    <p style="margin:0 0 .75rem;font-size:12pt"><strong>TRF-${String(shortId).replace(/^TRF-/,"")}</strong>
      · ${dirLabel(fromB,toB)}
      · สถานะ ${badge(detail.status||"", fromB)}</p>
    <p class="meta" style="margin:0 0 .75rem">สร้าง ${fmtDateTime(detail.created_at)} · ส่งคำขอ ${fmtDateTime(detail.requested_at)} · พิมพ์โดย ${USER}</p>
    <p class="meta" style="margin:0 0 .75rem">AP จัดออก (${branchLabel(fromB)}): ${shipAp||"—"} · AP รับเข้า (${branchLabel(toB)}): ${recvAp||"—"}</p>
    ${shipBills.length ? `<p class="meta" style="margin:0 0 .5rem">ใบ TF จัดส่ง: ${shipBills.map(b=>{
      const href = `/parts9/?q=${encodeURIComponent(b)}`;
      return `<a href="${escapeAttr(href)}" target="_blank" rel="noopener"><code>${escText(b)}</code></a>`;
    }).join(", ")}</p>` : ""}
    ${recvBills.length ? `<p class="meta" style="margin:0 0 .75rem">บิลรับเข้า: ${recvBills.map(b=>{
      const href = `/parts9/?q=${encodeURIComponent(b)}`;
      return `<a href="${escapeAttr(href)}" target="_blank" rel="noopener"><code>${escText(b)}</code></a>`;
    }).join(", ")}</p>` : ""}
    <table><thead><tr><th class="num">#</th><th>รหัส</th><th>รายละเอียด</th><th class="num">ขอ</th><th class="num">จัด</th><th class="num">รับ</th></tr></thead>
      <tbody>${rows || '<tr><td colspan="6">ไม่มีรายการ</td></tr>'}</tbody></table>
    ${(()=>{ const shots=(detail.shipments||[]).flatMap(s=>s.photos||[]).filter(p=>p&&p.url); return shots.length?`<p style="margin:1rem 0 .35rem;font-size:12pt"><strong>หลักฐานการจัด</strong></p><div class="evidence">${shots.map(p=>`<img src="${String(p.url).replace(/"/g,"&quot;")}" alt="">`).join("")}</div>`:""; })()}
    <div class="sig">
      <div class="sig-box">ผู้ขอ · ${branchLabel(toB)}<br/>ลายเซ็น / วันที่</div>
      <div class="sig-box">ผู้จัด · ${branchLabel(fromB)}<br/>ลายเซ็น / วันที่</div>
    </div>`;
  window.print();
}
function printPrepareBill(req){
  const fromB = req.from_branch;
  const toB = req.to_branch;
  const shipB = (fromB||SITE).toUpperCase();
  const shipLabel = branchLabel(shipB);
  const shortId = req.short_id || req.transfer_id || "";
  const openLines = (req.lines||[]).filter(l=>!l.cancelled_at && Number(l.qty_open_prepare!=null?l.qty_open_prepare:(Number(l.qty_requested||0)-Number(l.qty_prepared||0)))>0);
  const esc = s=>String(s||"").replace(/</g,"&lt;");
  const shipLoc = ln=>{
    const loc = shipB === "HQ"
      ? ((ln.location_hq||ln.location||"").trim())
      : ((ln.location_syp||ln.location||"").trim());
    return loc || "—";
  };
  const shipStock = ln=>{
    const qty = fmtQty(branchQtyoh2(ln, shipB));
    if(shipB === "HQ" && isHqNoStock(ln)) return "ไม่สต็อก · "+qty;
    return qty;
  };
  const rows = openLines.map((ln,i)=>{
    const remain = Number(ln.qty_requested||0)-Number(ln.qty_prepared||0);
    return `<tr>
    <td style="text-align:center;width:1.6rem">□</td>
    <td class="num">${i+1}</td>
    <td>${bcodeWithThumb(ln)}</td>
    <td>${esc(ln.descr)}${ln.brand?`<div class="meta">ยี่ห้อ ${esc(ln.brand)}</div>`:""}${(ln.pcode||ln.mcode)?`<div class="meta">${[ln.pcode?`เบอร์แท้ ${esc(ln.pcode)}`:"",ln.mcode?`เบอร์โรงงาน ${esc(ln.mcode)}`:""].filter(Boolean).join(" · ")}</div>`:""}${ln.model?`<div class="meta">รุ่น ${esc(ln.model)}</div>`:""}</td>
    <td>${esc(shipLoc(ln))}</td>
    <td class="num">${shipStock(ln)}</td>
    <td class="num"><strong>${fmtQty(remain)}</strong></td>
  </tr>`;
  }).join("");
  $("printSheet").className = "";
  $("printSheet").innerHTML = `
    <h1 style="margin:0 0 .35rem;font-size:18pt">ใบจัดสินค้า</h1>
    <p style="margin:0 0 .75rem;font-size:12pt"><strong>TRF-${String(shortId).replace(/^TRF-/,"")}</strong>
      · ${dirLabel(fromB,toB)}
      · จัดจาก ${shipLabel}</p>
    <p class="meta" style="margin:0 0 .75rem">พิมพ์โดย ${USER} · ใช้ติ๊ก □ ตอนจัดของ · จำนวน = ค้างจัด (ยังไม่ออกใบ TF)</p>
    <table><thead><tr><th>✓</th><th class="num">#</th><th>รหัส</th><th>รายละเอียด</th><th>ที่เก็บ</th><th class="num">คงเหลือ ${shipLabel}</th><th class="num">ค้างจัด</th></tr></thead>
      <tbody>${rows || '<tr><td colspan="7">ไม่มีรายการค้างจัด</td></tr>'}</tbody></table>
    <div class="sig">
      <div class="sig-box">ผู้จัด · ${shipLabel}<br/>ลายเซ็น / วันที่</div>
      <div class="sig-box">ผู้ตรวจ · ${shipLabel}<br/>ลายเซ็น / วันที่</div>
    </div>`;
  window.print();
}
async function openRequestDetail(transferId){
  const detail = await api("/transfer/api/requests/"+transferId+"/lines");
  const lines = detail.items || detail.lines || [];
  const shipments = detail.shipments || [];
  const status = detail.status || (detail.header && detail.header.status) || "";
  const fromB = detail.from_branch;
  const toB = detail.to_branch;
  const stickerLines = lines.filter(ln=>Number(ln.qty_received||0)>0).map(ln=>({
    bcode: ln.bcode,
    descr: ln.descr || "",
    photo: ln.photo || "",
    qty: Number(ln.qty_received||0),
  }));
  const stickerIndex = Object.fromEntries(stickerLines.map((ln,i)=>[ln.bcode, i]));
  const lineRows = lines.map(ln=>{
    const si = stickerIndex[ln.bcode];
    const pick = si!=null ? `<input type="checkbox" class="pick-check stk-pick" data-i="${si}" title="พิมพ์บาร์โค้ด"/>` : "";
    return `<tr>
    <td>${pick}</td>
    <td>${bcodeWithThumb(ln, aiBadgeHtml(ln))}</td>
    <td>${fmtDescr(ln)}${aiMetaHtml(ln)}</td>
    <td class="num">${fmtQty(ln.qty_requested)}</td>
    <td class="num">${fmtQty(ln.qty_prepared)}</td>
    <td class="num">${fmtQty(ln.qty_received)}</td>
    <td>${lineStatusLabel(ln)}</td>
  </tr>`;
  }).join("");
  let shipHtml = "";
  if(shipments.length){
    shipHtml = shipments.map((ship,i)=>{
      const shipBill = ship.ship_billno || ship.tf_billno || "—";
      const recvBill = ship.receive_billno || "";
      const shipHref = shipBill && shipBill !== "—"
        ? `/parts9/?q=${encodeURIComponent(shipBill)}`
        : "";
      const shipLabel = shipHref
        ? `<a href="${escapeAttr(shipHref)}" target="_blank" rel="noopener"><code>${escText(shipBill)}</code></a>`
        : (shipBill !== "—" ? `<code>${escText(shipBill)}</code>` : "—");
      const recvHref = recvBill
        ? `/parts9/?q=${encodeURIComponent(recvBill)}`
        : "";
      const recvLabel = recvHref
        ? `<a href="${escapeAttr(recvHref)}" target="_blank" rel="noopener"><code>${escText(recvBill)}</code></a>`
        : (recvBill ? `<code>${escText(recvBill)}</code>` : "");
      const slines = (ship.lines||[]).map(sl=>{
        const open = Math.max(Number(sl.qty_shipped||0)-Number(sl.qty_received||0),0);
        const meta = lines.find(ln=>String(ln.line_id||"")===String(sl.line_id||"")) || sl;
        return `<tr><td>${bcodeWithThumb({bcode:sl.bcode, photo:meta.photo||sl.photo||""})}</td><td class="num">${fmtQty(sl.qty_shipped)}</td><td class="num">${fmtQty(sl.qty_received)}</td><td class="num">${fmtQty(open)}</td></tr>`;
      }).join("");
      const canEditPhotos = canEditShipmentPhotos(fromB, toB);
      return `<div style="margin-top:.65rem" data-ship-block="${escText(ship.shipment_id||"")}">
        <p class="meta" style="margin:0"><strong>ใบจัด ${i+1}</strong> · ${shipLabel}${recvBill ? ` · ใบรับ ${recvLabel}` : ""}</p>
        ${slines ? `<div class="table-wrap" style="margin-top:.35rem"><table><thead><tr><th>รหัส</th><th class="num">จัด</th><th class="num">รับแล้ว</th><th class="num">ค้างรับ</th></tr></thead><tbody>${slines}</tbody></table></div>` : ""}
        ${evidenceHtml(ship.photos, {editable: canEditPhotos, shipmentId: ship.shipment_id||""})}
      </div>`;
    }).join("");
    shipHtml = `<div class="tool-section" style="margin-top:.75rem"><p class="tool-title">ใบ TF / การจัดส่ง</p>${shipHtml}</div>`;
  }
  const canCancel = canCancelRequest(status, toB, shipments.length > 0);
  const isDraft = status==="draft";
  const shipAp = apCounterpartyLabel(fromB, toB);
  const recvAp = apCounterpartyLabel(toB, fromB);
  const lineCards = lines.map(ln=>{
    const si = stickerIndex[ln.bcode];
    const pick = si!=null
      ? `<label style="display:flex;align-items:center;gap:.35rem">${thumbHtml(ln)}<input type="checkbox" class="pick-check stk-pick" data-i="${si}"/><code>${escText(ln.bcode)}</code></label>`
      : bcodeWithThumb(ln, aiBadgeHtml(ln));
    return `<div class="item-card">
    <div class="item-card-head">${pick}${lineStatusLabel(ln)}</div>
    <div class="item-card-desc">${fmtDescr(ln)}${aiMetaHtml(ln)}</div>
    <div class="item-card-grid">
      <div class="item-field num"><span class="lbl">ขอ</span><span class="val">${fmtQty(ln.qty_requested)}</span></div>
      <div class="item-field num"><span class="lbl">จัด</span><span class="val">${fmtQty(ln.qty_prepared)}</span></div>
      <div class="item-field num"><span class="lbl">รับ</span><span class="val">${fmtQty(ln.qty_received)}</span></div>
    </div>
  </div>`;
  }).join("");
  const modal = showModal(`<h2>รายละเอียด · <code>${detail.short_id||transferId}</code></h2>
    <p class="dir">${dirLabel(fromB, toB)}</p>
    <p style="margin:.35rem 0">${badge(status, fromB)} ${pipeline(status)}</p>
    <p class="meta">สร้าง ${fmtDateTime(detail.created_at)} · ส่งคำขอ ${fmtDateTime(detail.requested_at)}</p>
    <p class="meta">AP จัดออก: ${shipAp||"—"} · AP รับเข้า: ${recvAp||"—"}</p>
    ${stickerLines.length ? `<p class="meta" style="margin:.65rem 0 0">ติ๊กสินค้าที่ต้องการพิมพ์บาร์โค้ด — จำนวนดวง = จำนวนที่รับ</p>` : ""}
    ${dualView(
      `<div class="table-wrap" style="margin-top:.75rem"><table><thead><tr><th></th><th>รหัส</th><th>รายละเอียด</th><th class="num">ขอ</th><th class="num">จัด</th><th class="num">รับ</th><th>สถานะ</th></tr></thead><tbody>
        ${lineRows || '<tr><td colspan="7" class="empty">ไม่มีรายการ</td></tr>'}
      </tbody></table></div>`,
      itemCards(lineCards || '<div class="empty">ไม่มีรายการ</div>')
    )}
    ${shipHtml}
    <div class="row-actions">
      <button class="btn btn-ghost" data-close>ปิด</button>
      <button class="btn btn-ghost" id="btnDetailPrint">พิมพ์ใบคำขอ</button>
      ${stickerLines.length ? `<button class="btn btn-ghost" id="btnDetailStkAll">เลือกสินค้าทั้งหมด</button>
      <button class="btn btn-primary" id="btnDetailStickers">พิมพ์บาร์โค้ดที่เลือก</button>` : ""}
      ${canCancel ? `<button class="btn btn-ghost" id="btnDetailCancel">ยกเลิกคำขอ</button>` : ""}
      ${isDraft ? `<button class="btn btn-primary" id="btnDetailEdit">แก้ไขร่าง</button>` : ""}
    </div>`);
  bindDetailEvidence(modal, transferId);
  const printBtn = modal.box.querySelector("#btnDetailPrint");
  if(printBtn) printBtn.onclick = ()=>printRequestBill(detail);
  const pickAllBtn = modal.box.querySelector("#btnDetailStkAll");
  if(pickAllBtn) pickAllBtn.onclick = ()=>{
    modal.box.querySelectorAll(".stk-pick").forEach(inp=>inp.checked=true);
  };
  const stickerBtn = modal.box.querySelector("#btnDetailStickers");
  if(stickerBtn) stickerBtn.onclick = ()=>{
    const picked = [...modal.box.querySelectorAll(".stk-pick:checked")].map(inp=>{
      const ln = stickerLines[Number(inp.dataset.i)];
      return ln ? {...ln, selected:true} : null;
    }).filter(Boolean);
    if(!picked.length){ alert("ติ๊กสินค้าที่ต้องการพิมพ์บาร์โค้ด"); return; }
    modal.close();
    const job = stickerLinesFromDetail(detail, {selected:false});
    openStickerPrint({
      ...job,
      lines: picked,
      selectAll: false,
      returnView: "status",
    });
  };
  const cancelBtn = modal.box.querySelector("#btnDetailCancel");
  if(cancelBtn) cancelBtn.onclick = async()=>{ modal.close(); await cancelRequest(transferId); };
  const editBtn = modal.box.querySelector("#btnDetailEdit");
  if(editBtn) editBtn.onclick = ()=>{ modal.close(); editDraft(transferId); };
}
async function editDraft(transferId){
  const detail = await api("/transfer/api/requests/"+transferId+"/lines");
  editingDraftId = transferId;
  orderDirection = (detail.to_branch||"SYP").toUpperCase() === SITE ? "to_syp" : "to_hq";
  const lines = detail.items || detail.lines || [];
  await api("/transfer/api/need-list",{
    method:"PUT",
    body:JSON.stringify({
      lines: lines.map(ln=>({
        bcode:ln.bcode, qty:ln.qty_requested, descr:ln.descr||"", suggest_qty:ln.qty_requested,
        propose_meta: ln.propose_meta || null,
      })),
    }),
  });
  view = "request";
  requestStep = 2;
  render();
}
function defaultOrderDirection(){
  return SITE === "SYP" ? "to_syp" : "to_hq";
}
function goHome(){ clearStatusSearchTimer(); view="home"; requestStep=2; receiveStep=1; receiveShipment=null; receivePrintJob=null; stickerReturnView="home"; prepareStep=1; prepareRequest=null; editingDraftId=null; suggestPick={}; suggestTab="iclow"; suggestInsightLoaded=false; suggestInsightLoading=false; suggestInsightError=""; suggestFilter=""; receiveFilter=""; statusSearch=""; statusItemsCache=null; statusItemsScope=null; orderDirection=defaultOrderDirection(); render(); }
function goView(v){
  clearStatusSearchTimer();
  view=v;
  if(v==="request" && !editingDraftId){
    requestStep=2;
    orderDirection=defaultOrderDirection();
    suggestPick={}; suggestTab="iclow"; suggestInsightLoaded=false; suggestInsightLoading=false; suggestInsightError="";
  }
  if(v==="receive"){ receiveStep=1; receiveShipment=null; receiveFilter=""; }
  if(v!=="stickers" && v!=="receive") receivePrintJob=null;
  if(v==="prepare"){ prepareStep=1; prepareRequest=null; }
  render();
}
function setReceiveStep(n){ receiveStep=n; render(); }
function setPrepareStep(n){ prepareStep=n; render(); }
function setRequestStep(n){ requestStep=n; render(); }
function withScrollPreserved(fn){
  const y = window.scrollY || document.documentElement.scrollTop || 0;
  return Promise.resolve(fn()).then((v)=>{
    requestAnimationFrame(()=>{ window.scrollTo(0, y); });
    return v;
  });
}
function pickKey(rowOrBcode){
  if(rowOrBcode && typeof rowOrBcode === "object") return String(rowOrBcode.bcode||"").trim();
  return String(rowOrBcode||"").trim();
}
function readSuggestPick(row){
  const b = pickKey(row);
  const entry = defaultEntryQty(row);
  const cur = suggestPick[b] || {};
  return {
    checked: !!cur.checked,
    unit: cur.unit || entry.unit,
    qty: cur.qty != null ? cur.qty : entry.qty,
  };
}
function writeSuggestPick(bcode, patch, row){
  const key = pickKey(bcode);
  const entry = row ? defaultEntryQty(row) : {unit:"small", qty:1};
  const cur = suggestPick[key] || {checked:false, unit:entry.unit, qty:entry.qty};
  suggestPick[key] = {...cur, ...patch};
}
function pickedCount(){
  return Object.values(suggestPick).filter(p=>p && p.checked).length;
}

function updateHeader(){
  const titles = {
    home: ["โอนสินค้า · " + SITE_LABEL, USER],
    request: ["ขอสินค้าจาก " + OTHER_LABEL, requestStep===3 ? "ตรวจสอบก่อนส่ง · " + orderFlowText() : orderFlowText()],
    prepare: ["จัดส่งไป " + OTHER_LABEL, prepareStep===1 ? "เลือกรายการรอจัด" : prepareStep===2 ? "ระบุจำนวนจัด" : "ยืนยันจัดส่ง"],
    receive: ["รับสินค้าจาก " + OTHER_LABEL, receiveStep===1 ? "เลือกรายการรอรับ" : receiveStep===2 ? "ระบุจำนวนรับ" : "ยืนยันรับเข้า"],
    status: ["ติดตามสถานะ", "คำขอโอนทั้งหมด"],
    stickers: ["พิมพ์สติ๊กเกอร์บาร์โค้ด", "เลือกสินค้าที่ต้องการพิมพ์"],
  };
  const t = titles[view] || titles.home;
  $("hdrTitle").textContent = t[0];
  $("hdrSub").textContent = t[1];
  $("btnBack").style.display = (view === "home" || view === "request" || view === "prepare" || view === "receive" || view === "status") ? "none" : "";
  document.querySelectorAll("#topNav [data-nav]").forEach(btn=>{
    btn.classList.toggle("on", btn.dataset.nav === view);
  });
}

function stepBar(current){
  // Direction is auto from SITE — only pick + confirm remain (legacy steps 2/3).
  const display = current >= 3 ? 2 : 1;
  const labels = ["1. เลือกสินค้า","2. ยืนยันส่ง"];
  return `<div class="steps">${labels.map((l,i)=>{
    const n = i+1;
    const cls = n===display ? "on" : n<display ? "done" : "";
    return `<div class="step ${cls}">${l}</div>`;
  }).join("")}</div>`;
}
function receiveStepBar(current){
  const labels = ["1. เลือก","2. จำนวน","3. ยืนยัน"];
  return `<div class="steps">${labels.map((l,i)=>{
    const n = i+1;
    const cls = n===current ? "on" : n<current ? "done" : "";
    return `<div class="step ${cls}">${l}</div>`;
  }).join("")}</div>`;
}
function prepareStepBar(current){
  const labels = ["1. เลือก","2. จำนวน","3. ยืนยัน"];
  return `<div class="steps">${labels.map((l,i)=>{
    const n = i+1;
    const cls = n===current ? "on" : n<current ? "done" : "";
    return `<div class="step ${cls}">${l}</div>`;
  }).join("")}</div>`;
}
function groupReceiveQueue(items){
  const map = new Map();
  for(const row of items){
    const key = row.shipment_id;
    if(!map.has(key)){
      map.set(key, {
        transfer_id: row.transfer_id,
        shipment_id: row.shipment_id,
        short_id: row.short_id,
        from_branch: row.from_branch,
        to_branch: row.to_branch,
        ship_billno: row.ship_billno,
        lines: [],
      });
    }
    map.get(key).lines.push(row);
  }
  return [...map.values()];
}
function lineFilterText(ln){
  return [ln.bcode, ln.descr, ln.brand, ln.pcode, ln.mcode, ln.model, ln.location, ln.location_hq, ln.location_syp]
    .map(v=>(v==null?"":String(v))).join(" ").trim();
}
function escapeAttr(s){
  return String(s||"").replace(/&/g,"&amp;").replace(/"/g,"&quot;").replace(/</g,"&lt;");
}
/** Client-side hide/show of line rows — keeps qty inputs in DOM. */
function bindLineSearch(root, {inputId, rowSelector, metaId, total}){
  const input = root.querySelector(inputId);
  if(!input) return;
  const apply = ()=>{
    const q = (input.value||"").trim().toLowerCase();
    receiveFilter = input.value;
    let shown = 0;
    root.querySelectorAll(rowSelector).forEach(row=>{
      const hay = (row.dataset.filterText||"").toLowerCase();
      const ok = !q || hay.includes(q);
      row.hidden = !ok;
      if(ok) shown++;
    });
    const meta = metaId ? root.querySelector(metaId) : null;
    if(meta){
      if(q){
        meta.hidden = false;
        meta.textContent = shown
          ? `แสดง ${shown} จาก ${total} รายการ`
          : `ไม่พบ "${input.value.trim()}" ในรายการ`;
      } else {
        meta.hidden = true;
        meta.textContent = "";
      }
    }
  };
  input.oninput = apply;
  input.onkeydown = e=>{
    if(e.key==="Escape"){
      e.preventDefault();
      input.value = "";
      apply();
    }
  };
  if((input.value||"").trim()) apply();
}

async function fetchCounts(){
  try{
    const data = await api("/transfer/api/counts",{quiet:true});
    return {prepare:Number(data.prepare||0), receive:Number(data.receive||0)};
  }catch(e){ return {prepare:0, receive:0}; }
}

function applyNavCounts(counts){
  const recv = document.querySelector("#topNav [data-count=receive]");
  const prep = document.querySelector("#topNav [data-count=prepare]");
  if(recv){
    if(counts.receive){
      recv.hidden = false;
      recv.textContent = String(counts.receive);
      recv.title = counts.receive + " รายการรอรับ";
    } else {
      recv.hidden = true;
      recv.textContent = "";
      recv.removeAttribute("title");
    }
  }
  if(prep){
    if(counts.prepare){
      prep.hidden = false;
      prep.textContent = String(counts.prepare);
      prep.title = counts.prepare + " รายการรอจัด";
    } else {
      prep.hidden = true;
      prep.textContent = "";
      prep.removeAttribute("title");
    }
  }
}
function refreshNavCounts(){
  fetchCounts().then(applyNavCounts).catch(()=>{});
}

async function renderHome(el){
  el.innerHTML = `
    <div class="action-grid">
      <div class="action-group">
        <p class="action-group-label">สินค้าเข้า</p>
        <button class="action-card" data-go="request">
          <p class="title">ขอสินค้า</p>
          <p class="desc">จาก ${OTHER_LABEL} → ${SITE_LABEL}</p>
        </button>
        <button class="action-card" data-go="receive">
          <p class="title">รับสินค้า</p>
          <p class="desc">รายการรอรับเข้า ${SITE_LABEL}</p>
        </button>
      </div>
      <div class="action-group">
        <p class="action-group-label">สินค้าออก</p>
        <button class="action-card" data-go="prepare">
          <p class="title">จัดส่งสินค้า</p>
          <p class="desc">รายการรอจัดออกจาก ${SITE_LABEL}</p>
        </button>
      </div>
      <div class="action-group">
        <p class="action-group-label">ติดตาม</p>
        <button class="action-card" data-go="status">
          <p class="title">ติดตามสถานะ</p>
          <p class="desc">คำขอที่ขอแล้ว · จัดแล้ว · รับแล้ว</p>
        </button>
      </div>
    </div>
    ${billTimelineHtml(OTHER, SITE)}`;
  el.querySelectorAll("[data-go]").forEach(b=>b.onclick=()=>goView(b.dataset.go));
  refreshNavCounts();
}

async function renderRequest(el, opts){
  const reuseSuggest = !!(opts && opts.reuseSuggest);
  // SITE already encodes HQ/SYP — skip direction picker; land on product select.
  if(requestStep < 2){
    requestStep = 2;
    orderDirection = defaultOrderDirection();
  }
  orderDirection = defaultOrderDirection();

  if(requestStep === 2){
    let cart;
    if(reuseSuggest && Array.isArray(suggestItems)){
      cart = await api("/transfer/api/need-list",{quiet:true});
    }else{
      const [rows, cartResp] = await Promise.all([
        api("/transfer/api/suggest"),
        api("/transfer/api/need-list",{quiet:true}),
      ]);
      suggestItems = rows.items || [];
      suggestHintsLoaded = false;
      suggestInsightLoaded = false;
      suggestInsightLoading = false;
      suggestInsightError = "";
      window._suggestInsightGen = (window._suggestInsightGen || 0) + 1;
      cart = cartResp;
    }
    const cartItems = cart.items || [];
    const cartBcodes = new Set(cartItems.map(n=>(n.bcode||"").trim()).filter(Boolean));
    const aiEnabled = SITE === "SYP";
    const onAiTab = aiEnabled && suggestTab === "ai";
    const tabPool = !aiEnabled ? suggestItems
      : onAiTab ? suggestItems.filter(r => (r.source||"") === "insight")
      : suggestItems.filter(r => (r.source||"") !== "insight");
    const aiCount = suggestItems.filter(r => (r.source||"") === "insight").length;
    const q = (suggestFilter || "").trim().toLowerCase();
    const filtered = q ? tabPool.filter(r=>{
      const b = (r.bcode||"").toLowerCase();
      const d = (r.descr||"").toLowerCase();
      const m = (r.model||"").toLowerCase();
      const brand = (r.brand||"").toLowerCase();
      const pcode = (r.pcode||"").toLowerCase();
      const mcode = (r.mcode||"").toLowerCase();
      return b.includes(q) || d.includes(q) || m.includes(q) || brand.includes(q) || pcode.includes(q) || mcode.includes(q);
    }) : tabPool;
    const nPicked = pickedCount();

    let html = stepBar(2) + `<div class="card">
      <p class="meta" style="margin:0 0 .55rem">${OTHER_LABEL} → ${SITE_LABEL} · ติ๊กเลือก ปรับจำนวน แล้วกดถัดไป</p>

      <div class="search-bar">
        <input id="suggestSearch" class="text-input" placeholder="ค้นหา (รหัส / รายละเอียด / ยี่ห้อ / เบอร์แท้ / รุ่น)" value="${suggestFilter.replace(/"/g,"&quot;")}"/>
      </div>

      <div class="tool-section">
        <p class="tool-title">เพิ่มรหัสเอง</p>
        <div class="tool-row">
          <div class="field" style="flex:2">
            <label for="manualBcode">รหัสสินค้า (BCODE)</label>
            <input id="manualBcode" class="text-input" placeholder="เช่น 15010490"/>
          </div>
          <div class="field" style="max-width:6rem">
            <label for="manualQty">จำนวน</label>
            <input id="manualQty" type="number" min="1" value="1" class="qty-input"/>
          </div>
          <button class="btn btn-primary" id="btnManualAdd" style="margin-bottom:1px">เพิ่ม</button>
        </div>
        <p id="manualPreview" class="meta" style="margin:.5rem 0 0;display:none"></p>
      </div>
    </div>

    <div class="card card-table">
      ${aiEnabled ? `<div class="seg-tabs" role="tablist">
        <button type="button" class="seg-tab ${onAiTab?"":"on"}" data-suggest-tab="iclow">รอสั่ง (ICLOW)</button>
        <button type="button" class="seg-tab ${onAiTab?"on":""}" data-suggest-tab="ai">AI ${suggestInsightLoaded ? aiCount : "…"}</button>
      </div>` : ""}
      <p class="meta" style="margin:0">${SITE === "HQ"
        ? "สต๊อกต่ำ (ICMAS) ที่ HQ — ไม่ดึง ICLOW (เก็บไว้สั่งเจ้าหนี้)"
        : onAiTab
          ? "AI แนะนำนอก ICLOW — จำนวนเริ่มจากช่องว่างถึงเป้า"
          : "รอสั่ง (ICLOW) · จำนวนแนะนำรวมทุกแถวต่อรหัส"}</p>`;

    if(onAiTab && !suggestInsightLoaded){
      html += `<div class="empty">กำลังโหลดรายการ AI…</div>`;
    } else if(!tabPool.length){
      html += onAiTab
        ? `<div class="empty">${suggestInsightError || "ไม่มีรายการที่ AI แนะนำนอกเหนือจากรอสั่ง"}</div>`
        : `<div class="empty">ไม่พบรายการแนะนำ — ใช้เพิ่มรหัสเองด้านบน</div>`;
    } else if(!filtered.length){
      html += `<div class="empty">ไม่พบ "${suggestFilter}" ในรายการ — ลองเพิ่มรหัสเองด้านบน</div>`;
      if(/^[0-9A-Za-z-]+$/.test(q)){
        html += `<div class="row-actions"><button class="btn btn-ghost" id="btnSearchAdd">เพิ่ม <code>${q}</code> เข้าคำขอ</button></div>`;
      }
    } else {
      const suggestTableRows = filtered.map((r)=>{
        const idx = suggestItems.indexOf(r);
        const pick = readSuggestPick(r);
        const inCart = cartBcodes.has((r.bcode||"").trim());
        const unitOpts = unitChoices(r).map(c=>`<option value="${c.id}" ${c.id===pick.unit?"selected":""}>${escText(c.label)}</option>`).join("");
        const src = suggestSourceLabel(r);
        const srcTitle = src==="รอสั่ง" && Number(r.iclow_line_count||0)>1 ? ` title="รวม ${r.iclow_line_count} แถว ICLOW"` : "";
        const rowClass = [pick.checked?"row-picked":"", (r.source||"")==="insight"?"row-ai":""].filter(Boolean).join(" ");
        const aiCol = (aiEnabled && !onAiTab) ? `<td class="num">${aiQtyCell(r)}</td>` : "";
        const suggestCell = onAiTab ? `${fmtStockDual(r.suggest_qty,r)}${aiMetaHtml(r)}` : fmtStockDual(r.suggest_qty,r);
        return `<tr class="${rowClass}"><td><input type="checkbox" class="pick-check" data-pick="${idx}" ${pick.checked?"checked":""} ${inCart?"title=\"มีในคำขอแล้ว — ติ๊กแล้วเพิ่มซ้ำได้\"":""}/></td>
          <td>${bcodeWithThumb(r, inCart?` <span class="meta">ในคำขอ</span>`:"")}</td><td class="meta"${srcTitle}>${src}${aiBadgeHtml(r)}</td><td>${fmtDescr(r)}</td>
          <td class="num">${fmtHqStock(r)}</td><td class="num">${fmtStockDual(r.syp_qtyoh2,r)}</td>
          <td class="num">${suggestCell}</td>${aiCol}
          <td><select class="unit-select" data-unit="${idx}">${unitOpts}</select></td>
          <td class="num"><input class="qty-input" type="number" min="0.01" step="any" value="${pick.qty}" data-qty="${idx}"/></td></tr>`;
      }).join("");
      const suggestCardRows = filtered.map((r)=>{
        const idx = suggestItems.indexOf(r);
        const pick = readSuggestPick(r);
        const inCart = cartBcodes.has((r.bcode||"").trim());
        const unitOpts = unitChoices(r).map(c=>`<option value="${c.id}" ${c.id===pick.unit?"selected":""}>${escText(c.label)}</option>`).join("");
        const src = suggestSourceLabel(r);
        const cardClass = [pick.checked?"row-picked":"", (r.source||"")==="insight"?"row-ai":""].filter(Boolean).join(" ");
        const suggestCell = onAiTab ? `${fmtStockDual(r.suggest_qty,r)}${aiMetaHtml(r)}` : fmtStockDual(r.suggest_qty,r);
        return `<div class="item-card ${cardClass}">
          <div class="item-card-head">
            <label style="display:flex;align-items:center;gap:.45rem;cursor:pointer">
              <input type="checkbox" class="pick-check" data-pick="${idx}" ${pick.checked?"checked":""}/>
              ${bcodeWithThumb(r, aiBadgeHtml(r))}
            </label>
            <span class="meta">${src}${inCart?" · ในคำขอ":""}</span>
          </div>
          <div class="item-card-desc">${fmtDescr(r)}</div>
          <div class="item-card-grid">
            <div class="item-field num"><span class="lbl">คงเหลือ HQ</span><span class="val">${fmtHqStock(r)}</span></div>
            <div class="item-field num"><span class="lbl">คงเหลือ SYP</span><span class="val">${fmtStockDual(r.syp_qtyoh2,r)}</span></div>
            <div class="item-field num"><span class="lbl">แนะนำ</span><span class="val">${suggestCell}</span></div>
            ${(aiEnabled && !onAiTab) ? `<div class="item-field num"><span class="lbl">AI แนะนำ</span><span class="val">${aiQtyCell(r)}</span></div>` : ""}
          </div>
          <div class="item-card-actions">
            <select class="unit-select" data-unit="${idx}">${unitOpts}</select>
            <input class="qty-input" type="number" min="0.01" step="any" value="${pick.qty}" data-qty="${idx}"/>
          </div>
        </div>`;
      }).join("");
      html += dualView(
        `<div class="table-wrap table-wrap--tall"><table><thead><tr>
          <th style="width:2.2rem"></th><th>รหัส</th><th>แหล่ง</th><th>รายละเอียด</th><th class="num">คงเหลือ HQ</th><th class="num">คงเหลือ SYP</th><th class="num">แนะนำ</th>${(aiEnabled && !onAiTab) ? `<th class="num">AI แนะนำ</th>` : ""}<th>หน่วย</th><th class="num">จำนวน</th>
        </tr></thead><tbody>${suggestTableRows}</tbody></table></div>`,
        itemCards(suggestCardRows)
      );
      html += hqNoStockNoteHtml();
      if(q) html += `<p class="meta" style="margin:.5rem 1rem 0">แสดง ${filtered.length} จาก ${tabPool.length} รายการ</p>`;
    }
    html += `</div>`;

    html += `<div class="card card-table"><strong>รายการในคำขอ (${cartItems.length})</strong>`;
    if(!cartItems.length) html += `<div class="empty">ยังไม่มีรายการ — ติ๊กจากรายการแนะนำแล้วกดถัดไป</div>`;
    else {
      const cartTableRows = cartItems.map(n=>`<tr><td>${bcodeWithThumb(n, aiBadgeHtml(n))}</td><td>${fmtDescr(n)}${aiMetaHtml(n)}</td><td class="num">${fmtQty(n.qty)}</td>
        <td><button class="btn btn-ghost" data-del="${n.need_id}">ลบ</button></td></tr>`).join("");
      const cartCardRows = cartItems.map(n=>`<div class="item-card">
        <div class="item-card-head">${bcodeWithThumb(n, aiBadgeHtml(n))}<span class="num">${fmtQty(n.qty)}</span></div>
        <div class="item-card-desc">${fmtDescr(n)}${aiMetaHtml(n)}</div>
        <div class="item-card-actions"><button class="btn btn-ghost" data-del="${n.need_id}">ลบ</button></div>
      </div>`).join("");
      html += dualView(
        `<div class="table-wrap"><table><thead><tr><th>รหัส</th><th>รายละเอียด</th><th class="num">จำนวน</th><th></th></tr></thead><tbody>${cartTableRows}</tbody></table></div>`,
        itemCards(cartCardRows)
      );
    }
    html += `</div>
    <div class="request-dock" id="requestDock">
      <div class="commit-bar">
        <div class="commit-meta">เลือกแล้ว <strong id="pickCountLabel">${nPicked}</strong> · ในคำขอ <strong id="cartCountLabel">${cartItems.length}</strong></div>
        <button class="btn btn-ghost" id="btnClearPick" ${nPicked?"":"disabled"}>ล้างที่เลือก</button>
        <button class="btn btn-ghost" id="btnCommitPick" ${nPicked?"":"disabled"}>เพิ่มที่เลือก (${nPicked})</button>
        <button class="btn btn-primary" id="btnReqNext2" ${nPicked||cartItems.length?"":"disabled"}>ถัดไป → ตรวจสอบ</button>
      </div>
    </div>`;
    el.innerHTML = html;
    document.body.classList.add("request-picking");
    el.querySelectorAll("[data-suggest-tab]").forEach(btn=>{
      btn.onclick = ()=>{
        suggestTab = btn.dataset.suggestTab === "ai" ? "ai" : "iclow";
        withScrollPreserved(()=>renderRequest(el,{reuseSuggest:true}));
      };
    });

    function syncPickChrome(){
      const n = pickedCount();
      const lbl = el.querySelector("#pickCountLabel");
      if(lbl) lbl.textContent = String(n);
      const commit = el.querySelector("#btnCommitPick");
      if(commit){ commit.disabled = n===0; commit.textContent = `เพิ่มที่เลือก (${n})`; }
      const clear = el.querySelector("#btnClearPick");
      if(clear) clear.disabled = n===0;
      const next = el.querySelector("#btnReqNext2");
      if(next) next.disabled = n===0 && !cartItems.length;
    }
    function livePickFromDom(idx, row){
      const fallback = readSuggestPick(row);
      const pane = visibleDualPane(el);
      const qtyEl = pane.querySelector(`[data-qty="${idx}"]`) || el.querySelector(`[data-qty="${idx}"]`);
      const unitEl = pane.querySelector(`[data-unit="${idx}"]`) || el.querySelector(`[data-unit="${idx}"]`);
      const qty = qtyEl != null ? Number(qtyEl.value||0) : fallback.qty;
      const unit = unitEl != null ? unitEl.value : fallback.unit;
      return {qty, unit};
    }
    function rowChecked(idx, row){
      const pane = visibleDualPane(el);
      const chk = pane.querySelector(`[data-pick="${idx}"]`) || el.querySelector(`[data-pick="${idx}"]`);
      if(chk) return !!chk.checked;
      return !!readSuggestPick(row).checked;
    }
    function collectPicks(){
      const picks = [];
      for(let idx=0; idx<suggestItems.length; idx++){
        const row = suggestItems[idx];
        if(!rowChecked(idx, row)) continue;
        const live = livePickFromDom(idx, row);
        writeSuggestPick(row.bcode, {qty: live.qty, unit: live.unit, checked: true}, row);
        const qtySmall = qtyToSmall(live.qty, live.unit, row);
        if(qtySmall <= 0) return {error: "จำนวนของ "+(row.bcode||"")+" ไม่ถูกต้อง"};
        picks.push({row, qtySmall});
      }
      return {picks};
    }
    async function commitPicked(){
      const collected = collectPicks();
      if(collected.error){ alert(collected.error); return {ok:false, added:0}; }
      const picks = collected.picks || [];
      if(!picks.length) return {ok:true, added:0};
      try{
        await api("/transfer/api/need-list/bulk",{
          method:"POST",
          quiet:true,
          body:JSON.stringify({
            lines: picks.map(p=>{
              const line = {
                bcode:p.row.bcode, qty:p.qtySmall, suggest_qty:p.row.suggest_qty,
                descr:p.row.descr||"", hq_qtyoh2:p.row.hq_qtyoh2,
              };
              const m = proposeMeta(p.row);
              if(m) line.propose_meta = {source:m.source, reason:m.reason||"", ai_qty:Number(m.ai_qty), generated_at:m.generated_at||""};
              return line;
            }),
          }),
        });
        picks.forEach(p=>writeSuggestPick(p.row.bcode, {checked:false}));
        return {ok:true, added:picks.length};
      }catch(e){ alert(e.message||"เพิ่มไม่สำเร็จ"); return {ok:false, added:0}; }
    }
    function bindPickRow(idx){
      const row = suggestItems[idx];
      if(!row) return;
      const checks = el.querySelectorAll(`[data-pick="${idx}"]`);
      const unitEls = el.querySelectorAll(`[data-unit="${idx}"]`);
      const qtyEls = el.querySelectorAll(`[data-qty="${idx}"]`);
      checks.forEach(chk=>{
        chk.onchange = ()=>{
          const live = livePickFromDom(idx, row);
          writeSuggestPick(row.bcode, {checked: chk.checked, qty: live.qty, unit: live.unit}, row);
          checks.forEach(c=>{
            c.checked = chk.checked;
            const tr = c.closest("tr");
            const card = c.closest(".item-card");
            if(tr) tr.classList.toggle("row-picked", chk.checked);
            if(card) card.classList.toggle("row-picked", chk.checked);
          });
          syncPickChrome();
        };
      });
      unitEls.forEach(sel=>{
        sel.onchange = ()=>{
          const live = livePickFromDom(idx, row);
          writeSuggestPick(row.bcode, {unit: sel.value, qty: live.qty, checked: true}, row);
          unitEls.forEach(s=>{ s.value = sel.value; });
          checks.forEach(c=>{ c.checked = true; });
          const tr = sel.closest("tr");
          const card = sel.closest(".item-card");
          if(tr) tr.classList.add("row-picked");
          if(card) card.classList.add("row-picked");
          syncPickChrome();
        };
      });
      qtyEls.forEach(inp=>{
        inp.oninput = ()=>{
          const live = livePickFromDom(idx, row);
          writeSuggestPick(row.bcode, {qty: Number(inp.value||0), unit: live.unit, checked: true}, row);
          qtyEls.forEach(i=>{ if(i!==inp) i.value = inp.value; });
          checks.forEach(c=>{ c.checked = true; });
          const tr = inp.closest("tr");
          const card = inp.closest(".item-card");
          if(tr) tr.classList.add("row-picked");
          if(card) card.classList.add("row-picked");
          syncPickChrome();
        };
      });
    }
    filtered.forEach(r=>bindPickRow(suggestItems.indexOf(r)));

    // Paint first; substitute hints fill in without blocking the table.
    if(!suggestHintsLoaded && suggestItems.length){
      window._suggestHintGen = (window._suggestHintGen || 0) + 1;
      const hintGen = window._suggestHintGen;
      api("/transfer/api/suggest/hints",{
        method:"POST",
        quiet:true,
        body:JSON.stringify({items: suggestItems.filter(r => (r.source||"") !== "insight")}),
      }).then(resp=>{
        if(hintGen !== window._suggestHintGen) return;
        if(view!=="request" || requestStep!==2) return;
        const by = {};
        (resp.items||[]).forEach(h=>{ if(h && h.bcode) by[h.bcode] = h; });
        if(!Object.keys(by).length){ suggestHintsLoaded = true; return; }
        suggestItems = suggestItems.map(r=>{
          const h = by[r.bcode];
          if(!h) return r;
          return Object.assign({}, r, {
            suggestions: h.suggestions||[],
            substitutes: h.substitutes||[],
          });
        });
        suggestHintsLoaded = true;
        withScrollPreserved(()=>renderRequest(el,{reuseSuggest:true}));
      }).catch(()=>{ suggestHintsLoaded = true; });
    }

    if(SITE === "SYP" && !suggestInsightLoaded && !suggestInsightLoading){
      suggestInsightLoading = true;
      window._suggestInsightGen = (window._suggestInsightGen || 0) + 1;
      const insightGen = window._suggestInsightGen;
      const slim = suggestItems.filter(r => (r.source||"") !== "insight").map(r=>({
        bcode: r.bcode,
        source: r.source || "iclow",
        suggest_qty: r.suggest_qty,
        syp_qtyoh2: r.syp_qtyoh2,
        hq_qtyoh2: r.hq_qtyoh2,
        qtymin: r.qtymin,
        mtp2: r.mtp2,
      }));
      api("/transfer/api/suggest/insight",{
        method:"POST",
        quiet:true,
        body:JSON.stringify({items: slim}),
      }).then(overlay=>{
        if(insightGen !== window._suggestInsightGen) return;
        if(view!=="request" || requestStep!==2){
          suggestInsightLoading = false;
          return;
        }
        const updates = Array.isArray(overlay.updates) ? overlay.updates : [];
        const by = {};
        updates.forEach(u=>{
          const b = (u && u.bcode || "").trim();
          if(b && u.propose_meta) by[b] = u.propose_meta;
        });
        const base = suggestItems.filter(r => (r.source||"") !== "insight");
        const annotated = base.map(r=>{
          const meta = by[(r.bcode||"").trim()];
          if(!meta) return r;
          return Object.assign({}, r, {propose_meta: meta});
        });
        const have = new Set(annotated.map(r => (r.bcode||"").trim()));
        const extra = (overlay.insight_only || []).filter(r=>{
          const b = (r && r.bcode || "").trim();
          return b && !have.has(b);
        });
        suggestItems = annotated.concat(extra);
        suggestInsightError = "";
        suggestInsightLoaded = true;
        suggestInsightLoading = false;
        withScrollPreserved(()=>renderRequest(el,{reuseSuggest:true}));
      }).catch(()=>{
        if(insightGen !== window._suggestInsightGen) return;
        suggestInsightError = "โหลดรายการ AI ไม่สำเร็จ";
        suggestInsightLoaded = true;
        suggestInsightLoading = false;
        if(view==="request" && requestStep===2){
          withScrollPreserved(()=>renderRequest(el,{reuseSuggest:true}));
        }
      });
    }

    const searchEl = el.querySelector("#suggestSearch");
    if(searchEl){
      let searchTimer = null;
      searchEl.oninput = ()=>{
        suggestFilter = searchEl.value;
        if(searchTimer) clearTimeout(searchTimer);
        searchTimer = setTimeout(()=>withScrollPreserved(()=>renderRequest(el,{reuseSuggest:true})), 280);
      };
      searchEl.onkeydown = e=>{
        if(e.key==="Enter"){
          e.preventDefault();
          if(searchTimer) clearTimeout(searchTimer);
          suggestFilter = searchEl.value;
          withScrollPreserved(()=>renderRequest(el,{reuseSuggest:true}));
        }
      };
    }

    const btnClearPick = el.querySelector("#btnClearPick");
    if(btnClearPick) btnClearPick.onclick = ()=>{
      suggestPick = {};
      withScrollPreserved(()=>renderRequest(el,{reuseSuggest:true}));
    };
    const btnCommitPick = el.querySelector("#btnCommitPick");
    if(btnCommitPick) btnCommitPick.onclick = async()=>{
      const result = await commitPicked();
      if(!result.ok) return;
      if(!result.added){ alert("ยังไม่ได้เลือกรายการ"); return; }
      showToast("เพิ่ม "+result.added+" รายการแล้ว");
      await withScrollPreserved(()=>renderRequest(el,{reuseSuggest:true}));
    };

    let manualKnown = false;
    const manualBcodeEl = el.querySelector("#manualBcode");
    const manualPreviewEl = el.querySelector("#manualPreview");
    const btnManualAdd = el.querySelector("#btnManualAdd");
    function setManualAddEnabled(ok){
      manualKnown = !!ok;
      if(btnManualAdd) btnManualAdd.disabled = !manualKnown;
    }
    setManualAddEnabled(false);
    if(btnManualAdd) btnManualAdd.onclick = async()=>{
      const b = (manualBcodeEl?.value||"").trim();
      const qv = Number(el.querySelector("#manualQty").value||0);
      if(!b||qv<=0){alert("ระบุรหัสและจำนวน");return;}
      if(!manualKnown){alert("ไม่พบรหัสใน ICMAS — ใส่รหัสให้ครบก่อน");return;}
      try{
        await api("/transfer/api/need-list",{method:"POST",body:JSON.stringify({bcode:b, qty:qv, descr:""})});
        showToast("เพิ่มแล้ว");
        if(manualBcodeEl) manualBcodeEl.value = "";
        if(manualPreviewEl){ manualPreviewEl.style.display="none"; manualPreviewEl.textContent=""; }
        setManualAddEnabled(false);
        await withScrollPreserved(()=>renderRequest(el,{reuseSuggest:true}));
      }catch(e){ alert(e.message||"เพิ่มไม่สำเร็จ"); }
    };
    const btnSearchAdd = el.querySelector("#btnSearchAdd");
    if(btnSearchAdd){
      btnSearchAdd.onclick = async()=>{
        const b = (suggestFilter||"").trim();
        if(!b) return;
        try{
          await api("/transfer/api/product?bcode="+encodeURIComponent(b),{quiet:true});
        }catch(e){
          alert(e.message||"ไม่พบรหัสใน ICMAS");
          return;
        }
        try{
          await api("/transfer/api/need-list",{method:"POST",body:JSON.stringify({bcode:b, qty:1, descr:""})});
          showToast("เพิ่มแล้ว");
          suggestFilter = "";
          await withScrollPreserved(()=>renderRequest(el,{reuseSuggest:true}));
        }catch(e){ alert(e.message||"เพิ่มไม่สำเร็จ"); }
      };
    }
    let manualLookupTimer = null;
    async function refreshManualPreview(){
      const b = (manualBcodeEl?.value||"").trim();
      if(!manualPreviewEl) return;
      if(!b){
        manualPreviewEl.style.display="none";
        manualPreviewEl.textContent="";
        setManualAddEnabled(false);
        return;
      }
      try{
        const p = await api("/transfer/api/product?bcode="+encodeURIComponent(b),{quiet:true});
        manualPreviewEl.style.display = "block";
        manualPreviewEl.innerHTML = `<div class="prod-with-thumb" style="align-items:flex-start">${thumbHtml(p)}<span><strong>${escText(p.descr||"—")}</strong>${fmtBrand(p)}${fmtOemCodes(p)}${fmtModel(p)}${fmtLocation(p)} · HQ ${fmtHqStockPlain(p)} · SYP ${fmtQty(p.syp_qtyoh2)}</span></div>`;
        setManualAddEnabled(true);
      }catch(e){
        manualPreviewEl.style.display = "block";
        manualPreviewEl.textContent = e.message||"ไม่พบรหัสใน ICMAS — เพิ่มไม่ได้จนกว่าจะใส่รหัสที่ถูกต้อง";
        setManualAddEnabled(false);
      }
    }
    if(manualBcodeEl){
      manualBcodeEl.oninput = ()=>{
        setManualAddEnabled(false);
        if(manualLookupTimer) clearTimeout(manualLookupTimer);
        manualLookupTimer = setTimeout(refreshManualPreview, 350);
      };
      manualBcodeEl.onblur = refreshManualPreview;
    }
    el.querySelectorAll("[data-del]").forEach(btn=>btn.onclick=async()=>{
      await api("/transfer/api/need-list/"+btn.dataset.del,{method:"DELETE"});
      await withScrollPreserved(()=>renderRequest(el));
    });
    const btnReqNext2 = el.querySelector("#btnReqNext2");
    if(btnReqNext2) btnReqNext2.onclick = async()=>{
      const result = await commitPicked();
      if(!result.ok) return;
      let items = cartItems;
      if(result.added){
        const cartNow = await api("/transfer/api/need-list",{quiet:true});
        items = cartNow.items || [];
      }
      if(!items.length){ alert("ยังไม่ได้เลือกรายการ"); return; }
      setRequestStep(3);
    };
    return;
  }

  if(requestStep === 3){
    const cart = await api("/transfer/api/need-list?enrich=stock");
    const cartItems = cart.items || [];
    el.innerHTML = `${stepBar(3)}
      <div class="card">
        <p class="meta" style="margin:0 0 .5rem">${OTHER_LABEL} → ${SITE_LABEL} · ตรวจรายการก่อนส่ง — ${OTHER_LABEL} จะเห็นในรอจัด</p>
        ${submitBillNoteHtml(OTHER, SITE)}
        ${dualView(
          `<div class="table-wrap" style="margin-top:.75rem"><table><thead><tr><th>รหัส</th><th>รายละเอียด</th><th class="num">จำนวน (หน่วยเล็ก)</th></tr></thead><tbody>
            ${cartItems.map(n=>`<tr><td>${bcodeWithThumb(n, aiBadgeHtml(n))}</td><td>${fmtDescr(n)}${aiMetaHtml(n)}</td><td class="num">${fmtQty(n.qty)}</td></tr>`).join("")}
          </tbody></table></div>`,
          itemCards(cartItems.map(n=>`<div class="item-card">
            <div class="item-card-head">${bcodeWithThumb(n, aiBadgeHtml(n))}<span class="num">${fmtQty(n.qty)}</span></div>
            <div class="item-card-desc">${fmtDescr(n)}${aiMetaHtml(n)}</div>
          </div>`).join(""))
        )}
        <div class="row-actions">
          <button class="btn btn-ghost" onclick="setRequestStep(2)">← แก้ไขรายการ</button>
          ${editingDraftId ? `<button class="btn btn-ghost" id="btnSaveDraft">บันทึกร่าง</button>` : ""}
          <button class="btn btn-primary" id="btnConfirmSubmit">ยืนยันส่งคำขอ</button>
        </div>
      </div>`;
    el.querySelector("#btnConfirmSubmit").onclick = async()=>{
      if(!cartItems.length) return;
      try{
        const submitted = await submitTransferLines(
          cartItems.map(n=>({bcode:n.bcode, qty:n.qty, descr:n.descr||""})),
          orderDirection,
        );
        await api("/transfer/api/need-list",{method:"DELETE"});
        showToast("ส่งคำขอแล้ว: "+(submitted.short_id||submitted.transfer_id));
        goView("status");
        statusFilter = "active";
      }catch(e){alert(e.message);}
    };
    const saveBtn = el.querySelector("#btnSaveDraft");
    if(saveBtn){
      saveBtn.onclick = async()=>{
        if(!cartItems.length) return;
        try{
          const id = await saveDraftLines(cartItems.map(n=>({bcode:n.bcode, qty:n.qty, descr:n.descr||""})));
          showToast("บันทึกร่างแล้ว: "+id.slice(0,8));
          goView("status");
          statusFilter = "active";
        }catch(e){alert(e.message);}
      };
    }
  }
}

async function uploadPreparePhotos(transferId, files){
  const body = new FormData();
  for(const file of files) body.append("files", file, file.name || "prepare.jpg");
  setBusy(true);
  try{
    const r = await fetch("/transfer/api/requests/"+transferId+"/prepare-photos",{
      method:"POST", credentials:"same-origin", body,
    });
    const j = await r.json().catch(()=>({}));
    if(!r.ok) throw new Error(j.error || "อัปโหลดรูปไม่สำเร็จ");
    return j.photos || [];
  } finally { setBusy(false); }
}
function canEditShipmentPhotos(fromBranch, toBranch){
  const fromB = String(fromBranch||"").toUpperCase();
  const toB = String(toBranch||"").toUpperCase();
  return SITE === fromB || SITE === toB;
}
function evidenceHtml(photos, {editable=false, shipmentId=""}={}){
  const shots = (photos||[]).filter(p=>p && p.url);
  const sid = String(shipmentId||"");
  let html = "";
  if(shots.length){
    html += `<div class="evidence-row">${shots.map(p=>{
      const remove = editable && p.photo_id && sid
        ? `<button type="button" class="evidence-remove" data-photo-del="${escText(p.photo_id)}" data-shipment="${escText(sid)}" title="ลบรูป" aria-label="ลบรูป">×</button>`
        : "";
      return `<span class="evidence-thumb-wrap">${remove}<button type="button" class="evidence-thumb" data-evidence="${escText(p.url)}" aria-label="ดูรูปหลักฐาน"><img alt="" src="${escText(p.url)}"/></button></span>`;
    }).join("")}</div>`;
  } else if(editable && sid){
    html += `<p class="meta" style="margin:.45rem 0 0">ยังไม่มีรูปหลักฐาน — อัปโหลดทีหลังได้</p>`;
  }
  if(editable && sid){
    const label = shots.length ? "เพิ่ม/เปลี่ยนรูป" : "เพิ่มรูปหลักฐาน";
    const inputId = "detailPhoto_"+sid.replace(/[^a-zA-Z0-9_-]/g,"");
    html += `<div class="evidence-edit">
      <label class="btn btn-ghost" for="${inputId}">${label}</label>
      <input id="${inputId}" class="prep-photo-input" type="file" accept="image/*" capture="environment" multiple data-ship-photo="${escText(sid)}">
    </div>`;
  }
  return html;
}
function bindDetailEvidence(modal, transferId){
  if(!modal || !modal.box) return;
  modal.box.querySelectorAll("[data-evidence]").forEach(btn=>{
    btn.onclick = ()=>openEvidence(btn.getAttribute("data-evidence")||"");
  });
  modal.box.querySelectorAll("[data-photo-del]").forEach(btn=>{
    btn.onclick = async (e)=>{
      e.stopPropagation();
      const photoId = btn.getAttribute("data-photo-del")||"";
      const shipmentId = btn.getAttribute("data-shipment")||"";
      if(!photoId || !shipmentId) return;
      const ok = await uiConfirm("ลบรูปหลักฐานนี้?");
      if(!ok) return;
      try{
        await deleteShipmentPhoto(shipmentId, photoId);
        showToast("ลบรูปแล้ว");
        modal.close();
        openRequestDetail(transferId);
      }catch(err){ alert(err.message); }
    };
  });
  modal.box.querySelectorAll("[data-ship-photo]").forEach(input=>{
    input.onchange = async ()=>{
      const shipmentId = input.getAttribute("data-ship-photo")||"";
      const files = Array.from(input.files||[]);
      input.value = "";
      if(!shipmentId || !files.length) return;
      if(files.length > 8){ alert("แนบได้ไม่เกิน 8 รูป"); return; }
      try{
        await uploadReceivePhotos(shipmentId, files);
        showToast("อัปโหลดรูปแล้ว");
        modal.close();
        openRequestDetail(transferId);
      }catch(err){ alert(err.message); }
    };
  });
}
async function deleteShipmentPhoto(shipmentId, photoId){
  setBusy(true);
  try{
    const r = await fetch("/transfer/api/shipments/"+shipmentId+"/photos/"+photoId,{
      method:"DELETE", credentials:"same-origin",
    });
    const j = await r.json().catch(()=>({}));
    if(!r.ok) throw new Error(j.error || "ลบรูปไม่สำเร็จ");
    return j;
  } finally { setBusy(false); }
}
function openEvidence(url, alt){
  const box = document.getElementById("evidenceView");
  const img = document.getElementById("evidenceImg");
  if(!box || !img || !url) return;
  img.alt = alt || "รูปสินค้า";
  img.src = url;
  box.hidden = false;
}
function closeEvidence(){
  const box = document.getElementById("evidenceView");
  if(!box || box.hidden) return;
  box.hidden = true;
  document.getElementById("evidenceImg").removeAttribute("src");
}
document.getElementById("evidenceClose").onclick = closeEvidence;
document.getElementById("evidenceView").onclick = (e)=>{
  if(e.target.id === "evidenceView" || e.target.closest("#evidenceClose")) closeEvidence();
};
document.addEventListener("click", (e)=>{
  const shot = e.target.closest("[data-product-photo]");
  if(!shot) return;
  e.preventDefault();
  e.stopPropagation();
  openEvidence(shot.getAttribute("data-product-photo")||"", "รูปสินค้า");
});
function bindPreparePhotos(el, req){
  const input = el.querySelector("#prepPhotoInput");
  const preview = el.querySelector("#prepPhotoPreview");
  if(!input || !preview) return;
  const draw = ()=>{
    const files = req._evidenceFiles || [];
    preview.innerHTML = files.map(file=>`<span class="evidence-thumb"><img alt="" src="${URL.createObjectURL(file)}"/></span>`).join("")
      + (files.length ? `<p class="meta">${files.length} รูป จะแนบไปกับใบ TF</p>` : "");
  };
  draw();
  input.onchange = ()=>{
    const next = [...(req._evidenceFiles||[]), ...Array.from(input.files||[])];
    input.value = "";
    if(next.length > 8){ alert("แนบได้ไม่เกิน 8 รูป"); return; }
    req._evidenceFiles = next;
    req._photoIds = null;
    draw();
  };
}

async function uploadReceivePhotos(shipmentId, files){
  const body = new FormData();
  for(const file of files) body.append("files", file, file.name || "receive.jpg");
  setBusy(true);
  try{
    const r = await fetch("/transfer/api/shipments/"+shipmentId+"/photos",{
      method:"POST", credentials:"same-origin", body,
    });
    const j = await r.json().catch(()=>({}));
    if(!r.ok) throw new Error(j.error || "อัปโหลดรูปไม่สำเร็จ");
    return j.photos || [];
  } finally { setBusy(false); }
}

function bindReceivePhotos(el, ship){
  const input = el.querySelector("#recvPhotoInput");
  const preview = el.querySelector("#recvPhotoPreview");
  if(!input || !preview) return;
  const draw = ()=>{
    const files = ship._evidenceFiles || [];
    preview.innerHTML = files.map(file=>`<span class="evidence-thumb"><img alt="" src="${URL.createObjectURL(file)}"/></span>`).join("")
      + (files.length ? `<p class="meta">${files.length} รูป จะแนบไปกับใบ TF รับเข้า</p>` : "");
  };
  draw();
  input.onchange = ()=>{
    const next = [...(ship._evidenceFiles||[]), ...Array.from(input.files||[])];
    input.value = "";
    if(next.length > 8){ alert("แนบได้ไม่เกิน 8 รูป"); return; }
    ship._evidenceFiles = next;
    ship._photoIds = null;
    draw();
  };
}
async function submitPrepare(request, qtyByLineId, shipAsByLineId, confirmAddCatalog){
  const shipAs = shipAsByLineId || request._shipAsDraft || {};
  const shipLines = (request.lines||[]).map(ln=>{
    const q = Number(qtyByLineId[ln.line_id]||0);
    const alt = String(shipAs[ln.line_id]||"").trim();
    const row = {line_id: ln.line_id, bcode: ln.bcode, qty_ship: q};
    if(alt && alt !== String(ln.bcode||"").trim()) row.ship_as_bcode = alt;
    return row;
  }).filter(l=>l.qty_ship>0);
  if(!shipLines.length) throw new Error("ระบุจำนวนที่จัด");
  if(!SHIP_WRITE && !confirm("โหมดทดสอบ: writer ปิดอยู่")) throw new Error("ยกเลิก");
  const body = {client_token:uuid(), lines:shipLines};
  if(confirmAddCatalog) body.confirm_add_catalog = true;
  if(Array.isArray(request._photoIds) && request._photoIds.length) body.photo_ids = request._photoIds;
  try{
    return await api("/transfer/api/requests/"+request.transfer_id+"/prepare",{
      method:"POST",
      body:JSON.stringify(body),
    });
  }catch(e){
    const payload = e && e.payload;
    if(payload && payload.code === "needs_catalog_confirm" && !confirmAddCatalog){
      const pairs = Array.isArray(payload.pairs) ? payload.pairs : [];
      const lines = pairs.length
        ? pairs.map(p=>`• ขอ ${p.request_bcode} → ส่งแทน ${p.ship_as_bcode}`).join("\n")
        : (payload.detail || "");
      const msg = "รหัสส่งแทนยังไม่ได้อยู่ในกลุ่มทดแทน\n\n"
        + lines
        + "\n\nยืนยันเพิ่มเข้า catalog แล้วจัดส่งเลยไหม?";
      if(!confirm(msg)) throw new Error("ยกเลิก");
      return submitPrepare(request, qtyByLineId, shipAsByLineId, true);
    }
    throw e;
  }
}

async function submitReceive(shipment, qtyByLineId){
  const recvLines = shipment.lines.map(ln=>{
    const q = Number(qtyByLineId[ln.shipment_line_id]||0);
    return {
      shipment_line_id: ln.shipment_line_id,
      line_id: ln.line_id,
      bcode: ln.bcode,
      qty_receive: q,
      iclow_id: ln.iclow_id||undefined,
    };
  }).filter(l=>l.qty_receive>0);
  if(!recvLines.length) throw new Error("ระบุจำนวนที่รับ");
  if(!RECV_WRITE && !confirm("โหมดทดสอบ: writer ปิดอยู่")) throw new Error("ยกเลิก");
  return api("/transfer/api/shipments/"+shipment.shipment_id+"/receive",{
    method:"POST",
    body:JSON.stringify({client_token:uuid(), lines:recvLines}),
  });
}

async function renderReceive(el){
  if(receiveStep === 4 && receivePrintJob && (receivePrintJob.lines||[]).length){
    renderStickerComposer(el, receivePrintJob);
    return;
  }
  const data = await api("/transfer/api/receive-lines");
  const queue = groupReceiveQueue(data.items||[]);
  if(!queue.length){
    el.innerHTML = `<div class="card"><div class="empty">ไม่มีรายการรอรับ<br><span class="meta">จะแสดงเมื่อ ${OTHER_LABEL} จัดส่งและออกใบ TF แล้ว</span></div></div>`;
    return;
  }

  if(receiveStep === 1){
    el.innerHTML = `${receiveStepBar(1)}
      <div class="card">${dualView(
        `<div class="table-wrap"><table><thead><tr><th>เลขที่</th><th>ทิศทาง</th><th>ใบจัด</th><th class="num">รายการค้างรับ</th><th>วันที่</th><th></th></tr></thead><tbody>
          ${queue.map((g,i)=>`<tr class="row-clickable" data-recv-idx="${i}">
            <td><code>${g.short_id}</code></td>
            <td class="dir">${dirLabel(g.from_branch,g.to_branch)}</td>
            <td><code>${g.ship_billno||"-"}</code></td>
            <td class="num">${g.lines.length}</td>
            <td>—</td>
            <td><button class="btn btn-primary" data-recv-open="${i}">เปิดรับสินค้า</button></td>
          </tr>`).join("")}
        </tbody></table></div>`,
        itemCards(queue.map((g,i)=>`<div class="item-card row-clickable" data-recv-idx="${i}">
          <div class="item-card-head"><code>${g.short_id}</code><span class="dir">${dirLabel(g.from_branch,g.to_branch)}</span></div>
          <div class="item-card-grid">
            <div class="item-field"><span class="lbl">ใบจัด</span><span class="val"><code>${g.ship_billno||"-"}</code></span></div>
            <div class="item-field num"><span class="lbl">ค้างรับ</span><span class="val">${g.lines.length} รายการ</span></div>
          </div>
          <div class="item-card-actions"><button class="btn btn-primary" data-recv-open="${i}">เปิดรับสินค้า</button></div>
        </div>`).join(""))
      )}</div>`;
    window._receiveGroups = queue;
    el.querySelectorAll("[data-recv-open]").forEach(b=>b.onclick=e=>{
      e.stopPropagation();
      receiveShipment = window._receiveGroups[Number(b.dataset.recvOpen)];
      receiveFilter = "";
      setReceiveStep(2);
    });
    el.querySelectorAll(".row-clickable[data-recv-idx]").forEach(row=>{
      row.onclick = e=>{
        if(e.target.closest("button")) return;
        receiveShipment = window._receiveGroups[Number(row.dataset.recvIdx)];
        receiveFilter = "";
        setReceiveStep(2);
      };
    });
    return;
  }

  if(receiveStep === 4){
    if(!receivePrintJob || !(receivePrintJob.lines||[]).length){
      receivePrintJob = null;
      receiveStep = 1;
      return renderReceive(el);
    }
    renderStickerComposer(el, receivePrintJob);
    return;
  }

  if(!receiveShipment){
    receiveStep = 1;
    return renderReceive(el);
  }

  const ship = receiveShipment;
  const openLines = (ship.lines||[]).filter(l=>Number(l.qty_open||0)>0);
  if(!openLines.length){
    receiveShipment = null;
    receiveStep = 1;
    return renderReceive(el);
  }

  if(receiveStep === 2){
    const rows = openLines.map(ln=>{
      const remain = Number(ln.qty_open||0);
      const ft = escapeAttr(lineFilterText(ln));
      return `<tr class="recv-line" data-filter-text="${ft}"><td>${bcodeWithThumb(ln)}</td><td>${fmtDescr(ln)}</td><td class="num">${fmtQty(ln.qty_shipped)}</td><td class="num">${fmtQty(ln.qty_received)}</td>
        <td class="num"><input class="qty-input recv-qty" type="number" min="0" max="${remain}" step="1" value="${remain}"
          data-shipment-line="${ln.shipment_line_id}"/></td></tr>`;
    }).join("");
    const cardRows = openLines.map(ln=>{
      const remain = Number(ln.qty_open||0);
      const ft = escapeAttr(lineFilterText(ln));
      return `<div class="item-card recv-line" data-filter-text="${ft}">
        <div class="item-card-head">${bcodeWithThumb(ln)}</div>
        <div class="item-card-desc">${fmtDescr(ln)}</div>
        <div class="item-card-grid">
          <div class="item-field num"><span class="lbl">จัด</span><span class="val">${fmtQty(ln.qty_shipped)}</span></div>
          <div class="item-field num"><span class="lbl">รับแล้ว</span><span class="val">${fmtQty(ln.qty_received)}</span></div>
        </div>
        <div class="item-card-actions">
          <label class="meta" style="margin-right:auto">รับครั้งนี้</label>
          <input class="qty-input recv-qty" type="number" min="0" max="${remain}" step="1" value="${remain}" data-shipment-line="${ln.shipment_line_id}"/>
        </div>
      </div>`;
    }).join("");
    const filterVal = escapeAttr(receiveFilter);
    el.innerHTML = `${receiveStepBar(2)}
      <div class="card">
        <p><strong>${ship.short_id}</strong> · ${dirLabel(ship.from_branch, ship.to_branch)} · ใบจัด <code>${ship.ship_billno||"-"}</code></p>
        ${receiveBillNoteHtml(ship.from_branch, ship.to_branch, ship.ship_billno)}
        <div class="search-bar" style="margin-top:.75rem">
          <input id="recvSearch" class="text-input" type="search" autocomplete="off"
            placeholder="ค้นหา (รหัส / รายละเอียด / ยี่ห้อ / รุ่น)" value="${filterVal}"/>
        </div>
        <p id="recvFilterMeta" class="meta" style="margin:.35rem 0 0" hidden></p>
        ${dualView(
          `<div class="table-wrap table-wrap--tall" style="margin-top:.75rem"><table><thead><tr><th>รหัส</th><th>รายละเอียด</th><th class="num">จัด</th><th class="num">รับแล้ว</th><th class="num">รับครั้งนี้</th></tr></thead><tbody>${rows}</tbody></table></div>`,
          itemCards(cardRows)
        )}
        <div class="row-actions">
          <button class="btn btn-ghost" onclick="setReceiveStep(1)">← เลือกคำขออื่น</button>
          <button class="btn btn-primary" id="btnRecvNext2">ถัดไป → ตรวจสอบ</button>
        </div>
      </div>`;
    bindSyncedQtyInputs(el, ".recv-qty");
    bindLineSearch(el, {
      inputId: "#recvSearch",
      rowSelector: ".recv-line",
      metaId: "#recvFilterMeta",
      total: openLines.length,
    });
    const searchEl = el.querySelector("#recvSearch");
    if(searchEl && receiveFilter){
      searchEl.focus();
      const len = searchEl.value.length;
      try{ searchEl.setSelectionRange(len, len); }catch(_e){}
    }
    el.querySelector("#btnRecvNext2").onclick = ()=>{
      const {qtyMap, any} = collectPositiveQtyMap(el, ".recv-qty", "shipmentLine");
      if(!any){alert("ระบุจำนวนที่รับ");return;}
      ship._qtyDraft = qtyMap;
      receiveFilter = "";
      setReceiveStep(3);
    };
    return;
  }

  if(receiveStep === 3){
    const qtyMap = ship._qtyDraft||{};
    const confirmRows = openLines.filter(ln=>Number(qtyMap[ln.shipment_line_id]||0)>0).map(ln=>`
      <tr><td>${bcodeWithThumb(ln)}</td><td>${fmtDescr(ln)}</td><td class="num">${fmtQty(ln.qty_shipped)}</td><td class="num">${fmtQty(ln.qty_received)}</td><td class="num"><strong>${fmtQty(qtyMap[ln.shipment_line_id])}</strong></td></tr>
    `).join("");
    const confirmCards = openLines.filter(ln=>Number(qtyMap[ln.shipment_line_id]||0)>0).map(ln=>`<div class="item-card">
      <div class="item-card-head">${bcodeWithThumb(ln)}<strong class="num">${fmtQty(qtyMap[ln.shipment_line_id])}</strong></div>
      <div class="item-card-desc">${fmtDescr(ln)}</div>
      <div class="item-card-grid">
        <div class="item-field num"><span class="lbl">จัด</span><span class="val">${fmtQty(ln.qty_shipped)}</span></div>
        <div class="item-field num"><span class="lbl">รับแล้ว</span><span class="val">${fmtQty(ln.qty_received)}</span></div>
        <div class="item-field num"><span class="lbl">รับครั้งนี้</span><span class="val"><strong>${fmtQty(qtyMap[ln.shipment_line_id])}</strong></span></div>
      </div>
    </div>`).join("");
    el.innerHTML = `${receiveStepBar(3)}
      <div class="card">
        <p><strong>${ship.short_id}</strong> · ${dirLabel(ship.from_branch, ship.to_branch)}</p>
        <p class="meta">ใบจัด <code>${ship.ship_billno||"-"}</code></p>
        ${receiveBillNoteHtml(ship.from_branch, ship.to_branch, ship.ship_billno)}
        ${dualView(
          `<div class="table-wrap" style="margin-top:.75rem"><table><thead><tr><th>รหัส</th><th>รายละเอียด</th><th class="num">จัด</th><th class="num">รับแล้ว</th><th class="num">รับครั้งนี้</th></tr></thead><tbody>${confirmRows}</tbody></table></div>`,
          itemCards(confirmCards)
        )}
        <div style="margin-top:.85rem">
          <p class="meta">ถ่ายรูปของที่รับเข้า เป็นหลักฐานว่ารับถูกต้อง</p>
          <label class="btn btn-ghost" for="recvPhotoInput">ถ่ายรูปหรือเลือกรูป</label>
          <input id="recvPhotoInput" class="prep-photo-input" type="file" accept="image/*" capture="environment" multiple>
          <div id="recvPhotoPreview" class="evidence-row"></div>
        </div>
        <label class="meta" style="display:flex;align-items:center;gap:.45rem;margin:.85rem 0 .25rem">
          <input id="chkPrintStickers" type="checkbox" class="pick-check" checked/>
          พิมพ์สติ๊กเกอร์บาร์โค้ดตามจำนวนที่รับ (1 ชิ้น = 1 ดวง)
        </label>
        <div class="row-actions">
          <button class="btn btn-ghost" onclick="setReceiveStep(2)">← แก้ไขจำนวน</button>
          <button class="btn btn-primary" id="btnConfirmReceive">ยืนยันรับเข้า (ออกใบ TF)</button>
        </div>
      </div>`;
    bindReceivePhotos(el, ship);
    el.querySelector("#btnConfirmReceive").onclick = async()=>{
      try{
        const files = ship._evidenceFiles || [];
        if(files.length && !(ship._photoIds && ship._photoIds.length)){
          const uploaded = await uploadReceivePhotos(ship.shipment_id, files);
          ship._photoIds = uploaded.map(p=>p.photo_id).filter(Boolean);
        }
        const wantPrint = !!(el.querySelector("#chkPrintStickers")||{}).checked;
        const result = await submitReceive(ship, qtyMap);
        const bill = result.receive_billno || "";
        const printLines = (result.lines && result.lines.length ? result.lines : openLines
          .filter(ln=>Number(qtyMap[ln.shipment_line_id]||0)>0)
          .map(ln=>({bcode:ln.bcode, descr:ln.descr||"", photo:ln.photo||"", qty:Number(qtyMap[ln.shipment_line_id]||0)}))
        ).filter(ln=>ln.bcode && Number(ln.qty||ln.qty_receive||0)>0)
         .map(ln=>({bcode:ln.bcode, descr:ln.descr||"", photo:ln.photo||"", qty:Number(ln.qty||ln.qty_receive||0)}));
        showToast(bill ? ("รับสินค้าแล้ว — ออกใบ "+bill) : "รับสินค้าแล้ว");
        receiveShipment = null;
        if(wantPrint && printLines.length){
          openStickerPrint({bill, shortId: ship.short_id, lines: printLines, returnView:"receive"});
          return;
        }
        receiveStep = 1;
        render();
      }catch(e){ if(e.message!=="ยกเลิก") alert(e.message); }
    };
  }
}

async function renderPrepare(el){
  const data = await api("/transfer/api/requests?role=prepare");
  const items = data.items||[];
  if(!items.length){
    el.innerHTML = `<div class="card"><div class="empty">ไม่มีรายการรอจัด<br><span class="meta">เมื่ออีกฝั่งส่งคำขอมา จะแสดงที่นี่</span></div></div>`;
    return;
  }

  if(prepareStep === 1){
    el.innerHTML = `${prepareStepBar(1)}
      <div class="card">${dualView(
        `<div class="table-wrap"><table><thead><tr><th>เลขที่</th><th>ทิศทาง</th><th>สถานะ</th><th>วันที่</th><th class="num">รายการ</th><th></th></tr></thead><tbody>
          ${items.map((r,i)=>`<tr class="row-clickable" data-prep-idx="${i}">
            <td><code>${r.short_id}</code></td>
            <td class="dir">${dirLabel(r.from_branch,r.to_branch)}</td>
            <td>${badge(r.status,r.from_branch)}</td>
            <td>${(r.requested_at||r.created_at||"").slice(0,10)}</td>
            <td class="num">${r.line_count||0}</td>
            <td><button class="btn btn-primary" data-prep-open="${i}">เปิดจัดสินค้า</button></td>
          </tr>`).join("")}
        </tbody></table></div>`,
        itemCards(items.map((r,i)=>`<div class="item-card row-clickable" data-prep-idx="${i}">
          <div class="item-card-head"><code>${r.short_id}</code>${badge(r.status,r.from_branch)}</div>
          <div class="item-card-grid">
            <div class="item-field"><span class="lbl">ทิศทาง</span><span class="val dir">${dirLabel(r.from_branch,r.to_branch)}</span></div>
            <div class="item-field"><span class="lbl">วันที่</span><span class="val">${(r.requested_at||r.created_at||"").slice(0,10)}</span></div>
            <div class="item-field num"><span class="lbl">รายการ</span><span class="val">${r.line_count||0}</span></div>
          </div>
          <div class="item-card-actions"><button class="btn btn-primary" data-prep-open="${i}">เปิดจัดสินค้า</button></div>
        </div>`).join(""))
      )}</div>`;
    window._prepareList = items;
    el.querySelectorAll("[data-prep-open]").forEach(b=>b.onclick=e=>{
      e.stopPropagation();
      openPrepareRequest(window._prepareList[Number(b.dataset.prepOpen)]);
    });
    el.querySelectorAll(".row-clickable[data-prep-idx]").forEach(row=>{
      row.onclick = e=>{
        if(e.target.closest("button")) return;
        openPrepareRequest(window._prepareList[Number(row.dataset.prepIdx)]);
      };
    });
    return;
  }

  if(!prepareRequest){
    prepareStep = 1;
    return renderPrepare(el);
  }

  const req = prepareRequest;
  const openLines = (req.lines||[]).filter(l=>!l.cancelled_at && Number(l.qty_open_prepare!=null?l.qty_open_prepare:(Number(l.qty_requested||0)-Number(l.qty_prepared||0)))>0);
  if(!openLines.length){
    prepareRequest = null;
    prepareStep = 1;
    return renderPrepare(el);
  }

  if(prepareStep === 2){
    const shipBranch = (req.from_branch||SITE).toUpperCase();
    const shipBranchLabel = branchLabel(shipBranch);
    const qtyDraft = req._qtyDraft||{};
    const shipAsDraft = req._shipAsDraft||{};
    const rows = openLines.map(ln=>{
      const remain = Number(ln.qty_requested||0)-Number(ln.qty_prepared||0);
      const qtyVal = qtyDraft[ln.line_id] != null ? qtyDraft[ln.line_id] : remain;
      const shipAsVal = shipAsDraft[ln.line_id] || "";
      return `<tr><td>${bcodeWithThumb(ln)}</td><td>${fmtDescr(ln)}</td><td class="num">${fmtBranchStock(ln, shipBranch)}</td><td class="num">${fmtQty(ln.qty_requested)}</td><td class="num">${fmtQty(ln.qty_prepared)}</td>
        <td class="num"><input class="qty-input prep-qty" type="number" min="0" max="${remain}" step="1" value="${escapeAttr(String(qtyVal))}"
          data-line="${ln.line_id}"/></td>
        <td><input class="text-input prep-ship-as" type="text" inputmode="numeric" autocomplete="off"
          placeholder="ว่าง=รหัสขอ" value="${escapeAttr(shipAsVal)}" data-line="${ln.line_id}"/></td></tr>`;
    }).join("");
    const cardRows = openLines.map(ln=>{
      const remain = Number(ln.qty_requested||0)-Number(ln.qty_prepared||0);
      const qtyVal = qtyDraft[ln.line_id] != null ? qtyDraft[ln.line_id] : remain;
      const shipAsVal = shipAsDraft[ln.line_id] || "";
      return `<div class="item-card">
        <div class="item-card-head">${bcodeWithThumb(ln)}</div>
        <div class="item-card-desc">${fmtDescr(ln)}</div>
        <div class="item-card-grid">
          <div class="item-field num"><span class="lbl">คงเหลือ ${shipBranchLabel}</span><span class="val">${fmtBranchStock(ln, shipBranch)}</span></div>
          <div class="item-field num"><span class="lbl">ขอ</span><span class="val">${fmtQty(ln.qty_requested)}</span></div>
          <div class="item-field num"><span class="lbl">จัดแล้ว</span><span class="val">${fmtQty(ln.qty_prepared)}</span></div>
        </div>
        <div class="item-card-actions" style="flex-wrap:wrap;gap:.5rem">
          <label class="meta">รหัสส่งแทน</label>
          <input class="text-input prep-ship-as" type="text" inputmode="numeric" autocomplete="off"
            placeholder="ว่าง=รหัสขอ" value="${escapeAttr(shipAsVal)}" data-line="${ln.line_id}"/>
          <label class="meta" style="margin-left:auto">จัดครั้งนี้</label>
          <input class="qty-input prep-qty" type="number" min="0" max="${remain}" step="1" value="${escapeAttr(String(qtyVal))}" data-line="${ln.line_id}"/>
        </div>
      </div>`;
    }).join("");
    el.innerHTML = `${prepareStepBar(2)}
      <div class="card">
        <p><strong>${req.short_id}</strong> · ${dirLabel(req.from_branch, req.to_branch)} · คงเหลือ ${shipBranchLabel} จาก PARTS9</p>
        <p class="meta">รหัสส่งแทน (ถ้ามี) — ถ้านอกกลุ่มทดแทน ระบบจะถามก่อนเพิ่ม catalog</p>
        ${prepareBillNoteHtml(req.from_branch, req.to_branch)}
        ${dualView(
          `<div class="table-wrap" style="margin-top:.75rem"><table><thead><tr><th>รหัส</th><th>รายละเอียด</th><th class="num">คงเหลือ ${shipBranchLabel}</th><th class="num">ขอ</th><th class="num">จัดแล้ว</th><th class="num">จัดครั้งนี้</th><th>รหัสส่งแทน</th></tr></thead><tbody>${rows}</tbody></table></div>`,
          itemCards(cardRows)
        )}
        ${shipBranch === "HQ" ? hqNoStockNoteHtml() : ""}
        <div class="row-actions">
          <button class="btn btn-ghost" onclick="setPrepareStep(1)">← เลือกคำขออื่น</button>
          <button class="btn btn-ghost" id="btnPrepPrint2" type="button">พิมพ์ใบจัด</button>
          <button class="btn btn-primary" id="btnPrepNext2">ถัดไป → ตรวจสอบ</button>
        </div>
      </div>`;
    bindSyncedQtyInputs(el, ".prep-qty");
    bindSyncedQtyInputs(el, ".prep-ship-as");
    el.querySelector("#btnPrepPrint2").onclick = ()=>printPrepareBill(req);
    el.querySelector("#btnPrepNext2").onclick = ()=>{
      const {qtyMap, any} = collectPositiveQtyMap(el, ".prep-qty", "line");
      if(!any){alert("ระบุจำนวนที่จัด");return;}
      req._qtyDraft = qtyMap;
      req._shipAsDraft = collectShipAsMap(el, ".prep-ship-as", "line", openLines);
      setPrepareStep(3);
    };
    return;
  }

  if(prepareStep === 3){
    const qtyMap = req._qtyDraft||{};
    const shipAsMap = req._shipAsDraft||{};
    const shipBranch = (req.from_branch||SITE).toUpperCase();
    const shipBranchLabel = branchLabel(shipBranch);
    const confirmRows = openLines.filter(ln=>Number(qtyMap[ln.line_id]||0)>0).map(ln=>`
      <tr><td>${bcodeWithThumb(ln)}${fmtShipAsConfirm(ln.line_id, shipAsMap)}</td><td>${fmtDescr(ln)}</td><td class="num">${fmtBranchStock(ln, shipBranch)}</td><td class="num">${fmtQty(ln.qty_requested)}</td><td class="num">${fmtQty(ln.qty_prepared)}</td><td class="num"><strong>${fmtQty(qtyMap[ln.line_id])}</strong></td></tr>
    `).join("");
    const confirmCards = openLines.filter(ln=>Number(qtyMap[ln.line_id]||0)>0).map(ln=>`<div class="item-card">
      <div class="item-card-head">${bcodeWithThumb(ln)}<strong class="num">${fmtQty(qtyMap[ln.line_id])}</strong></div>
      <div class="item-card-desc">${fmtDescr(ln)}${fmtShipAsConfirm(ln.line_id, shipAsMap)}</div>
      <div class="item-card-grid">
        <div class="item-field num"><span class="lbl">คงเหลือ ${shipBranchLabel}</span><span class="val">${fmtBranchStock(ln, shipBranch)}</span></div>
        <div class="item-field num"><span class="lbl">ขอ</span><span class="val">${fmtQty(ln.qty_requested)}</span></div>
        <div class="item-field num"><span class="lbl">จัดแล้ว</span><span class="val">${fmtQty(ln.qty_prepared)}</span></div>
        <div class="item-field num"><span class="lbl">จัดครั้งนี้</span><span class="val"><strong>${fmtQty(qtyMap[ln.line_id])}</strong></span></div>
      </div>
    </div>`).join("");
    el.innerHTML = `${prepareStepBar(3)}
      <div class="card">
        <p><strong>${req.short_id}</strong> · ${dirLabel(req.from_branch, req.to_branch)} · ตรวจก่อนยืนยัน (ออก${SHIP_BILL} TF)</p>
        ${prepareBillNoteHtml(req.from_branch, req.to_branch)}
        ${dualView(
          `<div class="table-wrap" style="margin-top:.75rem"><table><thead><tr><th>รหัส</th><th>รายละเอียด</th><th class="num">คงเหลือ ${shipBranchLabel}</th><th class="num">ขอ</th><th class="num">จัดแล้ว</th><th class="num">จัดครั้งนี้</th></tr></thead><tbody>${confirmRows}</tbody></table></div>`,
          itemCards(confirmCards)
        )}
        ${shipBranch === "HQ" ? hqNoStockNoteHtml() : ""}
        <div style="margin-top:.85rem">
          <p class="meta">ถ่ายรูปของที่จัดแล้ว เป็นหลักฐานว่าจัดถูกต้อง ก่อนออกใบ TF</p>
          <label class="btn btn-ghost" for="prepPhotoInput">ถ่ายรูปหรือเลือกรูป</label>
          <input id="prepPhotoInput" class="prep-photo-input" type="file" accept="image/*" capture="environment" multiple>
          <div id="prepPhotoPreview" class="evidence-row"></div>
        </div>
        <div class="row-actions">
          <button class="btn btn-ghost" onclick="setPrepareStep(2)">← แก้ไขจำนวน</button>
          <button class="btn btn-ghost" id="btnPrepPrint3" type="button">พิมพ์ใบจัด</button>
          <button class="btn btn-primary" id="btnConfirmPrepare">ยืนยันจัดส่ง (ออกใบ TF)</button>
        </div>
      </div>`;
    bindPreparePhotos(el, req);
    el.querySelector("#btnPrepPrint3").onclick = ()=>printPrepareBill(req);
    el.querySelector("#btnConfirmPrepare").onclick = async()=>{
      const files = req._evidenceFiles || [];
      try{
        if(files.length && !(req._photoIds && req._photoIds.length)){
          const uploaded = await uploadPreparePhotos(req.transfer_id, files);
          req._photoIds = uploaded.map(p=>p.photo_id).filter(Boolean);
        }
        if(files.length && !(req._photoIds && req._photoIds.length)) throw new Error("อัปโหลดรูปไม่สำเร็จ");
        const result = await submitPrepare(req, qtyMap, shipAsMap);
        const bill = result.ship_billno || result.tf_billno || "";
        showToast(bill ? ("จัดสินค้าแล้ว — ออกใบ "+bill) : "จัดสินค้าแล้ว");
        prepareRequest = null;
        prepareStep = 1;
        render();
      }catch(e){ if(e.message!=="ยกเลิก") alert(e.message); }
    };
  }
}

async function openPrepareRequest(summary){
  const detail = await api("/transfer/api/requests/"+summary.transfer_id+"/lines");
  const lines = (detail.items || detail.lines || []).filter(l=>!l.cancelled_at && Number(l.qty_open_prepare!=null?l.qty_open_prepare:(Number(l.qty_requested||0)-Number(l.qty_prepared||0)))>0);
  if(!lines.length){alert("ไม่มีรายการที่ต้องจัด");return;}
  prepareRequest = {
    transfer_id: summary.transfer_id,
    short_id: detail.short_id || summary.short_id,
    from_branch: detail.from_branch || summary.from_branch,
    to_branch: detail.to_branch || summary.to_branch,
    lines,
  };
  setPrepareStep(2);
}

function isStatusDoneRow(r){
  return r.status==="received" || r.status==="complete";
}
function dateOnly(iso){
  return (iso||"").slice(0,10) || "—";
}
function sortDoneByReceived(items){
  return items.slice().sort((a,b)=>{
    const ar = a.last_received_at || "";
    const br = b.last_received_at || "";
    if(ar !== br) return br.localeCompare(ar); // newest receive first; empty last
    const aq = a.requested_at || a.created_at || "";
    const bq = b.requested_at || b.created_at || "";
    return bq.localeCompare(aq);
  });
}
/** Match TRF bill by short_id (incl. compact TRF-xxx), direction, or status. */
function statusMatchesSearch(r, query){
  const q = String(query||"").trim().toLowerCase();
  if(!q) return true;
  const qCompact = q.replace(/[\s\-_]/g,"");
  const shortId = String(r.short_id||"").toLowerCase();
  const shortCompact = shortId.replace(/[\s\-_]/g,"");
  const tid = String(r.transfer_id||"").toLowerCase();
  const dir = dirLabel(r.from_branch, r.to_branch).toLowerCase();
  const status = String(r.status||"").toLowerCase();
  const shipBills = (r.ship_billnos || []).map(b=>String(b||"").toLowerCase());
  const recvBills = (r.receive_billnos || []).map(b=>String(b||"").toLowerCase());
  return shortId.includes(q)
    || (qCompact.length > 0 && shortCompact.includes(qCompact))
    || tid.includes(q)
    || dir.includes(q)
    || status.includes(q)
    || shipBills.some(b=>b.includes(q))
    || recvBills.some(b=>b.includes(q));
}
async function renderStatus(el, {reuseItems=false}={}){
  const isDone = statusFilter === "done";
  const scope = isDone ? "done" : "active";
  let items;
  if(reuseItems && statusItemsCache && statusItemsScope === scope){
    items = statusItemsCache.slice();
  } else {
    const data = await api("/transfer/api/requests?scope="+scope);
    items = data.items||[];
    statusItemsCache = items.slice();
    statusItemsScope = scope;
  }
  if(isDone) items = sortDoneByReceived(items.filter(isStatusDoneRow));
  else items = items.filter(r=>!isStatusDoneRow(r)&&r.status!=="cancelled");
  let drafts = isDone ? [] : items.filter(r=>r.status==="draft");
  let active = isDone ? items : items.filter(r=>r.status!=="draft");
  const totalBeforeSearch = drafts.length + active.length;
  const q = (statusSearch||"").trim();
  if(q){
    drafts = drafts.filter(r=>statusMatchesSearch(r, q));
    active = active.filter(r=>statusMatchesSearch(r, q));
  }
  el.innerHTML = `
    <div class="status-tabs">
      <button class="status-tab ${statusFilter==="active"?"on":""}" data-sf="active">กำลังดำเนินการ</button>
      <button class="status-tab ${statusFilter==="done"?"on":""}" data-sf="done">เสร็จสิ้น</button>
    </div>
    <div class="card" style="margin-top:.75rem;padding:.75rem 1rem">
      <div class="search-bar" style="margin:0">
        <input id="statusSearch" class="text-input" type="search" placeholder="ค้นหาบิล TRF / TF (เลขที่ / ทิศทาง / สถานะ)" value="${escText(statusSearch)}" autocomplete="off" spellcheck="false"/>
      </div>
      <p id="statusSearchMeta" class="meta" style="margin:.5rem 0 0"${(q && (drafts.length + active.length)) ? "" : " hidden"}>${
        (q && (drafts.length + active.length))
          ? `แสดง ${drafts.length + active.length} จาก ${totalBeforeSearch} บิล`
          : ""
      }</p>
    </div>`;
  if(drafts.length){
    const draftTableRows = drafts.map(r=>`<tr class="row-clickable" data-detail="${r.transfer_id}">
      <td><code>${r.short_id}</code></td>
      <td class="dir">${dirLabel(r.from_branch,r.to_branch)}</td>
      <td class="num">${r.line_count||0}</td>
      <td>${dateOnly(r.created_at)}</td>
      <td class="row-actions" style="margin:0">
        <button class="btn btn-ghost" data-detail-btn="${r.transfer_id}">ดู</button>
        <button class="btn btn-ghost" data-edit="${r.transfer_id}">แก้ไข</button>
        <button class="btn btn-ghost" data-del-draft="${r.transfer_id}">ลบ</button>
      </td>
    </tr>`).join("");
    const draftCardRows = drafts.map(r=>`<div class="item-card row-clickable" data-detail="${r.transfer_id}">
      <div class="item-card-head"><code>${r.short_id}</code><span class="dir">${dirLabel(r.from_branch,r.to_branch)}</span></div>
      <div class="item-card-grid">
        <div class="item-field num"><span class="lbl">รายการ</span><span class="val">${r.line_count||0}</span></div>
        <div class="item-field"><span class="lbl">วันที่</span><span class="val">${dateOnly(r.created_at)}</span></div>
      </div>
      <div class="item-card-actions">
        <button class="btn btn-ghost" data-detail-btn="${r.transfer_id}">ดู</button>
        <button class="btn btn-ghost" data-edit="${r.transfer_id}">แก้ไข</button>
        <button class="btn btn-ghost" data-del-draft="${r.transfer_id}">ลบ</button>
      </div>
    </div>`).join("");
    el.innerHTML += `<div class="card"><strong>ร่าง (${drafts.length})</strong>
      <p class="meta">ยังไม่ส่งคำขอ — แก้ไขหรือลบได้</p>
      ${dualView(
        `<div class="table-wrap" style="margin-top:.5rem"><table><thead><tr><th>เลขที่</th><th>ทิศทาง</th><th class="num">รายการ</th><th>วันที่</th><th></th></tr></thead><tbody>${draftTableRows}</tbody></table></div>`,
        itemCards(draftCardRows)
      )}</div>`;
  }
  if(!active.length && !drafts.length){
    el.innerHTML += `<div class="card"><div class="empty">${q ? `ไม่พบบิลที่ตรงกับ "${escText(q)}"` : "ไม่มีรายการ"}</div></div>`;
  } else if(active.length){
    const dateHeads = isDone
      ? `<th>วันขอ</th><th>วันรับ</th>`
      : `<th>วันที่</th>`;
    const activeTableRows = active.map(r=>{
      const canCancel = canCancelRequest(r.status, r.to_branch, !!r.has_shipments);
      const dateCells = isDone
        ? `<td>${dateOnly(r.requested_at||r.created_at)}</td><td>${dateOnly(r.last_received_at)}</td>`
        : `<td>${dateOnly(r.requested_at||r.created_at)}</td>`;
      const recvBills = (r.receive_billnos || []).filter(Boolean);
      const shipBills = (r.ship_billnos || []).filter(Boolean);
      const poCell = `<div>เลข PO: <code>${escText(r.short_id)}</code></div>`;
      const shipCell = shipBills.length
        ? `<div class="meta">ใบ TF: ${shipBills.map(b=>"<code>"+escText(b)+"</code>").join(", ")}</div>`
        : "";
      const recvCell = recvBills.length
        ? `<div class="meta">บิลรับเข้า: ${recvBills.map(b=>{
            const href = `/parts9/?q=${encodeURIComponent(b)}`;
            return `<a href="${escapeAttr(href)}" target="_blank" rel="noopener"><code>${escText(b)}</code></a>`;
          }).join(", ")}</div>`
        : "";
      return `<tr class="row-clickable" data-detail="${r.transfer_id}">
        <td>${poCell}${shipCell}${recvCell}</td><td class="dir">${dirLabel(r.from_branch,r.to_branch)}</td>
        <td>${badge(r.status,r.from_branch)}</td>
        <td>${pipeline(r.status)}</td>
        ${dateCells}
        <td class="row-actions" style="margin:0">
          <button class="btn btn-ghost" data-detail-btn="${r.transfer_id}">ดู</button>
          <button class="btn btn-ghost" data-print="${r.transfer_id}">พิมพ์</button>
          ${r.has_received ? `<button class="btn btn-ghost" data-stickers="${r.transfer_id}">บาร์โค้ด</button>` : ""}
          ${canCancel ? `<button class="btn btn-ghost" data-cancel="${r.transfer_id}">ยกเลิก</button>` : ""}
        </td>
      </tr>`;
    }).join("");
    const activeCardRows = active.map(r=>{
      const canCancel = canCancelRequest(r.status, r.to_branch, !!r.has_shipments);
      const dateFields = isDone
        ? `<div class="item-field"><span class="lbl">วันขอ</span><span class="val">${dateOnly(r.requested_at||r.created_at)}</span></div>
           <div class="item-field"><span class="lbl">วันรับ</span><span class="val">${dateOnly(r.last_received_at)}</span></div>`
        : `<div class="item-field"><span class="lbl">วันที่</span><span class="val">${dateOnly(r.requested_at||r.created_at)}</span></div>`;
      const recvBills = (r.receive_billnos || []).filter(Boolean);
      const poMeta = `<div class="meta">เลข PO: <code>${escText(r.short_id)}</code></div>`;
      const shipBills = (r.ship_billnos || []).filter(Boolean);
      const shipMeta = shipBills.length
        ? `<div class="meta">ใบ TF: ${shipBills.map(b=>"<code>"+escText(b)+"</code>").join(", ")}</div>`
        : "";
      const recvMeta = recvBills.length
        ? `<div class="meta">บิลรับเข้า: ${recvBills.map(b=>{
            const href = `/parts9/?q=${encodeURIComponent(b)}`;
            return `<a href="${escapeAttr(href)}" target="_blank" rel="noopener"><code>${escText(b)}</code></a>`;
          }).join(", ")}</div>`
        : "";
      return `<div class="item-card row-clickable" data-detail="${r.transfer_id}">
        <div class="item-card-head"><code>${r.short_id}</code>${badge(r.status,r.from_branch)}</div>
        ${poMeta}${shipMeta}${recvMeta}
        <div class="item-card-grid">
          <div class="item-field"><span class="lbl">ทิศทาง</span><span class="val dir">${dirLabel(r.from_branch,r.to_branch)}</span></div>
          ${dateFields}
        </div>
        ${pipeline(r.status)}
        <div class="item-card-actions">
          <button class="btn btn-ghost" data-detail-btn="${r.transfer_id}">ดู</button>
          <button class="btn btn-ghost" data-print="${r.transfer_id}">พิมพ์</button>
          ${r.has_received ? `<button class="btn btn-ghost" data-stickers="${r.transfer_id}">บาร์โค้ด</button>` : ""}
          ${canCancel ? `<button class="btn btn-ghost" data-cancel="${r.transfer_id}">ยกเลิก</button>` : ""}
        </div>
      </div>`;
    }).join("");
    el.innerHTML += `<div class="card">${dualView(
      `<div class="table-wrap"><table><thead><tr><th>เลขที่</th><th>ทิศทาง</th><th>สถานะ</th><th>ความคืบหน้า</th>${dateHeads}<th></th></tr></thead><tbody>${activeTableRows}</tbody></table></div>`,
      itemCards(activeCardRows)
    )}</div>`;
  }
  el.querySelectorAll("[data-sf]").forEach(b=>b.onclick=()=>{statusFilter=b.dataset.sf; statusItemsCache=null; statusItemsScope=null; renderStatus(el);});
  const searchEl = el.querySelector("#statusSearch");
  if(searchEl){
    const rerender = ()=>{
      const caret = searchEl.selectionStart;
      return withScrollPreserved(()=>renderStatus(el,{reuseItems:true}).then(()=>{
        if(view !== "status") return;
        const again = el.querySelector("#statusSearch");
        if(again){
          again.focus();
          if(typeof caret === "number"){
            try{ again.setSelectionRange(caret, caret); }catch(_){}
          }
        }
      }));
    };
    searchEl.oninput = ()=>{
      statusSearch = searchEl.value;
      clearStatusSearchTimer();
      statusSearchTimer = setTimeout(()=>{
        statusSearchTimer = null;
        if(view !== "status") return;
        rerender();
      }, 280);
    };
    searchEl.onkeydown = e=>{
      if(e.key==="Escape"){
        e.preventDefault();
        clearStatusSearchTimer();
        statusSearch = "";
        searchEl.value = "";
        if(view === "status") rerender();
      } else if(e.key==="Enter"){
        e.preventDefault();
        clearStatusSearchTimer();
        statusSearch = searchEl.value;
        if(view === "status") rerender();
      }
    };
  }
  el.querySelectorAll("[data-detail-btn]").forEach(b=>b.onclick=e=>{e.stopPropagation(); openRequestDetail(b.dataset.detailBtn);});
  bindDetailRows(el);
  el.querySelectorAll("[data-edit]").forEach(b=>b.onclick=()=>editDraft(b.dataset.edit));
  el.querySelectorAll("[data-del-draft]").forEach(b=>b.onclick=()=>deleteDraft(b.dataset.delDraft));
  el.querySelectorAll("[data-cancel]").forEach(b=>b.onclick=e=>{e.stopPropagation(); cancelRequest(b.dataset.cancel);});
  el.querySelectorAll("[data-print]").forEach(b=>b.onclick=async e=>{
    e.stopPropagation();
    try{
      const detail = await api("/transfer/api/requests/"+b.dataset.print+"/lines");
      printRequestBill(detail);
    }catch(err){ alert(err.message||"พิมพ์ไม่สำเร็จ"); }
  });
  el.querySelectorAll("[data-stickers]").forEach(b=>b.onclick=async e=>{
    e.stopPropagation();
    try{ await openStickerPrintFromTransfer(b.dataset.stickers, {selectAll:false}); }
    catch(err){ alert(err.message||"เปิดพิมพ์บาร์โค้ดไม่สำเร็จ"); }
  });
}

async function render(){
  if(view !== "status") clearStatusSearchTimer();
  updateHeader();
  document.body.classList.remove("request-picking");
  const el = $("content");
  try{
    if(view==="home") await renderHome(el);
    else if(view==="request") await renderRequest(el);
    else if(view==="prepare") await renderPrepare(el);
    else if(view==="receive") await renderReceive(el);
    else if(view==="status") await renderStatus(el);
    else if(view==="stickers"){
      if(!receivePrintJob || !(receivePrintJob.lines||[]).length){
        view = stickerReturnView || "status";
        receivePrintJob = null;
        return render();
      }
      renderStickerComposer(el, receivePrintJob);
    }
    if(view !== "home") refreshNavCounts();
  }catch(e){el.innerHTML='<div class="card empty">'+String(e.message||e)+'</div>';}
}

$("btnBack").onclick = ()=> view==="stickers" ? leaveStickerPrint() : goHome();
document.querySelectorAll("#topNav [data-nav]").forEach(btn=>{
  btn.onclick = ()=>{
    const target = btn.dataset.nav;
    if(!target) return;
    if(target === "request") editingDraftId = null;
    if(target === view){
      if(target === "request" && requestStep !== 2){ requestStep = 2; suggestPick = {}; render(); }
      else if(target === "prepare" && prepareStep !== 1){ prepareStep = 1; prepareRequest = null; render(); }
      else if(target === "receive" && receiveStep !== 1){ receiveStep = 1; receiveShipment = null; render(); }
      return;
    }
    goView(target);
  };
});
refreshNavCounts();
render();
</script>
</body>
</html>"""
