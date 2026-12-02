"""Category list + automatic BCODE allocation for new PARTS9 products.

Existing numbering (verified on HQ/SYP ICMAS): BCODE is 8 numeric digits, the first two
digits are the category (``ICMAS.MAIN`` / ``dbo.ICMAIN.MAIN``) and the last six are a
running number inside that category. The next code is "highest number in the category + 1",
looking at **both** HQ and SYP so the two databases never hand out the same code.

``allocate_bcode`` runs inside the HQ create transaction under a SQL Server application
lock, so concurrent creators are serialised and each one sees the previous insert.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import text

from src.hq_receive.guards import HqReceiveError
from src.parts9_explorer.query import CATEGORY_LABELS

BCODE_LEN = 8
_LOCK_RESOURCE = "kcw_parts9_new_bcode"
_LOCK_TIMEOUT_MS = 15000
# A stray code far above the rest of its category (e.g. 24240000) must not drag the
# sequence up: skip top codes that sit more than this above the next one.
_OUTLIER_GAP = 10000
_TOP_N = 20
_MAX_TRIES = 50

_CATEGORY_RE = re.compile(r"^\d{1,2}$")

_TOP_SQL = """
SELECT TOP {n} LTRIM(RTRIM(BCODE)) AS BCODE
FROM dbo.ICMAS
WHERE LTRIM(RTRIM(BCODE)) LIKE :pat
  AND LEN(LTRIM(RTRIM(BCODE))) = {length}
  AND LTRIM(RTRIM(BCODE)) NOT LIKE '%[^0-9]%'
ORDER BY 1 DESC
"""
_EXISTS_SQL = "SELECT TOP 1 1 AS X FROM dbo.ICMAS WHERE LTRIM(RTRIM(BCODE)) = :bcode"


def normalize_category(raw: Any) -> str:
    """'8' / 8 / '08' → '08'. Empty string when not a 1–2 digit number."""
    value = str(raw if raw is not None else "").strip()
    if not _CATEGORY_RE.match(value):
        return ""
    return value.zfill(2)


def list_categories() -> list[dict[str, str]]:
    """Categories from the legacy ``dbo.ICMAIN`` master (fallback: built-in labels)."""
    rows: list[dict[str, str]] = []
    try:
        from src.parts9_explorer.db import get_site_engine

        with get_site_engine("hq").connect() as conn:
            result = conn.execute(
                text("SELECT MAIN, LTRIM(RTRIM(NAME)) AS NAME FROM dbo.ICMAIN WHERE MAIN IS NOT NULL")
            ).mappings().all()
        for row in result:
            code = normalize_category(row.get("MAIN"))
            if code:
                rows.append({"code": code, "name": str(row.get("NAME") or "").strip()})
    except Exception:
        rows = []
    if not rows:
        rows = [{"code": c, "name": n} for c, n in CATEGORY_LABELS.items()]
    seen: set[str] = set()
    out: list[dict[str, str]] = []
    for item in sorted(rows, key=lambda r: r["code"]):
        if item["code"] in seen:
            continue
        seen.add(item["code"])
        out.append(item)
    return out


def valid_category(code: str) -> bool:
    return any(c["code"] == code for c in list_categories())


def _top_codes(conn, category: str) -> list[int]:
    sql = text(_TOP_SQL.format(n=_TOP_N, length=BCODE_LEN))
    rows = conn.execute(sql, {"pat": category + "%"}).mappings().all()
    return [int(str(r["BCODE"]).strip()) for r in rows if str(r["BCODE"]).strip().isdigit()]


def pick_next(tops: list[int], category: str) -> int:
    """Next number from the highest codes of a category (HQ + SYP merged)."""
    codes = sorted(set(tops), reverse=True)
    base = int(category) * 10**6
    for i, code in enumerate(codes):
        nxt = codes[i + 1] if i + 1 < len(codes) else None
        if nxt is None or code - nxt <= _OUTLIER_GAP:
            return code + 1
    return base + 1


def _peer_conn_ctx():
    from src.parts9_explorer.db import get_site_engine

    return get_site_engine("syp").connect()


def allocate_bcode(conn, category: Any) -> str:
    """Return the next free 8-digit BCODE for ``category`` (HQ ``conn`` is in a transaction).

    Takes a transaction-scoped application lock so two staff creating at once get
    different codes; checks SYP too and refuses when SYP cannot be read.
    """
    cat = normalize_category(category)
    if not cat:
        raise HqReceiveError("missing_category", "เลือกหมวดสินค้าก่อนสร้างสินค้า")
    if not valid_category(cat):
        raise HqReceiveError("bad_category", f"ไม่พบหมวดสินค้า {cat}")

    got = conn.execute(
        text(
            "SET NOCOUNT ON; DECLARE @rc int; "
            "EXEC @rc = sp_getapplock @Resource=:r, @LockMode='Exclusive', "
            f"@LockOwner='Transaction', @LockTimeout={_LOCK_TIMEOUT_MS}; SELECT @rc AS rc"
        ),
        {"r": _LOCK_RESOURCE},
    ).scalar()
    if got is None or int(got) < 0:
        raise HqReceiveError("bcode_busy", "ระบบกำลังสร้างรหัสสินค้าอยู่ ลองใหม่อีกครั้ง")

    try:
        with _peer_conn_ctx() as peer:
            tops = _top_codes(conn, cat) + _top_codes(peer, cat)
            candidate = pick_next(tops, cat)
            for _ in range(_MAX_TRIES):
                if candidate >= (int(cat) + 1) * 10**6:
                    break
                code = f"{candidate:0{BCODE_LEN}d}"
                in_hq = conn.execute(text(_EXISTS_SQL), {"bcode": code}).first()
                in_syp = peer.execute(text(_EXISTS_SQL), {"bcode": code}).first()
                if not in_hq and not in_syp:
                    return code
                candidate += 1
    except HqReceiveError:
        raise
    except Exception as exc:
        raise HqReceiveError(
            "bcode_alloc_failed", f"สร้างรหัสสินค้าอัตโนมัติไม่สำเร็จ (ตรวจ HQ/SYP): {exc}"
        ) from exc
    raise HqReceiveError("bcode_exhausted", f"รหัสสินค้าหมวด {cat} เต็มแล้ว")
