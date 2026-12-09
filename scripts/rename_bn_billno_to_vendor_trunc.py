#!/usr/bin/env python3
"""Rename legacy HQ-receive BN* PIMAS.BILLNO to truncated vendor invoice.

New HQ-receive posts use right-13 supplier invoice as PARTS9 BILLNO (NOTENO blank)
and keep BN… only in Supabase kcw_billno. This migrates unpaid, note-free BN*
bills that still have BILLNO=BN… but a Supabase vendor_billno.

Per bill (one MSSQL transaction):
  PIDET.BILLNO, PIMAS.BILLNO, ICLOW.RCVDNO, credit-note PIMAS.PO
Then Supabase: receipts.pimas_billno + credit_notes.source_pimas_billno.

Dry-run by default; pass --apply to write.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")
load_dotenv(Path("/home/hqadmin/projects/kcw-api/.env"))

from sqlalchemy import text

from src.hq_receive.db import _rows, _table, get_hq_receive_supabase_client
from src.hq_receive.legacy_text import clean_vendor_billno, rcvdno_for_billno
from src.pay_notes.parts9 import not_on_live_pay_note_sql
from src.transfer.writers._engine import writer_engine_for_branch

_LIST_SQL = text(
    f"""
    SELECT
      LTRIM(RTRIM(i.BILLNO)) AS BILLNO,
      LTRIM(RTRIM(i.ACCTNO)) AS ACCTNO,
      LTRIM(RTRIM(COALESCE(i.NOTENO, ''))) AS NOTENO,
      LTRIM(RTRIM(COALESCE(i.VOUCNO2, ''))) AS VOUCNO2,
      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(i.PAID, '')))) AS PAID,
      CONVERT(float, COALESCE(i.AFTERTAX, 0)) AS AFTERTAX
    FROM dbo.PIMAS i WITH (NOLOCK)
    WHERE LTRIM(RTRIM(i.BILLNO)) LIKE 'BN%'
      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(i.BILLTYPE, '')))) = '1'
      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(i.CANCELED, '')))) <> 'Y'
      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(i.PAID, '')))) <> 'Y'
      AND ISNULL(LTRIM(RTRIM(i.VOUCNO2)), '') = ''
      AND {not_on_live_pay_note_sql("i")}
    ORDER BY i.BILLNO
    """
)


def _supabase_by_bn(billnos: list[str]) -> dict[str, dict]:
    client = get_hq_receive_supabase_client()
    out: dict[str, dict] = {}
    for i in range(0, len(billnos), 80):
        chunk = billnos[i : i + 80]
        for col in ("pimas_billno", "kcw_billno"):
            rows = _rows(
                _table(client, "receipts")
                .select("receipt_id,pimas_billno,kcw_billno,vendor_billno,status")
                .in_(col, chunk)
                .execute()
            )
            for r in rows:
                for key in (
                    str(r.get("pimas_billno") or "").strip(),
                    str(r.get("kcw_billno") or "").strip(),
                ):
                    if key.startswith("BN"):
                        out[key] = r
    return out


def _target_taken(conn, billno: str) -> bool:
    hit = conn.execute(
        text(
            """
            SELECT TOP 1 1
            FROM dbo.PIMAS WITH (UPDLOCK, HOLDLOCK)
            WHERE LTRIM(RTRIM(BILLNO)) = :b
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED, '')))) <> 'Y'
            """
        ),
        {"b": billno},
    ).scalar()
    return bool(hit)


def _rename_parts9(conn, old_bn: str, new_bn: str) -> dict[str, int]:
    pidet = conn.execute(
        text(
            """
            UPDATE dbo.PIDET
            SET BILLNO = :new
            WHERE LTRIM(RTRIM(BILLNO)) = :old
            """
        ),
        {"old": old_bn, "new": new_bn},
    ).rowcount
    pimas = conn.execute(
        text(
            """
            UPDATE dbo.PIMAS
            SET BILLNO = :new
            WHERE LTRIM(RTRIM(BILLNO)) = :old
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE, '')))) = '1'
            """
        ),
        {"old": old_bn, "new": new_bn},
    ).rowcount
    iclow = conn.execute(
        text(
            """
            UPDATE dbo.ICLOW
            SET RCVDNO = :new
            WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(RCVDNO, '')))) = :old
            """
        ),
        {"old": old_bn, "new": rcvdno_for_billno(new_bn)},
    ).rowcount
    cn_po = conn.execute(
        text(
            """
            UPDATE dbo.PIMAS
            SET PO = :new
            WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(PO, '')))) = :old
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE, '')))) = '2'
            """
        ),
        {"old": old_bn, "new": new_bn},
    ).rowcount
    return {
        "pidet": int(pidet or 0),
        "pimas": int(pimas or 0),
        "iclow": int(iclow or 0),
        "cn_po": int(cn_po or 0),
    }


def _rename_supabase(receipt_id: str, old_bn: str, new_bn: str) -> None:
    client = get_hq_receive_supabase_client()
    _table(client, "receipts").update({"pimas_billno": new_bn}).eq(
        "receipt_id", receipt_id
    ).execute()
    # Keep kcw_billno as the BN… identity when missing.
    row = _rows(
        _table(client, "receipts")
        .select("kcw_billno")
        .eq("receipt_id", receipt_id)
        .limit(1)
        .execute()
    )
    kcw = str((row[0] if row else {}).get("kcw_billno") or "").strip()
    if not kcw:
        _table(client, "receipts").update({"kcw_billno": old_bn}).eq(
            "receipt_id", receipt_id
        ).execute()
    try:
        _table(client, "credit_notes").update({"source_pimas_billno": new_bn}).eq(
            "source_pimas_billno", old_bn
        ).execute()
    except Exception:
        pass
    try:
        _table(client, "receipt_amendments").update({"pimas_billno": new_bn}).eq(
            "pimas_billno", old_bn
        ).execute()
    except Exception:
        pass


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Write PARTS9 + Supabase")
    parser.add_argument("--limit", type=int, default=0, help="Cap rows (0 = all)")
    parser.add_argument("--acctno", default="", help="Limit to one vendor ACCTNO")
    parser.add_argument("--billno", default="", help="Limit to one BN* BILLNO")
    args = parser.parse_args()

    engine = writer_engine_for_branch("hq")
    with engine.connect() as conn:
        rows = [dict(r) for r in conn.execute(_LIST_SQL).mappings().all()]

    if args.acctno:
        want = args.acctno.strip()
        rows = [r for r in rows if str(r.get("ACCTNO") or "").strip() == want]
    if args.billno:
        want = args.billno.strip()
        rows = [r for r in rows if str(r.get("BILLNO") or "").strip() == want]

    mapped = _supabase_by_bn([str(r["BILLNO"]).strip() for r in rows])
    planned: list[dict] = []
    skipped: list[str] = []
    with engine.connect() as conn:
        seen_targets: set[str] = set()
        for r in rows:
            old_bn = str(r["BILLNO"]).strip()
            sb = mapped.get(old_bn)
            if not sb:
                skipped.append(f"{old_bn}: no supabase receipt")
                continue
            trunc = clean_vendor_billno(sb.get("vendor_billno"))
            if not trunc:
                skipped.append(f"{old_bn}: empty vendor_billno")
                continue
            if trunc == old_bn:
                skipped.append(f"{old_bn}: already trunc form")
                continue
            if trunc in seen_targets:
                skipped.append(f"{old_bn}: duplicate trunc {trunc} in batch")
                continue
            if _target_taken(conn, trunc):
                skipped.append(f"{old_bn}: target {trunc} already in PIMAS")
                continue
            seen_targets.add(trunc)
            planned.append(
                {
                    "old": old_bn,
                    "new": trunc,
                    "acctno": str(r.get("ACCTNO") or "").strip(),
                    "receipt_id": str(sb.get("receipt_id") or "").strip(),
                    "vendor_full": str(sb.get("vendor_billno") or "").strip(),
                    "aftertax": r.get("AFTERTAX"),
                }
            )

    if args.limit and args.limit > 0:
        planned = planned[: args.limit]

    mode = "APPLY" if args.apply else "DRY RUN"
    print(f"Planned renames: {len(planned)} — {mode}")
    for row in planned[:25]:
        print(
            f"  {row['old']} -> {row['new']!r}  {row['acctno']}  "
            f"full={row['vendor_full']!r}  receipt={row['receipt_id'][:8]}"
        )
    if len(planned) > 25:
        print(f"  ... and {len(planned) - 25} more")
    if skipped:
        print(f"Skipped: {len(skipped)}")
        for line in skipped[:20]:
            print(f"  {line}")
        if len(skipped) > 20:
            print(f"  ... and {len(skipped) - 20} more")

    if not args.apply or not planned:
        return 0

    ok = 0
    failed: list[str] = []
    for row in planned:
        old_bn, new_bn, rid = row["old"], row["new"], row["receipt_id"]
        try:
            with engine.begin() as conn:
                if _target_taken(conn, new_bn):
                    raise RuntimeError(f"target {new_bn} taken")
                stats = _rename_parts9(conn, old_bn, new_bn)
                if stats["pimas"] != 1:
                    raise RuntimeError(f"pimas rowcount={stats['pimas']} stats={stats}")
            if rid:
                _rename_supabase(rid, old_bn, new_bn)
            print(f"  OK {old_bn} -> {new_bn} {stats}")
            ok += 1
        except Exception as exc:
            failed.append(f"{old_bn} -> {new_bn}: {exc}")
            print(f"  FAIL {old_bn} -> {new_bn}: {exc}")

    print(f"Renamed {ok}/{len(planned)}; failed {len(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
