#!/usr/bin/env python3
"""Remove another creditor's products from HQ receive overlay lines.

Older ดึงบิลจาก PARTS9 copied PIDET by BILLNO alone. When two creditors reused
the same invoice number, the imported receipt kept its own header but also stored
the other bill's products. Search and adopt now key creditor + bill number.
This backfill rewrites only overlay lines that still contain those foreign items.

Proven bills (live PARTS9, 2026-12-31):
  KBN691200926  BM 0130  2016-01-08  net 3,700  mixed 7KTC 0130 items
  KBN691200927  BM 0133  2021-02-05  net 9,430  mixed 7KTC 0133 items

Never writes PARTS9, stock, cost, VAT, payments, or receipt header totals.
Refuses a bill that has putaway, barcode, claim, credit-note, or tax references.

Dry-run by default. Pass --apply --backup-dir DIR to write Supabase.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from sqlalchemy import text

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
load_dotenv(ROOT / ".env")
load_dotenv(Path("/home/hqadmin/projects/kcw-api/.env"))

from src.hq_receive.db import (  # noqa: E402
    _line_row,
    _rows,
    _table,
    get_hq_receive_supabase_client,
)
from src.hq_receive.db_v2 import record_amendment  # noqa: E402
from src.hq_receive.legacy_adopt import _fetch_pidet_lines, _fetch_pimas_header  # noqa: E402
from src.transfer.writers._engine import reader_engine_for_branch  # noqa: E402

ACTOR = "support-dup-billno-lines"
TARGETS = (
    {
        "kcw_billno": "KBN691200926",
        "vendor_acctno": "BM",
        "pimas_billno": "0130",
        "net": 3700.0,
        "bill_date": "2016-01-08",
    },
    {
        "kcw_billno": "KBN691200927",
        "vendor_acctno": "BM",
        "pimas_billno": "0133",
        "net": 9430.0,
        "bill_date": "2021-02-05",
    },
)
REF_TABLES = (
    ("putaway_logs", "receipt_id"),
    ("barcode_print_jobs", "receipt_id"),
    ("claims", "receipt_id"),
    ("credit_notes", "receipt_id"),
    ("tax_invoice_allocations", "receipt_id"),
    ("follow_ups", "receipt_id"),
)


def _codes(lines: list[dict[str, Any]]) -> list[str]:
    return [str(ln.get("bcode") or "").strip() for ln in lines if str(ln.get("bcode") or "").strip()]


def plan_line_repair(
    *,
    overlay_lines: list[dict[str, Any]],
    own_lines: list[dict[str, Any]],
    other_lines: list[dict[str, Any]],
) -> dict[str, Any] | None:
    """Return a repair plan when overlay lines mix another creditor's products.

    The overlay must contain every product of the receipt's own PARTS9 bill, plus
    at least one product that belongs only to the other creditor's same BILLNO.
    """
    own = set(_codes(own_lines))
    other = set(_codes(other_lines)) - own
    overlay = set(_codes(overlay_lines))
    foreign = sorted(overlay & other)
    if not own or not foreign:
        return None
    if not own <= overlay:
        return None
    if overlay - own - other:
        return None
    return {
        "foreign_bcodes": foreign,
        "keep_bcodes": sorted(own),
        "before": [
            {
                "line_no": ln.get("line_no"),
                "bcode": ln.get("bcode"),
                "qty": ln.get("qty"),
                "amount": ln.get("amount"),
            }
            for ln in overlay_lines
        ],
        "after": [
            {
                "line_no": ln.get("line_no"),
                "bcode": ln.get("bcode"),
                "qty": ln.get("qty"),
                "amount": ln.get("amount"),
            }
            for ln in own_lines
        ],
    }


def _receipt(client, kcw_billno: str) -> dict[str, Any]:
    rows = _rows(
        _table(client, "receipts")
        .select("*")
        .eq("kcw_billno", kcw_billno)
        .limit(5)
        .execute()
    )
    live = [r for r in rows if str(r.get("status") or "") != "canceled"]
    if len(live) != 1:
        raise SystemExit(f"{kcw_billno}: expected one live receipt, found {len(live)}")
    row = live[0]
    row["lines"] = _rows(
        _table(client, "lines")
        .select("*")
        .eq("receipt_id", row["receipt_id"])
        .order("line_no")
        .execute()
    )
    return row


def _refs(client, receipt_id: str) -> dict[str, int]:
    found: dict[str, int] = {}
    for table, col in REF_TABLES:
        rows = _rows(_table(client, table).select(col).eq(col, receipt_id).limit(20).execute())
        if rows:
            found[table] = len(rows)
    return found


def _other_creditor_lines(conn, billno: str, acctno: str, billdate: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        text(
            """
            SELECT LTRIM(RTRIM(ACCTNO)) AS ACCTNO,
                   CONVERT(varchar(10), BILLDATE, 23) AS BILLDATE
            FROM dbo.PIMAS WITH (NOLOCK)
            WHERE LTRIM(RTRIM(BILLNO)) = :bn
              AND LTRIM(RTRIM(ACCTNO)) <> :acct
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = '1'
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'
            """
        ),
        {"bn": billno, "acct": acctno},
    ).mappings().all()
    out: list[dict[str, Any]] = []
    for row in rows:
        lines = _fetch_pidet_lines(
            conn,
            billno,
            str(row.get("ACCTNO") or "").strip(),
            row.get("BILLDATE") or billdate,
        )
        out.extend(lines)
    return out


def _parts9_snapshot(conn, billno: str, acctno: str) -> dict[str, Any]:
    header = _fetch_pimas_header(conn, billno, acctno)
    paid = conn.execute(
        text(
            """
            SELECT LTRIM(RTRIM(COALESCE(PAID,''))) AS PAID
            FROM dbo.PIMAS WITH (NOLOCK)
            WHERE LTRIM(RTRIM(BILLNO)) = :bn
              AND LTRIM(RTRIM(ACCTNO)) = :acct
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'
            """
        ),
        {"bn": billno, "acct": acctno},
    ).scalar()
    return {
        "ACCTNO": header.get("ACCTNO"),
        "BILLNO": header.get("BILLNO"),
        "BILLDATE": str(header.get("BILLDATE") or "")[:10],
        "AFTERTAX": header.get("AFTERTAX"),
        "PAID": paid,
        "NOTENO": header.get("NOTENO"),
        "REMARKS": header.get("REMARKS"),
        "CANCELED": header.get("CANCELED"),
    }


def _stock_snapshot(conn, bcodes: list[str]) -> list[dict[str, Any]]:
    if not bcodes:
        return []
    params = {f"b{i}": code for i, code in enumerate(bcodes)}
    in_sql = ",".join(f":b{i}" for i in range(len(bcodes)))
    rows = conn.execute(
        text(
            f"""
            SELECT LTRIM(RTRIM(BCODE)) AS BCODE,
                   CONVERT(float, COALESCE(QTYOH2,0)) AS QTYOH2,
                   CONVERT(float, COALESCE(COSTNET,0)) AS COSTNET,
                   LTRIM(RTRIM(COALESCE(VENDOR,''))) AS VENDOR
            FROM dbo.ICMAS WITH (NOLOCK)
            WHERE LTRIM(RTRIM(BCODE)) IN ({in_sql})
            ORDER BY BCODE
            """
        ),
        params,
    ).mappings().all()
    return [dict(r) for r in rows]


def build_plans(client, conn) -> list[dict[str, Any]]:
    plans = []
    for target in TARGETS:
        receipt = _receipt(client, target["kcw_billno"])
        if str(receipt.get("vendor_acctno") or "").strip() != target["vendor_acctno"]:
            raise SystemExit(f"{target['kcw_billno']}: creditor changed")
        if str(receipt.get("pimas_billno") or "").strip() != target["pimas_billno"]:
            raise SystemExit(f"{target['kcw_billno']}: PARTS9 bill number changed")
        if abs(float(receipt.get("net") or 0) - float(target["net"])) > 0.009:
            raise SystemExit(f"{target['kcw_billno']}: header net changed")
        header = _fetch_pimas_header(conn, target["pimas_billno"], target["vendor_acctno"])
        if str(header.get("BILLDATE") or "")[:10] != target["bill_date"]:
            raise SystemExit(f"{target['kcw_billno']}: PARTS9 bill date changed")
        own = _fetch_pidet_lines(
            conn, target["pimas_billno"], target["vendor_acctno"], header.get("BILLDATE")
        )
        other = _other_creditor_lines(
            conn, target["pimas_billno"], target["vendor_acctno"], target["bill_date"]
        )
        plan = plan_line_repair(
            overlay_lines=list(receipt.get("lines") or []),
            own_lines=own,
            other_lines=other,
        )
        refs = _refs(client, receipt["receipt_id"])
        plans.append(
            {
                "target": target,
                "receipt": receipt,
                "header": header,
                "own_lines": own,
                "plan": plan,
                "refs": refs,
                "parts9": _parts9_snapshot(conn, target["pimas_billno"], target["vendor_acctno"]),
            }
        )
    return plans


def _apply_one(client, item: dict[str, Any]) -> None:
    receipt = item["receipt"]
    rid = receipt["receipt_id"]
    own = item["own_lines"]
    before_lines = list(receipt.get("lines") or [])
    amendment_id = None
    record_amendment(
        rid,
        {
            "pimas_billno": receipt.get("pimas_billno"),
            "reason": "ตัดรายการสินค้าของเจ้าหนี้อื่นที่ปนจากการดึงบิลเลขซ้ำ",
            "changes": [
                {
                    "field": "lines",
                    "removed_bcodes": item["plan"]["foreign_bcodes"],
                    "kept_bcodes": item["plan"]["keep_bcodes"],
                }
            ],
            "before": {
                "kcw_billno": receipt.get("kcw_billno"),
                "vendor_acctno": receipt.get("vendor_acctno"),
                "net": receipt.get("net"),
                "lines": item["plan"]["before"],
            },
            "after": {
                "kcw_billno": receipt.get("kcw_billno"),
                "vendor_acctno": receipt.get("vendor_acctno"),
                "net": receipt.get("net"),
                "lines": item["plan"]["after"],
            },
            "parts9": {"written": False, "header": item["parts9"]},
        },
        actor=ACTOR,
    )
    try:
        _table(client, "lines").delete().eq("receipt_id", rid).execute()
        rows = [_line_row(rid, int(ln["line_no"]), ln) for ln in own]
        _table(client, "lines").insert(rows).execute()
        _table(client, "receipts").update(
            {"updated_by": ACTOR, "updated_at": datetime.now(timezone.utc).isoformat()}
        ).eq("receipt_id", rid).execute()
    except Exception:
        _table(client, "lines").delete().eq("receipt_id", rid).execute()
        if before_lines:
            _table(client, "lines").insert(before_lines).execute()
        raise
    _ = amendment_id


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--backup-dir", default="")
    args = parser.parse_args()

    client = get_hq_receive_supabase_client()
    engine = reader_engine_for_branch("hq")
    with engine.connect() as conn:
        plans = build_plans(client, conn)
        bcodes = sorted(
            {
                code
                for item in plans
                for code in _codes(item["receipt"].get("lines") or []) + _codes(item["own_lines"])
            }
        )
        stock_before = _stock_snapshot(conn, bcodes)

    report = []
    for item in plans:
        receipt = item["receipt"]
        report.append(
            {
                "kcw_billno": receipt.get("kcw_billno"),
                "vendor_acctno": receipt.get("vendor_acctno"),
                "pimas_billno": receipt.get("pimas_billno"),
                "net": receipt.get("net"),
                "refs": item["refs"],
                "parts9": item["parts9"],
                "plan": item["plan"],
                "already_clean": item["plan"] is None,
            }
        )
    print(json.dumps({"apply": args.apply, "bills": report, "stock_before": stock_before}, ensure_ascii=False, indent=2, default=str))

    blocked = [item for item in plans if item["refs"]]
    if blocked:
        raise SystemExit("referenced lines present — not rewriting overlay")
    todo = [item for item in plans if item["plan"]]
    if not args.apply:
        print(f"dry-run: {len(todo)} bill(s) would be rewritten")
        return 0
    if not args.backup_dir:
        raise SystemExit("--backup-dir is required with --apply")
    backup = Path(args.backup_dir)
    backup.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    (backup / f"before-{stamp}.json").write_text(
        json.dumps({"bills": report, "stock_before": stock_before}, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    for item in todo:
        _apply_one(client, item)

    with engine.connect() as conn:
        stock_after = _stock_snapshot(conn, bcodes)
        parts9_after = [
            _parts9_snapshot(conn, t["pimas_billno"], t["vendor_acctno"]) for t in TARGETS
        ]
    if stock_after != stock_before:
        raise SystemExit("ICMAS stock or cost changed — investigate before continuing")
    after_receipts = [_receipt(client, t["kcw_billno"]) for t in TARGETS]
    (backup / f"after-{stamp}.json").write_text(
        json.dumps(
            {
                "receipts": [
                    {
                        "kcw_billno": r.get("kcw_billno"),
                        "net": r.get("net"),
                        "vat": r.get("vat"),
                        "lines": [
                            {
                                "line_no": ln.get("line_no"),
                                "bcode": ln.get("bcode"),
                                "qty": ln.get("qty"),
                                "amount": ln.get("amount"),
                            }
                            for ln in r.get("lines") or []
                        ],
                    }
                    for r in after_receipts
                ],
                "parts9_after": parts9_after,
                "stock_after": stock_after,
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        ),
        encoding="utf-8",
    )
    print(f"applied {len(todo)} bill(s); backup {backup}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
