"""Central PARTS9 product form (markup + behaviour), shared by every page that creates products.

Hosts: ``src/parts9_explorer/ui.py`` and ``src/hq_receive/ui.py``. The JS needs these globals from
the host page: ``$``, ``esc``, ``COPY_ICON``, ``setEditMsg``, ``apiJson``, ``CAN_SEE_COST``,
``CATEGORY_LABELS``, ``PF_CATEGORIES_URL`` (GET -> ``{categories}``) and ``PF_PRODUCT_URL``
(GET ``<url><bcode>?site=hq`` -> ``{product}``), plus the base form CSS classes
(``edit-grid``, ``edit-msg``, ``field``, ``field-lbl``, ``copy-btn`` ...).
รหัสคุม (CODE1) names and its SIZE1–3 labels come from ``query.py`` (same as รหัส+ขนาด search).
"""

import json

from src.parts9_explorer.query import CODE1_LABELS, SIZE_LABELS

PRODUCT_FORM_CSS = r"""/* Compact manage form (Minimal Classic): tight 2-col grid, no group frames. */
.edit-compact .edit-grid { gap:.3rem .5rem; }
.edit-compact .edit-grid input, .edit-compact .edit-grid select, .edit-compact .edit-grid textarea {
  min-height:2.1rem; padding:.3rem .5rem; font-size:.88rem; }
.pf input[readonly] { opacity:.8; cursor:default; font-weight:600; }
.edit-compact .edit-grid textarea { width:100%; font:inherit; font-size:.88rem; line-height:1.35;
  border-radius:.5rem; border:1px solid var(--line); background:var(--card); color:var(--text);
  resize:none; overflow:hidden; min-height:0; }
.edit-compact .field-lbl { font-size:.66rem; }
.edit-compact .edit-actions { margin-top:.45rem; }
[hidden] { display:none !important; }
.xnum-row, .price-row { display:flex; gap:.3rem; align-items:center; margin-top:.25rem; }
.xnum-row input, .price-row input { flex:1; min-width:0; }
.price-row .price-lbl { font-size:.72rem; color:var(--muted); min-width:3.2rem; }
.mini-btn { font-size:.76rem; padding:.28rem .5rem; line-height:1.2; }
.mini-btn.ghost { background:transparent; border-style:dashed; color:var(--acc); }
.pf-copy { display:flex; flex-wrap:wrap; gap:.3rem; align-items:center; }
.pf-copy-box { display:flex; gap:.3rem; align-items:center; flex:1; min-width:11rem; }
.pf-copy-box input { flex:1; min-width:0; min-height:2.1rem; padding:.3rem .5rem; font-size:.88rem; }
.pf .edit-msg { margin:.2rem 0 .3rem; min-height:0; }
.pf-more { margin-top:.5rem; border-top:1px solid var(--line); padding-top:.35rem; }
.pf-more summary { cursor:pointer; font-size:.82rem; color:var(--acc); padding:.2rem 0; }
.pf-more .edit-grid { margin-top:.3rem; }
.pf-hint { color:var(--muted); font-size:.74rem; }
.pf-inline { display:flex; gap:.25rem; align-items:center; }
.pf-inline input { flex:1; min-width:0; }
.pf-sizes { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:.3rem .5rem; }
.pf-sizes input { width:100%; min-width:0; }
.pf-l-wrap { display:flex; flex-direction:column; gap:.25rem; }
.pf-l-wrap .pf-no-reorder { font-size:.78rem; color:var(--muted); display:flex; gap:.35rem; align-items:center; }
.pf-l-wrap .pf-no-reorder input { margin:0; }
.pf-more .photo-manage { margin-top:.4rem; }
.edit-inline-actions { display:flex; flex-wrap:wrap; gap:.3rem; margin-top:.25rem; }
"""

PRODUCT_FORM_JS = r"""const PF_CODE1_LABELS = __PF_CODE1_LABELS__;
const PF_SIZE_LABELS = __PF_SIZE_LABELS__;
function normPartNo(v) { return String(v || "").replace(/[-\s]+/g, "").toUpperCase(); }
function xnumRowHtml(v) {
  return "<div class='xnum-row'><input class='xnum' maxlength='60' placeholder='เบอร์เพิ่มเติม' value='"+esc(v||"")+"'/>"
    +"<button type='button' class='mini-btn' data-xnum-del aria-label='ลบเบอร์' title='ลบเบอร์'>✕</button></div>";
}
function growTextarea(el) {
  if (!el) return;
  el.style.height = "auto";
  el.style.height = el.scrollHeight + "px";
}

/* Central product form (Minimal Classic, 2 columns) shared by create / copy / edit.
   `px` is the element-id prefix; opts.mode = "new" (create + copy) or "edit". */
// Edit mode shows these but never submits them: PUT /parts9/api/products/{bcode} does not accept a
// change of unit / vendor / category. L (QTYMIN) is editable here and saved per-site via /qtymin.
const PF_EDIT_LOCKED = ["Ui", "Vendor"];
const PF_LOCK_HINT = "แก้ไขไม่ได้ในฟอร์มนี้";
function pfInput(px, k, lbl, attrs, cls, after) {
  const inp = "<input id='"+px+k+"' autocomplete='off' "+(attrs||"")+"/>";
  if (after) {
    return "<div class='field"+(cls ? " "+cls : "")+"'><span class='field-lbl'>"+lbl+"</span>"
      +"<span class='pf-inline'>"+inp+after+"</span></div>";
  }
  return "<label class='field"+(cls ? " "+cls : "")+"'><span class='field-lbl'>"+lbl+"</span>"+inp+"</label>";
}
function pfLFieldHtml(px) {
  return "<div class='field'><span class='field-lbl'>จุดสั่ง L</span>"
    +"<div class='pf-l-wrap'>"
    +"<input id='"+px+"L' type='number' step='any' min='0' value='0' autocomplete='off'/>"
    +"<label class='pf-no-reorder'><input type='checkbox' id='"+px+"NoReorder' autocomplete='off'/> ไม่สั่งเพิ่ม (L = -1)</label>"
    +"</div></div>";
}
function pfApplyNoReorder(px) {
  const box = $(px+"NoReorder"), inp = $(px+"L");
  if (!box || !inp) return;
  if (box.checked) {
    if (inp.dataset.prevL == null) inp.dataset.prevL = inp.value;
    inp.value = "-1";
    inp.readOnly = true;
    inp.title = "ไม่สั่งเพิ่ม (L = -1)";
  } else {
    const prev = inp.dataset.prevL;
    inp.value = (prev != null && prev !== "" && Number(prev) >= 0) ? prev : "0";
    delete inp.dataset.prevL;
    inp.readOnly = false;
    inp.title = "";
  }
}
function pfSetL(px, qtymin) {
  const inp = $(px+"L"), box = $(px+"NoReorder");
  const n = qtymin == null || qtymin === "" ? 0 : Number(qtymin);
  const blocked = Number.isFinite(n) && n < 0;
  if (box) box.checked = blocked;
  if (inp) {
    delete inp.dataset.prevL;
    if (blocked) {
      inp.dataset.prevL = "0";
      inp.value = "-1";
      inp.readOnly = true;
      inp.title = "ไม่สั่งเพิ่ม (L = -1)";
    } else {
      inp.value = Number.isFinite(n) ? String(n) : "0";
      inp.readOnly = false;
      inp.title = "";
    }
  }
}
function pfReadL(px) {
  const box = $(px+"NoReorder");
  if (box && box.checked) return -1;
  const s = pfVal(px, "L");
  if (s === "") return 0;
  const n = Number(s);
  return Number.isFinite(n) ? n : 0;
}
// รหัสคุม = ICMAS.CODE1. Codes without a name (N, B, M ...) are in use too, so they stay selectable.
function pfCode1FieldHtml(px) {
  const named = Object.keys(PF_CODE1_LABELS).sort();
  const other = "ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("").filter(c => named.indexOf(c) < 0);
  return "<label class='field'><span class='field-lbl'>รหัสคุม</span><select id='"+px+"Code1'>"
    +"<option value=''>— ไม่ระบุ —</option>"
    +named.map(c => "<option value='"+c+"'>"+esc(c+" — "+PF_CODE1_LABELS[c])+"</option>").join("")
    +"<optgroup label='รหัสอื่น'>"+other.map(c => "<option value='"+c+"'>"+c+"</option>").join("")+"</optgroup>"
    +"</select></label>";
}
function pfSizesHtml(px) {
  return "<div class='span2 pf-sizes' id='"+px+"Sizes' hidden>"+[1,2,3].map(n =>
    "<label class='field' id='"+px+"Size"+n+"Slot' hidden><span class='field-lbl' id='"+px+"Size"+n+"Lbl'></span>"
    +"<input id='"+px+"Size"+n+"' maxlength='5' autocomplete='off'/></label>").join("")+"</div>";
}
function pfSetCode1(px, code) {
  const sel = $(px+"Code1"), c = String(code || "").trim();
  if (!sel) return;
  // Keep a legacy code that is not in the list (e.g. "จ") instead of silently blanking it.
  if (c && !Array.from(sel.options).some(o => o.value === c)) {
    const opt = document.createElement("option");
    opt.value = opt.textContent = c;
    sel.appendChild(opt);
  }
  sel.value = c;
}
// Show the SIZE1–3 slots the selected code uses. A slot the code does not name but that was loaded
// with data (e.g. old O-rings with the thickness in SIZE3) stays visible, so nothing is hidden or lost.
function pfRenderSizes(px) {
  const code = pfVal(px, "Code1");
  const labels = PF_SIZE_LABELS[code] || (code ? ["SIZE1", "SIZE2", "SIZE3"] : []);
  let any = false;
  for (let n = 1; n <= 3; n++) {
    const show = !!(labels[n-1] || $(px+"Size"+n).dataset.loaded);
    $(px+"Size"+n+"Lbl").textContent = labels[n-1] || "SIZE"+n+" (ข้อมูลเดิม)";
    $(px+"Size"+n+"Slot").hidden = !show;
    any = any || show;
  }
  $(px+"Sizes").hidden = !any;
}
function pfSetSizes(px, v) {
  for (let n = 1; n <= 3; n++) {
    const val = String(v["size"+n] == null ? "" : v["size"+n]).trim();
    pfSet(px, "Size"+n, val);
    $(px+"Size"+n).dataset.loaded = val;
  }
  pfRenderSizes(px);
}
function pfReadSizes(px) {
  const out = {};
  for (let n = 1; n <= 3; n++) out["size"+n] = $(px+"Size"+n+"Slot").hidden ? "" : pfVal(px, "Size"+n);
  return out;
}
// Edit mode: only the sizes that differ from what was loaded; untouched SIZE1–3 are never sent.
function pfChangedSizes(px) {
  const now = pfReadSizes(px), out = {};
  for (let n = 1; n <= 3; n++) {
    if (now["size"+n] !== ($(px+"Size"+n).dataset.loaded || "")) out["size"+n] = now["size"+n];
  }
  return out;
}
function pfBcodeCopyHtml(px, code) {
  const c = String(code || "").trim();
  return "<button type='button' class='copy-btn' id='"+px+"BcodeCopy' data-copy='"+esc(c)+"'"
    +(c ? "" : " hidden")+" title='คัดลอกรหัส' aria-label='คัดลอกรหัสสินค้า'>"+COPY_ICON+"</button>";
}
function pfSetBcode(px, code) {
  pfSet(px, "Bcode", code);
  const btn = $(px+"BcodeCopy");
  if (btn) {
    btn.setAttribute("data-copy", String(code || "").trim());
    btn.hidden = !String(code || "").trim();
  }
}
function productFormHtml(px, opts) {
  opts = opts || {};
  const edit = opts.mode === "edit";
  const star = edit ? "" : " *";
  const lock = (k) => (edit && PF_EDIT_LOCKED.indexOf(k) >= 0)
    ? " readonly tabindex='-1' title='"+PF_LOCK_HINT+"'" : "";
  let prices = "";
  for (let n = 4; n <= 5; n++) {
    prices += pfInput(px, "Price"+n, "ราคาขาย "+n, "type='number' step='any' min='0'");
  }
  const topBar = edit
    ? "<div class='pf-copy'><button type='button' class='mini-btn' id='"+px+"CopyToNew' "
      +"title='สร้างสินค้าใหม่จากข้อมูลสินค้านี้ (ไม่คัดลอกสต๊อก/ประวัติ)'>คัดลอกเพื่อสร้างสินค้าใหม่</button></div>"
    : "<div class='pf-copy'><button type='button' class='mini-btn' id='"+px+"CopyBtn'>คัดลอกข้อมูลจากสินค้าเดิม</button>"
      +"<span class='pf-copy-box' id='"+px+"CopyBox' hidden>"
      +"<input id='"+px+"CopySrc' placeholder='รหัสสินค้าเดิม' autocomplete='off'/>"
      +"<button type='button' class='mini-btn' id='"+px+"CopyGo'>ดึงข้อมูล</button></span></div>"
      +"<div class='edit-msg' id='"+px+"CopyMsg'></div>";
  const categoryField = edit
    ? "<label class='field'><span class='field-lbl'>หมวดสินค้า</span>"
      +"<input id='"+px+"Category' readonly tabindex='-1' title='"+PF_LOCK_HINT+"'/></label>"
    : "<label class='field'><span class='field-lbl'>หมวดสินค้า"+star+"</span>"
      +"<select id='"+px+"Category'><option value=''>— เลือกหมวดสินค้า —</option></select></label>";
  return "<div class='edit-compact pf' id='"+px+"Form'>"
    +topBar
    +"<div class='edit-grid'>"
    +"<div class='span2'>"+categoryField+"</div>"
    +pfInput(px, "Bcode", "รหัสสินค้า",
      "readonly tabindex='-1' placeholder='สร้างอัตโนมัติเมื่อกดสร้าง'", "", pfBcodeCopyHtml(px, ""))
    +pfInput(px, "Ui", "หน่วย", "value='ชิ้น'"+lock("Ui"))
    +"<div class='span2'>"+pfInput(px, "Descr", "ชื่อสินค้า"+star)+"</div>"
    +pfInput(px, "Model", "รุ่น")
    +pfInput(px, "Brand", "ยี่ห้อ")
    +pfInput(px, "Pcode", "เบอร์แท้")
    +pfInput(px, "Mcode", "เบอร์โรงงาน")
    +pfInput(px, "Vendor", "เจ้าหนี้", lock("Vendor"))
    +pfCode1FieldHtml(px)
    +pfSizesHtml(px)
    +(CAN_SEE_COST ? pfInput(px, "Cost", "ทุน", "type='number' step='any' min='0'") : "")
    +pfInput(px, "Price1", "ราคาขาย 1", "type='number' step='any' min='0'", CAN_SEE_COST ? "" : "span2")
    +pfInput(px, "Price2", "ราคาขาย 2", "type='number' step='any' min='0'")
    +pfInput(px, "Price3", "ราคาขาย 3", "type='number' step='any' min='0'")
    +pfInput(px, "Loc", "ที่เก็บ")
    +pfLFieldHtml(px)
    +"</div>"
    +"<details class='pf-more' id='"+px+"More'><summary>ข้อมูลเพิ่มเติม (เบอร์เพิ่มเติม / หมายเหตุ / ราคาขายอื่น 4–5)"
    +"<span class='pf-hint' id='"+px+"MoreHint'></span></summary>"
    +"<div class='edit-grid'>"
    +"<div class='span2'><span class='field-lbl'>เบอร์เพิ่มเติม</span><div id='"+px+"XnumList'></div>"
    +"<div class='edit-inline-actions'><button type='button' class='mini-btn ghost' id='"+px+"XnumAdd'>+ เบอร์เพิ่มเติม</button></div></div>"
    +"<div class='span2'><label class='field'><span class='field-lbl'>หมายเหตุ</span>"
    +"<textarea id='"+px+"Remarks' rows='2'></textarea></label></div>"
    +prices
    +"</div></details>"
    +(opts.photosHtml
      ? "<details class='pf-more' id='"+px+"Photos'><summary>จัดการรูปสินค้า</summary>"+opts.photosHtml+"</details>"
      : "")
    +"</div>";
}
function pfVal(px, k) { const el = $(px+k); return el ? (el.value || "").trim() : ""; }
function pfSet(px, k, v) { const el = $(px+k); if (el) el.value = (v == null ? "" : v); }
// Category list comes from the legacy ICMAIN master; the central form can be mounted on
// other pages (purchase / receive) with its own prefix.
let PF_CATEGORIES = null;
async function pfLoadCategories(px) {
  const sel = $(px+"Category");
  if (!sel || sel.tagName !== "SELECT") return;
  if (!PF_CATEGORIES) {
    try { PF_CATEGORIES = (await apiJson(PF_CATEGORIES_URL)).categories || []; }
    catch (e) { PF_CATEGORIES = Object.keys(CATEGORY_LABELS).sort().map(c => ({code: c, name: CATEGORY_LABELS[c]})); }
  }
  const want = sel.dataset.want || sel.value || "";
  sel.innerHTML = "<option value=''>— เลือกหมวดสินค้า —</option>"
    + PF_CATEGORIES.map(c => "<option value='"+esc(c.code)+"'>"+esc(c.code+" — "+(c.name||""))+"</option>").join("");
  sel.value = want;
}
function pfSetCategory(px, code) {
  const sel = $(px+"Category");
  if (!sel) return;
  if (sel.tagName !== "SELECT") {  // edit mode: read-only "code — name"
    sel.value = code ? code + " — " + (CATEGORY_LABELS[code] || "") : "";
    return;
  }
  sel.dataset.want = code || "";
  sel.value = code || "";
}
function pfExtras(px) {
  return Array.from(document.querySelectorAll("#"+px+"XnumList input.xnum"))
    .map(i => (i.value || "").trim()).filter(Boolean);
}
function pfSetExtras(px, nums) {
  const list = $(px+"XnumList");
  if (list) list.innerHTML = (nums || []).filter(Boolean).map(xnumRowHtml).join("");
}
function pfFill(px, v) {
  v = v || {};
  pfSetBcode(px, v.bcode || "");
  pfSetCategory(px, v.category || "");
  pfSet(px, "Ui", v.ui == null ? "ชิ้น" : v.ui);
  pfSet(px, "Descr", v.descr); pfSet(px, "Model", v.model); pfSet(px, "Brand", v.brand);
  pfSet(px, "Pcode", v.pcode); pfSet(px, "Mcode", v.mcode);
  pfSet(px, "Vendor", v.vendor); pfSetCode1(px, v.code1); pfSetSizes(px, v);
  pfSet(px, "Cost", v.cost); pfSet(px, "Price1", v.price1);
  pfSet(px, "Loc", v.location1);
  pfSetL(px, v.qtymin != null ? v.qtymin : 0);
  pfSet(px, "Remarks", v.remarks);
  for (let n = 2; n <= 5; n++) pfSet(px, "Price"+n, v["price"+n]);
  pfSetExtras(px, v.extra_numbers);
  // "More" stays collapsed by default; the hint tells the user it holds data (values stay in the DOM).
  const hasMore = !!(v.remarks || (v.extra_numbers || []).some(Boolean)
    || [4,5].some(n => v["price"+n] != null && v["price"+n] !== ""));
  const hint = $(px+"MoreHint");
  if (hint) hint.textContent = hasMore ? " · มีข้อมูล" : "";
  growTextarea($(px+"Remarks"));
}
function pfRead(px) {
  const num = (k) => { const s = pfVal(px, k); return s === "" ? 0 : (Number(s) || 0); };
  const body = {
    category: pfVal(px, "Category"), descr: pfVal(px, "Descr"), ui: pfVal(px, "Ui") || "ชิ้น",
    vendor: pfVal(px, "Vendor"), pcode: pfVal(px, "Pcode"), mcode: pfVal(px, "Mcode"),
    brand: pfVal(px, "Brand"), model: pfVal(px, "Model"), location1: pfVal(px, "Loc"),
    code1: pfVal(px, "Code1"), qtymin: pfReadL(px), price1: num("Price1"),
    remarks: ($(px+"Remarks") || {}).value ? $(px+"Remarks").value.trim() : "",
    extra_numbers: pfExtras(px),
  };
  Object.assign(body, pfReadSizes(px));
  for (let n = 2; n <= 5; n++) body["price"+n] = num("Price"+n) > 0 ? num("Price"+n) : null;
  if (CAN_SEE_COST && pfVal(px, "Cost") !== "") body.cost = Number(pfVal(px, "Cost"));
  return body;
}
// Copy source → form values. Code and cost are never copied; L restarts at 0.
// Category defaults to the source product's (first 2 digits of its BCODE) and can be changed.
function pfValuesFromProduct(p) {
  const pr = p.prices || {};
  const v = {
    bcode: "", category: (String(p.bcode || "").match(/^\d{2}/) || [""])[0], ui: p.ui1 || "ชิ้น", descr: p.descr, model: p.model, brand: p.brand,
    pcode: p.pcode, mcode: p.mcode, vendor: p.vendor, code1: p.code1,
    size1: p.size1, size2: p.size2, size3: p.size3,
    price1: pr.PRICE1, location1: p.location1 != null ? p.location1 : p.location,
    qtymin: 0, remarks: p.remarks_text || "", extra_numbers: (p.extra_numbers || []).filter(Boolean),
  };
  for (let n = 2; n <= 5; n++) v["price"+n] = pr["PRICE"+n];
  return v;
}
async function pfLoadSource(code) {
  const c = String(code || "").trim().toUpperCase();
  if (!c) throw new Error("กรอกรหัสสินค้าเดิม");
  const d = await apiJson(PF_PRODUCT_URL+encodeURIComponent(c)+"?site=hq");
  if (!d.product) throw new Error("ไม่พบสินค้า "+c+" ใน HQ");
  return d.product;
}
async function pfCopyFrom(px, code) {
  setEditMsg(px+"CopyMsg", "กำลังดึงข้อมูล…", true);
  try {
    const src = await pfLoadSource(code);
    pfFill(px, pfValuesFromProduct(src));
    setEditMsg(px+"CopyMsg", "คัดลอกจาก "+src.bcode+" แล้ว — ตรวจหมวดสินค้าและกรอกทุนใหม่ (รหัสใหม่สร้างอัตโนมัติ)", true);
    return true;
  } catch (e) {
    setEditMsg(px+"CopyMsg", e.message || "ดึงข้อมูลไม่สำเร็จ", false);
    return false;
  }
}
function wireProductForm(px, msgId) {
  const copyBtn = $(px+"CopyBtn"), box = $(px+"CopyBox"), src = $(px+"CopySrc");
  if (copyBtn && box && src) {
    copyBtn.onclick = () => { box.hidden = !box.hidden; if (!box.hidden) src.focus(); };
    const go = () => pfCopyFrom(px, src.value);
    $(px+"CopyGo").onclick = go;
    src.addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); go(); } });
  }
  const list = $(px+"XnumList");
  $(px+"XnumAdd").onclick = () => {
    list.insertAdjacentHTML("beforeend", xnumRowHtml(""));
    const inputs = list.querySelectorAll("input.xnum");
    inputs[inputs.length - 1].focus();
  };
  list.addEventListener("click", (ev) => {
    const btn = ev.target.closest("[data-xnum-del]");
    if (btn) btn.closest(".xnum-row").remove();
  });
  const rem = $(px+"Remarks");
  rem.addEventListener("input", () => growTextarea(rem));
  $(px+"More").addEventListener("toggle", () => growTextarea(rem));
  const noReorder = $(px+"NoReorder");
  if (noReorder) noReorder.addEventListener("change", () => pfApplyNoReorder(px));
  $(px+"Code1").addEventListener("change", () => pfRenderSizes(px));
  pfLoadCategories(px);
}
""".replace(
    "__PF_CODE1_LABELS__", json.dumps(CODE1_LABELS, ensure_ascii=False)
).replace("__PF_SIZE_LABELS__", json.dumps(SIZE_LABELS, ensure_ascii=False))
