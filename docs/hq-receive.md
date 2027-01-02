# HQ vendor goods receive (`kcw-hq-receive`)

Standalone **HQ-only** app on port **8795**, sibling to `kcw-hq-po` (`:8793`).

Three services share one process (`app/hq_receive_app.py`):

| Service | LINE command | Path | Who / where |
|---|---|---|---|
| 1. รับของจากขนส่ง | `รับของจากขนส่ง` | `/hq-transport/` | Mobile staff, at the dock. Standalone — no vendor/PO matching, no KSS write, no goods-entry queue. |
| 2. รับสินค้าเข้า | `รับสินค้า` / `รับเข้า` | `/hq-receive/` | Desktop. PO-aware draft → `PIMAS`/`PIDET` + `ICLOW` + `ICMAS.QTYOH2`. Calc engine (reverse/forward, same-SKU free, exact rounding), DO → Tax Invoice matching, unified รอจัดการ queue. |
| 3. จัดเก็บสินค้า | `จัดเก็บสินค้า` | `/hq-putaway/` | Mobile. Auto-pulls confirmed receipts from Service 2, shows `LOCATION1` + photo, partial/batch storing by BCODE/search (scan optional). Never bumps stock. |

Service 1 is fully independent. Services 2 + 3 are connected automatically: Service 3 reads confirmed `receipts/lines` written by Service 2, so putaway needs no separate data entry. Section numbers follow v0.4.

## Operator flow (Service 2)

1. Choose a vendor that still has ค้างรับ (`ICLOW` `ORDERED='Y'`, not received). Some AP codes share a PO pool via `hq_receive.vendor_po_groups` (e.g. `7SCL` / `7SCL5`, VAT / non-VAT twins like `KCY` / `7KCY`, or same-salesperson codes `7BIM` / `7LK` / `LK`): open-PO lookup expands to the group, but the bill still posts to the selected `vendor_acctno`. See `docs/hq-receive-vendor-po-vat-pairs.md` for the leading-`7` seed and review list.
2. Select one or more open **PO** for that vendor (or PO-group siblings) (1 bill ↔ 1 PO, multi-PO, partial PO, out-of-PO all supported). Each PO lists its products (code, name, model, brand, เบอร์แท้ / เบอร์โรงงาน, photo). When a PO’s ICLOW vendor differs from the bill vendor, the UI labels **PO จาก** that code.
3. **ดึงรายการจาก PO ที่เลือก** — draft lines come from open ICLOW for those POs, with the PO cost shown only as a hint in the ราคา/หน่วย box (the bill price is keyed). Search also matches `PCODE` (เบอร์แท้). `GET /api/scan?bcode=` does product-first lookup.
4. Check / type `bill_qty`, `received_qty` and the bill's **ราคา/หน่วย** (or the line **รวม** — either direction), plus the line **ส่วนลด** (฿ or %). When the product has PARTS9 pack units (`UI1`/`UI2`/`MTP2`, e.g. หน่วย and ลัง where 1 ลัง = 10 หน่วย), pick the unit on the draft row — qty and bill price stay in that unit; stock and **ทุน/หน่วย** convert to the primary unit automatically (`qty × MTP`). Prices are keyed exactly as printed on the vendor bill (inc-VAT / ex-VAT / Non-VAT per the header); the page shows ทุน/หน่วย (primary) after discount and VAT removal. **แก้ไข** on a draft line updates HQ `ICMAS` identity fields in place; **ไม่รับ** drops a line so it stays ค้างรับ; shortfall uses **รอของตามมา** / **ทำใบลดหนี้**; overage/wrong-item go to รอจัดการ; `ถอดยอดค้าง` via `po_close_remaining` keeps the remainder open instead of stamping `RECEIVED`. Same-SKU `free_qty` is supported by the API (not yet on this page).
5. Optional: **สร้างสินค้าใหม่** inserts a HQ `ICMAS` row (manual BCODE, including ที่เก็บ / รหัสคุม / ราคา / ค่า) and adds it to the draft.
6. Optional: AI bill photo fills header fields only (bill no / date / discount) — it does not match product lines.
7. Header: **ประเภทเอกสาร** (`tax_invoice` ใบกำกับภาษี / `delivery_note` ใบส่งของ รอใบกำกับ / `non_vat` Non-VAT) and **ราคาตามบิล** (`inclusive` รวม VAT / `exclusive` ไม่รวม VAT; Non-VAT forces `non_vat`). The last VAT format used with a vendor is remembered in `vendor_prefs.default_vat_mode` (saved on a successful confirm). Dates show as DD/MM/YYYY; the receiver is the signed-in user (read-only). Totals come from `src/hq_receive/calc.py` through `POST /api/calc` — the same engine that saves and posts — so the page, the draft and PIMAS agree.
   - **สรุปยอด**: ส่วนลดท้ายบิล (% or baht, in the bill's own basis), ยอดสินค้า, ส่วนลด, มูลค่าก่อน VAT, ภาษี, ยอดสุทธิ (also shown at the top). Example (ชลิต): 765 inc-VAT less 10% → ก่อน VAT 643.46 + VAT 45.04 = 688.50.
   - **ยอดสุทธิตามบิลบริษัท** must be keyed and equal the computed net before **ยืนยันรับเข้า** is allowed (server also refuses with `bill_net_mismatch`). A difference of at most 1.00 can be absorbed with **ปรับเศษสตางค์ตามบิล** (stored in `receipts.net_adjust`; lands in VAT for ex-VAT bills, base+VAT for inc-VAT, base for Non-VAT).
8. **บันทึกร่าง** (resume any time) then **ยืนยันรับเข้า** — confirm atomically claims the draft (`confirming` state), guards duplicate vendor bills, and reconciles KSS crashes instead of double-posting.
9. After a successful confirm the **ไปพิมพ์บาร์โค้ด** button appears. Print / reprint barcode stickers (TSPL `.prn`) from confirmed lines or history. Per-product size (`small`/`large`/`none`) lives in `sticker_prefs`; `none` skips printing and routes to รอเก็บ. Sticker qty strictly follows `received_qty` (+ free, counted once) — 0 prints 0.
10. Tag the crew: requisitions, absence/vacation, and transfers never bump putaway (Service 3) — putaway only moves sellable received stock.
11. **จัดเก็บสินค้า** (Service 3): mobile lists confirmed receipts by stage (รอพิมพ์ / รอเก็บ / เก็บบางส่วน / เสร็จแล้ว), shows Location + photo, stores by BCODE/search (scan optional), batch or partial confirm, records storer/qty/time, caps at sellable qty, and can capture a missing product photo into the existing `pictures/product/` bucket (skippable, never blocks).

The operator must confirm before PARTS9 writes.

## Business rules

See also `src/hq_receive/rules.py` (`RULES_SUMMARY`) and `src/hq_receive/calc.py` for money math.

| Rule | Behavior |
|---|---|
| Confirm required | No PARTS9 write without operator confirm (atomic claim, draft → confirming → confirmed) |
| Partial receive | **Any** `received < open` reduces `ICLOW.QTY` and leaves remainder ค้างรับ — including `bill == received < open` (e.g. PO 10 / Bill 8 / Goods 8 leaves 2 open). Only stamp `RECEIVED='Y'` when open is fully covered or `po_close_remaining` was checked. |
| Full / credit-note close | Stamps `ICLOW.RECEIVED='Y'` |
| Bill qty ≠ received | Operator must choose **ทำใบลดหนี้** / **รอของตามมา** / **เปลี่ยนสินค้า** (the last holds the line) |
| Credit-note path | PI posts **bill qty**; CN posts shortfall (negative); stock nets to received qty |
| Wait-rest path | PI posts **received qty** only (keeps PIDET/BI exact); unpaid remainder is AP-provisional in overlay follow-ups |
| Default cost | `COSTLAST` else `COSTNET`; typed override or reverse from line total |
| New product | `POST /api/products` inserts HQ ICMAS incl. LOCATION1 / CODE1 / PRICE1 / cost (needs write flag) |
| Edit product | `PUT /api/products/{bcode}` updates name / brand / model / numbers / location / code1 / price / cost |
| Same-SKU free | `bill + free` blended unit cost (`1661.75/1.07/24 = 64.7099` for 23+1); free adds stock but never AP debt and never consumes PO |
| Same-SKU free (diff SKU) | Separate product line; cost-allocation method is accounting-confirmed (currently cost 0 for the free SKU) |
| Rounding | Header base/VAT/net come from the document total in the bill's basis (inc-VAT: base = round(net/1.07), VAT = net − base); `rounding_adj` (e.g. −0.01 on 7TYI) is stored separately from discount. Keyed bill net (`receipts.bill_net`) must equal the posted net, else confirm is refused. |
| CN / claim numbering | Internal `KCCN`/`7KCCN`, `KCWN`/`7KCWN`, `KCDN`/`7KCDN` allocated as temp `PIMAS.BILLNO` and stamped into `PIMAS.REMARKS` (same pattern as purchase `KBN`). Filling the vendor CN renames **only** `BILLNO` (+ `PIDET.BILLNO`); overlay keeps the internal id in `cn_billno` / `wn_billno` / `dn_billno`. **`NOTENO`/`NOTEDATE` stay unused** (pay-notes). |
| Hold lines | Skipped on confirm (not written to PIMAS) and produce 0 stickers |
| Mismatch lines | Block confirm unless held (or future `force_ok`) |
| Cost tolerance | Default ±2% (`HQ_RECEIVE_COST_TOLERANCE_PCT`) |
| Qty tolerance | Default ~0 (`HQ_RECEIVE_QTY_TOLERANCE`) |
| Total tolerance | Default 1 baht (`HQ_RECEIVE_TOTAL_TOLERANCE`) |
| Write flag | `HQ_RECEIVE_PIMAS_WRITE_ENABLED` (software default false; enable on HQ after grants). `HQ_RECEIVE_REQUIRE_SUPABASE=true` fails loudly instead of RAM fallback. |
| Stickers | From **received qty** (+free once, quarantine excluded) on confirmed lines / history reprint; 0 → 0 |
| Site | HQ `KSS` only — never SYP |
| Unlock + amend | History → bill detail → **ปลดล็อกแก้ไข** (LINE `admin`/`exec` only) sets overlay status `editing` (PARTS9 unchanged). Staff then **ทำรายการต่อ** and save = `POST /api/receipts/{id}/amend` (reason required; defaults from unlock reason). PIMAS/PIDET updated in place (same bill; trunc vendor `BILLNO` may be renamed), **stock and cost move by the difference only**. **ล็อกกลับ** abandons unlock without PARTS9 writes. See *Amend confirmed bill* below. |
| Legacy adopt | Admin/exec History panel **ดึงบิลจาก PARTS9**: `GET /api/legacy-bills?kind=purchase\|claim\|return\|all` + `POST /api/legacy-bills/adopt` imports **one selected** Kacc9 bill. Purchase → overlay `confirmed` (unlock → amend). Claim (`KCWN`/`KWCN`, `BILLTYPE=2`/`BOOKNO=3`) or return (`KCCN`, `BOOKNO=5`) → overlay claim / credit_note only — **keeps PARTS9 bill nos + source PO**, no stock/AP/tax rewrite, duplicate-guarded. Source purchase must already be in overlay. |
| Free / discounted extra | Each bill row has **+ แถม/ราคาพิเศษ**: adds the same item as a second line, qty 1 at price 0, both editable (10 @ x + 1 @ 0, or 5 @ x + 1 at half price). The extra line is not linked to a PO, adds stock, and never sets the product cost: with several lines of one item the highest unit cost stamps `ICMAS`. |
| Return after confirm | History → bill detail → **คืน / เคลม** → **คืน**: pick lines/qty + reason; creates a new `KCCN`/`7KCCN` referencing the original BN (bill unchanged), cuts `QTYOH2`, and surfaces VAT docs in **รอจัดการ**. The price is the purchase-line cost before VAT (× MTP for pack lines) and cannot be edited; a bill keyed at a blended buy-with-free cost credits at that blended cost. Free (0-price) lines can be returned together with a paid line; a free-only selection is refused because there is nothing to credit. While the CN is unpaid and has no vendor CN number, admin/exec can cancel it from **รอจัดการ** or from the bill's return history. Optional **เปิดยอดค้างรับ PO** (default off). Multiple returns per BN are allowed; qty cannot exceed received − returned − claimed. |
| Claim after confirm | Same dialog → **เคลม**: posts `KCWN`/`7KCWN` (`BILLTYPE=2`, `BOOKNO=3`, header amounts 0, `PIDET.PRICE` from overlay purchase cost), opens a claim in **รอจัดการ → รอรับเคลม**. **รับของเคลม** posts `KCDN` (`BOOKNO=6`) / `7KCDN` (`BOOKNO=3`) (`BILLTYPE=3`, zero AP, same SKU, same unit cost) and creates a confirmed overlay receipt (`doc_type=claim_receive`) for **that round's qty** so barcode print + putaway reuse the normal HQ queues (print/reprint never re-posts stock or claim outstanding). Pre-feature receives (no `receipt_id`) get an overlay on demand via **พิมพ์บาร์โค้ด** / `POST …/ensure-barcode` (no stock/claim re-post). Staff then fill the vendor DN in **รอจัดการ → รอเลข DN** (or History): renames PARTS9 `BILLNO` only, keeps internal id in `REMARKS`, never writes `NOTENO`. Apply `20261216100000_hq_receive_claims.sql` before enabling. |
| Claim → credit note | Open claim → **เปลี่ยนเป็นคืนสินค้า** when the vendor issues ใบลดหนี้ instead of replacement. Posts `KCCN`/`7KCCN` priced from the purchase line, keeps the existing `KCWN` stock-out, and writes PIDET qty `0` so `QTYOH2` is not cut again. Overlay `claim_lines.qty_credited` closes the remaining claim qty. VAT docs wait in **รอจัดการ**. Apply `20261223160000_hq_receive_claim_credit.sql` first. |
| Return → claim | Mistaken goods return → **เปลี่ยนเป็นเคลม** while the CN is unpaid, not on a pay note, and the vendor CN number is blank. Soft-cancels the `KCCN`/`7KCCN` (QTYOH2 trigger restores the return cut, AP credit removed) and posts `KCWN`/`7KCWN` for the same lines, so on-hand stays put. Refused for shortfall CNs, claim-settlement CNs (PIDET qty 0), and returns that reopened a fully received PO line. |

## API

### `/hq-receive` (`app/routers/hq_receive.py`)

- `GET /` UI (tabs: **คีย์สินค้า / รอจัดการ / ใบลดหนี้ / บาร์โค้ด / ผิดปกติ / ประวัติ**, plus top status bar รอพิมพ์ / รอเก็บ / เก็บบางส่วน / เสร็จแล้ว)
- `GET /api/meta`
- `GET /api/vendors?q=`
- `GET /api/open-pos?acctno=`
- `GET /api/open-lines?acctno=&po=PO1,PO2`
- `GET /api/scan?bcode=` — product-first lookup (identity + open PO lines)
- `POST /api/po/close {iclow_ids[], reason}` — manual PO close (`ICLOW.CANCELED='Y'` + `po_line_ledger` audit, Stock/AP untouched)
- `GET|PUT /api/vendors/{acctno}/pref` — remember `vat_mode` + credit days per vendor
- `GET /api/stickers/prefs` · `GET|PUT /api/products/{bcode}/sticker-pref {small|large|none}`
- `POST /api/products` · `PUT /api/products/{bcode}`
- `POST /api/invoices/extract` (multipart image; header assist)
- `POST /api/invoices/{id}/match` (legacy; UI no longer drives the main flow)
- `GET /api/discrepancies`
- `GET /api/queue` + `POST /api/queue/{id}/resolve` — unified รอจัดการ queue
- `GET /api/docs/open-do` + `GET|POST /api/tax-invoices` — DO → Tax Invoice matching (N:1, 1:N, variance → รอจัดการ, zero double stock/AP)
- `GET /api/credit-notes?status=awaiting_vendor_doc|completed|&kind=shortfall|return|` — unified ใบลดหนี้ list (intake shortfall + post-confirm return)
- `GET /api/credit-notes/{id}` — lazy CN detail for รอจัดการ (read-only)
- `GET /print/credit-note/{id}` — KCCN/7KCCN print HTML (CNTAD-like, creditor side; no bill/status/stock/AP side effects)
- `POST /api/credit-notes/{id}/vendor-doc` — first fill of the vendor CN number/date (refused once filled)
- `POST /api/credit-notes/{id}/vendor-doc/edit` — any signed-in user; corrects a filled number/date (`vendor_cn_no`, `vendor_cn_date` blank = keep, `reason` optional)
- `POST /api/credit-notes/{id}/claim` — mistaken return → claim (`reason` optional, defaults to the return reason). Cancels the unpaid `KCCN`/`7KCCN` and posts `KCWN`/`7KCWN`.
- `GET /api/claims?status=open|partial|closed|` — open claims (default `open` includes partial)
- `GET /api/claims/{id}` · `POST /api/claims/{id}/receive` — mark replacement received (`lines[{line_no,qty}]`, same SKU → `KCDN`/`7KCDN`)
- `POST /api/claims/{id}/credit-note` — settle open claim qty with `KCCN`/`7KCCN` (`lines[{line_no,qty}]`, `reason`); does not cut stock again. Apply `docs/sql/hq_receive_claim_credit.sql` first.
- `POST /api/claims/{id}/vendor-dn` — fill vendor DN (`dn_billno`, `vendor_dn_no`, `vendor_dn_date`); renames PARTS9 `BILLNO` only, keeps internal id in `REMARKS`
- `POST /api/calc` — live totals/line cost preview (same engine as save/confirm; body = receipt body with `bill_price` / `line_total` + `entry_mode`, `line_discount_*`, `header_discount_*`, `bill_net`, `accept_rounding`)
- `POST|PUT|GET /api/receipts[/{id}]` (body now accepts `doc_type`, `vat_mode`, `calc_mode`, `free_qty`, `entry_total_*`, `line_discount_*`, `quarantine_qty`, `po_close_remaining`)
- `POST /api/receipts/{id}/confirm` (idempotent claim + duplicate vendor-bill guard; refuses status `editing` with `use_amend`)
- `POST /api/receipts/{id}/unlock` — admin/exec only; `confirmed → editing` (`reason` optional but recommended)
- `POST /api/receipts/{id}/vendor-billno` — any signed-in user; corrects the vendor bill number and/or vendor bill date (`vendor_billno`, `vendor_bill_date` optional keep, `reason` optional) of a `confirmed` / `editing` bill
- `POST /api/receipts/{id}/lock` — admin/exec only; abandon unlock `editing → confirmed` (no PARTS9 write)
- `GET /api/legacy-bills?q=&acctno=&kind=purchase|claim|return|all` · `POST /api/legacy-bills/adopt {pimas_billno}` — admin/exec import one selected Kacc9 purchase / claim / return into overlay (claim/return: no stock/AP rewrite)
- `POST /api/receipts/{id}/amend` — edit an **unlocked** (`editing`) bill (body = receipt body + `reason`); detail returns `can_unlock` / `can_resume_edit` / `can_lock` / `amendments`
- `POST /api/receipts/{id}/return` — post-confirm goods return (`lines[{line_no,qty}]`, `reason`, `reopen_po` default false). The amount always comes from the purchase line; a `cost` that differs from it is refused (`return_price_locked`). Detail also returns `returns`, `claims`, `can_return` / `can_claim`, per-line `returned_qty` / `claimed_qty` / `claim_open_qty` / `returnable_qty`
- `POST /api/receipts/{id}/claim` — post-confirm warranty claim (`lines[{line_no,qty}]`, `reason`) → `KCWN`/`7KCWN` + overlay `hq_receive.claims`
- `POST /api/receipts/{id}/putaway/undo` — `{line_nos, reason}`: undo the stored qty of those lines (soft, audited) so the bill can be amended; putaway logs only
- `GET /api/history` (alias `/api/receipts/history`)
- `GET /api/stickers/config`
- `POST /api/stickers/preview`
- `POST /api/stickers/print` (`action=download|print`)
- `GET /api/stickers/jobs?receipt_id=`

### `/hq-transport` (Service 1)

- `GET /` UI (mobile)
- Flow: กรอกจำนวนที่รับ (ช่องเดียว; การแยกหน่วยพักไว้) → ถ่ายรูป/เลือกรูป (หลายรูป, ลบก่อนบันทึกได้, สูงสุด 100 รูป) → บันทึกรับของ. The round is created **only** when the save succeeds with >= 1 photo.
- `POST /api/rounds` (multipart: `client_token`, `box_count` = จำนวนที่รับ, `note`, `files[]`) — uploads photos, then creates the round (`status=received`, receiver/branch/time from auth). `client_token` makes retries idempotent (same token → same `round_id`, no duplicate); on failure nothing is left behind and the client retries with the same photos. `round_id` is kept for future Service 2 linkage. The API still accepts `quantities` JSON, but the UI does not split units.
- `GET /api/rounds?search=` — history (time, จำนวนที่รับ, receiver, note, `photo_count`)
- `GET /api/rounds/{id}` — round detail + signed photo URLs + `events` (edit history)
- `PATCH /api/rounds/{id} {box_count? or quantities?, note?}` — edit the single จำนวนที่รับ; change recorded in `transport_round_events`
- `POST /api/rounds/{id}/photos` (multipart `files[]`) — add photos to a saved round
- `POST /api/rounds/{id}/cancel {reason?}` — cancel (status `cancelled`, kept in history; no further edits)
- Photos live in private bucket `hq-receive-proofs` as AP evidence

### `/hq-putaway` (Service 3)

- `GET /` UI (mobile, shows รอพิมพ์ / รอเก็บ / เก็บบางส่วน / เสร็จแล้ว rollup)
- `GET /api/queue` — receipts by stage with `storable_qty` / `stored_qty`
- `GET /api/receipts/{id}` — lines with `location1`, photo, `remaining_qty`
- `POST /api/receipts/{id}/store {line_no, qty_stored, location1}` and `POST /api/receipts/{id}/store-batch {items[]}`
- `POST /api/products/{bcode}/photo` — capture photo into existing `pictures/product/` bucket (skippable)

## Data (`hq_receive` schema)

- `receipts` / `lines` — drafts and confirmed GR (`bill_qty`, `free_qty`, `received_qty`, `variance_action`, `entry_total_*`, `unit_cost_4dp`, `quarantine_qty`, `po_close_remaining`, `doc_type`, `vat_mode`, `calc_mode`, `rounding_adj`, `bill_net`, `net_adjust`, `confirming` state; migration `20261208090000_hq_receive_bill_net.sql`)
- `receipt_amendments` — audit of every amend (who / when / reason, before + after header & lines, stock/cost changes, PIMAS result); migration `20261211090000_hq_receipt_amendments.sql` (apply **before** enabling amend; live amend refuses with `migration_missing` otherwise)
- `credit_notes` — overlay for KCCN / 7KCCN created from receive or post-confirm return (`kind` = `shortfall` \| `return`, optional `reason`); tracks VAT docs awaiting vendor number; many returns per source BN allowed (one active shortfall CN). Apply `20261213090000_hq_receive_goods_return.sql` (or `docs/sql/hq_receive_goods_return.sql`) **before** return/shortfall CN writes — without `kind`/`reason` the overlay insert fails and รอจัดการ view/print rows never appear.
- `claims` / `claim_lines` — warranty claim overlay (`KCWN` out → open/partial/closed; `KCDN` receive updates `qty_received`). Zero-AP stock only; unit cost copied from purchase overlay lines. Apply `20261216100000_hq_receive_claims.sql` (or `docs/sql/hq_receive_claims.sql`) **before** claim writes.
- `invoice_extractions` / `invoice_extraction_lines` — AI bill parse
- `discrepancies` — qty/cost/unknown-product follow-ups
- `barcode_print_jobs` — sticker print/download history
- `po_line_ledger` — ordered original qty preserved + manual-close audit
- `vendor_prefs` / `sticker_prefs` / `vendor_po_groups` (explicit shared-PO AP codes; bill still posts to selected vendor)
- `tax_invoice_docs` / `tax_invoice_allocations` — DO → Tax Invoice (N:1, 1:N), variance → รอจัดการ, never double stock/AP
- `follow_ups` — unified รอจัดการ queue
- `putaway_logs` — partial/batch storing audit (never writes KSS); undone rows keep `undone_at` / `undone_by` / `undo_reason` and are skipped by every reader (migration `20261212090000_hq_putaway_undo.sql`, apply **before** deploying the code)
- `transport_rounds` / `transport_round_photos` / `transport_round_events` — Service 1 standalone rounds, photo metadata (blob in `hq-receive-proofs`) and edit/cancel history (migrations `20261207100000_hq_transport_receive_flow.sql`, `20261210090000_hq_transport_multi_unit.sql` — `quantities` jsonb; legacy `box_count` rows read as กล่อง, `box_count` mirrors the กล่อง quantity)

Migrations:

- `20261107120000_hq_receive_schema.sql`
- `20261107120100_hq_receive_grants.sql`
- `20261107123000_hq_receive_ai_stickers.sql`
- `20261109010000_hq_receive_credit_notes.sql`
- `20261203010000_hq_receive_v04.sql` (v0.4 tables + columns)
- `20261211090000_hq_receipt_amendments.sql` (amend audit table)
- `20261212090000_hq_putaway_undo.sql` (undo putaway columns)
- `20261213090000_hq_receive_goods_return.sql` (`credit_notes.kind` / `reason` + shortfall unique index)
- `20261216100000_hq_receive_claims.sql` (`claims` / `claim_lines` for KCWN→KCDN)
- `20261211120000_hq_receive_unlock_editing.sql` (`unlocked_at` / `unlocked_by` / `unlock_reason` on receipts)
- `20261212130000_hq_receive_status_editing.sql` (add `editing` to `hq_receive_receipts_status_check` — required for unlock)

Until migrations are applied, the service keeps drafts / extractions / jobs in process memory. Set `HQ_RECEIVE_REQUIRE_SUPABASE=true` in production to fail loudly instead.

## PARTS9 write

**Delivery note (รอใบกำกับ):** confirm posts a **GR** stock bill (`JOURMODE=2`, `ISVAT=N`, no claimable VAT); matching a tax invoice later posts **`JOURMODE=0`** documentary lines (no second stock bump). Contract: [`docs/hq-receive-gr-jm0.md`](hq-receive-gr-jm0.md).

When the flag is on, `writers/receive_pimas.py`:

1. Inserts `PIMAS` + `PIDET` with **`PIMAS.BILLNO` = truncated supplier invoice** (right-13 / keep the end, same as native Kacc9). `PIMAS.NOTENO` / `NOTEDATE` stay null for pay-notes. HQ PO → `PO`, creditor → `PIMAS.ACCTNO` and `PIDET.ACCTNO`. Header writes `JOURMODE` (`1` VAT / `2` Non-VAT or delivery-note GR), `BOOKNO` (`1` credit / `2` cash), `PIMAS.VAT` (`7.0` / `0.0`), `TAXIC`, `SALE`/`RE` = operator.
2. Allocates the next KCW-only `KBN…` id into Supabase (`receipts.kcw_billno`, e.g. `KBN691200001`); stores full supplier invoice in `receipts.vendor_billno` and the PARTS9 key in `receipts.pimas_billno` (= truncated invoice). The same `KBN…` is stamped at the start of **`PIMAS.REMARKS`** as `KBN691200001 12/12/69` (Buddhist `dd/mm/yy`), or `KBN691200001##<TAX ID>` on VAT bills ([tax identity](hq-receive-tax-identity.md)), so Kacc9 can reverse-link when trunc `BILLNO` is ambiguous. Legacy overlay rows may still show `BN…` in `kcw_billno`. Sequence is Supabase/`kcw_billno` under the `KBN` prefix — not PARTS9 `BILLNO` (vendor invoices may also start with `BN`). Amend keeps the same KBN and rewrites `REMARKS` with the updated receive date.
3. Bumps `ICMAS.QTYOH2` by **stock qty** (received, incl. same-SKU free once), stamps last-purchase costs like native Kacc9 (`COSTLAST` = blended primary-unit cost; `COSTNET` = ทุนสุทธิ = `COSTLAST × 1.07` on VAT bills; `COSTSET1` = ราคาตั้ง from keyed `bill_price` in the bill's own basis — inc-VAT when inclusive — before free/discount blend, else `COSTNET` / `COSTLAST`; `DATELAST` = receive date), and sets `ICMAS.VENDOR` to the bill's creditor (`APMAS` acctno). A backdated bill leaves `ICMAS.VENDOR` alone, with a warning, when a later-dated stock purchase exists, or when the product is no longer on the creditor of the purchase before it (PARTS9 logs no creditor edits, so this is read as a deliberate change). Product **มีภาษี** (`ICMAS.ISVAT`) follows this bill when it is the latest stock purchase: VAT `tax_invoice` → `Y`, `non_vat` → `N`. A `delivery_note` GR leaves `ICMAS.ISVAT` unchanged; matching the tax invoice (`JOURMODE=0`) sets `Y` only if no later stock purchase superseded that GR. HQ→SYP master sync copies `ISVAT`. Does **not** auto-change sell prices (`PRICE1`…)
4. For each ICLOW: `received < open` → reduce `ICLOW.QTY` (keep remainder as ค้างรับ, including `bill == received < open` and any partial without an explicit close); `received >= open` or `po_close_remaining` → stamp `RECEIVED='Y'`, `RCVDNO` = PARTS9 `BILLNO`
5. If shortfall lines chose **ทำใบลดหนี้**, same transaction inserts `KCCN` / `7KCCN` (`BILLTYPE=2`, `BOOKNO=5`) with negative qty linked via `PO` = PARTS9 `BILLNO`, stamps the internal CN id into `PIMAS.REMARKS`, leaves `NOTENO` null, then records `hq_receive.credit_notes` (VAT stays `awaiting_vendor_doc` until the vendor CN number is filled — that step renames **only** `BILLNO`/`PIDET.BILLNO` to the truncated vendor CN and keeps the internal id in `REMARKS`; it does **not** write `NOTENO`)

Backfill existing overlay-linked purchase bills (remarks only): [`scripts/stamp_kbn_into_pimas_remarks.py`](../scripts/stamp_kbn_into_pimas_remarks.py) — dry-run by default, `--apply` to write. Skips already-stamped rows; reports conflicts when `REMARKS` already starts with a different `KBN`/`BN`.

Catch-up ICMAS `COSTNET` / `DATELAST` for hq-receive bills that only stamped `COSTLAST` (pre-#737): [`scripts/remediate_hq_receive_icmas_costs.py`](../scripts/remediate_hq_receive_icmas_costs.py) — dry-run by default; `--apply --backup-dir DIR` writes a before CSV, re-checks each ICMAS row under lock, then updates `COSTNET`+`DATELAST` only when `COSTLAST` still matches the latest KBN/BN purchase unit (skips newer bills / manual cost edits / already-fixed rows). `COSTSET1` is listed separately for review and is never written by `--apply`. Overlay has no `bill_price` column — the script derives keyed unit from `entry_total_*` + discount for COSTSET1 review. Confirm/amend also derive that unit for `PIDET.PRICE` / `COSTSET1` when `bill_price` is absent.

Backfill return/claim internal ids into `REMARKS`: [`scripts/stamp_return_claim_remarks.py`](../scripts/stamp_return_claim_remarks.py) — dry-run by default, `--apply` to write. Reports legacy `NOTENO` vendor stamps; optional `--migrate-noteno` renames `BILLNO`←`NOTENO` and clears `NOTENO`.

### Soft unlock + amend confirmed bill

Only LINE `access_group` **admin** or **exec** may unlock (LAN/Tailscale synthetic users cannot). Unlock is overlay-only: status `editing`, keep `pimas_billno` / `kcw_billno` / `confirmed_at`. Confirm refuses `editing` (`use_amend`) so there is never a second PIMAS INSERT.

Legacy parity: editing a posted PI changes the **same** `PIMAS`/`PIDET` bill and the stock/cost difference — it never posts a second bill. `writers/receive_amend.py` does this in one MSSQL transaction:

1. Admin/exec `confirmed → editing` unlock; staff key-in; save claims `editing → confirming` (blocks double-submit), audit row written first, then the receipt/lines patched (`line_no` preserved so putaway logs and print jobs stay linked). Success returns to `confirmed`.
2. Lock + read `PIMAS`/`PIDET`; refuse if the PARTS9 bill diverged from our record (`pimas_out_of_sync`, `pidet_out_of_sync`).
3. `UPDATE PIMAS` header (dates, VAT/discount/AFTERTAX/DUEAMT/REMARKS — does **not** touch `NOTEDATE`; `NOTENO` only on legacy BN* rows when it still holds the supplier invoice). Creditor may change to any active APMAS (`PIMAS.ACCTNO`/`ACCTNAME` + `PIDET.ACCTNO`); stock, cost and ordered/received ICLOW rows stay unchanged on a vendor-only edit. When the creditor changes, `ICMAS.VENDOR` and the product's รอสั่งซื้อ rows (`ORDERED<>'Y'`) move from the old account to the new one, only while this bill is the latest stock purchase and `ICMAS.VENDOR` still holds the old account; a product pointed at a third account is left alone and reported as a warning. `UPDATE`/`INSERT` `PIDET` by `LINE`; removed lines are soft-canceled (`CANCELED='Y'`, the writer has no DELETE). When the truncated vendor invoice changes on a new-shape bill, `PIMAS`/`PIDET` `BILLNO` is renamed in place (duplicate-checked), `ICLOW.RCVDNO` and child `PIMAS.PO` follow, and overlay `pimas_billno` / `vendor_billno` update with amend audit of old→new. KBN in `REMARKS` / `kcw_billno` stays. Billno-only or vendor-only edits do not move stock, cost, or PO ค้างรับ.
4. `ICMAS.QTYOH2 += new stock − old stock` per product (`stock_insufficient` if it would go negative). `COSTLAST` / `COSTNET` / `COSTSET1` / `DATELAST` are changed only when this bill set the cost and no later-dated purchase of the product exists; otherwise a warning is returned. A cost edit never changes `ICMAS.VENDOR`; a product added by the edit follows the confirm rule. `ICMAS.ISVAT` is restamped from the amended bill only while this bill is still the latest stock purchase (delivery-note GR still waits for the tax invoice).
5. ICLOW: a removed / reduced PO line is reopened as ค้างรับ (`RECEIVED='N'` or `QTY` returned) and a new / increased PO line is consumed; `ICLOW.RCVDDATE` follows a changed receive date.

Creditor corrections made before #816 left `ICMAS.VENDOR` on the old account. [`scripts/remediate_hq_receive_product_vendor.py`](../scripts/remediate_hq_receive_product_vendor.py) applies the same move and guards to an approved CSV (dry-run by default; `--apply --backup-dir` backs up first; `--check-sync` compares SYP). Keep the CSV and backups outside this repo; the 2026-12-28 runs and the remaining review list are archived in the private `hq-receive-proofs` bucket under `remediation/product-vendor/`.

Refused (error code → reason): `not_amendable` (not unlocked), `use_amend` (confirm while editing), `amend_credit_note` (shortfall CN lines — create a new CN instead), `amend_po_duplicate` (same PO line twice), `iclow_conflict` (PO line closed by another bill or canceled), `amend_tax_matched` (tax-invoice allocated), `amend_putaway` (a stored line is removed, swapped to another bcode or reduced below its stored qty — the error lists `putaway_lines`; the edit page offers **ยกเลิกการจัดเก็บ** for them, then saves again; the corrected line is stored again afterwards), `vendor_not_found` (unknown/empty APMAS), `duplicate_vendor_bill` (target creditor already has the same vendor invoice), `payable_paid` (paid bill, saver is not a LINE admin/exec), `paid_edit_not_neutral` (paid bill, edit is not money-neutral — cancel the payment first; a pay-method change is allowed only when the bill has no `VOUCNO2`), `payable_noted` (on a pay note but unpaid — cancel the note first; also blocks a pay-method correction), `period_closed` (bill month ≤ `HQ_RECEIVE_PERIOD_LOCK_THROUGH`, format `YYYY-MM`), `pimas_canceled`, `no_changes`, `missing_reason`. Creditor change is allowed on unpaid, unlocked bills (any APMAS); paid / CN / tax-matched / period-closed gates still apply.

**Vendor credit-note number/date (แก้เลขที่ใบลดหนี้):** any signed-in user may correct a filled vendor CN from **รอจัดการ** (เรียบร้อยแล้ว) or the bill's return history. The PARTS9 row is found by its current vendor number + creditor and must carry this CN's `KCCN` in `REMARKS` (imported CNs without one are matched by number and creditor); only `PIMAS`/`PIDET` `BILLNO` change. The date lives in the overlay only. VAT evidence follows (register date of a CN = `PIMAS.BILLDATE`) and an audit row is written on the source bill. If PARTS9 committed but the overlay save failed (`cn_edit_save_failed`), repeating the same number finishes it. Refused: `cn_canceled`, `cn_mismatch`, `payable_paid`, `payable_noted`, `period_closed`, `duplicate_vendor_cn`.

**Vendor bill number and date (แก้ไขข้อมูลเอกสาร):** the bill's identity is the KBN (`kcw_billno` / `PIMAS.REMARKS`); the vendor number and vendor bill date are data, so any signed-in user may correct them from the bill detail without an unlock, even when the bill has a credit note or claim, is on a pay note, or is already paid. A number change renames `PIMAS`/`PIDET` `BILLNO`, this bill's `ICLOW.RCVDNO` and the `PO` of its `KCCN`/`KCWN`/`KCDN` rows; overlay `source_pimas_billno` follows. The vendor bill date lives in the overlay (`vendor_bill_date`); `PIMAS.BILLDATE` stays the goods-receive date. Pay notes look bills up by `NOTENO` and read the supplier date from the overlay, so billed and paid rows keep their stamps and vouchers. VAT evidence is rekeyed and an audit row is written. Original bill photos stay on the extraction. Money, stock, cost and receive date are not written. An unlocked bill returns to `confirmed`. Still refused: `period_closed`, `amend_tax_matched`, `duplicate_vendor_bill`, `legacy_bill_shape` (old `BN…` bills changing number — use unlock).

**Paid bills:** a LINE `admin`/`exec` (checked again at save; Tailscale/LAN sessions are refused because they name no person) may correct lines — split out free goods, unit price, discount, wording — when ex-VAT, VAT and net match the locked PARTS9 row to the satang and the creditor, bill no., document type, dates, pay method and total qty per product are unchanged. Switching key-in between รวม VAT and แยก VAT is allowed. On `PIMAS` only `LINES` and `DISCOUNT` are written; `PAID`, `VOUCNO2`, `NOTENO`, `DUEAMT`, `BPDET` and `PVMAS` are never touched. The history row stores the voucher in `parts9.paid_bill`.

**Mis-keyed pay method:** the same LINE admin/exec may change ชำระสด ↔ ลงบัญชี when PARTS9 looks paid only because of a Kacc9 cash stamp (`PAID=Y` and/or `CASHAMT`/`CHKAMT`) and `VOUCNO2` is empty. Money, creditor, bill no., dates and qty per product must still match. The save writes the new `BOOKNO` / `CASHED` / `DUEAMT`, clears `PAID`, `PAYSTAT`, `CASHAMT`, `CHKAMT` and the empty voucher fields, and leaves the bill unpaid so pay-notes can settle it. VAT evidence moves between สด and เครดิต. The history row stores the cleared stamp in `parts9.payment_stamp_cleared`. Still refused: a real voucher (`VOUCNO2`), a pay-note `NOTENO`, a posted bill, or a closed period. An unpaid HQ-receive cash bill (`PAID=N`, `CASHAMT=0`) can already change pay method without this path.

Stickers: if an edit **raises** a line's sticker quantity the bill returns to the *รอพิมพ์* queue for the extra labels; lower/same quantities do not.

Dry-run (`HQ_RECEIVE_PIMAS_WRITE_ENABLED=false`) returns the planned changes and writes nothing. Live amend needs the receipt in Supabase.

### Legacy Kacc9 adopt

Bills keyed only in PARTS9 have no `hq_receive.receipts` row. Admin/exec search (`GET /api/legacy-bills`) lists purchase `PIMAS` (`BILLTYPE=1`, not canceled) missing from overlay; adopt reads `PIMAS`+`PIDET`, creates a **confirmed** overlay with a `KBN…` `kcw_billno` (reuses a leading KBN/BN already in `REMARKS` when no other overlay owns it, otherwise allocates new), stamps that id into `PIMAS.REMARKS`, then unlock → amend works like any other bill.

### Block legacy PIMAS/PIDET writes on KSS

Install [`scripts/sql/block_pimas_writes.sql`](../scripts/sql/block_pimas_writes.sql) with [`scripts/apply_block_pimas_writes.py`](../scripts/apply_block_pimas_writes.py) (SMB + WinRM, same pattern as POMAS block). Triggers `trg_PIMAS_block_writes` / `trg_PIDET_block_writes` allow **`python_writer` only** (hq-receive, amend, CN, HQ transfer, pay-notes). Kacc9 (typically Windows Administrator) is rolled back. Do **not** install on SYP.

Break-glass for one-off Kacc9 or `sqlcmd -E` remediations:

```sql
DISABLE TRIGGER dbo.trg_PIMAS_block_writes ON dbo.PIMAS;
DISABLE TRIGGER dbo.trg_PIDET_block_writes ON dbo.PIDET;
-- … maintenance …
ENABLE TRIGGER dbo.trg_PIMAS_block_writes ON dbo.PIMAS;
ENABLE TRIGGER dbo.trg_PIDET_block_writes ON dbo.PIDET;
```

Enable:

1. Run [`scripts/sql/grant_hq_receive_writer.sql`](../scripts/sql/grant_hq_receive_writer.sql) on HQ `KSS`
2. Apply Supabase migrations (incl. unlock columns) and create private Storage bucket `hq-receive-proofs`
3. Set `HQ_RECEIVE_PIMAS_WRITE_ENABLED=true` and restart
4. When ready to cut over Kacc9: run `scripts/apply_block_pimas_writes.py` on HQ only

```bash
systemctl --user enable --now kcw-hq-receive.service
curl -s http://127.0.0.1:8795/health
```

Optional: `HQ_RECEIVE_PUBLIC_BASE_URL`, `HQ_RECEIVE_TAILSCALE_BASE_URL`, `HQ_RECEIVE_AI_MODEL`, `HQ_RECEIVE_STICKER_PRINTER_*`, `HQ_RECEIVE_PROOF_BUCKET`, `HQ_RECEIVE_REQUIRE_SUPABASE`, `HQ_RECEIVE_TRANSPORT_GROUP_ID`, `HQ_RECEIVE_PERIOD_LOCK_THROUGH`.

## Firewall

`scripts/hq-linux-firewall.sh` includes LAN TCP **8795**. Or:

```bash
sudo bash scripts/hq-open-port-8795.sh
```
