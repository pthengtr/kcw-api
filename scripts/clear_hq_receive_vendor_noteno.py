#!/usr/bin/env python3
"""Clear leftover vendor-invoice NOTENO on HQ-receive BN* purchase bills.

HQ receive used to copy the supplier invoice into PIMAS.NOTENO. Pay-notes owns
that column now. This script nulls NOTENO/NOTEDATE on BN* bills whose current
NOTENO is not a live (non-canceled) PVMAS label for the same vendor.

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
# Feature worktrees often lack a local .env — fall back to the live checkout.
load_dotenv(Path("/home/hqadmin/projects/kcw-api/.env"))

from sqlalchemy import text

from src.pay_notes.parts9 import not_on_live_pay_note_sql
from src.transfer.writers._engine import writer_engine_for_branch

_LIST_SQL = text(
    f"""
    SELECT
      LTRIM(RTRIM(i.BILLNO)) AS BILLNO,
      LTRIM(RTRIM(i.ACCTNO)) AS ACCTNO,
      LTRIM(RTRIM(COALESCE(i.NOTENO, ''))) AS NOTENO,
      CONVERT(float, COALESCE(i.AFTERTAX, 0)) AS AFTERTAX,
      i.BILLDATE AS BILLDATE
    FROM dbo.PIMAS i WITH (NOLOCK)
    WHERE LTRIM(RTRIM(i.BILLNO)) LIKE 'BN%'
      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(i.BILLTYPE, '')))) = '1'
      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(i.CANCELED, '')))) <> 'Y'
      AND ISNULL(LTRIM(RTRIM(i.NOTENO)), '') <> ''
      AND {not_on_live_pay_note_sql("i")}
    ORDER BY i.BILLDATE DESC, i.BILLNO DESC
    """
)

_CLEAR_SQL = text(
    """
    UPDATE dbo.PIMAS
    SET NOTENO = NULL, NOTEDATE = NULL
    WHERE LTRIM(RTRIM(BILLNO)) = :bn
      AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE, '')))) = '1'
      AND LTRIM(RTRIM(COALESCE(NOTENO, ''))) = :n
    """
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Write PARTS9 changes")
    parser.add_argument("--limit", type=int, default=0, help="Cap rows (0 = all)")
    parser.add_argument("--acctno", default="", help="Limit to one vendor ACCTNO")
    args = parser.parse_args()

    engine = writer_engine_for_branch("hq")
    with engine.connect() as conn:
        rows = [dict(r) for r in conn.execute(_LIST_SQL).mappings().all()]

    if args.acctno:
        want = args.acctno.strip()
        rows = [r for r in rows if str(r.get("ACCTNO") or "").strip() == want]
    if args.limit and args.limit > 0:
        rows = rows[: args.limit]

    mode = "APPLY" if args.apply else "DRY RUN"
    print(f"Found {len(rows)} BN* bill(s) with free vendor-invoice NOTENO — {mode}")
    for row in rows[:30]:
        print(
            f"  {row['BILLNO']}  {row['ACCTNO']}  NOTENO={row['NOTENO']!r}  "
            f"AFTERTAX={row['AFTERTAX']}"
        )
    if len(rows) > 30:
        print(f"  ... and {len(rows) - 30} more")

    if not args.apply or not rows:
        return 0

    cleared = 0
    with engine.begin() as conn:
        for row in rows:
            result = conn.execute(
                _CLEAR_SQL,
                {
                    "bn": str(row["BILLNO"]).strip(),
                    "n": str(row["NOTENO"]).strip(),
                },
            )
            cleared += int(result.rowcount or 0)
    print(f"Cleared NOTENO/NOTEDATE on {cleared} bill(s).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
