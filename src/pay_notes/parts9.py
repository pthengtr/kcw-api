from __future__ import annotations

from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.parts9_explorer.db import format_sql_error, get_site_engine
from src.pay_notes.noteno import NOTENO_MAX_LEN, display_noteno, format_suffixed_noteno
from src.pay_notes.remark import bill_month_to_ym, format_bill_month_display

_BKK = ZoneInfo("Asia/Bangkok")

_BILL_COLS = (
    "BILLNO, BILLDATE, ACCTNO, ACCTNAME, AFTERTAX, PAID, NOTENO, VOUCNO2, "
    "BILLTYPE, BOOKNO, CASHED, CANCELED, REMARKS"
)


def _site_key(site: str) -> str:
    return (site or "hq").strip().lower()


def is_cash_buy_bill(row: dict[str, Any] | None) -> bool:
    """True when PIMAS is a cash / COD purchase (BOOKNO=2 or CASHED=Y)."""
    if not row:
        return False
    bookno = str(row.get("BOOKNO") or "").strip()
    cashed = str(row.get("CASHED") or "").strip().upper()
    return bookno == "2" or cashed == "Y"


def cash_buy_sql(pimas_alias: str = "i") -> str:
    """PIMAS cash / COD purchase predicate."""
    alias = (pimas_alias or "i").strip() or "i"
    return f"""(
          LTRIM(RTRIM(COALESCE({alias}.BOOKNO, ''))) = '2'
          OR UPPER(LTRIM(RTRIM(COALESCE({alias}.CASHED, '')))) = 'Y'
        )"""


def credit_buy_sql(pimas_alias: str = "i") -> str:
    """PIMAS credit AP purchase (exclude cash / COD)."""
    return f"NOT {cash_buy_sql(pimas_alias)}"


def not_on_live_pay_note_sql(pimas_alias: str = "i") -> str:
    """True when PIMAS.NOTENO is empty or is not a live (non-canceled) PVMAS label.

    Pay-notes owns PIMAS.NOTENO for the billing-note stamp. New HQ-receive posts
    leave it blank (BILLNO holds the truncated supplier invoice); older rows may
    still have a vendor invoice in NOTENO. Treat the bill as free unless NOTENO
    matches an active PVMAS row for the same vendor.

    Always pass a PIMAS alias so unqualified NOTENO/ACCTNO inside the EXISTS
    subquery cannot bind to dbo.PVMAS (SQL Server would make NOT EXISTS always false).
    """
    alias = (pimas_alias or "i").strip() or "i"
    return f"""(
          ISNULL(LTRIM(RTRIM({alias}.NOTENO)), '') = ''
          OR NOT EXISTS (
            SELECT 1
            FROM dbo.PVMAS p
            WHERE LTRIM(RTRIM(p.ACCTNO)) = LTRIM(RTRIM({alias}.ACCTNO))
              AND LTRIM(RTRIM(p.NOTENO)) = LTRIM(RTRIM({alias}.NOTENO))
              AND ISNULL(p.CANCELED, 'N') <> 'Y'
          )
        )"""


def stampable_noteno_sql(
    *,
    allow_current_noteno: bool = False,
    pimas_alias: str = "i",
) -> str:
    """WHERE fragment: PIMAS row may receive a pay-note NOTENO stamp."""
    alias = (pimas_alias or "i").strip() or "i"
    free = not_on_live_pay_note_sql(alias)
    if allow_current_noteno:
        return f"(LTRIM(RTRIM({alias}.NOTENO)) = :noteno OR {free})"
    return free


def search_vendors(site: str, q: str, *, limit: int = 30) -> list[dict[str, Any]]:
    needle = (q or "").strip()
    if len(needle) < 1:
        return []
    eng = get_site_engine(_site_key(site))
    pat = f"%{needle}%"
    sql = text(
        """
        SELECT TOP (:lim)
          LTRIM(RTRIM(ACCTNO)) AS acctno,
          LTRIM(RTRIM(ACCTNAME)) AS acctname,
          LTRIM(RTRIM(COALESCE(MOBILE, ''))) AS tax_id
        FROM dbo.APMAS
        WHERE ISNULL(CANCELED, 'N') <> 'Y'
          AND (
            LTRIM(RTRIM(ACCTNO)) LIKE :pat
            OR LTRIM(RTRIM(ACCTNAME)) LIKE :pat
            OR LTRIM(RTRIM(COALESCE(MOBILE, ''))) LIKE :pat
          )
        ORDER BY ACCTNAME
        """
    )
    try:
        with eng.connect() as conn:
            rows = conn.execute(sql, {"pat": pat, "lim": limit}).mappings().all()
    except Exception as exc:
        raise RuntimeError(format_sql_error(exc, site=site)) from exc
    return [dict(r) for r in rows]


def list_pickable_bills(
    site: str,
    acctno: str,
    *,
    limit: int | None = None,
    pay_kind: str = "credit",
) -> list[dict[str, Any]]:
    """Open unpaid AP bills free for a new pay note.

    Default ``pay_kind='credit'`` excludes cash / COD so tab-1 create stays
    credit-only. Pass ``pay_kind='cash'`` for the ซื้อสด board, or ``'any'``
    for tests / remediations.

    No row cap by default — high-volume vendors must see every open bill for
    selection. Pass ``limit`` only for bounded previews.
    """
    acct = (acctno or "").strip()
    if not acct:
        return []
    eng = get_site_engine(_site_key(site))
    free = not_on_live_pay_note_sql("i")
    kind = (pay_kind or "credit").strip().lower()
    if kind == "cash":
        kind_clause = f"AND {cash_buy_sql('i')}"
    elif kind == "any":
        kind_clause = ""
    else:
        kind_clause = f"AND {credit_buy_sql('i')}"
    top_clause = "TOP (:lim) " if limit is not None else ""
    sql = text(
        f"""
        SELECT {top_clause}{_BILL_COLS}
        FROM dbo.PIMAS i
        WHERE LTRIM(RTRIM(i.ACCTNO)) = :acctno
          AND {free}
          AND ISNULL(LTRIM(RTRIM(i.VOUCNO2)), '') = ''
          AND ISNULL(i.PAID, 'N') = 'N'
          AND ISNULL(i.CANCELED, 'N') <> 'Y'
          {kind_clause}
        ORDER BY i.BILLDATE DESC, i.BILLNO DESC
        """
    )
    params: dict[str, Any] = {"acctno": acct}
    if limit is not None:
        params["lim"] = int(limit)
    try:
        with eng.connect() as conn:
            rows = conn.execute(sql, params).mappings().all()
    except Exception as exc:
        raise RuntimeError(format_sql_error(exc, site=site)) from exc
    return _format_bill_rows(rows)


def list_cash_buy_bills(
    site: str,
    *,
    acctno: str | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    """Unpaid cash / COD purchase bills free for ซื้อสด settle.

    When ``acctno`` is omitted, returns open cash bills across vendors
    (newest first). Optional ``limit`` for bounded previews only.
    """
    acct = (acctno or "").strip()
    eng = get_site_engine(_site_key(site))
    free = not_on_live_pay_note_sql("i")
    cash = cash_buy_sql("i")
    top_clause = "TOP (:lim) " if limit is not None else ""
    acct_clause = "AND LTRIM(RTRIM(i.ACCTNO)) = :acctno" if acct else ""
    sql = text(
        f"""
        SELECT {top_clause}{_BILL_COLS}
        FROM dbo.PIMAS i
        WHERE {free}
          AND ISNULL(LTRIM(RTRIM(i.VOUCNO2)), '') = ''
          AND ISNULL(i.PAID, 'N') = 'N'
          AND ISNULL(i.CANCELED, 'N') <> 'Y'
          AND {cash}
          {acct_clause}
        ORDER BY i.BILLDATE DESC, i.ACCTNO, i.BILLNO DESC
        """
    )
    params: dict[str, Any] = {}
    if acct:
        params["acctno"] = acct
    if limit is not None:
        params["lim"] = int(limit)
    try:
        with eng.connect() as conn:
            rows = conn.execute(sql, params).mappings().all()
    except Exception as exc:
        raise RuntimeError(format_sql_error(exc, site=site)) from exc
    return _format_bill_rows(rows)


_CASH_BUY_HISTORY_PAGE_SIZES = (25, 50, 100)


def parse_iso_date(raw: str | None) -> date | None:
    text = (raw or "").strip()[:10]
    if not text:
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _bill_keys_sql(
    keys: list[tuple[str, str]], prefix: str, params: dict[str, Any]
) -> str:
    """Predicate matching ``(ACCTNO, BILLNO)`` keys; adds its values to ``params``."""
    parts = []
    for n, (acct, billno) in enumerate(keys):
        parts.append(
            f"(LTRIM(RTRIM(i.ACCTNO)) = :{prefix}a{n} AND LTRIM(RTRIM(i.BILLNO)) = :{prefix}b{n})"
        )
        params[f"{prefix}a{n}"] = acct
        params[f"{prefix}b{n}"] = billno
    return f"({' OR '.join(parts)})"


def list_cash_buy_history(
    site: str,
    *,
    q: str = "",
    date_from: str | None = None,
    date_to: str | None = None,
    page: int = 1,
    page_size: int = 25,
    missed: list[tuple[str, str]] | None = None,
    extra: list[tuple[str, str]] | None = None,
) -> dict[str, Any]:
    """Paid cash / COD purchase bills (PARTS9 + new-system), paginated.

    Includes bills with PAID='Y' and/or VOUCNO2 set — even when there is no
    payment voucher — so staff can find PARTS9-settled COD history.

    The date range reads ``PIMAS.BILLDATE``; ``missed`` / ``extra`` bill keys from
    ``db.cash_bill_date_shifts`` correct it to the supplier's bill date.
    """
    needle = (q or "").strip()
    d_from = parse_iso_date(date_from)
    d_to = parse_iso_date(date_to)
    size = int(page_size or 25)
    if size not in _CASH_BUY_HISTORY_PAGE_SIZES:
        size = 25
    pg = max(1, int(page or 1))

    eng = get_site_engine(_site_key(site))
    cash = cash_buy_sql("i")
    paid = """(
          ISNULL(i.PAID, 'N') = 'Y'
          OR ISNULL(LTRIM(RTRIM(i.VOUCNO2)), '') <> ''
        )"""
    clauses = [
        "ISNULL(i.CANCELED, 'N') <> 'Y'",
        f"AND {cash}",
        f"AND {paid}",
    ]
    params: dict[str, Any] = {}
    if needle:
        clauses.append(
            """
          AND (
            LTRIM(RTRIM(i.ACCTNO)) LIKE :pat
            OR LTRIM(RTRIM(i.ACCTNAME)) LIKE :pat
            OR LTRIM(RTRIM(i.BILLNO)) LIKE :pat
          )
            """
        )
        params["pat"] = f"%{needle}%"
    in_range: list[str] = []
    if d_from is not None:
        in_range.append("CAST(i.BILLDATE AS date) >= :d_from")
        params["d_from"] = d_from
    if d_to is not None:
        in_range.append("CAST(i.BILLDATE AS date) <= :d_to")
        params["d_to"] = d_to
    if in_range:
        date_clause = " AND ".join(in_range)
        if extra:
            date_clause += f" AND NOT {_bill_keys_sql(extra, 'x', params)}"
        if missed:
            date_clause = f"({date_clause}) OR {_bill_keys_sql(missed, 'm', params)}"
        clauses.append(f"AND ({date_clause})")
    where = "\n          ".join(clauses)
    count_sql = text(
        f"""
        SELECT COUNT(1) AS total
        FROM dbo.PIMAS i
        WHERE {where}
        """
    )
    data_sql = text(
        f"""
        SELECT
          LTRIM(RTRIM(i.BILLNO)) AS BILLNO,
          i.BILLDATE,
          LTRIM(RTRIM(i.ACCTNO)) AS ACCTNO,
          LTRIM(RTRIM(i.ACCTNAME)) AS ACCTNAME,
          i.AFTERTAX,
          LTRIM(RTRIM(COALESCE(i.PAID, 'N'))) AS PAID,
          LTRIM(RTRIM(COALESCE(i.NOTENO, ''))) AS NOTENO,
          LTRIM(RTRIM(COALESCE(i.VOUCNO2, ''))) AS VOUCNO2,
          i.VOUCDATE2,
          LTRIM(RTRIM(COALESCE(i.BOOKNO, ''))) AS BOOKNO,
          LTRIM(RTRIM(COALESCE(i.CASHED, ''))) AS CASHED
        FROM dbo.PIMAS i
        WHERE {where}
        ORDER BY
          COALESCE(i.VOUCDATE2, i.BILLDATE) DESC,
          i.ACCTNO,
          i.BILLNO DESC
        OFFSET :off ROWS FETCH NEXT :lim ROWS ONLY
        """
    )
    try:
        with eng.connect() as conn:
            total = int(conn.execute(count_sql, params).scalar() or 0)
            pages = max(1, (total + size - 1) // size) if total else 1
            pg = min(pg, pages)
            page_params = {**params, "lim": size, "off": (pg - 1) * size}
            rows = conn.execute(data_sql, page_params).mappings().all()
    except Exception as exc:
        raise RuntimeError(format_sql_error(exc, site=site)) from exc

    items = _format_bill_rows(rows)
    for item in items:
        item["VOUCDATE2"] = _iso_date(item.get("VOUCDATE2"))
    return {
        "items": items,
        "total": total,
        "page": pg,
        "page_size": size,
        "pages": pages,
    }


def _iso_date(val: Any) -> Any:
    if isinstance(val, datetime):
        return val.date().isoformat()
    if isinstance(val, date):
        return val.isoformat()
    return val


def _to_float(val: Any, default: float = 0.0) -> float:
    if val is None:
        return default
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _format_bill_rows(rows) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["BILLDATE"] = _iso_date(item.get("BILLDATE"))
        if "AFTERTAX" in item:
            item["AFTERTAX"] = _to_float(item.get("AFTERTAX"))
        out.append(item)
    return out


def bpdet_pay_info_map(site: str, voucnums: list[str]) -> dict[str, dict[str, Any]]:
    """First BPDET line per VOUCNO: chkdate, bankname, chkno (for cash-buy history)."""
    nums = [v.strip() for v in voucnums if (v or "").strip()]
    if not nums:
        return {}
    eng = get_site_engine(_site_key(site))
    placeholders = ", ".join(f":v{i}" for i in range(len(nums)))
    params = {f"v{i}": n for i, n in enumerate(nums)}
    sql = text(
        f"""
        SELECT LTRIM(RTRIM(VOUCNO)) AS voucno,
               LTRIM(RTRIM(COALESCE(CHKNO, ''))) AS chkno,
               CHKDATE,
               LTRIM(RTRIM(COALESCE(BANKNAME, ''))) AS bankname
        FROM dbo.BPDET
        WHERE LTRIM(RTRIM(VOUCNO)) IN ({placeholders})
          AND ISNULL(CANCELED, 'N') <> 'Y'
        ORDER BY VOUCNO, CHKDATE, CHKNO
        """
    )
    try:
        with eng.connect() as conn:
            rows = conn.execute(sql, params).mappings().all()
    except Exception:
        return {}
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        vo = str(row.get("voucno") or "").strip()
        if not vo or vo in out:
            continue
        out[vo] = {
            "chkno": str(row.get("chkno") or ""),
            "chkdate": _iso_date(row.get("CHKDATE")),
            "bankname": str(row.get("bankname") or ""),
            "settle_method": infer_settle_method(str(row.get("chkno") or "")),
        }
    return out


def attach_pidet_lines(bills: list[dict[str, Any]], lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach PIDET rows onto each PIMAS bill (qty / price / amount)."""
    by_bill: dict[str, list[dict[str, Any]]] = {}
    for line in lines:
        bno = str(line.get("BILLNO") or "").strip()
        by_bill.setdefault(bno, []).append(line)
    out: list[dict[str, Any]] = []
    for bill in bills:
        item = dict(bill)
        bno = str(item.get("BILLNO") or "").strip()
        item["lines"] = list(by_bill.get(bno, []))
        out.append(item)
    return out


def fetch_bills_for_note(
    site: str,
    acctno: str,
    billnos: list[str],
    *,
    engine: Engine | None = None,
    noteno: str | None = None,
    pay_kind: str = "any",
) -> list[dict[str, Any]]:
    """Load stampable unpaid bills by BILLNO.

    ``pay_kind``: ``credit`` / ``cash`` / ``any`` (default) filters BOOKNO/CASHED.
    """
    acct = (acctno or "").strip()
    note = (noteno or "").strip()
    nums = [b.strip() for b in billnos if (b or "").strip()]
    if not acct or not nums:
        return []
    eng = engine or get_site_engine(_site_key(site))
    placeholders = ", ".join(f":b{i}" for i in range(len(nums)))
    params: dict[str, Any] = {"acctno": acct}
    for i, b in enumerate(nums):
        params[f"b{i}"] = b
    if note:
        params["noteno"] = note
        noteno_clause = f"AND {stampable_noteno_sql(allow_current_noteno=True, pimas_alias='i')}"
    else:
        noteno_clause = f"AND {stampable_noteno_sql(allow_current_noteno=False, pimas_alias='i')}"
    kind = (pay_kind or "any").strip().lower()
    if kind == "cash":
        kind_clause = f"AND {cash_buy_sql('i')}"
    elif kind == "credit":
        kind_clause = f"AND {credit_buy_sql('i')}"
    else:
        kind_clause = ""
    sql = text(
        f"""
        SELECT {_BILL_COLS}, JOURMODE
        FROM dbo.PIMAS i
        WHERE LTRIM(RTRIM(i.ACCTNO)) = :acctno
          AND LTRIM(RTRIM(i.BILLNO)) IN ({placeholders})
          {noteno_clause}
          AND ISNULL(LTRIM(RTRIM(i.VOUCNO2)), '') = ''
          AND ISNULL(i.PAID, 'N') = 'N'
          AND ISNULL(i.CANCELED, 'N') <> 'Y'
          {kind_clause}
        """
    )
    with eng.connect() as conn:
        rows = conn.execute(sql, params).mappings().all()
    return [dict(r) for r in rows]


def list_note_bills(
    site: str,
    acctno: str,
    noteno: str,
    *,
    engine: Engine | None = None,
) -> list[dict[str, Any]]:
    """Bills currently stamped on an unvouchered pay note (edit UI)."""
    return _list_pimas_for_note(
        site,
        acctno,
        noteno,
        engine=engine,
        unvouchered_only=True,
    )


def list_attached_bills(
    site: str,
    acctno: str,
    noteno: str,
    *,
    engine: Engine | None = None,
) -> list[dict[str, Any]]:
    """All PIMAS bills stamped on this note, including vouchered ones."""
    return _list_pimas_for_note(
        site,
        acctno,
        noteno,
        engine=engine,
        unvouchered_only=False,
    )


def _list_pimas_for_note(
    site: str,
    acctno: str,
    noteno: str,
    *,
    engine: Engine | None = None,
    unvouchered_only: bool = False,
) -> list[dict[str, Any]]:
    acct = (acctno or "").strip()
    note = (noteno or "").strip()
    if not acct or not note:
        return []
    eng = engine or get_site_engine(_site_key(site))
    extra = ""
    if unvouchered_only:
        extra = (
            "AND ISNULL(LTRIM(RTRIM(VOUCNO2)), '') = '' "
            "AND ISNULL(PAID, 'N') = 'N'"
        )
    sql = text(
        f"""
        SELECT {_BILL_COLS}, JOURMODE
        FROM dbo.PIMAS
        WHERE LTRIM(RTRIM(ACCTNO)) = :acctno
          AND LTRIM(RTRIM(NOTENO)) = :noteno
          {extra}
          AND ISNULL(CANCELED, 'N') <> 'Y'
        ORDER BY BILLDATE ASC, BILLNO ASC
        """
    )
    try:
        with eng.connect() as conn:
            rows = conn.execute(sql, {"acctno": acct, "noteno": note}).mappings().all()
    except Exception as exc:
        raise RuntimeError(format_sql_error(exc, site=site)) from exc
    return _format_bill_rows(rows)


def list_pidet_lines(
    site: str,
    billnos: list[str],
    *,
    engine: Engine | None = None,
) -> list[dict[str, Any]]:
    nums = [str(b or "").strip() for b in billnos if str(b or "").strip()]
    if not nums:
        return []
    eng = engine or get_site_engine(_site_key(site))
    placeholders = ", ".join(f":b{i}" for i in range(len(nums)))
    params = {f"b{i}": n for i, n in enumerate(nums)}
    sql = text(
        f"""
        SELECT
          LTRIM(RTRIM(CONVERT(nvarchar(80), BILLNO))) AS BILLNO,
          LINE,
          LTRIM(RTRIM(COALESCE(CONVERT(nvarchar(40), BCODE), ''))) AS BCODE,
          LTRIM(RTRIM(COALESCE(CONVERT(nvarchar(200), DETAIL), ''))) AS DETAIL,
          QTY,
          LTRIM(RTRIM(COALESCE(CONVERT(nvarchar(20), UI), ''))) AS UI,
          PRICE,
          AMOUNT
        FROM dbo.PIDET
        WHERE LTRIM(RTRIM(CONVERT(nvarchar(80), BILLNO))) IN ({placeholders})
          AND ISNULL(CANCELED, 'N') <> 'Y'
        ORDER BY BILLNO, LINE
        """
    )
    try:
        with eng.connect() as conn:
            rows = conn.execute(sql, params).mappings().all()
    except Exception as exc:
        raise RuntimeError(format_sql_error(exc, site=site)) from exc
    out: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["QTY"] = _to_float(item.get("QTY"))
        item["PRICE"] = _to_float(item.get("PRICE"))
        item["AMOUNT"] = _to_float(item.get("AMOUNT"))
        try:
            item["LINE"] = int(item.get("LINE") or 0)
        except (TypeError, ValueError):
            item["LINE"] = 0
        out.append(item)
    return out


def list_note_bills_with_lines(
    site: str,
    acctno: str,
    noteno: str,
    *,
    engine: Engine | None = None,
    unvouchered_only: bool = False,
) -> list[dict[str, Any]]:
    if unvouchered_only:
        bills = list_note_bills(site, acctno, noteno, engine=engine)
    else:
        bills = list_attached_bills(site, acctno, noteno, engine=engine)
    lines = list_pidet_lines(
        site,
        [str(b.get("BILLNO") or "") for b in bills],
        engine=engine,
    )
    return attach_pidet_lines(bills, lines)


def list_voucher_payments(
    site: str,
    voucno: str,
    *,
    engine: Engine | None = None,
) -> list[dict[str, Any]]:
    vo = (voucno or "").strip()
    if not vo:
        return []
    eng = engine or get_site_engine(_site_key(site))
    sql = text(
        """
        SELECT
          LTRIM(RTRIM(COALESCE(CHKNO, ''))) AS CHKNO,
          CHKDATE,
          CHKAMT,
          LTRIM(RTRIM(COALESCE(BANKNAME, ''))) AS BANKNAME,
          LTRIM(RTRIM(COALESCE(ACCTNO, ''))) AS ACCTNO,
          PAYTYPE
        FROM dbo.BPDET
        WHERE LTRIM(RTRIM(VOUCNO)) = :voucno
          AND ISNULL(CANCELED, 'N') <> 'Y'
        ORDER BY CHKDATE, CHKNO
        """
    )
    try:
        with eng.connect() as conn:
            rows = conn.execute(sql, {"voucno": vo}).mappings().all()
    except Exception as exc:
        raise RuntimeError(format_sql_error(exc, site=site)) from exc
    out: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["CHKDATE"] = _iso_date(item.get("CHKDATE"))
        item["CHKAMT"] = _to_float(item.get("CHKAMT"))
        item["settle_method"] = infer_settle_method(item.get("CHKNO"))
        out.append(item)
    return out


def list_bills_for_edit(site: str, acctno: str, noteno: str) -> list[dict[str, Any]]:
    """Attached bills (attached=true) plus pickable unnoted bills for edit UI."""
    attached = list_note_bills(site, acctno, noteno)
    attached_nos = {str(b.get("BILLNO") or "").strip() for b in attached}
    pickable = list_pickable_bills(site, acctno)
    out: list[dict[str, Any]] = []
    for bill in attached:
        item = dict(bill)
        item["attached"] = True
        out.append(item)
    for bill in pickable:
        bno = str(bill.get("BILLNO") or "").strip()
        if bno in attached_nos:
            continue
        item = dict(bill)
        item["attached"] = False
        out.append(item)
    return out


def note_exists(site: str, acctno: str, noteno: str, *, engine: Engine | None = None) -> bool:
    acct = (acctno or "").strip()
    note = (noteno or "").strip()
    if not acct or not note:
        return False
    eng = engine or get_site_engine(_site_key(site))
    sql = text(
        """
        SELECT TOP 1 1 AS ok FROM dbo.PVMAS
        WHERE LTRIM(RTRIM(ACCTNO)) = :acctno
          AND LTRIM(RTRIM(NOTENO)) = :noteno
          AND ISNULL(CANCELED, 'N') <> 'Y'
        """
    )
    with eng.connect() as conn:
        row = conn.execute(sql, {"acctno": acct, "noteno": note}).first()
    return row is not None


def open_unvouchered_note_exists(
    site: str,
    acctno: str,
    noteno: str,
    *,
    engine: Engine | None = None,
) -> bool:
    """Active pay note row waiting for voucher (create/recover gate)."""
    acct = (acctno or "").strip()
    note = (noteno or "").strip()
    if not acct or not note:
        return False
    eng = engine or get_site_engine(_site_key(site))
    sql = text(
        """
        SELECT TOP 1 1 AS ok FROM dbo.PVMAS
        WHERE LTRIM(RTRIM(ACCTNO)) = :acctno
          AND LTRIM(RTRIM(NOTENO)) = :noteno
          AND NOTED = 'Y'
          AND ISNULL(VOUCED, 'N') = 'N'
          AND ISNULL(CANCELED, 'N') <> 'Y'
        """
    )
    with eng.connect() as conn:
        row = conn.execute(sql, {"acctno": acct, "noteno": note}).first()
    return row is not None


def noteno_label_in_use(
    site: str,
    acctno: str,
    label: str,
    *,
    engine: Engine | None = None,
) -> bool:
    """True when any live PVMAS row or PIMAS stamp uses this exact NOTENO."""
    acct = (acctno or "").strip()
    note = (label or "").strip()
    if not acct or not note:
        return False
    eng = engine or get_site_engine(_site_key(site))
    sql = text(
        """
        SELECT TOP 1 1 AS ok
        FROM (
          SELECT LTRIM(RTRIM(NOTENO)) AS noteno
          FROM dbo.PVMAS
          WHERE LTRIM(RTRIM(ACCTNO)) = :acctno
            AND ISNULL(CANCELED, 'N') <> 'Y'
            AND ISNULL(LTRIM(RTRIM(NOTENO)), '') <> ''
          UNION
          SELECT LTRIM(RTRIM(NOTENO)) AS noteno
          FROM dbo.PIMAS
          WHERE LTRIM(RTRIM(ACCTNO)) = :acctno
            AND ISNULL(CANCELED, 'N') <> 'Y'
            AND ISNULL(LTRIM(RTRIM(NOTENO)), '') <> ''
        ) x
        WHERE LTRIM(RTRIM(noteno)) = :noteno
        """
    )
    with eng.connect() as conn:
        row = conn.execute(sql, {"acctno": acct, "noteno": note}).first()
    return row is not None


def resolve_stored_noteno(
    site: str,
    acctno: str,
    bare_noteno: str,
    *,
    engine: Engine | None = None,
) -> str:
    """Return bare label or bare_N when vendor label is already stamped in KSS."""
    bare = display_noteno(bare_noteno)
    if not bare:
        raise ValueError("noteno required")
    if len(bare) > NOTENO_MAX_LEN:
        raise ValueError(f"NOTENO exceeds {NOTENO_MAX_LEN} chars")
    if not noteno_label_in_use(site, acctno, bare, engine=engine):
        return bare
    for suffix in range(1, 1000):
        candidate = format_suffixed_noteno(bare, suffix)
        if not noteno_label_in_use(site, acctno, candidate, engine=engine):
            return candidate
    raise RuntimeError(f"no available NOTENO suffix for {acctno}/{bare}")


def open_note_has_mixed_pi_stamps(
    site: str,
    acctno: str,
    noteno: str,
    *,
    engine: Engine | None = None,
) -> bool:
    """Open note with both paid and unpaid PIMAS rows on the same NOTENO."""
    acct = (acctno or "").strip()
    note = (noteno or "").strip()
    if not acct or not note:
        return False
    eng = engine or get_site_engine(_site_key(site))
    sql = text(
        """
        SELECT
          SUM(CASE WHEN i.PAID = 'Y' OR ISNULL(LTRIM(RTRIM(i.VOUCNO2)), '') <> '' THEN 1 ELSE 0 END) AS paid_cnt,
          SUM(CASE WHEN ISNULL(i.PAID, 'N') = 'N' AND ISNULL(LTRIM(RTRIM(i.VOUCNO2)), '') = '' THEN 1 ELSE 0 END) AS open_cnt
        FROM dbo.PIMAS i
        WHERE LTRIM(RTRIM(i.ACCTNO)) = :acctno
          AND LTRIM(RTRIM(i.NOTENO)) = :noteno
          AND ISNULL(i.CANCELED, 'N') <> 'Y'
        """
    )
    with eng.connect() as conn:
        row = conn.execute(sql, {"acctno": acct, "noteno": note}).mappings().first()
    if not row:
        return False
    return int(row.get("paid_cnt") or 0) > 0 and int(row.get("open_cnt") or 0) > 0


def list_pending_notes(site: str, reminders: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Inner join KSS PVMAS with pay_note.reminder rows.

    Reads every open note in one parameter-free query and joins here. Listing the
    reminder keys in SQL would hit SQL Server's 2100-parameter cap as history grows.
    """
    if not reminders:
        return []
    eng = get_site_engine(_site_key(site))
    sql = text(
        """
        SELECT LTRIM(RTRIM(ACCTNO)) AS acctno,
               LTRIM(RTRIM(ACCTNAME)) AS acctname,
               LTRIM(RTRIM(NOTENO)) AS noteno,
               NOTEDATE, BILLCNT, BILLAMT, VOUCED, VOUCNO
        FROM dbo.PVMAS
        WHERE NOTED = 'Y'
          AND ISNULL(VOUCED, 'N') = 'N'
          AND ISNULL(CANCELED, 'N') <> 'Y'
        """
    )
    try:
        with eng.connect() as conn:
            rows = conn.execute(sql).mappings().all()
    except Exception as exc:
        raise RuntimeError(format_sql_error(exc, site=site)) from exc
    by_key = {(r["acctno"], r["noteno"]): dict(r) for r in rows}
    out: list[dict[str, Any]] = []
    for rem in reminders:
        acct = rem.get("acctno", "").strip()
        note = rem.get("noteno", "").strip()
        pvmas = by_key.get((acct, note))
        if not pvmas:
            continue
        merged = {**pvmas, "reminder": rem}
        method = (rem.get("settle_method") or "").strip().lower()
        merged["settle_method"] = method if method in ("transfer", "cheque", "cash") else "transfer"
        nd = pvmas.get("NOTEDATE")
        if isinstance(nd, datetime):
            merged["NOTEDATE"] = nd.date().isoformat()
        out.append(merged)
    out.sort(key=lambda x: (x.get("reminder") or {}).get("due_date") or "")
    return out


def infer_settle_method(chkno: str | None) -> str:
    """Map BPDET.CHKNO to transfer | cheque | cash for the voucher board."""
    text = (chkno or "").strip()
    if not text:
        return "cash"
    if text == "โอน":
        return "transfer"
    return "cheque"


def _bpdet_chkno_map(eng: Engine, voucnums: list[str]) -> dict[str, str] | None:
    nums = [v.strip() for v in voucnums if (v or "").strip()]
    if not nums:
        return {}
    placeholders = ", ".join(f":v{i}" for i in range(len(nums)))
    params = {f"v{i}": n for i, n in enumerate(nums)}
    sql = text(
        f"""
        SELECT LTRIM(RTRIM(VOUCNO)) AS voucno,
               LTRIM(RTRIM(COALESCE(CHKNO, ''))) AS chkno
        FROM dbo.BPDET
        WHERE LTRIM(RTRIM(VOUCNO)) IN ({placeholders})
          AND ISNULL(CANCELED, 'N') <> 'Y'
        """
    )
    try:
        with eng.connect() as conn:
            rows = conn.execute(sql, params).mappings().all()
    except Exception:
        return None
    out: dict[str, str] = {}
    for row in rows:
        vo = str(row.get("voucno") or "").strip()
        if vo and vo not in out:
            out[vo] = str(row.get("chkno") or "")
    return out


def bangkok_today() -> date:
    return datetime.now(_BKK).date()


def get_note_header(site: str, acctno: str, noteno: str) -> dict[str, Any] | None:
    acct = (acctno or "").strip()
    note = (noteno or "").strip()
    if not acct or not note:
        return None
    eng = get_site_engine(_site_key(site))
    sql = text(
        """
        SELECT TOP 1
          LTRIM(RTRIM(ACCTNO)) AS acctno,
          LTRIM(RTRIM(ACCTNAME)) AS acctname,
          LTRIM(RTRIM(NOTENO)) AS noteno,
          NOTEDATE, BILLCNT, BILLAMT, DISCOUNT, NETAMT,
          LTRIM(RTRIM(COALESCE(VOUCNO, ''))) AS voucno,
          VOUCDATE, VOUCED, JOURMODE, PAID, CHKAMT
        FROM dbo.PVMAS
        WHERE LTRIM(RTRIM(ACCTNO)) = :acctno
          AND LTRIM(RTRIM(NOTENO)) = :noteno
          AND ISNULL(CANCELED, 'N') <> 'Y'
        """
    )
    with eng.connect() as conn:
        row = conn.execute(sql, {"acctno": acct, "noteno": note}).mappings().first()
    if not row:
        return None
    out = dict(row)
    for key in ("NOTEDATE", "VOUCDATE"):
        val = out.get(key)
        if isinstance(val, datetime):
            out[key] = val.date().isoformat()
        elif isinstance(val, date):
            out[key] = val.isoformat()
    return out


def get_note_by_voucno(site: str, voucno: str) -> dict[str, Any] | None:
    vo = (voucno or "").strip()
    if not vo:
        return None
    eng = get_site_engine(_site_key(site))
    sql = text(
        """
        SELECT TOP 1
          LTRIM(RTRIM(ACCTNO)) AS acctno,
          LTRIM(RTRIM(ACCTNAME)) AS acctname,
          LTRIM(RTRIM(NOTENO)) AS noteno,
          NOTEDATE, BILLCNT, BILLAMT, DISCOUNT, NETAMT,
          LTRIM(RTRIM(COALESCE(VOUCNO, ''))) AS voucno,
          VOUCDATE, VOUCED, JOURMODE, PAID, CHKAMT
        FROM dbo.PVMAS
        WHERE LTRIM(RTRIM(VOUCNO)) = :voucno
          AND ISNULL(CANCELED, 'N') <> 'Y'
        """
    )
    with eng.connect() as conn:
        row = conn.execute(sql, {"voucno": vo}).mappings().first()
    if not row:
        return None
    out = dict(row)
    for key in ("NOTEDATE", "VOUCDATE"):
        val = out.get(key)
        if isinstance(val, datetime):
            out[key] = val.date().isoformat()
        elif isinstance(val, date):
            out[key] = val.isoformat()
    return out


# SQL Server allows 2100 parameters per statement; each note key uses two.
_NOTE_KEYS_PER_QUERY = 1000


def list_vouchered_notes(
    site: str,
    reminders: list[dict[str, Any]],
    *,
    with_payment: bool = True,
) -> list[dict[str, Any]]:
    """Notes from this service that are vouchered in KSS (for proof queue).

    ``with_payment=False`` skips the BPDET read; call ``attach_voucher_payment``
    on just the rows that need chkno / settle_method.
    """
    if not reminders:
        return []
    eng = get_site_engine(_site_key(site))
    keys = [
        (r["acctno"].strip(), r["noteno"].strip())
        for r in reminders
        if r.get("acctno") and r.get("noteno")
    ]
    if not keys:
        return []
    rows: list[Any] = []
    try:
        with eng.connect() as conn:
            for start in range(0, len(keys), _NOTE_KEYS_PER_QUERY):
                clauses = []
                params: dict[str, Any] = {}
                for i, (acct, note) in enumerate(keys[start : start + _NOTE_KEYS_PER_QUERY]):
                    clauses.append(f"(LTRIM(RTRIM(ACCTNO)) = :a{i} AND LTRIM(RTRIM(NOTENO)) = :n{i})")
                    params[f"a{i}"] = acct
                    params[f"n{i}"] = note
                where = " OR ".join(clauses)
                sql = text(
                    f"""
                    SELECT LTRIM(RTRIM(ACCTNO)) AS acctno,
                           LTRIM(RTRIM(ACCTNAME)) AS acctname,
                           LTRIM(RTRIM(NOTENO)) AS noteno,
                           LTRIM(RTRIM(VOUCNO)) AS voucno,
                           VOUCDATE, BILLAMT, NETAMT, PAYAMT, CHKAMT
                    FROM dbo.PVMAS
                    WHERE VOUCED = 'Y'
                      AND ISNULL(LTRIM(RTRIM(VOUCNO)), '') <> ''
                      AND ISNULL(CANCELED, 'N') <> 'Y'
                      AND ({where})
                    """
                )
                rows.extend(conn.execute(sql, params).mappings().all())
    except Exception as exc:
        raise RuntimeError(format_sql_error(exc, site=site)) from exc
    by_key = {(r["acctno"], r["noteno"]): dict(r) for r in rows}
    out: list[dict[str, Any]] = []
    for rem in reminders:
        acct = rem.get("acctno", "").strip()
        note = rem.get("noteno", "").strip()
        pvmas = by_key.get((acct, note))
        if not pvmas:
            continue
        merged = {**pvmas, "reminder": rem}
        vd = pvmas.get("VOUCDATE")
        if isinstance(vd, datetime):
            merged["VOUCDATE"] = vd.date().isoformat()
        elif isinstance(vd, date):
            merged["VOUCDATE"] = vd.isoformat()
        out.append(merged)
    out.sort(key=lambda x: x.get("VOUCDATE") or "")
    if with_payment:
        attach_voucher_payment(site, out)
    return out


def attach_voucher_payment(site: str, rows: list[dict[str, Any]]) -> None:
    """Add chkno / settle_method from BPDET to vouchered rows, in place."""
    eng = get_site_engine(_site_key(site))
    for start in range(0, len(rows), _NOTE_KEYS_PER_QUERY):
        batch = rows[start : start + _NOTE_KEYS_PER_QUERY]
        chk_map = _bpdet_chkno_map(eng, [str(r.get("voucno") or "") for r in batch])
        if chk_map is None:
            continue
        for row in batch:
            chkno = chk_map.get(str(row.get("voucno") or "").strip(), "")
            row["chkno"] = chkno
            row["settle_method"] = infer_settle_method(chkno)


def _vouchered_search_text(row: dict[str, Any]) -> str:
    rem = row.get("reminder") or {}
    month = bill_month_to_ym(rem.get("bill_month"))
    parts = [
        row.get("acctno"),
        row.get("acctname"),
        row.get("noteno"),
        row.get("voucno"),
        str(row.get("VOUCDATE") or "")[:10],
        rem.get("remark"),
        rem.get("remark_extra"),
        month,
        format_bill_month_display(month),
    ]
    return " ".join(str(p or "") for p in parts).lower()


def filter_vouchered_rows(
    rows: list[dict[str, Any]],
    *,
    q: str = "",
    bill_month: str = "",
    date_from: str = "",
    date_to: str = "",
) -> list[dict[str, Any]]:
    """Search / filter vouchered rows, newest payment first."""
    needle = (q or "").strip().lower()
    month = (bill_month or "").strip()
    d_from = (date_from or "").strip()
    d_to = (date_to or "").strip()
    out: list[dict[str, Any]] = []
    for row in rows:
        paid = str(row.get("VOUCDATE") or "")[:10]
        if d_from and (not paid or paid < d_from):
            continue
        if d_to and (not paid or paid > d_to):
            continue
        if month and bill_month_to_ym((row.get("reminder") or {}).get("bill_month")) != month:
            continue
        if needle and needle not in _vouchered_search_text(row):
            continue
        out.append(row)
    out.sort(
        key=lambda r: (str(r.get("VOUCDATE") or "")[:10], str(r.get("voucno") or "")),
        reverse=True,
    )
    return out
