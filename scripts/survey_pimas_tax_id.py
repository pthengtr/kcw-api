#!/usr/bin/env python3
"""Read-only survey of VAT purchase bills in HQ PARTS9 that lost or lack a TAX ID.

Writes nothing to PARTS9 or Supabase. See docs/hq-receive-tax-identity.md.

  python scripts/survey_pimas_tax_id.py --since 2026-11-01 --csv /tmp/tax_survey.csv
"""

from __future__ import annotations

import argparse
import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")
load_dotenv(Path("/home/hqadmin/projects/kcw-api/.env"))

from sqlalchemy import text

from src.hq_receive.legacy_text import (
    format_pimas_remarks,
    parse_internal_docno_from_remarks,
    parse_tax_id_from_remarks,
    remarks_has_tax_data,
)
from src.hq_receive.vendor_tax import (
    APMAS_TAX_SQL,
    party_tax_rows,
    resolve_tax_identity,
    same_name,
    snapshot_from_pimas,
)

_BILLS_SQL = text(
    """
    SELECT ID, LTRIM(RTRIM(BILLNO)) AS BILLNO, BILLDATE,
           LTRIM(RTRIM(COALESCE(BOOKNO,''))) AS BOOKNO,
           LTRIM(RTRIM(COALESCE(ACCTNO,''))) AS ACCTNO,
           LTRIM(RTRIM(COALESCE(ACCTNAME,''))) AS ACCTNAME,
           LTRIM(RTRIM(COALESCE(ADDR1,''))) AS ADDR1,
           LTRIM(RTRIM(COALESCE(ADDR2,''))) AS ADDR2,
           LTRIM(RTRIM(COALESCE(REMARKS,''))) AS REMARKS,
           CONVERT(float, COALESCE(TAX,0)) AS TAX
    FROM dbo.PIMAS WITH (NOLOCK)
    WHERE COALESCE(CANCELED,'N') <> 'Y'
      AND LTRIM(RTRIM(COALESCE(BOOKNO,''))) IN ('1','2','5','6')
      AND BILLDATE >= :since
    ORDER BY BILLDATE, ID
    """
)
_HISTORY_SQL = text(
    """
    SELECT DISTINCT LTRIM(RTRIM(ACCTNO)) AS ACCTNO,
           LTRIM(RTRIM(COALESCE(REMARKS,''))) AS REMARKS
    FROM dbo.PIMAS WITH (NOLOCK)
    WHERE COALESCE(CANCELED,'N') <> 'Y' AND REMARKS LIKE '%#%' AND BILLDATE >= :since
    """
)


def classify(bill: dict[str, Any], ident: dict[str, Any], history: set[str]) -> dict[str, Any] | None:
    """One survey row, or None when the bill needs no attention."""
    snap = snapshot_from_pimas(bill)
    remarks = str(bill.get("REMARKS") or "").strip()
    internal = parse_internal_docno_from_remarks(remarks) or ""
    cand = ident["tax_id"]
    reasons = [i for i in ident["issues"] if i != "branch_missing"]
    if snap["tax_id"]:
        if not cand or cand == snap["tax_id"]:
            return None
        reasons = ["tax_id_conflict"]
    else:
        if remarks_has_tax_data(remarks):
            reasons.append("remarks_unreadable")
        elif not internal:
            reasons.append("remarks_not_kcw_stamp")
        if cand:
            if not history:
                reasons.append("no_earlier_tax_id_for_vendor")
            elif history != {cand}:
                reasons.append("earlier_bills_have_other_tax_id")
            if not same_name(bill.get("ACCTNAME"), ident["acctname"] or ident["legal_name"]):
                reasons.append("bill_name_differs")
            if snap["branch_code"] and ident["branch_code"] and snap["branch_code"] != ident["branch_code"]:
                reasons.append("bill_branch_differs")
    return {
        "case": "review" if reasons else "recoverable",
        "pimas_id": bill.get("ID"),
        "acctno": bill.get("ACCTNO"),
        "billno": bill.get("BILLNO"),
        "billdate": str(bill.get("BILLDATE") or "")[:10],
        "bookno": bill.get("BOOKNO"),
        "tax": bill.get("TAX"),
        "remarks": remarks,
        "candidate_tax_id": cand,
        "proposed_remarks": "" if reasons else format_pimas_remarks(internal, tax_id=cand),
        "reasons": "|".join(reasons),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--since", default="2026-01-01")
    ap.add_argument("--history-since", default="2026-01-01")
    ap.add_argument("--csv", default="")
    args = ap.parse_args()

    from src.transfer.writers._engine import reader_engine_for_branch

    parties = party_tax_rows()
    with reader_engine_for_branch("hq").connect() as conn:
        apmas = {r["ACCTNO"].upper(): dict(r) for r in conn.execute(text(APMAS_TAX_SQL)).mappings()}
        bills = [dict(r) for r in conn.execute(_BILLS_SQL, {"since": args.since}).mappings()]
        history: dict[str, set[str]] = defaultdict(set)
        for r in conn.execute(_HISTORY_SQL, {"since": args.history_since}).mappings():
            tid = parse_tax_id_from_remarks(r["REMARKS"])
            if tid:
                history[r["ACCTNO"].upper()].add(tid)

    out = []
    for b in bills:
        if not b["TAX"]:
            continue
        key = b["ACCTNO"].upper()
        ident = resolve_tax_identity(b["ACCTNO"], apmas.get(key), parties.get(key))
        row = classify(b, ident, history.get(key, set()))
        if row:
            out.append(row)

    print(dict(Counter(r["case"] for r in out)))
    for reason, n in Counter(x for r in out for x in r["reasons"].split("|") if x).most_common():
        print(f"  {reason}: {n}")
    if args.csv and out:
        with open(args.csv, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=list(out[0]))
            w.writeheader()
            w.writerows(out)
    else:
        for r in out:
            print("\t".join(str(v) for v in r.values()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
