"""Service 3 router — putaway (mobile)."""
from __future__ import annotations

import html as html_lib

from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from src.hq_receive import putaway
from src.hq_receive.guards import HqReceiveError
from src.staff_shell.wiring import shell_page, wire_shell

from app.routers import hq_receive as _hr

router = APIRouter(prefix="/hq-putaway", tags=["kcw-hq-putaway"])


class StoreBody(BaseModel):
    line_no: int = 0
    qty_stored: float = 0
    location1: str | None = None


class StoreBatchBody(BaseModel):
    items: list[dict] = Field(default_factory=list)


def _err(exc: Exception) -> JSONResponse:
    if isinstance(exc, HqReceiveError):
        return JSONResponse({"error": exc.code, "message": exc.message, "detail": exc.message}, status_code=400)
    return JSONResponse({"error": "server_error", "message": str(exc), "detail": str(exc)}, status_code=500)


_PAGE_HTML = """<!doctype html>
<html lang="th"><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>จัดเก็บสินค้า HQ</title>
<style>
body{margin:0;font-family:system-ui,sans-serif;background:#F6F2EB}
header{background:#8B632F;color:#FFFFFF;padding:14px}
.panel{background:#FFFFFF;border:1px solid #dbe3ef;border-radius:12px;padding:12px;margin-bottom:12px}
button{border:0;border-radius:10px;padding:10px 14px;background:#8B632F;color:#FFFFFF;font-weight:600;cursor:pointer}
.tabs button.on{background:#8B632F;color:#FFFFFF}
</style>
</head><body>
<header><h1>จัดเก็บสินค้า HQ</h1><p style="opacity:.9">ผู้ใช้: __USER__ · รอพิมพ์ / รอเก็บ / เก็บบางส่วน / เสร็จแล้ว</p></header>
<main style="padding:12px;max-width:720px;margin:auto">
<div id="bar" class="panel">กำลังโหลด...</div>
<div id="list"></div>
<div id="detail" style="display:none"></div>
</main>
<script>
async function api(path, opts){const r=await fetch('/hq-putaway/api'+path,{credentials:'same-origin',...opts});const j=await r.json();if(!r.ok)throw new Error(j.message||j.error||'error');return j;}
function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
const STAGE_TH={waiting_print:'รอพิมพ์',waiting_store:'รอเก็บ',partial:'เก็บบางส่วน',done:'เสร็จแล้ว'};
async function load(){
  const d=await api('/queue');const c=d.counts||{};
  document.getElementById('bar').innerHTML=`รอพิมพ์ ${c.waiting_print||0} · รอเก็บ ${c.waiting_store||0} · เก็บบางส่วน ${c.partial||0} · เสร็จ ${c.done||0}`;
  document.getElementById('list').innerHTML=(d.receipts||[]).map(r=>`<div class="rc" data-rid="${esc(r.receipt_id)}" style="border:1px solid #ddd;padding:8px 10px;margin:6px 0;border-radius:8px;background:#FFFFFF;cursor:pointer;line-height:1.35"><div style="display:flex;justify-content:space-between;align-items:baseline;gap:8px"><b style="font-size:15px;word-break:break-all">${esc(r.pimas_billno||r.short_id||String(r.receipt_id).slice(0,8))}</b><span style="font-size:12px;color:#6b5a3e;white-space:nowrap">${esc(r.vendor_acctno||r.vendor_name)}</span></div><div style="font-size:13px;color:#444">${esc(STAGE_TH[r.stage]||r.stage)} · เหลือเก็บ ${(r.storable_qty-r.stored_qty)} / ${r.storable_qty}</div></div>`).join('');
}
function showList(){
  document.getElementById('detail').style.display='none';
  document.getElementById('list').style.display='';
  load().catch(e=>{document.getElementById('bar').textContent=e.message||String(e);});
}
async function openReceipt(rid){
  const box=document.getElementById('detail');
  box.style.display='';document.getElementById('list').style.display='none';
  box.innerHTML='<div class="panel">กำลังโหลด...</div>';
  try{
    const d=await api('/receipts/'+encodeURIComponent(rid));
    const rc=d.receipt||{};
    const rows=(d.lines||[]).filter(l=>String(l.status||'ok').toLowerCase()!=='hold'&&(l.storable_qty||0)>0).map(l=>`<div class="panel ln" data-line="${esc(l.line_no)}"><b>${esc(l.bcode)}</b> ${esc(l.descr)}<br/>เก็บแล้ว ${l.stored_qty} / ${l.storable_qty} · เหลือ ${l.remaining_qty}`+(l.remaining_qty>0?`<div style="margin-top:8px"><input class="q" type="number" min="0" step="any" value="${l.remaining_qty}" style="width:80px;padding:8px"/> <input class="loc" maxlength="10" placeholder="ตำแหน่ง (กรอกถ้ายังไม่มี)" value="${esc(l.location1)}" style="width:140px;padding:8px"/> <button class="st">จัดเก็บ</button></div>`:' · ✓')+`</div>`).join('');
    box.innerHTML=`<div class="panel"><button id="back">← กลับ</button> <b>${esc(rc.short_id||rid)}</b> ${esc(rc.vendor_name)} · ${esc(rc.pimas_billno)}</div>`+(rows||'<div class="panel">ไม่มีรายการให้จัดเก็บ</div>');
    document.getElementById('back').onclick=showList;
    box.dataset.rid=rid;
  }catch(e){
    box.innerHTML='<div class="panel"><button id="back">← กลับ</button> '+esc(e.message||e)+'</div>';
    document.getElementById('back').onclick=showList;
  }
}
document.addEventListener('click',async ev=>{
  const t=ev.target;
  const st=t.closest&&t.closest('button.st');
  if(st){
    const ln=st.closest('.ln'),box=document.getElementById('detail'),rid=box.dataset.rid;
    st.disabled=true;
    try{
      await api('/receipts/'+encodeURIComponent(rid)+'/store',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({line_no:parseInt(ln.dataset.line,10),qty_stored:parseFloat(ln.querySelector('.q').value)||0,location1:ln.querySelector('.loc').value||null})});
      await openReceipt(rid);
    }catch(e){alert(e.message||e);st.disabled=false;}
    return;
  }
  const rc=t.closest&&t.closest('.rc');
  if(rc)openReceipt(rc.dataset.rid);
});
showList();
</script>
</body></html>"""


@router.get("/")
def ui_home(request: Request):
    ident, err = _hr._require(request)
    if err is not None:
        return err
    has_t = bool((request.query_params.get("t") or "").strip())
    actor = _hr._actor(ident)
    resp = HTMLResponse(
        shell_page(
            _PAGE_HTML.replace("__USER__", html_lib.escape(actor)),
            service_id="hq-putaway",
            api_base="/hq-putaway/_shell",
            user_name=actor,
            branch="HQ",
        )
    )
    _hr._set_session(
        resp,
        ident,
        request=request,
        has_entry_token=has_t,
        cookie_path="/hq-putaway",
        service_id="hq-putaway",
        shell_path="/hq-putaway/",
    )
    return resp


@router.get("/api/queue")
def api_queue(request: Request):
    ident, err = _hr._require_api(request)
    if err is not None:
        return err
    try:
        return putaway.queue_payload()
    except Exception as exc:
        return _err(exc)


@router.get("/api/receipts/{receipt_id}")
def api_detail(request: Request, receipt_id: str):
    ident, err = _hr._require_api(request)
    if err is not None:
        return err
    try:
        return putaway.detail_payload(receipt_id)
    except Exception as exc:
        return _err(exc)


@router.post("/api/receipts/{receipt_id}/store")
def api_store(request: Request, receipt_id: str, body: StoreBody):
    ident, err = _hr._require_api(request)
    if err is not None:
        return err
    try:
        return putaway.confirm_store(receipt_id=receipt_id, line_no=body.line_no,
                                     qty_stored=body.qty_stored, location1=body.location1,
                                     stored_by=_hr._actor(ident))
    except Exception as exc:
        return _err(exc)


@router.post("/api/receipts/{receipt_id}/store-batch")
def api_store_batch(request: Request, receipt_id: str, body: StoreBatchBody):
    ident, err = _hr._require_api(request)
    if err is not None:
        return err
    try:
        return {"stored": putaway.confirm_store_batch(receipt_id=receipt_id, items=body.items, stored_by=_hr._actor(ident))}
    except Exception as exc:
        return _err(exc)


@router.post("/api/products/{bcode}/photo")
async def api_product_photo(request: Request, bcode: str, file: UploadFile = File(...)):
    ident, err = _hr._require_api(request)
    if err is not None:
        return err
    try:
        raw = await file.read()
        return putaway.upload_missing_product_photo(bcode=bcode, image_bytes=raw, content_type=file.content_type or "image/jpeg")
    except Exception as exc:
        return _err(exc)


wire_shell(
    router,
    current_service_id="hq-putaway",
    session_cookie=_hr.SESSION_COOKIE,
    session_cookie_path="/hq-putaway",
    get_secret=lambda: _hr._settings().token_secret,
    get_ttl=lambda: max(_hr._settings().stock_check_token_ttl_seconds, 86400),
    get_site=lambda: "HQ",
    get_app_identity=_hr._shell_identity,
)


@router.get("", include_in_schema=False)
def ui_redirect():
    return RedirectResponse(url="/hq-putaway/", status_code=307)
