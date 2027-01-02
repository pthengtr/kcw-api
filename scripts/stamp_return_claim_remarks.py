#!/usr/bin/env python3
"""Stamp internal KCCN/KCWN/KCDN into PIMAS.REMARKS; report vendor-in-NOTENO rows.

Targets active PARTS9 rows whose BILLNO is still the internal KCW id
(KCCN/7KCCN/KCWN/7KCWN/KCDN/7KCDN…). REMARKS-only by default — never touches
BILLNO / NOTENO / stock / payment.

Also reports rows that still hold a vendor document number in NOTENO (legacy
Kacc9 / old stamp path). Pass --migrate-noteno with --apply to rename BILLNO
to the truncated NOTENO (by ``PIMAS.ID``), keep the internal id in REMARKS, and
clear NOTENO. When the vendor BILLNO is already taken (shared NOTENO across
multiple docs, or an existing PARTS9 row), clears NOTENO only and keeps the
internal BILLNO.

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

from src.hq_receive.legacy_text import (
    clean_vendor_billno,
    classify_remarks_stamp,
    format_pimas_remarks,
    normalize_return_claim_docno,
    parse_internal_docno_from_remarks,
)
from src.transfer.writers._engine import writer_engine_for_branch

_SCAN_SQL = text(
    """
    SELECT
      ID,
      LTRIM(RTRIM(BILLNO)) AS BILLNO,
      LTRIM(RTRIM(ACCTNO)) AS ACCTNO,
      LTRIM(RTRIM(COALESCE(NOTENO, ''))) AS NOTENO,
      LTRIM(RTRIM(COALESCE(REMARKS, ''))) AS REMARKS,
      BILLDATE,
      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE, '')))) AS BILLTYPE,
      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BOOKNO, '')))) AS BOOKNO,
      LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED, '')))) AS CANCELED
    FROM dbo.PIMAS WITH (NOLOCK)
    WHERE (
      LTRIM(RTRIM(BILLNO)) LIKE 'KCCN%'
      OR LTRIM(RTRIM(BILLNO)) LIKE '7KCCN%'
      OR LTRIM(RTRIM(BILLNO)) LIKE 'KCWN%'
      OR LTRIM(RTRIM(BILLNO)) LIKE '7KCWN%'
      OR LTRIM(RTRIM(BILLNO)) LIKE 'KCDN%'
      OR LTRIM(RTRIM(BILLNO)) LIKE '7KCDN%'
    )
      AND ISNULL(CANCELED, 'N') <> 'Y'
    ORDER BY BILLDATE DESC, BILLNO, ACCTNO, ID
    """
)

_UPDATE_REMARKS_SQL = text(
    """
    UPDATE dbo.PIMAS
    SET REMARKS = :remarks
    WHERE ID = :id
      AND ISNULL(CANCELED, 'N') <> 'Y'
    """
)

_MIGRATE_SQL = text(
    """
    UPDATE dbo.PIMAS
    SET BILLNO = :new_bn,
        REMARKS = :remarks,
        NOTENO = NULL,
        NOTEDATE = NULL
    WHERE ID = :id
      AND ISNULL(CANCELED, 'N') <> 'Y'
    """
)

_CLEAR_NOTENO_SQL = text(
    """
    UPDATE dbo.PIMAS
    SET REMARKS = :remarks,
        NOTENO = NULL,
        NOTEDATE = NULL
    WHERE ID = :id
      AND ISNULL(CANCELED, 'N') <> 'Y'
    """
)

_MIGRATE_PIDET_SQL = text(
    """
    UPDATE dbo.PIDET
    SET BILLNO = :new_bn
    WHERE LTRIM(RTRIM(BILLNO)) = :old_bn
      AND (
        LTRIM(RTRIM(COALESCE(ACCTNO,''))) = :acct
        OR LTRIM(RTRIM(COALESCE(ACCTNO,''))) = ''
      )
    """
)

_COUNT_BILLNO_SQL = text(
    """
    SELECT COUNT(*) AS N
    FROM dbo.PIMAS WITH (UPDLOCK, HOLDLOCK)
    WHERE LTRIM(RTRIM(BILLNO)) = :b
      AND ISNULL(CANCELED, 'N') <> 'Y'
    """
)


def _classify(row: dict[str, Any]) -> dict[str, Any]:
    billno = str(row.get("BILLNO") or "").strip()
    internal = normalize_return_claim_docno(billno)
    base = {
        "id": row.get("ID"),
        "billno": billno,
        "acctno": str(row.get("ACCTNO") or "").strip(),
        "noteno": str(row.get("NOTENO") or "").strip(),
        "remarks": str(row.get("REMARKS") or "").strip(),
        "billdate": row.get("BILLDATE"),
        "billtype": str(row.get("BILLTYPE") or "").strip(),
        "bookno": str(row.get("BOOKNO") or "").strip(),
        "internal": internal,
    }
    if not internal:
        return {**base, "action": "skip_not_internal", "reason": "BILLNO not KCCN/KCWN/KCDN form"}
    when = row.get("BILLDATE") or date.today()
    target = format_pimas_remarks(internal, when, current=row.get("REMARKS"))
    action = classify_remarks_stamp(kcw_billno=internal, current_remarks=row.get("REMARKS"))
    if action == "skip_same":
        out = {**base, "action": "skip_same", "reason": "already stamped", "target_remarks": target}
    elif action == "conflict":
        have = parse_internal_docno_from_remarks(row.get("REMARKS"))
        out = {
            **base,
            "action": "conflict",
            "reason": f"remarks already has different id: {have}",
            "target_remarks": target,
        }
    else:
        out = {
            **base,
            "action": "plan",
            "reason": "stamp internal id into REMARKS",
            "target_remarks": target,
        }
    if base["noteno"]:
        vendor = clean_vendor_billno(base["noteno"])
        out["noteno_vendor"] = vendor
        out["migrate_candidate"] = bool(vendor) and vendor.upper() != billno.upper()
    else:
        out["migrate_candidate"] = False
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Write PIMAS.REMARKS (and migrate if set)")
    parser.add_argument(
        "--migrate-noteno",
        action="store_true",
        help="Also rename BILLNO from NOTENO and clear NOTENO (use with --apply)",
    )
    parser.add_argument("--limit", type=int, default=0, help="Cap rows (0 = all)")
    parser.add_argument("--acctno", default="", help="Limit to one ACCTNO")
    parser.add_argument("--billno", default="", help="Limit to one BILLNO")
    parser.add_argument("--since", default="", help="Only BILLDATE on/after YYYY-MM-DD")
    args = parser.parse_args()

    engine = writer_engine_for_branch("hq")
    with engine.connect() as conn:
        rows = [dict(r) for r in conn.execute(_SCAN_SQL).mappings().all()]

    if args.acctno.strip():
        want = args.acctno.strip().upper()
        rows = [r for r in rows if str(r.get("ACCTNO") or "").strip().upper() == want]
    if args.billno.strip():
        want = args.billno.strip().upper()
        rows = [r for r in rows if str(r.get("BILLNO") or "").strip().upper() == want]
    if args.since.strip():
        since = date.fromisoformat(args.since.strip()[:10])
        filtered = []
        for r in rows:
            bd = r.get("BILLDATE")
            if bd is None:
                continue
            d = bd.date() if hasattr(bd, "date") else bd
            if d >= since:
                filtered.append(r)
        rows = filtered
    if args.limit and args.limit > 0:
        rows = rows[: int(args.limit)]

    classified = [_classify(r) for r in rows]
    planned = [c for c in classified if c["action"] == "plan"]
    skipped = [c for c in classified if c["action"] == "skip_same"]
    conflicts = [c for c in classified if c["action"] == "conflict"]
    with_note = [c for c in classified if c.get("noteno")]
    migrate = [c for c in with_note if c.get("migrate_candidate")]

    mode = "APPLY" if args.apply else "DRY RUN"
    print(
        f"Scanned {len(classified)} — plan_remarks={len(planned)} "
        f"skip_same={len(skipped)} conflict={len(conflicts)} "
        f"with_noteno={len(with_note)} migrate_candidates={len(migrate)} — {mode}"
    )
    for row in planned[:25]:
        print(
            f"  PLAN {row['billno']} acct={row['acctno']}  "
            f"{row['remarks']!r} -> {row.get('target_remarks')!r}"
        )
    if len(planned) > 25:
        print(f"  ... and {len(planned) - 25} more planned")
    if with_note:
        print(f"NOTENO set (legacy vendor-in-note): {len(with_note)}")
        for row in with_note[:20]:
            print(
                f"  NOTE {row['billno']} acct={row['acctno']} "
                f"NOTENO={row['noteno']!r} migrate={row.get('migrate_candidate')}"
            )
        if len(with_note) > 20:
            print(f"  ... and {len(with_note) - 20} more with NOTENO")

    if not args.apply:
        return 0

    ok = 0
    failed: list[str] = []
    for row in planned:
        try:
            if row.get("id") is None:
                raise RuntimeError("missing PIMAS.ID")
            with engine.begin() as conn:
                updated = conn.execute(
                    _UPDATE_REMARKS_SQL,
                    {
                        "remarks": row["target_remarks"],
                        "id": int(row["id"]),
                    },
                )
                if updated.rowcount != 1:
                    raise RuntimeError(f"rowcount={updated.rowcount}")
            print(
                f"  OK REMARKS id={row['id']} {row['billno']} acct={row['acctno']} "
                f"-> {row['target_remarks']!r}"
            )
            ok += 1
        except Exception as exc:  # noqa: BLE001
            failed.append(f"{row['billno']}/{row['acctno']}: {exc}")
            print(f"  FAIL {row['billno']}: {exc}")

    migrated = 0
    cleared = 0
    if args.migrate_noteno:
        # Newest first so shared vendor NOTENO prefers the latest doc for BILLNO.
        migrate_sorted = sorted(
            migrate,
            key=lambda r: (str(r.get("billdate") or ""), int(r.get("id") or 0)),
            reverse=True,
        )
        claimed_targets: set[str] = set()
        for row in migrate_sorted:
            vendor = row.get("noteno_vendor") or clean_vendor_billno(row["noteno"])
            remarks = format_pimas_remarks(
                row["internal"] or row["billno"], row.get("billdate"), current=row["remarks"]
            )
            if row["action"] == "conflict":
                print(f"  SKIP MIGRATE {row['billno']}: {row['reason']}")
                continue
            if row.get("id") is None:
                failed.append(f"migrate {row['billno']}: missing PIMAS.ID")
                print(f"  FAIL MIGRATE {row['billno']}: missing PIMAS.ID")
                continue
            try:
                with engine.begin() as conn:
                    tgt = vendor.upper()
                    can_rename = bool(vendor) and tgt not in claimed_targets
                    if can_rename:
                        clash = conn.execute(
                            text(
                                """
                                SELECT TOP 1 LTRIM(RTRIM(BILLNO)) AS BILLNO
                                FROM dbo.PIMAS WITH (UPDLOCK, HOLDLOCK)
                                WHERE LTRIM(RTRIM(BILLNO)) = :b
                                  AND ISNULL(CANCELED, 'N') <> 'Y'
                                """
                            ),
                            {"b": vendor},
                        ).mappings().first()
                        if clash:
                            can_rename = False
                    if can_rename:
                        # Only rewrite PIDET when this BILLNO is unique (shared
                        # BILLNO would move another header's lines).
                        n = int(
                            (conn.execute(_COUNT_BILLNO_SQL, {"b": row["billno"]}).mappings().first() or {}).get("N")
                            or 0
                        )
                        if n != 1:
                            can_rename = False
                    if can_rename:
                        conn.execute(
                            _MIGRATE_PIDET_SQL,
                            {
                                "new_bn": vendor,
                                "old_bn": row["billno"],
                                "acct": row["acctno"],
                            },
                        )
                        updated = conn.execute(
                            _MIGRATE_SQL,
                            {
                                "new_bn": vendor,
                                "remarks": remarks,
                                "id": int(row["id"]),
                            },
                        )
                        if updated.rowcount != 1:
                            raise RuntimeError(f"rowcount={updated.rowcount}")
                        claimed_targets.add(tgt)
                        print(
                            f"  OK MIGRATE id={row['id']} {row['billno']} acct={row['acctno']} "
                            f"-> BILLNO={vendor} REMARKS={remarks!r} NOTENO cleared"
                        )
                        migrated += 1
                    else:
                        # Target taken / ambiguous: still clear wrong NOTENO and
                        # keep internal BILLNO + REMARKS stamp.
                        updated = conn.execute(
                            _CLEAR_NOTENO_SQL,
                            {"remarks": remarks, "id": int(row["id"])},
                        )
                        if updated.rowcount != 1:
                            raise RuntimeError(f"clear rowcount={updated.rowcount}")
                        print(
                            f"  OK CLEAR_NOTE id={row['id']} {row['billno']} acct={row['acctno']} "
                            f"keep BILLNO, REMARKS={remarks!r}, NOTENO cleared "
                            f"(target {vendor!r} unavailable)"
                        )
                        cleared += 1
            except Exception as exc:  # noqa: BLE001
                failed.append(f"migrate {row['billno']}/{row['acctno']}: {exc}")
                print(f"  FAIL MIGRATE {row['billno']}: {exc}")

    print(
        f"Applied remarks: {ok}  migrated: {migrated}  "
        f"cleared_noteno_only: {cleared}  failed: {len(failed)}"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
