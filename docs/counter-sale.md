# Counter sale (ขายสด / ขายเชื่อ / สั่งพิเศษ / รอสินค้า)

Dual-branch LINE service replacing legacy Kacc9 front-counter sales for HQ and SYP.

| Item | Value |
|------|--------|
| Port | `8798` |
| App | `app.counter_sale_app:app` |
| Unit | `kcw-counter-sale.service` |
| Paths | `/sale-cash/` · `/sale-credit/` · `/sale-special/` · `/sale-backorder/` |
| LINE | `ขายสด` · `ขายเชื่อ` · `สั่งพิเศษ` · `รอสินค้า` |

## Bill books

| Branch | Kind | VAT | Book | Prefix |
|--------|------|-----|------|--------|
| HQ | cash | VAT | 3 | `TR` |
| HQ | cash | Non-VAT | 5 / 6 / 8 | `5K` / `6K` / `8K` |
| HQ | credit | VAT | 4 | `TD` |
| HQ | credit | Non-VAT | 8 | `8C` |
| SYP | cash | VAT | 3 | `3TR` |
| SYP | cash | Non-VAT | 2 / 3 | `32K` / `33K` |
| SYP | credit | VAT | 4 | `3TD` (new) |
| SYP | credit | Non-VAT | 2 | `32C` (new) |

Sticky device register (localStorage) picks the Non-VAT cash book when several machines run in parallel.

## Pricing

- Default cash / walk-in: `ICMAS.PRICE1` (ราคาหน้าร้าน)
- Credit customer: `ARMAS.ATPRICE` → `PRICE{n}` with fallback to PRICE1
- Pack unit (`UI2`, `MTP2` > 1): `PRICEM{n}` for the large unit; stock cut = `qty × MTP`
- Unit labels with `*` are compared after stripping `*` (PARTS9 values unchanged)
- Override allowed → `SIDET.PRICE`

## Dry Run

With `COUNTER_SALE_WRITE_ENABLED` unset/false, cash/credit **post** returns a Dry Run plan
(`dry_run: true`) — calc + MTP stock preview — without writing SIMAS/SIDET/ICMAS.

## Cost / margin gates

Cost compare priority: FIFO (`fifo.product`) → `COSTLAST` → strip(`COSTNET`).

| Condition | Gate |
|-----------|------|
| sell_net &lt; cost_net | **Hard block** — reprice or admin/exec unlock with reason |
| margin &lt; 5% | Warn only (`MARGIN_WARN_PCT`) |

## สั่งพิเศษ

- Soft SKUs in Supabase `special_order.products` (`SP-…`)
- Sales always post catch-all ICMAS `COUNTER_SALE_CATCHALL_BCODE` with soft SKU id in SIDET remark
- Promote soft → real ICMAS is a separate `/sale-special/products/` UI; stock via normal PO/receive

## รอสินค้า (backorder)

- Primary create: OOS interrupt on ขายสด/ขายเชื่อ → `backorder.holds`
- No open PO → ensure ICLOW รอสั่ง + optional purchasing LINE notify
- Restock / **ของถึงแล้ว** → LINE push to case owner

## Enable writes

1. Apply migration `20261219120000_counter_sale_special_backorder.sql` on Supabase project kcw
2. Grant PARTS9 writer (same pattern as online-sale) for SIMAS/SIDET/ICMAS/ICLOW
3. Set in `.env`:
   - `COUNTER_SALE_WRITE_ENABLED=true`
   - `COUNTER_SALE_CATCHALL_BCODE=<dedicated ICMAS code>`
   - `COUNTER_SALE_BRANCH=HQ` or `SYP` (or rely on `STOCK_CHECK_BRANCH`)
4. Install/enable `kcw-counter-sale.service` on HQ and SYP
5. Open firewall TCP **8798**

## Receive-notes SYP

Receive-notes catalog/entry now advertise **HQ + SYP**. On SYP host set `RECEIVE_NOTES_SITE=SYP` (or `STOCK_CHECK_BRANCH=SYP`) and run `kcw-receive-notes.service` against the SYP PARTS9 engine so credit bills (`3TD` / `32C`) are pickable.

## Downstream checklist before WRITE_ENABLED

- Stock / ICLOW: QTYOH2 cut on post; backorder ties to ICLOW/PO
- FIFO / cost: margin uses FIFO when rebuilt; SIDET excludes JOURMODE=0
- AR: credit `CASHED=N` + `DUEAMT` must appear in receive-notes
- VAT register: only VAT prefixes (TR/TD/3TR/3TD); Non-VAT off tax books
- Reports / BI: add SYP credit prefixes to curated sync awareness
- Return/cancel: soft-cancel keep billno; admin/exec gate (v1 unlock only; full CN later)

## Health

`GET http://127.0.0.1:8798/health` → `{"status":"ok","service":"kcw-counter-sale",...}`
