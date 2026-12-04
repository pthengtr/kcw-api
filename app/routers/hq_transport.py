"""Service 1 router — transport inbound rounds (standalone)."""
from __future__ import annotations

import html as html_lib
import json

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
select,input{border:1px solid #d0d5dd;border-radius:10px;padding:10px;box-sizing:border-box;width:100%}
label{display:block;font-size:13px;color:#475467;margin:8px 0 4px}
.qrow{display:flex;gap:8px;align-items:center;margin:6px 0}.qrow input{flex:1;min-width:0}.qrow select{width:96px;padding:10px 6px;background:#fff}.qrow button{padding:10px 12px}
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
<label>1. จำนวนที่รับ (เลือกหน่วย เพิ่มได้หลายหน่วย)</label>
<div id="qtys"></div>
<button id="addQty" class="sec" type="button" style="margin-top:4px">+ เพิ่มหน่วย</button>
<label>ผู้ส่งสินค้า</label>
<input id="note" list="senders" autocomplete="off" placeholder="ชื่อขนส่ง หรือบริษัทที่มาส่งเอง"/>
<datalist id="senders"></datalist>
<label>2. ถ่ายรูป / เลือกรูป (อย่างน้อย 1 รูป · สูงสุด __MAX__ รูปต่อรอบ)</label>
<div class="row">
<button id="btnCam" class="sec" type="button">📷 ถ่ายรูป</button>
<button id="btnPick" class="sec" type="button">🖼️ เลือกรูป</button>
</div>
<input id="cam" type="file" accept="image/*" capture="environment" style="display:none"/>
<input id="pick" type="file" accept="image/*" multiple style="display:none"/>
<div id="previews" class="grid"></div>
<div id="count" class="muted" style="margin-top:6px"></div>
<div id="prog" style="display:none;margin-top:6px"><div style="background:#e5e7eb;border-radius:6px;height:10px;overflow:hidden"><div id="progBar" style="background:#8B632F;height:10px;width:0"></div></div><div id="progTxt" class="muted"></div></div>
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

/* ---------- quantities (qty + unit rows) ---------- */
const UNITS=__UNITS__;
function qRow(u,q){return `<div class="qrow"><input class="qq" type="number" inputmode="numeric" min="1" placeholder="จำนวน" value="${esc(q)}"/><select class="qu">${UNITS.map(x=>`<option${x===u?' selected':''}>${x}</option>`).join('')}</select><button class="sec qx" type="button">×</button></div>`;}
function setQty(box,list){box.innerHTML=(list&&list.length?list:[{unit:UNITS[0],qty:''}]).map(i=>qRow(i.unit,i.qty)).join('');}
function addQtyRow(box){box.insertAdjacentHTML('beforeend',qRow(UNITS[0],''));}
function readQty(box){return [...box.querySelectorAll('.qrow')].map(r=>({unit:r.querySelector('.qu').value,qty:r.querySelector('.qq').value.trim()})).filter(x=>x.qty!=='');}
function qtyBad(list){return !list.length||list.some(x=>!(Number(x.qty)>=1));}
function fmtQty(list){return (list||[]).map(i=>esc(i.qty)+' '+esc(i.unit)).join(' · ')||'?';}
function qtyClick(box){box.onclick=e=>{if(!e.target.classList.contains('qx'))return;const rs=box.querySelectorAll('.qrow');
  if(rs.length>1)e.target.closest('.qrow').remove();else setQty(box,[]);};}
setQty($('qtys'),[]);qtyClick($('qtys'));$('addQty').onclick=()=>addQtyRow($('qtys'));

/* ---------- new receive draft (kept in memory until saved) ---------- */
const MAX_PHOTOS=__MAX__,BATCH=8;
let draft={token:newToken(),items:[],roundId:null},saving=false,seq=0,busy=false;
function progress(done,total,label){const p=$('prog');if(total<=0){p.style.display='none';return;}
  p.style.display='block';$('progBar').style.width=Math.round(done*100/total)+'%';$('progTxt').textContent=label+' '+done+'/'+total+' รูป';}
async function shrink(file){
  try{
    if(!/^image\/(jpeg|png|webp)$/.test(file.type))return file;
    const bmp=await createImageBitmap(file);
    const s=Math.min(1,1920/Math.max(bmp.width,bmp.height));
    if(s===1&&file.size<1500000){if(bmp.close)bmp.close();return file;}
    const c=document.createElement('canvas');c.width=Math.round(bmp.width*s);c.height=Math.round(bmp.height*s);
    c.getContext('2d').drawImage(bmp,0,0,c.width,c.height);
    if(bmp.close)bmp.close();
    const b=await new Promise(r=>c.toBlob(r,'image/jpeg',0.85));
    c.width=c.height=0;
    return(b&&b.size<file.size)?b:file;
  }catch(e){return file;}
}
function renderDraft(){
  $('previews').innerHTML=draft.items.map(it=>`<div class="th"><img src="${it.url}" alt="" ${it.sent?'style="opacity:.55"':''}/>${it.sent?'<b style="background:#166534;cursor:default">✓</b>':`<b data-id="${it.id}">×</b>`}</div>`).join('');
  const sent=draft.items.filter(x=>x.sent).length;
  $('count').textContent=draft.items.length?('รูปที่เลือก '+draft.items.length+'/'+MAX_PHOTOS+' รูป'+(sent?(' · อัปโหลดแล้ว '+sent):'')):'ยังไม่มีรูป (สูงสุด '+MAX_PHOTOS+' รูป)';
}
async function addFiles(files){
  if(busy||saving)return;
  const room=MAX_PHOTOS-draft.items.length;
  if(files.length>room){msg('แนบรูปได้ไม่เกิน '+MAX_PHOTOS+' รูปต่อรอบ — เพิ่มได้อีก '+Math.max(room,0)+' รูป',false);files=files.slice(0,Math.max(room,0));}
  if(!files.length)return;
  busy=true;$('save').disabled=true;
  try{let n=0;
    for(const f of files){progress(n,files.length,'กำลังบีบอัดรูป');const b=await shrink(f);
      draft.items.push({id:++seq,blob:b,name:(f.name||'photo.jpg'),url:URL.createObjectURL(b),sent:false});n++;}
  }finally{busy=false;$('save').disabled=false;progress(0,0);renderDraft();}
}
$('btnCam').onclick=()=>$('cam').click();$('btnPick').onclick=()=>$('pick').click();
for(const id of ['cam','pick'])$(id).onchange=async e=>{const fs=[...e.target.files];e.target.value='';await addFiles(fs);};
$('previews').onclick=e=>{const id=e.target.dataset&&e.target.dataset.id;if(!id)return;
  const i=draft.items.findIndex(x=>String(x.id)===id);if(i>=0&&!draft.items[i].sent&&!saving){URL.revokeObjectURL(draft.items[i].url);draft.items.splice(i,1);renderDraft();}};
function lockInputs(on){$('qtys').querySelectorAll('input,select,button').forEach(x=>{x.disabled=on;});$('addQty').disabled=on;$('note').disabled=on;}
function resetDraft(){draft.items.forEach(x=>URL.revokeObjectURL(x.url));draft={token:newToken(),items:[],roundId:null};
  setQty($('qtys'),[]);$('note').value='';lockInputs(false);renderDraft();}
async function sendBatch(path,batch,extra){
  for(let attempt=0;;attempt++){
    try{const fd=new FormData();for(const k in extra)fd.append(k,extra[k]);
      batch.forEach((it,i)=>fd.append('files',it.blob,it.name||('photo'+i+'.jpg')));
      return await api(path,{method:'POST',body:fd});
    }catch(e){if(attempt>=1)throw e;await new Promise(r=>setTimeout(r,1500));}
  }
}
$('save').onclick=async()=>{
  if(saving)return;
  const qty=readQty($('qtys'));
  if(qtyBad(qty)){msg('กรุณากรอกจำนวนที่รับ (ตั้งแต่ 1 ขึ้นไป)',false);return;}
  if(!draft.items.length){msg('ต้องมีรูปอย่างน้อย 1 รูป',false);return;}
  if(busy)return;
  saving=true;$('save').disabled=true;
  const total=draft.items.length;let last=null;
  try{
    /* Photos go up in small batches: the first batch creates the round (idempotent per token),
       the rest are appended to it. A failed batch can be retried without re-sending finished ones. */
    while(true){
      const pending=draft.items.filter(x=>!x.sent);
      if(!pending.length){if(!last)last=await api('/rounds/'+draft.roundId);break;}
      const batch=pending.slice(0,BATCH);
      progress(total-pending.length,total,'กำลังอัปโหลด');msg('กำลังอัปโหลด '+(total-pending.length)+'/'+total+' รูป... อย่าปิดหน้านี้');
      if(!draft.roundId){
        last=await sendBatch('/rounds',batch,{client_token:draft.token,quantities:JSON.stringify(qty),note:$('note').value});
        draft.roundId=last.round_id;lockInputs(true);
      }else{last=await sendBatch('/rounds/'+draft.roundId+'/photos',batch,{});}
      batch.forEach(x=>{x.sent=true;});renderDraft();
    }
    progress(total,total,'อัปโหลดแล้ว');
    resetDraft();msg('บันทึกรับของเรียบร้อย (รอบ '+last.round_id.slice(0,8)+' · '+last.photo_count+' รูป) พร้อมรับของรอบถัดไป');
    setTimeout(()=>progress(0,0),1500);
    await list();loadSenders();
  }catch(e){const sent=draft.items.filter(x=>x.sent).length;
    msg('อัปโหลดไม่สำเร็จ ('+sent+'/'+total+' รูปส่งแล้ว): '+(e.message||e)+' — กดบันทึกอีกครั้งเพื่อส่งรูปที่เหลือต่อ',false);}
  finally{saving=false;$('save').disabled=false;}
};

/* ---------- history ---------- */
let rows=[];
async function list(){
  const q=$('q').value;
  const d=await api('/rounds?limit=50'+(q?('&search='+encodeURIComponent(q)):''));
  rows=d.rounds||[];
  const tot=(d.totals||[]).length?`<div class="item" style="background:#F6F2EB"><b>สรุปยอดรับ</b> (จากรายการที่แสดง · ไม่รวมรอบที่ยกเลิก)<br/>${fmtQty(d.totals)}</div>`:'';
  $('hist').innerHTML=tot+(rows.length?rows.map(r=>`<div class="item"><b>${fmtDT(r.received_at)}</b> ${r.status==='cancelled'?'<span class="badge">ยกเลิก</span>':''}<br/>
    ${fmtQty(r.quantities)} · ผู้รับ ${esc(r.received_by||'-')} · ${esc(r.photo_count||0)} รูป<br/>
    ${r.note?`ผู้ส่งสินค้า ${esc(r.note)}<br/>`:''}<div class="muted">รอบ ${esc(String(r.round_id).slice(0,8))}</div>
    <button class="sec" type="button" style="margin-top:6px" onclick="openRound('${esc(r.round_id)}')">ดูรูป / แก้ไข</button></div>`).join(''):'<div class="muted">ไม่พบรายการ</div>');
}
const ACT={create:'บันทึกรับของ',edit:'แก้ไขข้อมูล',add_photos:'เพิ่มรูป',cancel:'ยกเลิกรอบ'};
const FLD={quantities:'จำนวนที่รับ',box_count:'จำนวนกล่อง',note:'ผู้ส่งสินค้า'};
function evVal(k,v){return v==null?'-':(k==='quantities'?fmtQty(v):esc(v));}
async function loadSenders(){try{const d=await api('/senders');
  $('senders').innerHTML=(d.senders||[]).map(s=>`<option value="${esc(s)}"></option>`).join('');}catch(e){}}
function evText(e){const c=e.changes||{};
  if(e.action==='edit')return Object.keys(c).map(k=>(FLD[k]||k)+': '+evVal(k,c[k].from)+' → '+evVal(k,c[k].to)).join(', ');
  if(e.action==='add_photos')return 'เพิ่ม '+esc(c.photos_added)+' รูป';
  if(e.action==='cancel')return c.reason?('เหตุผล: '+esc(c.reason)):'';
  if(e.action==='create')return (c.quantities?fmtQty(c.quantities):esc(c.box_count)+' กล่อง')+' · '+esc(c.photos)+' รูป';return '';}
let cur=null;
function renderDetail(){
  const r=cur;if(!r){$('detail').innerHTML='';return;}
  const dead=r.status==='cancelled';
  $('detail').innerHTML=`<div class="panel"><h3>รอบ ${esc(r.round_id.slice(0,8))} ${dead?'<span class="badge">ยกเลิกแล้ว</span>':''}</h3>
  <div class="muted">${fmtDT(r.received_at)} · ผู้รับ ${esc(r.received_by||'-')}</div>
  <div class="grid">${(r.photos||[]).map(p=>p.url?`<a href="${esc(p.url)}" target="_blank" rel="noopener"><div class="th"><img src="${esc(p.url)}" alt=""/></div></a>`:'<div class="muted">โหลดรูปไม่ได้</div>').join('')}</div>
  ${dead?`<p>จำนวนที่รับ ${fmtQty(r.quantities)} · ผู้ส่งสินค้า ${esc(r.note||'-')}<br/><span class="muted">เหตุผลยกเลิก: ${esc(r.cancel_reason||'-')}</span></p>`:`
  <label>จำนวนที่รับ</label><div id="eQtys"></div>
  <button id="eAddQty" class="sec" type="button" style="margin-top:4px" onclick="addQtyRow($('eQtys'))">+ เพิ่มหน่วย</button>
  <label>ผู้ส่งสินค้า</label><input id="eNote" list="senders" autocomplete="off" placeholder="ชื่อขนส่ง หรือบริษัทที่มาส่งเอง" value="${esc(r.note||'')}"/>
  <div class="row"><button type="button" onclick="saveEdit()">บันทึกการแก้ไข</button></div>
  <label>เพิ่มรูป</label><input id="eFiles" type="file" accept="image/*" multiple/>
  <div class="row"><button class="sec" type="button" onclick="addMore()">อัปโหลดรูปเพิ่ม</button>
  <button class="danger" type="button" onclick="cancelRound()">ยกเลิกรอบนี้</button></div>`}
  <div id="dmsg" style="margin-top:8px"></div>
  <h4>ประวัติการแก้ไข</h4>${(r.events||[]).map(e=>`<div class="muted">${fmtDT(e.created_at)} · ${esc(e.actor||'-')} · ${esc(ACT[e.action]||e.action)} ${evText(e)}</div>`).join('')||'<div class="muted">-</div>'}
  <div class="row"><button class="sec" type="button" onclick="cur=null;renderDetail()">ปิด</button></div></div>`;
  if($('eQtys')){setQty($('eQtys'),r.quantities);qtyClick($('eQtys'));}
  $('detail').scrollIntoView({behavior:'smooth'});
}
function dmsg(t,ok){const m=$('dmsg');if(m){m.textContent=t;m.style.color=ok===false?'#b91c1c':'#166534';}}
async function openRound(id){try{cur=await api('/rounds/'+id);renderDetail();}catch(e){msg(e.message||String(e),false);}}
async function saveEdit(){try{
  const qty=readQty($('eQtys'));if(qtyBad(qty)){dmsg('กรุณากรอกจำนวนที่รับ (ตั้งแต่ 1 ขึ้นไป)',false);return;}
  cur=await api('/rounds/'+cur.round_id,{method:'PATCH',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({quantities:qty,note:$('eNote').value})});
  renderDetail();dmsg('บันทึกการแก้ไขแล้ว');await list();}catch(e){dmsg(e.message||String(e),false);}}
async function addMore(){try{
  const fs=[...$('eFiles').files];if(!fs.length){dmsg('เลือกรูปก่อน',false);return;}
  const room=MAX_PHOTOS-(cur.photos||[]).length;
  if(fs.length>room){dmsg('รอบนี้แนบรูปได้ไม่เกิน '+MAX_PHOTOS+' รูป — เพิ่มได้อีก '+Math.max(room,0)+' รูป',false);return;}
  const id=cur.round_id;let n=0;
  for(let i=0;i<fs.length;i+=BATCH){
    dmsg('กำลังอัปโหลด '+n+'/'+fs.length+' รูป... อย่าปิดหน้านี้');
    const items=[];for(const f of fs.slice(i,i+BATCH))items.push({blob:await shrink(f),name:f.name||'photo.jpg'});
    cur=await sendBatch('/rounds/'+id+'/photos',items,{});n+=items.length;}
  renderDetail();dmsg('เพิ่มรูปแล้ว '+n+' รูป');await list();}catch(e){dmsg(e.message||String(e),false);}}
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
            _PAGE_HTML.replace("__USER__", html_lib.escape(actor)).replace("__MAX__", str(transport.MAX_PHOTOS)).replace("__UNITS__", json.dumps(list(transport.UNITS), ensure_ascii=False)),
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
    quantities: str = Form(""),
    note: str = Form(""),
    files: list[UploadFile] = File(default=[]),
):
    """Save a receive: quantities (``[{unit, qty}]`` JSON; legacy ``box_count`` = boxes) + >=1 photo → creates the round (idempotent per client_token)."""
    ident, err = _hr._require_api(request)
    if err is not None:
        return err
    try:
        return transport.receive_round(
            actor=_hr._actor(ident), actor_id=ident.line_user_id,
            client_token=client_token, box_count=box_count, quantities=quantities, note=note,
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
        changes = {k: body[k] for k in ("quantities", "box_count", "note") if k in body}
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
