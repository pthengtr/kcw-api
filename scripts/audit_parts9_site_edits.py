"""Read-only audit: compare HQ vs SYP ICMAS for the fields จัดการสินค้า can edit.

Before the site fix, an edit made with SYP selected was written to HQ. The old code left no log,
so the only trace is the HQ row itself: its editable fields now carry what staff typed for SYP.
For each BCODE this prints both branches side by side and flags the fields that differ, plus
``DATEUPDATE`` (a recent HQ date on a product staff edited as SYP is the tell-tale).

    python scripts/audit_parts9_site_edits.py 03011941 [BCODE ...]
    python scripts/audit_parts9_site_edits.py --recent 14      # HQ rows updated in the last N days

It only reads (reader engines); fixing a row is a manual decision per product.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import text  # noqa: E402

from src.parts9_explorer.db import get_site_engine  # noqa: E402

FIELDS = [
    "DESCR", "BRAND", "MODEL", "PCODE", "MCODE", "LOCATION1", "CODE1",
    "PRICE1", "PRICE2", "PRICE3", "PRICE4", "PRICE5", "COSTLAST", "COSTNET",
    "QTYMIN", "QTYGET", "REMARKS", "DATEUPDATE",
]

_SELECT = """
SELECT LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) AS BCODE,
  LTRIM(RTRIM(CONVERT(nvarchar(200), COALESCE(DESCR,'')))) AS DESCR,
  LTRIM(RTRIM(CONVERT(nvarchar(80), COALESCE(BRAND,'')))) AS BRAND,
  LTRIM(RTRIM(CONVERT(nvarchar(80), COALESCE(MODEL,'')))) AS MODEL,
  LTRIM(RTRIM(CONVERT(nvarchar(80), COALESCE(PCODE,'')))) AS PCODE,
  LTRIM(RTRIM(CONVERT(nvarchar(80), COALESCE(MCODE,'')))) AS MCODE,
  LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(LOCATION1,'')))) AS LOCATION1,
  LTRIM(RTRIM(CONVERT(nvarchar(10), COALESCE(CODE1,'')))) AS CODE1,
  PRICE1, PRICE2, PRICE3, PRICE4, PRICE5, COSTLAST, COSTNET, QTYMIN, QTYGET,
  CONVERT(nvarchar(4000), COALESCE(CONVERT(nvarchar(4000), REMARKS), N'')) AS REMARKS,
  CONVERT(varchar(19), DATEUPDATE, 120) AS DATEUPDATE
FROM dbo.ICMAS
"""


def _rows(site: str, where: str, params: dict) -> dict[str, dict]:
    with get_site_engine(site).connect() as conn:
        rows = conn.execute(text(_SELECT + where), params).mappings().all()
    return {str(r["BCODE"]).strip(): dict(r) for r in rows}


def _fmt(value) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:g}"
    return str(value).strip() or "-"


def _report(bcode: str, hq: dict | None, syp: dict | None) -> None:
    print(f"\n== {bcode} ==")
    if not hq or not syp:
        print(f"  missing in {'HQ' if not hq else 'SYP'}")
        return
    for field in FIELDS:
        a, b = _fmt(hq.get(field)), _fmt(syp.get(field))
        print(f"  {field:<11} HQ={a:<28} SYP={b:<28} {'' if a == b else '<-- differs'}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("bcodes", nargs="*", help="BCODEs to compare")
    ap.add_argument("--recent", type=int, default=0, help="also list HQ rows with DATEUPDATE in the last N days")
    args = ap.parse_args()
    codes = [c.strip().upper() for c in args.bcodes if c.strip()]
    if args.recent > 0:
        with get_site_engine("hq").connect() as conn:
            recent = conn.execute(
                text(
                    "SELECT LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) AS BCODE FROM dbo.ICMAS "
                    "WHERE DATEUPDATE >= DATEADD(day, -:d, CAST(GETDATE() AS date))"
                ),
                {"d": args.recent},
            ).scalars().all()
        codes += [str(c).strip() for c in recent if str(c).strip() not in codes]
    if not codes:
        ap.error("give BCODEs and/or --recent N")
    for start in range(0, len(codes), 500):
        chunk = codes[start : start + 500]
        marks = ", ".join(f":c{i}" for i in range(len(chunk)))
        where = f" WHERE LTRIM(RTRIM(CONVERT(nvarchar(40), BCODE))) IN ({marks})"
        params = {f"c{i}": c for i, c in enumerate(chunk)}
        hq, syp = _rows("hq", where, params), _rows("syp", where, params)
        for code in chunk:
            _report(code, hq.get(code), syp.get(code))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
