#!/usr/bin/env python3
"""Remediate 7SKW GRDS6912/149 (KBN691200756) from claimable VAT PI → GR (JOURMODE=2).

Bug: delivery_note confirm posted JOURMODE=1 / ISVAT=Y. Target shape is docs/hq-receive-gr-jm0.md.

Dry-run by default. Pass --apply to write PARTS9 (python_writer). Does not touch stock qty.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv

load_dotenv(ROOT / ".env")

from sqlalchemy import text

from src.transfer.writers._engine import writer_engine_for_branch

BILLNO = "GRDS6912/149"
KBN = "KBN691200756"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="Write PARTS9 (default dry-run)")
    args = ap.parse_args()
    eng = writer_engine_for_branch("hq")
    with eng.connect() as conn:
        head = conn.execute(
            text(
                """
                SELECT ID, BILLNO, ACCTNO, JOURMODE, BOOKNO, BILLTYPE,
                       BEFORETAX, TAX, AFTERTAX, VAT, DUEAMT, PAID, REMARKS
                FROM dbo.PIMAS WITH (NOLOCK)
                WHERE LTRIM(RTRIM(BILLNO)) = :b
                  AND ISNULL(CANCELED,'N') <> 'Y'
                """
            ),
            {"b": BILLNO},
        ).mappings().first()
        if not head:
            print(f"FAIL: PIMAS {BILLNO} not found")
            return 1
        lines = list(
            conn.execute(
                text(
                    """
                    SELECT LINE, BCODE, QTY, PRICE, AMOUNT, ISVAT, VAT, JOURMODE
                    FROM dbo.PIDET WITH (NOLOCK)
                    WHERE LTRIM(RTRIM(BILLNO)) = :b
                    ORDER BY LINE
                    """
                ),
                {"b": BILLNO},
            ).mappings()
        )
        print("BEFORE header:", dict(head))
        for ln in lines:
            print("BEFORE line:", dict(ln))
        before = float(head.get("BEFORETAX") or 0)
        # GR: TAX=0, AFTERTAX=BEFORETAX (ex-VAT goods), JOURMODE=2, ISVAT=N
        target = {
            "jourmode": "2",
            "tax": 0.0,
            "vat": 0.0,
            "beforetax": before,
            "aftertax": before,
            "dueamt": 0.0 if str(head.get("PAID") or "N").upper() == "Y" else before,
        }
        print("TARGET header:", target)
        if not args.apply:
            print("Dry-run only. Re-run with --apply to update PARTS9.")
            return 0

    with eng.begin() as conn:
        n = conn.execute(
            text(
                """
                UPDATE dbo.PIMAS
                SET JOURMODE = :jourmode,
                    TAX = :tax,
                    VAT = :vat,
                    BEFORETAX = :beforetax,
                    AFTERTAX = :aftertax,
                    DUEAMT = :dueamt
                WHERE LTRIM(RTRIM(BILLNO)) = :b
                  AND ISNULL(CANCELED,'N') <> 'Y'
                  AND LTRIM(RTRIM(ACCTNO)) = N'7SKW'
                """
            ),
            {**target, "b": BILLNO},
        ).rowcount
        n2 = conn.execute(
            text(
                """
                UPDATE dbo.PIDET
                SET JOURMODE = N'2',
                    ISVAT = N'N',
                    VAT = 0
                WHERE LTRIM(RTRIM(BILLNO)) = :b
                """
            ),
            {"b": BILLNO},
        ).rowcount
        print(f"OK UPDATE PIMAS rows={n} PIDET rows={n2} billno={BILLNO} ({KBN})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
