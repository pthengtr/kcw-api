# Delivery note: GR + JOURMODE 0 (frozen contract)

HQ-receive `doc_type=delivery_note` (บิลรอใบกำกับภาษี) uses two PARTS9 documents.
Signed off from live HQ samples (2026-12): GR `GR26120565` / `DO69122389` (JOURMODE=2)
and VAT doc `IN6911046` (JOURMODE=0). Working bug case: 7SKW `GRDS6912/149` / KBN691200756.

## 1. GR stock bill (on confirm)

| Field | Value |
|-------|--------|
| When | `POST …/confirm` with `doc_type=delivery_note` |
| `JOURMODE` | **`2`** (Non-VAT purchase — moves stock, not claimable VAT) |
| `BILLTYPE` | `1` |
| `BOOKNO` | `1` credit / `2` cash (same as today) |
| `PIMAS.VAT` / `TAX` | **`0`** |
| `BEFORETAX` / `AFTERTAX` | Ex-VAT goods total (`plan.beforetax`); `AFTERTAX = BEFORETAX` |
| `PIDET.ISVAT` / `VAT` | **`N`** / **`0`** |
| `PIDET.JOURMODE` | `2` |
| Stock | Bumps `ICMAS.QTYOH2` + stamps `ICLOW` (same as normal receive) |
| `ICMAS.ISVAT` | **Unchanged** — GR is not the tax invoice yet |
| Overlay | `doc_type=delivery_note`; may still store inclusive `vat_mode` / expected VAT for UI |

**Not** `JOURMODE=1` + `ISVAT=Y` — that prematurely claims VAT (bug on `GRDS6912/149`).

## 2. JOURMODE 0 VAT doc (when tax invoice arrives)

| Field | Value |
|-------|--------|
| When | `POST /api/tax-invoices` match against open DO/GR receipt(s) |
| `JOURMODE` | **`0`** (excluded from `QTYOH2` sync / FIFO stock) |
| `BILLTYPE` | `1` |
| `BOOKNO` | `1` |
| `BILLNO` | Truncated vendor tax invoice no. |
| `PO` | Source GR `PIMAS.BILLNO` (first linked DO when N:1) |
| Header amounts | From tax invoice `doc_base` / `doc_vat` / `doc_net` |
| `PIDET.ISVAT` / `VAT` | **`Y`** / **`7`** |
| `PIDET.QTY` | **Allocated invoice qty only** (partial OK) |
| Stock / ICLOW | **No change** |
| `ICMAS.ISVAT` | **`Y`** when this GR is still the latest stock purchase for that product |
| AP | `PAID=Y`, `DUEAMT=0` — documentary for VAT BI; goods AP stays on GR |
| Overlay | `tax_invoice_docs` + `tax_invoice_allocations` (+ optional `line_allocations`) |

## 3. Partial / multi-DO

- Open qty (per line) = GR received − Σ JM0 allocated qty − Non-VAT settled.
- One GR → many JM0 over time; many GR → one JM0.
- UI: รอจัดการ → ใบกำกับภาษี → จัดการ lists every open DO of the same vendor; tick many, edit qty per line, key the invoice total once.
- Cap: allocate ≤ remaining (per line, summed over the request). All DOs must be confirmed `delivery_note` of one vendor.
- `allocated_net` is the DO balance covered (inc-VAT), not the invoice total. Matching every open qty closes the DO.
- Amount check: invoice total vs matched DO value. More than 1 baht apart → refused (`tax_amount_mismatch`) unless `accept_variance`; an accepted difference opens an `amount_variance` follow-up.
- Refused (`source_has_vat`) when a source bill is still `JOURMODE=1` or carries `TAX` — JM0 would claim VAT twice.

### Saved in PARTS9 only

PARTS9 is written first, then the overlay (header → variance follow-up → allocations in one insert). An overlay failure is raised, never kept in process memory.

| Case | Result |
|------|--------|
| Supabase down before the post | `supabase_required` — nothing written |
| PARTS9 posted, overlay failed | `tax_overlay_pending` — VAT is claimed once, DOs still show as open |
| Save again, same number and content | PARTS9 invoice is linked, not posted again (`result=recovered`) |
| Save again, already complete | `result=already_saved` |
| Same number, different date / amount / DOs / qty | `tax_recover_mismatch` — nothing written |
| Another number for the same DOs | `tax_inv_unlinked` — names the invoice to finish first |
| Another invoice posted at the same moment | `tax_inv_concurrent` — checked inside the PARTS9 transaction |
| Bill unlocked and changed from ใบส่งของ / ไม่มี VAT to บิล VAT | `amend_tax_unlinked` (or `amend_tax_concurrent` inside the transaction) — the invoice already claims that VAT |

PARTS9 keeps the first GR in `PO` and only a count (`+N`) in `REMARKS` (`JM0 GR +N##<TAX ID>` when known), so the other DOs of a multi-DO invoice are recognised by vendor + shared product code.

## 4. VAT BI / pay-notes

- Purchase VAT / claimable stream: prefer `ISVAT=Y` on JM0 lines (and normal `JOURMODE=1` PIs).
- Stock on-hand still ignores `JOURMODE=0` (existing trigger).
- Pay-notes: GR (`JOURMODE=2`) carries goods AP; JM0 is paid/documentary so it is not a second payable.
- The supplier is still owed the VAT. Once a GR is **fully** matched, pay-notes adds `receipts.vat` to its amount and counts it as a VAT bill (`JOURMODE=1` on the note, `P…` voucher). This happens when pay-notes reads the bill (`src/pay_notes/matched_vat.py`); `PIMAS` keeps the ex-VAT GR so VAT is claimed only on JM0. An unmatched or partly matched GR stays ex-VAT.

## 5. Same-day tax invoice / Non-VAT

- `doc_type=tax_invoice` → unchanged single `JOURMODE=1` PI.
- `doc_type=non_vat` → unchanged single `JOURMODE=2` PI (no later JM0).

## 6. Do not flip overlay `doc_type` after confirm

- Choose `delivery_note` / `tax_invoice` / `non_vat` **at key-in**, then confirm.
- After confirm, a GR (`delivery_note`) gets its tax paper via **จับคู่ใบกำกับภาษี** (JM0) — never by changing overlay type to `tax_invoice`.
- The History “เปลี่ยนเป็นรอใบกำกับ / เปลี่ยนเป็นบิล VAT” controls and `POST /api/receipts/{id}/doc-type` are removed; overlay-only flips desync PARTS9 amounts (GR AFTERTAX = ex-VAT vs VAT PI AFTERTAX = inc-VAT).
