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
body{margin:0;font-family:Prompt,"Noto Sans Thai",system-ui,sans-serif;background:#F6F2EB}
header{background:#8B632F;color:#FFFFFF;padding:max(14px,env(safe-area-inset-top)) 14px 12px}
header h1{margin:0;font-size:18px;font-weight:650}
header p{margin:2px 0 0;font-size:13px;opacity:.92}
.cards{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-bottom:10px}
.card{border:1px solid #dbe3ef;background:#FFFFFF;color:#0f172a;border-radius:12px;padding:8px 6px;text-align:center;cursor:pointer;font-weight:500}
.card b{display:block;font-size:20px;line-height:1.2}
.card span{font-size:12px;color:#64748b}
.card.on{border-color:#8B632F;background:#8B632F;color:#FFFFFF}
.card.on span{color:#FFFFFF;opacity:.92}
#q{width:100%;box-sizing:border-box;border:1px solid #d0d5dd;border-radius:10px;padding:8px 11px;margin-bottom:10px;font:inherit;background:#fff}
.df{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:10px;font-size:13px;color:#475569}
.df select,.df input{border:1px solid #d0d5dd;border-radius:10px;padding:6px 9px;font:inherit;background:#fff}
.nw{white-space:nowrap}
.tw{overflow-x:auto;background:#FFFFFF;border:1px solid #dbe3ef;border-radius:12px}
.tbl{width:100%;border-collapse:collapse;font-size:13px}
.tbl th,.tbl td{padding:6px 10px;text-align:left;border-bottom:1px solid #eef1f6}
.tbl th{font-size:12px;color:#64748b;background:#faf7f1;white-space:nowrap}
.tbl th.sortable{cursor:pointer;user-select:none}
.tbl th.sortable:hover{color:#1d4ed8}
.tbl .sort-arrow{display:inline-block;min-width:1em;margin-left:3px;color:#1d4ed8}
.tbl td.num,.tbl th.num{text-align:right;white-space:nowrap}
.tbl tr.rc{cursor:pointer}
.tbl tr.rc:hover td{background:#F6F2EB}
.tbl tr:last-child td{border-bottom:0}
.panel{background:#FFFFFF;border:1px solid #dbe3ef;border-radius:12px;padding:12px;margin-bottom:12px}
button{border:0;border-radius:10px;padding:10px 14px;background:#8B632F;color:#FFFFFF;font-weight:600;cursor:pointer}
.pbtn{display:block;margin:3px 0;padding:7px 4px;border-radius:10px;background:#8B632F;color:#FFFFFF;font-size:12px;font-weight:600;cursor:pointer}
.pbtn.alt{background:#FFFFFF;color:#8B632F;border:1px solid #8B632F}
.tabs button.on{background:#8B632F;color:#FFFFFF}
.cl,.ms{display:none}
@media (max-width:640px){
.tw{display:none}
.cl{display:block;background:#FFFFFF;border:1px solid #dbe3ef;border-radius:12px;overflow:hidden}
.ms{display:flex;gap:8px;align-items:center;margin-bottom:10px;font-size:13px;color:#475569}
.ms select{flex:1;min-width:0;border:1px solid #d0d5dd;border-radius:10px;padding:6px 9px;font:inherit;background:#fff}
.ci{display:flex;flex-direction:column;gap:2px;padding:9px 12px;border-bottom:1px solid #eef1f6;cursor:pointer}
.ci:last-child{border-bottom:0}
.ci:active{background:#F6F2EB}
.ci .r1,.ci .r2{display:flex;justify-content:space-between;align-items:baseline;gap:8px;min-width:0}
.ci .r1 b{font-size:14px;overflow-wrap:anywhere}
.ci .qt{font-size:13px;font-weight:600;white-space:nowrap;color:#8B632F}
.ci .r2{font-size:12px;color:#64748b}
.ci .r2 span{min-width:0;overflow-wrap:anywhere}
.ci .st2{white-space:nowrap}
.ci .empty{text-align:center;color:#64748b}
}
</style>
</head><body>
<header><h1>จัดเก็บสินค้า HQ</h1><p>ผู้ใช้: __USER__ · รอพิมพ์ / รอเก็บ / ประวัติ</p></header>
<main style="padding:12px;max-width:720px;margin:auto">
<div id="listWrap">
<div id="bar" class="cards"></div>
<input id="q" type="search" placeholder="ค้นหาเลขที่บิล / รหัสบริษัท" autocomplete="off"/>
<div class="df"><label for="dm">วันที่รับสินค้า</label>
<select id="dm"><option value="all">ทุกวันที่</option><option value="day">วันเดียว</option><option value="range">ช่วงวันที่</option></select>
<span id="dwrap" style="display:none"><input id="d1" type="date"/><span id="dto" style="display:none"> ถึง <input id="d2" type="date"/></span></span></div>
<div class="ms"><label for="ms">จัดเรียง</label>
<select id="ms"><option value="bill:desc">เลขที่บิล (ใหม่→เก่า)</option><option value="bill:asc">เลขที่บิล (เก่า→ใหม่)</option><option value="date:desc">วันที่รับ (ใหม่→เก่า)</option><option value="date:asc">วันที่รับ (เก่า→ใหม่)</option><option value="vendor:asc">รหัสบริษัท (ก→ฮ)</option><option value="vendor:desc">รหัสบริษัท (ฮ→ก)</option><option value="qty:asc">เก็บแล้ว/ทั้งหมด (น้อย→มาก)</option><option value="qty:desc">เก็บแล้ว/ทั้งหมด (มาก→น้อย)</option></select></div>
<div id="list"><div class="panel">กำลังโหลด...</div></div>
</div>
<div id="detail" style="display:none"></div>
</main>
<script>
async function api(path, opts){const r=await fetch('/hq-putaway/api'+path,{credentials:'same-origin',...opts});const j=await r.json();if(!r.ok)throw new Error(j.message||j.error||'error');return j;}
function esc(s){return String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
const STAGE_TH={waiting_print:'รอพิมพ์',waiting_store:'รอเก็บ',partial:'เก็บบางส่วน',done:'เสร็จแล้ว',closed:'ปิดงานแล้ว'};
function photoHtml(src){
  if(src)return `<img class="pimg" src="${esc(src)}" alt="รูปสินค้า" loading="lazy" style="width:84px;height:84px;object-fit:cover;border-radius:8px;border:1px solid #dbe3ef;background:#f3f3f3" onerror="this.outerHTML='<div style=&quot;font-size:12px;color:#a33&quot;>โหลดรูปไม่ได้</div>'"/>`;
  return `<div style="font-size:12px;color:#8a6d3b;margin-bottom:4px">ยังไม่มีรูป</div>`
    +`<label class="pbtn">📷 ถ่ายรูป<input class="pf" type="file" accept="image/*" capture="environment" hidden/></label>`
    +`<label class="pbtn alt">🖼 เลือกรูป<input class="pf" type="file" accept="image/*" hidden/></label>`;
}
// Downscale big phone photos before upload (faster on LINE/mobile data); falls back to the original file.
function shrink(file){
  return new Promise(res=>{
    if(!file.type||!file.type.startsWith('image/')||file.type==='image/gif'){res(file);return;}
    const url=URL.createObjectURL(file),im=new Image();
    im.onload=()=>{
      URL.revokeObjectURL(url);
      const m=1600,s=Math.min(1,m/Math.max(im.naturalWidth,im.naturalHeight));
      if(s>=1&&file.size<1500000){res(file);return;}
      const c=document.createElement('canvas');c.width=Math.round(im.naturalWidth*s);c.height=Math.round(im.naturalHeight*s);
      c.getContext('2d').drawImage(im,0,0,c.width,c.height);
      c.toBlob(b=>res(b||file),'image/jpeg',0.85);
    };
    im.onerror=()=>{URL.revokeObjectURL(url);res(file);};
    im.src=url;
  });
}
async function uploadPhoto(input){
  const file=input.files&&input.files[0];
  if(!file)return;
  const ln=input.closest('.ln'),bcode=ln.dataset.bcode,ph=ln.querySelector('.ph');
  ph.innerHTML='<div style="font-size:12px">กำลังอัปโหลด...</div>';
  try{
    const blob=await shrink(file);
    const fd=new FormData();fd.append('file',blob,'photo.jpg');
    const j=await api('/products/'+encodeURIComponent(bcode)+'/photo',{method:'POST',body:fd});
    const src=j.photo||(j.photos||[])[0]||'';
    // show on every line of the same product immediately
    document.querySelectorAll('.ln').forEach(x=>{if(x.dataset.bcode===bcode)x.querySelector('.ph').innerHTML=photoHtml(src);});
  }catch(e){
    ph.innerHTML=photoHtml('');
    alert(e.message||e);
  }
}
const TABS=[['print','รอพิมพ์'],['store','รอเก็บ'],['history','ประวัติ']];
const TAB_OF={waiting_print:'print',waiting_store:'store',partial:'store',done:'history',closed:'history'};
const Q={rows:[],tab:'store',q:'',dm:'all',d1:'',d2:'',sort:{key:'bill',dir:'desc'}};
function fq(n){n=Number(n)||0;return String(Math.round(n*1000)/1000);}
const SORT_VAL={
  bill:r=>billNo(r).toLowerCase(),
  date:r=>String(r.receive_date||''),
  vendor:r=>String(r.vendor_acctno||r.vendor_name||'').toLowerCase(),
  status:r=>(STAGE_TH[r.stage]||r.stage||''),
  qty:r=>Number(r.storable_qty)>0?Number(r.stored_qty)/Number(r.storable_qty):0
};
// Show the AP (vendor) bill number; fall back to the BN number when there is none.
function billNo(r){return String(r.vendor_billno||'').trim()||String(r.pimas_billno||r.short_id||String(r.receipt_id||'').slice(0,8));}
function fmtDate(iso){const m=/^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso||''));return m?m[3]+'/'+m[2]+'/'+m[1]:'-';}
function inDateFilter(r){
  if(Q.dm==='all'||!Q.d1)return true;
  const d=String(r.receive_date||'');
  if(!d)return false;
  if(Q.dm==='day')return d===Q.d1;
  const lo=Q.d2&&Q.d2<Q.d1?Q.d2:Q.d1,hi=Q.d2?(Q.d2<Q.d1?Q.d1:Q.d2):'';
  return d>=lo&&(!hi||d<=hi);
}
function statusText(r){
  if(r.stage==='closed')return 'ปิดงานแล้ว'+(r.closed_reason?' · '+r.closed_reason:'');
  return STAGE_TH[r.stage]||r.stage||'';
}
function visibleRows(){
  const q=Q.q.trim().toLowerCase();
  let rows=Q.rows.filter(r=>TAB_OF[r.stage]===Q.tab);
  rows=rows.filter(inDateFilter);
  if(q)rows=rows.filter(r=>[r.vendor_billno,r.pimas_billno,r.short_id,r.vendor_acctno].join(' ').toLowerCase().includes(q));
  const sign=Q.sort.dir==='desc'?-1:1,val=SORT_VAL[Q.sort.key]||SORT_VAL.bill;
  rows.sort((a,b)=>{const x=val(a),y=val(b);return sign*(x<y?-1:x>y?1:0);});
  return rows;
}
function renderCards(){
  const n={print:0,store:0,history:0};
  Q.rows.forEach(r=>{const t=TAB_OF[r.stage];if(t)n[t]++;});
  document.getElementById('bar').innerHTML=TABS.map(([k,l])=>`<button type="button" class="card${Q.tab===k?' on':''}" data-tab="${k}"><b>${n[k]}</b><span>${l}</span></button>`).join('');
}
function renderRows(){
  const rows=visibleRows(),s=Q.sort;
  const th=(k,l,cls)=>`<th class="sortable${cls?' '+cls:''}" data-sort="${k}">${l}<span class="sort-arrow">${s.key===k?(s.dir==='desc'?'↓':'↑'):''}</span></th>`;
  const body=rows.map(r=>`<tr class="rc" data-rid="${esc(r.receipt_id)}"><td class="nw"><b>${esc(billNo(r))}</b></td><td class="nw">${esc(fmtDate(r.receive_date))}</td><td>${esc(r.vendor_acctno||r.vendor_name)}</td><td>${esc(statusText(r))}</td><td class="num">${r.stage==='closed'?'-':fq(r.stored_qty)+'/'+fq(r.storable_qty)}</td></tr>`).join('');
  const showSt=Q.tab==='history';
  const cl=rows.map(r=>`<div class="ci rc" data-rid="${esc(r.receipt_id)}"><div class="r1"><b>${esc(billNo(r))}</b><span class="qt">${r.stage==='closed'?'-':fq(r.stored_qty)+'/'+fq(r.storable_qty)}</span></div><div class="r2"><span>${esc(r.vendor_acctno||r.vendor_name||'-')} · ${esc(fmtDate(r.receive_date))}</span>${showSt?`<span class="st2">${esc(statusText(r))}</span>`:''}</div></div>`).join('')||'<div class="ci empty">ไม่มีรายการ</div>';
  const ms=document.getElementById('ms');
  if(ms){const v=s.key+':'+s.dir;if([...ms.options].some(o=>o.value===v))ms.value=v;}
  document.getElementById('list').innerHTML=`<div class="cl">${cl}</div><div class="tw"><table class="tbl"><thead><tr>${th('bill','เลขที่บิล')}${th('date','วันที่รับสินค้าเข้า')}${th('vendor','รหัสบริษัท')}${th('status','สถานะ')}${th('qty','เก็บแล้ว/ทั้งหมด','num')}</tr></thead><tbody>${body||'<tr><td colspan="5" style="text-align:center;color:#64748b">ไม่มีรายการ</td></tr>'}</tbody></table></div>`;
}
function render(){renderCards();renderRows();}
async function load(){
  const d=await api('/queue');
  Q.rows=d.receipts||[];
  render();
}
function showList(){
  document.getElementById('detail').style.display='none';
  document.getElementById('listWrap').style.display='';
  load().catch(e=>{document.getElementById('list').innerHTML='<div class="panel">'+esc(e.message||String(e))+'</div>';});
}
function snapshot(){
  const m={};
  document.querySelectorAll('#detail .ln').forEach(ln=>{
    const q=ln.querySelector('.q');if(!q)return;
    m[ln.dataset.line]={q:q.value,loc:ln.querySelector('.loc').value,sel:ln.querySelector('.sel').checked};
  });
  return m;
}
function resultHtml(results){
  if(!results||!results.length)return '';
  const ok=results.filter(r=>r.ok),bad=results.filter(r=>!r.ok);
  const nm=r=>esc(r.bcode||'')+' (บรรทัด '+esc(r.line_no)+')';
  return `<div class="panel" id="bres"><b>ผลการจัดเก็บ: สำเร็จ ${ok.length} · ไม่สำเร็จ ${bad.length}</b>`
    +ok.map(r=>`<div style="color:#15803d;font-size:13px">✓ ${nm(r)} เก็บ ${fq(r.qty_stored)}${r.duplicate?' (บันทึกไว้แล้ว ไม่บันทึกซ้ำ)':''}</div>`).join('')
    +bad.map(r=>`<div style="color:#b91c1c;font-size:13px">✗ ${nm(r)} ${esc(r.message||r.error||'ไม่สำเร็จ')}</div>`).join('')+`</div>`;
}
function syncSel(){
  const all=[...document.querySelectorAll('#detail .ln .sel')],on=all.filter(x=>x.checked);
  const sa=document.getElementById('selall'),sc=document.getElementById('selcnt'),sb=document.getElementById('sbtn');
  if(sa){sa.checked=all.length>0&&on.length===all.length;sa.indeterminate=on.length>0&&on.length<all.length;}
  if(sc)sc.textContent=on.length;
  if(sb){sb.textContent='จัดเก็บรายการที่เลือก ('+on.length+')';sb.disabled=on.length===0||BATCH.busy;}
}
const BATCH={busy:false,pend:{}};
function newId(){return (crypto&&crypto.randomUUID)?crypto.randomUUID():'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g,c=>{const r=Math.random()*16|0;return (c==='x'?r:(r&3|8)).toString(16);});}
function askMissingPhoto(n,total){
  return new Promise(res=>{
    const o=document.createElement('div');
    o.style.cssText='position:fixed;inset:0;z-index:10070;background:rgba(15,23,42,.55);display:flex;align-items:center;justify-content:center;padding:16px';
    o.innerHTML=`<div class="panel" style="max-width:340px;margin:0"><b>มี ${n} จาก ${total} รายการที่เลือกยังไม่มีรูปสินค้า</b><p style="font-size:13px;color:#475569">กลับไปเพิ่มรูป หรือจัดเก็บต่อโดยไม่มีรูปก็ได้</p><div style="display:flex;gap:8px;justify-content:flex-end"><button type="button" class="pbtn alt" data-a="back" style="padding:9px 12px">กลับไปเพิ่มรูป</button><button type="button" data-a="go">จัดเก็บต่อ</button></div></div>`;
    o.addEventListener('click',e=>{const a=e.target.closest&&e.target.closest('button[data-a]');if(!a)return;o.remove();res(a.dataset.a==='go');});
    document.body.appendChild(o);
  });
}
async function storeSelected(){
  if(BATCH.busy)return;
  const box=document.getElementById('detail'),rid=box.dataset.rid;
  const lns=[...box.querySelectorAll('.ln')].filter(ln=>{const c=ln.querySelector('.sel');return c&&c.checked;});
  if(!lns.length)return;
  const missing=lns.filter(ln=>!ln.querySelector('.ph img'));
  if(missing.length){
    const go=await askMissingPhoto(missing.length,lns.length);
    if(!go){missing[0].scrollIntoView({behavior:'smooth',block:'center'});return;}
  }
  BATCH.busy=true;syncSel();
  const items=lns.map(ln=>{
    const line_no=parseInt(ln.dataset.line,10),qty_stored=parseFloat(ln.querySelector('.q').value)||0,location1=ln.querySelector('.loc').value||null;
    const sig=qty_stored+'|'+(location1||''),p=BATCH.pend[rid+':'+line_no];
    const request_id=(p&&p.sig===sig)?p.id:newId();
    BATCH.pend[rid+':'+line_no]={sig,id:request_id};
    return {line_no,qty_stored,location1,request_id};
  });
  try{
    const j=await api('/receipts/'+encodeURIComponent(rid)+'/store-batch',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({items})});
    const keep=snapshot(),results=(j.results||[]).map(r=>{
      const ln=box.querySelector('.ln[data-line="'+r.line_no+'"]');
      if(r.ok){delete BATCH.pend[rid+':'+r.line_no];delete keep[r.line_no];}
      return {...r,bcode:ln?ln.dataset.bcode:''};
    });
    BATCH.busy=false;
    await openReceipt(rid,keep,results);
  }catch(e){BATCH.busy=false;syncSel();alert(e.message||e);}
}
async function openReceipt(rid,keep,results){
  const box=document.getElementById('detail');
  keep=keep||{};
  box.style.display='';document.getElementById('listWrap').style.display='none';
  if(!results)box.innerHTML='<div class="panel">กำลังโหลด...</div>';
  try{
    const d=await api('/receipts/'+encodeURIComponent(rid));
    const rc=d.receipt||{};
    const errOf={};(results||[]).forEach(r=>{if(!r.ok)errOf[r.line_no]=r.message||r.error||'ไม่สำเร็จ';});
    const open=!d.closure;
    let nsel=0;
    const rows=(d.lines||[]).filter(l=>String(l.status||'ok').toLowerCase()!=='hold'&&(l.storable_qty||0)>0).map(l=>{
      const can=l.remaining_qty>0&&open,k=can?(keep[l.line_no]||{}):{};
      if(can)nsel++;
      return `<div class="panel ln" data-line="${esc(l.line_no)}" data-bcode="${esc(l.bcode)}"><div style="display:flex;gap:10px;align-items:flex-start">`
        +(can?`<input type="checkbox" class="sel" aria-label="เลือกรายการ"${k.sel?' checked':''} style="width:20px;height:20px;margin-top:2px"/>`:'')
        +`<div class="ph" style="flex:0 0 84px;text-align:center">${photoHtml(l.photo)}</div><div style="flex:1;min-width:0"><b>${esc(l.bcode)}</b> ${esc(l.descr)}</div></div><div style="height:6px"></div>เก็บแล้ว ${l.stored_qty} / ${l.storable_qty} · เหลือ ${l.remaining_qty}`
        +(can?`<div style="margin-top:8px"><input class="q" type="number" min="0" step="any" value="${esc(k.q!=null?k.q:l.remaining_qty)}" style="width:80px;padding:8px"/> <input class="loc" maxlength="10" placeholder="ตำแหน่ง (กรอกถ้ายังไม่มี)" value="${esc(k.loc!=null?k.loc:l.location1)}" style="width:140px;padding:8px"/> <button class="st">จัดเก็บ</button></div>`:' · ✓')
        +(errOf[l.line_no]?`<div style="margin-top:6px;font-size:13px;color:#b91c1c">✗ ${esc(errOf[l.line_no])}</div>`:'')+`</div>`;
    }).join('');
    box.innerHTML=`<div class="panel"><button id="back">← กลับ</button> <b>${esc(rc.short_id||rid)}</b> ${esc(rc.vendor_name)} · ${esc(String(rc.vendor_billno||'').trim()||rc.pimas_billno)}</div>`+(d.closure?`<div class="panel">ปิดงานแล้ว: ${esc(d.closure.reason)}</div>`:'')+resultHtml(results)
      +(nsel>0?`<div class="panel"><label style="display:flex;gap:8px;align-items:center"><input type="checkbox" id="selall" style="width:20px;height:20px"/> เลือกทั้งหมด (<span id="selcnt">0</span>/${nsel} รายการที่รอเก็บ)</label></div>`:'')
      +(rows||'<div class="panel">ไม่มีรายการให้จัดเก็บ</div>')
      +(nsel>0?`<div id="sbar" style="position:sticky;bottom:0;z-index:5;background:#F6F2EB;padding:8px 0 max(8px,env(safe-area-inset-bottom));border-top:1px solid #dbe3ef"><button type="button" id="sbtn" style="width:100%;padding:13px 14px;font-size:15px" disabled>จัดเก็บรายการที่เลือก (0)</button></div>`:'');
    document.getElementById('back').onclick=showList;
    box.dataset.rid=rid;
    syncSel();
    if(results){const br=document.getElementById('bres');if(br)br.scrollIntoView({block:'nearest'});}
  }catch(e){
    box.innerHTML='<div class="panel"><button id="back">← กลับ</button> '+esc(e.message||e)+'</div>';
    document.getElementById('back').onclick=showList;
  }
}
document.addEventListener('change',ev=>{
  const t=ev.target;
  if(t&&t.classList&&t.classList.contains('pf'))uploadPhoto(t);
  else if(t&&t.id==='selall'){document.querySelectorAll('#detail .ln .sel').forEach(x=>{x.checked=t.checked;});syncSel();}
  else if(t&&t.classList&&t.classList.contains('sel'))syncSel();
});
document.addEventListener('click',async ev=>{
  const t=ev.target;
  const st=t.closest&&t.closest('button.st');
  if(st){
    const ln=st.closest('.ln'),box=document.getElementById('detail'),rid=box.dataset.rid;
    st.disabled=true;
    try{
      await api('/receipts/'+encodeURIComponent(rid)+'/store',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({line_no:parseInt(ln.dataset.line,10),qty_stored:parseFloat(ln.querySelector('.q').value)||0,location1:ln.querySelector('.loc').value||null})});
      const keep=snapshot();delete keep[ln.dataset.line];
      await openReceipt(rid,keep);
    }catch(e){alert(e.message||e);st.disabled=false;}
    return;
  }
  if(t&&t.id==='sbtn'){storeSelected();return;}
  const tab=t.closest&&t.closest('.card');
  if(tab){Q.tab=tab.dataset.tab;render();return;}
  const sh=t.closest&&t.closest('th[data-sort]');
  if(sh){
    const k=sh.dataset.sort;
    if(Q.sort.key===k)Q.sort.dir=Q.sort.dir==='asc'?'desc':'asc';
    else{Q.sort.key=k;Q.sort.dir=(k==='bill'||k==='date')?'desc':'asc';}
    renderRows();return;
  }
  const rc=t.closest&&t.closest('.rc');
  if(rc)openReceipt(rc.dataset.rid);
});
function syncDateUi(){
  document.getElementById('dwrap').style.display=Q.dm==='all'?'none':'';
  document.getElementById('dto').style.display=Q.dm==='range'?'':'none';
}
document.addEventListener('change',ev=>{
  const id=ev.target&&ev.target.id;
  if(id==='ms'){const [k,d]=ev.target.value.split(':');Q.sort={key:k,dir:d};renderRows();}
  else if(id==='dm'){Q.dm=ev.target.value;if(Q.dm==='all'){Q.d1='';Q.d2='';}syncDateUi();renderRows();}
  else if(id==='d1'||id==='d2'){Q[id]=ev.target.value||'';renderRows();}
});
document.addEventListener('input',ev=>{
  if(ev.target&&ev.target.id==='q'){Q.q=ev.target.value||'';renderRows();}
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


@router.get("/api/counts")
def api_counts(request: Request):
    """Status-bar rollup: stage counts only (no receipt list / line details)."""
    ident, err = _hr._require_api(request)
    if err is not None:
        return err
    try:
        return putaway.counts_payload()
    except Exception as exc:
        return _err(exc)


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
        results = putaway.confirm_store_batch(receipt_id=receipt_id, items=body.items, stored_by=_hr._actor(ident))
        return {
            "stored": [r["log"] for r in results if r.get("ok") and r.get("log")],
            "results": results,
            "ok_count": sum(1 for r in results if r.get("ok")),
            "failed_count": sum(1 for r in results if not r.get("ok")),
        }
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
