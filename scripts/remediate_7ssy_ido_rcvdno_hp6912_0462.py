#!/usr/bin/env python3
"""Fix orphan ICLOW.RCVDNO for 7SSY bill D-O-261200113 on PO HP6912-0462.

Kacc9 receive stamped the four PO lines with mistyped vendor bill
``ID-O-26120011`` (stored as nvarchar(12) ``ID-O-2612001``). The real PIMAS
purchase invoice is already ``D-O-261200113`` (PAID, 4 lines). Editing the
orphan number in Kacc9 hangs; this script only rewrites ICLOW.RCVDNO to the
canonical left-12 of the real bill.

Does NOT insert PIMAS/PIDET, bump ICMAS.QTYOH2, or change AP amounts.

Usage (from repo root, with kcw-api .env loaded):
  /home/hqadmin/projects/kcw-api/.venv/bin/python \\
    scripts/remediate_7ssy_ido_rcvdno_hp6912_0462.py
  /home/hqadmin/projects/kcw-api/.venv/bin/python \\
    scripts/remediate_7ssy_ido_rcvdno_hp6912_0462.py --apply
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from dotenv import load_dotenv
from sqlalchemy import text

REPO = Path(__file__).resolve().parents[1]
# Prefer worktree .env; fall back to stable main checkout used on hq-ubuntu-server.
load_dotenv(REPO / ".env")
load_dotenv(Path("/home/hqadmin/projects/kcw-api/.env"))

PO_DOCNO = "HP6912-0462"
VENDOR = "7SSY"
REAL_BILLNO = "D-O-261200113"
# ICLOW.RCVDNO is nvarchar(12) — same truncation Kacc9/PARTS9 uses.
NEW_RCVDNO = REAL_BILLNO[:12]  # D-O-26120011
OLD_RCVDNO = "ID-O-2612001"  # left-12 of mistyped ID-O-26120011

# Bill lines (actual receive) ↔ ICLOW ids on this PO.
EXPECTED_LINES: list[dict] = [
    {"iclow_id": 265514, "bcode": "22050207", "bill_qty": 10.0},
    {"iclow_id": 265518, "bcode": "22050062", "bill_qty": 8.0},
    {"iclow_id": 265365, "bcode": "22010485", "bill_qty": 20.0},
    {"iclow_id": 265589, "bcode": "22010585", "bill_qty": 50.0},
]


def _engine():
    from src.transfer.writers._engine import writer_engine_for_branch

    return writer_engine_for_branch("HQ")


def _inspect(conn) -> list[dict]:
    pimas = conn.execute(
        text(
            """
            SELECT
              LTRIM(RTRIM(BILLNO)) AS BILLNO,
              LTRIM(RTRIM(ACCTNO)) AS ACCTNO,
              BILLDATE,
              AFTERTAX,
              LINES,
              LTRIM(RTRIM(COALESCE(CANCELED,''))) AS CANCELED,
              LTRIM(RTRIM(COALESCE(PAID,''))) AS PAID
            FROM dbo.PIMAS WITH (NOLOCK)
            WHERE LTRIM(RTRIM(BILLNO)) = :bn
            """
        ),
        {"bn": REAL_BILLNO},
    ).mappings().first()
    if not pimas:
        raise SystemExit(f"PIMAS bill {REAL_BILLNO} not found — abort")
    if str(pimas["ACCTNO"] or "").strip() != VENDOR:
        raise SystemExit(f"PIMAS {REAL_BILLNO} vendor {pimas['ACCTNO']!r} != {VENDOR}")
    if str(pimas["CANCELED"] or "").strip().upper() == "Y":
        raise SystemExit(f"PIMAS {REAL_BILLNO} is canceled — abort")

    pidet = conn.execute(
        text(
            """
            SELECT
              LINE,
              LTRIM(RTRIM(BCODE)) AS BCODE,
              CONVERT(float, QTY) AS QTY
            FROM dbo.PIDET WITH (NOLOCK)
            WHERE LTRIM(RTRIM(BILLNO)) = :bn
              AND LTRIM(RTRIM(COALESCE(CANCELED,''))) <> 'Y'
            ORDER BY LINE
            """
        ),
        {"bn": REAL_BILLNO},
    ).mappings().all()
    by_bcode = {str(r["BCODE"]).strip(): float(r["QTY"] or 0) for r in pidet}

    dup_ido = conn.execute(
        text(
            """
            SELECT LTRIM(RTRIM(BILLNO)) AS BILLNO
            FROM dbo.PIMAS WITH (NOLOCK)
            WHERE LTRIM(RTRIM(BILLNO)) IN ('ID-O-26120011', :old12)
               OR LTRIM(RTRIM(COALESCE(NOTENO,''))) IN ('ID-O-26120011', :old12)
            """
        ),
        {"old12": OLD_RCVDNO},
    ).mappings().all()

    rows: list[dict] = []
    for exp in EXPECTED_LINES:
        ic = conn.execute(
            text(
                """
                SELECT
                  CONVERT(bigint, ID) AS ID,
                  LTRIM(RTRIM(DOCNO)) AS DOCNO,
                  LTRIM(RTRIM(BCODE)) AS BCODE,
                  CONVERT(float, QTY) AS QTY,
                  LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(ORDERED,'')))) AS ORDERED,
                  LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) AS RECEIVED,
                  LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) AS CANCELED,
                  LTRIM(RTRIM(CONVERT(nvarchar(12), COALESCE(RCVDNO,'')))) AS RCVDNO,
                  LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(VENDOR,'')))) AS VENDOR
                FROM dbo.ICLOW WITH (UPDLOCK, HOLDLOCK)
                WHERE CONVERT(bigint, ID) = :id
                """
            ),
            {"id": exp["iclow_id"]},
        ).mappings().first()
        if not ic:
            raise SystemExit(f"ICLOW {exp['iclow_id']} missing")
        bill_qty = by_bcode.get(exp["bcode"])
        rows.append(
            {
                "expected": exp,
                "iclow": dict(ic),
                "pimas_bill_qty": bill_qty,
            }
        )

    print(f"PIMAS {REAL_BILLNO}: acct={pimas['ACCTNO']} lines={pimas['LINES']} "
          f"paid={pimas['PAID']} aftertax={pimas['AFTERTAX']}")
    print(f"Duplicate mistyped PIMAS/NOTENO rows: {len(dup_ido)} "
          f"{[dict(r) for r in dup_ido] or '(none — good)'}")
    print(f"Target RCVDNO: {OLD_RCVDNO!r} -> {NEW_RCVDNO!r} (left12 of {REAL_BILLNO})")
    print()
    for row in rows:
        exp, ic = row["expected"], row["iclow"]
        print(
            f"  ICLOW {ic['ID']} {ic['BCODE']}: QTY={ic['QTY']} "
            f"RECEIVED={ic['RECEIVED']!r} RCVDNO={ic['RCVDNO']!r} "
            f"| bill_qty={row['pimas_bill_qty']} "
            f"| DOCNO={ic['DOCNO']} VENDOR={ic['VENDOR']}"
        )
        if ic["DOCNO"] != PO_DOCNO:
            raise SystemExit(f"ICLOW {ic['ID']} DOCNO {ic['DOCNO']!r} != {PO_DOCNO}")
        if ic["BCODE"] != exp["bcode"]:
            raise SystemExit(f"ICLOW {ic['ID']} BCODE mismatch")
        if ic["RECEIVED"] != "Y":
            raise SystemExit(
                f"ICLOW {ic['ID']} RECEIVED={ic['RECEIVED']!r} — expected already received; "
                "refusing to invent a receive stamp"
            )
        if ic["RCVDNO"] not in {OLD_RCVDNO, NEW_RCVDNO}:
            raise SystemExit(
                f"ICLOW {ic['ID']} RCVDNO={ic['RCVDNO']!r} unexpected "
                f"(want {OLD_RCVDNO!r} or already {NEW_RCVDNO!r})"
            )
        if row["pimas_bill_qty"] is None:
            raise SystemExit(f"BCODE {exp['bcode']} missing on PIMAS {REAL_BILLNO}")
        # 22050062: bill 8 vs ICLOW QTY 4 — PO open qty was 4; extra 4 on bill were
        # off-PO. Line is already RECEIVED=Y so ค้างรับ is closed; leave QTY alone.
        if abs(float(ic["QTY"]) - float(row["pimas_bill_qty"])) > 0.0001:
            print(
                f"    note: ICLOW.QTY {ic['QTY']} != bill qty {row['pimas_bill_qty']} "
                f"(PO consumed qty kept; not rewriting QTY/stock)"
            )
    return rows


def _apply(conn, rows: list[dict]) -> int:
    n = 0
    for row in rows:
        ic = row["iclow"]
        if ic["RCVDNO"] == NEW_RCVDNO:
            continue
        updated = conn.execute(
            text(
                """
                UPDATE dbo.ICLOW
                SET RCVDNO = :new_rcvdno
                WHERE CONVERT(bigint, ID) = :id
                  AND LTRIM(RTRIM(DOCNO)) = :docno
                  AND LTRIM(RTRIM(BCODE)) = :bcode
                  AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(RECEIVED,'')))) = 'Y'
                  AND LTRIM(RTRIM(CONVERT(nvarchar(12), COALESCE(RCVDNO,'')))) = :old_rcvdno
                """
            ),
            {
                "new_rcvdno": NEW_RCVDNO,
                "id": int(ic["ID"]),
                "docno": PO_DOCNO,
                "bcode": ic["BCODE"],
                "old_rcvdno": OLD_RCVDNO,
            },
        )
        if updated.rowcount != 1:
            raise SystemExit(f"UPDATE ICLOW {ic['ID']} affected {updated.rowcount} rows")
        n += 1
        print(f"  updated ICLOW {ic['ID']} {ic['BCODE']}: {OLD_RCVDNO} -> {NEW_RCVDNO}")
    return n


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="Write ICLOW.RCVDNO on KSS PARTS9")
    args = parser.parse_args()

    sys.path.insert(0, str(REPO))
    eng = _engine()
    with eng.begin() as conn:
        rows = _inspect(conn)
        need = [r for r in rows if r["iclow"]["RCVDNO"] == OLD_RCVDNO]
        if not need:
            print("\nNothing to do — all four lines already point at", NEW_RCVDNO)
            return 0
        if not args.apply:
            print(f"\nDRY RUN — would update {len(need)} ICLOW RCVDNO row(s). Pass --apply to write.")
            return 0
        n = _apply(conn, rows)
        print(f"\nApplied {n} ICLOW.RCVDNO update(s). No PIMAS/stock/AP changes.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
