#!/usr/bin/env python3
"""Restore overlay vendor bill numbers that PARTS9 import stored as pay-note NOTENO.

Older ดึงบิลจาก PARTS9 copied PIMAS.NOTENO into hq_receive.receipts.vendor_billno.
On new-shape bills NOTENO is the shared ใบวางบิล label; the creditor invoice is
PIMAS.BILLNO. Current adopt already keeps those columns apart. This backfill only
rewrites overlay vendor_billno / doc_no when they still equal that pay-note label.

Never writes PARTS9, payments, stock, cost, VAT, or bill totals.

Dry-run by default; pass --apply to write Supabase.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")
load_dotenv(Path("/home/hqadmin/projects/kcw-api/.env"))

from sqlalchemy import text

from src.hq_receive.db import _now, _rows, _table, get_hq_receive_supabase_client
from src.hq_receive.legacy_text import plan_imported_pay_note_vendor_fix
from src.transfer.writers._engine import reader_engine_for_branch

_PIMAS_SQL = text(
    """
    SELECT LTRIM(RTRIM(BILLNO)) AS BILLNO,
           LTRIM(RTRIM(ACCTNO)) AS ACCTNO,
           LTRIM(RTRIM(COALESCE(NOTENO, ''))) AS NOTENO,
           LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(PAID, '')))) AS PAID,
           CONVERT(float, COALESCE(AFTERTAX, 0)) AS AFTERTAX,
           CONVERT(float, COALESCE(TAX, 0)) AS TAX
    FROM dbo.PIMAS WITH (NOLOCK)
    WHERE LTRIM(RTRIM(BILLNO)) = :bn
    """
)


def _live_receipts() -> list[dict[str, Any]]:
    client = get_hq_receive_supabase_client()
    rows: list[dict[str, Any]] = []
    start = 0
    page = 1000
    while True:
        chunk = _rows(
            _table(client, "receipts")
            .select(
                "receipt_id,status,kcw_billno,pimas_billno,vendor_acctno,"
                "vendor_billno,doc_no,net,vat,notes"
            )
            .neq("status", "canceled")
            .range(start, start + page - 1)
            .execute()
        )
        if not chunk:
            break
        rows.extend(chunk)
        if len(chunk) < page:
            break
        start += page
    return rows


def _pimas_header(conn, billno: str) -> dict[str, Any] | None:
    row = conn.execute(_PIMAS_SQL, {"bn": billno}).mappings().first()
    return dict(row) if row else None


def planned_fixes(conn, receipts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for rec in receipts:
        billno = str(rec.get("pimas_billno") or "").strip()
        if not billno:
            continue
        head = _pimas_header(conn, billno)
        if not head:
            continue
        patch = plan_imported_pay_note_vendor_fix(
            overlay_vendor_billno=rec.get("vendor_billno"),
            overlay_doc_no=rec.get("doc_no"),
            pimas_billno=head.get("BILLNO"),
            pimas_noteno=head.get("NOTENO"),
        )
        if not patch:
            continue
        out.append(
            {
                "receipt": rec,
                "pimas": head,
                "patch": patch,
            }
        )
    return out


def _collision(receipts: list[dict[str, Any]], *, acct: str, vendor: str, receipt_id: str) -> str | None:
    want_acct = acct.strip().upper()
    want_vendor = vendor.strip().upper()
    for rec in receipts:
        if str(rec.get("receipt_id") or "") == receipt_id:
            continue
        if str(rec.get("status") or "") == "canceled":
            continue
        if str(rec.get("vendor_acctno") or "").strip().upper() != want_acct:
            continue
        if str(rec.get("vendor_billno") or "").strip().upper() == want_vendor:
            return str(rec.get("kcw_billno") or rec.get("receipt_id") or "")
    return None


def apply_fix(client, item: dict[str, Any]) -> None:
    rec = item["receipt"]
    patch = item["patch"]
    body = {
        "vendor_billno": patch["vendor_billno"],
        "updated_at": _now(),
    }
    if "doc_no" in patch:
        body["doc_no"] = patch["doc_no"]
    updated = _rows(
        _table(client, "receipts")
        .update(body)
        .eq("receipt_id", rec["receipt_id"])
        .eq("vendor_billno", rec.get("vendor_billno"))
        .execute()
    )
    if not updated:
        raise RuntimeError(
            f"{rec.get('kcw_billno')}: overlay vendor_billno changed before write"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Write overlay vendor_billno / doc_no")
    args = parser.parse_args()

    receipts = _live_receipts()
    engine = reader_engine_for_branch("hq")
    with engine.connect() as conn:
        items = planned_fixes(conn, receipts)

    mode = "APPLY" if args.apply else "DRY RUN"
    print(f"Found {len(items)} imported bill(s) with pay-note vendor_billno — {mode}")
    for item in items:
        rec = item["receipt"]
        head = item["pimas"]
        patch = item["patch"]
        clash = _collision(
            receipts,
            acct=str(rec.get("vendor_acctno") or ""),
            vendor=patch["vendor_billno"],
            receipt_id=str(rec.get("receipt_id") or ""),
        )
        flag = f" COLLISION {clash}" if clash else ""
        print(
            f"  {rec.get('kcw_billno')} {rec.get('vendor_acctno')} "
            f"{rec.get('status')} {patch['old_vendor_billno']} -> {patch['vendor_billno']} "
            f"(PARTS9 BILLNO {head.get('BILLNO')} NOTENO {head.get('NOTENO')} "
            f"PAID {head.get('PAID')} AFTERTAX {head.get('AFTERTAX')} TAX {head.get('TAX')})"
            f"{flag}"
        )
        if clash:
            return 2

    if not args.apply:
        return 0

    client = get_hq_receive_supabase_client()
    for item in items:
        apply_fix(client, item)
        print(f"  wrote {item['receipt'].get('kcw_billno')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
