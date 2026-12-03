"""Service 1 router — transport inbound rounds (standalone)."""
from __future__ import annotations

import html as html_lib

from fastapi import APIRouter, File, Form, Request, UploadFile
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


_PAGE_HTML = r"""<!doctype html>
<html lang="th"><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>รับของจากขนส่ง HQ</title>
<style>
body{margin:0;font-family:system-ui,sans-serif;background:#F6F2EB}header{background:#8B632F;color:#FFFFFF;padding:14px}
.panel{background:#FFFFFF;border:1px solid #dbe3ef;border-radius:12px;padding:12px;margin-bottom:12px}
button{border:0;border-radius:10px;padding:10px 14px;background:#8B632F;color:#FFFFFF;font-weight:600;cursor:pointer}
button.sec{background:#e5e7eb;color:#111}button.danger{background:#b91c1c}button:disabled{opacity:.5;cursor:default}
input{border:1px solid #d0d5dd;border-radius:10px;padding:10px;box-sizing:border-box;width:100%}
label{display:block;font-size:13px;color:#475467;margin:8px 0 4px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(96px,1fr));gap:8px;margin-top:8px}
.th{position:relative}.th img{width:100%;aspect-ratio:1;object-fit:cover;border-radius:8px;border:1px solid #d0d5dd;display:block}
.th b{position:absolute;top:2px;right:2px;background:#b91c1c;color:#fff;border-radius:50%;width:24px;height:24px;line-height:24px;text-align:center;cursor:pointer}
.row{display:flex;gap:8px;flex-wrap:wrap;margin-top:8px}.item{border:1px solid #ddd;padding:10px;margin:8px 0;border-radius:8px}
.badge{background:#fee2e2;color:#b91c1c;border-radius:6px;padding:1px 6px;font-size:12px}.muted{color:#667085;font-size:13px}
</style>
</head><body>
<header><h1>รับของจากขนส่ง HQ</h1><p id="who" style="opacity:.9">ผู้ใช้: __USER__</p></header>
<main style="padding:12px;max-width:720px;margin:auto">
<div class="panel"><h3>รับของใหม่</h3>
<label>1. จำนวนกล่อง</label>
<input id="boxes" type="number" inputmode="numeric" min="1" placeholder="จำนวนกล่อง"/>
<label>ผู้ส่งสินค้า</label>
<input id="note" list="senders" autocomplete="off" placeholder="ชื่อขนส่ง หรือบริษัทที่มาส่งเอง"/>
<datalist id="senders"></datalist>
<label>2. ถ่ายรูป / เลือกรูป (อย่างน้อย 1 รูป)</label>
<div class="row">
<button id="btnCam" class="sec" type="button">📷 ถ่ายรูป</button>
<button id="btnPick" class="sec" type="button">🖼️ เลือกรูป</button>
</div>
<input id="cam" type="file" accept="image/*" capture="environment" style="display:none"/>
<input id="pick" type="file" accept="image/*" multiple style="display:none"/>
<div id="previews" class="grid"></div>
<div id="count" class="muted" style="margin-top:6px"></div>
<button id="save" type="button" style="margin-top:10px;width:100%">3. บันทึกรับของ</button>
<div id="msg" style="margin-top:8px"></div>
</div>
<div id="detail"></div>
<div class="panel"><h3>ประวัติรอบรับของ</h3><input id="q" placeholder="ค้นหาคนรับ / ผู้ส่งสินค้า / round id"/>
<button id="search" type="button" style="margin-top:8px">ค้นหา</button>
<div id="hist"></div></div>
</main>
<script>
const $=id=>document.getElementById(id);
const esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function api(path,opts){const r=await fetch('/hq-transport/api'+path,{credentials:'same-origin',...opts});let j={};try{j=await r.json();}catch(e){}
  if(!r.ok)throw new Error(j.message||j.error||('error '+r.status));return j;}
function fmtDT(v){if(!v)return '-';const d=new Date(v);if(isNaN(d))return v;
  return d.toLocaleString('th-TH',{timeZone:'Asia/Bangkok',day:'numeric',month:'short',year:'numeric',hour:'2-digit',minute:'2-digit'})+' น.';}
function msg(t,ok){const m=$('msg');m.textContent=t||'';m.style.color=ok===false?'#b91c1c':'#166534';}
function newToken(){return (window.crypto&&crypto.randomUUID)?crypto.randomUUID():('t'+Date.now()+Math.random().toString(16).slice(2));}

/* ---------- new receive draft (kept in memory until saved) ---------- */
let draft={token:newToken(),items:[]},saving=false,seq=0;
async function shrink(file){
  try{
    if(!/^image\/(jpeg|png|webp)$/.test(file.type))return file;
    const bmp=await createImageBitmap(file);
    const s=Math.min(1,1920/Math.max(bmp.width,bmp.height));
    if(s===1&&file.size<1500000)return file;
    const c=document.createElement('canvas');c.width=Math.round(bmp.width*s);c.height=Math.round(bmp.height*s);
    c.getContext('2d').drawImage(bmp,0,0,c.width,c.height);
    const b=await new Promise(r=>c.toBlob(r,'image/jpeg',0.85));
    return(b&&b.size<file.size)?b:file;
  }catch(e){return file;}
}
function renderDraft(){
  $('previews').innerHTML=draft.items.map(it=>`<div class="th"><img src="${it.url}" alt=""/><b data-id="${it.id}">×</b></div>`).join('');
  $('count').textContent=draft.items.length?('รูปที่เลือก '+draft.items.length+' รูป'):'ยังไม่มีรูป';
}
async function addFiles(files){
  for(const f of files){const b=await shrink(f);
    draft.items.push({id:++seq,blob:b,name:(f.name||'photo.jpg'),url:URL.createObjectURL(b)});}
  renderDraft();
}
$('btnCam').onclick=()=>$('cam').click();$('btnPick').onclick=()=>$('pick').click();
for(const id of ['cam','pick'])$(id).onchange=async e=>{const fs=[...e.target.files];e.target.value='';await addFiles(fs);};
$('previews').onclick=e=>{const id=e.target.dataset&&e.target.dataset.id;if(!id)return;
  const i=draft.items.findIndex(x=>String(x.id)===id);if(i>=0){URL.revokeObjectURL(draft.items[i].url);draft.items.splice(i,1);renderDraft();}};
function resetDraft(){draft.items.forEach(x=>URL.revokeObjectURL(x.url));draft={token:newToken(),items:[]};
  $('boxes').value='';$('note').value='';renderDraft();}
$('save').onclick=async()=>{
  if(saving)return;
  const boxes=$('boxes').value.trim();
  if(boxes===''||Number(boxes)<1){msg('กรุณากรอกจำนวนกล่อง',false);return;}
  if(!draft.items.length){msg('ต้องมีรูปอย่างน้อย 1 รูป',false);return;}
  saving=true;$('save').disabled=true;msg('กำลังบันทึก... อย่าปิดหน้านี้');
  try{
    const fd=new FormData();fd.append('client_token',draft.token);fd.append('box_count',boxes);fd.append('note',$('note').value);
    draft.items.forEach((it,i)=>fd.append('files',it.blob,it.name||('photo'+i+'.jpg')));
    const d=await api('/rounds',{method:'POST',body:fd});
    resetDraft();msg('บันทึกรับของเรียบร้อย (รอบ '+d.round_id.slice(0,8)+' · '+d.photo_count+' รูป) พร้อมรับของรอบถัดไป');
    await list();loadSenders();
  }catch(e){msg('บันทึกไม่สำเร็จ: '+(e.message||e)+' — ข้อมูลและรูปยังอยู่ กดบันทึกใหม่ได้เลย',false);}
  finally{saving=false;$('save').disabled=false;}
};

/* ---------- history ---------- */
let rows=[];
async function list(){
  const q=$('q').value;
  const d=await api('/rounds?limit=50'+(q?('&search='+encodeURIComponent(q)):''));
  rows=d.rounds||[];
  $('hist').innerHTML=rows.length?rows.map(r=>`<div class="item"><b>${fmtDT(r.received_at)}</b> ${r.status==='cancelled'?'<span class="badge">ยกเลิก</span>':''}<br/>
    ${r.box_count==null?'?':esc(r.box_count)} กล่อง · ผู้รับ ${esc(r.received_by||'-')} · ${esc(r.photo_count||0)} รูป<br/>
    ${r.note?`ผู้ส่งสินค้า ${esc(r.note)}<br/>`:''}<div class="muted">รอบ ${esc(String(r.round_id).slice(0,8))}</div>
    <button class="sec" type="button" style="margin-top:6px" onclick="openRound('${esc(r.round_id)}')">ดูรูป / แก้ไข</button></div>`).join(''):'<div class="muted">ไม่พบรายการ</div>';
}
const ACT={create:'บันทึกรับของ',edit:'แก้ไขข้อมูล',add_photos:'เพิ่มรูป',cancel:'ยกเลิกรอบ'};
const FLD={box_count:'จำนวนกล่อง',note:'ผู้ส่งสินค้า'};
async function loadSenders(){try{const d=await api('/senders');
  $('senders').innerHTML=(d.senders||[]).map(s=>`<option value="${esc(s)}"></option>`).join('');}catch(e){}}
function evText(e){const c=e.changes||{};
  if(e.action==='edit')return Object.keys(c).map(k=>(FLD[k]||k)+': '+esc(c[k].from==null?'-':c[k].from)+' → '+esc(c[k].to==null?'-':c[k].to)).join(', ');
  if(e.action==='add_photos')return 'เพิ่ม '+esc(c.photos_added)+' รูป';
  if(e.action==='cancel')return c.reason?('เหตุผล: '+esc(c.reason)):'';
  if(e.action==='create')return esc(c.box_count)+' กล่อง · '+esc(c.photos)+' รูป';return '';}
let cur=null;
function renderDetail(){
  const r=cur;if(!r){$('detail').innerHTML='';return;}
  const dead=r.status==='cancelled';
  $('detail').innerHTML=`<div class="panel"><h3>รอบ ${esc(r.round_id.slice(0,8))} ${dead?'<span class="badge">ยกเลิกแล้ว</span>':''}</h3>
  <div class="muted">${fmtDT(r.received_at)} · ผู้รับ ${esc(r.received_by||'-')}</div>
  <div class="grid">${(r.photos||[]).map(p=>p.url?`<a href="${esc(p.url)}" target="_blank" rel="noopener"><div class="th"><img src="${esc(p.url)}" alt=""/></div></a>`:'<div class="muted">โหลดรูปไม่ได้</div>').join('')}</div>
  ${dead?`<p>จำนวนกล่อง ${esc(r.box_count)} · ผู้ส่งสินค้า ${esc(r.note||'-')}<br/><span class="muted">เหตุผลยกเลิก: ${esc(r.cancel_reason||'-')}</span></p>`:`
  <label>จำนวนกล่อง</label><input id="eBoxes" type="number" min="1" value="${esc(r.box_count==null?'':r.box_count)}"/>
  <label>ผู้ส่งสินค้า</label><input id="eNote" list="senders" autocomplete="off" placeholder="ชื่อขนส่ง หรือบริษัทที่มาส่งเอง" value="${esc(r.note||'')}"/>
  <div class="row"><button type="button" onclick="saveEdit()">บันทึกการแก้ไข</button></div>
  <label>เพิ่มรูป</label><input id="eFiles" type="file" accept="image/*" multiple/>
  <div class="row"><button class="sec" type="button" onclick="addMore()">อัปโหลดรูปเพิ่ม</button>
  <button class="danger" type="button" onclick="cancelRound()">ยกเลิกรอบนี้</button></div>`}
  <div id="dmsg" style="margin-top:8px"></div>
  <h4>ประวัติการแก้ไข</h4>${(r.events||[]).map(e=>`<div class="muted">${fmtDT(e.created_at)} · ${esc(e.actor||'-')} · ${esc(ACT[e.action]||e.action)} ${evText(e)}</div>`).join('')||'<div class="muted">-</div>'}
  <div class="row"><button class="sec" type="button" onclick="cur=null;renderDetail()">ปิด</button></div></div>`;
  $('detail').scrollIntoView({behavior:'smooth'});
}
function dmsg(t,ok){const m=$('dmsg');if(m){m.textContent=t;m.style.color=ok===false?'#b91c1c':'#166534';}}
async function openRound(id){try{cur=await api('/rounds/'+id);renderDetail();}catch(e){msg(e.message||String(e),false);}}
async function saveEdit(){try{
  cur=await api('/rounds/'+cur.round_id,{method:'PATCH',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({box_count:$('eBoxes').value,note:$('eNote').value})});
  renderDetail();dmsg('บันทึกการแก้ไขแล้ว');await list();}catch(e){dmsg(e.message||String(e),false);}}
async function addMore(){try{
  const fs=[...$('eFiles').files];if(!fs.length){dmsg('เลือกรูปก่อน',false);return;}
  const fd=new FormData();for(const f of fs)fd.append('files',await shrink(f),f.name||'photo.jpg');
  cur=await api('/rounds/'+cur.round_id+'/photos',{method:'POST',body:fd});
  renderDetail();dmsg('เพิ่มรูปแล้ว');await list();}catch(e){dmsg(e.message||String(e),false);}}
async function cancelRound(){
  const reason=prompt('เหตุผลที่ยกเลิกรอบนี้ (ไม่บังคับ)');if(reason===null)return;
  try{cur=await api('/rounds/'+cur.round_id+'/cancel',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({reason})});
    renderDetail();await list();}catch(e){dmsg(e.message||String(e),false);}}
$('search').onclick=list;
renderDraft();list();loadSenders();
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


async def _read_files(files: list[UploadFile] | None) -> list[tuple[bytes, str, str]]:
    out: list[tuple[bytes, str, str]] = []
    for f in files or []:
        raw = await f.read()
        if raw:
            out.append((raw, f.content_type or "image/jpeg", f.filename or "photo.jpg"))
    return out


@router.post("/api/rounds")
async def api_receive_round(
    request: Request,
    client_token: str = Form(""),
    box_count: str = Form(""),
    note: str = Form(""),
    files: list[UploadFile] = File(default=[]),
):
    """Save a receive: box count + >=1 photo → creates the round (idempotent per client_token)."""
    ident, err = _hr._require_api(request)
    if err is not None:
        return err
    try:
        return transport.receive_round(
            actor=_hr._actor(ident), actor_id=ident.line_user_id,
            client_token=client_token, box_count=box_count, note=note,
            photos=await _read_files(files),
        )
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


@router.get("/api/senders")
def api_senders(request: Request):
    ident, err = _hr._require_api(request)
    if err is not None:
        return err
    try:
        return transport.recent_senders()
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


@router.patch("/api/rounds/{round_id}")
def api_update_round(request: Request, round_id: str, body: dict):
    ident, err = _hr._require_api(request)
    if err is not None:
        return err
    try:
        changes = {k: body[k] for k in ("box_count", "note") if k in body}
        return transport.update_round(round_id, actor=_hr._actor(ident), actor_id=ident.line_user_id, changes=changes)
    except Exception as exc:
        return _err(exc)


@router.post("/api/rounds/{round_id}/cancel")
def api_cancel_round(request: Request, round_id: str, body: dict | None = None):
    ident, err = _hr._require_api(request)
    if err is not None:
        return err
    try:
        return transport.cancel_round(round_id, actor=_hr._actor(ident), actor_id=ident.line_user_id,
                                      reason=str((body or {}).get("reason") or ""))
    except Exception as exc:
        return _err(exc)


@router.post("/api/rounds/{round_id}/photos")
async def api_add_photos(request: Request, round_id: str, files: list[UploadFile] = File(default=[]),
                         file: UploadFile | None = File(default=None)):
    ident, err = _hr._require_api(request)
    if err is not None:
        return err
    try:
        photos = await _read_files(list(files or []) + ([file] if file is not None else []))
        return transport.add_photos(round_id, photos=photos, actor=_hr._actor(ident), actor_id=ident.line_user_id)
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
