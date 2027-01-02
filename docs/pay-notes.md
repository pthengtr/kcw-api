# Pay notes / ชำระเจ้าหนี้ (**HQ only**)

LAN + Tailscale UI for AP payment notes on **HQ PARTS9 (`KSS`)**. Port **8791**, routes under `/pay-notes/`.

**This service is HQ-only.** Do **not** run it on SYP (`syp-ubuntu-server` / `kss-pc`). There is no SYP site switch in the UI; `PAY_NOTES_SITE` must stay `HQ`.

LINE command: `ชำระเจ้าหนี้` (aliases: `โน้ตจ่าย`, `paynote`).

## Scope — workflow tabs

| Tab | What you do | Editable? | KSS / Supabase |
|-----|-------------|-----------|----------------|
| 1. สร้าง | Create note (vendor, **credit** bills, discount, **pay method โอนเงิน/เช็ค**, images) | yes (new) | `PVMAS` INSERT + `PIMAS` stamp; `pay_note.reminder` |
| 2. รอชำระ | Pending payment board; edit note; **delete a wrong bill image**; **cancel mistaken note**; record payment | **yes** (bills, discount, due, bank, pay method, remark, bill images); cancel = soft | unvouchered `PVMAS` + reminder |
| 3. รอแนบหลักฐาน | Vouchered (newest payment first), upload payment proof; **cancel payment** (failed transfer) with required reason → note returns to รอชำระ | proof upload; cancel restores unpaid note | vouchered `PVMAS`; soft-cancel `BPDET`; `pay_note.payment_cancel` history |
| 4. ใบสำคัญจ่าย | Complete vouchers (proof attached); view / **update** bill + proof images | proof images only (must keep ≥1) | vouchered `PVMAS` with proof |
| จ่ายบิลซื้อสด *(tools row)* | Unpaid cash / COD bills (`BOOKNO=2` / `CASHED=Y`); record **vendor bank + company bank + transfer date** in one shot; then attach slip | settle form | auto `CB-H-{YYMM}######` note + immediate voucher/`BPDET`; lands on รอแนบหลักฐาน |
| ค้นหาตามเจ้าหนี้ *(tools row)* | Browse all notes/vouchers per AP vendor | edit button when stage = รอชำระ | `GET /api/notes?acctno=` |

### จ่ายบิลซื้อสด (cash / COD)

HQ-receive cash posts leave `PAID=N` with no bank/date. Accounting uses this tab — **without unlocking the goods bill** — to stamp a pay note + voucher:

1. List open cash bills (`GET /api/cash-buy/bills`)
2. Pick same-vendor bill(s), vendor destination bank, company payout bank, transfer date
3. `POST /api/cash-buy/settle` → `create_pay_note` (`pay_kind=cash`, auto `NOTENO` `CB-H-…`) + reminder + `create_voucher` / `BPDET` (`BANKNAME` + `CHKDATE`)
4. UI jumps to **รอแนบหลักฐาน** for slip upload (same proof / cancel-payment path as credit)

Tab 1 credit create excludes cash bills so they no longer pollute the pickable list. Bank-statement matching then prefers the resulting `PVMAS` voucher (`pvmas` path) over raw PIMAS COD fallback.

Saving a payment (**บันทึกการจ่าย** or cash-buy) first opens a confirm dialog with the vendor code, note no., amount and method, then locks the dialog until the request finishes. The dialog is shared with receive-notes: `src/pay_notes/pay_confirm.py`.

After proof upload on tab 3, the row moves to tab 4 automatically (if AI payment verify passes, or AI is off). If AI detects a slip amount mismatch, the operator must tick **ยืนยันว่ายอดสลิปถูกต้อง (AI อ่านผิด)** before completing.

### Tab 1 create modes

| Mode | Label | Behavior |
|------|-------|----------|
| **กรอกเอง** | Manual | Original form — all steps visible |
| **ช่วยอ่านเอกสาร** | AI assist | 6-step wizard: vendor → scan document → confirm bills → discount → note details → upload |

AI assist scans vendor bill/statement images, extracts bill numbers + amounts per line, matches to KSS pickable bills (billno + amount scoring), and shows a line-by-line review with total compare (**ก่อนส่วนลด**). If scan fails, use **ข้ามไปเลือกบิลเอง**.

Multi-page scans read **each photo on its own** (same path as a single ใบวางบิล) and then merge rows. Sending every page in one vision call made the model return statement headers (`BO…` + page totals) instead of the invoice table (`IVE…`). Page totals are summed; duplicate rows across pages are dropped.

### Pay method (วิธีชำระ)

Chosen on **สร้างใบวางบิล** (and editable while รอชำระ): **โอนเงิน** (`transfer`, default) or **เช็ค** (`cheque`). Some vendors accept cheque only. Stored on `pay_note.reminder.settle_method`. KBIZ reminder is hidden for cheque. Recording payment pre-selects this method (operator can still switch, including เงินสด).

### AI APIs

- `POST /api/ai/scan-bills` — `acctno` + 1–5 `files` → line match result (+ `usage` token stats)
- `POST /api/ai/verify-payment` — `voucno` + `file` → slip amount vs net payable

Requires `OPENAI_API_KEY` and `PAY_NOTES_AI_ENABLED=true` (default on when key is set).

### APIs

- `GET /api/notes?acctno=&noteno=` — header, attached purchase bills with `PIDET` lines (qty / price / amount), voucher payments, reminder, images (`noteno` may contain `/`; use query params)
- `GET /api/notes` — all service notes (optional `acctno` filter); includes `stage`, `workflow_status`, `is_editable`, `has_proof` (not the images; `502` if the proof listing fails)
- `GET /api/pending` — **every** รอชำระ note in one response, not paged: the KPI totals and column sorts need the whole set, and its size follows open notes, not history
- `PATCH /api/notes?acctno=&noteno=` — edit pending note (bills, discount, reminder fields including `settle_method`)
- `DELETE /api/notes?acctno=&noteno=` — **cancel unpaid note only** (soft: `PVMAS.CANCELED='Y'`, clear `PIMAS` stamps, delete reminder, best-effort remove bill images). **409** if already vouchered (`code: already_vouchered`)
- `GET /api/banks?acctno=` — AP payment accounts from `pay_note.vendor_bank` (not PARTS9)
- `POST /api/banks` — add an AP account (`bank_branch`, `account_type`, `is_default`)
- `PATCH /api/banks?bank_id=` — edit that AP’s account in place (`acctno` must match)
- `GET /api/bills?acctno=&noteno=` — bills for edit UI (attached + **credit** pickable when no `noteno`)
- `GET /api/cash-buy/bills?acctno=` — unpaid cash / COD bills for the จ่ายบิลซื้อสด tab (all vendors when `acctno` omitted)
- `POST /api/cash-buy/settle` — one-shot note + voucher for cash bills (`bank_id`, `pay_bank`, `chkdate`, `billnos[]`); no bill-image requirement; response includes `voucno` and `stage=await_proof`
- `GET /api/vouchered?proof=awaiting|done|all&page=&page_size=&q=&bill_month=&date_from=&date_to=&method=` — one page of the vouchered board, newest payment first: `{items, total, total_all, page, page_size, pages}` (removed: `/api/awaiting-proof`, `/api/paid`). Proof status for all vouchers comes from one listing of the payment image folder; `502` if that listing fails. Items carry `has_proof`, not the images (use the note detail)
- `POST /api/vouchers` — record payment (allocates `VOUCNO`, stamps `PIMAS`, inserts `BPDET`). **409/400** if already vouchered (`code: already_vouchered`)
- `POST /api/vouchers/cancel` — **cancel await-proof payment only** (required `reason`): soft-cancel `BPDET` (`CANCELED='Y'`), clear `PVMAS`/`PIMAS` payment stamps, keep the note + reminder so it returns to รอชำระ for a new payment. Writes `pay_note.payment_cancel`. **409** if proof already attached (`has_proof`) or not vouchered
- `GET /api/vouchers/cancel-history?acctno=&noteno=` — payment-cancel audit rows
- `POST /api/images/bill` — upload a bill image for `acctno` + `noteno` (also used before the note is saved)
- `DELETE /api/images/bill?acctno=&noteno=&path=` — remove one bill image, including the last one, while the note is still unvouchered (or not created yet). **409** after payment is recorded (`code: already_vouchered`)
- `POST /api/images/payment` — upload/replace payment proof for a `voucno` (also allowed on completed vouchers)
- `DELETE /api/images/payment?voucno=&path=` — remove one proof image; **400** if it would leave zero images (`code: last_image`)

**Delivery notes with a matched tax invoice:** PARTS9 holds the GR ex-VAT, so `PIMAS.AFTERTAX` is less than the supplier is owed. Bill lists and note totals add the VAT once the invoice is fully matched, and the note becomes `JOURMODE=1`. `PVMAS.BILLAMT` is then higher than the sum of `PIMAS.AFTERTAX` by that VAT. If the match cannot be read, bill lists return **502** and saving a note returns **400** `tax_match_unavailable`. A note made before the match keeps its old total until it is edited and saved. See [hq-receive-gr-jm0.md](hq-receive-gr-jm0.md) §4.

Write rules: [kcw-docs PVMAS/RVMAS dictionary §9](https://github.com/pthengtr/kcw-docs/blob/main/dictionaries/kcw-pvmas-rvmas-notes-vouchers-data-dictionary.md). Voucher `VOUCNO`: `JOURMODE=1` (VAT / vendor `7*`) → `P{YYMM}-###`; `JOURMODE=2` → `KCPN{YYMM}-###` (Buddhist YY).

### ส่วนลด ณ วันชำระเงิน (payment-day discount)

- `POST /api/vouchers` accepts optional `pay_discount` (baht, default 0), separate from the note's `discount_amount`, which is never changed. It must be > 0 and less than the amount due; refunds and adopted PARTS9 receipts reject it.
- The voucher stores note discount + `pay_discount` in the existing KSS `DISCOUNT` column, with `NETAMT`/`PAYAMT`/`CHKAMT` after both. Bills, stock, cost and VAT are untouched. The split shown on detail, print and cancel history is `DISCOUNT − discount_amount` (`src/pay_notes/pay_discount.py`).
- Totals carry `note_discount`, `pay_discount` and, once vouchered, `paid_amt`. Canceling the voucher drops the payment-day discount.
- The backend refuses to close debt unless actual payment matches the net after discount. A shortfall is never treated as a discount.
- `api_create_voucher` and `create_voucher` both enforce the match (0.01 tolerance); previously only overpayment was rejected.

## Enable (HQ Linux)

```env
PAY_NOTES_ENABLED=true
PAY_NOTES_SITE=HQ
PAY_NOTES_LISTEN_PORT=8791
PAY_NOTES_WRITE_ENABLED=true
PAY_NOTES_AI_ENABLED=true
PAY_NOTES_AI_MODEL=gpt-6-luna
PAY_NOTES_AI_TIMEOUT_SECONDS=45
PAY_NOTES_TOKEN_SECRET=   # optional; falls back to STOCK_CHECK_TOKEN_SECRET
POS_MSSQL_WRITER_USERNAME=python_writer
POS_MSSQL_WRITER_PASSWORD=...
```

systemd: `scripts/systemd/kcw-pay-notes.service` → `kcw-pay-notes.service` on `hq-ubuntu-server`.

```bash
systemctl --user enable --now kcw-pay-notes
curl -s http://127.0.0.1:8791/health
```

SQL grants for `python_writer` (HQ `PARTS9`, applied with the KSS Windows login over WinRM + `sqlcmd -E`). Re-run whenever the SQL file changes:

`scripts/sql/grant_pay_notes_writer.sql` · `python scripts/apply_pay_notes_grants.py` (needs `KSS_SMB_PASSWORD`)

Without `UPDATE` on `BPDET`, ยกเลิกการชำระ fails with **400** `permission_denied`.

Supabase: schema `pay_note` (vendor_bank, reminder, payment_cancel) + image bucket paths under `public/pay_note/…`. Migrations `2026082712*_pay_note_*.sql`, `20260827140000_pay_note_reminder_discount.sql` (`discount_mode` / `discount_input` / `discount_amount` on reminder), `20260828120000_pay_note_reminder_kbiz_datetime.sql` (`kbiz_datetime` optional on reminder), `20260831120000_pay_note_remark_structured.sql` (`bill_month` + `remark_extra` on reminder), `20260828100000_pay_note_reminder_settle.sql` + `20260911140000_pay_note_reminder_pay_method.sql` (`settle_method` intended at create: `transfer` | `cheque`; confirmed at voucher, may be `cash`), `20260908120000_pay_note_vendor_bank_from_party.sql` (one-time copy of `public.party_bank_info` into `pay_note.vendor_bank`), `2026112514*_pay_note_payment_cancel*.sql` (await-proof payment cancel audit).

Vendor banks live in `pay_note.vendor_bank`. `public.party_bank_info` is a one-time source only — pay-notes does not read it at runtime. PARTS9 has no bank columns.

### Remark (structured)

Operator remark is stored in Supabase `pay_note.reminder` only (not written to KSS `PVMAS`). Format:

`{acctno}-บิลเดือน m/yyyy` with optional suffix ` / {free text}`

UI uses AP code (readonly) + month picker + optional extra note. `bill_month` (date, first of month) powers the **บิลเดือน** filter on all list tabs. Composed text is kept in `remark` for print/detail views.

## Auth

Same HMAC token pattern as stock-check / explorer (`APP=pay-notes`). LINE link `?t=` or session cookie. Tailscale CGNAT clients get a `tailnet` identity without a token.

## Consistency (KSS + Supabase)

PARTS9 and Supabase **cannot** share one ACID transaction. Create-note order:

1. Write note in KSS (`PVMAS` + `PIMAS`) in one SQL Server transaction  
2. Insert `pay_note.reminder` in Supabase  
3. If step 2 fails → **compensate**: clear `PIMAS` stamps and set `PVMAS.CANCELED='Y'` so bills are free and the noteno can be reused  

Do not leave a live KSS note without a reminder going forward.

### Cancel unpaid note (operator mistake)

Only for **รอชำระ** (unvouchered). Soft-cancel — never hard-delete `PVMAS`:

1. Clear `PIMAS.NOTENO` / `NOTEDATE` (bills free again)  
2. Set `PVMAS.CANCELED='Y'`  
3. Delete `pay_note.reminder`  
4. Best-effort remove bill images under that note  

Vouchered notes cannot be canceled via this API — use **ยกเลิกการชำระ** instead while still on รอแนบหลักฐาน.

### Cancel payment (failed transfer / wrong payout)

Only for **รอแนบหลักฐาน** (vouchered, no proof images). Restores the same bill note to **รอชำระ** without recreating it:

1. Soft-cancel `BPDET` for that `VOUCNO` (`CANCELED='Y'` — keeps KSS history; prevents reuse as a live payment)  
2. Clear `PIMAS.VOUCNO2` / `PAID` / `PAYSTAT` (bills stay stamped with `NOTENO`)  
3. Clear `PVMAS` voucher fields (`VOUCED='N'`, empty `VOUCNO`, `JOURTYPE='NP'`, unpaid amounts)  
4. Insert `pay_note.payment_cancel` with operator reason  
5. New payment allocates a **new** `VOUCNO` (`next_voucno` reads MAX from both `PVMAS` and `BPDET` so the canceled number is never reused)

Blocked once proof is attached, or if the voucher is `DONE`/`POSTED`.

### Vendor NOTENO reuse (`_1` suffix)

`NOTENO` is the supplier’s label (≤15 chars) and may be reused across payment cycles. When KSS already has PIMAS/PVMAS stamps on that label, pay-notes auto-allocates `EE1044-04_1`, `EE1044-04_2`, … on create. The UI shows the bare vendor label (`EE1044-04`); storage/API use the suffixed KSS value.

### HQ-receive bills (BN*) and pickable list

HQ goods receive posts like native Kacc9: **`PIMAS.BILLNO` = truncated supplier invoice**, `PIMAS.NOTENO` / `NOTEDATE` left null for pay-notes. Supabase keeps the KCW `BN…` id (`kcw_billno`) and the full invoice text (`vendor_billno`). Older BN* `BILLNO` rows may still exist from before that change.

HQ receive writes the **goods receive date** to `PIMAS.BILLDATE`. The bill lists, note detail and printed note show the **supplier's bill date** instead, read from `hq_receive.receipts.vendor_bill_date` by vendor + `BILLNO` (display only; PARTS9 is not changed). Bills not received through HQ receive, or a failed lookup (logged), show `PIMAS.BILLDATE`. จ่ายบิลซื้อสด (รอจ่าย and ประวัติซื้อสด) follows the same rule, and the ประวัติซื้อสด date range filters by the date shown. History order stays by payment date.

Pickable / stampable bills are therefore **not** limited to empty `NOTENO`. A bill is free when `PAID=N`, `VOUCNO2` empty, not canceled, and its current `NOTENO` is either blank **or** does not match a live (non-canceled) `PVMAS` row for that vendor. Creating a note stamps the pay-note label into `NOTENO` (and overwrites any leftover vendor-invoice value on legacy rows).

Remediate existing open notes with paid+open PIMAS on one label:

`python scripts/remediate_noteno_collisions.py` (dry-run) · `--apply` to write.

## Not on SYP

Do not copy `kcw-pay-notes.service` to the SYP box. Do not set `PAY_NOTES_SITE=SYP`. SYP deploy scripts intentionally omit this unit.
