# HQ receive — vendor tax identity contract

Shared contract between HQ receive (`src/hq_receive/vendor_tax.py`, `legacy_text.py`) and the
purchase VAT report V.2 (kcw-v2). No new schema: the snapshot uses the PIMAS columns native PARTS9 fills.

> **Before deploy:** agree the `REMARKS` format below with Turbo and the VAT report owner.

## 1. Document snapshot (source of truth for a posted document)

| Field | Where | Rule |
|---|---|---|
| Document key | `PIMAS.ID`, or (`ACCTNO`, `BILLNO`, `BILLDATE`, `BILLTYPE`) | `BILLNO` alone is not unique |
| Creditor | `PIMAS.ACCTNO` | Exact code. Never a shared-PO or VAT-pair code |
| TAX ID | `PIMAS.REMARKS` after the last `#` | 13 digits, **text**, leading zero kept |
| Legal name | `PIMAS.ACCTNAME` (60) | Without the branch marker |
| Head office / branch | Marker inside `PIMAS.ACCTNAME` | `สำนักงานใหญ่`, `สนญ.`, `Head Office`, `(HO)` → `00000`; `สาขา[ที่] N` → 5 digits. Absent → unknown |
| Address | `PIMAS.ADDR1` + ` ` + `PIMAS.ADDR2` (60 each) | |
| Pay note | `PIMAS.NOTENO` | Unchanged, never used for tax data |

### REMARKS formats (max 30 UTF-16 units, never truncated)

| Case | Value |
|---|---|
| Native PARTS9 | `27/11/69##0105528034221`, `##0105528034221` |
| KCW with TAX ID | `KBN691200001##0105528034221`, `7KCCN6912-001##0105528034221` |
| GR → tax invoice with TAX ID | `JM0 GR##<id>`, `JM0 GR +N##<id>` (first GR stays in `PO`) |
| KCW without TAX ID | `KBN691200001 12/12/69` (unchanged) |

Id + date + TAX ID is 36 characters, so the date is dropped when a TAX ID is present; it remains in
`PIMAS.BILLDATE` / `hq_receive.receipts.receive_date`. The leading id keeps every `REMARKS LIKE 'KBN…%'`
lookup and `^(KBN|BN)\d{9}\b` parser working, and `curated_kcw.fn_vat_tax_id` reads the tail unchanged.

## 2. Registry (read only when a document is created)

- `dbo.APMAS` by exact `ACCTNO`: `ACCTNAME`, `MOBILE` (TAX ID), `ADDR1`, `ADDR2`.
- `public.party` (`party_code` = exact `ACCTNO`, `kind` in `SUPPLIER`/`BOTH`, `is_active`) →
  `public.party_tax_info` (`legal_name`, `tax_payer_id`, `address`). `CUSTOMER` rows are ignored
  because they can reuse an APMAS code. Neither table has a branch column.
- Invoice AI: `invoice_extractions.structured.vendor_tax_id`, `vendor_branch`, used only to cross-check.

Resolution: both ids equal → that id, with party name/address. One id only → that id (party-only
requires matching names). Two different ids, or a valid different id on the invoice, or an unreadable
party registry → **no TAX ID is written** and the user is warned. Missing address/branch, a branch
conflict or a failed checksum → warning only. Nothing is defaulted to head office.

## 3. Write behaviour

| Flow | Behaviour |
|---|---|
| New VAT bill, GR → tax invoice | Snapshot from the registry |
| Non-VAT bill, delivery-note GR | Unchanged |
| Adopt, vendor CN/DN number, `stamp_*` backfill scripts | Keep the TAX ID on the bill. Never add today's. Unreadable tax remarks stay verbatim |
| Amend, same creditor | Keep snapshot. Missing TAX ID → warning only |
| Amend that first makes the bill a VAT bill | Fill from registry when the bill has none |
| Amend that changes creditor | Snapshot of the new creditor; old one in `receipt_amendments.parts9.tax_snapshot_before` |
| New CN / claim | Copy the source bill's snapshot (same creditor); registry if the source has none |

## 4. API shape

`write.tax_identity` (confirm) and `tax_identity` (adopt): `vendor_acctno`, `legal_name`, `tax_id`,
`address`, `branch_code`, `branch_label`, `source` (`apmas+party`/`apmas`/`party`/`pimas_snapshot`),
`status` (`ok`/`review`), `issues[]`. Review messages are in `warnings[]`.

## 5. For the VAT report

1. Read the snapshot from `raw_kcw.raw_hq_pimas_purchase_bills` first.
2. Join on `ACCTNO` + `BILLNO`. Today `vw_vat_register` de-duplicates on `BILLNO` alone.
3. If the snapshot has no TAX ID, show the registry value as a fallback marked for review; do not
   overwrite history. Apply the same conflict rules as §2.
4. Export TAX ID and branch code as text in Excel.

## 6. Historical survey (read-only, 2027-01-02)

`python scripts/survey_pimas_tax_id.py --since 2026-01-01 --csv out.csv` lists every case.
Scope: live VAT bills (`TAX<>0`, `BOOKNO` 1/2/5/6) dated from 2026-01-01.

**Recoverable: 635** (Dec 540, Nov 54, Jan–Oct 41). KCW stamp without TAX ID, clean registry, every
earlier 2026 bill of that creditor carries the same TAX ID, and the bill name matches.

| Creditor | Bill | Live REMARKS | Proposed |
|---|---|---|---|
| 7SMY | OV69080275 | `KBN691201320 25/08/69` | `KBN691201320##0105528034221` |
| 7KTC | CA2026110003 | `KBN691200898 09/11/69` | `KBN691200898##0123564001149` |
| 7CNH | T-20261100040 | `KBN691201316 09/11/69` | `KBN691201316##0105565088525` |
| 7CMT | 69003258 | `KBN700100001 17/11/69` | `KBN700100001##0205498000047` |

7CMT 69003258 was adopted on 2027-01-02; the raw copy from 2027-01-01 still shows `18/11/69##0205498000047`.

**Review: 19**

| Creditor | Bill | Date | REMARKS | Reason |
|---|---|---|---|---|
| 7SSW | 7KCDN6901-002 | 2026-01-21 | `7KCDN6901-002 21/01/69` | no_earlier_tax_id_for_vendor |
| 7SKKS | IV69060114 | 2026-06-01 | `01/06/69` | remarks_not_kcw_stamp |
| 7HHL | SD-6909-001986 | 2026-09-24 | `26/9/69` | tax_id_missing, remarks_not_kcw_stamp |
| 7SKW | 0452237 | 2026-10-15 | `JM0 GR GRDS6910/088 +1` | remarks_not_kcw_stamp |
| 7FT | -100261100992 | 2026-11-20 | `KBN691201275 20/11/69` | registry_tax_id_conflict |
| 7WHS | IV6912023 | 2026-12-02 | `KBN691200688 02/12/69` | bill_name_differs |
| VVV | VVV-0021539 | 2026-12-08 | `KBN691200402 08/12/69` | tax_id_missing, address_missing |
| 7MMG | IV6912/0265 | 2026-12-09 | `KBN691200432 09/12/69` | registry_tax_id_conflict |
| JJY | SO1778247 | 2026-12-10 | `KBN691200533 10/12/69` | tax_id_missing, address_missing |
| 7SHSW | IV6912262 | 2026-12-10 | `KBN691200544 10/12/69` | registry_tax_id_conflict |
| 7SHSW | IV6912291 | 2026-12-11 | `KBN691200567 11/12/69` | registry_tax_id_conflict |
| 7SHSW | IV6912452 | 2026-12-18 | `KBN691200795 18/12/69` | registry_tax_id_conflict |
| 7WHS | IV6912110 | 2026-12-18 | `KBN691200797 18/12/69` | bill_name_differs |
| 7WHS | IV6912148 | 2026-12-24 | `KBN691201071 24/12/69` | bill_name_differs |
| 7SHSW | IV6912644 | 2026-12-24 | `KBN691201073 24/12/69` | registry_tax_id_conflict |
| 7TE | 09679 | 2026-12-24 | `KBN691201087 24/12/69` | no_earlier_tax_id_for_vendor |
| TCL | IV 6912059 | 2026-12-25 | `KBN691201102 25/12/69` | tax_id_missing |
| 7SHSW | IV6912670 | 2026-12-25 | `KBN691201128 25/12/69` | registry_tax_id_conflict |
| 7MMG | IV6912/1188 | 2026-12-26 | `KBN691201177 26/12/69` | registry_tax_id_conflict |

Proposed backfill (not implemented): after approval, update `REMARKS` only, by `PIMAS.ID`, guarded on
the surveyed value, in reviewed batches, keeping a before/after log. Closed periods need accounting sign-off.
