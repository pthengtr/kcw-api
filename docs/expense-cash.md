# Expense cash request (เบิกเงินสด → Tiger QR)

LINE chat flow on **Railway** `POST /line-webhook` for cashbox withdrawals. Not the same as kcw-v2 `expense_receipt` bookkeeping.

## Staff

1. `เบิกเงิน` / `เบิกค่าใช้จ่าย` / `ถอนเงิน` / `ขอเบิก`
2. Bot asks reason → amount (digits only)
3. Row in `public.expense_cash_request` (`pending`)
4. Cash approvers get Flex with Approve / Need info / Reject

Approvers are **Peung / Phu / Ice / May / Cartoon / Jeab** (LINE id roster in `src/expense_cash/approvers.py`), plus anyone with `ops.line_access.access_group = cash_approver`. Not blanket admin/exec. On approve, the requester gets the QR and the other approvers get a peer notice.

## Approver (LINE)

- `รายการเบิก`
- `อนุมัติ 3`
- `ส่งกลับ 3 ขอใบเสร็จ`
- `ปฏิเสธ 3 ไม่ผ่าน`
- `สถานะเบิก 3` (refresh Tiger voucher: รอสแกน / ถอนแล้ว / ยกเลิก)
- `ยกเลิกเบิก 3` (cancel unused QR; marks request cancelled)
- `ส่งเบิก 3` (re-push the Flex to approvers — use after LINE push quota recovers)
- Or Flex postbacks (Need info / Reject then ask for a note)

Approver Flex notifies use multicast and skip the requester. After one
approver approves or rejects, peer status text is pushed to the others
(on by default; set `EXPENSE_CASH_PEER_NOTIFY=0` to disable if LINE quota
is tight). If the OA hits the plan limit (e.g. free 500/mo), new requests
still save as `pending` but Flex pushes fail — requester ack warns, and
approvers can use `รายการเบิก` / `อนุมัติ N` / `ส่งเบิก N` via reply.

## Admin (kcw-v2)

`/expense/cash-requests` (admin role). Actions proxy to Railway:

`POST /expense-cash/requests/{id}/approve|needs-info|reject`

### Accounting clearance (kcw-v2)

Paid advances are cleared by linking to existing `expense_general` / `expense_receipt`
rows via `expense_cash_expense_link` (allocated amount per link). When
`amount − returned − linked ≤ 0`, `accounting_status` becomes `recorded`
automatically. Manual “ลงค่าใช้จ่ายแล้ว” is removed; “ไม่ลงค่าใช้จ่าย” (`skipped`)
remains. This is tracking only — no PV / VAT / Tiger payment side effects.

Many advances may share one bill (e.g. monthly ค่าแรงโกว): select multiple paid
requests on `/expense/cash-requests` → “เชื่อมบิลบริษัท/ทั่วไปใบเดียว”
(`POST /api/expense/cash-requests/links/batch`). Each request still auto-records
when its own remaining hits zero.

## Railway env

Already: `LINE_*` (supports optional `LINE_CHANNEL_*_2` for a second OA), Supabase service role.

With two OAs, expense-cash **fans out pushes to both** by default (`EXPENSE_CASH_LINE_CHANNEL=all`), so approvers who only added v1 still get Flex while dual users see it on both chats. Pin with `new` / `primary` / `secondary` if needed. Webhook replies still follow whichever OA signed the event.

Add:

- `TIGER_VOUCHER_USERNAME` / `PASSWORD` / `MOBILE` (+ optional host/flags)
- `EXPENSE_CASH_INTERNAL_SECRET` (shared with kcw-v2)

kcw-v2 needs:

- `EXPENSE_CASH_INTERNAL_SECRET` (same value)
- `KCW_API_PUBLIC_URL` (default `https://kcw-api-production.up.railway.app`)

## Tiger link

`pos_bill_id = expense-cash:{uuid}` in `tiger_pay.voucher_attempt`. QR PNG uploaded to `pictures/expense-cash/{id}.png` and pushed on LINE. When voucher becomes `used`, request status → `paid`.

## คืนเงินเบิก (return unused advance)

Text-only (no Service menu). Reuses Tiger **cash-in** (not voucher payout).

1. `คืนเงินเบิก` / `คืนเบิก`
2. Bot asks for request `#N` (must be `paid`; requester or cash approver)
3. Shows original reason + amount + remaining returnable → ask integer baht
4. Flex summary with **ส่งไปที่ตู้ Tiger**
5. Creates `public.expense_cash_return`. Railway LINE cannot reach the LAN Open API
   (`TIGER_PAY_CLIENT_ID` / `TIGER_PAY_API_HOST`), so the postback **queues** the
   row as `awaiting_tiger` without `payment_attempt_id`. HQ `kcw-tiger-pay` poller
   creates `tiger_pay.payment_attempt` with
   `pos_bill_id = expense-cash-return:{return_uuid}` / `ref EXR{short_code}`.
6. When Tiger webhook/poller marks success → status `returned` + LINE
   `✅ คืนเงินสำเร็จ` (partial / multiple returns OK). Force Success is blocked.
7. Busy / cancel / fail does **not** book the return; original request amount/status unchanged.

Net advance for future V2 reports = original amount − sum(`returned`).

Railway needs voucher env for เบิกเงิน only. Cash-in for คืนเงินเบิก runs on HQ
(where companion Open API creds already live) — do not expect
`TIGER_PAY_CLIENT_ID` on Railway for this path.
