from __future__ import annotations

import html as html_lib
import json

APP = "kcw-hq-po"
SESSION_COOKIE = "kcw_hq_po"


def page(*, user_name: str = "", stamp_enabled: bool = False, is_admin: bool = False) -> str:
    who = (user_name or "operator").strip()
    return (
        _HTML.replace("__USER_JSON__", json.dumps(who, ensure_ascii=False))
        .replace("__USER__", html_lib.escape(who))
        .replace("__STAMP__", "true" if stamp_enabled else "false")
        .replace("__IS_ADMIN__", "true" if is_admin else "false")
    )


_HTML = r"""<!doctype html>
<html lang="th">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"/>
<meta name="color-scheme" content="light"/>
<title>สั่งซื้อ HQ</title>
<link href="https://fonts.googleapis.com/css2?family=Prompt:wght@400;500;600;700&display=swap" rel="stylesheet" media="print" onload="this.media='all'"/>
<style>
:root{
  /* Classic Blue theme: primary #365D96, soft #DCE6F3, background #F1F5FA */
  --header:#365D96;--blue:#365D96;--blue-deep:#365D96;--blue-soft:#DCE6F3;--blue-wash:#F1F5FA;
  --zebra:#F1F5FA;--focus:#8FA9CC;
  --line:#CCD8E8;--muted:#5B6B80;--text:#16233A;--bg:#F1F5FA;--card:#FFFFFF;
  --warn:#9a3412;--warn-bg:#fff7ed;--ok:#166534;--ok-bg:#dcfce7;--wait:#9a3412;--wait-bg:#ffedd5;
}
*{box-sizing:border-box}
html,body{margin:0;min-height:100%}
body{font-family:Prompt,"Noto Sans Thai",system-ui,sans-serif;background:var(--bg);color:var(--text);-webkit-tap-highlight-color:transparent}
button,input{font-family:inherit;touch-action:manipulation}
header{position:sticky;top:0;z-index:8;background:var(--header);color:#fff;padding:max(14px,env(safe-area-inset-top)) 14px 12px;box-shadow:0 1px 3px rgba(22,35,58,.25)}
header h1{margin:0;font-size:18px;font-weight:650;letter-spacing:-.01em}
header p{margin:2px 0 10px;font-size:13px;opacity:.9}
.tabs{display:flex;gap:8px}
.tabs button{flex:1;min-height:40px;border:1px solid rgba(255,255,255,.45);background:transparent;color:#fff;border-radius:999px;padding:8px 12px;font-size:14px;font-weight:600}
.tabs button.on{background:#fff;color:var(--header);border-color:#fff}
main{padding:12px 12px calc(20px + env(safe-area-inset-bottom));max-width:1280px;margin:0 auto}
body.has-dock main{padding-bottom:calc(92px + env(safe-area-inset-bottom))}
.note{background:var(--warn-bg);color:var(--warn);border-radius:12px;padding:10px 12px;font-size:13px;line-height:1.45;margin-bottom:12px}
.toolbar{display:flex;flex-direction:column;gap:8px;margin-bottom:12px;align-items:stretch}
.toggle{display:flex;gap:6px;background:#fff;border:1px solid var(--line);border-radius:12px;padding:4px;width:100%}
.toggle button{flex:1;min-height:38px;border:0;background:transparent;border-radius:9px;padding:7px 8px;font-size:13px;color:var(--muted);font-weight:600}
.toggle button.on{background:var(--blue);color:#fff}
.bar{display:flex;gap:8px;width:100%;align-items:stretch}
.bar input[type=search]{flex:1;width:auto;min-width:0}
#addProduct,#auditSearch,#trackSearch{flex:none;min-height:44px;border:0;border-radius:12px;background:var(--blue);color:#fff;font-weight:700;padding:8px 12px;font-size:14px}
.track-toolbar{gap:6px;margin-bottom:8px}
.track-search-row{display:flex;gap:8px;width:100%;align-items:stretch}
.track-search-row input[type=search]{flex:1;min-width:0;width:auto}
#trackFilterBtn{flex:none;min-height:44px;border:1px solid var(--line);border-radius:12px;background:#fff;color:var(--blue-deep);font-weight:700;padding:8px 12px;font-size:14px;white-space:nowrap}
#trackFilterBtn[aria-expanded="true"],#trackFilterBtn.has-filters{border-color:var(--blue);background:var(--blue-soft)}
#trackFilterBtn .n{display:inline-block;margin-left:4px;min-width:18px;height:18px;line-height:18px;border-radius:999px;background:var(--blue);color:#fff;font-size:11px;font-weight:700;padding:0 5px;vertical-align:middle}
.track-filter-panel{width:100%;padding:10px;border:1px solid var(--line);border-radius:12px;background:#fff}
.track-filter-panel label,.track-custom-dates label{display:flex;flex-direction:column;gap:4px;font-size:12px;font-weight:650;color:var(--muted)}
.track-filter-panel input,.track-custom-dates input{min-height:40px;border:1px solid var(--line);border-radius:10px;padding:8px 10px;font-size:14px;background:#fff;color:var(--text)}
.track-custom-dates{display:grid;grid-template-columns:1fr 1fr;gap:8px;width:100%}
.track-active{display:flex;flex-wrap:wrap;gap:6px;width:100%;min-height:0}
.track-active[hidden]{display:none}
.track-active .chip{display:inline-flex;align-items:center;gap:4px;min-height:28px;border:1px solid var(--line);border-radius:999px;padding:3px 10px;background:#fff;color:var(--muted);font-size:12px;font-weight:650;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.track-range{display:flex;flex-wrap:wrap;gap:6px;width:100%}
.track-range button{min-height:34px;border:1px solid var(--line);background:#fff;border-radius:999px;padding:5px 10px;font-size:12px;font-weight:650;color:var(--muted)}
.track-range button.on{border-color:var(--blue);background:var(--blue);color:#fff}
.track-warn{margin:0 0 8px;padding:10px 12px;border-radius:12px;background:#FEF3C7;color:#92400E;font-size:13px;font-weight:650;line-height:1.35}
.track-status{display:flex;flex-wrap:wrap;gap:6px;width:100%}
.track-status button{min-height:34px;border:1px solid var(--line);background:#fff;border-radius:999px;padding:5px 10px;font-size:12px;font-weight:650;color:var(--muted)}
.track-status button.on{border-color:var(--blue);background:var(--blue);color:#fff}
.track-status button.st-wait{border-color:#fdba74;color:var(--wait);background:var(--wait-bg)}
.track-status button.st-wait.on{border-color:var(--wait);background:var(--wait);color:#fff}
.track-status button.st-open{border-color:#fcd34d;color:#92400E;background:#FEF3C7}
.track-status button.st-open.on{border-color:#92400E;background:#92400E;color:#fff}
.track-status button.st-partial{border-color:#93c5fd;color:#1E40AF;background:#DBEAFE}
.track-status button.st-partial.on{border-color:#1E40AF;background:#1E40AF;color:#fff}
.track-status button.st-received{border-color:#86efac;color:var(--ok);background:var(--ok-bg)}
.track-status button.st-received.on{border-color:var(--ok);background:var(--ok);color:#fff}
.track-status button.st-closed{border-color:#d1d5db;color:#374151;background:#E5E7EB}
.track-status button.st-closed.on{border-color:#374151;background:#374151;color:#fff}
.track-status button.st-canceled,.track-status button.st-dismissed{border-color:#fca5a5;color:#991B1B;background:#FEE2E2}
.track-status button.st-canceled.on,.track-status button.st-dismissed.on{border-color:#991B1B;background:#991B1B;color:#fff}
.track-status button.st-unknown{border-color:#e5e7eb;color:#6B7280;background:#F3F4F6}
.track-status button.st-unknown.on{border-color:#6B7280;background:#6B7280;color:#fff}
.track-pager{display:flex;flex-wrap:wrap;gap:8px;align-items:center;justify-content:space-between;padding:10px 12px;border-top:1px solid var(--line);background:#fff}
.track-pager .info{font-size:12px;font-weight:650;color:var(--muted)}
.track-pager .btns{display:flex;flex-wrap:wrap;gap:4px}
.track-pager .btns button{min-height:34px;min-width:34px;border:1px solid var(--line);background:#fff;border-radius:8px;padding:4px 8px;font-size:12px;font-weight:650;color:var(--blue-deep)}
.track-pager .btns button.on{background:var(--blue);color:#fff;border-color:var(--blue)}
.track-pager .btns button:disabled{opacity:.45}
.track-pager select{min-height:34px;border:1px solid var(--line);border-radius:8px;padding:4px 8px;font-size:12px;font-weight:650;background:#fff;color:var(--text)}
.track-row{padding:12px;border-top:1px solid var(--line);cursor:pointer}
.track-row:first-child{border-top:0}
.track-row:active,.track-row:hover{background:var(--blue-soft)}
.track-row .top{display:flex;justify-content:space-between;gap:8px;align-items:flex-start}
.track-row .code{font-weight:700;color:var(--blue-deep);overflow-wrap:anywhere}
.track-row .meta{color:var(--muted);font-size:12px;margin-top:2px;line-height:1.35;overflow-wrap:anywhere}
.track-row .qtyline{margin-top:6px;font-size:13px;font-weight:650;color:var(--text);overflow-wrap:anywhere}
.orig-po-list{display:flex;flex-direction:column;gap:8px;margin:0 0 10px}
.orig-po-card{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:8px;padding:12px;border:1px solid var(--line);border-radius:12px;background:#fff}
.orig-po-card .title{font-weight:700;color:var(--blue-deep);overflow-wrap:anywhere}
.orig-po-card .meta{color:var(--muted);font-size:12px;margin-top:2px}
.orig-po-btn,.track-orig{min-height:40px;border:0;border-radius:10px;background:var(--blue);color:#fff;font-weight:700;font-size:13px;padding:8px 12px}
.track-orig{margin-top:8px}
#origPo{position:fixed;inset:0;z-index:22;background:rgba(15,23,42,.45);display:flex;align-items:flex-end;justify-content:center}
#origPo[hidden]{display:none}
.orig-po-sheet{background:#fff;width:min(720px,100%);max-height:86vh;overflow:auto;border-radius:16px 16px 0 0;padding:14px 14px calc(16px + env(safe-area-inset-bottom))}
.orig-po-sheet h2{margin:0;font-size:16px}
.orig-po-sheet .note{margin:8px 0 12px;color:var(--muted);font-size:13px;line-height:1.4}
.orig-po-actions{display:flex;flex-wrap:wrap;gap:8px}
.orig-po-actions button{flex:1;min-width:120px;min-height:46px;border-radius:12px;font-weight:700;font-size:15px}
.orig-po-actions .primary{border:0;background:var(--blue);color:#fff}
.orig-po-actions .ghost{border:1px solid var(--line);background:#fff;color:var(--blue-deep)}
.badge.open{background:#FEF3C7;color:#92400E}
.badge.partial{background:#DBEAFE;color:#1E40AF}
.badge.received{background:var(--ok-bg);color:var(--ok)}
.badge.closed{background:#E5E7EB;color:#374151}
.badge.canceled,.badge.dismissed{background:#FEE2E2;color:#991B1B}
.badge.unknown{background:#F3F4F6;color:#6B7280}
.timeline{padding:4px 0 8px}
.timeline .ev{position:relative;padding:10px 12px 10px 28px;border-top:1px solid var(--line)}
.timeline .ev:first-child{border-top:0}
.timeline .ev::before{content:"";position:absolute;left:12px;top:16px;width:8px;height:8px;border-radius:50%;background:var(--blue)}
.timeline .ev .when{font-size:12px;color:var(--muted);font-weight:650}
.timeline .ev .label{font-weight:700;color:var(--blue-deep);margin-top:2px}
.timeline .ev .detail{font-size:13px;margin-top:2px;line-height:1.35;overflow-wrap:anywhere}
.audit-box{margin-top:12px}
.audit-row{padding:12px;border-top:1px solid var(--line)}
.audit-row:first-child{border-top:0}
.audit-row .who{font-weight:700;color:var(--blue-deep)}
.audit-row .meta{color:var(--muted);font-size:12px;margin-top:2px}
.audit-row .diff{margin-top:6px;font-size:13px;line-height:1.4;overflow-wrap:anywhere}
@media (max-width:560px){
  .track-search-row{flex-wrap:wrap}
  .track-search-row input[type=search]{flex:1 1 calc(100% - 96px)}
  #trackFilterBtn{flex:0 0 auto}
  #trackSearch{flex:1 1 100%}
  .track-custom-dates{grid-template-columns:1fr}
}
.search-status{display:flex;align-items:center;gap:8px;margin:0;color:var(--blue-deep);font-size:13px;font-weight:650}
.search-status[hidden]{display:none}
.today{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px;margin:0 0 12px}
.today .cell{background:#fff;border:1px solid var(--line);border-radius:12px;padding:10px 12px}
.today .l{color:var(--muted);font-size:12px;font-weight:650}
.today .v{margin-top:2px;font-size:18px;font-weight:700;color:var(--blue-deep);line-height:1.3;overflow-wrap:anywhere}
.today .note{grid-column:1 / -1}
input[type=search]{width:100%;min-height:44px;border:1px solid var(--line);border-radius:12px;padding:10px 12px;font-size:16px;background:#fff;color:var(--text)}
input[type=search]:focus{outline:2px solid var(--focus);border-color:var(--blue)}
.count{font-size:12px;color:var(--muted);padding:0 2px}
.card{background:var(--card);border:1px solid var(--line);border-radius:14px;margin-bottom:10px;overflow:hidden;box-shadow:0 1px 2px rgba(15,23,42,.04)}
.card h2{margin:0;padding:12px;font-size:15px;background:var(--blue-soft);color:var(--blue-deep);display:flex;justify-content:space-between;gap:8px;align-items:flex-start;line-height:1.35}
.card h2 .title{min-width:0;overflow-wrap:anywhere}
.card h2 .count{flex:none;margin-top:2px}
.select-all{display:flex;align-items:center;gap:8px;min-height:44px;padding:10px 12px;border-top:1px solid var(--line);background:#fff;font-size:14px;font-weight:650;color:var(--blue-deep)}
.select-all input{margin:0;flex:none}
.lines-table{width:100%;border-top:1px solid var(--line);overflow-x:auto;-webkit-overflow-scrolling:touch}
.lines-head,.line{
  --line-cols:minmax(180px,2.6fr) minmax(96px,1fr) minmax(88px,0.95fr) minmax(132px,1.1fr) minmax(104px,auto);
  display:grid;grid-template-columns:28px var(--line-cols);gap:8px;padding:8px 10px;align-items:start;
}
.lines-table.mode-hold,.lines-table.mode-order{
  --line-cols:minmax(200px,2.7fr) minmax(160px,1.55fr) minmax(100px,0.9fr) minmax(112px,auto);
}
.lines-head{background:var(--blue-soft);border-bottom:1px solid var(--line);color:var(--blue-deep);font-size:11px;font-weight:700;line-height:1.3}
.lines-table.mode-product .lines-head,.lines-table.mode-hold .lines-head,.lines-table.mode-order .lines-head,.line.plain{grid-template-columns:var(--line-cols)}
.line{border-top:1px solid var(--line)}
.line + .line{border-top:1px solid var(--line)}
.lines-table .line:nth-child(odd){background:var(--zebra)}
.col-check{padding-top:2px}
.col-product,.col-company,.col-stock,.col-qty,.col-acts{min-width:0}
.col-company{font-weight:650}
.col-company .vendor-short{color:var(--blue-deep);font-size:13px;font-weight:700;margin:0;line-height:1.3}
.col-company .line-rec,.col-company .flag,.col-company .meta{display:block}
.col-company .flag[hidden],.col-company .flag:empty{display:none}
.col-company .line-rec + .flag,.col-company .flag + .flag,.col-company .meta + .meta,.col-company .vendor-short + .line-rec,.col-company .vendor-short + .flag,.col-company .vendor-short + .meta{margin-top:3px}
.col-qty{text-align:right}
.col-qty .unit-pick{justify-content:flex-end;flex-wrap:nowrap}
.col-qty .qty-edit{width:100%}
.col-qty .recs{margin-top:4px;justify-content:flex-end}
.col-acts .line-actions{margin-top:0;justify-content:flex-end;flex-direction:column;align-items:stretch}
.col-acts .manage{width:100%}
.col-acts .manage > summary,.col-acts .peer-btn{width:100%;justify-content:center}
.col-extra{grid-column:1 / -1;min-width:0}
.col-extra:not(:has(.peers:not([hidden]))){display:none}
.product-main{display:flex;gap:8px;align-items:flex-start;min-width:0}
.product-text{min-width:0;flex:1}
.line .code{font-weight:600;font-size:13px;line-height:1.3;overflow-wrap:anywhere}
.sku{display:inline-block;background:var(--blue-soft);color:var(--blue-deep);border-radius:6px;padding:0 6px;font-size:12px;font-weight:700;margin-right:4px;vertical-align:1px}
.copy-btn{display:inline-flex;align-items:center;justify-content:center;width:20px;height:20px;padding:0;margin:0 4px 0 -2px;border:0;border-radius:5px;background:transparent;color:var(--blue-deep);cursor:pointer;vertical-align:-3px;touch-action:manipulation;-webkit-tap-highlight-color:transparent}
.copy-btn:hover,.copy-btn:active{background:var(--blue-soft)}
.copy-btn svg{width:13px;height:13px;pointer-events:none}
#copyToast{position:fixed;left:50%;bottom:calc(84px + env(safe-area-inset-bottom));transform:translateX(-50%);z-index:70;background:rgba(15,23,42,.9);color:#fff;border-radius:999px;padding:8px 16px;font-size:13px;font-weight:600;pointer-events:none;max-width:90vw}
#shareCopyBox{position:fixed;inset:0;z-index:65;background:rgba(15,23,42,.45);display:flex;align-items:flex-end;justify-content:center}
#shareCopyBox[hidden]{display:none}
.share-copy-card{background:#fff;width:min(720px,100%);max-height:86vh;overflow:auto;border-radius:16px 16px 0 0;padding:14px 14px calc(16px + env(safe-area-inset-bottom))}
.share-copy-card h2{margin:0;font-size:16px}
.share-copy-card .share-copy-note{margin:8px 0 10px;color:var(--muted);font-size:13px;line-height:1.4}
.share-copy-card textarea{width:100%;min-height:160px;resize:vertical;border:1px solid var(--line);border-radius:12px;padding:10px 12px;font:13px/1.45 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;color:var(--text);background:#fff;box-sizing:border-box}
.share-copy-actions{display:flex;gap:8px;margin-top:12px}
.share-copy-actions button{flex:1;min-height:46px;border-radius:12px;font-weight:700;font-size:15px}
.share-copy-actions .primary{border:0;background:var(--blue);color:#fff}
.share-copy-actions .ghost{border:1px solid var(--line);background:#fff;color:var(--blue-deep)}
.line .meta{color:var(--muted);font-size:12px;margin-top:1px;line-height:1.3;overflow-wrap:anywhere}
.col-stock .meta{margin-top:0}
.col-stock .meta + .meta,.stock-pair + .meta{margin-top:2px}
.stock-pair{display:grid;gap:1px;font-size:12px;font-weight:700;color:var(--blue-deep);font-variant-numeric:tabular-nums;line-height:1.25}
.stock-pair > div{overflow-wrap:anywhere}
.stock-pair .lbl{color:var(--muted);font-weight:650;margin-right:4px}
.stock-pair .loc{color:#64748B;font-size:11px;font-weight:400;margin-left:4px}
.stock-row{display:flex;flex-wrap:wrap;align-items:center;gap:2px 6px}
.low-edit{display:inline-flex;align-items:center;gap:4px;color:var(--muted);font-size:12px;font-weight:650}
.low-in{width:64px;min-height:32px;font-size:14px;padding:4px 6px}
.manage-menu .low-edit-wrap{display:flex;flex-direction:column;gap:4px;width:100%;box-sizing:border-box;padding:6px 8px;border:1px solid var(--line);border-radius:8px;background:#fff}
.manage-menu .low-edit-wrap .meta{margin:0;color:var(--muted)}
.manage-menu .low-edit{width:100%;justify-content:space-between;box-sizing:border-box;color:var(--blue-deep)}
.manage-menu .low-in{width:72px;min-height:34px}
.catalog-low{display:flex;flex-direction:column;align-items:flex-end;gap:4px;margin-top:6px}
.catalog-retire{display:flex;align-items:flex-start;gap:6px;margin-top:8px;font-size:12px;font-weight:650;color:var(--text);text-align:left;line-height:1.35}
.catalog-retire input{margin-top:2px;flex:none}
.thumb-btn{padding:0;border:0;background:transparent;border-radius:8px;flex:none;cursor:zoom-in;line-height:0}
.thumb{width:40px;height:40px;object-fit:cover;border-radius:8px;background:#e2e8f0;display:block}
.thumb-empty{display:none}
.line-rec{display:inline-block;margin-top:2px;border-radius:8px;padding:2px 6px;font-size:11px;font-weight:700;line-height:1.3;background:var(--blue-wash);color:var(--blue-deep)}
.line-rec.ok{background:var(--ok-bg);color:var(--ok)}
.line-rec.warn{background:var(--warn-bg);color:var(--warn)}
.line-rec.bad{background:#fee2e2;color:#991b1b}
#photo{position:fixed;inset:0;z-index:60;background:rgba(15,23,42,.78);display:flex;align-items:center;justify-content:center;padding:48px 16px 16px}
#photo[hidden]{display:none}
#photo img{max-width:min(960px,100%);max-height:calc(100vh - 88px);object-fit:contain;border-radius:12px;background:#fff}
#photoClose{position:absolute;top:12px;right:12px;min-height:40px;border:0;border-radius:10px;background:#fff;color:var(--blue-deep);font-weight:700;padding:8px 14px}
.flag{display:inline-block;margin-top:2px;border-radius:999px;padding:2px 7px;font-size:11px;font-weight:700;line-height:1.3}
.flag.switch{background:#ffedd5;color:#9a3412}
.flag.reorder{background:var(--blue-soft);color:var(--blue-deep)}
.flag.unavailable{background:#fee2e2;color:#991b1b}
#hist{position:fixed;inset:0;z-index:40;background:rgba(15,23,42,.45);display:flex;align-items:flex-end;justify-content:center}
#hist[hidden]{display:none}
.hist-card{background:#fff;width:min(720px,100%);max-height:86vh;overflow:auto;border-radius:16px 16px 0 0;padding:14px 14px calc(16px + env(safe-area-inset-bottom))}
.hist-card h2{margin:8px 0;font-size:16px}
.hist-card h3{margin:14px 0 6px;font-size:13px;color:var(--blue-deep)}
.hist-top{display:flex;justify-content:space-between;align-items:flex-start;gap:8px}
.hist-id{min-width:0;flex:1}
.hist-id strong{display:block}
#histName{margin-top:2px;font-size:14px;font-weight:650;color:var(--text);line-height:1.35}
#histModel{margin-top:1px}
.hist-site{margin:10px 0 4px}
.istatus{display:inline-block;border-radius:999px;padding:4px 8px;font-size:12px;font-weight:700}
.istatus.ok{background:var(--ok-bg);color:var(--ok)}
.istatus.warn{background:var(--warn-bg);color:var(--warn)}
.istatus.bad{background:#fee2e2;color:#991b1b}
.istatus.order{background:var(--blue-soft);color:var(--blue-deep)}
.ikpis,.istock{display:grid;grid-template-columns:1fr 1fr;gap:6px}
.ikpi{background:var(--blue-wash);border-radius:10px;padding:8px}
.ikpi .l{color:var(--muted);font-size:11px}
.ikpi .v{font-weight:700;color:var(--blue-deep);font-size:14px}
.ibars{display:flex;align-items:flex-end;gap:3px;height:112px;margin-top:8px;overflow-x:auto}
.ibar{flex:1 0 auto;display:flex;flex-direction:column;align-items:center;justify-content:flex-end;min-width:18px;height:100%}
.ibar span{display:block;width:100%;max-width:18px;background:var(--blue);border-radius:4px 4px 0 0}
.ibar .ibar-qty{font-weight:700;font-size:9px;line-height:1.1;color:var(--blue-deep);margin-bottom:2px;font-variant-numeric:tabular-nums;white-space:nowrap}
.ibar em{font-style:normal;font-size:9px;color:var(--muted);margin-top:2px}
.itable{width:100%;border-collapse:collapse;font-size:12px}
.itable th,.itable td{padding:6px 4px;border-bottom:1px solid var(--line);text-align:left}
.itable th{color:var(--blue-deep);font-weight:700;background:var(--blue-soft)}
.itable tbody tr:nth-child(even) td{background:var(--zebra)}
.itable .num{text-align:right;font-variant-numeric:tabular-nums}
.hist-top button{min-height:36px;border:0;background:transparent;color:var(--blue);font-weight:700}
.ai{color:var(--blue);font-size:12px;margin-top:6px;padding:6px 8px;background:var(--blue-wash);border-radius:8px;line-height:1.4}
.qty{display:inline-flex;align-items:baseline;justify-content:flex-end;gap:4px;flex-wrap:nowrap;font-weight:700;font-size:15px;color:var(--blue-deep);white-space:nowrap}
.qty .meta{margin-top:0;white-space:nowrap}
.line button.ghost{display:inline-flex;align-items:center;margin-top:0;min-height:34px;background:#fff;color:var(--warn);border:1px solid #fdba74;border-radius:10px;padding:5px 10px;font-size:13px;font-weight:650}
.recs{display:flex;flex-wrap:wrap;gap:4px;margin-top:4px}
.rec{border:1px solid var(--line);background:#fff;color:var(--blue-deep);border-radius:999px;padding:3px 7px;font-size:12px;font-weight:650}
.rec.off{border:0;background:transparent;color:var(--muted);padding:3px 0}
.qty-edit{display:flex;flex-direction:column;align-items:flex-end;gap:2px}
.qty-edit .qty-row{display:flex;align-items:center;justify-content:flex-end;gap:4px;flex-wrap:nowrap;white-space:nowrap}
.qty-edit .qty-row .meta{margin-top:0;white-space:nowrap}
.qty-in{width:76px;min-height:36px;border:1px solid var(--line);border-radius:10px;padding:5px 7px;font-size:16px;font-weight:700;text-align:right;color:var(--blue-deep);background:#fff}
.qty-in:focus{outline:2px solid var(--focus);border-color:var(--blue)}
.draft-status{font-size:11px;font-weight:650;line-height:1.2;color:var(--muted);min-height:14px;text-align:right}
.draft-status.ok{color:var(--ok)}
.draft-status.warn{color:var(--warn)}
.flag.draft-stale{background:var(--warn-bg);color:var(--warn)}
.vendor-pick{display:flex;flex-direction:column;gap:4px;margin-top:4px;font-size:12px;color:var(--muted);font-weight:650}
.vendor-pick select{width:100%;max-width:100%;min-height:36px;border:1px solid var(--line);border-radius:10px;padding:5px 8px;font:650 14px Prompt,"Noto Sans Thai",sans-serif;color:var(--text);background:#fff}
.unit-pick{display:inline-flex;flex-wrap:nowrap;gap:4px;margin:0;align-items:center}
.unit-pick button,.peer-btn{min-height:34px;border:1px solid var(--line);background:#fff;border-radius:999px;padding:3px 9px;font-size:12px;font-weight:650;color:var(--blue-deep)}
.unit-pick button.on{background:var(--blue);color:#fff;border-color:var(--blue)}
.peer-btn{border-radius:10px;margin-top:6px}
.line-actions{display:flex;flex-wrap:wrap;gap:4px;margin-top:4px;align-items:flex-start}
.line-actions .peer-btn{margin-top:0}
.manage{margin:0;min-width:0;position:relative}
.manage > summary{list-style:none;min-height:34px;border:1px solid var(--line);background:#fff;border-radius:10px;padding:3px 9px;font-size:12px;font-weight:650;color:var(--blue-deep);cursor:pointer;display:inline-flex;align-items:center;gap:4px;user-select:none}
.manage > summary::-webkit-details-marker{display:none}
.manage > summary::after{content:"▾";font-size:11px;color:var(--muted)}
.manage[open] > summary::after{content:"▴"}
.manage-menu{display:flex;flex-direction:column;gap:4px;margin:0;padding:8px;border:1px solid var(--line);border-radius:10px;background:#fff;min-width:min(240px,70vw);position:fixed;z-index:35;box-shadow:0 10px 28px rgba(15,23,42,.16)}
.manage-menu .peer-btn,.manage-item{margin:0;width:100%;text-align:left;border-radius:8px}
.manage-menu .peer-btn.warn{color:var(--warn);border-color:#fdba74;background:#fff}
.view-hint{margin:0;padding:0 2px;color:var(--muted);font-size:12px;line-height:1.4;width:100%}
.hist-tabs{margin:8px 0 4px}
.hist-more{margin-top:8px}
.hist-more-btn{display:block;width:100%;min-height:40px;margin-top:10px;border:1px solid var(--blue);border-radius:10px;background:#fff;color:var(--blue-deep);font-weight:700;font-size:13px}
.bill-link{border:0;background:transparent;color:var(--blue);font-weight:700;padding:0;text-decoration:underline;font-size:inherit;cursor:pointer}
.hist-table{width:100%;border-collapse:collapse;font-size:12px}
.hist-table th,.hist-table td{padding:8px 4px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}
.hist-table th{color:var(--blue-deep);font-weight:700;background:var(--blue-soft)}
.hist-table tbody tr:nth-child(even) td{background:var(--zebra)}
.hist-table .num{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
.hist-rec{margin:8px 0;padding:10px 12px;border-radius:12px;background:var(--blue-wash);color:var(--blue-deep);font-weight:700;line-height:1.4}
.hist-rec.warn{background:var(--warn-bg);color:var(--warn)}
.hist-rec.ok{background:var(--ok-bg);color:var(--ok)}
.hist-rec.bad{background:#fee2e2;color:#991b1b}
.order-btn,.history-btn{display:block;width:100%;min-height:42px;margin-top:8px;border:0;border-radius:10px;background:var(--blue);color:#fff;font-weight:700;font-size:14px}
.history-btn{background:#fff;color:var(--blue-deep);border:1px solid var(--blue)}
.add-quiet{display:block;width:100%;margin:4px 0 12px;background:transparent;border:0;color:var(--blue);font-weight:650;font-size:13px;min-height:40px}
.ap-search{margin-top:8px}
.ap-search input{width:100%;min-height:40px;border:1px solid var(--line);border-radius:10px;padding:8px 10px;font-size:16px;background:#fff;color:var(--text)}
.ap-hit{display:block;width:100%;text-align:left;border:1px solid var(--line);background:#fff;border-radius:10px;padding:8px 10px;margin-top:4px;font:600 13px Prompt,"Noto Sans Thai",sans-serif;color:var(--text)}
.pick-row{display:flex;gap:8px;align-items:flex-start;background:#fff;border:1px solid var(--line);border-radius:14px;padding:12px;margin-top:8px}
.pick-row .grow{flex:1;min-width:0}
.pick-row button.choose{flex:none;min-height:40px;border:0;border-radius:10px;background:var(--blue);color:#fff;font-weight:700;padding:8px 12px}
.doc-link{border:0;background:transparent;color:var(--blue);font-weight:700;padding:0;text-decoration:underline;font-size:inherit}
#poBox{position:fixed;inset:0;z-index:45;background:rgba(15,23,42,.45);display:flex;align-items:flex-end;justify-content:center}
#poBox[hidden]{display:none}
#catalog{position:fixed;inset:0;z-index:18;background:var(--bg);overflow:auto;padding:12px 12px calc(24px + env(safe-area-inset-bottom))}
#catalog[hidden]{display:none}
.catalog-top{display:flex;gap:8px;margin-bottom:10px}
.catalog-top button{min-height:42px;border-radius:12px;border:1px solid var(--line);background:#fff;font-weight:650;padding:8px 14px;color:var(--blue-deep)}
.catalog-head{margin:0;font-size:18px}
.catalog-sub{margin:4px 0 12px;color:var(--muted);font-size:13px}
.lines-table .line.picked,.line.picked{background:var(--blue-soft)}
.lines-table .line.recovered,.line.recovered{background:#E6F2E6}
.line .waiting-acts{display:flex;flex-wrap:wrap;gap:6px;margin-top:4px}
.line .waiting-acts button.ghost{margin-top:0}
.stock-ok{color:var(--ok);font-weight:700}
.vendor-card{display:flex;width:100%;justify-content:space-between;align-items:center;gap:8px;text-align:left;background:#fff;border:1px solid var(--line);border-radius:14px;margin-bottom:10px;padding:14px 12px;font:650 15px Prompt,"Noto Sans Thai",sans-serif;color:var(--text);box-shadow:0 1px 2px rgba(15,23,42,.04)}
.vendor-card .title{min-width:0;overflow-wrap:anywhere}
.back{display:block;width:100%;min-height:42px;margin-bottom:10px;border:1px solid var(--line);background:#fff;border-radius:12px;font-weight:650;color:var(--blue-deep)}
.peers{margin-top:8px}
.peer-sec{margin-top:6px}
.peer{display:block;width:100%;text-align:left;border:1px solid var(--line);background:#fff;border-radius:10px;padding:8px 10px;margin-top:4px;font:600 13px Prompt,"Noto Sans Thai",sans-serif;color:var(--text)}
.peer .meta{display:block;font-weight:500}
#sheet{position:fixed;inset:0;z-index:20;background:var(--bg);overflow:auto;padding:0 0 calc(118px + env(safe-area-inset-bottom))}
#sheet[hidden]{display:none}
#sheet .kcw-doc-toolbar{margin:0;flex-wrap:wrap}
#sheet .kcw-doc-pdf{background:#fff;color:var(--blue);border:1px solid var(--blue)}
#sheetBody{padding:12px}
.sheet-preview{overflow:auto;-webkit-overflow-scrolling:touch}
#printSheet{display:none}
.doc{background:#fff;border:1px solid var(--line);border-radius:14px;padding:16px 14px;margin:0 auto 12px;max-width:640px}
.doc h2{margin:0;font-size:20px}
.doc .who{margin:4px 0 12px;color:var(--muted);font-size:13px}
.doc table{width:100%;border-collapse:collapse}
.doc th{text-align:left;font-size:12px;color:var(--blue-deep);background:var(--blue-soft);font-weight:700;border-bottom:1px solid var(--line);padding:6px 4px}
.doc td{border-bottom:1px solid var(--line);padding:8px 4px;vertical-align:top;font-size:14px}
.doc td.num{text-align:right;font-weight:700;white-space:nowrap}
.sheet-foot{position:fixed;left:0;right:0;bottom:0;z-index:6;background:#fff;border-top:1px solid var(--line);padding:10px 12px calc(10px + env(safe-area-inset-bottom))}
.sheet-foot p{margin:0 0 8px;font-size:12px;color:var(--muted);text-align:center}
.sheet-foot button{width:100%;min-height:46px;border:0;border-radius:12px;background:var(--blue);color:#fff;font-weight:700;font-size:15px}
input[type=checkbox]{width:22px;height:22px;margin:2px 0 0;accent-color:var(--blue)}
.card h2 .when{display:block;margin-top:2px;font-size:12px;font-weight:500;color:var(--muted)}
.po-lines{border-top:1px solid var(--line)}
.po-lines summary{cursor:pointer;list-style:none;min-height:44px;padding:12px;font-size:14px;font-weight:650;color:var(--blue-deep);display:flex;align-items:center;gap:8px;user-select:none}
.po-lines summary::-webkit-details-marker{display:none}
.po-lines summary::before{content:"▸";font-size:12px;color:var(--muted);transition:transform .15s}
.po-lines[open] summary::before{transform:rotate(90deg)}
.actions{padding:10px 12px;border-top:1px solid var(--line);display:flex;flex-wrap:nowrap;gap:8px}
.line-actions button.ghost{display:inline-flex;align-items:center;margin-top:0;min-height:36px}
.actions button{flex:1 1 0;min-width:0;min-height:44px;background:var(--blue);color:#fff;border:0;border-radius:12px;padding:10px 8px;font-weight:650;font-size:14px}
.actions button.ghost{background:#fff;color:var(--warn);border:1px solid #fdba74}
.actions button:disabled{opacity:.6}
.empty,.spin-wrap{color:var(--muted);padding:28px 16px;text-align:center}
.spin-wrap{display:flex;flex-direction:column;align-items:center;gap:10px}
.spin{width:22px;height:22px;border:2.5px solid var(--blue-soft);border-top-color:var(--blue);border-radius:50%;animation:spin .7s linear infinite;display:inline-block}
.spin.sm{width:16px;height:16px;border-width:2px}
@keyframes spin{to{transform:rotate(360deg)}}
.insight{display:flex;align-items:center;gap:8px;background:#fff;border:1px solid var(--line);border-radius:12px;padding:10px 12px;margin-bottom:10px;color:var(--blue-deep);font-size:13px}
.insight[hidden]{display:none}
#vendorSort[hidden]{display:none}
.badge{flex:none;font-size:12px;font-weight:650;border-radius:999px;padding:3px 8px;background:var(--blue-soft);color:var(--blue-deep);white-space:nowrap}
.badge.wait{background:var(--wait-bg);color:var(--wait)}
.badge.done{background:var(--ok-bg);color:var(--ok)}
#dock{position:fixed;left:0;right:0;bottom:0;z-index:9;background:#fff;border-top:1px solid var(--line);box-shadow:0 -8px 24px rgba(15,23,42,.08);padding:10px 12px calc(10px + env(safe-area-inset-bottom))}
#dock[hidden]{display:none}
#dock button{width:100%;min-height:46px;border:0;border-radius:12px;background:var(--blue);color:#fff;font-weight:700;font-size:15px}
#busy{position:fixed;inset:0;z-index:30;background:rgba(15,23,42,.38);display:flex;align-items:center;justify-content:center;padding:24px}
#busy[hidden]{display:none}
.busy-card{background:#fff;border-radius:16px;padding:22px 26px;display:flex;flex-direction:column;align-items:center;gap:12px;min-width:180px;box-shadow:0 12px 40px rgba(15,23,42,.18);color:var(--blue-deep);font-weight:600}
@media print{
  body[data-print="po"] > *:not(#printSheet){display:none !important}
  body[data-print="po"] #printSheet{display:block !important;background:#fff;color:#111}
}
@media (max-width:999px){
  .lines-head{display:none}
  .line,.line.plain{
    grid-template-columns:28px minmax(0,1fr) auto;
    grid-template-areas:
      "check product qty"
      "check company company"
      "stock stock stock"
      "acts acts acts"
      "extra extra extra";
    gap:6px 8px;
    padding:10px;
  }
  .line.plain{
    grid-template-columns:minmax(0,1fr) auto;
    grid-template-areas:
      "product qty"
      "company company"
      "stock stock"
      "acts acts"
      "extra extra";
  }
  .lines-table.mode-hold .line.plain,
  .lines-table.mode-order .line.plain{
    grid-template-areas:
      "product qty"
      "company company"
      "acts acts"
      "extra extra";
  }
  .col-check{grid-area:check}
  .col-product{grid-area:product}
  .col-company{grid-area:company}
  .col-stock{grid-area:stock;padding-top:2px}
  .col-qty{grid-area:qty;align-self:start}
  .col-acts{grid-area:acts}
  .col-extra{grid-area:extra}
  .col-acts .line-actions{justify-content:flex-start;flex-direction:row;flex-wrap:wrap}
  .col-acts .manage{width:auto}
  .col-acts .manage > summary,.col-acts .peer-btn{width:auto}
  .col-qty .unit-pick{justify-content:flex-end}
  .thumb{width:36px;height:36px}
  .qty-in{width:68px;min-height:34px;font-size:15px}
  .stock-pair{grid-template-columns:repeat(2,minmax(0,max-content));gap:1px 16px;max-width:none}
}
@media (min-width:1000px){
  header{padding-left:24px;padding-right:24px}
  .tabs{max-width:420px}
  main{padding-left:20px;padding-right:20px}
  .line,.lines-head{padding-left:12px;padding-right:12px}
  .lines-head{position:sticky;top:0;z-index:1}
}
</style>
</head>
<body>
<header>
  <h1>สั่งซื้อ HQ</h1>
  <p id="who"></p>
  <div class="tabs">
    <button type="button" id="tabOrder" class="on">รอสั่ง</button>
    <button type="button" id="tabDone">สั่งแล้ว</button>
    <button type="button" id="tabAudit">ประวัติ</button>
  </div>
</header>
<main>
  <div id="banner"></div>
  <section id="orderView">
    <div class="toolbar">
      <div class="toggle">
        <button type="button" id="viewProduct">ตามสินค้า</button>
        <button type="button" id="viewVendor" class="on">ตามบริษัท</button>
      </div>
      <p id="viewHint" class="view-hint">สั่งตามเจ้าหนี้ — เลือกสินค้า ปรับจำนวน แล้วสร้าง PO · ตามสินค้าใช้เมื่อต้องเปลี่ยนเจ้าหนี้ สินค้าหมด หรือสินค้าแทน</p>
      <div class="toggle">
        <button type="button" id="srcAll" class="on">ทั้งหมด</button>
        <button type="button" id="srcIclow">รอสั่ง</button>
        <button type="button" id="srcAi">AI</button>
      </div>
      <div class="toggle" id="vendorSort" hidden>
        <button type="button" id="sortCount" class="on">จำนวนสินค้า</button>
        <button type="button" id="sortName">ตามชื่อ</button>
      </div>
      <div class="bar"><input id="q" type="search" placeholder="ค้นรหัส ชื่อสินค้า ชื่อรุ่น เบอร์แท้ เบอร์โรงงาน ยี่ห้อ ที่เก็บ หรือเจ้าหนี้" enterkeyhint="search" autocomplete="off"/><button type="button" id="addProduct">เพิ่มสินค้า</button></div>
      <p id="qStatus" class="search-status" role="status"><span class="spin sm" aria-hidden="true"></span><span id="qStatusText">กำลังโหลดรายการรอสั่ง…</span></p>
    </div>
    <div id="insightNote" class="insight" hidden></div>
    <div id="list"><div class="spin-wrap"><span class="spin" aria-hidden="true"></span><span>กำลังโหลดรายการรอสั่ง…</span></div></div>
  </section>
  <section id="doneView" hidden>
    <div class="toolbar">
      <div class="toggle" id="doneMode">
        <button type="button" id="doneBill" class="on">ตามบิล</button>
        <button type="button" id="doneProduct">ตามสินค้า</button>
      </div>
      <div class="toggle" id="doneSort">
        <button type="button" id="sortOld">เก่าสุดก่อน</button>
        <button type="button" id="sortNew" class="on">ใหม่สุดก่อน</button>
      </div>
      <input id="doneQ" type="search" placeholder="ค้นรหัส ชื่อสินค้า ที่เก็บ หรือเจ้าหนี้" aria-label="ค้นรหัส ชื่อสินค้า ที่เก็บ หรือเจ้าหนี้" enterkeyhint="search" autocomplete="off"/>
    </div>
    <div id="todayBox" class="today" hidden></div>
    <div id="orders"></div>
    <div id="holdList" hidden></div>
  </section>
  <section id="auditView" hidden>
    <div class="toolbar track-toolbar">
      <div class="track-status" id="trackStatus" role="group" aria-label="ตัวกรองสถานะ">
        <button type="button" data-status="" class="on">ทั้งหมด</button>
        <button type="button" data-status="waiting" class="st-wait">รอสั่ง</button>
        <button type="button" data-status="open" class="st-open">ค้างรับ</button>
        <button type="button" data-status="partial" class="st-partial">รับบางส่วน</button>
        <button type="button" data-status="received" class="st-received">รับครบ</button>
        <button type="button" data-status="closed" class="st-closed">ปิดค้างรับ</button>
        <button type="button" data-status="canceled" class="st-canceled">ยกเลิก</button>
        <button type="button" data-status="dismissed" class="st-dismissed">นำออก</button>
        <button type="button" data-status="unknown" class="st-unknown">ไม่ทราบสถานะ</button>
      </div>
      <div class="track-range" id="trackRange" role="group" aria-label="ช่วงวันที่">
        <button type="button" data-range="today">วันนี้</button>
        <button type="button" data-range="7" class="on">7 วันล่าสุด</button>
        <button type="button" data-range="30">30 วันล่าสุด</button>
        <button type="button" data-range="custom">กำหนดเอง</button>
        <button type="button" data-range="all">ทั้งหมด</button>
      </div>
      <div id="trackCustomDates" class="track-custom-dates" hidden>
        <label>จากวันที่<input id="trackFrom" type="date"/></label>
        <label>ถึงวันที่<input id="trackTo" type="date"/></label>
      </div>
      <div class="track-search-row">
        <input id="trackQ" type="search" placeholder="รหัส / ชื่อสินค้า / เลข PO" enterkeyhint="search" autocomplete="off" aria-label="ค้นหาสินค้า"/>
        <button type="button" id="trackFilterBtn" aria-expanded="false" aria-controls="trackFilterPanel">ตัวกรอง</button>
        <button type="button" id="trackSearch">ค้นหา</button>
      </div>
      <div id="trackFilterPanel" class="track-filter-panel" hidden>
        <label>บริษัท / เจ้าหนี้<input id="trackVendor" type="search" placeholder="รหัสหรือชื่อเจ้าหนี้" enterkeyhint="search" autocomplete="off"/></label>
      </div>
      <div id="trackActiveFilters" class="track-active" hidden></div>
    </div>
    <div id="trackList"></div>
    <div id="auditAdmin" class="audit-box" hidden>
      <div class="card">
        <h2><span class="title">Audit Trail (Admin)</span></h2>
        <div style="padding:12px">
          <p class="view-hint">ค้นประวัติผู้ดำเนินการตามรหัสสินค้า — นำออก / ยกเลิกรอสั่ง / แก้ไขค่า L</p>
          <div class="bar">
            <input id="auditQ" type="search" placeholder="รหัสสินค้า เช่น 14010966" enterkeyhint="search" autocomplete="off" aria-label="ค้นประวัติตามรหัสสินค้า"/>
            <button type="button" id="auditSearch">ค้นหา</button>
          </div>
        </div>
        <div id="auditList"></div>
      </div>
    </div>
  </section>
</main>
<div id="trackDetail" class="kcw-doc-overlay" hidden>
  <div class="sheet-card" style="max-width:720px;margin:24px auto;background:#fff;border-radius:16px;overflow:hidden">
    <div class="hist-top" style="display:flex;justify-content:space-between;gap:8px;padding:12px;background:var(--blue-soft)">
      <div><strong id="trackDetailTitle">รายละเอียด</strong><div id="trackDetailSub" class="meta"></div></div>
      <button type="button" id="trackDetailClose">ปิด</button>
    </div>
    <div id="trackDetailBody" class="timeline"></div>
    <div id="trackDetailOrig" style="padding:0 12px 12px" hidden></div>
  </div>
</div>
<div id="origPo" hidden>
  <div class="orig-po-sheet" role="dialog" aria-modal="true" aria-labelledby="origPoTitle">
    <div class="hist-top" style="display:flex;justify-content:space-between;gap:8px;padding:0 0 10px">
      <div><strong id="origPoTitle">ใบสั่งซื้อต้นฉบับ</strong><div id="origPoSub" class="meta"></div></div>
      <button type="button" id="origPoClose">ปิด</button>
    </div>
    <p class="note" id="origPoNote">เอกสารตามรายการและราคาตอนออกใบสั่งซื้อ — เปิด PDF พิมพ์ หรือแชร์ได้ แม้รับครบ ยกเลิกบางรายการ หรือลิงก์แชร์เดิมหมดอายุ</p>
    <div class="orig-po-actions">
      <button type="button" id="origPoPdf" class="primary">เปิด PDF</button>
      <button type="button" id="origPoShare" class="ghost">คัดลอก ลิงก์แชร์</button>
      <button type="button" id="origPoPrint" class="ghost">พิมพ์</button>
    </div>
  </div>
</div>
<div id="dock" hidden><button type="button" id="dockConfirm">ดูใบส่งเจ้าหนี้</button></div>
<div id="sheet" class="kcw-doc-overlay" hidden>
  <div class="kcw-doc-toolbar" role="toolbar" aria-label="เครื่องมือใบสั่งซื้อ">
    <button type="button" id="sheetClose" class="kcw-doc-x" aria-label="ปิด" title="ปิด">×</button>
    <div class="kcw-doc-seg" id="sheetVariant" role="group" aria-label="รูปแบบใบ">
      <button type="button" id="varSimple" class="on">แบบย่อ</button>
      <button type="button" id="varFull">แบบเต็ม</button>
    </div>
    <button type="button" id="sheetPdf" class="kcw-doc-print kcw-doc-pdf">เปิด PDF</button>
    <button type="button" id="sheetShare" class="kcw-doc-print">คัดลอก ลิงก์แชร์</button>
    <button type="button" id="sheetPrint" class="kcw-doc-print">พิมพ์</button>
  </div>
  <div id="sheetBody"></div>
  <div class="sheet-foot">
    <p id="sheetFootNote">ตรวจใบแล้วกดบันทึกว่าสั่งแล้ว</p>
    <button type="button" id="sheetCommit">บันทึกว่าสั่งแล้ว</button>
  </div>
</div>
<div id="catalog" hidden>
  <div class="catalog-top">
    <button type="button" id="catalogClose">กลับ</button>
    <button type="button" id="catalogBack" hidden>เลือกสินค้าอื่น</button>
  </div>
  <h2 class="catalog-head">เพิ่มสินค้า</h2>
  <p class="catalog-sub" id="catalogSub">ค้นจากรหัสสินค้า หรือที่เก็บ HQ / SYP ใน PARTS9</p>
  <div class="bar"><input id="catalogQ" type="search" placeholder="รหัส ชื่อ ชื่อรุ่น เบอร์แท้ เบอร์โรงงาน หรือที่เก็บ" enterkeyhint="search" autocomplete="off"/></div>
  <div id="catalogBody"></div>
</div>
<div id="printSheet" aria-hidden="true"></div>
<div id="poBox" hidden>
  <div class="hist-card">
    <div class="hist-top"><h2 id="poBoxTitle">ใบสั่ง</h2><button type="button" id="poBoxClose">ปิด</button></div>
    <div id="poBoxBody"></div>
  </div>
</div>
<div id="hist" hidden>
  <div class="hist-card">
    <div class="hist-top"><div class="hist-id"><strong id="histTitle">Insight / ประวัติ</strong><div id="histName" hidden></div><div id="histModel" class="meta" hidden></div></div><button type="button" id="histClose">ปิด</button></div>
    <div class="toggle hist-site" id="histSite">
      <button type="button" id="histHq" class="on">HQ</button>
      <button type="button" id="histSyp">SYP</button>
    </div>
    <div class="toggle hist-tabs" id="histTabs">
      <button type="button" id="histTabInsight" class="on" data-hist-tab="insight">Insight</button>
      <button type="button" id="histTabBuy" data-hist-tab="purchase">ประวัติซื้อ</button>
      <button type="button" id="histTabSell" data-hist-tab="sales">ประวัติขาย</button>
    </div>
    <div id="histBody"></div>
  </div>
</div>
<div id="photo" hidden>
  <button type="button" id="photoClose">ปิด</button>
  <img id="photoImg" alt="">
</div>
<div id="copyToast" role="status" aria-live="polite" hidden></div>
<div id="shareCopyBox" hidden>
  <div class="share-copy-card" role="dialog" aria-modal="true" aria-labelledby="shareCopyTitle">
    <div class="hist-top">
      <h2 id="shareCopyTitle">คัดลอกลิงก์แชร์</h2>
      <button type="button" id="shareCopyClose">ปิด</button>
    </div>
    <p class="share-copy-note">คัดลอกอัตโนมัติไม่ได้ — กดปุ่มด้านล่างเพื่อคัดลอก</p>
    <textarea id="shareCopyText" readonly rows="8" aria-label="ข้อความลิงก์แชร์"></textarea>
    <div class="share-copy-actions">
      <button type="button" id="shareCopyBtn" class="primary">คัดลอก</button>
      <button type="button" id="shareCopyDismiss" class="ghost">ปิด</button>
    </div>
  </div>
</div>
<div id="busy" hidden>
  <div class="busy-card"><span class="spin" aria-hidden="true"></span><div id="busyText">กำลังดำเนินการ…</div></div>
</div>
<script>
const USER = __USER_JSON__;
const STAMP = __STAMP__;
const IS_ADMIN = __IS_ADMIN__;
const state = {items:[], view:"vendor", tab:"order", doneMode:"bill", orderSort:"new", holdSort:"old", vendorKey:null, vendorName:"", vendorSort:"count", historyOnly:false, vendorHits:[], vendorQuery:"", historyLoaded:{}, historyLoading:false, vendorInsight:"", source:"all", q:"", orders:[], ordersLoaded:false, doneQ:"", hold:[], holdLoaded:false, busy:false, loading:true, sheet:[], forms:null, variant:"simple", lastShareUrl:"", lastShareExpires:604800, sheetSaved:false, insightLoaded:false, insightLoading:false, catalogQ:"", catalogHits:[], catalogQuery:"", catalogLoading:false, catalogPick:null, catalogVendor:"", catalogVendorName:"", catalogPeerPick:false, catalogPeerOrigin:"", auditRows:[], auditQ:"", auditLoaded:false, trackRows:[], trackLoaded:false, trackDetail:null, trackStatus:"", trackPage:1, trackPageSize:50, trackTotal:0, trackPages:1, trackRange:"7", trackTruncated:false, trackTruncatedMessage:"", origPo:null};
if(IS_ADMIN){
  const admin = document.getElementById("auditAdmin");
  if(admin) admin.hidden = false;
}
let insightGen = 0;
let searchTimer = 0;
let vendorTimer = 0;
let catalogTimer = 0;
let apTimer = 0;
const draftTimers = {};
const draftSeq = {};
document.getElementById("who").textContent = USER;
if(!STAMP){
  document.getElementById("banner").innerHTML = '<div class="note">ยังไม่เปิดบันทึกลง ICLOW (HQ_PO_ICLOW_STAMP_ENABLED) — ดูรายการและคำแนะนำ AI ได้ แต่ยืนยันสั่งซื้อยังไม่ได้</div>';
}

function esc(s){return String(s??"").replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
const COPY_ICON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/></svg>';
function copyBtnHtml(code){
  const c = String(code ?? "").trim();
  if(!c) return "";
  return `<button type="button" class="copy-btn" data-copy="${esc(c)}" title="คัดลอกรหัส" aria-label="คัดลอกรหัส ${esc(c)}">${COPY_ICON}</button>`;
}
let copyToastTimer = 0;
function showCopyToast(text){
  const el = document.getElementById("copyToast");
  el.textContent = text;
  el.hidden = false;
  clearTimeout(copyToastTimer);
  copyToastTimer = setTimeout(() => { el.hidden = true; }, 1500);
}
function copyTextFallback(text){
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.cssText = "position:fixed;top:0;left:0;opacity:0;font-size:16px";
  document.body.appendChild(ta);
  ta.focus();
  ta.select();
  ta.setSelectionRange(0, text.length);
  let ok = false;
  try{ ok = document.execCommand("copy"); }catch(_){ ok = false; }
  document.body.removeChild(ta);
  return ok;
}
async function copyCode(text){
  let ok = false;
  if(navigator.clipboard && window.isSecureContext){
    try{ await navigator.clipboard.writeText(text); ok = true; }catch(_){ ok = false; }
  }
  if(!ok) ok = copyTextFallback(text);
  showCopyToast(ok ? "คัดลอกรหัสแล้ว" : "คัดลอกไม่สำเร็จ");
}
document.addEventListener("click", (e) => {
  const btn = e.target.closest && e.target.closest("[data-copy]");
  if(!btn) return;
  e.preventDefault();
  e.stopPropagation();
  copyCode(btn.getAttribute("data-copy") || "");
}, true);
function spinner(text){
  return `<div class="spin-wrap" role="status"><span class="spin" aria-hidden="true"></span><span>${esc(text)}</span></div>`;
}
function setBusy(on, text){
  state.busy = !!on;
  const el = document.getElementById("busy");
  document.getElementById("busyText").textContent = text || "กำลังดำเนินการ…";
  el.hidden = !on;
}
function showSearchStatus(text){
  const el = document.getElementById("qStatus");
  document.getElementById("qStatusText").textContent = text;
  el.hidden = false;
}
function hideSearchStatus(){
  document.getElementById("qStatus").hidden = true;
}
function setInsight(text){
  const el = document.getElementById("insightNote");
  if(!text){ el.hidden = true; el.innerHTML = ""; return; }
  el.hidden = false;
  el.innerHTML = `<span class="spin sm" aria-hidden="true"></span><span>${esc(text)}</span>`;
}
function qtyText(n){
  const v = Number(n);
  if(!Number.isFinite(v)) return "—";
  return Math.abs(v-Math.round(v))<1e-9 ? String(Math.round(v)) : String(Math.round(v*100)/100);
}
function vendorTitle(row){
  const code = String(row.vendor || "").trim();
  if(!code){
    const raw = String(row.vendor_raw || "").trim();
    return raw ? `ต้องเลือกเจ้าหนี้ · เดิม ${raw}` : "ต้องเลือกเจ้าหนี้";
  }
  // Short creditor code only (e.g. KKK); full name stays in title tip.
  return code;
}
function vendorTitleTip(row){
  const name = String(row.vendor_name || "").trim();
  const code = String(row.vendor || "").trim();
  if(name && code && name !== code) return `${name} · ${code}`;
  return name || code || "";
}
function haystack(row){
  row._hay = [row.bcode, row.descr, row.model, row.pcode, row.mcode, row.brand, row.vendor, row.vendor_name, row.vendor_raw, row.hq_location, row.syp_location, row.location1].join(" ").toLowerCase();
  return row._hay;
}
function validBcode(row){
  return /\d/.test(String(row && row.bcode || "").trim());
}
function match(row){
  if(!validBcode(row)) return false;
  if(state.source==="iclow" && row.source==="insight") return false;
  if(state.source==="ai" && !(row.propose_meta || row.source==="insight")) return false;
  const q = state.q.trim().toLowerCase();
  if(!q) return true;
  return (row._hay || haystack(row)).includes(q);
}
function rowKey(row){
  if(row.iclow_id) return "iclow:" + row.iclow_id;
  return "ai:" + (row.bcode || "");
}
function findRow(key){
  return state.items.find(row => rowKey(row)===key);
}
function orderQty(row){
  const raw = row.order_qty != null && row.order_qty !== "" ? row.order_qty : row.qty;
  const v = Number(raw);
  return Number.isFinite(v) && v > 0 ? v : 0;
}
function aiQty(row){
  const m = row.propose_meta;
  if(m && m.ai_qty) return Number(m.ai_qty);
  if(row.source==="insight") return Number(row.qty) || 0;
  return 0;
}
function orderAdviceHtml(row){
  const unit = selectedUnit(row) || String(row.ui || row.ui1 || "").trim();
  const ai = aiQty(row);
  if(ai > 0){
    return `<div class="line-rec">ควรสั่งเพิ่ม ${esc(qtyText(ai))}${unit ? " " + esc(unit) : ""}</div>`;
  }
  if(stockRecovered(row)){
    return `<div class="line-rec ok">ยังไม่ต้องสั่ง</div>`;
  }
  return "";
}
function recHtml(row){
  const key = rowKey(row);
  const p9 = Number(row.parts9_qty);
  const ai = aiQty(row);
  const p9el = p9 > 0
    ? `<button type="button" class="rec" data-fill="${esc(key)}" data-fillq="${esc(String(p9))}">PARTS9 ${esc(qtyText(p9))}</button>`
    : `<span class="rec off">PARTS9 —</span>`;
  const aiel = ai > 0
    ? `<button type="button" class="rec" data-fill="${esc(key)}" data-fillq="${esc(String(ai))}">AI ${esc(qtyText(ai))}</button>`
    : `<span class="rec off">AI —</span>`;
  return `<div class="recs">${p9el}${aiel}</div>`;
}
function lineAmount(line){
  const qty = Number(line && line.qty);
  const cost = Number(line && line.cost);
  if(!(qty > 0) || !(cost > 0)) return null;
  const ui = String(line.ui || "").trim();
  const ui2 = String(line.ui2 || "").trim();
  const mtp = Number(line.mtp2);
  const unit = ui && ui2 && ui === ui2 && mtp > 1 ? cost * mtp : cost;
  return Math.round(qty * unit * 100) / 100;
}
function renderToday(){
  const box = document.getElementById("todayBox");
  if(!box) return;
  box.hidden = false;
  if(!state.ordersLoaded){
    box.innerHTML = `<div class="note">${spinner("กำลังสรุปวันนี้…")}</div>`;
    return;
  }
  const today = todayBangkok();
  const orders = (state.orders || []).filter(order => bangkokDay(order.ordered_at) === today && (order.lines || []).length);
  const vendors = new Set();
  let total = 0;
  let priced = false;
  for(const order of orders){
    const vendor = String(order.vendor_acctno || order.vendor_name || "").trim();
    if(vendor) vendors.add(vendor);
    for(const line of order.lines || []){
      const amount = lineAmount(line);
      if(amount == null) continue;
      priced = true;
      total += amount;
    }
  }
  const money = priced ? moneyText(Math.round(total * 100) / 100) : "0.-";
  box.innerHTML = `<div class="cell"><div class="l">วันนี้ สั่งแล้ว</div><div class="v">${vendors.size} บริษัท</div></div><div class="cell"><div class="l">จำนวนใบ</div><div class="v">${orders.length} ใบ</div></div><div class="cell"><div class="l">ยอดรวมก่อนภาษี</div><div class="v">${esc(money || "0.-")}</div></div>`;
}
function moneyText(n){
  const v = Number(n);
  if(!Number.isFinite(v) || v <= 0) return "";
  const rounded = Math.round(v * 100) / 100;
  if(Math.abs(rounded - Math.round(rounded)) < 1e-9) return Math.round(rounded).toLocaleString("en-US") + ".-";
  return rounded.toLocaleString("en-US", {minimumFractionDigits:2, maximumFractionDigits:2});
}
function thumbHtml(row){
  if(!row || !row.photo) return "";
  const label = String(row.bcode || "").trim();
  return `<button type="button" class="thumb-btn" data-photo="${esc(row.photo)}" aria-label="ดูรูปเต็ม${label ? " " + esc(label) : ""}"><img class="thumb" alt="" loading="lazy" src="${esc(row.photo)}" onerror="this.closest('button').remove()"/></button>`;
}
function thumbCell(row){
  const thumb = thumbHtml(row);
  return thumb ? `<div class="col-thumb">${thumb}</div>` : "";
}
function openPhoto(src){
  const url = String(src || "").trim();
  if(!url) return;
  const img = document.getElementById("photoImg");
  img.alt = "รูปสินค้า";
  img.src = url;
  document.getElementById("photo").hidden = false;
}
function closePhoto(){
  const box = document.getElementById("photo");
  if(!box || box.hidden) return;
  box.hidden = true;
  document.getElementById("photoImg").removeAttribute("src");
}
function staleFlagLabel(row){
  const reasons = (row && row.draft && row.draft.stale_reasons) || [];
  const labels = reasons.map(staleReasonLabel).filter(Boolean);
  return labels.length ? labels.join(" · ") : "ข้อมูลเปลี่ยน";
}
function flagHtml(row){
  const parts = [];
  if(row && row.vendor_blocked) parts.push(`<div class="flag unavailable">บริษัทนี้สินค้าหมด</div>`);
  if(row && row.refresh_warn) parts.push(`<div class="flag unavailable">${esc(row.refresh_warn)}</div>`);
  if(row && row.draft && row.draft.stale){
    parts.push(`<div class="flag draft-stale" data-draft-stale="${esc(rowKey(row))}">${esc(staleFlagLabel(row))}</div>`);
  } else if(row && row.iclow_id){
    parts.push(`<div class="flag draft-stale" data-draft-stale="${esc(rowKey(row))}" hidden></div>`);
  }
  const mark = row && row.release;
  if(mark && mark.label){
    const kind = mark.kind === "reorder" ? "reorder" : "switch";
    const dot = kind === "reorder" ? "🔵" : "🟠";
    parts.push(`<div class="flag ${kind}">${dot} ${esc(mark.label)}</div>`);
  }
  return parts.join("");
}
function tradeButton(bcode){
  const code = String(bcode || "").trim();
  if(!code) return "";
  return `<button type="button" class="peer-btn" data-trade="${esc(code)}">Insight / ประวัติ</button>`;
}
function clearManagePlace(details){
  if(!details) return;
  details.classList.remove("drop-up");
  const menu = details.querySelector(".manage-menu");
  if(!menu) return;
  menu.style.top = "";
  menu.style.left = "";
  menu.style.width = "";
}
function closeManageMenus(except){
  document.querySelectorAll("details.manage[open]").forEach(el => {
    if(el === except) return;
    el.removeAttribute("open");
    clearManagePlace(el);
  });
}
function placeManageMenu(details){
  if(!details || !details.open) return;
  const menu = details.querySelector(".manage-menu");
  const summary = details.querySelector("summary");
  if(!menu || !summary) return;
  const gap = 4;
  const pad = 8;
  const maxW = Math.min(240, window.innerWidth - pad * 2);
  menu.style.width = Math.max(summary.offsetWidth, Math.min(maxW, Math.max(menu.scrollWidth, 180))) + "px";
  const width = menu.offsetWidth;
  const rect = summary.getBoundingClientRect();
  const mh = menu.offsetHeight;
  const spaceBelow = window.innerHeight - rect.bottom - gap;
  const spaceAbove = rect.top - gap;
  const openUp = mh > spaceBelow && spaceAbove > spaceBelow;
  details.classList.toggle("drop-up", openUp);
  let left = rect.right - width;
  left = Math.max(pad, Math.min(left, window.innerWidth - width - pad));
  menu.style.left = left + "px";
  if(openUp){
    menu.style.top = Math.max(pad, rect.top - gap - mh) + "px";
  }else{
    menu.style.top = Math.min(rect.bottom + gap, Math.max(pad, window.innerHeight - mh - pad)) + "px";
  }
}
function viewHintText(view){
  return view === "product"
    ? "กรณีพิเศษ — เปลี่ยนเจ้าหนี้ สินค้าหมด หรือเลือกสินค้าแทน · สั่งปกติใช้ตามบริษัท"
    : "สั่งตามเจ้าหนี้ — เลือกสินค้า ปรับจำนวน แล้วสร้าง PO · ตามสินค้าใช้เมื่อต้องเปลี่ยนเจ้าหนี้ สินค้าหมด หรือสินค้าแทน";
}
function syncViewHint(){
  const el = document.getElementById("viewHint");
  if(el) el.textContent = viewHintText(state.view);
}
function locationBits(row){
  const hq = String(row.hq_location != null ? row.hq_location : (row.location1 || "")).trim();
  const syp = String(row.syp_location || "").trim();
  const bits = [];
  if(hq) bits.push("HQ " + esc(hq));
  if(syp) bits.push("SYP " + esc(syp));
  return bits;
}
function productMeta(row, {locations=true}={}){
  const bits = [];
  const model = String(row.model || "").trim();
  const pcode = String(row.pcode || "").trim();
  const mcode = String(row.mcode || "").trim();
  const brand = String(row.brand || "").trim();
  if(model) bits.push("ชื่อรุ่น " + esc(model));
  if(pcode) bits.push("เบอร์แท้ " + esc(pcode));
  if(mcode) bits.push("เบอร์โรงงาน " + esc(mcode));
  if(brand) bits.push("ยี่ห้อ " + esc(brand));
  const where = locations ? locationBits(row) : [];
  if(where.length) bits.push("ที่เก็บ " + where.join(" · "));
  const cost = moneyText(row.cost);
  if(cost) bits.push("ทุน " + cost);
  return bits.length ? `<div class="meta">${bits.join(" · ")}</div>` : "";
}
function productCellHtml(row, extras, {locations=true}={}){
  const last = row.last_date
    ? `<div class="meta">เคยสั่ง ${esc(row.last_date)}${Number(row.bills) > 0 ? " · " + esc(String(row.bills)) + " บิล" : ""}</div>`
    : "";
  const thumb = thumbHtml(row);
  return `<div class="col-product"><div class="product-main">${thumb}<div class="product-text"><div class="code"><span class="sku">${esc(row.bcode||"—")}</span>${copyBtnHtml(row.bcode)}${esc(row.descr||"")}</div>${productMeta(row, {locations})}${last}${extras || ""}</div></div></div>`;
}
function nameCellHtml(row, extras){
  return productCellHtml(row, extras);
}
function codesCellHtml(row){
  return productMeta(row);
}
function vendorLabelHtml(row, {freshText=true}={}){
  const tip = vendorTitleTip(row);
  const fresh = freshText && vendorFresh(row) ? " · เจ้าหนี้ใหม่" : "";
  const blocked = row && row.vendor_blocked ? " · ไม่มีสินค้า" : "";
  const label = vendorTitle(row) || "—";
  return `<div class="meta vendor-short" data-vendor-label${tip ? ` title="${esc(tip)}"` : ""}>${esc(label)}${fresh}${blocked}</div>`;
}
function vendorCellHtml(row, {freshText=true}={}){
  return `<div class="col-company">${vendorLabelHtml(row, {freshText})}</div>`;
}
function companyStatusCellHtml(row, statusBits, {freshText=true, fallbackVendor=""}={}){
  const vendor = row && (String(row.vendor || "").trim() || String(row.vendor_name || "").trim())
    ? vendorLabelHtml(row, {freshText})
    : (fallbackVendor || `<div class="meta vendor-short">—</div>`);
  const status = (statusBits || []).filter(Boolean).join("");
  return `<div class="col-company">${vendor}${status || `<span class="meta">—</span>`}</div>`;
}
function statusCellHtml(bits){
  const body = (bits || []).filter(Boolean).join("") || `<span class="meta">—</span>`;
  return `<div class="col-company">${body}</div>`;
}
function supplierLabel(s){
  const name = String(s.name || "").trim();
  const acct = String(s.acctno || "").trim();
  const bits = [];
  if(name) bits.push(name);
  if(acct && acct !== name) bits.push(acct);
  if(!bits.length) bits.push(acct || "—");
  if(s.unavailable) bits.push("ไม่มีสินค้า");
  if(s.fresh) bits.push("เจ้าหนี้ใหม่");
  else if(Number(s.bills) > 0) bits.push(String(s.bills) + " บิล");
  if(!s.fresh && s.last_date) bits.push(String(s.last_date));
  return bits.join(" · ");
}
function vendorFresh(row){
  return (row.suppliers || []).some(s => s.fresh && String(s.acctno || "") === String(row.vendor || ""));
}
function selectedUnit(row){
  return String(row.order_ui || row.ui || row.ui1 || "").trim();
}
function unitHtml(row){
  const ui1 = String(row.ui1 || "").trim();
  const ui2 = String(row.ui2 || "").trim();
  const mtp = Number(row.mtp2);
  const current = selectedUnit(row);
  if(!ui1 || !ui2 || !(mtp > 1) || ui1 === ui2) return "";
  const smallOn = current === ui1 || !current ? " on" : "";
  const largeOn = current === ui2 ? " on" : "";
  return `<div class="unit-pick" role="group" aria-label="หน่วย ${esc(row.bcode || "")}">
    <button type="button" class="unit${smallOn}" data-unit="${esc(rowKey(row))}" data-u="${esc(ui1)}">${esc(ui1)}</button>
    <button type="button" class="unit${largeOn}" data-unit="${esc(rowKey(row))}" data-u="${esc(ui2)}">${esc(ui2)} ×${esc(qtyText(mtp))}</button>
  </div>`;
}
function supplierSelect(row){
  const key = esc(rowKey(row));
  const options = row.suppliers || [];
  const blocked = !!row.vendor_blocked;
  const opts = options.map(s => {
    const selected = !blocked && !s.unavailable && String(row.vendor || "") === String(s.acctno || "") ? " selected" : "";
    return `<option value="${esc(s.acctno || "")}"${selected}>${esc(supplierLabel(s))}</option>`;
  }).join("");
  const empty = options.length && !blocked ? "" : `<option value="">เลือกเจ้าหนี้</option>`;
  const ap = row.apOpen
    ? apEditorHtml(rowKey(row), row)
    : `<button type="button" class="peer-btn" data-new-ap="${key}">เลือกเจ้าหนี้ใหม่</button>`;
  return `<label class="vendor-pick">เจ้าหนี้<select data-pick="${key}" aria-label="เจ้าหนี้ ${esc(row.bcode || "")}">${empty}${opts}</select></label>${ap}`;
}
function apEditorHtml(key, row){
  return `<div class="ap-search"><input type="search" data-apq="${esc(key)}" placeholder="ค้นรหัสหรือชื่อเจ้าหนี้" value="${esc(row.apQ || "")}" enterkeyhint="search" autocomplete="off"/><div data-aphits="${esc(key)}">${apHitsHtml(row, key)}</div></div>`;
}
function apHitsHtml(row, key){
  const q = String(row.apQ || "").trim();
  if(q.length < 2) return `<div class="meta">พิมพ์อย่างน้อย 2 ตัว</div>`;
  if(row.apQuery !== q) return spinner("กำลังหาเจ้าหนี้…");
  if(!(row.apHits || []).length) return `<div class="meta">ไม่พบเจ้าหนี้</div>`;
  return row.apHits.map(v => `<button type="button" class="ap-hit" data-ap-use="${esc(key)}" data-acct="${esc(v.acctno || "")}" data-name="${esc(v.name || "")}"><span class="sku">${esc(v.acctno || "")}</span>${esc(v.name || "")}</button>`).join("");
}
function apRowFromKey(key){
  if(key === "catalog") return state.catalogPick;
  return findRow(key);
}
function orderableVendor(row){
  return !!(row && row.confirmable && STAMP && row.vendor && !row.vendor_blocked);
}
function productTools(row){
  if(!row || !row.bcode) return {actions:"", extra:""};
  const key = esc(rowKey(row));
  const vendorLabel = row.vendor ? "เปลี่ยนเจ้าหนี้" : "เลือกเจ้าหนี้";
  const stock = (STAMP && row.source === "iclow" && row.iclow_id && row.vendor && !row.vendor_blocked)
    ? `<button type="button" class="peer-btn" data-block="${esc(String(row.iclow_id))}" data-bcode="${esc(row.bcode||"")}">บริษัทนี้สินค้าหมด</button>`
    : "";
  const back = (STAMP && row.vendor_blocked && row.vendor)
    ? (row.iclow_id && row.source === "iclow"
        ? `<button type="button" class="peer-btn" data-unblock="${esc(String(row.iclow_id))}" data-bcode="${esc(row.bcode||"")}">สั่งย้ำเจ้าเดิม</button>`
        : `<button type="button" class="peer-btn" data-clear-block="${esc(row.bcode||"")}" data-acct="${esc(row.vendor||"")}">สั่งย้ำเจ้าเดิม</button>`)
    : "";
  const canStamp = STAMP && row.source === "iclow" && row.iclow_id;
  const cancel = canStamp
    ? `<button type="button" class="peer-btn warn" data-cancel-waiting="${esc(String(row.iclow_id))}" data-bcode="${esc(row.bcode||"")}">ยกเลิก</button>`
    : "";
  const dismiss = canStamp
    ? `<button type="button" class="peer-btn warn" data-dismiss="${esc(String(row.iclow_id))}" data-bcode="${esc(row.bcode||"")}">นำออก</button>`
    : "";
  const removeExtra = (STAMP && !row.iclow_id && row.bcode && (row.source === "catalog" || row.source === "peer" || row.source === "history"))
    ? `<button type="button" class="peer-btn warn" data-remove-extra="${esc(row.bcode||"")}">นำออก</button>`
    : "";
  const lowEdit = lowStockEdit(row);
  const manage = `<details class="manage"><summary>จัดการ</summary><div class="manage-menu"><button type="button" class="peer-btn" data-vendors="${key}">${esc(vendorLabel)}</button>${stock}${back}<button type="button" class="peer-btn" data-peers="${key}">สินค้าแทน</button>${lowEdit}${cancel}${dismiss}${removeExtra}</div></details>`;
  return {
    actions: `<div class="line-actions">${manage}${tradeButton(row.bcode)}</div>`,
    extra: `<div class="col-extra"><div class="peers" data-vendorbox="${key}" hidden></div><div class="peers" data-peerbox="${key}" hidden></div></div>`,
  };
}
function linesHead(mode){
  const check = mode === "pick" ? `<span class="col-check" aria-hidden="true"></span>` : "";
  const company = mode === "order" ? "บริษัท / สถานะรับ"
    : "บริษัท / สถานะ";
  const stock = (mode === "hold" || mode === "order") ? "" : `<span class="col-stock">คงเหลือ</span>`;
  return `<div class="lines-head">${check}<span class="col-product">สินค้า</span><span class="col-company">${company}</span>${stock}<span class="col-qty">จำนวนสั่ง</span><span class="col-acts">จัดการ</span></div>`;
}
function linesTable(mode, body){
  if(!body) return "";
  return `<div class="lines-table mode-${esc(mode)}">${linesHead(mode)}${body}</div>`;
}
function draftStatusText(row){
  const d = row && row.draft;
  if(!d) return "";
  if(d.saving) return "กำลังบันทึก…";
  if(d.error) return d.error_message || "บันทึกไม่สำเร็จ";
  if(d.stale) return staleFlagLabel(row);
  if(d.saved) return "บันทึกแล้ว";
  return "";
}
function draftStatusClass(row){
  const d = row && row.draft;
  if(!d) return "";
  if(d.error || d.stale) return " warn";
  if(d.saved && !d.saving) return " ok";
  return "";
}
function draftRowKey(row){
  if(!row) return "";
  if(row.iclow_id) return "iclow:" + row.iclow_id;
  if(row.bcode) return "bcode:" + row.bcode;
  return "";
}
function draftSaveUrl(row){
  if(row && row.iclow_id) return "/hq-po/api/drafts/" + encodeURIComponent(row.iclow_id);
  if(row && row.bcode) return "/hq-po/api/drafts/extra/" + encodeURIComponent(row.bcode);
  return "";
}
function canDraftSave(row){
  if(!STAMP || !row) return false;
  if(row.iclow_id) return true;
  return !!(row.bcode && (row.source === "catalog" || row.source === "peer" || row.source === "history"));
}
function findDraftRow(id){
  if(!id) return null;
  if(id.startsWith("iclow:")){
    const want = id.slice(6);
    return (state.items || []).find(item => String(item.iclow_id) === want) || null;
  }
  if(id.startsWith("bcode:")){
    const want = id.slice(6);
    return (state.items || []).find(item => !item.iclow_id && String(item.bcode || "") === want) || null;
  }
  return (state.items || []).find(item => String(item.iclow_id) === id) || null;
}
function draftStatusHtml(row){
  if(!(row && STAMP && canDraftSave(row))) return "";
  const text = draftStatusText(row);
  return `<div class="draft-status${draftStatusClass(row)}" data-draft-status="${esc(rowKey(row))}">${esc(text)}</div>`;
}
function paintDraftStatus(row){
  if(!row || !canDraftSave(row)) return;
  const el = document.querySelector(`[data-draft-status="${CSS.escape(rowKey(row))}"]`);
  if(el){
    el.textContent = draftStatusText(row);
    el.className = "draft-status" + draftStatusClass(row);
  }
  const flag = document.querySelector(`[data-draft-stale="${CSS.escape(rowKey(row))}"]`);
  if(flag){
    const stale = !!(row.draft && row.draft.stale);
    flag.hidden = !stale;
    flag.textContent = stale ? staleFlagLabel(row) : "";
  }
}
function scheduleDraftSave(row){
  if(!canDraftSave(row)) return;
  const id = draftRowKey(row);
  if(!id) return;
  clearTimeout(draftTimers[id]);
  row.draft = Object.assign({}, row.draft || {}, {saving: true, saved: false, error: false});
  paintDraftStatus(row);
  draftTimers[id] = setTimeout(() => saveDraft(row), 450);
}
function flushPendingDrafts(){
  if(!STAMP) return;
  const ids = Object.keys(draftTimers);
  for(const id of ids){
    clearTimeout(draftTimers[id]);
    delete draftTimers[id];
    const row = findDraftRow(id);
    if(row) saveDraft(row);
  }
}
async function saveDraft(row){
  if(!canDraftSave(row)) return;
  const qty = orderQty(row);
  if(!(qty > 0)){
    row.draft = Object.assign({}, row.draft || {}, {saving: false, saved: false, error: false});
    paintDraftStatus(row);
    return;
  }
  if(!row.iclow_id && !row.vendor){
    row.draft = Object.assign({}, row.draft || {}, {saving: false, saved: false, error: false});
    paintDraftStatus(row);
    return;
  }
  const id = draftRowKey(row);
  const url = draftSaveUrl(row);
  if(!id || !url) return;
  clearTimeout(draftTimers[id]);
  delete draftTimers[id];
  const seq = (draftSeq[id] || 0) + 1;
  draftSeq[id] = seq;
  row.draft = Object.assign({}, row.draft || {}, {saving: true, saved: false, error: false});
  paintDraftStatus(row);
  const body = {
    qty,
    vendor: row.vendor || "",
    vendor_name: row.vendor_name || "",
    ui: selectedUnit(row) || "",
  };
  const draftL = draftQtymin(row);
  if(draftL != null) body.qtymin = draftL;
  if(!row.iclow_id) body.source = row.source || "catalog";
  try {
    const res = await fetch(url, {
      method: "PUT",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(body),
      // Survive refresh / service switch while the request is in flight.
      keepalive: true,
    });
    const data = await res.json().catch(() => ({}));
    if(draftSeq[id] !== seq) return;
    if(!res.ok) throw new Error(data.message || "บันทึกไม่สำเร็จ");
    row.draft = Object.assign({}, data.draft || {}, {saving: false, saved: true, error: false, error_message: ""});
    paintDraftStatus(row);
  } catch (err) {
    if(draftSeq[id] !== seq) return;
    row.draft = Object.assign({}, row.draft || {}, {
      saving: false,
      saved: false,
      error: true,
      error_message: (err && err.message) || "บันทึกไม่สำเร็จ",
    });
    paintDraftStatus(row);
  }
}
async function removeExtraDraft(bcode){
  const code = String(bcode || "").trim();
  if(!code || !STAMP) return;
  const name = code ? ` ${code}` : "";
  if(!confirm(`นำออก${name} ออกจากรายการรอสั่ง?\nจะล้าง Draft ของสินค้านี้`)) return;
  setBusy(true, "กำลังนำออก…");
  let failed = null;
  try {
    const res = await fetch("/hq-po/api/drafts/extra/" + encodeURIComponent(code), {method:"DELETE"});
    const data = await res.json().catch(()=>({}));
    if(!res.ok) failed = new Error(data.message || "นำออกไม่สำเร็จ");
  } catch (err) {
    failed = err;
  } finally {
    setBusy(false);
  }
  if(failed){ alert(failed.message || "นำออกไม่สำเร็จ"); return; }
  state.items = state.items.filter(row => !(!row.iclow_id && String(row.bcode || "") === code));
  renderList();
}
let stockWatchTimer = null;
const REFRESH_WARN = "สินค้านี้ไม่เข้าเงื่อนไขสั่งซื้อแล้ว";
function snapshotWorkState(){
  const snap = new Map();
  for(const row of state.items || []){
    if(!row) continue;
    const key = rowKey(row);
    if(!key) continue;
    snap.set(key, {
      picked: !!row.picked,
      order_qty: row.order_qty,
      order_ui: row.order_ui,
      vendor: row.vendor,
      vendor_name: row.vendor_name,
      order_qtymin: row.order_qtymin,
      row,
    });
  }
  return snap;
}
function applyWorkSnap(row, prev){
  if(!row || !prev) return;
  if(prev.order_qty != null && prev.order_qty !== "") row.order_qty = prev.order_qty;
  if(prev.order_ui) row.order_ui = prev.order_ui;
  if(prev.vendor != null && String(prev.vendor).trim()){
    row.vendor = prev.vendor;
    if(prev.vendor_name != null) row.vendor_name = prev.vendor_name;
  }
  if(prev.order_qtymin != null && prev.order_qtymin !== "") row.order_qtymin = prev.order_qtymin;
  row.picked = !!prev.picked;
}
function liveRowQualifies(row){
  return !!(row && row.confirmable && String(row.vendor || "").trim() && !row.vendor_blocked);
}
function restoreWorkState(snap, liveKeys){
  if(!snap) return;
  const live = liveKeys || new Set();
  const seen = new Set();
  for(const row of state.items || []){
    if(!row) continue;
    const key = rowKey(row);
    if(key) seen.add(key);
    const prev = snap.get(key);
    if(!prev) continue;
    const stillThere = live.has(key);
    const liveOk = stillThere && liveRowQualifies(row);
    applyWorkSnap(row, prev);
    if(prev.picked && !liveOk){
      row.refresh_warn = REFRESH_WARN;
      row.confirmable = true;
    } else {
      delete row.refresh_warn;
    }
    haystack(row);
  }
  const kept = [];
  for(const [key, prev] of snap){
    if(!prev || !prev.picked || seen.has(key) || live.has(key)) continue;
    const code = String((prev.row && prev.row.bcode) || "").trim();
    const same = code ? (state.items || []).find(row => String(row.bcode || "").trim() === code) : null;
    if(same){
      const liveOk = live.has(rowKey(same)) && liveRowQualifies(same);
      applyWorkSnap(same, prev);
      same.picked = true;
      if(!liveOk){
        same.refresh_warn = REFRESH_WARN;
        same.confirmable = true;
      }
      haystack(same);
      continue;
    }
    const row = Object.assign({}, prev.row);
    applyWorkSnap(row, prev);
    row.picked = true;
    row.confirmable = true;
    row.refresh_warn = REFRESH_WARN;
    haystack(row);
    kept.push(row);
  }
  if(kept.length) state.items = (state.items || []).concat(kept);
}
function lineCanPick(row){
  return orderableVendor(row) || !!(row && row.picked && STAMP && String(row.vendor || "").trim());
}
function captureListFocus(){
  const el = document.activeElement;
  if(!el || !el.getAttribute) return null;
  const qty = el.getAttribute("data-qty");
  if(qty) return {attr: "data-qty", key: qty, start: el.selectionStart, end: el.selectionEnd};
  const low = el.getAttribute("data-l");
  if(low) return {attr: "data-l", key: low, start: el.selectionStart, end: el.selectionEnd};
  return null;
}
function restoreListFocus(focus){
  if(!focus || !focus.key) return;
  const el = document.querySelector(`input[${focus.attr}="${CSS.escape(focus.key)}"]`);
  if(!el) return;
  el.focus();
  if(typeof el.setSelectionRange === "function" && focus.start != null){
    try { el.setSelectionRange(focus.start, focus.end == null ? focus.start : focus.end); } catch (err) {}
  }
}
function orderSheetOpen(){
  const el = document.getElementById("sheet");
  return !!(el && !el.hidden);
}
function mergeLiveRows(rows){
  const next = (rows || []).filter(validBcode);
  for(const row of next) haystack(row);
  const keepExtra = state.items.filter(row => {
    if(!row) return false;
    if(row.source === "insight") return false;
    const key = rowKey(row);
    return !!key && !next.some(n => rowKey(n) === key);
  });
  const keepInsight = state.items.filter(row => row && row.source === "insight");
  state.items = next.concat(keepExtra).concat(keepInsight);
  return new Set(next.map(row => rowKey(row)).filter(Boolean));
}
async function softReloadStock(reason){
  if(state.busy || state.loading || orderSheetOpen()) return;
  const y = window.scrollY;
  const focus = captureListFocus();
  const snap = snapshotWorkState();
  try {
    const res = await fetch("/hq-po/api/suggest");
    if(!res.ok) return;
    const data = await res.json();
    const liveKeys = mergeLiveRows(data.items || []);
    if(state.source === "ai" || state.insightLoaded){
      state.insightLoaded = false;
      const insightKeys = await loadInsight(true, true);
      if(insightKeys){
        for(const key of insightKeys) liveKeys.add(key);
      } else {
        for(const row of state.items || []){
          if(row && row.source === "insight") liveKeys.add(rowKey(row));
        }
      }
    }
    restoreWorkState(snap, liveKeys);
    renderList();
    window.scrollTo(0, y);
    restoreListFocus(focus);
  } catch (err) {
    // Keep the open list; next poll retries.
  }
}
function armStockWatch(){
  if(stockWatchTimer) clearInterval(stockWatchTimer);
  stockWatchTimer = setInterval(() => {
    if(document.visibilityState !== "visible") return;
    if(state.tab !== "order") return;
    softReloadStock("poll");
  }, 45000);
}
document.addEventListener("visibilitychange", () => {
  if(document.visibilityState === "hidden"){
    flushPendingDrafts();
    return;
  }
  softReloadStock("visible");
});
window.addEventListener("pagehide", flushPendingDrafts);
armStockWatch();
function qtyCell(row){
  if(!((row.confirmable || row.picked) && STAMP)){
    const unit = String(row.ui || "").trim();
    return `<div class="qty">${esc(qtyText(row.qty))}${unit ? `<span class="meta">${esc(unit)}</span>` : ""}</div>`;
  }
  const units = unitHtml(row);
  const unitLabel = units ? "" : `<span class="meta">${esc(selectedUnit(row))}</span>`;
  return `<div class="qty-edit"><div class="qty-row"><input class="qty-in" data-qty="${esc(rowKey(row))}" inputmode="decimal" enterkeyhint="done" value="${esc(qtyText(orderQty(row)))}" aria-label="จำนวน ${esc(row.bcode||"")}"/>${unitLabel}${units}</div>${draftStatusHtml(row)}</div>`;
}
function liveLowStock(row){
  if(!row || row.hq_qtymin == null || row.hq_qtymin === "") return null;
  const L = Number(row.hq_qtymin);
  return Number.isFinite(L) ? L : null;
}
function lowStockCurrentText(row){
  const L = liveLowStock(row);
  if(L == null) return "";
  if(L < 0) return "ไม่สั่งซ้ำ";
  return qtyText(L);
}
function draftQtymin(row){
  if(!row || row.order_qtymin == null || row.order_qtymin === "") return null;
  const n = Number(row.order_qtymin);
  if(!Number.isFinite(n) || n <= 0) return null;
  const cur = liveLowStock(row);
  if(cur != null && Math.abs(cur - n) < 1e-9) return null;
  return n;
}
function lowStockInputValue(row){
  if(row && row.order_qtymin != null && row.order_qtymin !== ""){
    const n = Number(row.order_qtymin);
    if(Number.isFinite(n) && n > 0) return qtyText(n);
  }
  const L = liveLowStock(row);
  if(L != null && L > 0) return qtyText(L);
  return "";
}
function lowStockLabel(row){
  const text = lowStockCurrentText(row);
  if(!text) return "";
  return `<span>L ${esc(text)}</span>`;
}
function lowStockEdit(row){
  if(!STAMP || !row || !row.bcode) return "";
  const current = lowStockCurrentText(row) || "—";
  const placeholder = liveLowStock(row) != null && liveLowStock(row) < 0 ? "ตั้ง L ใหม่" : "";
  return `<div class="manage-item low-edit-wrap"><span class="meta">L ปัจจุบัน: ${esc(current)}</span><label class="low-edit">แก้ไขค่า L <input class="qty-in low-in" data-l="${esc(rowKey(row))}" inputmode="decimal" enterkeyhint="done" value="${esc(lowStockInputValue(row))}" placeholder="${esc(placeholder)}" aria-label="สต็อกต่ำ ${esc(row.bcode||"")}"/></label></div>`;
}
function stockRecovered(row){
  const hq = Number(row.hq_qtyoh2);
  const L = Number(row.hq_qtymin);
  // HQ ≤ L still qualifies for รอสั่ง — only flag when HQ is above L.
  return Number.isFinite(hq) && Number.isFinite(L) && L > 0 && hq > L;
}
function stockLineHtml(row){
  const bits = [];
  if(row.company_qtyoh2 != null){
    const incoming = Number(row.incoming_qty);
    const incomingText = incoming > 0 ? ` · ค้างรับ ${esc(qtyText(incoming))}` : "";
    const packs = Number(row.mtp2);
    const ui2 = String(row.ui2 || "").trim();
    const packText = packs > 1 && ui2
      ? ` · ${esc(qtyText(Number(row.company_qtyoh2) / packs))} ${esc(ui2)}` : "";
    bits.push(`<span>คงเหลือรวม ${esc(qtyText(row.company_qtyoh2))} · HQ ${esc(qtyText(row.hq_qtyoh2))} / SYP ${esc(qtyText(row.syp_qtyoh2))}${packText}${incomingText}</span>`);
  }
  const low = lowStockLabel(row);
  if(low) bits.push(low);
  if(stockRecovered(row)) bits.push(`<span class="stock-ok">HQ เกิน L</span>`);
  if(!bits.length) return "";
  return `<div class="meta stock-row">${bits.join("")}</div>`;
}
function stockCellHtml(row){
  const bits = [];
  if(row.hq_qtyoh2 != null || row.syp_qtyoh2 != null || row.company_qtyoh2 != null){
    const loc = text => text ? `<span class="loc">${esc(text)}</span>` : "";
    bits.push(`<div class="stock-pair"><div><span class="lbl">HQ</span>${esc(qtyText(row.hq_qtyoh2))}${loc(row.hq_location)}</div><div><span class="lbl">SYP</span>${esc(qtyText(row.syp_qtyoh2))}${loc(row.syp_location)}</div></div>`);
    const extra = [];
    if(row.company_qtyoh2 != null) extra.push(`รวม ${esc(qtyText(row.company_qtyoh2))}`);
    const incoming = Number(row.incoming_qty);
    if(incoming > 0) extra.push(`ค้างรับ ${esc(qtyText(incoming))}`);
    const packs = Number(row.mtp2);
    const ui2 = String(row.ui2 || "").trim();
    if(packs > 1 && ui2 && row.company_qtyoh2 != null){
      extra.push(`${esc(qtyText(Number(row.company_qtyoh2) / packs))} ${esc(ui2)}`);
    }
    if(extra.length) bits.push(`<div class="meta">${extra.join(" · ")}</div>`);
  }
  const low = lowStockLabel(row);
  if(low) bits.push(`<div class="meta stock-row">${low}</div>`);
  if(stockRecovered(row)) bits.push(`<div class="meta stock-ok">HQ เกิน L</div>`);
  if(!bits.length) return `<div class="col-stock"><span class="meta">—</span></div>`;
  return `<div class="col-stock">${bits.join("")}</div>`;
}
function lineHtml(row, mode){
  const pick = mode === "pick";
  const check = !pick ? "" : (lineCanPick(row)
    ? `<input type="checkbox" data-key="${esc(rowKey(row))}" data-vendor="${esc(row.vendor||"")}" aria-label="เลือก ${esc(row.bcode||"")}"${row.picked ? " checked" : ""}/>`
    : `<input type="checkbox" disabled/>`);
  const tools = productTools(row);
  const recovered = stockRecovered(row) ? " recovered" : "";
  const checkCol = pick ? `<div class="col-check">${check}</div>` : "";
  return `<div class="line${pick ? "" : " plain"}${pick && row.picked ? " picked" : ""}${recovered}" id="line-${esc(rowKey(row))}">
    ${checkCol}
    ${productCellHtml(row, "", {locations:false})}
    ${companyStatusCellHtml(row, [orderAdviceHtml(row), flagHtml(row), priorHtml(row)])}
    ${stockCellHtml(row)}
    <div class="col-qty">${qtyCell(row)}${recHtml(row)}</div>
    <div class="col-acts">${tools.actions || ""}</div>
    ${tools.extra || ""}
  </div>`;
}
function selectAllHtml(rows){
  const selectable = (rows || []).filter(lineCanPick);
  if(!selectable.length) return "";
  const all = selectable.every(row => row.picked);
  return `<label class="select-all"><input type="checkbox" data-select-all aria-label="เลือกทั้งหมด"${all ? " checked" : ""}/>เลือกทั้งหมด</label>`;
}
function applyPicked(box, on){
  box.checked = on;
  const row = findRow(box.dataset.key || "");
  if(row) row.picked = on;
  const line = box.closest(".line");
  if(line) line.classList.toggle("picked", on);
}
function syncSelectAll(){
  document.querySelectorAll("#list input[data-select-all]").forEach(box => {
    const card = box.closest(".card");
    if(!card) return;
    const boxes = [...card.querySelectorAll("input[type=checkbox][data-key]:not(:disabled)")];
    const n = boxes.filter(item => item.checked).length;
    box.checked = boxes.length > 0 && n === boxes.length;
    box.indeterminate = n > 0 && n < boxes.length;
  });
}
function syncDock(){
  const open = state.view === "vendor" && state.vendorKey != null;
  const n = open ? document.querySelectorAll("#list input[type=checkbox][data-key]:checked").length : 0;
  const dock = document.getElementById("dock");
  const show = !!(STAMP && n && !state.busy);
  dock.hidden = !show;
  document.body.classList.toggle("has-dock", show);
  if(show) document.getElementById("dockConfirm").textContent = `ดูใบส่งเจ้าหนี้ ${n} รายการ`;
}
function scheduleRender(label, delay){
  clearTimeout(searchTimer);
  if(state.loading){
    showSearchStatus("กำลังโหลดรายการรอสั่ง…");
    document.getElementById("list").innerHTML = spinner("กำลังโหลดรายการรอสั่ง…");
    syncDock();
    return;
  }
  if(label){
    showSearchStatus(label);
    document.getElementById("list").innerHTML = spinner(label);
    syncDock();
  }
  searchTimer = setTimeout(() => {
    requestAnimationFrame(() => {
      renderList();
      hideSearchStatus();
    });
  }, delay || 0);
}
function vendorGroups(items){
  const groups = new Map();
  for(const row of items){
    const key = row.vendor || "";
    if(!groups.has(key)) groups.set(key, {vendor:key, vendor_name:row.vendor_name || "", lines:[]});
    const g = groups.get(key);
    if(!g.vendor_name && row.vendor_name) g.vendor_name = row.vendor_name;
    g.lines.push(row);
  }
  return [...groups.values()].sort((a,b) => {
    const blank = (a.vendor?0:1) - (b.vendor?0:1);
    if(blank) return blank;
    if(state.vendorSort === "count"){
      const byCount = b.lines.length - a.lines.length;
      if(byCount) return byCount;
    }
    return vendorTitle(a).localeCompare(vendorTitle(b),"th");
  });
}
function syncVendorSort(){
  document.getElementById("vendorSort").hidden = !(state.view === "vendor" && state.vendorKey == null);
}
function setVendorSort(sort){
  state.vendorSort = sort === "name" ? "name" : "count";
  document.getElementById("sortCount").classList.toggle("on", state.vendorSort === "count");
  document.getElementById("sortName").classList.toggle("on", state.vendorSort === "name");
  if(state.view === "vendor" && state.vendorKey == null) scheduleRender("กำลังจัดรายการ…", 0);
}
function sameVendor(row, acct, name){
  const v = String(row.vendor || "").trim();
  const n = String(row.vendor_name || "").trim();
  if(!acct && !name) return !v;
  if(acct && (v === acct || n === acct)) return true;
  if(name && (v === name || n === name)) return true;
  return false;
}
function vendorHitHtml(){
  const q = state.q.trim();
  if(state.vendorQuery !== q) return spinner("กำลังหาเจ้าหนี้…");
  if(!state.vendorHits.length) return '<div class="empty">ไม่พบเจ้าหนี้</div>';
  return state.vendorHits.map(v => `<button type="button" class="vendor-card" data-vendor-history="${esc(v.acctno || "")}" data-vendor-name="${esc(v.name || "")}"><span class="title">${esc(v.name ? v.name + " · " + v.acctno : v.acctno)}</span><span class="badge">เคยสั่ง</span></button>`).join("");
}
function scheduleVendorSearch(){
  clearTimeout(vendorTimer);
  const q = state.q.trim();
  if(q.length < 2){ state.vendorHits = []; state.vendorQuery = ""; return; }
  vendorTimer = setTimeout(() => lookupVendors(q), 200);
}
async function lookupVendors(q){
  state.vendorQuery = q;
  try {
    const res = await fetch("/hq-po/api/vendors?q=" + encodeURIComponent(q));
    const data = await res.json().catch(() => ({}));
    if(state.q.trim() !== q) return;
    state.vendorHits = res.ok ? (data.vendors || []) : [];
  } catch (err) {
    if(state.q.trim() !== q) return;
    state.vendorHits = [];
  }
  renderList();
}
function historyButton(){
  if(!state.vendorKey || state.historyLoaded[state.vendorKey]) return "";
  const label = state.historyLoading ? "กำลังโหลดสินค้าที่เคยสั่ง…" : "ดูสินค้าที่เคยสั่งจากเจ้าหนี้นี้";
  return `<button type="button" class="history-btn" data-load-history="${esc(state.vendorKey)}"${state.historyLoading ? " disabled" : ""}>${esc(label)}</button>`;
}
function addProductControl(kind){
  if(kind === "primary") return `<button type="button" class="order-btn" data-add-product>เพิ่มสินค้าจากรหัสนี้</button>`;
  if(kind === "vendor") return `<button type="button" class="history-btn" data-add-product>เพิ่มสินค้าที่ไม่อยู่ในรายการ</button>`;
  return `<button type="button" class="add-quiet" data-add-product>ไม่ใช่สินค้าที่ต้องการ? เพิ่มจากรหัสอื่น</button>`;
}
function mergeRows(rows){
  const have = new Set(state.items.map(row => String(row.bcode || "")).filter(Boolean));
  const add = (rows || []).filter(row => row.bcode && !have.has(String(row.bcode)));
  for(const row of add) haystack(row);
  if(add.length) state.items = state.items.concat(add);
  return add.length;
}
async function loadVendorInsight(acct){
  if(!acct || state.insightLoaded || state.vendorInsight === acct) return;
  state.vendorInsight = acct;
  try {
    const res = await fetch("/hq-po/api/vendors/" + encodeURIComponent(acct) + "/insight");
    if(!res.ok || state.vendorKey !== acct) return;
    const data = await res.json();
    if(mergeRows(data.items || [])) renderList();
  } catch (err) {
  }
}
async function loadVendorHistory(acct){
  if(!acct || state.historyLoaded[acct] || state.historyLoading) return;
  state.historyLoading = true;
  renderList();
  try {
    const res = await fetch("/hq-po/api/vendors/" + encodeURIComponent(acct) + "/ordered");
    const data = await res.json().catch(() => ({}));
    if(!res.ok) throw new Error(data.message || "โหลดสินค้าที่เคยสั่งไม่ได้");
    if(data.vendor_name) state.vendorName = state.vendorName || data.vendor_name;
    mergeRows(data.items || []);
    state.historyLoaded[acct] = true;
  } catch (err) {
    alert(err.message || "โหลดสินค้าที่เคยสั่งไม่ได้");
  } finally {
    state.historyLoading = false;
    renderList();
  }
}
function showVendor(acct, name, historyOnly){
  state.view = "vendor";
  state.vendorKey = acct || "";
  state.vendorName = name || "";
  state.historyOnly = !!historyOnly;
  document.getElementById("viewVendor").classList.add("on");
  document.getElementById("viewProduct").classList.remove("on");
  syncVendorSort();
  renderList();
  if(acct && !historyOnly) loadVendorInsight(acct);
  if(acct && historyOnly) loadVendorHistory(acct);
}
function renderList(){
  syncVendorSort();
  const y = window.scrollY;
  const host = document.getElementById("list");
  if(state.loading){
    showSearchStatus("กำลังโหลดรายการรอสั่ง…");
    host.innerHTML = spinner("กำลังโหลดรายการรอสั่ง…");
    syncDock();
    return;
  }
  const items = state.items.filter(match);
  const typing = document.activeElement && document.activeElement.id === "q";
  const q = state.q.trim();
  if(state.view==="product"){
    if(!items.length && q.length >= 2){
      if(state.vendorQuery !== q) scheduleVendorSearch();
      host.innerHTML = `<div class="card" style="padding:12px"><div class="meta">ไม่พบในรายการรอสั่ง</div>${addProductControl("primary")}</div>${vendorHitHtml()}`;
    } else {
      const extra = items.length && q ? addProductControl("quiet") : (!items.length ? addProductControl("vendor") : "");
      host.innerHTML = items.length
        ? `<div class="card"><h2><span class="title">สินค้า</span><span class="count">${items.length} รายการ</span></h2>${linesTable("product", items.map(row => lineHtml(row, "product")).join(""))}</div>${extra}`
        : `<div class="empty">ไม่มีรายการ</div>${extra}`;
    }
    syncDock();
    if(!typing) window.scrollTo(0, y);
    return;
  }
  if(state.vendorKey == null){
    const groups = vendorGroups(items);
    if(!groups.length && q.length >= 2){
      if(state.vendorQuery !== q) scheduleVendorSearch();
      host.innerHTML = `<div class="card" style="padding:12px"><div class="meta">ไม่พบในรายการรอสั่ง</div>${addProductControl("primary")}</div>${vendorHitHtml()}`;
    } else {
      host.innerHTML = groups.length
        ? groups.map(g => {
            const tip = vendorTitleTip(g);
            return `<button type="button" class="vendor-card" data-open-vendor="${esc(g.vendor)}"${tip ? ` title="${esc(tip)}"` : ""}><span class="title">${esc(vendorTitle(g))}</span><span class="badge">${g.lines.length}</span></button>`;
          }).join("")
        : `<div class="empty">ไม่มีรายการ</div>${addProductControl("vendor")}`;
    }
    syncDock();
    if(!typing) window.scrollTo(0, y);
    return;
  }
  const lines = items.filter(row => sameVendor(row, state.vendorKey, state.vendorName) && match(row));
  const named = state.items.find(row => sameVendor(row, state.vendorKey, state.vendorName));
  const title = state.vendorKey
    || (named ? vendorTitle(named) : "")
    || state.vendorName
    || "ต้องเลือกเจ้าหนี้";
  const waiting = lines.filter(row => row.source !== "insight" && row.source !== "history");
  const ai = lines.filter(row => row.source === "insight");
  const past = lines.filter(row => row.source === "history");
  const section = (label, rows) => rows.length
    ? `<div class="card"><h2><span class="title">${esc(label)}</span><span class="count">${rows.length} รายการ</span></h2>${selectAllHtml(rows)}${linesTable("pick", rows.map(row => lineHtml(row, "pick")).join(""))}</div>`
    : "";
  const body = state.historyOnly
    ? (past.length ? section("เคยสั่ง", past) : (state.historyLoading ? spinner("กำลังโหลดสินค้าที่เคยสั่ง…") : ""))
    : `${section("รอสั่ง", waiting)}${section("AI", ai)}${past.length ? section("เคยสั่ง", past) : ""}`;
  host.innerHTML = `<button type="button" class="back" data-vendor-back>เจ้าหนี้ทั้งหมด</button><div class="card"><h2><span class="title">${esc(title)}</span></h2></div>${body}${historyButton()}${addProductControl("vendor")}`;
  syncSelectAll();
  syncDock();
  if(!typing) window.scrollTo(0, y);
}
function setView(view){
  state.view = view;
  state.vendorKey = null;
  state.vendorName = "";
  state.historyOnly = false;
  document.getElementById("viewVendor").classList.toggle("on", view==="vendor");
  document.getElementById("viewProduct").classList.toggle("on", view==="product");
  syncViewHint();
  syncVendorSort();
  scheduleRender("กำลังจัดรายการ…", 0);
}
function openVendorOrder(row){
  if(!row || !row.vendor) return;
  row.picked = true;
  state.q = "";
  state.vendorHits = [];
  state.vendorQuery = "";
  const q = document.getElementById("q");
  if(q) q.value = "";
  showVendor(row.vendor || "", row.vendor_name || "", false);
  const line = document.getElementById("line-" + rowKey(row));
  if(line) line.scrollIntoView({block:"center"});
}
function afterVendorChange(row){
  // ตามบริษัท: keep the open company; the line leaves this list for the new vendor.
  scheduleDraftSave(row);
  if(state.view === "vendor" && state.vendorKey != null){
    row.picked = false;
    renderList();
    return;
  }
  openVendorOrder(row);
}
function setSource(source){
  state.source = source;
  for(const [id, val] of [["srcAll","all"],["srcIclow","iclow"],["srcAi","ai"]]){
    document.getElementById(id).classList.toggle("on", source===val);
  }
  if(source === "ai") loadInsight();
  else scheduleRender("กำลังจัดรายการ…", 0);
}
async function loadInsight(force, deferRender){
  if(state.insightLoaded && !force){
    scheduleRender("กำลังจัดรายการ…", 0);
    return;
  }
  if(state.insightLoading) return;
  const gen = insightGen;
  state.insightLoading = true;
  setInsight("กำลังโหลดคำแนะนำ AI…");
  if(state.source === "ai" && !force){
    document.getElementById("list").innerHTML = spinner("กำลังโหลดคำแนะนำ AI…");
  }
  try {
    const res = await fetch("/hq-po/api/insight" + (force ? "?refresh=1" : ""));
    if(gen !== insightGen) return;
    if(!res.ok){ setInsight(""); return; }
    const data = await res.json();
    const extra = data.items || [];
    for(const row of extra) haystack(row);
    const waiting = state.items.filter(row => row.source !== "insight");
    state.items = waiting.concat(extra);
    state.insightLoaded = true;
    if(!deferRender) renderList();
    return new Set(extra.filter(validBcode).map(row => rowKey(row)).filter(Boolean));
  } catch (err) {
  } finally {
    if(gen === insightGen){
      state.insightLoading = false;
      setInsight("");
    }
  }
}
async function loadSuggest(){
  const host = document.getElementById("list");
  state.loading = true;
  state.insightLoaded = false;
  state.insightLoading = false;
  insightGen += 1;
  clearTimeout(searchTimer);
  showSearchStatus("กำลังโหลดรายการรอสั่ง…");
  host.innerHTML = spinner("กำลังโหลดรายการรอสั่ง…");
  syncDock();
  try {
    const res = await fetch("/hq-po/api/suggest");
    if(!res.ok){
      state.loading = false;
      hideSearchStatus();
      host.innerHTML = '<div class="empty">โหลดรายการไม่ได้</div>';
      return;
    }
    const data = await res.json();
    state.items = (data.items || []).filter(validBcode);
    for(const row of state.items) haystack(row);
    state.loading = false;
    hideSearchStatus();
    renderList();
    if(state.source === "ai") loadInsight();
  } catch (err) {
    state.loading = false;
    hideSearchStatus();
    host.innerHTML = '<div class="empty">โหลดรายการไม่ได้</div>';
  }
}
function checkedRows(){
  return [...document.querySelectorAll("#list input[type=checkbox][data-key]:checked")]
    .map(box => findRow(box.dataset.key || ""))
    .filter(Boolean);
}
function linePayload(row){
  const meta = Object.assign({}, row.propose_meta || {});
  if(row.parts9_qty) meta.parts9_qty = row.parts9_qty;
  const body = {qty: orderQty(row), vendor: row.vendor || "", ui: selectedUnit(row), propose_meta: Object.keys(meta).length ? meta : null};
  const draftL = draftQtymin(row);
  if(draftL != null) body.qtymin = draftL;
  if(row.iclow_id) body.iclow_id = row.iclow_id;
  else body.bcode = row.bcode;
  return body;
}
async function postVendor(vendor, picked){
  const sample = picked[0];
  const res = await fetch("/hq-po/api/orders", {
    method:"POST",
    headers:{"Content-Type":"application/json"},
    body: JSON.stringify({
      vendor: vendor,
      vendor_name: sample.vendor_name || "",
      lines: picked.map(linePayload),
    }),
  });
  const data = await res.json().catch(()=>({}));
  if(!res.ok) throw new Error(data.message || "สั่งซื้อไม่สำเร็จ");
  return data;
}
function staleReasonLabel(code){
  if(code === "qty") return "เปลี่ยนยอดสั่ง";
  if(code === "vendor") return "เปลี่ยนเจ้าหนี้";
  if(code === "product") return "เปลี่ยนข้อมูลสินค้า";
  return code || "ข้อมูลเปลี่ยน";
}
async function warnStaleDrafts(rows){
  const ids = [];
  for(const row of rows || []){
    if(row && row.iclow_id) ids.push(row.iclow_id);
  }
  if(!ids.length) return true;
  let items = [];
  try {
    const res = await fetch("/hq-po/api/drafts/check", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({iclow_ids: ids}),
    });
    const data = await res.json().catch(() => ({}));
    if(res.ok) items = data.items || [];
  } catch (err) {
    items = [];
  }
  const byId = new Map(items.map(row => [Number(row.iclow_id), row]));
  const stale = [];
  for(const row of rows || []){
    if(!row || !row.iclow_id) continue;
    const hit = byId.get(Number(row.iclow_id));
    if(hit){
      row.draft = Object.assign({}, row.draft || {}, {
        stale: !!hit.stale,
        stale_reasons: hit.stale_reasons || [],
      });
      paintDraftStatus(row);
      if(hit.stale) stale.push({row, hit});
    } else if(row.draft && row.draft.stale){
      stale.push({row, hit: row.draft});
    }
  }
  if(!stale.length) return true;
  const lines = stale.map(({row, hit}) => {
    const reasons = (hit.stale_reasons || (row.draft && row.draft.stale_reasons) || []).map(staleReasonLabel).join(" · ");
    return `${row.bcode || row.iclow_id}${reasons ? " — " + reasons : ""}`;
  });
  return confirm("ข้อมูลบนรายการรอสั่งเปลี่ยนไปแล้ว:\n" + lines.join("\n") + "\n\nยืนยันสั่งซื้อต่อหรือไม่?");
}
function preflightReasonLabel(code){
  if(code === "recommend_changed") return "จำนวนแนะนำเปลี่ยน";
  if(code === "stock_covered") return "สต็อก/ค้างรับครบแล้ว ไม่ต้องสั่ง";
  if(code === "has_incoming") return "มีค้างรับ";
  if(code === "above_l") return "HQ เกิน L";
  return code || "ข้อมูลเปลี่ยน";
}
async function warnConfirmStock(rows){
  const payload = [];
  for(const row of rows || []){
    if(!row || !row.confirmable || orderQty(row) <= 0) continue;
    payload.push({
      bcode: row.bcode || "",
      iclow_id: row.iclow_id || null,
      qty: orderQty(row),
      source: row.source || (row.iclow_id ? "iclow" : "catalog"),
    });
  }
  if(!payload.length) return true;
  let data = {};
  try {
    const res = await fetch("/hq-po/api/orders/preflight", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({lines: payload}),
    });
    data = await res.json().catch(() => ({}));
    if(!res.ok){
      return confirm((data.message || "ตรวจสต็อกล่าสุดไม่สำเร็จ") + "\n\nยืนยันสั่งซื้อต่อหรือไม่?");
    }
  } catch (err) {
    return confirm("ตรวจสต็อกล่าสุดไม่สำเร็จ\n\nยืนยันสั่งซื้อต่อหรือไม่?");
  }
  if(data.stock_ok === false){
    return confirm((data.message || "อ่านสต็อกไม่สำเร็จ") + "\n\nยืนยันสั่งซื้อต่อหรือไม่?");
  }
  const changed = (data.items || []).filter(item => item && item.changed);
  if(!changed.length) return true;
  const lines = changed.map(item => {
    const reasons = item.change_reasons || [];
    const bits = reasons.map(preflightReasonLabel).filter(Boolean);
    const live = `HQ ${qtyText(item.hq_qtyoh2)}` +
      (item.hq_qtymin != null ? ` / L ${qtyText(item.hq_qtymin)}` : "") +
      ` · SYP ${qtyText(item.syp_qtyoh2)}` +
      (Number(item.incoming_qty) > 0 ? ` · ค้างรับ ${qtyText(item.incoming_qty)}` : "");
    let rec = "";
    if(item.recommend_qty != null) rec = `แนะนำใหม่ ${qtyText(item.recommend_qty)}`;
    else if(reasons.includes("stock_covered")) rec = "ไม่แนะนำสั่งแล้ว";
    const head = rec
      ? `${item.bcode}: สั่ง ${qtyText(item.requested_qty)} → ${rec}`
      : `${item.bcode}: สั่ง ${qtyText(item.requested_qty)}`;
    return `${head} (${live})${bits.length ? " — " + bits.join(" · ") : ""}`;
  });
  return confirm("สต็อกหรือยอดค้างรับเปลี่ยนแล้ว:\n" + lines.join("\n") + "\n\nยืนยันสั่งซื้อต่อหรือไม่?");
}
async function confirmRows(rows){
  if(state.busy) return;
  const byVendor = new Map();
  for(const row of rows){
    if(!row || !row.confirmable) continue;
    const key = row.vendor || "";
    if(!byVendor.has(key)) byVendor.set(key, []);
    byVendor.get(key).push(row);
  }
  if(!byVendor.size){ alert("เลือกรายการและใส่จำนวน"); return; }
  const flat = [...byVendor.values()].flat();
  const okDraft = await warnStaleDrafts(flat);
  if(!okDraft) return;
  const okStock = await warnConfirmStock(flat);
  if(!okStock) return;
  const docs = [];
  const skipped = [];
  let failed = null;
  setBusy(true, "กำลังบันทึกใบสั่งซื้อ…");
  try{
    for(const [vendor, picked] of byVendor){
      const data = await postVendor(vendor, picked);
      if(data.docno) docs.push(data.docno);
      for(const row of data.skipped || []) skipped.push(row);
    }
  }catch(err){
    failed = err;
  }finally{
    setBusy(false);
  }
  if(failed){
    alert(failed.message || "สั่งซื้อไม่สำเร็จ");
    await loadSuggest();
    return;
  }
  closeSheet();
  let msg = "สั่งแล้ว " + docs.filter(Boolean).join(", ");
  if(skipped.length){
    msg += "\nข้ามรายการที่อยู่ในใบสั่งซื้อแล้ว: " + skipped.map(row => {
      const code = row.bcode || "";
      return row.docno ? code + " (" + row.docno + ")" : code;
    }).join(", ");
  }
  alert(msg);
  await loadSuggest();
}
function groupsOf(rows){
  const groups = new Map();
  for(const row of rows){
    if(!row || !row.confirmable || orderQty(row) <= 0) continue;
    const key = row.vendor || "";
    if(!groups.has(key)) groups.set(key, {vendor:key, vendor_name:row.vendor_name, docno:row.docno||"", docdate:row.docdate||"", lines:[]});
    groups.get(key).lines.push(row);
  }
  return [...groups.values()];
}
function sheetPayload(){
  return {
    groups: groupsOf(state.sheet).map(g => ({
      vendor: g.vendor,
      vendor_name: g.vendor_name || "",
      docno: g.docno || "",
      docdate: g.docdate || "",
      lines: g.lines.map(row => ({
        bcode: row.bcode || "",
        descr: row.descr || "",
        qty: orderQty(row),
        ui: selectedUnit(row),
        model: row.model || "",
        brand: row.brand || "",
        pcode: row.pcode || "",
        mcode: row.mcode || "",
      })),
    })),
  };
}
function clearShareCache(){
  state.lastShareUrl = "";
  state.lastShareExpires = 604800;
}
function showVariant(variant){
  const next = variant === "full" ? "full" : "simple";
  if(state.variant !== next) clearShareCache();
  state.variant = next;
  document.getElementById("varSimple").classList.toggle("on", state.variant==="simple");
  document.getElementById("varFull").classList.toggle("on", state.variant==="full");
  const html = (state.forms && state.forms[state.variant + "_html"]) || "";
  document.getElementById("sheetBody").innerHTML = html
    ? `<div class="sheet-preview">${html}</div>`
    : '<div class="empty">ไม่มีแบบฟอร์ม</div>';
}
function setSheetMode(saved){
  state.sheetSaved = !!saved;
  document.getElementById("sheetCommit").hidden = !!saved;
  document.getElementById("sheetFootNote").textContent = saved
    ? "ใบที่บันทึกแล้ว — กดเปิด PDF คัดลอกลิงก์แชร์ หรือพิมพ์ได้"
    : "ตรวจใบแล้วกดบันทึกว่าสั่งแล้ว";
}
async function loadSheetForms(){
  document.getElementById("sheetBody").innerHTML = spinner("กำลังจัดใบสั่งซื้อ…");
  state.forms = null;
  clearShareCache();
  try {
    const res = await fetch("/hq-po/api/sheet", {
      method:"POST",
      headers:{"Content-Type":"application/json"},
      body: JSON.stringify(sheetPayload()),
    });
    const data = await res.json().catch(()=>({}));
    if(!res.ok) throw new Error(data.message || "จัดใบสั่งซื้อไม่สำเร็จ");
    state.forms = data;
    showVariant(state.variant);
  } catch (err) {
    document.getElementById("sheetBody").innerHTML = `<div class="empty">${esc(err.message || "จัดใบสั่งซื้อไม่สำเร็จ")}</div>`;
  }
}
function currentSheetText(){
  return (state.forms && state.forms[state.variant + "_text"]) || "";
}
function openSheet(rows, opts){
  const picked = (rows||[]).filter(row => row && row.confirmable && orderQty(row) > 0);
  if(!picked.length){ alert("เลือกรายการและใส่จำนวน"); return; }
  state.sheet = picked;
  setSheetMode(!!(opts && opts.saved));
  document.getElementById("sheet").hidden = false;
  window.scrollTo(0,0);
  loadSheetForms();
}
function closeSheet(){
  state.sheet = [];
  const el = document.getElementById("sheet");
  if(el) el.hidden = true;
}
function orderFilterText(value){
  return String(value || "").trim().toLowerCase();
}
function doneQuery(){
  return orderFilterText(state.doneQ);
}
function orderHeaderMatches(order, q){
  return [order.docno, order.vendor_name, order.vendor_acctno].join(" ").toLowerCase().includes(q);
}
function lineMatchesDone(line, q){
  return [line.bcode, line.descr, line.hq_location, line.syp_location].join(" ").toLowerCase().includes(q);
}
function orderVisible(order){
  const q = doneQuery();
  if(!q) return true;
  if(orderHeaderMatches(order, q)) return true;
  return (order.lines || []).some(line => lineMatchesDone(line, q));
}
function orderVisibleLines(order){
  const q = doneQuery();
  const lines = order.lines || [];
  if(!q || orderHeaderMatches(order, q)) return lines;
  return lines.filter(line => lineMatchesDone(line, q));
}
function orderDateText(iso){
  const raw = String(iso || "").trim();
  if(!raw) return "";
  const d = new Date(raw);
  if(Number.isNaN(d.getTime())) return raw.slice(0, 10);
  return new Intl.DateTimeFormat("en-GB", {timeZone:"Asia/Bangkok", day:"2-digit", month:"2-digit", year:"numeric"}).format(d);
}
function bangkokDay(value){
  const raw = String(value || "").trim();
  if(/^\d{4}-\d{2}-\d{2}/.test(raw)) return raw.slice(0, 10);
  const d = new Date(raw);
  if(Number.isNaN(d.getTime())) return "";
  return new Intl.DateTimeFormat("en-CA", {timeZone:"Asia/Bangkok", year:"numeric", month:"2-digit", day:"2-digit"}).format(d);
}
function todayBangkok(){
  return new Intl.DateTimeFormat("en-CA", {timeZone:"Asia/Bangkok", year:"numeric", month:"2-digit", day:"2-digit"}).format(new Date());
}
function ageDays(value){
  const day = bangkokDay(value);
  if(!day) return null;
  const from = Date.parse(day + "T00:00:00Z");
  const today = Date.parse(todayBangkok() + "T00:00:00Z");
  if(Number.isNaN(from) || Number.isNaN(today)) return null;
  return Math.max(0, Math.round((today - from) / 86400000));
}
function ageText(days){
  if(days == null) return "";
  if(days === 0) return "ค้างวันนี้";
  return "ค้าง " + days + " วัน";
}
function sortByDay(rows, key, newest){
  return rows.slice().sort((a, b) => {
    const da = bangkokDay(a[key]);
    const db = bangkokDay(b[key]);
    if(!da && !db) return 0;
    if(!da) return 1;
    if(!db) return -1;
    if(da === db) return 0;
    return newest ? (da < db ? 1 : -1) : (da < db ? -1 : 1);
  });
}
function renderOrders(){
  const host = document.getElementById("orders");
  const all = state.orders || [];
  if(!all.length){
    host.innerHTML = '<div class="empty">ยังไม่มีใบสั่งซื้อ</div>';
    return;
  }
  const orders = sortByDay(all.filter(orderVisible), "ordered_at", state.orderSort !== "old");
  if(!orders.length){
    host.innerHTML = '<div class="empty">ไม่พบใบสั่งซื้อตามตัวกรอง</div>';
    return;
  }
  const filtering = doneQuery();
  const summary = filtering ? `<p class="count">${orders.length} ใบ</p>` : "";
  host.innerHTML = summary + orders.map(order => {
    const badge = order.receive_label==="รับแล้ว" ? "done" : "wait";
    const lines = orderVisibleLines(order).map(line => {
      const rec = line.receive || {};
      const pi = rec.pimas_billno ? ` · PI ${esc(rec.pimas_billno)}` : (rec.rcvdno ? ` · ${esc(rec.rcvdno)}` : "");
      const canReturn = STAMP && line.line_id && !rec.received && !rec.unknown;
      const lineCancel = canReturn
        ? `<button type="button" class="ghost" data-cancel-line="${esc(order.order_id)}" data-line="${esc(line.line_id)}" data-bcode="${esc(line.bcode||"")}">ยกเลิกบรรทัด</button>`
        : "";
      const noStock = canReturn && line.can_mark_unavailable && line.iclow_id
        ? `<button type="button" class="ghost" data-block-ordered="${esc(String(line.iclow_id))}" data-bcode="${esc(line.bcode||"")}">ไม่มีสินค้า</button>`
        : "";
      const acts = (noStock || lineCancel)
        ? `<div class="col-acts"><div class="line-actions">${noStock}${lineCancel}${tradeButton(line.bcode)}</div></div>`
        : `<div class="col-acts"><div class="line-actions">${tradeButton(line.bcode)}</div></div>`;
      const vendorRow = {
        vendor: order.vendor_acctno || line.vendor || "",
        vendor_name: order.vendor_name || line.vendor_name || "",
      };
      const unit = String(line.ui || "").trim();
      const qty = `<div class="qty">${esc(qtyText(line.qty))}${unit ? `<span class="meta">${esc(unit)}</span>` : ""}</div>`;
      return `<div class="line plain">${productCellHtml(line)}${companyStatusCellHtml(vendorRow, [`<div class="meta">${esc(rec.label||"")}${pi}</div>`], {freshText:false})}<div class="col-qty">${qty}</div>${acts}</div>`;
    }).join("");
    const anyReceived = (order.lines||[]).some(line => (line.receive||{}).received);
    const cancel = STAMP && !anyReceived && order.receive_label!=="รับแล้ว"
      ? `<button type="button" class="ghost" data-cancel="${esc(order.order_id)}">ยกเลิกใบนี้</button>` : "";
    const reprint = `<button type="button" data-sheet="${esc(order.order_id)}">พิมพ์</button>`;
    const actions = `<div class="actions">${reprint}${cancel}</div>`;
    const title = order.vendor_acctno || order.vendor_name || "ไม่ระบุเจ้าหนี้";
    const when = orderDateText(order.ordered_at);
    const whenHtml = when ? `<span class="when">วันที่สั่ง ${esc(when)}</span>` : "";
    const n = orderVisibleLines(order).length;
    const open = doneQuery() ? " open" : "";
    const body = lines
      ? linesTable("order", lines)
      : '<div class="line plain"><div class="col-product"><div class="meta">ไม่มีรายการสินค้า</div></div></div>';
    const linesBlock = `<details class="po-lines"${open}><summary>รายการสินค้า ${n} รายการ</summary>${body}</details>`;
    return `<div class="card"><h2><span class="title">${esc(order.docno)} · ${esc(title)}${whenHtml}</span><span class="badge ${badge}">${esc(order.receive_label||"")}</span></h2>${linesBlock}${actions}</div>`;
  }).join("");
}
async function loadOrders(){
  const host = document.getElementById("orders");
  state.ordersLoaded = false;
  host.innerHTML = spinner("กำลังโหลดใบที่สั่งแล้ว…");
  try {
    const res = await fetch("/hq-po/api/orders");
    if(!res.ok){ host.innerHTML = '<div class="empty">โหลดใบที่สั่งแล้วไม่ได้</div>'; return; }
    const data = await res.json();
    state.orders = data.orders || [];
    state.ordersLoaded = true;
    renderToday();
    renderOrders();
  } catch (err) {
    host.innerHTML = '<div class="empty">โหลดใบที่สั่งแล้วไม่ได้</div>';
  }
}
function applyDraftLowStock(row, raw){
  if(!row) return;
  const text = String(raw == null ? "" : raw).trim();
  if(!text){
    delete row.order_qtymin;
    scheduleDraftSave(row);
    return;
  }
  const value = Number(text);
  if(!Number.isFinite(value) || value <= 0){
    alert("สต็อกต่ำ (L) ต้องมากกว่า 0\nถ้าไม่ต้องการสั่งซ้ำ ให้เว้นว่างไว้ หรือกดนำออก");
    const input = document.querySelector(`input[data-l="${CSS.escape(rowKey(row))}"]`);
    if(input) input.value = lowStockInputValue(row);
    return;
  }
  row.order_qtymin = value;
  scheduleDraftSave(row);
}
async function cancelWaiting(iclowId, bcode){
  if(state.busy || !iclowId) return;
  const name = bcode ? ` ${bcode}` : "";
  if(!confirm(`ยกเลิก${name}?\nจะตั้ง CANCELED บนแถว ICLOW นี้เท่านั้น สต็อกต่ำ (L) ไม่เปลี่ยน — ถ้าสต็อกลดลงต่ำกว่า L อีก จะขึ้นรอสั่งใหม่ได้`)) return;
  setBusy(true, "กำลังยกเลิก…");
  let failed = null;
  try {
    const res = await fetch("/hq-po/api/waiting/" + encodeURIComponent(iclowId) + "/cancel", {method:"POST", headers:{"Content-Type":"application/json"}, body:"{}"});
    const data = await res.json().catch(()=>({}));
    if(!res.ok) failed = new Error(data.message || "ยกเลิกไม่สำเร็จ");
  } catch (err) {
    failed = err;
  } finally {
    setBusy(false);
  }
  if(failed){ alert(failed.message || "ยกเลิกไม่สำเร็จ"); return; }
  state.items = state.items.filter(row => !(row.source === "iclow" && String(row.iclow_id) === String(iclowId)));
  renderList();
}
async function dismissWaiting(iclowId, bcode){
  if(state.busy || !iclowId) return;
  const name = bcode ? ` ${bcode}` : "";
  if(!confirm(`นำออก${name}?\nจะตั้งสต็อกต่ำเป็น -1 และสินค้านี้จะไม่ขึ้นในรายการรอสั่งอีก`)) return;
  setBusy(true, "กำลังนำออก…");
  let failed = null;
  let gone = bcode;
  try {
    const res = await fetch("/hq-po/api/waiting/" + encodeURIComponent(iclowId) + "/dismiss", {method:"POST", headers:{"Content-Type":"application/json"}, body:"{}"});
    const data = await res.json().catch(()=>({}));
    if(!res.ok) failed = new Error(data.message || "นำออกไม่สำเร็จ");
    else if(data.bcode) gone = data.bcode;
  } catch (err) {
    failed = err;
  } finally {
    setBusy(false);
  }
  if(failed){ alert(failed.message || "นำออกไม่สำเร็จ"); return; }
  state.items = state.items.filter(row => !(row.source === "iclow" && row.bcode === gone));
  renderList();
}
async function markUnavailable(iclowId, bcode, ordered){
  if(state.busy || !iclowId) return;
  const name = bcode ? ` ${bcode}` : "";
  const word = ordered
    ? `ทำเครื่องหมาย${name} ว่าไม่มีสินค้า แล้วส่งกลับหน้ารอสั่ง?`
    : `ทำเครื่องหมาย${name} ว่าบริษัทนี้สินค้าหมด?`;
  if(!confirm(word)) return;
  setBusy(true, "กำลังทำเครื่องหมาย…");
  let failed = null;
  try {
    const res = await fetch("/hq-po/api/iclow/" + encodeURIComponent(iclowId) + "/unavailable", {method:"POST", headers:{"Content-Type":"application/json"}, body:"{}"});
    const data = await res.json().catch(()=>({}));
    if(!res.ok) failed = new Error(data.message || "ทำเครื่องหมายไม่สำเร็จ");
  } catch (err) {
    failed = err;
  } finally {
    setBusy(false);
  }
  if(failed){ alert(failed.message || "ทำเครื่องหมายไม่สำเร็จ"); return; }
  await loadSuggest();
  if(ordered){
    if(state.ordersLoaded) await loadOrders();
    if(state.holdLoaded) await loadHold();
  }
}
async function clearUnavailable(iclowId, bcode){
  if(state.busy || !iclowId) return;
  const name = bcode ? ` ${bcode}` : "";
  if(!confirm(`สั่งย้ำเจ้าเดิม${name}?\nจะเอาเครื่องหมายบริษัทนี้สินค้าหมดออก แล้วอยู่หน้ารอสั่งนี้ต่อ`)) return;
  setBusy(true, "กำลังสั่งย้ำเจ้าเดิม…");
  let failed = null;
  try {
    const res = await fetch("/hq-po/api/iclow/" + encodeURIComponent(iclowId) + "/available", {method:"POST", headers:{"Content-Type":"application/json"}, body:"{}"});
    const data = await res.json().catch(()=>({}));
    if(!res.ok) failed = new Error(data.message || "สั่งย้ำเจ้าเดิมไม่สำเร็จ");
  } catch (err) {
    failed = err;
  } finally {
    setBusy(false);
  }
  if(failed){ alert(failed.message || "สั่งย้ำเจ้าเดิมไม่สำเร็จ"); return; }
  await loadSuggest();
}
async function clearNamedBlock(bcode, acct){
  if(state.busy || !bcode || !acct) return;
  if(!confirm(`สั่งย้ำเจ้าเดิม ${bcode}?\nจะเอาเครื่องหมายบริษัทนี้สินค้าหมดออก แล้วอยู่หน้ารอสั่งนี้ต่อ`)) return;
  setBusy(true, "กำลังสั่งย้ำเจ้าเดิม…");
  let failed = null;
  try {
    const res = await fetch("/hq-po/api/blocks/clear", {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify({bcode: bcode, acctno: acct})});
    const data = await res.json().catch(()=>({}));
    if(!res.ok) failed = new Error(data.message || "สั่งย้ำเจ้าเดิมไม่สำเร็จ");
  } catch (err) {
    failed = err;
  } finally {
    setBusy(false);
  }
  if(failed){ alert(failed.message || "สั่งย้ำเจ้าเดิมไม่สำเร็จ"); return; }
  state.insightLoaded = false;
  await loadSuggest();
}
async function cancelLine(orderId, lineId, bcode){
  if(state.busy) return;
  const name = bcode ? ` ${bcode}` : "";
  if(!confirm(`ยกเลิก${name} และคืนไปรายการรอสั่ง?`)) return;
  setBusy(true, "กำลังยกเลิกบรรทัด…");
  let failed = null;
  try {
    const res = await fetch(`/hq-po/api/orders/${orderId}/lines/${lineId}/cancel`, {method:"POST", headers:{"Content-Type":"application/json"}, body:"{}"});
    const data = await res.json().catch(()=>({}));
    if(!res.ok) failed = new Error(data.message || "ยกเลิกบรรทัดไม่สำเร็จ");
  } catch (err) {
    failed = err;
  } finally {
    setBusy(false);
  }
  if(failed){ alert(failed.message || "ยกเลิกบรรทัดไม่สำเร็จ"); return; }
  await loadOrders();
  await loadSuggest();
}
async function cancelOrder(id){
  if(state.busy) return;
  if(!confirm("ยกเลิกใบนี้บน ICLOW?")) return;
  setBusy(true, "กำลังยกเลิก…");
  let failed = null;
  try {
    const res = await fetch(`/hq-po/api/orders/${id}/cancel`, {method:"POST", headers:{"Content-Type":"application/json"}, body:"{}"});
    const data = await res.json().catch(()=>({}));
    if(!res.ok) failed = new Error(data.message || "ยกเลิกไม่สำเร็จ");
  } catch (err) {
    failed = err;
  } finally {
    setBusy(false);
  }
  if(failed){ alert(failed.message || "ยกเลิกไม่สำเร็จ"); return; }
  await loadOrders();
  await loadSuggest();
}
document.getElementById("addProduct").onclick = () => openCatalog();
document.getElementById("viewVendor").onclick = () => setView("vendor");
document.getElementById("viewProduct").onclick = () => setView("product");
document.getElementById("sortCount").onclick = () => setVendorSort("count");
document.getElementById("sortName").onclick = () => setVendorSort("name");
document.getElementById("srcAll").onclick = () => setSource("all");
document.getElementById("srcIclow").onclick = () => setSource("iclow");
document.getElementById("srcAi").onclick = () => setSource("ai");
document.getElementById("q").oninput = (e) => {
  state.q = e.target.value;
  scheduleRender(state.loading ? "" : "กำลังค้นหา…", state.loading ? 0 : 180);
};
function setDoneMode(mode){
  const product = mode === "product";
  state.doneMode = product ? "product" : "bill";
  document.getElementById("doneBill").classList.toggle("on", !product);
  document.getElementById("doneProduct").classList.toggle("on", product);
  syncDoneSort();
  renderToday();
  document.getElementById("orders").hidden = product;
  document.getElementById("holdList").hidden = !product;
  if(!state.ordersLoaded) loadOrders();
  else if(!product) renderOrders();
  if(product){
    if(!state.holdLoaded) loadHold();
    else renderHold();
  }
}
function setTab(name){
  state.tab = name;
  document.getElementById("tabOrder").classList.toggle("on", name === "order");
  document.getElementById("tabDone").classList.toggle("on", name === "done");
  const tabAudit = document.getElementById("tabAudit");
  if(tabAudit) tabAudit.classList.toggle("on", name === "audit");
  document.getElementById("orderView").hidden = name !== "order";
  document.getElementById("doneView").hidden = name !== "done";
  const auditView = document.getElementById("auditView");
  if(auditView) auditView.hidden = name !== "audit";
  syncDock();
  if(name === "done") setDoneMode(state.doneMode);
  if(name === "audit"){
    if(!state.trackLoaded) searchTrack({resetPage:true});
    else renderTrack();
  }
}
document.getElementById("tabOrder").onclick = () => setTab("order");
document.getElementById("tabDone").onclick = () => setTab("done");
document.getElementById("tabAudit").onclick = () => setTab("audit");
document.getElementById("doneBill").onclick = () => setDoneMode("bill");
document.getElementById("doneProduct").onclick = () => setDoneMode("product");
const AUDIT_ACTION = {
  dismiss_waiting: "นำออกจากรอสั่งซื้อ",
  cancel_waiting: "ยกเลิกรายการรอสั่งซื้อ",
  edit_qtymin: "แก้ไขค่า L"
};
const TRACK_BADGE = {
  waiting: "wait",
  open: "open",
  partial: "partial",
  received: "received",
  closed: "closed",
  canceled: "canceled",
  dismissed: "dismissed",
  unknown: "unknown"
};
function auditDiff(before, after){
  const b = before && typeof before === "object" ? before : {};
  const a = after && typeof after === "object" ? after : {};
  const keys = Array.from(new Set([...Object.keys(b), ...Object.keys(a)]));
  if(!keys.length) return "";
  return keys.map(k => `${esc(k)}: ${esc(b[k] == null ? "—" : b[k])} → ${esc(a[k] == null ? "—" : a[k])}`).join(" · ");
}
function qtyPair(n, ui){
  const v = (n == null || n === "") ? "—" : String(n);
  return ui ? `${esc(v)} ${esc(ui)}` : esc(v);
}
function dayText(v){
  if(!v) return "—";
  const s = String(v).slice(0, 10);
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2})$/);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : esc(s);
}
function trackQtyLine(row){
  const ui = row.ui || "";
  const st = row.status || "";
  if(st === "waiting"){
    const q = row.open_qty != null && row.open_qty !== "" ? row.open_qty : row.ordered_qty;
    return `รอสั่ง ${qtyPair(q, ui)}`;
  }
  if(st === "open" || st === "partial"){
    return `สั่ง ${qtyPair(row.ordered_qty, ui)} · รับแล้ว ${qtyPair(row.received_qty, ui)} · ค้างรับ ${qtyPair(row.open_qty, ui)}`;
  }
  const parts = [];
  if(Number(row.ordered_qty) > 0) parts.push(`สั่ง ${qtyPair(row.ordered_qty, ui)}`);
  if(Number(row.received_qty) > 0) parts.push(`รับแล้ว ${qtyPair(row.received_qty, ui)}`);
  if(st === "closed" && Number(row.open_qty) > 0) parts.push(`ปิดค้าง ${qtyPair(row.open_qty, ui)}`);
  if((st === "canceled" || st === "dismissed" || st === "unknown") && !parts.length && Number(row.open_qty) > 0){
    parts.push(`จำนวน ${qtyPair(row.open_qty, ui)}`);
  }
  return parts.join(" · ");
}
function trackMetaLines(row){
  const when = [];
  if(row.waiting_at) when.push(`รอสั่ง ${dayText(row.waiting_at)}`);
  if(row.ordered_at) when.push(`สั่ง ${dayText(row.ordered_at)}`);
  if(row.ordered_by) when.push(`ผู้สั่ง ${esc(row.ordered_by)}`);
  const vendor = row.vendor_name
    ? `${row.vendor_name}${row.vendor_acctno ? " · " + row.vendor_acctno : ""}`
    : (row.vendor_acctno || "");
  const who = [];
  if(vendor) who.push(`เจ้าหนี้ ${esc(vendor)}`);
  if(row.docno) who.push(`PO ${esc(row.docno)}`);
  if(row.outstanding_days != null){
    who.push(row.status === "waiting"
      ? `รอ ${esc(row.outstanding_days)} วัน`
      : `ค้าง ${esc(row.outstanding_days)} วัน`);
  }
  return { when: when.join(" · "), who: who.join(" · ") };
}
function syncTrackStatusButtons(){
  const host = document.getElementById("trackStatus");
  if(!host) return;
  const cur = String(state.trackStatus || "");
  host.querySelectorAll("button[data-status]").forEach(btn => {
    btn.classList.toggle("on", (btn.getAttribute("data-status") || "") === cur);
  });
}
function isoDay(d){
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}
const TRACK_RANGE_LABEL = {today:"วันนี้", "7":"7 วันล่าสุด", "30":"30 วันล่าสุด", custom:"กำหนดเอง", all:"ทั้งหมด"};
const TRACK_STATUS_LABEL = {waiting:"รอสั่ง", open:"ค้างรับ", partial:"รับบางส่วน", received:"รับครบ", closed:"ปิดค้างรับ", canceled:"ยกเลิก", dismissed:"นำออก", unknown:"ไม่ทราบสถานะ"};
function setTrackFilterPanel(open){
  const panel = document.getElementById("trackFilterPanel");
  const btn = document.getElementById("trackFilterBtn");
  if(!panel || !btn) return;
  panel.hidden = !open;
  btn.setAttribute("aria-expanded", open ? "true" : "false");
}
function syncTrackActiveFilters(){
  const host = document.getElementById("trackActiveFilters");
  const btn = document.getElementById("trackFilterBtn");
  if(!host) return;
  const chips = [];
  const status = String(state.trackStatus || "").trim();
  if(status) chips.push(`สถานะ: ${TRACK_STATUS_LABEL[status] || status}`);
  const range = String(state.trackRange || "7");
  if(range === "custom"){
    const from = String((document.getElementById("trackFrom") || {}).value || "").trim();
    const to = String((document.getElementById("trackTo") || {}).value || "").trim();
    const span = [from, to].filter(Boolean).join(" – ");
    chips.push(span ? `วันที่: ${span}` : "วันที่: กำหนดเอง");
  } else if(range && range !== "7"){
    chips.push(`ช่วง: ${TRACK_RANGE_LABEL[range] || range}`);
  }
  const vendor = String((document.getElementById("trackVendor") || {}).value || "").trim();
  if(vendor) chips.push(`บริษัท: ${vendor}`);
  host.innerHTML = chips.map(t => `<span class="chip">${esc(t)}</span>`).join("");
  host.hidden = !chips.length;
  if(btn){
    btn.classList.toggle("has-filters", !!vendor);
    const badge = vendor ? `<span class="n">1</span>` : "";
    btn.innerHTML = `ตัวกรอง${badge}`;
  }
}
function syncTrackRangeButtons(){
  const host = document.getElementById("trackRange");
  if(!host) return;
  const cur = String(state.trackRange || "7");
  host.querySelectorAll("button[data-range]").forEach(btn => {
    btn.classList.toggle("on", (btn.getAttribute("data-range") || "") === cur);
  });
  // Preset buttons own the dates; only "กำหนดเอง" shows/edits the inputs.
  const customBox = document.getElementById("trackCustomDates");
  if(customBox) customBox.hidden = cur !== "custom";
  const fromEl = document.getElementById("trackFrom");
  const toEl = document.getElementById("trackTo");
  if(fromEl) fromEl.disabled = cur !== "custom";
  if(toEl) toEl.disabled = cur !== "custom";
  syncTrackActiveFilters();
}
function applyTrackRange(range, opts){
  const mode = String(range || "7");
  state.trackRange = mode;
  const fromEl = document.getElementById("trackFrom");
  const toEl = document.getElementById("trackTo");
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  if(mode === "all"){
    if(fromEl) fromEl.value = "";
    if(toEl) toEl.value = "";
  } else if(mode === "today"){
    const day = isoDay(today);
    if(fromEl) fromEl.value = day;
    if(toEl) toEl.value = day;
  } else if(mode === "7" || mode === "30"){
    const days = mode === "7" ? 6 : 29;
    const from = new Date(today);
    from.setDate(from.getDate() - days);
    if(fromEl) fromEl.value = isoDay(from);
    if(toEl) toEl.value = isoDay(today);
  }
  // custom: leave current date inputs as-is
  syncTrackRangeButtons();
  if(opts && opts.search) searchTrack({resetPage:true});
}
function renderTrackPager(){
  const total = Number(state.trackTotal || 0);
  const size = Number(state.trackPageSize || 50) || 50;
  const pages = Math.max(1, Number(state.trackPages || Math.ceil(total / size) || 1));
  const page = Math.min(Math.max(1, Number(state.trackPage || 1)), pages);
  state.trackPage = page;
  if(!total){
    return `<div class="track-pager"><div class="info">0 รายการ</div><label>แสดง <select id="trackPageSize"><option value="25"${size===25?" selected":""}>25</option><option value="50"${size===50?" selected":""}>50</option><option value="100"${size===100?" selected":""}>100</option></select> / หน้า</label></div>`;
  }
  const from = (page - 1) * size + 1;
  const to = Math.min(page * size, total);
  const btns = [];
  btns.push(`<button type="button" data-track-page="${page - 1}"${page <= 1 ? " disabled" : ""}>‹</button>`);
  const windowSize = 5;
  let start = Math.max(1, page - Math.floor(windowSize / 2));
  let end = Math.min(pages, start + windowSize - 1);
  start = Math.max(1, end - windowSize + 1);
  for(let p = start; p <= end; p++){
    btns.push(`<button type="button" data-track-page="${p}" class="${p === page ? "on" : ""}"${p === page ? " disabled" : ""}>${p}</button>`);
  }
  btns.push(`<button type="button" data-track-page="${page + 1}"${page >= pages ? " disabled" : ""}>›</button>`);
  return `<div class="track-pager">
    <div class="info">${from}–${to} จาก ${total} รายการ</div>
    <label>แสดง <select id="trackPageSize"><option value="25"${size===25?" selected":""}>25</option><option value="50"${size===50?" selected":""}>50</option><option value="100"${size===100?" selected":""}>100</option></select> / หน้า</label>
    <div class="btns">${btns.join("")}</div>
  </div>`;
}
function isHpDocno(docno){
  return /^HP/i.test(String(docno || "").trim());
}
function originalPoButton(row){
  const docno = String((row && row.docno) || "").trim();
  if(!isHpDocno(docno)) return "";
  return `<button type="button" class="track-orig" data-original-po="${esc(docno)}">ดูใบสั่งซื้อต้นฉบับ</button>`;
}
function originalPoCards(rows){
  const seen = new Map();
  for(const row of rows || []){
    const docno = String((row && row.docno) || "").trim();
    if(!isHpDocno(docno) || seen.has(docno)) continue;
    seen.set(docno, row);
  }
  if(!seen.size) return "";
  return `<div class="orig-po-list">${[...seen.values()].map(row => {
    const vendor = row.vendor_name
      ? `${row.vendor_name}${row.vendor_acctno ? " · " + row.vendor_acctno : ""}`
      : (row.vendor_acctno || "");
    const when = row.ordered_at ? dayText(row.ordered_at) : "";
    const bits = [vendor, when].filter(Boolean).join(" · ");
    return `<div class="orig-po-card"><div><div class="title">${esc(row.docno)}</div>${bits ? `<div class="meta">${esc(bits)}</div>` : ""}</div>${originalPoButton(row).replace("track-orig", "orig-po-btn")}</div>`;
  }).join("")}</div>`;
}
function renderTrack(){
  const host = document.getElementById("trackList");
  if(!host) return;
  syncTrackStatusButtons();
  syncTrackRangeButtons();
  syncTrackActiveFilters();
  if(!state.trackLoaded){
    host.innerHTML = '<div class="empty">เลือกช่วงวันที่หรือใส่คำค้นแล้วกดค้นหา — ค่าเริ่มต้น 7 วันล่าสุด</div>';
    if(IS_ADMIN) renderAudit();
    return;
  }
  const warn = state.trackTruncated
    ? `<div class="track-warn">${esc(state.trackTruncatedMessage || "ผลค้นหาถูกจำกัด — อาจมีรายการที่ยังไม่ถูกดึง")}</div>`
    : "";
  const rows = state.trackRows || [];
  if(!rows.length){
    host.innerHTML = `${warn}<div class="empty">ไม่พบรายการตามเงื่อนไข</div>${renderTrackPager()}`;
    if(IS_ADMIN) renderAudit();
    return;
  }
  host.innerHTML = `${warn}${originalPoCards(rows)}<div class="card">${rows.map(row => {
    const badge = TRACK_BADGE[row.status] || "wait";
    const meta = trackMetaLines(row);
    const qty = trackQtyLine(row);
    const recv = row.receive_date
      ? `รับ ${dayText(row.receive_date)}${row.receiver ? " · " + esc(row.receiver) : ""}${row.receive_billno ? " · บิล " + esc(row.receive_billno) : ""}`
      : "";
    const orig = originalPoButton(row);
    return `<div class="track-row" data-track-id="${esc(String(row.iclow_id || ""))}">
      <div class="top"><div class="code"><span class="sku">${esc(row.bcode || "—")}</span> ${esc(row.descr || "")}</div><span class="badge ${badge}">${esc(row.status_label || row.status || "")}</span></div>
      ${meta.when ? `<div class="meta">${meta.when}</div>` : ""}
      ${meta.who ? `<div class="meta">${meta.who}</div>` : ""}
      ${qty ? `<div class="qtyline">${qty}</div>` : ""}
      ${recv ? `<div class="meta">${recv}</div>` : ""}
      ${orig}
    </div>`;
  }).join("")}</div>${renderTrackPager()}`;
  if(IS_ADMIN) renderAudit();
}
async function searchTrack(opts){
  if(state.busy) return;
  const resetPage = !opts || opts.resetPage !== false;
  if(resetPage) state.trackPage = 1;
  const q = String(document.getElementById("trackQ").value || "").trim();
  const vendor = String((document.getElementById("trackVendor") || {}).value || "").trim();
  const status = String(state.trackStatus || "").trim();
  const dateFrom = String(document.getElementById("trackFrom").value || "").trim();
  const dateTo = String(document.getElementById("trackTo").value || "").trim();
  if(!q && !vendor && !status && !dateFrom && !dateTo){
    state.trackRows = [];
    state.trackLoaded = false;
    state.trackTotal = 0;
    state.trackPages = 1;
    state.trackTruncated = false;
    state.trackTruncatedMessage = "";
    renderTrack();
    return;
  }
  const params = new URLSearchParams();
  if(q) params.set("q", q);
  if(vendor) params.set("vendor", vendor);
  if(status) params.set("status", status);
  if(dateFrom) params.set("date_from", dateFrom);
  if(dateTo) params.set("date_to", dateTo);
  params.set("page", String(state.trackPage || 1));
  params.set("page_size", String(state.trackPageSize || 50));
  // Bust short server cache when filters change; reuse it for page flips.
  params.set("refresh", resetPage ? "1" : "0");
  setBusy(true, "กำลังค้นประวัติ…");
  let failed = null;
  try {
    const res = await fetch("/hq-po/api/track?" + params.toString());
    const data = await res.json().catch(()=>({}));
    if(!res.ok) failed = new Error(data.message || "ค้นประวัติไม่สำเร็จ");
    else {
      state.trackRows = data.items || [];
      state.trackTotal = Number(data.total != null ? data.total : data.count || 0);
      state.trackPage = Number(data.page || state.trackPage || 1);
      state.trackPageSize = Number(data.page_size || state.trackPageSize || 50) || 50;
      state.trackPages = Number(data.pages || Math.max(1, Math.ceil(state.trackTotal / state.trackPageSize) || 1));
      state.trackTruncated = !!data.truncated;
      state.trackTruncatedMessage = String(data.truncated_message || "");
      state.trackLoaded = true;
    }
  } catch (err) {
    failed = err;
  } finally {
    setBusy(false);
  }
  if(failed){ alert(failed.message || "ค้นประวัติไม่สำเร็จ"); return; }
  renderTrack();
}
async function openTrackDetail(iclowId){
  if(!iclowId || state.busy) return;
  setBusy(true, "กำลังโหลดไทม์ไลน์…");
  let failed = null;
  let data = null;
  try {
    const res = await fetch("/hq-po/api/track/" + encodeURIComponent(iclowId));
    data = await res.json().catch(()=>({}));
    if(!res.ok) failed = new Error(data.message || "โหลดรายละเอียดไม่สำเร็จ");
  } catch (err) {
    failed = err;
  } finally {
    setBusy(false);
  }
  if(failed){ alert(failed.message || "โหลดรายละเอียดไม่สำเร็จ"); return; }
  state.trackDetail = data;
  const item = data.item || {};
  document.getElementById("trackDetailTitle").textContent = `${item.bcode || "—"} · ${item.status_label || ""}`;
  const detailBits = [];
  if(item.docno) detailBits.push(item.docno);
  if(item.vendor_name || item.vendor_acctno) detailBits.push(item.vendor_name || item.vendor_acctno);
  document.getElementById("trackDetailSub").textContent = detailBits.join(" · ");
  const events = data.timeline || [];
  const audits = data.audits || [];
  let html = events.map(ev => `<div class="ev"><div class="when">${dayText(ev.at)}</div><div class="label">${esc(ev.label || "")}</div><div class="detail">${esc(ev.detail || "")}</div></div>`).join("");
  if(!events.length) html = '<div class="empty">ยังไม่มีไทม์ไลน์</div>';
  if(IS_ADMIN && audits.length){
    html += `<div class="ev"><div class="when">Admin</div><div class="label">Audit Trail</div><div class="detail">${audits.map(row => {
      const when = row.acted_at ? new Date(row.acted_at).toLocaleString("th-TH", {hour12:false}) : "—";
      const action = AUDIT_ACTION[row.action] || row.action || "—";
      return `${esc(when)} · ${esc(action)} · ${esc(row.display_name || row.line_user_id || "—")}`;
    }).join("<br/>")}</div></div>`;
  }
  document.getElementById("trackDetailBody").innerHTML = html;
  const origHost = document.getElementById("trackDetailOrig");
  if(origHost){
    const orig = originalPoButton(item);
    origHost.innerHTML = orig;
    origHost.hidden = !orig;
  }
  document.getElementById("trackDetail").hidden = false;
}
document.getElementById("trackDetailClose").onclick = () => {
  document.getElementById("trackDetail").hidden = true;
};
document.getElementById("trackDetail").addEventListener("click", (e) => {
  const orig = e.target.closest("[data-original-po]");
  if(orig){
    openOriginalPo(orig.getAttribute("data-original-po") || "");
    return;
  }
  if(e.target.id === "trackDetail") document.getElementById("trackDetail").hidden = true;
});
document.getElementById("trackList").addEventListener("click", (e) => {
  const orig = e.target.closest("[data-original-po]");
  if(orig){
    openOriginalPo(orig.getAttribute("data-original-po") || "");
    return;
  }
  const pageBtn = e.target.closest("[data-track-page]");
  if(pageBtn){
    if(pageBtn.disabled) return;
    const next = Number(pageBtn.getAttribute("data-track-page") || 0);
    if(!next || next === state.trackPage) return;
    state.trackPage = next;
    searchTrack({resetPage:false});
    return;
  }
  const row = e.target.closest("[data-track-id]");
  if(!row) return;
  openTrackDetail(row.getAttribute("data-track-id"));
});
document.getElementById("trackList").addEventListener("change", (e) => {
  if(e.target && e.target.id === "trackPageSize"){
    const next = Number(e.target.value || 50);
    state.trackPageSize = (next === 25 || next === 100) ? next : 50;
    searchTrack({resetPage:true});
  }
});
document.getElementById("trackStatus").addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-status]");
  if(!btn) return;
  state.trackStatus = btn.getAttribute("data-status") || "";
  syncTrackStatusButtons();
  syncTrackActiveFilters();
  searchTrack({resetPage:true});
});
document.getElementById("trackRange").addEventListener("click", (e) => {
  const btn = e.target.closest("button[data-range]");
  if(!btn) return;
  applyTrackRange(btn.getAttribute("data-range") || "7", {search:true});
});
document.getElementById("trackFilterBtn").onclick = () => {
  const panel = document.getElementById("trackFilterPanel");
  setTrackFilterPanel(!!(panel && panel.hidden));
};
document.getElementById("trackSearch").onclick = () => {
  setTrackFilterPanel(false);
  syncTrackActiveFilters();
  searchTrack({resetPage:true});
};
document.getElementById("trackQ").addEventListener("keydown", (e) => {
  if(e.key !== "Enter") return;
  e.preventDefault();
  setTrackFilterPanel(false);
  searchTrack({resetPage:true});
});
const trackVendorEl = document.getElementById("trackVendor");
if(trackVendorEl){
  trackVendorEl.addEventListener("input", () => syncTrackActiveFilters());
  trackVendorEl.addEventListener("keydown", (e) => {
    if(e.key !== "Enter") return;
    e.preventDefault();
    setTrackFilterPanel(false);
    syncTrackActiveFilters();
    searchTrack({resetPage:true});
  });
}
["trackFrom","trackTo"].forEach(id => {
  const el = document.getElementById(id);
  if(!el) return;
  el.addEventListener("change", () => {
    if(state.trackRange !== "custom"){
      state.trackRange = "custom";
      syncTrackRangeButtons();
    } else {
      syncTrackActiveFilters();
    }
    if(state.trackLoaded) searchTrack({resetPage:true});
  });
});
document.addEventListener("click", (e) => {
  const panel = document.getElementById("trackFilterPanel");
  const btn = document.getElementById("trackFilterBtn");
  if(!panel || panel.hidden) return;
  if(panel.contains(e.target) || (btn && btn.contains(e.target))) return;
  setTrackFilterPanel(false);
});
document.addEventListener("keydown", (e) => {
  if(e.key !== "Escape") return;
  setTrackFilterPanel(false);
});
applyTrackRange("7");
function renderAudit(){
  const host = document.getElementById("auditList");
  if(!host || !IS_ADMIN) return;
  if(!state.auditLoaded && !state.auditQ){
    host.innerHTML = '<div class="empty">ใส่รหัสสินค้าแล้วกดค้นหา</div>';
    return;
  }
  const rows = state.auditRows || [];
  if(!rows.length){
    host.innerHTML = `<div class="empty">ไม่พบประวัติสำหรับ ${esc(state.auditQ || "")}</div>`;
    return;
  }
  host.innerHTML = rows.map(row => {
    const when = row.acted_at ? new Date(row.acted_at).toLocaleString("th-TH", {hour12:false}) : "—";
    const who = row.display_name || row.line_user_id || "—";
    const uid = row.line_user_id && row.display_name ? row.line_user_id : "";
    const action = AUDIT_ACTION[row.action] || row.action || "—";
    const diff = auditDiff(row.before, row.after);
    return `<div class="audit-row"><div class="who">${esc(who)}${uid ? ` <span class="meta">(${esc(uid)})</span>` : ""}</div><div class="meta">${esc(when)} · ${esc(action)}${row.source ? ` · ${esc(row.source)}` : ""}${row.iclow_id ? ` · ICLOW ${esc(row.iclow_id)}` : ""}</div>${diff ? `<div class="diff">${diff}</div>` : ""}</div>`;
  }).join("");
}
async function searchAudit(){
  if(!IS_ADMIN || state.busy) return;
  const code = String(document.getElementById("auditQ").value || "").trim();
  state.auditQ = code;
  if(!code){
    state.auditRows = [];
    state.auditLoaded = false;
    renderAudit();
    return;
  }
  setBusy(true, "กำลังค้นประวัติ…");
  let failed = null;
  try {
    const res = await fetch("/hq-po/api/audit/" + encodeURIComponent(code));
    const data = await res.json().catch(()=>({}));
    if(!res.ok) failed = new Error(data.message || "ค้นประวัติไม่สำเร็จ");
    else {
      state.auditRows = data.rows || [];
      state.auditLoaded = true;
    }
  } catch (err) {
    failed = err;
  } finally {
    setBusy(false);
  }
  if(failed){ alert(failed.message || "ค้นประวัติไม่สำเร็จ"); return; }
  renderAudit();
}
document.getElementById("auditSearch").onclick = () => searchAudit();
document.getElementById("auditQ").addEventListener("keydown", (e) => {
  if(e.key !== "Enter") return;
  e.preventDefault();
  searchAudit();
});
function syncDoneSort(){
  const newest = (state.doneMode === "product" ? state.holdSort : state.orderSort) !== "old";
  document.getElementById("sortOld").classList.toggle("on", !newest);
  document.getElementById("sortNew").classList.toggle("on", newest);
}
function setDoneSort(dir){
  if(state.doneMode === "product") state.holdSort = dir;
  else state.orderSort = dir;
  syncDoneSort();
  if(state.doneMode === "product") renderHold();
  else if(state.ordersLoaded) renderOrders();
}
document.getElementById("sortOld").onclick = () => setDoneSort("old");
document.getElementById("sortNew").onclick = () => setDoneSort("new");
function holdMatch(row){
  const q = doneQuery();
  if(!q) return true;
  return [row.bcode, row.descr, row.vendor, row.vendor_name, row.docno, row.hq_location, row.syp_location].join(" ").toLowerCase().includes(q);
}
function holdLineHtml(row){
  const id = row.iclow_id;
  const when = [row.docdate, row.docno].filter(Boolean).join(" · ");
  const age = ageText(ageDays(row.docdate));
  const timing = when || age
    ? `<div class="meta">${esc(when)}${when && age ? " · " : ""}${age ? `<span class="badge wait">${esc(age)}</span>` : ""}</div>`
    : "";
  const unit = String(row.ui || "").trim();
  const qty = `<div class="qty">${esc(qtyText(row.qty))}${unit ? `<span class="meta">${esc(unit)}</span>` : ""}</div>`;
  const acts = !STAMP
    ? `<div class="line-actions">${tradeButton(row.bcode)}</div>`
    : (() => {
        const noStock = row.can_mark_unavailable
          ? `<button type="button" class="peer-btn" data-block-ordered="${esc(id)}" data-bcode="${esc(row.bcode||"")}">ไม่มีสินค้า</button>`
          : "";
        const drop = `<button type="button" class="peer-btn warn" data-drop="${esc(id)}" data-bcode="${esc(row.bcode||"")}">ไม่เอาแล้ว</button>`;
        const manage = `<details class="manage"><summary>จัดการ</summary><div class="manage-menu"><button type="button" class="peer-btn" data-release="${esc(id)}" data-kind="switch">เปลี่ยนเจ้าสั่ง</button><button type="button" class="peer-btn" data-release="${esc(id)}" data-kind="reorder">สั่งย้ำเจ้าเดิม</button>${drop}${noStock}</div></details>`;
        return `<div class="line-actions">${manage}${tradeButton(row.bcode)}</div>`;
      })();
  const company = companyStatusCellHtml(
    row,
    [timing],
    {
      freshText: false,
      fallbackVendor: `<div class="meta vendor-short">ไม่ระบุเจ้าหนี้</div>`,
    },
  );
  return `<div class="line plain">
    ${productCellHtml(row)}
    ${company}
    <div class="col-qty">${qty}</div>
    <div class="col-acts">${acts}</div>
  </div>`;
}
function renderHold(){
  const host = document.getElementById("holdList");
  const rows = sortByDay((state.hold || []).filter(holdMatch), "docdate", state.holdSort !== "old");
  if(!state.holdLoaded){
    host.innerHTML = spinner("กำลังโหลดสินค้าที่สั่งแล้ว…");
    return;
  }
  if(!rows.length){
    host.innerHTML = '<div class="empty">ไม่มีสินค้าที่สั่งแล้วและยังไม่รับ</div>';
    return;
  }
  host.innerHTML = `<div class="card">${linesTable("hold", rows.map(holdLineHtml).join(""))}</div>`;
}
async function loadHold(){
  const host = document.getElementById("holdList");
  host.innerHTML = spinner("กำลังโหลดสินค้าที่สั่งแล้ว…");
  try {
    const res = await fetch("/hq-po/api/incoming");
    const data = await res.json().catch(() => ({}));
    if(!res.ok) throw new Error(data.message || "โหลดค้างรับไม่ได้");
    state.hold = data.items || [];
    state.holdLoaded = true;
    renderHold();
  } catch (err) {
    state.holdLoaded = true;
    host.innerHTML = '<div class="empty">โหลดค้างรับไม่ได้</div>';
  }
}
let histGen = 0;
let histCode = "";
let histSite = "hq";
let histTab = "insight";
const HIST_MONTHS = 12;
const HIST_PAGE = 10;
let histListLimit = HIST_PAGE;
let histCache = {insight:null, purchase:null, sales:null, bill:null};
function liveInsight(bcode){
  const code = String(bcode || "").trim();
  const row = (state.items || []).find(item => String(item.bcode || "").trim() === code)
    || (state.hold || []).find(item => String(item.bcode || "").trim() === code)
    || {};
  const ai = Number(row.ai_qty);
  return {
    qtyHq: row.hq_qtyoh2,
    qtySyp: row.syp_qtyoh2,
    company: row.company_qtyoh2,
    incoming: row.incoming_qty,
    ui1: row.ui || row.ui1 || "",
    descr: row.descr || "",
    model: row.model || "",
    aiQty: Number.isFinite(ai) && ai > 0 ? ai : null,
  };
}
function showInsightIdentity(live){
  const name = String((live && live.descr) || "").trim();
  const model = String((live && live.model) || "").trim();
  const nameEl = document.getElementById("histName");
  const modelEl = document.getElementById("histModel");
  nameEl.textContent = name;
  nameEl.hidden = !name;
  modelEl.textContent = model ? "ชื่อรุ่น " + model : "";
  modelEl.hidden = !model;
}
function syncHistChrome(){
  document.getElementById("histHq").classList.toggle("on", histSite !== "syp");
  document.getElementById("histSyp").classList.toggle("on", histSite === "syp");
  document.querySelectorAll("#histTabs [data-hist-tab]").forEach(btn => {
    btn.classList.toggle("on", btn.getAttribute("data-hist-tab") === histTab);
  });
  document.getElementById("histTitle").textContent = histCode
    ? `${histCode} · Insight / ประวัติ · ${histSite.toUpperCase()}`
    : "Insight / ประวัติ";
}
function histNum(v){
  if(v == null || v === "") return null;
  const n = Number(v);
  return Number.isFinite(n) ? n : null;
}
function histPick(...vals){
  for(const v of vals){ if(v != null && v !== "") return v; }
  return null;
}
function histMoney(n){
  const text = moneyText(n);
  return text || "—";
}
function histQty(n, unit){
  if(n == null) return "—";
  return esc(qtyText(n)) + (unit ? " " + esc(unit) : "");
}
function sliceMonthly(series, months){
  const rows = Array.isArray(series) ? series.slice() : [];
  if(!months || months <= 0 || rows.length <= months) return rows;
  return rows.slice(-months);
}
function insightHtml(ins, live){
  const st = (ins && ins.status) || "no_movement";
  if(st === "working") return '<div class="empty">กำลังสร้าง insight…</div>';
  if(st === "no_movement" || !ins || !ins.insight) return '<div class="empty">ไม่มีการเคลื่อนไหวใน 5 ปี</div>';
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
  const unit = String(histPick(stk.unit, purch.order_unit, pol.order_unit, live.ui1, od.ui1, "") || "");
  const qtyHq = histNum(histPick(live.qtyHq, stk.hq, stBlk.qtyoh_hq, pol.qtyoh_hq));
  const qtySyp = histNum(histPick(live.qtySyp, stk.syp, stBlk.qtyoh_syp, pol.qtyoh_syp));
  const qtyTotal = (qtyHq != null || qtySyp != null)
    ? (qtyHq || 0) + (qtySyp || 0)
    : histNum(histPick(live.company, stk.total, stBlk.company_qtyoh));
  const target = histNum(histPick(stk.target, i.safe_holding_qty, pol.safe_holding_qty, holdBlk.safe_holding_qty));
  const reorder = histNum(histPick(stk.reorder_point, ic.rec_qtymin, pol.rec_qtymin, fl.rec_qtymin));
  const lot = histNum(histPick(live.aiQty, stk.suggested_lot, purch.suggested_order_qty, pol.suggested_order_qty, od.order_qty));
  const gap = (qtyTotal != null && target != null && target > qtyTotal) ? (target - qtyTotal) : null;
  const suggest = histNum(histPick(live.aiQty, lot, gap));
  const avg3 = histNum(histPick(sales.avg_3m, dem.monthly_from_90d));
  const avg12 = histNum(histPick(sales.avg_12m, dem.monthly_from_12m, i.typical_monthly_qty, pol.typical_monthly_qty));
  const avgBuy = histNum(histPick(pm.avg_buy, mgDer.avg_buy_12m));
  const avgSell = histNum(histPick(pm.avg_sell, mgDer.avg_sell_12m));
  const marginPct = histNum(histPick(pm.margin_pct, mgDer.realized_pct_12m, pol.margin_pct_12m, mg.list_pct, pol.margin_pct_list));
  const dead = histPick(dash.dead_stock, i.dead_stock, pol.dead_stock, fl.dead_stock);
  let orderStatus = "caution";
  if(dead === "yes") orderStatus = "dead_stock";
  else if(qtyTotal != null && target != null && qtyTotal >= target) orderStatus = "no_order_needed";
  else if(qtyTotal != null && reorder != null && qtyTotal <= reorder) orderStatus = "should_order";
  else if(qtyTotal != null && target != null && qtyTotal < target) orderStatus = "should_order";
  const statusMap = {
    no_order_needed: ["ok", "ยังไม่ต้องสั่ง"],
    should_order: ["order", "ควรสั่งเพิ่ม"],
    caution: ["warn", "ระวัง"],
    dead_stock: ["bad", "Dead Stock"]
  };
  const stInfo = statusMap[orderStatus] || ["warn", orderStatus];
  const recClass = orderStatus === "should_order" ? "" : (orderStatus === "no_order_needed" ? " ok" : (orderStatus === "dead_stock" ? " bad" : " warn"));
  const recText = orderStatus === "should_order"
    ? `ควรสั่งเพิ่ม ${suggest != null ? qtyText(suggest) : "—"}${unit ? " " + unit : ""}`
    : stInfo[1];
  const kpi = (label, value) => `<div class="ikpi"><div class="l">${esc(label)}</div><div class="v">${value}</div></div>`;
  const series = sliceMonthly(ins.monthly_sales || [], HIST_MONTHS);
  const maxBar = Math.max(1, ...series.map(s => Number(s.qty) || 0));
  const bars = series.length ? `<div class="ibars">${series.map(s => {
    const n = Number(s.qty) || 0;
    const h = Math.max(2, Math.round(n / maxBar * 64));
    return `<div class="ibar" title="${esc(qtyText(n))}"><b class="ibar-qty">${esc(qtyText(n))}</b><span style="height:${h}px"></span><em>${esc(String(s.ym || "").slice(5))}</em></div>`;
  }).join("")}</div>` : '<div class="meta">ยังไม่มีกราฟยอดขาย</div>';
  return `${thumbHtml({photo: ins.photo, bcode: ins.bcode})}
    <div class="hist-rec${recClass}">${esc(recText)}</div>
    <h3>สต็อกคงเหลือ</h3>
    <div class="istock">${kpi("รวม", histQty(qtyTotal, unit))}${kpi("HQ", histQty(qtyHq, unit))}${kpi("SYP", histQty(qtySyp, unit))}</div>
    <h3>ยอดขายเฉลี่ย</h3>
    <div class="ikpis">${kpi("เฉลี่ย 3 เดือน", histQty(avg3, unit))}${kpi("เฉลี่ย 12 เดือน", histQty(avg12, unit))}</div>
    <h3>จุดสั่ง / Safety Stock</h3>
    <div class="ikpis">${kpi("จุดสั่งซื้อ", histQty(reorder, unit))}${kpi("Safety Stock", histQty(target, unit))}${kpi("แนะนำสั่ง", histQty(suggest, unit))}</div>
    <h3>กราฟยอดขายย้อนหลัง ${HIST_MONTHS} เดือน</h3>
    ${bars}
    <h3>ราคา / Margin</h3>
    <div class="ikpis">${kpi("ราคาซื้อเฉลี่ย", esc(histMoney(avgBuy)))}${kpi("ราคาขายเฉลี่ย", esc(histMoney(avgSell)))}${kpi("Margin", marginPct == null ? "—" : esc(qtyText(marginPct)) + "%")}</div>
    ${ins.summary ? `<details class="hist-more"><summary>ดูสรุปเพิ่มเติม</summary><div class="meta" style="margin-top:8px">${esc(ins.summary)}</div></details>` : ""}`;
}
function partyLabel(row){
  const name = String((row && row.acctname) || "").trim();
  const acct = String((row && row.acctno) || "").trim();
  if(name && acct && name !== acct) return `${name} · ${acct}`;
  return name || acct || "—";
}
function histMoreBtn(total, shown){
  if(total <= shown) return "";
  return `<button type="button" class="hist-more-btn" data-hist-more>ดูเพิ่มเติม</button>`;
}
function purchaseRowsHtml(data, limit){
  const rows = (data && data.rows) || [];
  if(!rows.length) return '<div class="empty">ไม่พบประวัติซื้อ</div>';
  const shown = Math.max(HIST_PAGE, Number(limit) || HIST_PAGE);
  const view = rows.slice(0, shown);
  return `<table class="hist-table"><thead><tr><th>วันที่</th><th>เลขบิล</th><th>เจ้าหนี้</th><th class="num">จำนวน</th><th class="num">ทุน/หน่วย</th></tr></thead><tbody>
    ${view.map(row => {
      const label = row.bill_label || row.vendor_billno || row.billno || "—";
      const bn = String(row.billno || "");
      const tip = (/^BN\d{9}$/i.test(bn) && label !== bn)
        ? ` title="BN ${esc(bn)}"` : "";
      return `<tr>
      <td>${esc(row.billdate || "—")}</td>
      <td><button type="button" class="bill-link" data-bill-kind="purchase" data-billno="${esc(row.billno || "")}"${tip}>${esc(label)}</button></td>
      <td>${esc(partyLabel(row))}</td>
      <td class="num">${esc(qtyText(row.qty))}</td>
      <td class="num">${esc(histMoney(row.unit_cost))}</td>
    </tr>`;
    }).join("")}
  </tbody></table>${histMoreBtn(rows.length, view.length)}`;
}
function salesRowsHtml(data, limit){
  const rows = (data && data.rows) || [];
  if(!rows.length) return '<div class="empty">ไม่พบประวัติขาย</div>';
  const shown = Math.max(HIST_PAGE, Number(limit) || HIST_PAGE);
  const view = rows.slice(0, shown);
  return `<table class="hist-table"><thead><tr><th>วันที่</th><th>เลขบิล</th><th>ลูกค้า</th><th class="num">จำนวน</th><th class="num">ราคาขาย</th><th class="num">ต้นทุน</th><th class="num">กำไร</th></tr></thead><tbody>
    ${view.map(row => `<tr>
      <td>${esc(row.billdate || "—")}</td>
      <td><button type="button" class="bill-link" data-bill-kind="sales" data-billno="${esc(row.billno || "")}">${esc(row.billno || "—")}</button></td>
      <td>${esc(partyLabel(row))}</td>
      <td class="num">${esc(qtyText(row.qty))}</td>
      <td class="num">${esc(histMoney(row.price))}</td>
      <td class="num">${esc(histMoney(row.cost))}</td>
      <td class="num">${esc(histMoney(row.profit))}</td>
    </tr>`).join("")}
  </tbody></table>${histMoreBtn(rows.length, view.length)}`;
}
function billDetailHtml(data){
  if(!data) return '<div class="empty">ไม่พบรายละเอียดบิล</div>';
  const lines = data.lines || [];
  const focus = String(data.focus_bcode || "").trim();
  const billLabel = data.bill_label || data.vendor_billno || data.billno || "—";
  const bn = String(data.billno || "");
  const bnTip = (/^BN\d{9}$/i.test(bn) && billLabel !== bn)
    ? ` · BN ${esc(bn)}` : "";
  const note = String(data.noteno || "").trim();
  const noteTip = (note && note !== billLabel) ? ` · โน้ต ${esc(note)}` : "";
  const head = `${esc(data.billdate || "—")} · ${esc(billLabel)}${bnTip}${noteTip}<div class="meta">${esc(partyLabel(data))}</div>`;
  const body = lines.length
    ? `<table class="hist-table"><thead><tr><th>รหัส</th><th>รายละเอียด</th><th class="num">จำนวน</th><th class="num">${data.kind === "sales" ? "ราคา" : "ทุน/หน่วย"}</th><th class="num">รวม</th>${data.kind === "sales" ? '<th class="num">ต้นทุน</th><th class="num">กำไร</th>' : ""}</tr></thead><tbody>
      ${lines.map(line => {
        const on = focus && String(line.bcode || "") === focus ? ' style="background:var(--blue-wash)"' : "";
        const extra = data.kind === "sales"
          ? `<td class="num">${esc(histMoney(line.cost))}</td><td class="num">${esc(histMoney(line.profit))}</td>`
          : "";
        return `<tr${on}><td><span class="sku">${esc(line.bcode || "—")}</span></td><td>${esc(line.detail || "")}</td><td class="num">${esc(qtyText(line.qty))}${line.ui ? " " + esc(line.ui) : ""}</td><td class="num">${esc(histMoney(data.kind === "sales" ? line.price : line.unit_cost))}</td><td class="num">${esc(histMoney(line.amount))}</td>${extra}</tr>`;
      }).join("")}
    </tbody></table>`
    : '<div class="empty">ไม่มีรายการในบิลนี้</div>';
  return `<button type="button" class="back" data-bill-back>กลับรายการ</button><div class="card" style="padding:12px"><strong>รายละเอียดบิล</strong><div style="margin-top:6px">${head}</div></div>${body}`;
}
function renderHistBody(){
  const host = document.getElementById("histBody");
  if(histCache.bill){
    host.innerHTML = billDetailHtml(histCache.bill);
    return;
  }
  if(histTab === "insight"){
    if(!histCache.insight){ host.innerHTML = spinner("กำลังโหลด Insight…"); return; }
    host.innerHTML = insightHtml(histCache.insight, liveInsight(histCode));
    return;
  }
  if(histTab === "purchase"){
    if(!histCache.purchase){ host.innerHTML = spinner("กำลังโหลดประวัติซื้อ…"); return; }
    host.innerHTML = purchaseRowsHtml(histCache.purchase, histListLimit);
    return;
  }
  if(!histCache.sales){ host.innerHTML = spinner("กำลังโหลดประวัติขาย…"); return; }
  host.innerHTML = salesRowsHtml(histCache.sales, histListLimit);
}
async function loadHistTab(){
  if(!histCode) return;
  const gen = ++histGen;
  const code = histCode;
  const site = histSite;
  const months = 0; // purchase/sales lists: all time (Insight chart only uses HIST_MONTHS)
  const tab = histTab;
  histCache.bill = null;
  syncHistChrome();
  renderHistBody();
  try {
    if(tab === "insight"){
      const res = await fetch("/hq-po/api/history/" + encodeURIComponent(code) + "?site=" + site);
      const data = await res.json().catch(() => ({}));
      if(gen !== histGen) return;
      if(!res.ok) throw new Error(data.message || "โหลด Insight ไม่ได้");
      histCache.insight = data;
      showInsightIdentity(liveInsight(code));
    } else if(tab === "purchase"){
      const res = await fetch("/hq-po/api/history/" + encodeURIComponent(code) + "/purchases?site=" + site + "&months=" + months);
      const data = await res.json().catch(() => ({}));
      if(gen !== histGen) return;
      if(!res.ok) throw new Error(data.message || "โหลดประวัติซื้อไม่ได้");
      histCache.purchase = data;
    } else {
      const res = await fetch("/hq-po/api/history/" + encodeURIComponent(code) + "/sales?site=" + site + "&months=" + months);
      const data = await res.json().catch(() => ({}));
      if(gen !== histGen) return;
      if(!res.ok) throw new Error(data.message || "โหลดประวัติขายไม่ได้");
      histCache.sales = data;
    }
    if(gen !== histGen) return;
    renderHistBody();
  } catch (err) {
    if(gen !== histGen) return;
    document.getElementById("histBody").innerHTML = `<div class="empty">${esc(err.message || "โหลดไม่ได้")}</div>`;
  }
}
async function openTrade(bcode, site){
  const code = String(bcode || "").trim();
  if(!code) return;
  histCode = code;
  histSite = site === "syp" ? "syp" : "hq";
  histTab = "insight";
  histListLimit = HIST_PAGE;
  histCache = {insight:null, purchase:null, sales:null, bill:null};
  showInsightIdentity(liveInsight(code));
  document.getElementById("hist").hidden = false;
  await loadHistTab();
}
async function openBillDetail(kind, billno){
  const no = String(billno || "").trim();
  if(!no || !histCode) return;
  const gen = ++histGen;
  document.getElementById("histBody").innerHTML = spinner("กำลังโหลดรายละเอียดบิล…");
  try {
    const res = await fetch("/hq-po/api/history/bills/" + encodeURIComponent(kind) + "/" + encodeURIComponent(no)
      + "?site=" + histSite + "&bcode=" + encodeURIComponent(histCode));
    const data = await res.json().catch(() => ({}));
    if(gen !== histGen) return;
    if(!res.ok) throw new Error(data.message || "โหลดรายละเอียดบิลไม่ได้");
    histCache.bill = data;
    renderHistBody();
  } catch (err) {
    if(gen !== histGen) return;
    document.getElementById("histBody").innerHTML = `<div class="empty">${esc(err.message || "โหลดรายละเอียดบิลไม่ได้")}</div>`;
  }
}
async function releaseHold(id, kind){
  const word = kind === "reorder"
    ? "ยกเลิกค้างรับ แล้วส่งกลับหน้ารอสั่ง เป็นสั่งย้ำเจ้าเดิม"
    : "ยกเลิกค้างรับ แล้วส่งกลับหน้ารอสั่ง เป็นเปลี่ยนเจ้า";
  if(!confirm(word + "?")) return;
  setBusy(true, "กำลังยกเลิกค้างรับ…");
  let failed = null;
  try {
    const res = await fetch("/hq-po/api/incoming/" + encodeURIComponent(id) + "/release", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({kind: kind === "reorder" ? "reorder" : "switch"}),
    });
    const data = await res.json().catch(() => ({}));
    if(!res.ok) failed = new Error(data.message || "ยกเลิกค้างรับไม่สำเร็จ");
  } catch (err) {
    failed = err;
  } finally {
    setBusy(false);
  }
  if(failed){ alert(failed.message || "ยกเลิกค้างรับไม่สำเร็จ"); return; }
  await loadHold();
  await loadSuggest();
  if(state.ordersLoaded) await loadOrders();
}
async function dropHold(id, bcode){
  if(state.busy || !id) return;
  const name = bcode ? ` ${bcode}` : "";
  if(!confirm(`นำ${name} ออกจากค้างรับ?\nแถวนี้จะไม่กลับไปรายการรอสั่ง`)) return;
  setBusy(true, "กำลังนำออกจากค้างรับ…");
  let failed = null;
  try {
    const res = await fetch("/hq-po/api/incoming/" + encodeURIComponent(id) + "/drop", {method:"POST", headers:{"Content-Type":"application/json"}, body:"{}"});
    const data = await res.json().catch(() => ({}));
    if(!res.ok) failed = new Error(data.message || "นำออกจากค้างรับไม่สำเร็จ");
  } catch (err) {
    failed = err;
  } finally {
    setBusy(false);
  }
  if(failed){ alert(failed.message || "นำออกจากค้างรับไม่สำเร็จ"); return; }
  await loadHold();
  if(state.ordersLoaded) await loadOrders();
}
document.getElementById("doneQ").oninput = (e) => {
  state.doneQ = e.target.value;
  if(state.doneMode === "product"){
    if(state.holdLoaded) renderHold();
  }else if(state.ordersLoaded){
    renderOrders();
  }
};
document.addEventListener("toggle", (e) => {
  const details = e.target;
  if(!(details instanceof HTMLElement) || !details.classList.contains("manage")) return;
  if(details.open){
    closeManageMenus(details);
    placeManageMenu(details);
  }else{
    clearManagePlace(details);
  }
}, true);
document.addEventListener("click", (e) => {
  const shot = e.target.closest("[data-photo]");
  if(shot){
    openPhoto(shot.getAttribute("data-photo") || "");
    return;
  }
  if(e.target.id === "photo" || e.target.closest("#photoClose")) closePhoto();
  if(!e.target.closest("details.manage")) closeManageMenus();
});
document.addEventListener("keydown", (e) => {
  if(e.key === "Escape"){ closeManageMenus(); closePhoto(); closePoDialog(); }
});
window.addEventListener("resize", () => {
  document.querySelectorAll("details.manage[open]").forEach(placeManageMenu);
});
window.addEventListener("scroll", () => closeManageMenus(), true);
document.getElementById("holdList").onclick = (e) => {
  const trade = e.target.closest("[data-trade]");
  if(trade){ openTrade(trade.getAttribute("data-trade") || ""); return; }
  const rel = e.target.closest("[data-release]");
  if(rel){ releaseHold(rel.getAttribute("data-release") || "", rel.getAttribute("data-kind") || ""); return; }
  const drop = e.target.closest("[data-drop]");
  if(drop){ dropHold(drop.getAttribute("data-drop") || "", drop.getAttribute("data-bcode") || ""); return; }
  const blocked = e.target.closest("[data-block-ordered]");
  if(blocked) markUnavailable(blocked.getAttribute("data-block-ordered") || "", blocked.getAttribute("data-bcode") || "", true);
};
document.getElementById("histHq").onclick = () => {
  if(!histCode || histSite === "hq") return;
  histSite = "hq";
  histListLimit = HIST_PAGE;
  histCache = {insight:null, purchase:null, sales:null, bill:null};
  loadHistTab();
};
document.getElementById("histSyp").onclick = () => {
  if(!histCode || histSite === "syp") return;
  histSite = "syp";
  histListLimit = HIST_PAGE;
  histCache = {insight:null, purchase:null, sales:null, bill:null};
  loadHistTab();
};
document.getElementById("histTabs").onclick = (e) => {
  const btn = e.target.closest("[data-hist-tab]");
  if(!btn || !histCode) return;
  const tab = btn.getAttribute("data-hist-tab") || "insight";
  if(tab === histTab && !histCache.bill) return;
  histTab = tab;
  histListLimit = HIST_PAGE;
  histCache.bill = null;
  loadHistTab();
};
document.getElementById("histBody").onclick = (e) => {
  const more = e.target.closest("[data-hist-more]");
  if(more){
    histListLimit += HIST_PAGE;
    renderHistBody();
    return;
  }
  const back = e.target.closest("[data-bill-back]");
  if(back){
    histCache.bill = null;
    renderHistBody();
    return;
  }
  const bill = e.target.closest("[data-billno]");
  if(bill){
    openBillDetail(bill.getAttribute("data-bill-kind") || "sales", bill.getAttribute("data-billno") || "");
  }
};
document.getElementById("histClose").onclick = () => { document.getElementById("hist").hidden = true; };
document.getElementById("hist").onclick = (e) => { if(e.target.id === "hist") document.getElementById("hist").hidden = true; };
function peerLText(line){
  if(line.hq_qtymin == null || line.hq_qtymin === "") return "";
  const L = Number(line.hq_qtymin);
  if(!Number.isFinite(L)) return "";
  return L < 0 ? "L" + qtyText(L) : "L " + qtyText(L);
}
function peerLineHtml(owner, line, section){
  const bits = [];
  if(line.reason) bits.push(line.reason);
  if(line.model) bits.push("รุ่น " + line.model);
  if(line.brand) bits.push("ยี่ห้อ " + line.brand);
  if(line.vendor_name || line.vendor) bits.push("เจ้าสั่ง " + (line.vendor_name || line.vendor));
  const cost = moneyText(line.cost);
  if(cost) bits.push("ทุน " + cost);
  if(line.hq_qtyoh2 != null || line.syp_qtyoh2 != null){
    bits.push("HQ " + qtyText(line.hq_qtyoh2) + " / SYP " + qtyText(line.syp_qtyoh2));
  } else if(line.company_qtyoh2 != null){
    bits.push("คงเหลือ " + qtyText(line.company_qtyoh2));
  }
  const where = locationBits(line);
  if(where.length) bits.push("ที่เก็บ " + where.join(" · "));
  const L = peerLText(line);
  if(L) bits.push(L);
  return `<button type="button" class="peer" data-use="${esc(rowKey(owner))}" data-peer="${esc(line.bcode)}" data-peer-catalog="1"><span class="sku">${esc(line.bcode)}</span>${esc(line.descr||"")}<span class="meta">${esc(bits.join(" · "))}</span></button>`;
}
function peerPanelHtml(row){
  const groups = ((row.peers && row.peers.groups) || []).filter(g => (g.lines||[]).length);
  if(!groups.length) return `<div class="meta">ไม่พบสินค้าแทน</div>`;
  return groups.map(g => {
    const note = g.key === "location"
      ? `<div class="meta">ตรวจก่อนเลือก — สินค้าใน Location เดียวกันอาจไม่ได้ใช้ทดแทนกันทุกตัว</div>`
      : (g.key === "pcode" || g.key === "mcode" || g.key === "other"
        ? `<div class="meta">ตรวจก่อนเลือก — แนะนำจากเบอร์อะไหล่ ยังไม่ยืนยันกลุ่มทดแทน</div>`
        : "");
    return `<div class="peer-sec"><div class="meta">${esc(g.label||"")}</div>${note}${(g.lines||[]).map(line => peerLineHtml(row, line, g.key)).join("")}</div>`;
  }).join("");
}
async function loadPeers(row){
  if(!row || !row.bcode) return;
  const box = document.querySelector(`[data-peerbox="${CSS.escape(rowKey(row))}"]`);
  if(!box) return;
  if(row.peers && box.dataset.open === "1"){
    box.hidden = true;
    box.dataset.open = "";
    return;
  }
  box.hidden = false;
  box.dataset.open = "1";
  if(row.peers){ box.innerHTML = peerPanelHtml(row); return; }
  box.innerHTML = spinner("กำลังหาสินค้าแทน…");
  try {
    const res = await fetch("/hq-po/api/peers/" + encodeURIComponent(row.bcode));
    const data = await res.json().catch(()=>({}));
    if(!res.ok) throw new Error(data.message || "หาสินค้าแทนไม่ได้");
    row.peers = data;
    box.innerHTML = peerPanelHtml(row);
  } catch (err) {
    box.innerHTML = `<div class="meta">${esc(err.message || "หาสินค้าแทนไม่ได้")}</div>`;
  }
}
function findPeer(row, bcode){
  const groups = (row.peers && row.peers.groups) || [];
  for(const group of groups){
    const hit = (group.lines||[]).find(line => String(line.bcode||"") === bcode);
    if(hit) return hit;
  }
  return null;
}
function scrollToRow(row){
  const el = document.getElementById("line-" + rowKey(row));
  if(el) el.scrollIntoView({block:"center"});
}
function openPeerCatalog(hit, originRow){
  if(!hit || !hit.bcode) return;
  const bcode = String(hit.bcode || "");
  const existing = state.items.find(item => String(item.bcode || "") === bcode);
  if(existing){
    if(existing.vendor) openVendorOrder(existing);
    else { renderList(); scrollToRow(existing); }
    return;
  }
  const fromVendor = state.view === "vendor" && state.vendorKey != null;
  const origin = String((originRow && originRow.bcode) || "").trim();
  state.catalogVendor = fromVendor ? (state.vendorKey || "") : "";
  state.catalogVendorName = fromVendor ? (state.vendorName || "") : "";
  state.catalogPeerPick = true;
  state.catalogPeerOrigin = origin && origin !== bcode ? origin : "";
  state.catalogQ = "";
  state.catalogHits = [];
  state.catalogQuery = "";
  state.catalogLoading = false;
  const seedQty = originRow ? orderQty(originRow) : 0;
  state.catalogPick = Object.assign({}, hit, {
    order_qty: seedQty > 0 ? seedQty : 1,
    order_ui: hit.ui1 || hit.ui || "",
    suppliers: Array.isArray(hit.suppliers) ? hit.suppliers : null,
    suppliersLoading: true,
    apOpen: false,
    apQ: "",
    apHits: [],
    apQuery: "",
    retire_original: false,
  });
  if(state.catalogVendor){
    state.catalogPick.vendor = state.catalogVendor;
    state.catalogPick.vendor_name = state.catalogVendorName || "";
  }
  document.getElementById("catalog").hidden = false;
  const input = document.getElementById("catalogQ");
  if(input) input.value = "";
  renderCatalog();
  loadCatalogSuppliers(state.catalogPick);
}
function usePeer(row, bcode){
  if(!row || !bcode) return;
  const hit = findPeer(row, bcode);
  if(!hit) return;
  openPeerCatalog(hit, row);
}
async function loadSuppliers(row){
  if(!row || !row.bcode) return;
  const box = document.querySelector(`[data-vendorbox="${CSS.escape(rowKey(row))}"]`);
  if(!box) return;
  if(row.suppliers && box.dataset.open === "1"){
    box.hidden = true;
    box.dataset.open = "";
    return;
  }
  box.hidden = false;
  box.dataset.open = "1";
  if(row.suppliers){ box.innerHTML = supplierSelect(row); return; }
  box.innerHTML = spinner("กำลังหาเจ้าหนี้…");
  try {
    const params = new URLSearchParams();
    if(row.vendor) params.set("current", row.vendor);
    if(row.vendor_name) params.set("current_name", row.vendor_name);
    const qs = params.toString();
    const res = await fetch("/hq-po/api/suppliers/" + encodeURIComponent(row.bcode) + (qs ? "?" + qs : ""));
    const data = await res.json().catch(()=>({}));
    if(!res.ok) throw new Error(data.message || "หาเจ้าหนี้ไม่ได้");
    row.suppliers = data.suppliers || [];
    box.innerHTML = supplierSelect(row);
  } catch (err) {
    box.innerHTML = `<div class="meta">${esc(err.message || "หาเจ้าหนี้ไม่ได้")}</div>`;
  }
}
function paintApHits(row, key){
  const host = document.querySelector(`[data-aphits="${CSS.escape(key)}"]`);
  if(host) host.innerHTML = apHitsHtml(row, key);
}
function scheduleAp(row, key){
  clearTimeout(apTimer);
  const q = String(row.apQ || "").trim();
  if(q.length < 2){
    row.apHits = [];
    row.apQuery = "";
    paintApHits(row, key);
    return;
  }
  const host = document.querySelector(`[data-aphits="${CSS.escape(key)}"]`);
  if(host) host.innerHTML = spinner("กำลังหาเจ้าหนี้…");
  apTimer = setTimeout(() => lookupAp(row, key, q), 200);
}
async function lookupAp(row, key, q){
  row.apQuery = q;
  try {
    const res = await fetch("/hq-po/api/vendors?q=" + encodeURIComponent(q));
    const data = await res.json().catch(() => ({}));
    if(String(row.apQ || "").trim() !== q) return;
    row.apHits = res.ok ? (data.vendors || []) : [];
  } catch (err) {
    if(String(row.apQ || "").trim() !== q) return;
    row.apHits = [];
  }
  paintApHits(row, key);
}
function applyNewVendor(row, acct, name){
  if(!row || !acct) return;
  row.suppliers = row.suppliers || [];
  let hit = row.suppliers.find(s => String(s.acctno || "") === acct);
  if(!hit){
    hit = {acctno: acct, name: name || "", bills: 0, last_date: "", fresh: true};
    row.suppliers.push(hit);
  } else if(name && !hit.name) hit.name = name;
  row.vendor = acct;
  row.vendor_name = hit.name || name || "";
  row.vendor_blocked = !!(hit && hit.unavailable);
  row.apOpen = false;
  row._hay = "";
  haystack(row);
  if(row === state.catalogPick){
    renderCatalog();
    return;
  }
  if(row.vendor && !row.vendor_blocked){
    afterVendorChange(row);
    return;
  }
  scheduleDraftSave(row);
  const key = rowKey(row);
  const box = document.querySelector(`[data-vendorbox="${CSS.escape(key)}"]`);
  if(box){
    box.hidden = false;
    box.dataset.open = "1";
    box.innerHTML = supplierSelect(row);
  }
  syncVendorLabel(row);
}
function syncVendorLabel(row){
  if(!row) return;
  const line = document.getElementById("line-" + rowKey(row));
  if(!line) return;
  const shown = line.querySelector("[data-vendor-label]");
  if(shown){
    const extra = row.vendor_blocked ? " · ไม่มีสินค้า" : (vendorFresh(row) ? " · เจ้าหนี้ใหม่" : "");
    shown.textContent = vendorTitle(row) + extra;
  }
}
function toggleNewAp(key){
  const row = apRowFromKey(key);
  if(!row) return;
  row.apOpen = !row.apOpen;
  if(key === "catalog"){
    renderCatalog();
    const input = document.querySelector("#catalog input[data-apq]");
    if(input) input.focus();
    return;
  }
  const box = document.querySelector(`[data-vendorbox="${CSS.escape(key)}"]`);
  if(!box) return;
  box.innerHTML = supplierSelect(row);
  const input = box.querySelector("input[data-apq]");
  if(input) input.focus();
}
function openCatalog(){
  const fromVendor = state.view === "vendor" && state.vendorKey != null;
  state.catalogVendor = fromVendor ? (state.vendorKey || "") : "";
  state.catalogVendorName = fromVendor ? (state.vendorName || "") : "";
  state.catalogPeerPick = false;
  state.catalogPeerOrigin = "";
  state.catalogPick = null;
  state.catalogHits = [];
  state.catalogQuery = "";
  state.catalogLoading = false;
  state.catalogQ = state.q.trim();
  document.getElementById("catalog").hidden = false;
  const input = document.getElementById("catalogQ");
  input.value = state.catalogQ;
  renderCatalog();
  input.focus();
  if(state.catalogQ.length >= 2) lookupProducts(state.catalogQ);
}
function closeCatalog(){
  state.catalogPick = null;
  state.catalogPeerPick = false;
  state.catalogPeerOrigin = "";
  document.getElementById("catalog").hidden = true;
}
function renderCatalog(){
  const pick = state.catalogPick;
  document.getElementById("catalogBack").hidden = !pick;
  document.getElementById("catalogQ").hidden = !!pick;
  document.getElementById("catalogQ").parentElement.hidden = !!pick;
  const sub = document.getElementById("catalogSub");
  if(pick){
    if(state.catalogPeerPick && state.catalogPeerOrigin){
      sub.textContent = "สินค้าแทนของ " + state.catalogPeerOrigin + " — เลือกเจ้าหนี้ จำนวน และค่า L";
    } else {
      sub.textContent = state.catalogVendorName
        ? "ใส่ในใบของ " + state.catalogVendorName
        : "เลือกจำนวนและเจ้าหนี้ แล้วใส่ในรายการ";
    }
  } else {
    sub.textContent = "ค้นจากรหัสสินค้า หรือที่เก็บ HQ / SYP ใน PARTS9";
  }
  const host = document.getElementById("catalogBody");
  if(pick){
    host.innerHTML = catalogEditorHtml(pick);
    return;
  }
  const q = state.catalogQ.trim();
  if(q.length < 2){
    host.innerHTML = '<div class="empty">พิมพ์อย่างน้อย 2 ตัว</div>';
    return;
  }
  if(state.catalogLoading || state.catalogQuery !== q){
    host.innerHTML = spinner("กำลังหาสินค้า…");
    return;
  }
  if(!state.catalogHits.length){
    host.innerHTML = '<div class="empty">ไม่พบรหัสนี้ในสินค้า</div>';
    return;
  }
  host.innerHTML = state.catalogHits.map(catalogHitHtml).join("");
}
function catalogHitHtml(row){
  const stock = row.company_qtyoh2 == null ? "" : `<div class="meta">คงเหลือรวม ${esc(qtyText(row.company_qtyoh2))} · HQ ${esc(qtyText(row.hq_qtyoh2))} / SYP ${esc(qtyText(row.syp_qtyoh2))}</div>`;
  const last = row.last_vendor_name || row.last_vendor || "";
  const lastLine = last ? `<div class="meta">เจ้าหนี้ล่าสุด ${esc(last)}${row.last_date ? " · " + esc(row.last_date) : ""}</div>` : "";
  const held = holdText(row);
  const wait = row.waiting
    ? `<div class="meta"><span class="badge wait">อยู่ในรายการรอสั่ง</span></div>`
    : (held ? `<div class="meta"><span class="badge wait">อยู่ในใบสั่งแล้ว</span></div>` : "");
  const action = row.waiting ? "ไปที่รายการ" : (held ? "ดูใบที่มีอยู่" : "เลือก");
  return `<div class="pick-row"><div class="grow"><div class="code"><span class="sku">${esc(row.bcode || "—")}</span>${copyBtnHtml(row.bcode)}${esc(row.descr || "")}</div>${productMeta(row)}${stock}${lastLine}${wait}</div><button type="button" class="choose" data-catalog-choose="${esc(row.bcode || "")}">${action}</button></div>`;
}
function catalogUnitHtml(row){
  const ui1 = String(row.ui1 || row.ui || "").trim();
  const ui2 = String(row.ui2 || "").trim();
  const mtp = Number(row.mtp2);
  const current = String(row.order_ui || ui1).trim();
  if(!ui1 || !ui2 || !(mtp > 1) || ui1 === ui2) return "";
  const smallOn = current === ui1 || !current ? " on" : "";
  const largeOn = current === ui2 ? " on" : "";
  return `<div class="unit-pick" role="group" aria-label="หน่วย ${esc(row.bcode || "")}"><button type="button" class="unit${smallOn}" data-catalog-unit="${esc(ui1)}">${esc(ui1)}</button><button type="button" class="unit${largeOn}" data-catalog-unit="${esc(ui2)}">${esc(ui2)} ×${esc(qtyText(mtp))}</button></div>`;
}
function catalogSupplierHtml(row){
  if(row.suppliersLoading) return spinner("กำลังหาเจ้าหนี้…");
  const options = row.suppliers || [];
  const opts = options.map(s => {
    const selected = String(row.vendor || "") === String(s.acctno || "") ? " selected" : "";
    return `<option value="${esc(s.acctno || "")}"${selected}>${esc(supplierLabel(s))}</option>`;
  }).join("");
  const empty = options.length ? "" : `<option value="">เลือกเจ้าหนี้</option>`;
  const ap = row.apOpen
    ? apEditorHtml("catalog", row)
    : `<button type="button" class="peer-btn" data-new-ap="catalog">เลือกเจ้าหนี้ใหม่</button>`;
  return `<label class="vendor-pick">เจ้าหนี้<select data-catalog-pick aria-label="เจ้าหนี้ ${esc(row.bcode || "")}">${empty}${opts}</select></label>${ap}`;
}
function catalogLowStockHtml(row){
  const current = lowStockCurrentText(row) || "—";
  const placeholder = liveLowStock(row) != null && liveLowStock(row) < 0 ? "ตั้ง L ใหม่" : "";
  return `<div class="catalog-low"><span class="meta">L ปัจจุบัน: ${esc(current)}</span><label class="low-edit">ค่า L <input class="qty-in low-in" data-catalog-l inputmode="decimal" enterkeyhint="done" value="${esc(lowStockInputValue(row))}" placeholder="${esc(placeholder)}" aria-label="สต็อกต่ำ ${esc(row.bcode || "")}"/></label></div>`;
}
function catalogRetireOriginalHtml(row){
  if(!state.catalogPeerPick || !state.catalogPeerOrigin) return "";
  if(String(state.catalogPeerOrigin) === String(row.bcode || "")) return "";
  const checked = row.retire_original ? " checked" : "";
  return `<label class="catalog-retire"><input type="checkbox" data-catalog-retire${checked}/> ไม่สั่งซ้ำรหัสเดิม (L = -1)<span class="meta"> · ${esc(state.catalogPeerOrigin)}</span></label>`;
}
function catalogEditorHtml(row){
  const label = state.catalogVendor ? "ใส่ในใบของเจ้าหนี้นี้" : "ใส่รายการนี้";
  const stock = row.company_qtyoh2 == null ? "" : `<div class="meta">คงเหลือรวม ${esc(qtyText(row.company_qtyoh2))} · HQ ${esc(qtyText(row.hq_qtyoh2))} / SYP ${esc(qtyText(row.syp_qtyoh2))}</div>`;
  return `<div class="card"><div class="line plain"><div><div class="code"><span class="sku">${esc(row.bcode || "—")}</span>${copyBtnHtml(row.bcode)}${esc(row.descr || "")}</div>${productMeta(row)}${catalogUnitHtml(row)}${stock}${catalogSupplierHtml(row)}${catalogRetireOriginalHtml(row)}<button type="button" class="order-btn" data-catalog-accept>${label}</button></div><div class="qty-edit"><div class="qty-row"><input class="qty-in" data-catalog-qty inputmode="decimal" enterkeyhint="done" value="${esc(qtyText(row.order_qty || 1))}" aria-label="จำนวน ${esc(row.bcode || "")}"/><span class="meta">${esc(row.order_ui || row.ui || "")}</span></div>${catalogLowStockHtml(row)}</div></div></div>`;
}
function scheduleCatalogSearch(){
  clearTimeout(catalogTimer);
  const q = state.catalogQ.trim();
  if(q.length < 2){
    state.catalogHits = [];
    state.catalogQuery = "";
    state.catalogLoading = false;
    renderCatalog();
    return;
  }
  state.catalogLoading = true;
  renderCatalog();
  catalogTimer = setTimeout(() => lookupProducts(q), 200);
}
async function lookupProducts(q){
  state.catalogLoading = true;
  state.catalogQuery = "";
  try {
    const res = await fetch("/hq-po/api/products?q=" + encodeURIComponent(q));
    const data = await res.json().catch(() => ({}));
    if(state.catalogQ.trim() !== q) return;
    state.catalogHits = res.ok ? (data.products || []) : [];
    state.catalogQuery = q;
  } catch (err) {
    if(state.catalogQ.trim() !== q) return;
    state.catalogHits = [];
    state.catalogQuery = q;
  } finally {
    if(state.catalogQ.trim() === q){
      state.catalogLoading = false;
      renderCatalog();
    }
  }
}
function poDocs(raw){
  return (raw || []).map(doc => {
    if(doc && typeof doc === "object") return {docno: String(doc.docno || "").trim(), order_id: String(doc.order_id || "").trim()};
    return {docno: String(doc || "").trim(), order_id: ""};
  }).filter(doc => doc.docno);
}
function isHp(docno){
  return /^HP/i.test(String(docno || "").trim());
}
function priorRefs(row){
  const refs = [];
  const prior = row && row.prior_order;
  if(prior && prior.docno) refs.push({docno: String(prior.docno), order_id: String(prior.order_id || "")});
  const legacy = String(row && row.legacy_docno || "").trim();
  if(legacy && !refs.some(ref => ref.docno === legacy)) refs.push({docno: legacy, order_id: ""});
  return refs;
}
function priorHtml(row){
  const refs = priorRefs(row);
  if(!refs.length) return "";
  const bits = refs.map(ref => isHp(ref.docno) && ref.order_id
    ? `<button type="button" class="doc-link" data-po="${esc(ref.order_id)}" data-docno="${esc(ref.docno)}">${esc(ref.docno)}</button>`
    : esc(ref.docno));
  return `<div class="meta">กลับมารอสั่ง ${bits.join(" · ")}</div>`;
}
function holdText(row){
  const docs = poDocs(row && row.hold_docs);
  if(!docs.length) return "";
  return docs.map(doc => doc.docno).join(" และ ");
}
function openPoDialog(docs, title){
  const list = poDocs(docs);
  const box = document.getElementById("poBox");
  document.getElementById("poBoxTitle").textContent = title || "ใบสั่ง";
  const links = list.map(doc => isHp(doc.docno) && doc.order_id
    ? `<button type="button" class="doc-link" data-load-po="${esc(doc.order_id)}" data-docno="${esc(doc.docno)}">${esc(doc.docno)}</button>`
    : `<span>${esc(doc.docno)}</span>`).join(" · ");
  document.getElementById("poBoxBody").innerHTML = `<div class="meta">${links || "ไม่มีเลขใบ"}</div><div data-po-detail></div>`;
  box.hidden = false;
  const hp = list.find(doc => isHp(doc.docno) && doc.order_id);
  if(hp) loadPo(hp.order_id, hp.docno);
}
function closePoDialog(){
  document.getElementById("poBox").hidden = true;
}
async function loadPo(orderId, docno){
  const host = document.querySelector("#poBox [data-po-detail]");
  if(!host) return;
  host.innerHTML = spinner("กำลังเปิด " + (docno || "ใบสั่ง") + "…");
  try {
    const res = await fetch("/hq-po/api/orders/" + encodeURIComponent(orderId));
    const data = await res.json().catch(() => ({}));
    if(!res.ok) throw new Error(data.message || "เปิดใบสั่งไม่ได้");
    const lines = (data.lines || []).filter(line => !line.canceled_at).map(line => `<div class="line plain"><div><div class="code"><span class="sku">${esc(line.bcode||"—")}</span>${copyBtnHtml(line.bcode)}${esc(line.descr||"")}</div></div><div class="qty">${esc(qtyText(line.qty))}</div></div>`).join("");
    const who = data.vendor_name || data.vendor_acctno || "";
    host.innerHTML = `<h3>${esc(data.docno || docno || "")}${who ? " · " + esc(who) : ""}</h3>${lines || '<div class="empty">ไม่มีรายการ</div>'}`;
    document.getElementById("poBoxTitle").textContent = data.docno || docno || "ใบสั่ง";
  } catch (err) {
    host.innerHTML = `<div class="empty">${esc(err.message || "เปิดใบสั่งไม่ได้")}</div>`;
  }
}
function chooseCatalogProduct(bcode){
  const hit = state.catalogHits.find(row => String(row.bcode || "") === bcode);
  if(!hit) return;
  const held = holdText(hit);
  if(held && !hit.waiting){
    openPoDialog(hit.hold_docs, hit.bcode || "ใบสั่ง");
    return;
  }
  if(hit.waiting){
    const existing = state.items.find(item => String(item.bcode || "") === bcode);
    closeCatalog();
    if(!existing){
      alert("สินค้านี้อยู่ในรายการรอสั่งแล้ว");
      return;
    }
    state.q = "";
    const q = document.getElementById("q");
    if(q) q.value = "";
    if(existing.vendor) openVendorOrder(existing);
    else { renderList(); scrollToRow(existing); }
    return;
  }
  state.catalogPick = Object.assign({}, hit, {
    order_qty: 1,
    order_ui: hit.ui1 || hit.ui || "",
    suppliers: null,
    suppliersLoading: true,
    apOpen: false,
    apQ: "",
    apHits: [],
    apQuery: "",
  });
  if(state.catalogVendor){
    state.catalogPick.vendor = state.catalogVendor;
    state.catalogPick.vendor_name = state.catalogVendorName || "";
  }
  renderCatalog();
  loadCatalogSuppliers(state.catalogPick);
}
async function loadCatalogSuppliers(row){
  try {
    const params = new URLSearchParams();
    const current = state.catalogVendor || row.vendor || "";
    const currentName = state.catalogVendor ? state.catalogVendorName : (row.vendor_name || "");
    if(current) params.set("current", current);
    if(currentName) params.set("current_name", currentName);
    const qs = params.toString();
    const res = await fetch("/hq-po/api/suppliers/" + encodeURIComponent(row.bcode) + (qs ? "?" + qs : ""));
    const data = await res.json().catch(() => ({}));
    if(state.catalogPick !== row) return;
    if(!res.ok) throw new Error(data.message || "หาเจ้าหนี้ไม่ได้");
    row.suppliers = data.suppliers || [];
    const preset = state.catalogVendor || "";
    if(preset && !row.suppliers.some(s => String(s.acctno || "") === preset)){
      row.suppliers.push({acctno: preset, name: state.catalogVendorName || "", bills: 0, last_date: "", fresh: true});
    }
    if(preset){
      row.vendor = preset;
      const named = row.suppliers.find(s => String(s.acctno || "") === preset);
      row.vendor_name = (named && named.name) || state.catalogVendorName || "";
    } else if(row.vendor && !row.suppliers.some(s => String(s.acctno || "") === String(row.vendor))){
      row.suppliers.unshift({
        acctno: row.vendor,
        name: row.vendor_name || "",
        bills: 0,
        last_date: row.last_date || "",
        fresh: !row.last_vendor,
      });
    }
  } catch (err) {
    if(state.catalogPick !== row) return;
    row.suppliers = row.suppliers || [];
    alert(err.message || "หาเจ้าหนี้ไม่ได้");
  } finally {
    if(state.catalogPick === row){
      row.suppliersLoading = false;
      renderCatalog();
    }
  }
}
function acceptCatalog(){
  const row = state.catalogPick;
  if(!row) return;
  const qty = Number(row.order_qty);
  if(!(qty > 0)){ alert("ใส่จำนวน"); return; }
  if(!row.vendor){ alert("เลือกเจ้าหนี้ก่อน"); return; }
  const draftL = draftQtymin(row);
  if(row.order_qtymin != null && row.order_qtymin !== "" && draftL == null){
    const typed = Number(row.order_qtymin);
    if(!Number.isFinite(typed) || typed <= 0){
      alert("สต็อกต่ำ (L) ต้องมากกว่า 0\nถ้าไม่ต้องการเปลี่ยน L ให้เว้นว่างไว้");
      return;
    }
  }
  const existing = state.items.find(item => String(item.bcode || "") === String(row.bcode || ""));
  if(existing){
    closeCatalog();
    if(existing.vendor) openVendorOrder(existing);
    else { renderList(); scrollToRow(existing); }
    return;
  }
  const peerPick = !!state.catalogPeerPick;
  const origin = peerPick ? String(state.catalogPeerOrigin || "").trim() : "";
  const meta = {iclow_origin: peerPick ? "peer" : "catalog"};
  if(peerPick && row.retire_original && origin && origin !== String(row.bcode || "")){
    meta.retire_original = origin;
  }
  const added = {
    iclow_id: null,
    source: peerPick ? "peer" : "catalog",
    confirmable: true,
    vendor: row.vendor,
    vendor_name: row.vendor_name || "",
    bcode: row.bcode,
    descr: row.descr || "",
    model: row.model || "",
    brand: row.brand || "",
    pcode: row.pcode || "",
    mcode: row.mcode || "",
    ui: row.ui1 || row.ui || "",
    ui1: row.ui1 || row.ui || "",
    ui2: row.ui2 || "",
    mtp2: row.mtp2 || 1,
    order_ui: row.order_ui || row.ui1 || row.ui || "",
    price: row.price,
    cost: row.cost,
    hq_location: row.hq_location,
    syp_location: row.syp_location,
    qty: qty,
    order_qty: qty,
    hq_qtyoh2: row.hq_qtyoh2,
    syp_qtyoh2: row.syp_qtyoh2,
    company_qtyoh2: row.company_qtyoh2,
    hq_qtymin: row.hq_qtymin,
    suppliers: row.suppliers || [],
    propose_meta: meta,
    picked: true,
  };
  if(row.order_qtymin != null && row.order_qtymin !== ""){
    const n = Number(row.order_qtymin);
    if(Number.isFinite(n) && n > 0) added.order_qtymin = n;
  }
  haystack(added);
  state.items.push(added);
  closeCatalog();
  openVendorOrder(added);
  scheduleDraftSave(added);
}
document.getElementById("catalogClose").onclick = () => closeCatalog();
document.getElementById("catalogBack").onclick = () => {
  if(state.catalogPeerPick){
    closeCatalog();
    return;
  }
  state.catalogPick = null;
  renderCatalog();
  document.getElementById("catalogQ").focus();
};
document.getElementById("catalogQ").oninput = (e) => {
  state.catalogQ = e.target.value;
  scheduleCatalogSearch();
};
document.getElementById("catalog").onclick = (e) => {
  const choose = e.target.closest("[data-catalog-choose]");
  if(choose){ chooseCatalogProduct(choose.dataset.catalogChoose || ""); return; }
  const unit = e.target.closest("[data-catalog-unit]");
  if(unit && state.catalogPick){
    state.catalogPick.order_ui = unit.dataset.catalogUnit || "";
    renderCatalog();
    return;
  }
  const neu = e.target.closest("[data-new-ap]");
  if(neu){ toggleNewAp(neu.dataset.newAp || ""); return; }
  const apUse = e.target.closest("[data-ap-use]");
  if(apUse){
    applyNewVendor(apRowFromKey(apUse.dataset.apUse || ""), apUse.dataset.acct || "", apUse.dataset.name || "");
    return;
  }
  if(e.target.closest("[data-catalog-accept]")) acceptCatalog();
};
document.getElementById("catalog").onchange = (e) => {
  const retire = e.target.closest("input[data-catalog-retire]");
  if(retire && state.catalogPick){
    state.catalogPick.retire_original = !!retire.checked;
    return;
  }
  const pick = e.target.closest("select[data-catalog-pick]");
  if(!pick || !state.catalogPick) return;
  const hit = (state.catalogPick.suppliers || []).find(s => s.acctno === pick.value);
  if(!hit){
    state.catalogPick.vendor = "";
    state.catalogPick.vendor_name = "";
    return;
  }
  state.catalogPick.vendor = hit.acctno;
  state.catalogPick.vendor_name = hit.name || "";
};
document.getElementById("catalog").oninput = (e) => {
  const qty = e.target.closest("input[data-catalog-qty]");
  if(qty && state.catalogPick){
    state.catalogPick.order_qty = qty.value;
    return;
  }
  const low = e.target.closest("input[data-catalog-l]");
  if(low && state.catalogPick){
    const text = String(low.value || "").trim();
    if(!text) delete state.catalogPick.order_qtymin;
    else state.catalogPick.order_qtymin = text;
    return;
  }
  const ap = e.target.closest("input[data-apq]");
  if(ap && state.catalogPick){
    state.catalogPick.apQ = ap.value;
    scheduleAp(state.catalogPick, "catalog");
  }
};
document.getElementById("poBoxClose").onclick = () => closePoDialog();
document.getElementById("poBox").onclick = (e) => {
  if(e.target.id === "poBox"){ closePoDialog(); return; }
  const load = e.target.closest("[data-load-po]");
  if(load) loadPo(load.getAttribute("data-load-po") || "", load.getAttribute("data-docno") || "");
};
document.getElementById("list").onclick = (e) => {
  const po = e.target.closest("[data-po]");
  if(po){
    openPoDialog([{docno: po.getAttribute("data-docno") || "", order_id: po.getAttribute("data-po") || ""}]);
    return;
  }
  const cancelWait = e.target.closest("[data-cancel-waiting]");
  if(cancelWait){
    cancelWaiting(cancelWait.getAttribute("data-cancel-waiting") || "", cancelWait.getAttribute("data-bcode") || "");
    return;
  }
  const dismiss = e.target.closest("[data-dismiss]");
  if(dismiss){
    dismissWaiting(dismiss.getAttribute("data-dismiss") || "", dismiss.getAttribute("data-bcode") || "");
    return;
  }
  const removeExtra = e.target.closest("[data-remove-extra]");
  if(removeExtra){
    removeExtraDraft(removeExtra.getAttribute("data-remove-extra") || "");
    return;
  }
  const block = e.target.closest("[data-block]");
  if(block){
    markUnavailable(block.getAttribute("data-block") || "", block.getAttribute("data-bcode") || "", false);
    return;
  }
  const unblock = e.target.closest("[data-unblock]");
  if(unblock){
    clearUnavailable(unblock.getAttribute("data-unblock") || "", unblock.getAttribute("data-bcode") || "");
    return;
  }
  const named = e.target.closest("[data-clear-block]");
  if(named){
    clearNamedBlock(named.getAttribute("data-clear-block") || "", named.getAttribute("data-acct") || "");
    return;
  }
  const trade = e.target.closest("[data-trade]");
  if(trade){ openTrade(trade.getAttribute("data-trade") || ""); return; }
  const unit = e.target.closest("[data-unit]");
  if(unit){
    const row = findRow(unit.dataset.unit || "");
    const u = unit.dataset.u || "";
    if(row && u){
      row.order_ui = u;
      const line = unit.closest(".line");
      if(line){
        line.querySelectorAll("[data-unit]").forEach(btn => btn.classList.toggle("on", btn.dataset.u === u));
        const meta = line.querySelector(".qty-edit .meta");
        if(meta) meta.textContent = u;
      }
      scheduleDraftSave(row);
    }
    return;
  }
  const add = e.target.closest("[data-add-product]");
  if(add){ openCatalog(); return; }
  const neu = e.target.closest("[data-new-ap]");
  if(neu){ toggleNewAp(neu.dataset.newAp || ""); return; }
  const apUse = e.target.closest("[data-ap-use]");
  if(apUse){
    applyNewVendor(apRowFromKey(apUse.dataset.apUse || ""), apUse.dataset.acct || "", apUse.dataset.name || "");
    return;
  }
  const back = e.target.closest("[data-vendor-back]");
  if(back){ state.vendorKey = null; state.vendorName = ""; state.historyOnly = false; renderList(); return; }
  const past = e.target.closest("[data-load-history]");
  if(past){ loadVendorHistory(past.getAttribute("data-load-history") || ""); return; }
  const history = e.target.closest("[data-vendor-history]");
  if(history){
    state.q = "";
    const q = document.getElementById("q");
    if(q) q.value = "";
    showVendor(history.getAttribute("data-vendor-history") || "", history.getAttribute("data-vendor-name") || "", true);
    return;
  }
  const open = e.target.closest("[data-open-vendor]");
  if(open){
    const acct = open.getAttribute("data-open-vendor") || "";
    const named = state.items.find(row => (row.vendor || "") === acct);
    showVendor(acct, named ? (named.vendor_name || "") : "", false);
    return;
  }
  const vendors = e.target.closest("[data-vendors]");
  if(vendors){ loadSuppliers(findRow(vendors.dataset.vendors || "")); return; }
  const peers = e.target.closest("[data-peers]");
  if(peers){ loadPeers(findRow(peers.dataset.peers || "")); return; }
  const use = e.target.closest("[data-use]");
  if(use){
    usePeer(findRow(use.dataset.use || ""), use.dataset.peer || "");
    return;
  }
  const fill = e.target.closest("[data-fill]");
  if(fill){
    const row = findRow(fill.dataset.fill || "");
    const q = Number(fill.dataset.fillq);
    if(row && q > 0){
      row.order_qty = q;
      const input = document.querySelector(`input[data-qty="${CSS.escape(fill.dataset.fill || "")}"]`);
      if(input) input.value = qtyText(q);
      scheduleDraftSave(row);
    }
    return;
  }
};
document.getElementById("list").oninput = (e) => {
  const ap = e.target.closest("input[data-apq]");
  if(ap){
    const row = apRowFromKey(ap.dataset.apq || "");
    if(!row) return;
    row.apQ = ap.value;
    scheduleAp(row, ap.dataset.apq || "");
    return;
  }
  const low = e.target.closest("input[data-l]");
  if(low){
    const row = findRow(low.dataset.l || "");
    if(!row) return;
    const text = String(low.value || "").trim();
    if(!text) delete row.order_qtymin;
    else row.order_qtymin = text;
    scheduleDraftSave(row);
    return;
  }
  const input = e.target.closest("input[data-qty]");
  if(!input) return;
  const row = findRow(input.dataset.qty || "");
  if(row){
    row.order_qty = input.value;
    scheduleDraftSave(row);
  }
};
document.getElementById("list").addEventListener("change", (e) => {
  const input = e.target.closest("input[data-l]");
  if(!input) return;
  applyDraftLowStock(findRow(input.dataset.l || ""), input.value);
});
document.getElementById("list").addEventListener("keydown", (e) => {
  const input = e.target.closest("input[data-l]");
  if(!input || e.key !== "Enter") return;
  e.preventDefault();
  input.blur();
});
async function chooseSupplier(row, pick){
  const hit = row && (row.suppliers || []).find(s => s.acctno === pick.value);
  if(!hit || !row) return;
  if(hit.unavailable){
    const name = row.bcode ? ` ${row.bcode}` : "";
    if(!confirm(`เอาเครื่องหมายไม่มีสินค้าออกจาก${name} แล้วใช้บริษัทนี้?`)){
      pick.value = "";
      return;
    }
    setBusy(true, "กำลังเอาเครื่องหมายออก…");
    let failed = null;
    try {
      const res = await fetch("/hq-po/api/blocks/clear", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({bcode: row.bcode, acctno: hit.acctno}),
      });
      const data = await res.json().catch(() => ({}));
      if(!res.ok) failed = new Error(data.message || "เอาเครื่องหมายออกไม่สำเร็จ");
    } catch (err) {
      failed = err;
    } finally {
      setBusy(false);
    }
    if(failed){
      alert(failed.message || "เอาเครื่องหมายออกไม่สำเร็จ");
      pick.value = "";
      return;
    }
    hit.unavailable = false;
  }
  row.vendor = hit.acctno;
  row.vendor_name = hit.name || "";
  row.vendor_blocked = false;
  row._hay = "";
  haystack(row);
  afterVendorChange(row);
}
document.getElementById("list").onchange = (e) => {
  const all = e.target.closest("input[data-select-all]");
  if(all){
    const card = all.closest(".card");
    const on = all.checked;
    if(card){
      card.querySelectorAll("input[type=checkbox][data-key]:not(:disabled)").forEach(box => applyPicked(box, on));
    }
    all.indeterminate = false;
    syncDock();
    return;
  }
  const box = e.target.closest("input[type=checkbox][data-key]");
  if(box){
    applyPicked(box, box.checked);
    syncSelectAll();
    syncDock();
    return;
  }
  const pick = e.target.closest("select[data-pick]");
  if(!pick){ syncDock(); return; }
  chooseSupplier(findRow(pick.dataset.pick || ""), pick);
};
document.getElementById("dockConfirm").onclick = () => openSheet(checkedRows());
document.getElementById("sheetClose").onclick = () => closeSheet();
document.getElementById("varSimple").onclick = () => { if(state.forms) showVariant("simple"); };
document.getElementById("varFull").onclick = () => { if(state.forms) showVariant("full"); };
document.getElementById("sheetPrint").onclick = () => {
  const html = (state.forms && state.forms[state.variant + "_html"]) || "";
  if(!html){ alert("กำลังจัดใบสั่งซื้อ"); return; }
  document.getElementById("printSheet").innerHTML = html;
  document.body.setAttribute("data-print", "po");
  window.print();
};
window.addEventListener("afterprint", () => document.body.removeAttribute("data-print"));
function openPdfInBrowser(url){
  // Real http(s) URL — blob:/<a download> triggers LINE's "ไม่รองรับการดาวน์โหลดไฟล์".
  const absUrl = new URL(url, window.location.origin);
  const abs = absUrl.href;
  const ua = navigator.userAgent || "";
  if(/Line\//i.test(ua) && /Android/i.test(ua)){
    // Hand off to the system browser so Save / Share work outside LINE WebView.
    // Match the page origin (http or https) — hardcoding https breaks LAN HTTP hosts.
    const scheme = (absUrl.protocol || "http:").replace(/:$/, "") || "http";
    const bare = abs.replace(/^https?:\/\//i, "");
    location.href = "intent://" + bare + "#Intent;scheme=" + scheme + ";action=android.intent.action.VIEW;end";
    return;
  }
  const preview = window.open(abs, "_blank", "noopener");
  if(!preview) location.assign(abs);
}
async function ensureSheetShareUrl({force=false}={}){
  if(!force && state.lastShareUrl){
    return {url: state.lastShareUrl, expiresInSeconds: state.lastShareExpires || 604800};
  }
  if(!state.forms){ throw new Error("กำลังจัดใบสั่งซื้อ"); }
  // Do NOT open about:blank before fetch — LINE / mobile WebViews often navigate
  // the same window, so relative fetch then fails with "Failed to fetch".
  const res = await fetch(new URL("/hq-po/api/sheet/pdf", window.location.origin).href, {
    method:"POST",
    headers:{"Content-Type":"application/json"},
    body: JSON.stringify({ ...sheetPayload(), variant: state.variant }),
  });
  const data = await res.json().catch(()=>({}));
  if(!res.ok){
    throw new Error(data.message || "สร้าง PDF ไม่สำเร็จ");
  }
  const url = data.share_url || data.url || "";
  if(!url){
    throw new Error("สร้าง PDF ไม่สำเร็จ");
  }
  const expiresInSeconds = Number(data.expires_in_seconds) || 604800;
  state.lastShareUrl = url;
  state.lastShareExpires = expiresInSeconds;
  return {url, expiresInSeconds};
}
function shareExpiryLabel(seconds){
  const s = Number(seconds);
  if(!Number.isFinite(s) || s <= 0) return "7 วัน";
  const days = Math.round(s / 86400);
  if(days >= 1 && Math.abs(s - days * 86400) < 60) return days + " วัน";
  const hours = Math.round(s / 3600);
  if(hours >= 1) return hours + " ชั่วโมง";
  return Math.max(1, Math.round(s / 60)) + " นาที";
}
function buildShareClipboardText(url, expiresInSeconds){
  const groups = groupsOf(state.sheet || []);
  const docnos = [...new Set(groups.map(g => String(g.docno || "").trim()).filter(Boolean))];
  const vendors = [...new Set(groups.map(g => String(g.vendor || "").trim()).filter(Boolean))];
  const dates = groups.map(g => orderDateText(g.docdate)).filter(Boolean);
  const dateText = dates[0] || orderDateText(todayBangkok()) || todayBangkok();
  return [
    "ประเภทเอกสาร: ใบสั่งซื้อ",
    "เลขที่เอกสาร: " + (docnos.join(", ") || "ยังไม่ออกเลข"),
    "วันที่: " + dateText,
    "รหัสบริษัท: " + (vendors.join(", ") || "—"),
    "อายุลิงก์: " + shareExpiryLabel(expiresInSeconds),
    "",
    String(url || ""),
  ].join("\n");
}
async function openSheetPdf(){
  setBusy(true, "กำลังสร้าง PDF…");
  try {
    const {url} = await ensureSheetShareUrl();
    openPdfInBrowser(url);
  } catch (err) {
    const msg = String((err && err.message) || "");
    alert(
      msg === "Failed to fetch" || /NetworkError/i.test(msg)
        ? "เชื่อมต่อเซิร์ฟเวอร์ไม่สำเร็จ กรุณาลองใหม่"
        : (msg || "สร้าง PDF ไม่สำเร็จ")
    );
  } finally {
    setBusy(false);
  }
}
async function tryCopyText(text){
  let ok = false;
  if(navigator.clipboard && window.isSecureContext){
    try{ await navigator.clipboard.writeText(text); ok = true; }catch(_){ ok = false; }
  }
  if(!ok) ok = copyTextFallback(text);
  return ok;
}
function hideShareCopyFallback(){
  const box = document.getElementById("shareCopyBox");
  if(box) box.hidden = true;
}
function showShareCopyFallback(text){
  const box = document.getElementById("shareCopyBox");
  const ta = document.getElementById("shareCopyText");
  if(!box || !ta) return;
  ta.value = text;
  box.hidden = false;
  try{
    ta.focus();
    ta.select();
    ta.setSelectionRange(0, text.length);
  }catch(_){}
}
async function copyShareFallbackManual(){
  const ta = document.getElementById("shareCopyText");
  const text = (ta && ta.value) || "";
  if(!text) return;
  const ok = await tryCopyText(text);
  if(ok){
    hideShareCopyFallback();
    showCopyToast("คัดลอกลิงก์แชร์แล้ว");
  } else {
    showCopyToast("คัดลอกไม่สำเร็จ");
    if(ta){
      try{
        ta.focus();
        ta.select();
        ta.setSelectionRange(0, text.length);
      }catch(_){}
    }
  }
}
async function copyShareUrlText(text){
  const ok = await tryCopyText(text);
  if(ok){
    showCopyToast("คัดลอกลิงก์แชร์แล้ว");
    return;
  }
  showShareCopyFallback(text);
}
async function copyShareUrl(url, expiresInSeconds){
  await copyShareUrlText(buildShareClipboardText(url, expiresInSeconds));
}
document.getElementById("shareCopyClose").onclick = () => hideShareCopyFallback();
document.getElementById("shareCopyDismiss").onclick = () => hideShareCopyFallback();
document.getElementById("shareCopyBtn").onclick = () => { copyShareFallbackManual(); };
document.getElementById("shareCopyBox").addEventListener("click", (e) => {
  if(e.target === e.currentTarget) hideShareCopyFallback();
});
document.getElementById("sheetPdf").onclick = () => { openSheetPdf(); };
document.getElementById("sheetShare").onclick = async () => {
  setBusy(true, "กำลังสร้างลิงก์แชร์…");
  try {
    // Always hit the API so TTL/token refresh without requiring View PDF first.
    const {url, expiresInSeconds} = await ensureSheetShareUrl({force:true});
    await copyShareUrl(url, expiresInSeconds);
  } catch (err) {
    const msg = String((err && err.message) || "");
    alert(
      msg === "Failed to fetch" || /NetworkError/i.test(msg)
        ? "เชื่อมต่อเซิร์ฟเวอร์ไม่สำเร็จ กรุณาลองใหม่"
        : (msg || "สร้างลิงก์แชร์ไม่สำเร็จ")
    );
  } finally {
    setBusy(false);
  }
};
function closeOriginalPo(){
  const box = document.getElementById("origPo");
  if(box) box.hidden = true;
}
function originalShareText(data, url, expiresInSeconds){
  const vendor = String((data && (data.vendor_acctno || data.vendor_name)) || "").trim();
  const dateText = orderDateText(data && data.ordered_at) || "";
  return [
    "ประเภทเอกสาร: ใบสั่งซื้อ",
    "เลขที่เอกสาร: " + String((data && data.docno) || "—"),
    "วันที่: " + (dateText || "—"),
    "รหัสบริษัท: " + (vendor || "—"),
    "อายุลิงก์: " + shareExpiryLabel(expiresInSeconds),
    "",
    String(url || ""),
  ].join("\n");
}
async function mintOriginalShare(docno){
  const key = String(docno || "").trim();
  if(!key) throw new Error("ไม่มีเลขที่ใบสั่งซื้อ");
  if(state.origPo && state.origPo.docno === key && state.origPo.share_url){
    return state.origPo;
  }
  const res = await fetch(new URL("/hq-po/api/original/share", window.location.origin).href, {
    method:"POST",
    headers:{"Content-Type":"application/json"},
    body: JSON.stringify({docno: key, variant: "simple"}),
  });
  const data = await res.json().catch(()=>({}));
  if(!res.ok) throw new Error(data.message || "เปิดใบสั่งซื้อต้นฉบับไม่สำเร็จ");
  const url = data.share_url || data.url || "";
  if(!url) throw new Error("เปิดใบสั่งซื้อต้นฉบับไม่สำเร็จ");
  state.origPo = Object.assign({}, data, {share_url: url});
  return state.origPo;
}
async function openOriginalPo(docno){
  const key = String(docno || "").trim();
  if(!key) return;
  const box = document.getElementById("origPo");
  document.getElementById("origPoTitle").textContent = "ใบสั่งซื้อต้นฉบับ " + key;
  document.getElementById("origPoSub").textContent = "";
  document.getElementById("origPoNote").textContent = "เอกสารตามรายการและราคาตอนออกใบสั่งซื้อ — เปิด PDF พิมพ์ หรือแชร์ได้ แม้รับครบ ยกเลิกบางรายการ หรือลิงก์แชร์เดิมหมดอายุ";
  if(box) box.hidden = false;
  setBusy(true, "กำลังเปิดใบสั่งซื้อต้นฉบับ…");
  try {
    const data = await mintOriginalShare(key);
    const bits = [];
    if(data.vendor_name || data.vendor_acctno) bits.push(data.vendor_name || data.vendor_acctno);
    if(data.ordered_at) bits.push(orderDateText(data.ordered_at));
    document.getElementById("origPoSub").textContent = bits.join(" · ");
    if(data.source === "reconstructed"){
      document.getElementById("origPoNote").textContent = "ไม่พบไฟล์ PDF ที่เก็บตอนส่งเซลล์ — แสดงรายการตามใบสั่งซื้อที่บันทึกไว้ รวมรายการที่ยกเลิกภายหลัง";
    }
  } catch (err) {
    closeOriginalPo();
    const msg = String((err && err.message) || "");
    alert(
      msg === "Failed to fetch" || /NetworkError/i.test(msg)
        ? "เชื่อมต่อเซิร์ฟเวอร์ไม่สำเร็จ กรุณาลองใหม่"
        : (msg || "เปิดใบสั่งซื้อต้นฉบับไม่สำเร็จ")
    );
  } finally {
    setBusy(false);
  }
}
async function openOriginalPdf(){
  const docno = (state.origPo && state.origPo.docno) || "";
  setBusy(true, "กำลังเปิด PDF…");
  try {
    const data = await mintOriginalShare(docno);
    openPdfInBrowser(data.share_url);
  } catch (err) {
    const msg = String((err && err.message) || "");
    alert(
      msg === "Failed to fetch" || /NetworkError/i.test(msg)
        ? "เชื่อมต่อเซิร์ฟเวอร์ไม่สำเร็จ กรุณาลองใหม่"
        : (msg || "เปิด PDF ไม่สำเร็จ")
    );
  } finally {
    setBusy(false);
  }
}
document.getElementById("origPoClose").onclick = () => closeOriginalPo();
document.getElementById("origPo").addEventListener("click", (e) => {
  if(e.target.id === "origPo") closeOriginalPo();
});
document.getElementById("origPoPdf").onclick = () => { openOriginalPdf(); };
document.getElementById("origPoPrint").onclick = () => { openOriginalPdf(); };
document.getElementById("origPoShare").onclick = async () => {
  const docno = (state.origPo && state.origPo.docno) || "";
  setBusy(true, "กำลังสร้างลิงก์แชร์…");
  try {
    const data = await mintOriginalShare(docno);
    await copyShareUrlText(originalShareText(data, data.share_url, data.expires_in_seconds));
  } catch (err) {
    const msg = String((err && err.message) || "");
    alert(
      msg === "Failed to fetch" || /NetworkError/i.test(msg)
        ? "เชื่อมต่อเซิร์ฟเวอร์ไม่สำเร็จ กรุณาลองใหม่"
        : (msg || "สร้างลิงก์แชร์ไม่สำเร็จ")
    );
  } finally {
    setBusy(false);
  }
};
document.getElementById("sheetCommit").onclick = () => confirmRows(state.sheet || []);
function openSavedSheet(id){
  const order = (state.orders || []).find(row => row.order_id === id);
  if(!order) return;
  const rows = (order.lines || []).filter(line => !line.canceled_at).map(line => ({
    confirmable: true,
    vendor: order.vendor_acctno || "",
    vendor_name: order.vendor_name || "",
    docno: order.docno || "",
    docdate: order.ordered_at || "",
    bcode: line.bcode || "",
    descr: line.descr || "",
    qty: line.qty,
    order_qty: line.qty,
    ui: line.ui || "",
  }));
  openSheet(rows, {saved:true});
}
document.getElementById("orders").onclick = (e) => {
  const sheet = e.target.closest("[data-sheet]");
  if(sheet){ openSavedSheet(sheet.getAttribute("data-sheet")); return; }
  const trade = e.target.closest("[data-trade]");
  if(trade){ openTrade(trade.getAttribute("data-trade") || ""); return; }
  const lineBtn = e.target.closest("[data-cancel-line]");
  if(lineBtn){
    cancelLine(lineBtn.getAttribute("data-cancel-line"), lineBtn.getAttribute("data-line"), lineBtn.getAttribute("data-bcode") || "");
    return;
  }
  const noStock = e.target.closest("[data-block-ordered]");
  if(noStock){
    markUnavailable(noStock.getAttribute("data-block-ordered") || "", noStock.getAttribute("data-bcode") || "", true);
    return;
  }
  const btn = e.target.closest("[data-cancel]");
  if(btn) cancelOrder(btn.getAttribute("data-cancel"));
};
document.getElementById("viewVendor").classList.toggle("on", state.view==="vendor");
document.getElementById("viewProduct").classList.toggle("on", state.view==="product");
syncViewHint();
loadSuggest();
</script>
</body>
</html>
"""
