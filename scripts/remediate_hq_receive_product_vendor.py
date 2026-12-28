#!/usr/bin/env python3
"""Move ICMAS.VENDOR to the corrected creditor for an approved list of products.

Before #816, correcting the creditor of a confirmed purchase bill left the product
file on the mis-keyed account. This applies the same move, with the same guards, to
products a person has approved. It never picks products by itself.

``--items`` is a CSV with ``bcode,billno,old_vendor,new_vendor``. Keep it, and the
backups, outside this repository: they hold supplier data.

A product is written only when, at that moment, all of these hold (else skipped):
- ``ICMAS.VENDOR`` is still ``old_vendor``.
- ``billno`` is still the latest stock purchase, and its creditor is ``new_vendor``.
- ``new_vendor`` is an active APMAS account.

Unordered รอสั่งซื้อ rows on the old account follow; ordered POs are never touched.
HQ only: SYP is updated by the ICMAS master sync, which ``--check-sync`` verifies.

Usage (from repo root):
  PY=/home/hqadmin/projects/kcw-api/.venv/bin/python
  $PY scripts/remediate_hq_receive_product_vendor.py --items items.csv
  $PY scripts/remediate_hq_receive_product_vendor.py --items items.csv --apply --backup-dir DIR
  $PY scripts/remediate_hq_receive_product_vendor.py --items items.csv --check-sync DIR/before_*.json
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from sqlalchemy import bindparam, text

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
load_dotenv(REPO / ".env")
load_dotenv(Path("/home/hqadmin/projects/kcw-api/.env"))

from src.hq_receive.guards import HqReceiveError  # noqa: E402
from src.hq_receive.writers.receive_amend import (  # noqa: E402
    _apmas_name_on_conn,
    _move_product_vendor,
)
from src.hq_receive.writers.receive_pimas import BILLTYPE, latest_stock_purchase  # noqa: E402
from src.transfer.writers._engine import (  # noqa: E402
    reader_engine_for_branch,
    writer_engine_for_branch,
)

ITEM_FIELDS = ("bcode", "billno", "old_vendor", "new_vendor")


def load_items(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as fh:
        items = [{k: str(r.get(k) or "").strip() for k in ITEM_FIELDS} for r in csv.DictReader(fh)]
    if not items or any(not all(i.values()) for i in items):
        raise SystemExit(f"{path}: every row needs {', '.join(ITEM_FIELDS)}")
    if len({i["bcode"] for i in items}) != len(items):
        raise SystemExit(f"{path}: duplicate bcode")
    return items


def skip_reason(item: dict[str, str], live: dict[str, Any]) -> str:
    """Why this product must not be written now; empty when every guard holds."""

    def same(a: Any, b: Any) -> bool:
        return str(a or "").strip().upper() == str(b or "").strip().upper()

    if live.get("vendor") is None:
        return "missing_icmas"
    if same(live["vendor"], item["new_vendor"]):
        return "already_ok"
    if not same(live["vendor"], item["old_vendor"]):
        return f"vendor_is_now_{live['vendor'] or 'blank'}"
    if not same(live.get("latest_billno"), item["billno"]):
        return f"newer_bill_{live.get('latest_billno') or 'none'}"
    if [a for a in live.get("bill_accts") or [""] if not same(a, item["new_vendor"])]:
        return f"bill_creditor_is_{'/'.join(live.get('bill_accts') or []) or 'missing'}"
    if not live.get("new_vendor_active"):
        return "new_vendor_inactive"
    return ""


def read_live(conn, item: dict[str, str]) -> dict[str, Any]:
    vendor = conn.execute(
        text("SELECT LTRIM(RTRIM(COALESCE(VENDOR,''))) FROM dbo.ICMAS WHERE LTRIM(RTRIM(BCODE)) = :b"),
        {"b": item["bcode"]},
    ).scalar()
    accts = conn.execute(
        text(
            """
            SELECT DISTINCT LTRIM(RTRIM(COALESCE(ACCTNO,''))) FROM dbo.PIMAS
            WHERE LTRIM(RTRIM(BILLNO)) = :bn
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(BILLTYPE,'')))) = :bt
              AND LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CANCELED,'')))) <> 'Y'
            """
        ),
        {"bn": item["billno"], "bt": BILLTYPE},
    ).scalars().all()
    try:
        _apmas_name_on_conn(conn, item["new_vendor"])
        active = True
    except HqReceiveError:
        active = False
    return {
        "vendor": vendor,
        "latest_billno": (latest_stock_purchase(conn, item["bcode"]) or {}).get("latest_billno"),
        "bill_accts": list(accts),
        "new_vendor_active": active,
    }


def _rows(conn, sql: str, codes: list[str]) -> list[dict[str, Any]]:
    stmt = text(sql).bindparams(bindparam("codes", expanding=True))
    return [
        {k: None if v is None else str(v) for k, v in row.items()}
        for row in conn.execute(stmt, {"codes": codes}).mappings()
    ]


def snapshot(codes: list[str]) -> dict[str, Any]:
    """Full product rows at both sites, plus every ICLOW row still open at HQ."""
    icmas = "SELECT * FROM dbo.ICMAS WHERE LTRIM(RTRIM(BCODE)) IN :codes"
    out: dict[str, Any] = {"taken_at": datetime.now().isoformat(timespec="seconds")}
    for site in ("hq", "syp"):
        with reader_engine_for_branch(site).connect() as conn:
            out[site] = {r["BCODE"].strip(): r for r in _rows(conn, icmas, codes)}
            if site == "hq":
                out["iclow_open"] = _rows(
                    conn,
                    """
                    SELECT * FROM dbo.ICLOW WHERE LTRIM(RTRIM(BCODE)) IN :codes
                      AND COALESCE(RECEIVED,'') <> 'Y' AND COALESCE(CANCELED,'') <> 'Y'
                    """,
                    codes,
                )
    return out


def apply_items(engine, items: list[dict[str, str]]) -> list[dict[str, Any]]:
    """One transaction; any error rolls everything back. Guards are re-read inside it."""
    results = []
    with engine.begin() as conn:
        for item in items:
            why = skip_reason(item, read_live(conn, item))
            waiting = 0
            if not why:
                moved = _move_product_vendor(
                    conn,
                    bcode=item["bcode"],
                    billno=item["billno"],
                    old_acct=item["old_vendor"],
                    new_acct=item["new_vendor"],
                )
                waiting = moved["waiting_rows"]
                if moved["old_vendor"] == moved["new_vendor"]:
                    why = "changed_during_write"
            results.append({**item, "status": why or "updated", "waiting_rows": waiting})
    return results


def check_sync(items: list[dict[str, str]], before: dict[str, Any]) -> int:
    """SYP must hold the new creditor, with nothing else on either product row moved."""
    codes = [i["bcode"] for i in items]
    now = snapshot(codes)
    with reader_engine_for_branch("hq").connect() as conn:
        queue = _rows(
            conn,
            """
            SELECT bcode, status, queued_at, processed_at, error_msg FROM (
              SELECT *, ROW_NUMBER() OVER (PARTITION BY bcode ORDER BY queue_id DESC) AS rn
              FROM dbo.ICMAS_MASTER_SYNC_QUEUE WHERE bcode IN :codes) q
            WHERE rn = 1
            """,
            codes,
        )
    last = {r["bcode"].strip(): r for r in queue}
    bad = 0
    for item in items:
        b = item["bcode"]
        vendors = {s: str((now[s].get(b) or {}).get("VENDOR") or "").strip() for s in ("hq", "syp")}
        ok = all(v.upper() == item["new_vendor"].upper() for v in vendors.values())
        bad += not ok
        print(f"{'OK  ' if ok else 'WAIT'} {b} HQ={vendors['hq']} SYP={vendors['syp']} queue={last.get(b)}")
        for site in ("hq", "syp"):
            old, new = before[site].get(b) or {}, now[site].get(b) or {}
            other = {k: (old.get(k), v) for k, v in new.items() if k != "VENDOR" and old.get(k) != v}
            if other:
                print(f"     {site.upper()} other columns changed since backup: {other}")
    print(f"synced={len(items) - bad} not_synced={bad}")
    return 1 if bad else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--items", type=Path, required=True)
    parser.add_argument("--apply", action="store_true", help="Write; requires --backup-dir")
    parser.add_argument("--backup-dir", type=Path)
    parser.add_argument("--check-sync", type=Path, metavar="BEFORE_JSON")
    args = parser.parse_args()
    items = load_items(args.items)

    if args.check_sync:
        return check_sync(items, json.loads(args.check_sync.read_text(encoding="utf-8")))

    if not args.apply:
        with reader_engine_for_branch("hq").connect() as conn:
            for item in items:
                why = skip_reason(item, read_live(conn, item))
                print(f"{why or 'ready':<24} {item['bcode']} {item['old_vendor']}→{item['new_vendor']} {item['billno']}")
        print("DRY RUN: nothing written.")
        return 0

    if not args.backup_dir:
        parser.error("--apply requires --backup-dir")
    if REPO in args.backup_dir.resolve().parents or args.backup_dir.resolve() == REPO:
        parser.error("--backup-dir must be outside the repository")
    args.backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    before = snapshot([i["bcode"] for i in items])
    if any(i["bcode"] not in before[s] for i in items for s in ("hq", "syp")):
        raise SystemExit("Backup is missing a product row; nothing written.")
    path = args.backup_dir / f"before_{stamp}.json"
    path.write_text(json.dumps(before, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Backup: {path} (open ICLOW rows: {len(before['iclow_open'])})")

    results = apply_items(writer_engine_for_branch("hq"), items)
    (args.backup_dir / f"result_{stamp}.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8"
    )
    for r in results:
        print(f"{r['status']:<24} {r['bcode']} {r['old_vendor']}→{r['new_vendor']} waiting_rows={r['waiting_rows']}")
    print(f"updated={sum(r['status'] == 'updated' for r in results)} of {len(results)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
