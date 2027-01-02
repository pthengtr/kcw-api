# Receive notes / รับชำระลูกหนี้ (**HQ only**)

LAN + Tailscale UI for AR billing notes / receipt vouchers on **HQ PARTS9 (`KSS`)**. Port **8797**, routes under `/receive-notes/`.

**This service is HQ-only.** Do **not** run it on SYP. `RECEIVE_NOTES_SITE` must stay `HQ`.

LINE command: `รับชำระลูกหนี้` (aliases: `รับชำระ`, `receivenote`, `receive note`).

Template: [`pay-notes.md`](./pay-notes.md) — same Layout / Process / Function as ชำระเจ้าหนี้ (AP), adapted for AR.

## Scope — workflow tabs

| Tab | What you do | Editable? | KSS / Supabase |
|-----|-------------|-----------|----------------|
| 1. สร้าง | Create note (debtor → bills → discount → save) | yes (new) | `RVMAS` INSERT + `SIMAS` stamp; `receive_note.note` |
| 2. รอรับชำระ | Pending board; edit note; cancel mistaken note; record receive | yes while unvouchered | unvouchered `RVMAS` + overlay |
| 3. ใบเสร็จรับเงิน | All successful receives (with or without proof) **plus canceled receipt history**; filters ทั้งหมด / รอแนบหลักฐาน / เรียบร้อย (canceled only under ทั้งหมด, red status, excluded from live totals); attach proof in place; **admin/exec ยกเลิกใบเสร็จ** → note returns to รอรับชำระ | proof images; **แก้ไข** receive date / remark / bank; cancel receipt (admin/exec); open canceled RC from `receipt_cancel` snapshot | vouchered `RVMAS` + `BRDET` in place; `receive_note.receipt_edit_audit`; `receive_note.receipt_cancel`; `payment/{VOUCNO}/` images |
| ค้นหาตามลูกหนี้ | Browse notes/vouchers per AR debtor | edit when รอรับชำระ; meta-edit when vouchered | `GET /api/notes?acctno=` |

### Tab 1 — create (differs from AP)

- No กรอกเอง / ช่วยอ่านเอกสาร
- No manual เลขที่ใบวางบิล (system allocates)
- No เอกสารแนบ on create (we issue the note ourselves)
- Optional **บัญชีสำหรับรับชำระ** (company bank shown on billing note; not required)
- ต้องระบุ **วันครบกำหนดชำระ** ก่อนบันทึก (ระบบไม่ใส่ให้อัตโนมัติ)
- ถ้าลูกหนี้มี `ARMAS.TERM` (จำนวนวันเครดิต) ระบบใส่ค่าเริ่มต้น = วันนี้ + TERM และแก้ไขได้
- ใบวางบิลเดิมไม่ถูกเปลี่ยนวันครบกำหนดย้อนหลัง
- Flow: เลือกลูกหนี้ → เลือกบิล → ส่วนลด (ถ้ามี) → วันครบกำหนดชำระ → บัญชีรับชำระ (optional) → บันทึก

### Number series

| Doc | JOURMODE / rule | Stem | Example |
|-----|-----------------|------|---------|
| Note `NOTENO` | 2 Non-VAT | `BNN{YYMM}-` | `BNN6911-001` |
| Note `NOTENO` | 1 VAT | `BN{YYMM}-` | `BN6911-001` |
| Voucher `VOUCNO` | 2 Non-VAT | `RCN{YYMM}-` | `RCN6911-001` |
| Voucher `VOUCNO` | 1 VAT | `RC{YYMM}-` | `RC6911-001` |
| Voucher `VOUCNO` | Marketplace TAD debtors (`7LAZ1` `7LAZ2` `7LPNT` `7LICE` `7IAPL` `7SP` `7SPNT` `7SICE` `7IAPS` `7ICE`) | `RVI{YYMM}-` | `RVI6911-001` |

Mixed VAT/Non-VAT bills → reject (`mixed_jourmode`). Voucher is **note-first only**; duplicate cut blocked (`already_vouchered`).

**Proof skip:** `RVI…` vouchers and cash settles are **เรียบร้อย** on tab 3 (ใบเสร็จรับเงิน) without attaching proof. Transfer / cheque land on the same tab under filter **รอแนบหลักฐาน** until proof is uploaded.

### Tab 2 — รอรับชำระ

- Column: ยอดที่ต้องรับ (bill − overlay discount); no วิธีรับชำระ filter/column
- Cancel mistaken note → soft cancel **both** systems (`RVMAS.CANCELED='Y'` + overlay `status=canceled`); keep document no.; drop from รอรับชำระ list/KPIs; still searchable under ค้นหาตามลูกหนี้ with red **ยกเลิก**; blocked if already vouchered
- No KBIZ reminder
- Button / modal: **รับชำระ** (actual settle method chosen here)
- Saving first opens the confirm dialog shared with pay-notes (`src/pay_notes/pay_confirm.py`): debtor code, note no., amount, method. Tiger confirmation is unchanged
- Shows ส่วนลดจากใบวางบิล (read-only) to prevent double discount
- Receive accounts: กรุงไทย 248-0-44244-6, 248-6-00138-7, 248-0-42113-9 · กสิกร 064-8-91723-6, 064-8-92039-3

### ส่วนลด ณ วันชำระเงิน (payment-day discount)

- `POST /api/vouchers` accepts optional `pay_discount` (baht, default 0), separate from the note's `discount_amount`, which is never changed. It must be > 0 and less than the amount due; refunds and adopted PARTS9 receipts reject it.
- The voucher stores note discount + `pay_discount` in the existing KSS `DISCOUNT` column, with `NETAMT`/`PAYAMT`/`CHKAMT` after both. Bills, stock, cost and VAT are untouched. The split shown on detail, print and cancel history is `DISCOUNT − discount_amount` (`src/pay_notes/pay_discount.py`).
- Totals carry `note_discount`, `pay_discount` and, once vouchered, `paid_amt`. Canceling the voucher drops the payment-day discount.
- The backend refuses to close debt unless actual payment matches the net after discount. A shortfall is never treated as a discount.
- Existing AR rounding tolerance (0.05) and the partial refund flow are unchanged. A resumed Tiger attempt keeps the discount it started with.

### Print format

- Company header matches ใบ TO (logo / name / address / phone / tax id)
- Left: customer code, name, address, tax id; Right: doc no, date, due date (billing note), ref note (receipt), bill month
- `@page { margin: 0 }` to avoid browser print header/footer chrome
- Receipt title **ใบเสร็จรับเงิน** (prefix `RC` / `RCN`, or `RVI` for marketplace TAD); checkboxes show actual BRDET settle only
- Bill pick / note bill lists: `BILLDATE DESC` (newest first)

## KSS mapping

| Role | Table |
|------|-------|
| Note / voucher header | `RVMAS` (`NR` note → `CR` voucher) |
| Sales bills | `SIMAS` (`CASHED` in `N`/`M`, unpaid, remaining `DUEAMT`/`AFTERTAX`) |
| Instruments | `BRDET` |
| Debtor master | `ARMAS` |

Write rules: [kcw-docs §10](https://github.com/pthengtr/kcw-docs/blob/main/dictionaries/kcw-pvmas-rvmas-notes-vouchers-data-dictionary.md) (update stems when deploying this series).

## APIs (AP-shaped)

Same path names as pay-notes where possible (`/api/notes`, `/api/pending`, `/api/vouchers`, `/api/vouchered`, …). Aliases: `/api/vendors` → debtors; `/api/company-pay-accounts` → receive accounts. `/api/banks` returns `[]`.

## Enable (HQ Linux)

```env
RECEIVE_NOTES_ENABLED=true
RECEIVE_NOTES_SITE=HQ
RECEIVE_NOTES_LISTEN_PORT=8797
RECEIVE_NOTES_WRITE_ENABLED=false
RECEIVE_NOTES_TOKEN_SECRET=
```

systemd: `scripts/systemd/kcw-receive-notes.service`

```bash
systemctl --user enable --now kcw-receive-notes
curl -s http://127.0.0.1:8797/health
```

SQL grants: `scripts/sql/grant_receive_notes_writer.sql`  
Supabase: schema `receive_note` (migrations `*_receive_note_*.sql`, including `20261120120000_receive_note_note_reminder_fields.sql` for discount/settle/remark and `2026121015*_receive_note_receipt_cancel*.sql` for receipt-cancel audit).

## Consistency

1. Write KSS (`RVMAS` / `SIMAS` / `BRDET`)
2. Upsert overlay (`receive_note.note`)
3. If overlay fails after create → compensate: soft-cancel KSS note (`CANCELED='Y'`, clear `SIMAS` stamps)
4. If PARTS9 later deletes/reverses the RC/RVI while `RVMAS` is unvouchered and bills are unpaid, overlay `status=received` is reopened to `open` so the note returns to รอรับชำระ. Overlay receipts are retired (not deleted); proof files and bank-statement matches stay as history. Tiger cash already taken still blocks reopen.

## Tiger cash (เงินสด)

On **รับชำระ** with settle method **เงินสด**, the service sends the note net to Tiger using the BN/BNN `NOTENO` as `ref_no_1`. Overlay receipt stays `awaiting_tiger` until Tiger confirms; only then does KSS get the RC/RCN/RVI voucher (proof skipped / `tiger_auto`). Each overlay receipt keeps its own `tiger_attempt_id` so retries and multi-pay do not collide. Transfer / cheque still voucher immediately and may need proof.

### Multi-channel (หลายช่องทาง)

- Settle dialog option after โอนเงิน / เช็ค / เงินสด; enter amount + details per channel; live total / remainder must equal note net.
- One overlay receipt with multiple `receive_note.receipt_channel` rows → one KSS voucher with multiple `BRDET` lines (no duplicate net).
- If a cash leg is present, only that cash amount is sent to Tiger. Tiger success confirms the cash portion; KSS voucher (+ AR close) is issued when the full channel set is confirmed (after Tiger for mixed cash+transfer/cheque).
- In-flight / money-confirmed Tiger overlays are reused so staff can resume without double-charging. Soft-cancel of the billing note is blocked while Tiger cash is in flight or already received without a voucher (must refund cash via Tiger first).
- Transfer/cheque legs still support proof attach; bank-statement matching uses each transfer line’s actual `CHKAMT`.

### Post-voucher meta edit (วันที่รับชำระ / หมายเหตุ / บัญชี)

- Detail **ดู** → **แก้ไข** patches `BRDET.CHKDATE` + bank (`BANKNAME`/`ACCTNO`) and overlay `received_at` / remark / `receipt_channel` **in place** (no new voucher, no Tiger touch, `VOUCDATE` unchanged).
- `PATCH /api/vouchers/meta` — body: `acctno`, `noteno`, optional `received_at`, `remark`, `receive_bank_key`, `accounting_reviewed`.
- If `RVMAS` is posted/done (`POSTED1`/`POSTED2`/`DONE`) or `BRDET.DONE=Y` (bank reconciled), UI requires accounting ack (`accounting_reviewed=true`) before save.
- History: `receive_note.receipt_edit_audit` (old/new values, editor, time, gate reasons).

### Cancel receipt (admin / exec)

Restore a vouchered note to **รอรับชำระ** without canceling the billing note (bills stay stamped with `NOTENO`):

1. Soft-cancel `BRDET` for that `VOUCNO` (`CANCELED='Y'`)
2. Clear `SIMAS.VOUCNO2` / `PAID` / `PAYSTAT` (keep `NOTENO`)
3. Restore `RVMAS` to note (`JOURTYPE='NR'`, `VOUCED='N'`, clear `VOUCNO`/`RCPTNO`/receive amounts)
4. Overlay `receive_note.note.status='open'`; insert `receive_note.receipt_cancel` with required reason
5. New receive allocates a **new** `VOUCNO` (`next_voucno` reads MAX from both `RVMAS` and `BRDET`)

- `POST /api/vouchers/cancel` — body: `acctno`, `noteno`, `reason` (required). **403** unless LINE `ops.line_access.access_group` is `admin` or `exec` (Tailscale-only session denied).
- Allowed even when proof images are already attached (unlike pay-notes await-proof cancel). Proof files under the canceled `VOUCNO` path stay as history.
- **409** if not vouchered, or if `DONE` / `POSTED1` / `POSTED2`.
- UI: **ยกเลิกใบเสร็จ** on receipt detail / ใบเสร็จรับเงิน board when the signed-in user is admin/exec.
- Board (`GET /api/vouchered?proof=all`) merges `receive_note.receipt_cancel` rows (red **ยกเลิก**, reason / canceled_at / canceled_by). Amounts are historical only — not counted in เรียบร้อย / live receive totals.
- Detail: `GET /api/notes?acctno=&noteno=&canceled_voucno=` rebuilds the canceled receipt from the audit snapshot + soft-canceled `BRDET` + proof files under the old `VOUCNO`.

## Deferred (after main process test)

- AI scan
- Daily channel reports / review queue extras
