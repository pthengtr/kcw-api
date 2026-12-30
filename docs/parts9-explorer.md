# PARTS9 Explorer

Search / detail UI on `:8788` (`kcw-parts9-explorer`). Product discovery is read-mostly; write surfaces edit the **branch selected in the UI (HQ or SYP)**; creating a new product is HQ only.

## Product list layout

- Desktop (≥ 880px): table 70% / detail 30%; drag the bar between them (or focus it and use ←/→). SI/PI/PO/PV/RV/ICLOW/AP modes keep the wider detail pane.
- **ตั้งค่าคอลัมน์** shows/hides every column except รหัสสินค้า; the remaining columns share the freed width. Drag the line between two heads to trade width between those two columns. Mobile cards hide the same fields.
- The table is always exactly as wide as its pane, text wraps in full. If the pane is narrower than the sum of the shown columns' minimum widths (`COLS[].min`), the list switches to cards.
- Remembered per user in the browser (`localStorage` key `kcw.parts9.layout.v1:<hash of LINE user id>`), so staff sharing a PC keep separate settings; it does not follow a user to another PC or another host name. Tailscale sessions share one identity, so they are remembered per browser. This is display only and never changes what a user may see.

## Product detail layout

- Search cards: photo, code, name, model/brand, PCODE/MCODE, PRICE1, HQ·SYP stock+bin on one line (omit empty fields)
- Header above tabs: labeled facts (brand/model/company/OEM แท้|ไม่แท้), prices, **สต็อกคงเหลือ** with bin under HQ/SYP, existing photos only — category/CODE1 live in **จัดการสินค้า**
- Tabs: **Insight** (default) · ประวัติซื้อ · ประวัติขาย · การสั่งซื้อ · ต้นทุน (admin, exec)
- Insight / buy / sell match hq-po hist UX, including **HQ / SYP** site toggle (kept when switching tabs)
- **จัดการสินค้า** opens edit + photo upload; L / ล็อต / ใส่รอสั่ง live under การสั่งซื้อ
- Branch labels are **HQ / SYP** (same as hq-po), not Thai long names

## Read

- `GET /parts9/` — search UI
- `GET /parts9/api/search` — products / docs / ICLOW summary. Product filters: `include_skip` (รวมไม่สั่งเพิ่ม, QTYMIN<0; UI default on) and `shop_only` (เฉพาะร้าน = `ICMAS.STATUS = 1`; default on, send `0` to search all products — e.g. `22011604` is STATUS 8)
- `GET /parts9/api/product/{bcode}` — detail + movement + insight + open **รอสั่ง** (`waiting`)
- `GET /parts9/api/history/{bcode}/purchases|sales` — ประวัติซื้อ/ขาย (same payload as hq-po)
- `GET /parts9/api/history/bills/{kind}/{billno}` — รายละเอียดบิล
- Substitutes manage under `/parts9/substitutes`

## Writes (จัดการสินค้า / + สินค้าใหม่ / tab การสั่งซื้อ)

**Branch targeting.** The dialog title shows the branch (`จัดการสินค้า · SYP`). Every edit request (`PUT /products/{bcode}`, `qtymin`, `qtyget`, `waiting`, `PATCH /waiting/{id}`) carries `site` (`hq` / `syp`) in the body and the writer opens that branch's DB (HQ on KSS, SYP on kss-pc). A missing / unknown `site` is refused with `400 bad_site` — there is no default to HQ (that default was the bug: an SYP edit was saved to HQ). ICLOW ids are per-branch, so `PATCH /waiting/{id}` needs the same `site`. `GET /product/{bcode}?site=` returns that branch's open `waiting` row. **What goes where.** ที่เก็บ (`LOCATION1`), L (`QTYMIN`), `QTYGET` and the รอสั่ง row follow the selected branch. All other จัดการสินค้า fields (ชื่อ / ยี่ห้อ / รุ่น / เบอร์ / ราคา / หมายเหตุ / ทุน) are central product data: the dialog loads them from HQ and `PUT /products/{bcode}` sends only the fields that were edited; the server writes them to HQ even when SYP is selected (location is written to `site`). If one of the writes succeeds and another fails the response is `400` with `partial: true`, `saved` and `failed` lists and a message naming both, which the UI shows in an alert. Not per branch (shared by BCODE): เบอร์เพิ่มเติม (Supabase `catalog.product_extra_numbers`) and photos. Every explorer ICMAS update logs `site / bcode / actor / fields`. To check data saved to the wrong branch before the fix, run `python scripts/audit_parts9_site_edits.py <BCODE ...>` (read-only HQ vs SYP comparison).

| Action | Route | Backend | Flag |
|--------|-------|---------|------|
| Create ICMAS | `POST /parts9/api/products` | `hq_receive.icmas_create.create_product` | `HQ_RECEIVE_PIMAS_WRITE_ENABLED` |
| Update master | `PUT /parts9/api/products/{bcode}` | `update_product` | same |
| Edit L | `POST /parts9/api/products/{bcode}/qtymin` | `hq_po.update_qtymin(site=)` | `HQ_PO_ICLOW_STAMP_ENABLED` |
| Edit QTYGET | `POST /parts9/api/products/{bcode}/qtyget` | Explorer writer | stamp |
| Put in รอสั่ง | `POST /parts9/api/products/{bcode}/waiting` | `force_insert_waiting_iclow` → ICLOW `ORDERED='N'` | stamp |
| Edit waiting qty | `PATCH /parts9/api/waiting/{iclow_id}` | ICLOW.QTY (รอสั่ง only) | stamp |
| Upload / delete photos | `POST` / `DELETE .../images` | LINE image helpers (Supabase `pictures`) | Supabase creds |
| Delete wrong BCODE | `DELETE /parts9/api/products/{bcode}` (+ `GET .../delete-check`) | Explorer writer: HQ+SYP ICMAS | `HQ_RECEIVE_PIMAS_WRITE_ENABLED` + `GRANT DELETE` (admin only) |

**ลบรหัสสินค้าที่สร้างผิด** (admin `access_group` only, not exec): จัดการสินค้า shows **ลบรหัสสินค้า**. The API probes HQ and SYP first — `QTYOH2` must be 0 and there must be no rows in `SIDET` / `PIDET` / `PODET` / `ICLOW` on either site. On success it deletes ICMAS on every site that has the code and best-effort clears Supabase extra numbers, photos, and substitute membership. Run `scripts/sql/grant_parts9_explorer_delete.sql` on KSS and kss-pc before first use.

**จัดการสินค้า form** (compact, 2 columns): ยี่ห้อ|รุ่น, เบอร์แท้|เบอร์โรงงาน, ทุน|ราคาขาย 1, ราคาขาย 2|ราคาขาย 3. Extras keep ราคาขาย 4–5:

- **รหัสคุม + ขนาด** — `ICMAS.CODE1` select; the size inputs under it follow the code (`SIZE_LABELS`: C ใน/นอก/หนา → `SIZE1–3`, O ใน/หนา → `SIZE1–2`). A slot the code does not name but that already holds data is shown as `SIZEn (ข้อมูลเดิม)`. Edit sends only changed sizes (`""` clears); copy carries them over. Max 5 characters per slot, longer is refused. Same form on hq-receive. O-ring search (text and รหัส+ขนาด) reads thickness from `SIZE2`, or `SIZE3` when `SIZE2` is blank/`0`; stored data is unchanged.
- **ราคาอื่น** — `ICMAS.PRICE2..PRICE5` (slot order kept). PRICE2–PRICE3 sit on the main form; PRICE4–PRICE5 stay in ข้อมูลเพิ่มเติม. Empty extra slots send `null` → column set `NULL`. Absent keys are never touched. Cost (`COSTLAST/COSTNET`) is only written when `cost` is sent.
- **หมายเหตุ** — `ICMAS.REMARKS` (ntext). Loaded via `remarks_text` in `GET /api/product/{bcode}`; the UI sends `remarks` only when edited.
- **เบอร์เพิ่มเติม** — untyped extra part numbers in Supabase `catalog.product_extra_numbers` (migration `20261202090000`), sent as `extra_numbers: [...]` on `PUT`. Duplicates (case/dash/space-insensitive) within one BCODE, or equal to its PCODE/MCODE, are rejected. Search matches them like PCODE/MCODE. Search degrades to normal behaviour when Supabase is unreachable.

**สร้างสินค้าใหม่ — หมวด + รหัสอัตโนมัติ** (`src/parts9_explorer/bcode.py`)

- Existing numbering: BCODE = 8 digits = 2-digit category (`ICMAS.MAIN` = `dbo.ICMAIN.MAIN`) + 6-digit running number. New code = highest number in the category + 1, looking at **HQ and SYP** `ICMAS` (a stray code >10 000 above the rest is ignored, e.g. `24240000`).
- Form: required `หมวดสินค้า` select (`GET /parts9/api/categories`, from `ICMAIN`) above a read-only `รหัสสินค้า`. Copy-from-product defaults the category to the source's first 2 digits and it can be changed. On success the generated code is shown. `POST /api/products` takes `category`; a client `bcode` is ignored.
- Backend: the code is allocated inside the HQ insert transaction under `sp_getapplock` (serialises concurrent creators), then re-checked in HQ and SYP; if SYP cannot be read the create is refused. Existing codes are never edited. `productFormHtml(px)` is prefix-based so purchase / receive pages can mount it later (`create_product(..., allocate_bcode=...)` is opt-in; hq-receive keeps manual codes).

**ใส่รอสั่งซื้อ** inserts a waiting ICLOW row immediately (even if on-hand is still above L). It does **not** stamp `ORDERED='Y'` — confirming an order stays on hq-po. If an unreceived ICLOW row already exists, the API returns `409 already_open` with `iclow_id`.

Default waiting qty: body `qty` → else `QTYGET` if set (> 0) → else `max(L − QTYOH2, 1)` → else `1`.

## Auth

Same LINE / Tailscale cookie as the rest of Explorer. Writes use the same `_require` gate.
