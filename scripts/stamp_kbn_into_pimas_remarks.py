#!/usr/bin/env python3
"""Stamp overlay KBN/BN into PIMAS.REMARKS for existing HQ-receive bills.

Source of truth is Supabase hq_receive.receipts (kcw_billno + pimas_billno).
PARTS9 update is REMARKS only — never BILLNO / NOTENO / stock / payment fields.

Dry-run by default; pass --apply to write.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")
load_dotenv(Path("/home/hqadmin/projects/kcw-api/.env"))

from sqlalchemy import text

from src.hq_receive.db import _rows, _table, get_hq_receive_supabase_client
from src.hq_receive.legacy_text import (
    classify_remarks_stamp,
    format_pimas_remarks,
    normalize_kcw_billno,
)
from src.transfer.writers._engine import writer_engine_for_branch

_STATUSES = ("confirmed", "editing")

_PIMAS_SQL = text(
    """
    SELECT
      LTRIM(RTRIM(BILLNO)) AS BILLNO,
      LTRIM(RTRIM(COALESCE(REMARKS, ''))) AS REMARKS,
      BILLDATE,
      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED, '')))) AS CANCELED,
      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE, '')))) AS BILLTYPE
    FROM dbo.PIMAS WITH (NOLOCK)
    WHERE LTRIM(RTRIM(BILLNO)) = :bn
      AND LTRIM(RTRIM(ACCTNO)) = :acct
    """
)

_UPDATE_SQL = text(
    """
    UPDATE dbo.PIMAS
    SET REMARKS = :remarks
    WHERE LTRIM(RTRIM(BILLNO)) = :bn
      AND LTRIM(RTRIM(ACCTNO)) = :acct
      AND LTRIM(RTRIM(COALESCE(REMARKS, ''))) = :current
      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE, '')))) = '1'
      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED, '')))) <> 'Y'
    """
)


def _overlay_candidates(
    *,
    acctno: str = "",
    billno: str = "",
    limit: int = 0,
) -> list[dict[str, Any]]:
    client = get_hq_receive_supabase_client()
    out: list[dict[str, Any]] = []
    start = 0
    page = 1000
    while True:
        q = (
            _table(client, "receipts")
            .select(
                "receipt_id,short_id,status,kcw_billno,pimas_billno,"
                "vendor_acctno,receive_date,vendor_bill_date,confirmed_at"
            )
            .in_("status", list(_STATUSES))
            .not_.is_("kcw_billno", "null")
            .not_.is_("pimas_billno", "null")
            .range(start, start + page - 1)
        )
        if acctno:
            q = q.eq("vendor_acctno", acctno)
        rows = _rows(q.execute())
        if not rows:
            break
        for r in rows:
            kcw = normalize_kcw_billno(r.get("kcw_billno"))
            pimas = str(r.get("pimas_billno") or "").strip()
            if not kcw or not pimas:
                continue
            if billno and pimas != billno and str(r.get("kcw_billno") or "").strip() != billno:
                continue
            out.append(
                {
                    "receipt_id": str(r.get("receipt_id") or "").strip(),
                    "short_id": str(r.get("short_id") or "").strip(),
                    "status": str(r.get("status") or "").strip(),
                    "kcw_billno": kcw,
                    "pimas_billno": pimas,
                    "vendor_acctno": str(r.get("vendor_acctno") or "").strip(),
                    "receive_date": r.get("receive_date"),
                    "vendor_bill_date": r.get("vendor_bill_date"),
                    "confirmed_at": r.get("confirmed_at"),
                }
            )
            if limit and len(out) >= limit:
                return out
        if len(rows) < page:
            break
        start += page
    return out


def _pick_date(row: dict[str, Any], pimas_billdate: Any) -> object:
    for key in ("receive_date", "vendor_bill_date", "confirmed_at"):
        val = row.get(key)
        if val:
            return val
    return pimas_billdate or date.today()


def classify_overlay_vs_pimas(
    overlay: dict[str, Any],
    pimas: dict[str, Any] | None,
) -> dict[str, Any]:
    """Pure classifier for tests / dry-run reporting."""
    kcw = overlay["kcw_billno"]
    pimas_bn = overlay["pimas_billno"]
    base = {
        "kcw_billno": kcw,
        "pimas_billno": pimas_bn,
        "receipt_id": overlay.get("receipt_id"),
        "short_id": overlay.get("short_id"),
        "acctno": overlay.get("vendor_acctno"),
    }
    if not pimas:
        return {**base, "action": "missing", "reason": "no matching PIMAS"}
    if str(pimas.get("BILLTYPE") or "").strip() != "1":
        return {**base, "action": "missing", "reason": "not purchase BILLTYPE=1"}
    if str(pimas.get("CANCELED") or "").strip().upper() == "Y":
        return {**base, "action": "missing", "reason": "PIMAS canceled"}
    current = str(pimas.get("REMARKS") or "").strip()
    action = classify_remarks_stamp(kcw_billno=kcw, current_remarks=current)
    when = _pick_date(overlay, pimas.get("BILLDATE"))
    target = format_pimas_remarks(kcw, when, current=current)
    if action == "skip_same":
        return {
            **base,
            "action": "skip_same",
            "reason": "already stamped",
            "current_remarks": current,
            "target_remarks": target,
        }
    if action == "conflict":
        return {
            **base,
            "action": "conflict",
            "reason": f"remarks has different id or unreadable tax id: {current!r}",
            "current_remarks": current,
            "target_remarks": target,
        }
    return {
        **base,
        "action": "plan",
        "reason": "stamp KBN into REMARKS",
        "current_remarks": current,
        "target_remarks": target,
    }


def _fetch_pimas(conn, billno: str, acctno: str) -> dict[str, Any] | None:
    row = conn.execute(_PIMAS_SQL, {"bn": billno, "acct": acctno}).mappings().first()
    return dict(row) if row else None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Write PIMAS.REMARKS")
    parser.add_argument("--limit", type=int, default=0, help="Cap overlay rows (0 = all)")
    parser.add_argument("--acctno", default="", help="Limit to one vendor ACCTNO")
    parser.add_argument("--billno", default="", help="Limit to one pimas_billno or kcw_billno")
    args = parser.parse_args()

    overlays = _overlay_candidates(
        acctno=args.acctno.strip(),
        billno=args.billno.strip(),
        limit=max(0, int(args.limit or 0)),
    )
    engine = writer_engine_for_branch("hq")
    planned: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    conflicts: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []

    with engine.connect() as conn:
        for ov in overlays:
            pimas = _fetch_pimas(conn, ov["pimas_billno"], ov["vendor_acctno"])
            row = classify_overlay_vs_pimas(ov, pimas)
            action = row["action"]
            if action == "plan":
                planned.append(row)
            elif action == "skip_same":
                skipped.append(row)
            elif action == "conflict":
                conflicts.append(row)
            else:
                missing.append(row)

    mode = "APPLY" if args.apply else "DRY RUN"
    print(
        f"Overlay candidates: {len(overlays)} — planned={len(planned)} "
        f"skip_same={len(skipped)} conflict={len(conflicts)} missing={len(missing)} — {mode}"
    )
    for row in planned[:30]:
        print(
            f"  PLAN {row['pimas_billno']} <- {row['kcw_billno']}  "
            f"{row.get('current_remarks')!r} -> {row.get('target_remarks')!r}  "
            f"acct={row.get('acctno')} short={row.get('short_id')}"
        )
    if len(planned) > 30:
        print(f"  ... and {len(planned) - 30} more planned")
    if conflicts:
        print(f"Conflicts: {len(conflicts)}")
        for row in conflicts[:20]:
            print(f"  {row['pimas_billno']} {row['kcw_billno']}: {row['reason']}")
    if missing:
        print(f"Missing: {len(missing)}")
        for row in missing[:20]:
            print(f"  {row['pimas_billno']} {row['kcw_billno']}: {row['reason']}")

    if not args.apply or not planned:
        return 0

    ok = 0
    failed: list[str] = []
    for row in planned:
        bn = row["pimas_billno"]
        remarks = row["target_remarks"]
        try:
            with engine.begin() as conn:
                updated = conn.execute(_UPDATE_SQL, {"remarks": remarks, "bn": bn, "acct": row["acctno"], "current": row["current_remarks"]})
                if updated.rowcount != 1:
                    raise RuntimeError(f"rowcount={updated.rowcount}")
            print(f"  OK {bn} REMARKS={remarks!r}")
            ok += 1
        except Exception as exc:  # noqa: BLE001
            failed.append(f"{bn}: {exc}")
            print(f"  FAIL {bn}: {exc}")

    print(f"Applied: {ok}  failed: {len(failed)}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
