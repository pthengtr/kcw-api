"""Shared Google Apps–style launcher chrome injected into every staff UI."""

from __future__ import annotations

import json
from html import escape

# Idle timeout before warn+logout (ms). 4 hours — session cookie still caps overall life.
IDLE_TIMEOUT_MS = 4 * 60 * 60 * 1000
IDLE_WARN_MS = 60 * 1000
RETURN_PATH_KEY = "kcw_return_path"


def render_shell_html(
    *,
    service_id: str,
    api_base: str,
    user_name: str = "",
    branch: str = "",
) -> str:
    who = escape((user_name or "").strip() or "ผู้ใช้")
    site = escape((branch or "").strip().upper() or "")
    cfg = {
        "serviceId": service_id,
        "apiBase": api_base.rstrip("/"),
        "idleMs": IDLE_TIMEOUT_MS,
        "warnMs": IDLE_WARN_MS,
    }
    cfg_json = json.dumps(cfg, ensure_ascii=False)
    branch_chip = f'<span class="kcw-shell-branch">{site}</span>' if site else ""
    return f"""
<style id="kcw-shell-css">
/* Dedicated launcher strip — never overlays host Service controls. */
html.kcw-shell-pad{{--kcw-shell-h:56px}}
html.kcw-shell-pad body{{padding-top:var(--kcw-shell-h) !important}}
html.kcw-shell-pad header,
html.kcw-shell-pad .hdr,
html.kcw-shell-pad .appbar{{top:var(--kcw-shell-h) !important}}
/* Full-screen document viewers sit below the launcher strip so 9-dot never covers toolbar. */
html.kcw-shell-pad #sheet,
html.kcw-shell-pad #catalog,
html.kcw-shell-pad #hist,
html.kcw-shell-pad #poBox,
html.kcw-shell-pad #photo,
html.kcw-shell-pad .kcw-doc-overlay{{top:var(--kcw-shell-h) !important}}
/* Shared document chrome — compact toolbar under the shell strip. */
.kcw-doc-toolbar{{display:flex;align-items:center;gap:8px;flex-wrap:nowrap;
  padding:8px 10px;background:#fff;border-bottom:1px solid #e2e8f0;
  position:sticky;top:0;z-index:5}}
.kcw-doc-toolbar .kcw-doc-x{{flex:none;width:40px;min-width:40px;min-height:40px;padding:0;
  border:1px solid #e2e8f0;border-radius:10px;background:#fff;color:#0f172a;
  font-size:22px;line-height:1;font-weight:600;cursor:pointer}}
.kcw-doc-toolbar .kcw-doc-seg{{display:inline-flex;flex:1;min-width:0;gap:2px;padding:3px;
  border-radius:10px;background:#f1f5f9;border:1px solid #e2e8f0}}
.kcw-doc-toolbar .kcw-doc-seg button{{flex:1;min-height:36px;border:0;border-radius:8px;
  background:transparent;color:#64748b;font:inherit;font-weight:650;font-size:13px;cursor:pointer;padding:6px 8px}}
.kcw-doc-toolbar .kcw-doc-seg button.on{{background:#1d4ed8;color:#fff}}
.kcw-doc-toolbar .kcw-doc-print{{flex:none;min-height:40px;padding:0 16px;border:0;border-radius:10px;
  background:#1d4ed8;color:#fff;font:inherit;font-weight:700;font-size:14px;cursor:pointer;white-space:nowrap}}
#kcw-shell-root{{position:fixed;top:0;left:0;right:0;z-index:10050;pointer-events:none;
  font-family:Prompt,"Noto Sans Thai",system-ui,sans-serif}}
#kcw-shell-root.kcw-shell-rooted{{position:static;z-index:auto;left:auto;right:auto}}
#kcw-shell-root *{{box-sizing:border-box}}
.kcw-shell-bar{{pointer-events:auto;display:flex;align-items:center;justify-content:flex-end;gap:8px;
  width:100%;min-height:48px;
  padding:max(6px,env(safe-area-inset-top)) max(12px,env(safe-area-inset-right)) 6px 12px;
  background:rgba(248,250,252,.96);border-bottom:1px solid #e2e8f0;backdrop-filter:blur(8px);
  box-shadow:0 1px 0 rgba(15,23,42,.04)}}
.kcw-shell-who{{display:flex;flex-direction:column;align-items:flex-end;line-height:1.2;
  max-width:min(48vw,220px);color:#0f172a;padding:2px 4px}}
.kcw-shell-name{{font-size:12px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%}}
.kcw-shell-branch{{font-size:11px;color:#64748b}}
/* Beat host-page `button {{ background }}` resets (e.g. online-sale red buttons). */
#kcw-shell-root button.kcw-shell-btn{{
  pointer-events:auto;width:40px;height:40px;min-width:40px;min-height:40px;padding:0;
  border:0;border-radius:12px;background:#0f172a !important;color:#fff !important;
  display:grid;place-items:center;cursor:pointer;font:inherit;line-height:1;
  box-shadow:0 0 0 1px rgba(15,23,42,.12),0 4px 12px rgba(15,23,42,.18)}}
#kcw-shell-root button.kcw-shell-btn:hover,
#kcw-shell-root button.kcw-shell-btn:focus-visible{{
  background:#020617 !important;outline:2px solid #93c5fd;outline-offset:2px}}
#kcw-shell-root button.kcw-shell-btn svg{{width:20px;height:20px;display:block}}
#kcwShellSlot{{display:inline-flex;align-items:center;flex:0 0 auto}}
#kcwShellSlot button.kcw-shell-btn{{
  background:rgba(255,255,255,.18) !important;color:#fff !important;
  box-shadow:inset 0 0 0 1px rgba(255,255,255,.85),0 4px 12px rgba(0,0,0,.18)}}
#kcwShellSlot button.kcw-shell-btn:hover,
#kcwShellSlot button.kcw-shell-btn:focus-visible{{
  background:rgba(255,255,255,.28) !important}}
.kcw-shell-backdrop{{pointer-events:auto;position:fixed;inset:0;background:rgba(15,23,42,.35);
  opacity:0;visibility:hidden;transition:opacity .15s ease;z-index:10050}}
.kcw-shell-backdrop.open{{opacity:1;visibility:visible}}
.kcw-shell-panel{{pointer-events:auto;position:fixed;top:calc(var(--kcw-shell-h,56px) + 8px);
  right:max(10px,env(safe-area-inset-right));width:min(320px,calc(100vw - 20px));
  background:#fff;color:#0f172a;border-radius:16px;box-shadow:0 18px 50px rgba(15,23,42,.28);
  transform:translateY(-6px) scale(.98);opacity:0;visibility:hidden;z-index:10055;
  transition:opacity .15s ease,transform .15s ease;overflow:hidden;
  display:flex;flex-direction:column;max-height:calc(100vh - var(--kcw-shell-h,56px) - 16px);
  max-height:calc(100dvh - var(--kcw-shell-h,56px) - 16px)}}
.kcw-shell-panel.open{{opacity:1;visibility:visible;transform:none}}
.kcw-shell-panel-hd{{display:flex;align-items:center;justify-content:space-between;gap:8px;
  padding:8px 14px;border-bottom:1px solid #e2e8f0;flex:none}}
.kcw-shell-panel-hd strong{{font-size:14px}}
.kcw-shell-panel-hd .kcw-shell-hd-r{{display:flex;align-items:center;gap:6px}}
#kcw-shell-root button.kcw-shell-x{{width:32px;height:32px;min-width:32px;min-height:32px;padding:0;
  border:0;border-radius:8px;background:transparent !important;color:#1D3248 !important;
  display:grid;place-items:center;cursor:pointer}}
#kcw-shell-root button.kcw-shell-x:hover,
#kcw-shell-root button.kcw-shell-x:focus-visible{{background:#EFF3F7 !important;outline:none}}
#kcw-shell-root button.kcw-shell-x svg{{width:20px;height:20px;display:block}}
.kcw-shell-grid{{display:grid;grid-template-columns:repeat(3,1fr);gap:0 4px;padding:6px 10px 6px;
  flex:1 1 auto;min-height:0;overflow-y:auto;overscroll-behavior:contain}}
.kcw-shell-tile{{appearance:none;border:0;background:transparent;border-radius:14px;
  padding:6px 2px;min-height:90px;min-width:0;display:flex;flex-direction:column;align-items:center;
  justify-content:center;gap:5px;cursor:pointer;font:inherit;color:#1D3248}}
.kcw-shell-tile:hover{{background:#F5F8FB}}
.kcw-shell-tile:focus-visible{{outline:2px solid #1D3248;outline-offset:-2px}}
.kcw-shell-tile.current,
.kcw-shell-tile.current:hover{{background:#E1EAF5}}
.kcw-shell-tile .ico{{width:52px;height:52px;flex:none;border-radius:16px;background:#EFF3F7;color:#1D3248;
  display:grid;place-items:center;pointer-events:none}}
.kcw-shell-tile .ico svg{{width:30px;height:30px;display:block;fill:none;stroke:#1D3248;
  stroke-width:1.6;stroke-linecap:round;stroke-linejoin:round}}
.kcw-shell-tile .lbl{{font-size:12px;font-weight:600;text-align:center;line-height:1.25;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%;pointer-events:none}}
.kcw-shell-foot{{display:flex;gap:8px;padding:2px 12px 10px;flex:none}}
#kcw-shell-root .kcw-shell-foot button{{flex:1;min-height:40px;border-radius:10px;border:1px solid #e2e8f0;
  background:#fff !important;color:#0f172a !important;font:inherit;font-weight:600;cursor:pointer}}
#kcw-shell-root .kcw-shell-foot button.logout{{border-color:#fecaca;color:#b91c1c !important;background:#fef2f2 !important}}
.kcw-shell-idle{{pointer-events:auto;position:fixed;inset:0;z-index:10060;background:rgba(15,23,42,.55);
  display:none;place-items:center;padding:16px}}
.kcw-shell-idle.open{{display:grid}}
.kcw-shell-idle-card{{background:#fff;border-radius:16px;padding:18px;max-width:360px;width:100%;
  box-shadow:0 18px 50px rgba(15,23,42,.35)}}
.kcw-shell-idle-card h2{{margin:0 0 8px;font-size:16px}}
.kcw-shell-idle-card p{{margin:0 0 14px;font-size:13px;color:#475569;line-height:1.45}}
.kcw-shell-idle-card .row{{display:flex;gap:8px}}
#kcw-shell-root .kcw-shell-idle-card button{{flex:1;min-height:40px;border-radius:10px;border:0;font:inherit;font-weight:600;cursor:pointer}}
#kcw-shell-root .kcw-shell-idle-card .stay{{background:#1d4ed8 !important;color:#fff !important}}
#kcw-shell-root .kcw-shell-idle-card .out{{background:#fee2e2 !important;color:#991b1b !important}}
</style>
<div id="kcw-shell-root" data-kcw-shell="1" aria-live="polite">
  <div class="kcw-shell-bar">
    <div class="kcw-shell-who" title="ผู้ใช้ที่เข้าสู่ระบบ">
      <span class="kcw-shell-name">{who}</span>
      {branch_chip}
    </div>
    <button type="button" class="kcw-shell-btn" id="kcwShellMenuBtn" aria-label="เมนูบริการ" aria-haspopup="dialog" aria-expanded="false">
      <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="5" cy="5" r="2" fill="currentColor"/><circle cx="12" cy="5" r="2" fill="currentColor"/><circle cx="19" cy="5" r="2" fill="currentColor"/><circle cx="5" cy="12" r="2" fill="currentColor"/><circle cx="12" cy="12" r="2" fill="currentColor"/><circle cx="19" cy="12" r="2" fill="currentColor"/><circle cx="5" cy="19" r="2" fill="currentColor"/><circle cx="12" cy="19" r="2" fill="currentColor"/><circle cx="19" cy="19" r="2" fill="currentColor"/></svg>
    </button>
  </div>
  <div class="kcw-shell-backdrop" id="kcwShellBackdrop" hidden></div>
  <div class="kcw-shell-panel" id="kcwShellPanel" role="dialog" aria-label="เมนูบริการ" hidden>
    <div class="kcw-shell-panel-hd">
      <strong>บริการ</strong>
      <span class="kcw-shell-hd-r">
        <span style="font-size:12px;color:#64748b" id="kcwShellSiteLabel"></span>
        <button type="button" class="kcw-shell-x" id="kcwShellClose" aria-label="ปิด"><svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg></button>
      </span>
    </div>
    <div class="kcw-shell-grid" id="kcwShellGrid"></div>
    <div class="kcw-shell-foot">
      <button type="button" class="logout" id="kcwShellLogout">ออกจากระบบ</button>
    </div>
  </div>
  <div class="kcw-shell-idle" id="kcwShellIdle" role="alertdialog" aria-label="หมดเวลา">
    <div class="kcw-shell-idle-card">
      <h2>ใกล้หมดเวลาใช้งาน</h2>
      <p>ไม่มีการใช้งานสักครู่แล้ว จะออกจากระบบอัตโนมัติเพื่อความปลอดภัย</p>
      <div class="row">
        <button type="button" class="stay" id="kcwShellStay">ใช้งานต่อ</button>
        <button type="button" class="out" id="kcwShellIdleOut">ออกจากระบบ</button>
      </div>
    </div>
  </div>
</div>
<script>
(function(){{
  if (window.kcwShell && window.kcwShell.__booted) return;
  const CFG = {cfg_json};
  const api = (CFG.apiBase || "").replace(/\\/$/, "");
  const state = {{ open:false, services:[], dirty:false }};

  function isDirty(){{
    if (typeof window.__kcwUnsaved === "boolean") return window.__kcwUnsaved;
    if (window.kcwShell && typeof window.kcwShell._dirty === "boolean") return window.kcwShell._dirty;
    return false;
  }}
  function confirmLeave(msg){{
    if (!isDirty()) return true;
    return window.confirm(msg || "มีงานที่ยังไม่ได้บันทึก ต้องการออกจากหน้านี้หรือไม่?");
  }}

  async function apiFetch(path, opts){{
    const r = await fetch(api + path, Object.assign({{ credentials:"same-origin" }}, opts||{{}}));
    let data = null;
    try {{ data = await r.json(); }} catch (e) {{ data = null; }}
    if (!r.ok) {{
      const msg = (data && (data.message || data.error)) || ("HTTP " + r.status);
      throw new Error(msg);
    }}
    return data;
  }}

  const root = document.getElementById("kcw-shell-root");
  const btn = document.getElementById("kcwShellMenuBtn");
  const panel = document.getElementById("kcwShellPanel");
  const backdrop = document.getElementById("kcwShellBackdrop");
  const grid = document.getElementById("kcwShellGrid");
  const siteLabel = document.getElementById("kcwShellSiteLabel");
  const idle = document.getElementById("kcwShellIdle");
  const bar = root ? root.querySelector(".kcw-shell-bar") : null;
  // Pages with a colored sticky header can host the 9-dot in #kcwShellSlot
  // so it is not lost under/against the header paint.
  const slot = document.getElementById("kcwShellSlot");
  let rooted = false;
  if (slot && btn && bar) {{
    slot.appendChild(btn);
    bar.style.display = "none";
    if (root) root.classList.add("kcw-shell-rooted");
    rooted = true;
  }}

  // Reserve a dedicated top strip so the launcher never covers host controls.
  function syncShellPad(){{
    if (rooted || !bar) {{
      document.documentElement.classList.remove("kcw-shell-pad");
      document.documentElement.style.removeProperty("--kcw-shell-h");
      return;
    }}
    const h = Math.ceil(bar.getBoundingClientRect().height || bar.offsetHeight || 56);
    document.documentElement.style.setProperty("--kcw-shell-h", h + "px");
    document.documentElement.classList.add("kcw-shell-pad");
  }}
  syncShellPad();
  window.addEventListener("resize", syncShellPad, {{ passive:true }});
  if (window.visualViewport) {{
    window.visualViewport.addEventListener("resize", syncShellPad, {{ passive:true }});
  }}

  function setOpen(v){{
    state.open = !!v;
    btn.setAttribute("aria-expanded", state.open ? "true" : "false");
    panel.hidden = !state.open;
    backdrop.hidden = !state.open;
    panel.classList.toggle("open", state.open);
    backdrop.classList.toggle("open", state.open);
  }}

  // One distinct outline icon per service id (24x24 viewBox, stroked navy via CSS).
  const ICONS = {{
    "stock-check": '<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3z"/><path d="M4 7.5l8 4.5 8-4.5M12 12v9"/>',
    "companion": '<rect x="3" y="5.5" width="18" height="13" rx="2.5"/><path d="M3 10h18M7 15h3"/>',
    "parts9-explorer": '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.4-4.4"/>',
    "transfer": '<path d="M4 8h14M14 4l4 4-4 4M20 16H6M10 12l-4 4 4 4"/>',
    "hq-po": '<rect x="5" y="4" width="14" height="17" rx="2"/><path d="M9 4V3h6v1M9 11h6M9 15h4"/>',
    "hq-receive": '<path d="M12 3v10M8 9l4 4 4-4M4 14v5h16v-5M4 14h4l1 2h6l1-2h4"/>',
    "hq-transport": '<path d="M2 6h12v10H2zM14 9h4l4 4v3h-8"/><circle cx="6" cy="18" r="2"/><circle cx="17" cy="18" r="2"/>',
    "hq-putaway": '<path d="M4 3v18M20 3v18M4 9h16M4 15h16M8 6.5h3M13 12h3M7 18h4"/>',
    "sale-cash": '<path d="M11 15h2a2 2 0 1 0 0-4h-3c-.6 0-1.1.2-1.4.6L3 17"/><path d="m7 21 1.6-1.4c.3-.4.8-.6 1.4-.6h4c1.1 0 2.1-.4 2.8-1.2l4.6-4.4a2 2 0 0 0-2.75-2.91l-4.2 3.9"/><path d="m2 16 6 6"/><circle cx="16" cy="9" r="2.9"/><circle cx="6" cy="5" r="3"/>',
    "sale-credit": '<path d="M6 22a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h8a2.4 2.4 0 0 1 1.704.706l3.588 3.588A2.4 2.4 0 0 1 20 8v12a2 2 0 0 1-2 2z"/><path d="M14 2v5a1 1 0 0 0 1 1h5"/><path d="M10 9H8"/><path d="M16 13H8"/><path d="M16 17H8"/>',
    "sale-special": '<path d="M12 22V12"/><path d="M16 17h6"/><path d="M19 14v6"/><path d="M21 10.535V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.729l7 4a2 2 0 0 0 2 .001l1.675-.955"/><path d="M3.29 7 12 12l8.71-5"/><path d="m7.5 4.27 8.997 5.148"/>',
    "sale-backorder": '<path d="M12 22V12"/><path d="M20.27 18.27 22 20"/><path d="M21 10.498V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.729l7 4a2 2 0 0 0 2 .001l.98-.559"/><path d="M3.29 7 12 12l8.71-5"/><path d="m7.5 4.27 8.997 5.148"/><circle cx="18.5" cy="16.5" r="2.5"/>',
    "online-sale": '<path d="M3 4h2l2.4 11h10.2l2-8H6.2"/><circle cx="9" cy="19" r="1.5"/><circle cx="17" cy="19" r="1.5"/>',
    "pay-notes": '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6"/>',
    "receive-notes": '<rect x="3" y="6" width="18" height="12" rx="2"/><circle cx="12" cy="12" r="2.5"/><path d="M6.5 12h.01M17.5 12h.01"/>'
  }};
  const ICON_FALLBACK = '<rect x="4" y="4" width="6" height="6" rx="1.5"/><rect x="14" y="4" width="6" height="6" rx="1.5"/><rect x="4" y="14" width="6" height="6" rx="1.5"/><rect x="14" y="14" width="6" height="6" rx="1.5"/>';
  function iconSvg(svc){{
    return '<svg viewBox="0 0 24 24" aria-hidden="true">' + (ICONS[svc.id] || ICON_FALLBACK) + '</svg>';
  }}

  function renderGrid(services){{
    grid.innerHTML = "";
    (services || []).forEach(function(svc){{
      const b = document.createElement("button");
      b.type = "button";
      b.className = "kcw-shell-tile" + (svc.current ? " current" : "");
      b.dataset.id = svc.id;
      b.innerHTML = '<span class="ico">' + iconSvg(svc) + '</span><span class="lbl"></span>';
      b.querySelector(".lbl").textContent = svc.label;
      if (svc.current) b.setAttribute("aria-current", "page");
      b.addEventListener("click", function(){{ switchTo(svc.id, !!svc.current); }});
      grid.appendChild(b);
    }});
  }}

  async function loadServices(){{
    const data = await apiFetch("/services");
    state.services = data.services || [];
    if (siteLabel) siteLabel.textContent = data.site || "";
    renderGrid(state.services);
  }}

  async function switchTo(id, same){{
    if (same) {{ setOpen(false); return; }}
    if (!confirmLeave("มีงานที่ยังไม่ได้บันทึก ต้องการเปลี่ยนบริการหรือไม่?")) return;
    try {{
      const data = await apiFetch("/switch", {{
        method:"POST",
        headers:{{"Content-Type":"application/json"}},
        body: JSON.stringify({{ service_id: id }})
      }});
      setOpen(false);
      if (data && data.url) window.location.href = data.url;
    }} catch (e) {{
      alert("เปลี่ยนบริการไม่สำเร็จ: " + (e && e.message ? e.message : e));
    }}
  }}

  const RETURN_KEY = "kcw_return_path";
  function rememberReturn(){{
    try {{
      sessionStorage.setItem(RETURN_KEY, location.pathname + location.search + location.hash);
    }} catch (e) {{ /* private mode */ }}
  }}
  function consumeReturn(){{
    try {{
      const v = sessionStorage.getItem(RETURN_KEY);
      if (!v || v.charAt(0) !== "/" || v.indexOf("//") === 0) return;
      sessionStorage.removeItem(RETURN_KEY);
      const here = location.pathname + location.search + location.hash;
      if (v === here) return;
      const base = (CFG.apiBase || "").replace(/\\/_shell\\/?$/, "");
      if (base && !(v === base || v.indexOf(base + "/") === 0)) return;
      window.location.replace(v);
    }} catch (e) {{ /* ignore */ }}
  }}

  async function doLogout(){{
    if (!confirmLeave("มีงานที่ยังไม่ได้บันทึก ต้องการออกจากระบบหรือไม่?")) return;
    rememberReturn();
    try {{
      await apiFetch("/logout", {{ method:"POST" }});
    }} catch (e) {{ /* still leave */ }}
    setOpen(false);
    document.body.innerHTML = "<main style='font-family:system-ui;padding:24px'><h1>ออกจากระบบแล้ว</h1><p>พิมพ์ชื่อบริการใน LINE แล้วเปิดลิงก์เดิมได้ — ระบบจะพากลับหน้าที่ค้างไว้ให้</p><p style='color:#64748b;font-size:13px'>ลิงก์จาก LINE ใช้ซ้ำได้จนกว่าจะออกจากระบบครบรอบ session</p></main>";
  }}
  consumeReturn();

  btn.addEventListener("click", async function(){{
    if (state.open) {{ setOpen(false); return; }}
    try {{
      await loadServices();
      setOpen(true);
    }} catch (e) {{
      alert("โหลดเมนูไม่สำเร็จ: " + (e && e.message ? e.message : e));
    }}
  }});
  backdrop.addEventListener("click", function(){{ setOpen(false); }});
  document.getElementById("kcwShellClose").addEventListener("click", function(){{ setOpen(false); }});
  document.getElementById("kcwShellLogout").addEventListener("click", doLogout);
  document.addEventListener("keydown", function(ev){{
    if (ev.key === "Escape") {{
      setOpen(false);
      idle.classList.remove("open");
    }}
  }});

  // Idle timeout
  let last = Date.now();
  let warnTimer = null;
  let logoutTimer = null;
  function bump(){{ last = Date.now(); }}
  ["pointerdown","keydown","touchstart","scroll","mousemove"].forEach(function(ev){{
    window.addEventListener(ev, bump, {{ passive:true, capture:true }});
  }});
  function armIdle(){{
    clearTimeout(warnTimer);
    clearTimeout(logoutTimer);
    const remain = Math.max(0, (CFG.idleMs || 0) - (Date.now() - last));
    warnTimer = setTimeout(function(){{
      idle.classList.add("open");
      logoutTimer = setTimeout(function(){{ doLogout(); }}, CFG.warnMs || 60000);
    }}, remain);
  }}
  document.getElementById("kcwShellStay").addEventListener("click", function(){{
    idle.classList.remove("open");
    bump();
    armIdle();
  }});
  document.getElementById("kcwShellIdleOut").addEventListener("click", doLogout);
  setInterval(function(){{
    if (Date.now() - last >= (CFG.idleMs || 0) && !idle.classList.contains("open")) armIdle();
  }}, 15000);
  armIdle();

  window.kcwShell = {{
    __booted: true,
    _dirty: false,
    isDirty: isDirty,
    setDirty: function(v){{ state.dirty = !!v; window.__kcwUnsaved = !!v; window.kcwShell._dirty = !!v; }},
    open: function(){{ btn.click(); }},
    close: function(){{ setOpen(false); }},
    logout: doLogout
  }};
}})();
</script>
"""


def inject_shell(
    html: str,
    *,
    service_id: str,
    api_base: str,
    user_name: str = "",
    branch: str = "",
) -> str:
    """Insert shell chrome before ``</body>`` (or append)."""
    if 'data-kcw-shell="1"' in html:
        return html
    snippet = render_shell_html(
        service_id=service_id,
        api_base=api_base,
        user_name=user_name,
        branch=branch,
    )
    lower = html.lower()
    idx = lower.rfind("</body>")
    if idx >= 0:
        return html[:idx] + snippet + html[idx:]
    return html + snippet
