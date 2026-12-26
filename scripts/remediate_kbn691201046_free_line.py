#!/usr/bin/env python3
"""Record the credit note of paid bill KBN691201046 (7PB, -202511/02128); optionally split its free item.

The app refuses to amend a paid bill, and that rule stays: this script handles this one bill
only and refuses if anything on it differs from what was reviewed.

Default: the purchase bill and its cost are NOT changed. With --apply it writes the overlay only:
  hq_receive.credit_notes  imports existing credit note -202512/00062 (2 pcs, -5,992) at its own
                           price, 2,800. PARTS9 already cut that stock and P6903-088 already
                           offset the money, so the import only reads PARTS9.
                           Vendor credit note IS-202608/00103 (31/08/2569) is linked to that same
                           row as vendor_cn_no / vendor_cn_date; cn_billno keeps the old number.
  hq_receive.receipts      locks the bill again if it is still unlocked (editing -> confirmed)

Why IS-202608/00103 is the same return as -202512/00062 (live data, 2026-12-26): same source bill,
item 30052792, 2 pcs @ 2,800, VAT 392, total 5,992, reason รั่ว. PARTS9 has one return for this bill,
and HQ stock was fully used up by 28/08/2569, so no second pair left HQ unrecorded.
Still to confirm: SYP has 2 pcs from this bill on hand in PARTS9 (TFV6812-002); count them. If they are
gone, they may be a second return. And ask the vendor: -202512/00062 looks like a vendor number too (IS-202512/00062), so
IS-202608/00103 should be its replacement. If it is an extra credit instead, 5,992 is still owed to us.
Do not key IS-202608/00103 again (คืน button or PARTS9): that would cut stock, reduce the payable and
reduce VAT a second time. Do not rename the PARTS9 credit note either: P6903-088 paid it by that number.

--split-bill also splits the line. It was keyed as 11 @ 2,545.4545 = 28,000; the original tax
invoice says 10 @ 2,800 plus 1 free. Extra writes:
  PARTS9  PIDET line 10 -> 10 @ 2,800 = 28,000; new PIDET line 20 -> 1 @ 0; PIMAS.LINES = 2
  Overlay hq_receive.lines, plus one receipt_amendments row (before/after history)

Never writes: bill totals, VAT, PAID / NOTENO / VOUCNO2, voucher P6903-088, the PARTS9 credit
note, sale bills, transfer TFV6812-002, ICMAS cost, ICLOW. Stock must be identical before and
after or PARTS9 is rolled back (trg_PIDET_sync_icmas_qtyoh2 rebuilds QTYOH2 on every PIDET
write).

Accounting impact of --split-bill to approve first (live data, 2026-12-26). Money paid does not
change, but reports take cost from the paid line and ignore the free one, so 2,545.4545 becomes
2,800, including for sales made in 2025:
  FIFO profit      10 pcs in 7 sale bills: cost +2,545.45 at the next rebuild
  BI profit        6 pcs in 3 sale bills (3-8 Dec 2025): cost +1,527.27 if those rows are rebuilt
  VAT stock 2026   SYP stock value +509.09 (2 pcs); cost of TAD6903-116 +254.55
  Transfer         TFV6812-002 stays 2 @ 2,723.64 (old cost + VAT); at 2,800 it would be 2,996.00,
                   544.72 more in total. It is paid and matches at both branches: left as is.

Usage:
  python scripts/remediate_kbn691201046_free_line.py                          # read-only preview
  python scripts/remediate_kbn691201046_free_line.py --apply --approved-by "NAME"
  python scripts/remediate_kbn691201046_free_line.py --split-bill [--apply --approved-by "NAME"]
"""

from __future__ import annotations

import argparse
import sys
import uuid
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from sqlalchemy import text

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

KBN = "KBN691201046"
RECEIPT_ID = "98050b83-723e-43f9-b56b-b36b5e75f6eb"
BILLNO = "-202511/02128"
ACCTNO = "7PB"
VOUCNO = "P6903-088"
CN_BILLNO = "-202512/00062"
BCODE = "30052792"

BEFORETAX, TAX, NET = 28000.0, 1960.0, 29960.0
OLD_LINES = [(10, BCODE, 11.0, 28000.0)]
NEW_LINES = [(10, BCODE, 10.0, 28000.0), (20, BCODE, 1.0, 0.0)]
PAID_PRICE = 2800.0
CN_QTY, CN_TAX, CN_NET = -2.0, -392.0, -5992.0
VENDOR_CN_NO, VENDOR_CN_DATE = "IS-202608/00103", "2026-08-31"

# Same id on every run, so a retry can never add a second history row.
AMENDMENT_ID = str(uuid.uuid5(uuid.NAMESPACE_URL, f"kcw-api/{KBN}/split-free-line"))

_BILL = "LTRIM(RTRIM(BILLNO)) = :bn AND LTRIM(RTRIM(ACCTNO)) = :acct AND LTRIM(RTRIM(BILLTYPE)) = '1'"
_PARAMS = {"bn": BILLNO, "acct": ACCTNO}


class Refused(SystemExit):
    """Live data is not what was reviewed; nothing is written."""


def _require(ok: bool, message: str) -> None:
    if not ok:
        raise Refused(f"REFUSED: {message}")


def _near(a: Any, b: float) -> bool:
    return abs(float(a or 0) - b) <= 0.005


def read_state(conn, *, lock: bool = False) -> dict[str, Any]:
    hint = "WITH (UPDLOCK, HOLDLOCK)" if lock else ""

    def rows(sql: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        return [dict(r) for r in conn.execute(text(sql), params).mappings().all()]

    return {
        "head": rows(
            f"""
            SELECT BILLDATE, BEFORETAX, TAX, AFTERTAX, DUEAMT, CASHAMT, CHKAMT, CONVERT(int, LINES) AS LINES,
                   LTRIM(RTRIM(COALESCE(PAID,''))) AS PAID,
                   LTRIM(RTRIM(COALESCE(NOTENO,''))) AS NOTENO,
                   LTRIM(RTRIM(COALESCE(VOUCNO2,''))) AS VOUCNO2,
                   LTRIM(RTRIM(COALESCE(CANCELED,''))) AS CANCELED,
                   LTRIM(RTRIM(COALESCE(POSTED1,''))) AS POSTED1,
                   LTRIM(RTRIM(COALESCE(POSTED2,''))) AS POSTED2,
                   LTRIM(RTRIM(COALESCE(DONE,''))) AS DONE
            FROM dbo.PIMAS {hint} WHERE {_BILL}
            """,
            _PARAMS,
        ),
        # Canceled rows included: a leftover LINE 20 would collide with the new one.
        "lines": rows(
            f"""
            SELECT CONVERT(int, LINE) AS LINE, LTRIM(RTRIM(COALESCE(BCODE,''))) AS BCODE,
                   CONVERT(float, QTY) AS QTY, CONVERT(float, AMOUNT) AS AMOUNT,
                   LTRIM(RTRIM(COALESCE(CANCELED,''))) AS CANCELED
            FROM dbo.PIDET {hint} WHERE {_BILL} ORDER BY LINE
            """,
            _PARAMS,
        ),
        "credit_notes": rows(
            """
            SELECT LTRIM(RTRIM(m.BILLNO)) AS BILLNO, m.TAX, m.AFTERTAX,
                   LTRIM(RTRIM(COALESCE(m.VOUCNO2,''))) AS VOUCNO2,
                   (SELECT SUM(CONVERT(float, d.QTY)) FROM dbo.PIDET d
                    WHERE d.BILLNO = m.BILLNO AND LTRIM(RTRIM(COALESCE(d.BCODE,''))) = :bcode
                      AND COALESCE(d.CANCELED,'') <> 'Y') AS QTY
            FROM dbo.PIMAS m
            WHERE LTRIM(RTRIM(COALESCE(m.PO,''))) = :bn AND LTRIM(RTRIM(m.ACCTNO)) = :acct
              AND COALESCE(m.CANCELED,'') <> 'Y'
            """,
            {**_PARAMS, "bcode": BCODE},
        ),
        # The vendor document keyed as a bill of its own would be a second return.
        "vendor_cn_bills": rows(
            """
            SELECT LTRIM(RTRIM(m.BILLNO)) AS BILLNO FROM dbo.PIMAS m
            WHERE LTRIM(RTRIM(m.ACCTNO)) = :acct AND LTRIM(RTRIM(m.BILLNO)) IN (:full, :short)
              AND COALESCE(m.CANCELED,'') <> 'Y'
            """,
            {"acct": ACCTNO, "full": VENDOR_CN_NO, "short": VENDOR_CN_NO.removeprefix("IS")},
        ),
        "product": rows(
            f"""
            SELECT CONVERT(float, COALESCE(QTYOH2,0)) AS QTYOH2, COSTLAST, COSTNET, COSTSET1
            FROM dbo.ICMAS {hint} WHERE LTRIM(RTRIM(BCODE)) = :bcode
            """,
            {"bcode": BCODE},
        ),
        # What the PIDET trigger will set QTYOH2 to (same formula as icmas_qtyoh2_pidet_sync.sql).
        "ledger_qty": rows(
            """
            SELECT COALESCE((SELECT SUM(CONVERT(float, QTYBEG2)) FROM dbo.ICMAS WHERE LTRIM(RTRIM(BCODE)) = :bcode), 0)
                 + COALESCE((SELECT SUM(CONVERT(float, QTY) * COALESCE(NULLIF(CONVERT(float, MTP), 0), 1))
                             FROM dbo.PIDET WHERE LTRIM(RTRIM(BCODE)) = :bcode
                               AND COALESCE(JOURMODE,'') <> '0' AND COALESCE(CANCELED,'') <> 'Y'), 0)
                 - COALESCE((SELECT SUM(CONVERT(float, QTY) * COALESCE(NULLIF(CONVERT(float, MTP), 0), 1))
                             FROM dbo.SIDET WHERE LTRIM(RTRIM(BCODE)) = :bcode
                               AND COALESCE(JOURMODE,'') <> '0' AND COALESCE(CANCELED,'') <> 'Y'), 0) AS QTY
            """,
            {"bcode": BCODE},
        )[0]["QTY"],
    }


def _lines_are(lines: list[dict[str, Any]], want: list[tuple[int, str, float, float]]) -> bool:
    return len(lines) == len(want) and all(
        ln["LINE"] == no and ln["BCODE"] == bcode and ln["CANCELED"] != "Y"
        and _near(ln["QTY"], qty) and _near(ln["AMOUNT"], amount)
        for ln, (no, bcode, qty, amount) in zip(lines, want)
    )


def check_parts9(state: dict[str, Any]) -> bool:
    """Refuse unless PARTS9 is exactly as reviewed. True when it is already split."""
    from src.hq_receive.writers.receive_amend import assert_not_period_locked

    _require(len(state["head"]) == 1, f"found {len(state['head'])} PIMAS rows for {BILLNO}")
    head = state["head"][0]
    _require(
        _near(head["BEFORETAX"], BEFORETAX) and _near(head["TAX"], TAX) and _near(head["AFTERTAX"], NET),
        f"bill totals are not {BEFORETAX:,.2f} + {TAX:,.2f} = {NET:,.2f}",
    )
    _require(
        head["PAID"] == "Y" and head["VOUCNO2"] == VOUCNO,
        f"bill is not paid by {VOUCNO} (PAID={head['PAID']!r} VOUCNO2={head['VOUCNO2']!r})",
    )
    _require(head["CANCELED"] != "Y", "bill is canceled")
    _require("Y" not in (head["POSTED1"], head["POSTED2"], head["DONE"]), "bill is posted / closed")
    assert_not_period_locked(head["BILLDATE"])

    cns = state["credit_notes"]
    _require(
        len(cns) == 1 and cns[0]["BILLNO"] == CN_BILLNO and cns[0]["VOUCNO2"] == VOUCNO
        and _near(cns[0]["TAX"], CN_TAX) and _near(cns[0]["AFTERTAX"], CN_NET) and _near(cns[0]["QTY"], CN_QTY),
        f"linked documents are not exactly {CN_BILLNO} ({CN_QTY:g} pcs, {CN_NET:,.2f}): {cns}",
    )
    _require(
        not state["vendor_cn_bills"],
        f"{VENDOR_CN_NO} is already a separate PARTS9 bill: {state['vendor_cn_bills']}",
    )
    _require(len(state["product"]) == 1, f"found {len(state['product'])} ICMAS rows for {BCODE}")
    if _lines_are(state["lines"], NEW_LINES) and head["LINES"] == 2:
        return True
    _require(_lines_are(state["lines"], OLD_LINES), f"bill lines are not as reviewed: {state['lines']}")
    _require(
        _near(state["product"][0]["QTYOH2"], float(state["ledger_qty"])),
        f"on-hand {state['product'][0]['QTYOH2']:g} differs from the stock ledger {state['ledger_qty']:g}; "
        "any PIDET write would move stock, so fix the stock first",
    )
    return False


def split_parts9(conn) -> None:
    """Split the line inside the caller's transaction; raise (= roll back) on any side effect."""
    before = read_state(conn, lock=True)
    if check_parts9(before):
        return
    for sql in (
        f"UPDATE dbo.PIDET SET QTY = 10, PRICE = 2800 WHERE {_BILL} AND CONVERT(int, LINE) = 10",
        f"""
        INSERT INTO dbo.PIDET (
          JOURMODE, JOURTYPE, JOURDATE, BILLTYPE, BILLDATE, BILLNO, LINE, ITEMNO, BCODE, PCODE, MCODE,
          DETAIL, WHNUMBER, LOCATION1, STATUS, SERIAL, TAXIC, EXMPT, ISVAT, QTY, UI, MTP, PRICE, VAT,
          AMOUNT, ACCTNO, PAID, DONE, CANCELED)
        SELECT JOURMODE, JOURTYPE, JOURDATE, BILLTYPE, BILLDATE, BILLNO, 20, 2, BCODE, PCODE, MCODE,
          DETAIL, WHNUMBER, LOCATION1, STATUS, SERIAL, TAXIC, 'N', ISVAT, 1, UI, MTP, 0, VAT,
          0, ACCTNO, PAID, DONE, CANCELED
        FROM dbo.PIDET WHERE {_BILL} AND CONVERT(int, LINE) = 10
        """,
        f"UPDATE dbo.PIMAS SET LINES = 2 WHERE {_BILL}",
    ):
        res = conn.execute(text(sql), _PARAMS)
        _require(res.rowcount == 1, f"expected 1 row, got {res.rowcount}: {' '.join(sql.split())[:60]}")

    after = read_state(conn)
    _require(_lines_are(after["lines"], NEW_LINES), f"unexpected lines after write: {after['lines']}")
    _require(
        after["head"] == [{**before["head"][0], "LINES": 2}], "bill header changed beyond LINES"
    )
    _require(after["credit_notes"] == before["credit_notes"], "credit note changed")
    _require(after["product"] == before["product"], "stock or product cost moved")


def overlay_lines(receipt: dict[str, Any]) -> list[dict[str, Any]]:
    """New overlay lines, or refuse when the overlay bill is not as reviewed."""
    from src.hq_receive.calc import compute_totals

    lines = receipt.get("lines") or []
    _require(
        receipt.get("kcw_billno") == KBN and receipt.get("pimas_billno") == BILLNO
        and _near(receipt.get("net"), NET),
        "overlay receipt is not the reviewed bill",
    )
    _require(
        [(int(ln["line_no"]), ln["bcode"]) for ln in lines] == [(10, BCODE)]
        and _near(lines[0]["qty"], 11) and _near(lines[0]["amount"], BEFORETAX),
        "overlay lines are not as reviewed",
    )

    def line(no: int, qty: float, cost: float, amount: float) -> dict[str, Any]:
        return {
            **lines[0], "line_no": no, "qty": qty, "bill_qty": qty, "received_qty": qty,
            "cost": cost, "unit_cost_4dp": cost, "amount": amount, "line_base_2dp": amount,
        }

    new = [line(10, 10.0, PAID_PRICE, BEFORETAX), line(20, 1.0, 0.0, 0.0)]
    totals = compute_totals([dict(ln) for ln in new], receipt)
    _require(
        _near(totals["net"], NET) and _near(totals["tax"], TAX), f"overlay totals would change: {totals['net']}"
    )
    return new


def save_overlay(receipt: dict[str, Any], lines: list[dict[str, Any]], *, approved_by: str) -> None:
    from src.hq_receive import service

    new_receipt = {**receipt, "lines": lines}
    service._save_amendment_with_retry(
        RECEIPT_ID,
        body={},
        lines=lines,
        audit={
            "amendment_id": AMENDMENT_ID,
            "pimas_billno": BILLNO,
            "reason": f"แยกของแถม 10+1 ในบิลที่ชำระแล้ว ({VOUCNO}) ยอดสุทธิคงเดิม — อนุมัติโดย {approved_by}",
            "changes": service.amendment_changes(receipt, new_receipt),
            "before": service._receipt_snapshot(receipt),
            "after": service._receipt_snapshot(new_receipt),
            "parts9": {
                "old_aftertax": NET, "aftertax": NET, "beforetax": BEFORETAX, "tax": TAX,
                "stock_changes": [], "po_changes": [],
                "cost_changes": [{"bcode": BCODE, "old_cost": 2545.4545, "new_cost": PAID_PRICE}],
                "warnings": [
                    f"ใบลดหนี้ {CN_BILLNO} ทุนล่าสุดในสินค้า และใบโอน TFV6812-002 ไม่เปลี่ยน",
                    "รายงานกำไรย้อนหลังที่คิดทุนจากบิลนี้จะใช้ 2,800 แทน 2,545.4545",
                ],
            },
        },
        actor=approved_by,
        billno=BILLNO,
    )


def import_credit_note(*, approved_by: str) -> None:
    """Add the existing PARTS9 credit note to the overlay. Reads PARTS9, never writes it."""
    from src.hq_receive import db
    from src.hq_receive.legacy_adopt import adopt_legacy_pimas

    if db.find_credit_note_by_cn_billno(CN_BILLNO) is None:
        adopt_legacy_pimas(CN_BILLNO, actor=approved_by)


def link_vendor_credit_note(*, approved_by: str) -> None:
    """Put the vendor's document number on the imported credit note. Overlay only.

    Not service.fill_vendor_credit_note: that renames the PARTS9 bill, which is already paid.
    """
    from src.hq_receive import db

    cn = db.find_credit_note_by_cn_billno(CN_BILLNO)
    _require(cn is not None, f"{CN_BILLNO} is not in the overlay")
    if cn.get("vendor_cn_no") == VENDOR_CN_NO:
        return
    note = f"{VENDOR_CN_NO} เป็นรายการเดียวกับใบคืนเดิม {CN_BILLNO} — ยืนยันโดย {approved_by}"
    patch = {
        "vendor_cn_no": VENDOR_CN_NO,
        "vendor_cn_date": VENDOR_CN_DATE,
        "reason": " | ".join(x for x in (cn.get("reason"), note) if x),
        "updated_by": approved_by,
        "updated_at": db._now(),
    }
    cid = str(cn["credit_note_id"])
    # No in-memory fallback: if Supabase is down this must fail, not look saved.
    client = db.get_hq_receive_supabase_client()
    saved = db._first(db._table(client, "credit_notes").update(patch).eq("credit_note_id", cid).execute())
    _require((saved or {}).get("vendor_cn_no") == VENDOR_CN_NO, f"{VENDOR_CN_NO} was not saved; run again")
    db._MEMORY_CREDIT_NOTES[cid] = saved


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true", help="write; without it, only preview")
    parser.add_argument(
        "--split-bill", action="store_true", help="also split the free item in PARTS9 (changes 2025 cost)"
    )
    parser.add_argument("--approved-by", default="", help="who approved this (kept in history)")
    args = parser.parse_args(argv)
    approved_by = args.approved_by.strip()
    if args.apply and not approved_by:
        parser.error("--apply needs --approved-by")

    load_dotenv(REPO / ".env")
    load_dotenv("/home/hqadmin/projects/kcw-api/.env")  # stable checkout on hq-ubuntu-server

    from src.hq_receive import db, db_v2
    from src.hq_receive.config import get_hq_receive_settings
    from src.transfer.writers._engine import reader_engine_for_branch, writer_engine_for_branch

    with reader_engine_for_branch("hq").connect() as conn:
        state = read_state(conn)
    print("PIMAS  ", state["head"])
    print("PIDET  ", state["lines"])
    print("CN     ", state["credit_notes"])
    print("ICMAS  ", state["product"], "ledger qty:", state["ledger_qty"])
    done = check_parts9(state)

    receipt = db.get_receipt(RECEIPT_ID)
    status = str(receipt.get("status") or "")
    print("Overlay", {k: receipt.get(k) for k in ("kcw_billno", "status", "net", "vat")},
          [(ln["line_no"], ln["qty"], ln["cost"], ln["amount"]) for ln in receipt["lines"]])
    cn = db.find_credit_note_by_cn_billno(CN_BILLNO)
    print("Overlay CN", cn and {k: cn.get(k) for k in ("cn_billno", "vendor_cn_no", "status", "aftertax", "receipt_id")})
    _require(cn is None or cn.get("receipt_id") == RECEIPT_ID, f"{CN_BILLNO} is linked to another receipt")
    linked = bool(cn) and cn.get("vendor_cn_no") == VENDOR_CN_NO
    _require(
        cn is None or linked or cn.get("vendor_cn_no") in (None, "", CN_BILLNO),
        f"{CN_BILLNO} already has another vendor number: {(cn or {}).get('vendor_cn_no')}",
    )

    split_saved = done and status == "confirmed" and len(receipt["lines"]) == 2
    split = args.split_bill and not split_saved
    _require(
        split or split_saved or (not done and status in ("editing", "confirmed")),
        f"a split was started but not saved (overlay status {status!r}); run again with --split-bill",
    )
    relock = not split and status == "editing"
    if linked and not split and not relock:
        print("Credit note already imported and linked, and bill locked. Nothing to do.")
        return 0
    if split:
        lines = overlay_lines(receipt)
        # "confirming" is only valid when an earlier run wrote PARTS9 but not the overlay.
        _require(
            status == "editing" or (done and status == "confirming"),
            f"overlay status is {status!r}; unlock the bill (ปลดล็อกแก้ไข) first",
        )
        print("PLAN    line 10: 11 @ 2,545.4545 -> 10 @ 2,800 = 28,000 | line 20: 1 @ 0 | net stays 29,960")
    else:
        print("PLAN    purchase bill and its cost stay as they are; PARTS9 is not written")
    if cn is None:
        print(f"PLAN    import {CN_BILLNO} ({CN_QTY:g} pcs, {CN_NET:,.2f}) into the overlay; no stock cut")
    if not linked:
        print(f"PLAN    link vendor credit note {VENDOR_CN_NO} ({VENDOR_CN_DATE}) to {CN_BILLNO}; overlay only")
    if relock:
        print("PLAN    lock the bill again (editing -> confirmed)")
    if not args.apply:
        print("PREVIEW ONLY. Nothing written.")
        return 0

    if split:
        _require(get_hq_receive_settings().write_enabled, "HQ_RECEIVE_PIMAS_WRITE_ENABLED is off")
        db_v2.assert_amendment_log_ready()
        if status == "editing":
            db_v2.claim_amend(RECEIPT_ID, actor=approved_by)
        try:
            with writer_engine_for_branch("hq").begin() as conn:
                split_parts9(conn)
        except BaseException:
            if status == "editing":
                db_v2.release_amend_claim(RECEIPT_ID, actor=approved_by)
            raise
        save_overlay(receipt, lines, approved_by=approved_by)
        print("APPLIED. PARTS9 and overlay split; history row", AMENDMENT_ID)
    # After the split, so a failure here is fixed by running again: only these steps are left to do.
    import_credit_note(approved_by=approved_by)
    link_vendor_credit_note(approved_by=approved_by)
    print("APPLIED. Credit note", CN_BILLNO, "is in the overlay, linked to", VENDOR_CN_NO)
    if relock:
        db_v2.lock_receipt(RECEIPT_ID, actor=approved_by)
        print("APPLIED. Bill locked again")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
