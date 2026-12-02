"""Service 1 router — transport inbound rounds (standalone)."""
from __future__ import annotations

import html as html_lib

from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from src.hq_receive import transport
from src.hq_receive.guards import HqReceiveError
from src.staff_shell.wiring import shell_page, wire_shell

# Reuse hq_receive auth helpers to avoid duplicating LINE/LAN identity logic.
from app.routers import hq_receive as _hr

router = APIRouter(prefix="/hq-transport", tags=["kcw-hq-transport"])


def _err(exc: Exception) -> JSONResponse:
    if isinstance(exc, HqReceiveError):
        return JSONResponse({"error": exc.code, "message": exc.message, "detail": exc.message}, status_code=400)
    return JSONResponse({"error": "server_error", "message": str(exc), "detail": str(exc)}, status_code=500)


_PAGE_HTML = """<!doctype html>
<html lang="th"><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>รับของจากขนส่ง HQ</title>
<style>body{margin:0;font-family:system-ui,sans-serif;background:#f4f7fb}header{background:#166534;color:#fff;padding:14px}.panel{background:#fff;border:1px solid #dbe3ef;border-radius:12px;padding:12px;margin-bottom:12px}button{border:0;border-radius:10px;padding:10px 14px;background:#166534;color:#fff;font-weight:600;cursor:pointer}input{border:1px solid #d0d5dd;border-radius:10px;padding:10px;box-sizing:border-box}</style>
</head><body>
<header><h1>รับของจากขนส่ง HQ</h1><p id="who" style="opacity:.9">ผู้ใช้: __USER__</p></header>
<main style="padding:12px;max-width:720px;margin:auto">
<div class="panel"><h3>เปิดรอบรับของใหม่</h3>
<input id="boxes" type="number" min="0" placeholder="จำนวนกล่อง (เมื่อมี)" style="width:100%;padding:10px"/>
<input id="note" placeholder="หมายเหตุ" style="width:100%;padding:10px;margin-top:8px"/>
<button id="newRound" style="margin-top:10px">เปิดรอบ + ถ่ายรูป</button>
<input id="photo" type="file" accept="image/*" capture="environment" multiple style="margin-top:10px;width:100%"/>
<button id="upload" style="margin-top:8px">อัปโหลดรูปเข้ารอบปัจจุบัน</button>
<div id="msg" style="margin-top:8px;color:#166534"></div>
</div>
<div class="panel"><h3>ประวัติรอบรับของ</h3><input id="q" placeholder="ค้นหาคนรับ / round id" style="width:100%;padding:10px"/>
<button id="search" style="margin-top:8px">ค้นหา</button>
<div id="hist"></div></div>
</main>
<script>
async function api(path, opts){const r=await fetch('/hq-transport/api'+path,{credentials:'same-origin',...opts});const j=await r.json();if(!r.ok)throw new Error(j.message||j.error||'error');return j;}
let cur=null;
async function list(){
  const q=document.getElementById('q').value;
  const d=await api('/rounds?limit=50'+(q?('&search='+encodeURIComponent(q)):''));
  document.getElementById('hist').innerHTML=(d.rounds||[]).map(r=>`<div style="border:1px solid #ddd;padding:10px;margin:8px 0;border-radius:8px"><b>${r.round_id.slice(0,8)}</b> · ${r.received_by||'-'} · ${r.received_at} · ${(r.box_count==null?'?':r.box_count)+' กล่อง'}<br/>${r.note||''}</div>`).join('');
}
document.getElementById('newRound').onclick=async()=>{
  try{
    const boxes=document.getElementById('boxes').value;
    const note=document.getElementById('note').value;
    const d=await api('/rounds',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({box_count:boxes===''?null:Number(boxes),note})});
    cur=d.round_id;document.getElementById('msg').textContent='เปิดรอบ '+cur.slice(0,8)+' แล้ว ถ่ายรูปได้เลย';
    await list();
  }catch(e){document.getElementById('msg').textContent=e.message||String(e);}
};
document.getElementById('upload').onclick=async()=>{
  if(!cur){document.getElementById('msg').textContent='เปิดรอบก่อน';return;}
  try{
    const f=document.getElementById('photo');
    for(const file of f.files){const fd=new FormData();fd.append('file',file);await api('/rounds/'+cur+'/photos',{method:'POST',body:fd});}
    document.getElementById('msg').textContent='อัปโหลดแล้ว';await list();
  }catch(e){document.getElementById('msg').textContent=e.message||String(e);}
};
document.getElementById('search').onclick=list;
list();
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
            service_id="hq-transport",
            api_base="/hq-transport/_shell",
            user_name=actor,
            branch="HQ",
        )
    )
    _hr._set_session(
        resp,
        ident,
        request=request,
        has_entry_token=has_t,
        cookie_path="/hq-transport",
        service_id="hq-transport",
        shell_path="/hq-transport/",
    )
    return resp


@router.post("/api/rounds")
def api_create_round(request: Request, body: dict):
    ident, err = _hr._require_api(request)
    if err is not None:
        return err
    try:
        return transport.create_round(actor=_hr._actor(ident), actor_id=ident.line_user_id,
                                      box_count=body.get("box_count"), note=str(body.get("note") or ""))
    except Exception as exc:
        return _err(exc)


@router.get("/api/rounds")
def api_list_rounds(request: Request, search: str = "", limit: int = 50):
    ident, err = _hr._require_api(request)
    if err is not None:
        return err
    try:
        return transport.list_rounds(search=search, limit=max(1, min(int(limit or 50), 200)))
    except Exception as exc:
        return _err(exc)


@router.get("/api/rounds/{round_id}")
def api_get_round(request: Request, round_id: str):
    ident, err = _hr._require_api(request)
    if err is not None:
        return err
    try:
        return transport.get_round(round_id)
    except Exception as exc:
        return _err(exc)


@router.post("/api/rounds/{round_id}/photos")
async def api_add_photo(request: Request, round_id: str, file: UploadFile = File(...)):
    ident, err = _hr._require_api(request)
    if err is not None:
        return err
    try:
        raw = await file.read()
        return transport.add_photo(round_id, image_bytes=raw, content_type=file.content_type or "image/jpeg",
                                   filename=file.filename or "01.jpg", actor=_hr._actor(ident))
    except Exception as exc:
        return _err(exc)


wire_shell(
    router,
    current_service_id="hq-transport",
    session_cookie=_hr.SESSION_COOKIE,
    session_cookie_path="/hq-transport",
    get_secret=lambda: _hr._settings().token_secret,
    get_ttl=lambda: max(_hr._settings().stock_check_token_ttl_seconds, 86400),
    get_site=lambda: "HQ",
    get_app_identity=_hr._shell_identity,
)


@router.get("", include_in_schema=False)
def ui_redirect():
    return RedirectResponse(url="/hq-transport/", status_code=307)
