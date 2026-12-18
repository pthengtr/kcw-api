#!/usr/bin/env python3
"""Dry-run (default) retrospective ICMAS COSTNET / DATELAST after hq-receive gap.

Before #737, confirm/amend stamped ``COSTLAST`` (+ ``VENDOR`` / stock) but left
``COSTNET``, ``COSTSET1``, and ``DATELAST`` stale. Forward path is fixed; this
script lists PARTS9 rows that still need a catch-up when the latest purchase is
an hq-receive bill (``PIMAS.REMARKS`` starts with ``KBN`` / legacy ``BN``) and
``ICMAS.COSTLAST`` still matches that bill's unit cost.

Guards (row skipped, not proposed):
- A newer purchase bill exists for the BCODE (latest PIDET is not this KBN bill).
- ``COSTLAST`` no longer matches the bill unit → likely manual cost edit or
  another writer updated cost after the receive.

``COSTSET1`` is always printed in a **separate review list** and is never
written by ``--apply`` (needs explicit approval; discounts / ราคาตั้ง impact).

``--apply`` always writes a backup CSV of old values first, then re-reads each
ICMAS row immediately before UPDATE (COSTLAST guard + still-stale COSTNET/
DATELAST). Rows that drifted since dry-run are skipped.

Usage (from repo root, with kcw-api .env):
  /home/hqadmin/projects/kcw-api/.venv/bin/python \\
    scripts/remediate_hq_receive_icmas_costs.py
  /home/hqadmin/projects/kcw-api/.venv/bin/python \\
    scripts/remediate_hq_receive_icmas_costs.py --bcode 22010026
  /home/hqadmin/projects/kcw-api/.venv/bin/python \\
    scripts/remediate_hq_receive_icmas_costs.py --apply \\
      --backup-dir /tmp/hq_receive_cost_backup   # COSTNET+DATELAST only
"""

from __future__ import annotations

import argparse
import csv
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from sqlalchemy import text

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
load_dotenv(REPO / ".env")
load_dotenv(Path("/home/hqadmin/projects/kcw-api/.env"))

from src.hq_receive.cost_remediate import as_date, classify_cost_row  # noqa: E402
from src.transfer.writers._engine import writer_engine_for_branch  # noqa: E402


def _f(v: Any) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


_LAST_BUY_SQL = text(
    """
    WITH last_buy AS (
      SELECT
        LTRIM(RTRIM(d.BCODE)) AS BCODE,
        LTRIM(RTRIM(m.BILLNO)) AS BILLNO,
        m.BILLDATE,
        CONVERT(float, d.PRICE) AS PRICE,
        CONVERT(float, d.AMOUNT) AS AMOUNT,
        CONVERT(float, d.QTY) AS QTY,
        CONVERT(float, COALESCE(NULLIF(d.MTP, 0), 1)) AS MTP,
        CONVERT(float, COALESCE(m.VAT, 0)) AS HVAT,
        LTRIM(RTRIM(COALESCE(m.REMARKS, ''))) AS REMARKS,
        ROW_NUMBER() OVER (
          PARTITION BY LTRIM(RTRIM(d.BCODE))
          ORDER BY m.BILLDATE DESC, m.BILLNO DESC
        ) AS rn
      FROM dbo.PIDET d WITH (NOLOCK)
      JOIN dbo.PIMAS m WITH (NOLOCK)
        ON m.BILLNO = d.BILLNO AND m.BILLDATE = d.BILLDATE
       AND m.BILLTYPE = d.BILLTYPE AND m.JOURMODE = d.JOURMODE
      WHERE LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(m.BILLTYPE, '')))) = '1'
        AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(d.CANCELED, '')))) <> 'Y'
        AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(m.CANCELED, '')))) <> 'Y'
        AND CONVERT(float, COALESCE(d.QTY, 0)) > 0
        AND CONVERT(float, COALESCE(d.AMOUNT, 0)) > 0
        AND m.BILLDATE >= :since
    )
    SELECT
      lb.BCODE, lb.BILLNO, lb.BILLDATE, lb.PRICE, lb.AMOUNT, lb.QTY, lb.MTP,
      lb.HVAT, lb.REMARKS,
      CONVERT(float, COALESCE(i.COSTLAST, 0)) AS COSTLAST,
      CONVERT(float, COALESCE(i.COSTNET, 0)) AS COSTNET,
      CONVERT(float, COALESCE(i.COSTSET1, 0)) AS COSTSET1,
      i.DATELAST
    FROM last_buy lb
    JOIN dbo.ICMAS i WITH (NOLOCK) ON LTRIM(RTRIM(i.BCODE)) = lb.BCODE
    WHERE lb.rn = 1
      -- Only when the *latest* purchase overall is an hq-receive bill.
      AND (
        lb.REMARKS LIKE 'KBN%'
        OR lb.REMARKS LIKE 'BN6%'
        OR lb.REMARKS LIKE 'BN7%'
      )
      AND (:bcode = '' OR lb.BCODE = :bcode)
    ORDER BY lb.BILLDATE DESC, lb.BCODE
    """
)

_READ_ICMAS_SQL = text(
    """
    SELECT
      LTRIM(RTRIM(BCODE)) AS BCODE,
      CONVERT(float, COALESCE(COSTLAST, 0)) AS COSTLAST,
      CONVERT(float, COALESCE(COSTNET, 0)) AS COSTNET,
      CONVERT(float, COALESCE(COSTSET1, 0)) AS COSTSET1,
      DATELAST
    FROM dbo.ICMAS WITH (UPDLOCK, ROWLOCK)
    WHERE LTRIM(RTRIM(BCODE)) = :bcode
    """
)

_UPDATE_NET_DATE_SQL = text(
    """
    UPDATE dbo.ICMAS
    SET COSTNET = :costnet,
        DATELAST = :datelast
    WHERE LTRIM(RTRIM(BCODE)) = :bcode
      AND ABS(CONVERT(float, COALESCE(COSTLAST, 0)) - :costlast) < 0.021
      AND (
        ABS(CONVERT(float, COALESCE(COSTNET, 0)) - :costnet) >= 0.02
        OR CONVERT(date, DATELAST) <> CONVERT(date, :datelast)
        OR DATELAST IS NULL
      )
    """
)

_CSV_FIELDS = [
    "bcode",
    "last_billno",
    "last_billdate",
    "costlast",
    "costnet_old",
    "costnet_new",
    "datelast_old",
    "datelast_new",
    "costset1_old",
    "costset1_new",
    "discount_or_free",
    "remarks",
    "reason",
    "costset1_reason",
    "action",
    "apply_status",
]


def _unit_cost(amount: float, qty: float, mtp: float) -> float:
    stock = _f(qty) * (_f(mtp) if _f(mtp) > 0 else 1.0)
    if stock <= 0:
        return 0.0
    return _f(amount) / stock


def _overlay_line_hints(bcodes: set[str]) -> dict[str, dict[str, Any]]:
    """Best-effort bill_price / free / discount from Supabase overlay lines.

    Overlay has no ``bill_price`` column — derive keyed unit from
    ``entry_total_*`` + discount (same as ``resolve_bill_unit_price``).
    """
    if not bcodes:
        return {}
    try:
        from src.hq_receive.calc import resolve_bill_unit_price
        from src.hq_receive.db import _rows, _table, get_hq_receive_supabase_client
    except Exception:
        return {}
    try:
        client = get_hq_receive_supabase_client()
    except Exception:
        return {}
    out: dict[str, dict[str, Any]] = {}
    codes = sorted(bcodes)
    for i in range(0, len(codes), 200):
        chunk = codes[i : i + 200]
        try:
            rows = _rows(
                _table(client, "lines")
                .select(
                    "bcode,entry_total_inc_vat,entry_total_ex_vat,discount,"
                    "free_qty,line_discount_value,cost,mtp,bill_qty,qty,receipt_id"
                )
                .in_("bcode", chunk)
                .execute()
            )
        except Exception:
            return out
        for row in rows:
            bcode = str(row.get("bcode") or "").strip()
            if not bcode or bcode in out:
                continue
            bill_price = resolve_bill_unit_price(row)
            out[bcode] = {
                "bill_price": bill_price if bill_price > 0 else None,
                "free_qty": _f(row.get("free_qty")),
                "line_discount": _f(row.get("line_discount_value")),
                "mtp": _f(row.get("mtp") or 1) or 1.0,
            }
    return out


def _print_table(rows: list[dict[str, Any]], *, title: str, limit: int) -> None:
    print(f"\n=== {title} (showing {min(limit, len(rows))} of {len(rows)}) ===")
    for row in rows[:limit]:
        print(
            f"{row['bcode']}  bill={row['last_billno']}  "
            f"{row.get('last_billdate')}  "
            f"LAST={row['costlast']:.4f}  "
            f"NET {row['costnet_old']:.2f}→{row.get('costnet_new', row['costnet_old']):.2f}  "
            f"DATE {row['datelast_old']}→{row.get('datelast_new', row['datelast_old'])}  "
            f"| {row.get('reason') or row.get('costset1_reason')}"
        )


def _write_csv(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader()
        for row in rows:
            w.writerow(row)


def _plan_rows(raw: list[Any], hints: dict[str, dict[str, Any]]) -> tuple[
    list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]
]:
    planned: list[dict[str, Any]] = []
    costset1_review: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    already_ok: list[dict[str, Any]] = []

    for r in raw:
        bcode = str(r["BCODE"]).strip()
        mtp = _f(r["MTP"]) or 1.0
        unit = _unit_cost(_f(r["AMOUNT"]), _f(r["QTY"]), mtp)
        hint = hints.get(bcode) or {}
        bill_price = hint.get("bill_price")
        if bill_price is None or _f(bill_price) <= 0:
            bill_price = None
        row = classify_cost_row(
            bcode=bcode,
            billno=str(r["BILLNO"]).strip(),
            billdate=r["BILLDATE"],
            unit_cost=unit,
            has_vat=_f(r["HVAT"]) > 0,
            remarks=str(r["REMARKS"] or ""),
            costlast=_f(r["COSTLAST"]),
            costnet=_f(r["COSTNET"]),
            costset1=_f(r["COSTSET1"]),
            datelast=r["DATELAST"],
            bill_price=None if bill_price is None else _f(bill_price),
            mtp=_f(hint.get("mtp") or mtp) or 1.0,
            free_qty=_f(hint.get("free_qty")),
            line_discount=_f(hint.get("line_discount")),
        )
        if row["action"] == "fix_net_date":
            planned.append(row)
        elif row["action"] == "ok_net_date":
            already_ok.append(row)
        else:
            skipped.append(row)
        if row.get("costset1_action") == "review":
            costset1_review.append(row)
    return planned, costset1_review, skipped, already_ok


def _apply_with_recheck(
    engine, planned: list[dict[str, Any]]
) -> tuple[list[dict[str, Any]], int, int, int]:
    """Re-read ICMAS under lock, re-check guards, then UPDATE COSTNET+DATELAST."""
    results: list[dict[str, Any]] = []
    updated = 0
    skipped = 0
    failed = 0
    with engine.begin() as conn:
        for row in planned:
            out = dict(row)
            bcode = row["bcode"]
            try:
                cur = conn.execute(_READ_ICMAS_SQL, {"bcode": bcode}).mappings().first()
                if not cur:
                    out["apply_status"] = "miss_icmas"
                    skipped += 1
                    results.append(out)
                    print(f"  SKIP {bcode} (ICMAS missing)")
                    continue
                live_last = _f(cur["COSTLAST"])
                live_net = _f(cur["COSTNET"])
                live_date = as_date(cur["DATELAST"])
                out["costnet_old"] = round(live_net, 2)
                out["datelast_old"] = live_date
                out["costset1_old"] = round(_f(cur["COSTSET1"]), 4)
                if abs(live_last - _f(row["costlast"])) > 0.021:
                    out["apply_status"] = "skip_costlast_drift"
                    skipped += 1
                    results.append(out)
                    print(
                        f"  SKIP {bcode} (COSTLAST {live_last:.4f} "
                        f"≠ planned {row['costlast']:.4f})"
                    )
                    continue
                net_ok = abs(live_net - _f(row["costnet_new"])) < 0.02
                date_ok = live_date == as_date(row["datelast_new"])
                if net_ok and date_ok:
                    out["apply_status"] = "already_ok"
                    skipped += 1
                    results.append(out)
                    continue
                res = conn.execute(
                    _UPDATE_NET_DATE_SQL,
                    {
                        "bcode": bcode,
                        "costnet": row["costnet_new"],
                        "datelast": row["datelast_new"],
                        "costlast": row["costlast"],
                    },
                )
                if res.rowcount:
                    out["apply_status"] = "updated"
                    updated += 1
                else:
                    out["apply_status"] = "miss_guard"
                    failed += 1
                    print(f"  MISS {bcode} (UPDATE guard)")
                results.append(out)
            except Exception as exc:
                out["apply_status"] = f"fail:{exc}"
                failed += 1
                results.append(out)
                print(f"  FAIL {bcode}: {exc}")
    return results, updated, skipped, failed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Write COSTNET + DATELAST only (never COSTSET1); requires --backup-dir",
    )
    parser.add_argument("--bcode", default="", help="Limit to one BCODE")
    parser.add_argument(
        "--since",
        default="2026-11-01",
        help="Earliest PIMAS.BILLDATE to scan (YYYY-MM-DD)",
    )
    parser.add_argument("--limit-print", type=int, default=40, help="Rows to print")
    parser.add_argument(
        "--csv-dir",
        default="",
        help="Optional directory for net_date.csv and costset1_review.csv",
    )
    parser.add_argument(
        "--backup-dir",
        default="",
        help="Directory for before/after CSVs (required with --apply)",
    )
    args = parser.parse_args()

    if args.apply and not str(args.backup_dir or "").strip():
        print("ERROR: --apply requires --backup-dir (สำรองค่าเดิม before writes).")
        return 2

    engine = writer_engine_for_branch("hq")
    with engine.connect() as conn:
        raw = list(
            conn.execute(
                _LAST_BUY_SQL,
                {"since": args.since, "bcode": str(args.bcode or "").strip()},
            ).mappings()
        )

    hints = _overlay_line_hints({str(r["BCODE"]).strip() for r in raw})
    planned, costset1_review, skipped, already_ok = _plan_rows(raw, hints)

    mode = "APPLY COSTNET+DATELAST" if args.apply else "DRY RUN"
    print(
        f"hq-receive last-buy rows: {len(raw)} — "
        f"fix_net_date={len(planned)} ok={len(already_ok)} "
        f"skipped={len(skipped)} costset1_review={len(costset1_review)} — {mode}"
    )
    _print_table(planned, title="COSTNET + DATELAST proposed", limit=args.limit_print)
    print(
        f"\n=== COSTSET1 review only (NOT applied; {min(args.limit_print, len(costset1_review))} "
        f"of {len(costset1_review)}) ==="
    )
    print(
        "Note: when overlay bill_price is missing, proposed COSTSET1 falls back to "
        "COSTNET (VAT) / COSTLAST (Non-VAT). That can understate ราคาตั้ง if the "
        "line had trade discount or free blend — review those before approving."
    )
    for row in costset1_review[: args.limit_print]:
        disc = " discount/free" if row.get("discount_or_free") else ""
        print(
            f"{row['bcode']}  bill={row['last_billno']}  "
            f"SET1 {row['costset1_old']:.4f}→{row['costset1_new']:.4f}  "
            f"NET→{row.get('costnet_new')}{disc}  | {row.get('costset1_reason')}"
        )

    csv_dir = Path(args.csv_dir) if args.csv_dir else None
    if csv_dir:
        _write_csv(csv_dir / "net_date.csv", planned, _CSV_FIELDS)
        _write_csv(csv_dir / "costset1_review.csv", costset1_review, _CSV_FIELDS)
        print(f"\nWrote {csv_dir / 'net_date.csv'} and {csv_dir / 'costset1_review.csv'}")

    if not args.apply:
        print(
            "\nNo writes. Re-run with --apply --backup-dir DIR to update "
            "COSTNET+DATELAST only after approval. COSTSET1 stays review-only."
        )
        return 0

    if not planned:
        print("Nothing to apply.")
        return 0

    backup_dir = Path(args.backup_dir)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    before_path = backup_dir / f"before_net_date_{stamp}.csv"
    after_path = backup_dir / f"after_net_date_{stamp}.csv"
    review_path = backup_dir / f"costset1_review_held_{stamp}.csv"
    _write_csv(before_path, planned, _CSV_FIELDS)
    _write_csv(review_path, costset1_review, _CSV_FIELDS)
    print(f"\nBackup written: {before_path}")
    print(f"COSTSET1 held (not applied): {review_path} ({len(costset1_review)} rows)")

    results, updated, skipped_n, failed = _apply_with_recheck(engine, planned)
    _write_csv(after_path, results, _CSV_FIELDS)
    print(f"After report: {after_path}")
    print(
        f"Applied COSTNET+DATELAST: updated={updated} "
        f"skipped={skipped_n} failed={failed}"
    )
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
