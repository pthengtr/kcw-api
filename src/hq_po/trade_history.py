"""Purchase and sales line history for the HQ PO Insight panel."""

from __future__ import annotations

import logging
import time
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text

from src.db.engine import get_engine
from src.hq_po.guards import HqPoError
from src.purchase_cost import attach_unit_cost

_BANGKOK = ZoneInfo("Asia/Bangkok")
_ALLOWED_MONTHS = {0, 3, 6, 12, 24}
_ROW_LIMIT = 80
_log = logging.getLogger(__name__)
# The Supabase warehouse only keeps a rolling window of bills (HQ ~2 years, SYP sales
# less). Older lines are read live from PARTS9 so history is not cut off.
_FLOOR_TTL_SEC = 3600
_floor_cache: dict[str, tuple[float, str | None]] = {}
# Sales docs that are not real sales (match curated BILLTYPE_STD / SA filter).
_NON_SALE_PREFIXES = ("TF", "3TF", "TFV", "3TFV", "DN", "3DN", "TAR", "3TAR", "SA", "3SA")


def _num(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _site(site: str | None) -> str:
    return "syp" if str(site or "").strip().lower() == "syp" else "hq"


def _months(raw: Any) -> int:
    try:
        n = int(raw)
    except (TypeError, ValueError):
        n = 0
    return n if n in _ALLOWED_MONTHS else 0


def _since(months: int) -> str | None:
    if months <= 0:
        return None
    day = datetime.now(_BANGKOK).date() - timedelta(days=months * 30)
    return day.isoformat()


def _branch_code(site: str) -> str:
    return "SYP" if site == "syp" else "HQ"


def _clean_row(row: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in row.items():
        if isinstance(value, datetime):
            out[key.lower()] = value.date().isoformat()
        elif isinstance(value, date):
            out[key.lower()] = value.isoformat()
        elif isinstance(value, Decimal):
            out[key.lower()] = float(value)
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            out[key.lower()] = float(value)
        else:
            out[key.lower()] = str(value or "").strip()
    return out


def _is_legacy_parts9_bn(billno: str) -> bool:
    """True for old HQ-receive PARTS9 keys ``BN`` + Buddhist YYMM + 5-digit seq.

    Distinct from pay-note ``BN-YYYYMM#####``, modern truncated vendor invoices
    (may also start with ``BN``), and Supabase-only ``KBN…`` ids.
    """
    s = str(billno or "").strip().upper()
    return len(s) == 11 and s.startswith("BN") and s[2:].isdigit()


def _looks_like_pay_note(noteno: str) -> bool:
    """Pay-notes / ใบวางบิล stamps in PIMAS.NOTENO (not a supplier invoice)."""
    n = str(noteno or "").strip().upper()
    if not n:
        return False
    if n.startswith("BN-") or n.startswith("BIL-"):
        return True
    return False


def _overlay_vendor_billnos(rows: list[dict[str, Any]]) -> None:
    """Fill vendor_billno on legacy PARTS9 ``BN*`` rows from hq_receive.receipts."""
    need = [
        str(row.get("billno") or "").strip()
        for row in rows
        if _is_legacy_parts9_bn(str(row.get("billno") or ""))
        and not str(row.get("vendor_billno") or "").strip()
    ]
    if not need:
        return
    try:
        from src.hq_receive.db_v2 import vendor_billnos_for_pimas

        mapping = vendor_billnos_for_pimas(need)
    except Exception:
        _log.debug("hq_receive vendor_billno overlay failed", exc_info=True)
        return
    if not mapping:
        return
    for row in rows:
        billno = str(row.get("billno") or "").strip()
        if str(row.get("vendor_billno") or "").strip():
            continue
        vb = mapping.get(billno)
        if vb:
            row["vendor_billno"] = vb


def annotate_purchase_bill_labels(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Prefer supplier invoice for display; keep BILLNO for links.

    Modern HQ-receive: ``BILLNO`` is the truncated supplier invoice; ``NOTENO`` is
    pay-notes-owned and must not become the bill label (that caused
    ``BIL-H-… · BN D-H-…`` swaps in purchase history).

    Legacy PARTS9 ``BN######``: ``BILLNO`` is the KCW id; supplier invoice comes
    from Supabase overlay, else leftover ``NOTENO`` when it is not a pay-note.
    """
    _overlay_vendor_billnos(rows)
    for row in rows:
        billno = str(row.get("billno") or "").strip()
        noteno = str(row.get("noteno") or "").strip()
        row["noteno"] = noteno
        if _is_legacy_parts9_bn(billno):
            overlay = str(row.get("vendor_billno") or "").strip()
            legacy_note = noteno if noteno and not _looks_like_pay_note(noteno) else ""
            vendor = overlay or legacy_note or billno
        else:
            # BILLNO already holds the truncated vendor invoice.
            vendor = billno
        row["vendor_billno"] = vendor
        row["bill_label"] = vendor or billno
    return rows


def purchase_history(bcode: str, *, site: str = "hq", months: int = 0) -> dict[str, Any]:
    code = str(bcode or "").strip()
    if not code:
        raise HqPoError("missing", "ไม่มีรหัสสินค้า")
    site_l = _site(site)
    months_n = _months(months)
    if site_l == "syp":
        return _purchase_parts9(code, site="syp", months=months_n)
    return _purchase_warehouse(code, months=months_n)


def sales_history(bcode: str, *, site: str = "hq", months: int = 0) -> dict[str, Any]:
    code = str(bcode or "").strip()
    if not code:
        raise HqPoError("missing", "ไม่มีรหัสสินค้า")
    site_l = _site(site)
    months_n = _months(months)
    return _sales_warehouse(code, branch=_branch_code(site_l), months=months_n)


def bill_detail(
    *,
    kind: str,
    billno: str,
    site: str = "hq",
    bcode: str = "",
) -> dict[str, Any]:
    doc = str(billno or "").strip()
    if not doc:
        raise HqPoError("missing", "ไม่มีเลขบิล")
    kind_l = str(kind or "").strip().lower()
    site_l = _site(site)
    if kind_l in ("purchase", "pi", "buy"):
        if site_l == "syp":
            return _purchase_bill_parts9(doc, site="syp", bcode=bcode)
        return _purchase_bill_warehouse(doc, bcode=bcode)
    if kind_l in ("sales", "si", "sell"):
        return _sales_bill_warehouse(doc, branch=_branch_code(site_l), bcode=bcode)
    raise HqPoError("missing", "เลือกได้แค่ประวัติซื้อหรือประวัติขาย")


def _purchase_warehouse(bcode: str, *, months: int) -> dict[str, Any]:
    since = _since(months)
    sql = text(
        """
        with base as (
            select
                trim(coalesce(p."BILLDATE", '')) as billdate,
                trim(coalesce(p."BILLNO", '')) as billno,
                trim(coalesce(m."NOTENO", '')) as noteno,
                trim(coalesce(p."ACCTNO", '')) as acctno,
                trim(coalesce(a."ACCTNAME", '')) as acctname,
                cast(nullif(replace(coalesce(p."QTY", '0'), ',', ''), '') as numeric) as qty,
                cast(nullif(replace(coalesce(p."PRICE", '0'), ',', ''), '') as numeric) as price,
                cast(nullif(replace(coalesce(p."AMOUNT", '0'), ',', ''), '') as numeric) as amount,
                trim(coalesce(p."TAXIC", '')) as taxic
            from raw_kcw.raw_hq_pidet_purchase_lines p
            left join raw_kcw.raw_hq_apmas_payable a
              on trim(coalesce(a."ACCTNO", '')) = trim(coalesce(p."ACCTNO", ''))
            left join raw_kcw.raw_hq_pimas_purchase_bills m
              on trim(coalesce(m."BILLNO", '')) = trim(coalesce(p."BILLNO", ''))
             and trim(coalesce(m."BILLDATE", '')) = trim(coalesce(p."BILLDATE", ''))
            where trim(coalesce(p."BCODE", '')) = :bcode
              and coalesce(trim(p."CANCELED"), '') <> 'Y'
              and (
                    cast(:since as text) is null
                    or cast(:since as text) = ''
                    or trim(coalesce(p."BILLDATE", '')) >= cast(:since as text)
                  )
        )
        select *
        from base
        order by billdate desc, billno desc
        limit :lim
        """
    )
    with get_engine().connect() as conn:
        rows = [_clean_row(dict(r)) for r in conn.execute(
            sql, {"bcode": bcode, "since": since or "", "lim": _ROW_LIMIT}
        ).mappings()]
    rows = _backfill_live(
        rows,
        floor_key="hq_purchase",
        floor_sql=text('select min(trim("BILLDATE")) from raw_kcw.raw_hq_pidet_purchase_lines'),
        since=since,
        fetch=lambda before, lim: _purchase_live(bcode, "hq", since, before, lim),
    )
    annotate_purchase_bill_labels(rows)
    attach_unit_cost(rows, site="hq")
    return {
        "kind": "purchase",
        "site": "hq",
        "bcode": bcode,
        "months": months,
        "rows": rows,
        "total": len(rows),
    }


def _sales_warehouse(bcode: str, *, branch: str, months: int) -> dict[str, Any]:
    since = _since(months)
    sql = text(
        """
        with base as (
            select
                trim(coalesce(s."BILLDATE", '')) as billdate,
                trim(coalesce(s."BILLNO", '')) as billno,
                trim(coalesce(s."BRANCH", '')) as branch,
                trim(coalesce(s."ACCTNO", '')) as acctno,
                trim(coalesce(a."ACCTNAME", '')) as acctname,
                cast(nullif(replace(coalesce(s."QTY", '0'), ',', ''), '') as numeric) as qty,
                cast(nullif(replace(coalesce(s."PRICE", '0'), ',', ''), '') as numeric) as price,
                case
                    when coalesce(s."AMOUNT_NUM", '') <> ''
                        then cast(nullif(replace(coalesce(s."AMOUNT_NUM", '0'), ',', ''), '') as numeric)
                    else cast(nullif(replace(coalesce(s."AMOUNT", '0'), ',', ''), '') as numeric)
                end as amount,
                cast(nullif(replace(coalesce(s."LAST_PURCHASE_COST", ''), ',', ''), '') as numeric) as cost,
                trim(coalesce(s."COST_STATUS", '')) as cost_status,
                trim(coalesce(s."TAXIC", '')) as taxic
            from curated_kcw.fact_sales_all s
            left join raw_kcw.raw_hq_armas_receivable a
              on trim(coalesce(a."ACCTNO", '')) = trim(coalesce(s."ACCTNO", ''))
            where trim(coalesce(s."BCODE", '')) = :bcode
              and upper(trim(coalesce(s."BRANCH", ''))) = :branch
              and coalesce(s."CANCELED", '') <> 'Y'
              and coalesce(s."JOURMODE", '') <> '0'
              and coalesce(s."BILLTYPE_STD", '') not in ('DN', 'TAR', 'TF', 'TFV')
              and upper(btrim(s."BILLNO")) !~ '^(3)?SA'
              and (
                    cast(:since as text) is null
                    or cast(:since as text) = ''
                    or trim(coalesce(s."BILLDATE", '')) >= cast(:since as text)
                  )
        )
        select
            billdate, billno, branch, acctno, acctname, qty, price, amount, cost, cost_status, taxic,
            case
                when cost is null or qty is null then null
                else amount - (cost * qty)
            end as profit
        from base
        order by billdate desc, billno desc
        limit :lim
        """
    )
    with get_engine().connect() as conn:
        rows = [_clean_row(dict(r)) for r in conn.execute(
            sql,
            {"bcode": bcode, "branch": branch, "since": since or "", "lim": _ROW_LIMIT},
        ).mappings()]
    site_l = "syp" if branch == "SYP" else "hq"
    rows = _backfill_live(
        rows,
        floor_key=f"{site_l}_sales",
        floor_sql=text(
            'select min(trim("BILLDATE")) from curated_kcw.fact_sales_all '
            'where upper(trim(coalesce("BRANCH", \'\'))) = :branch'
        ),
        floor_params={"branch": branch},
        since=since,
        fetch=lambda before, lim: _sales_live(bcode, site_l, since, before, lim),
    )
    return {
        "kind": "sales",
        "site": "syp" if branch == "SYP" else "hq",
        "bcode": bcode,
        "months": months,
        "rows": rows,
        "total": len(rows),
    }


def _purchase_bill_warehouse(billno: str, *, bcode: str = "") -> dict[str, Any]:
    sql = text(
        """
        select
            trim(coalesce(p."BILLDATE", '')) as billdate,
            trim(coalesce(p."BILLNO", '')) as billno,
            trim(coalesce(m."NOTENO", '')) as noteno,
            trim(coalesce(p."ACCTNO", '')) as acctno,
            trim(coalesce(a."ACCTNAME", '')) as acctname,
            trim(coalesce(p."BCODE", '')) as bcode,
            trim(coalesce(p."DETAIL", '')) as detail,
            cast(nullif(replace(coalesce(p."QTY", '0'), ',', ''), '') as numeric) as qty,
            cast(nullif(replace(coalesce(p."PRICE", '0'), ',', ''), '') as numeric) as price,
            cast(nullif(replace(coalesce(p."AMOUNT", '0'), ',', ''), '') as numeric) as amount,
            trim(coalesce(p."TAXIC", '')) as taxic,
            trim(coalesce(p."UI", '')) as ui
        from raw_kcw.raw_hq_pidet_purchase_lines p
        left join raw_kcw.raw_hq_apmas_payable a
          on trim(coalesce(a."ACCTNO", '')) = trim(coalesce(p."ACCTNO", ''))
        left join raw_kcw.raw_hq_pimas_purchase_bills m
          on trim(coalesce(m."BILLNO", '')) = trim(coalesce(p."BILLNO", ''))
         and trim(coalesce(m."BILLDATE", '')) = trim(coalesce(p."BILLDATE", ''))
        where trim(coalesce(p."BILLNO", '')) = :billno
          and coalesce(trim(p."CANCELED"), '') <> 'Y'
        order by p."LINE"
        limit 200
        """
    )
    with get_engine().connect() as conn:
        rows = [_clean_row(dict(r)) for r in conn.execute(sql, {"billno": billno}).mappings()]
    annotate_purchase_bill_labels(rows)
    attach_unit_cost(rows, site="hq")
    head = rows[0] if rows else {}
    return {
        "kind": "purchase",
        "site": "hq",
        "billno": billno,
        "bill_label": head.get("bill_label") or billno,
        "vendor_billno": head.get("vendor_billno") or "",
        "noteno": head.get("noteno") or "",
        "focus_bcode": str(bcode or "").strip(),
        "billdate": head.get("billdate") or "",
        "acctno": head.get("acctno") or "",
        "acctname": head.get("acctname") or "",
        "lines": rows,
    }


def _sales_bill_warehouse(billno: str, *, branch: str, bcode: str = "") -> dict[str, Any]:
    sql = text(
        """
        select
            trim(coalesce(s."BILLDATE", '')) as billdate,
            trim(coalesce(s."BILLNO", '')) as billno,
            trim(coalesce(s."BRANCH", '')) as branch,
            trim(coalesce(s."ACCTNO", '')) as acctno,
            trim(coalesce(a."ACCTNAME", '')) as acctname,
            trim(coalesce(s."BCODE", '')) as bcode,
            trim(coalesce(s."DETAIL", '')) as detail,
            cast(nullif(replace(coalesce(s."QTY", '0'), ',', ''), '') as numeric) as qty,
            cast(nullif(replace(coalesce(s."PRICE", '0'), ',', ''), '') as numeric) as price,
            case
                when coalesce(s."AMOUNT_NUM", '') <> ''
                    then cast(nullif(replace(coalesce(s."AMOUNT_NUM", '0'), ',', ''), '') as numeric)
                else cast(nullif(replace(coalesce(s."AMOUNT", '0'), ',', ''), '') as numeric)
            end as amount,
            cast(nullif(replace(coalesce(s."LAST_PURCHASE_COST", ''), ',', ''), '') as numeric) as cost,
            trim(coalesce(s."UI", '')) as ui
        from curated_kcw.fact_sales_all s
        left join raw_kcw.raw_hq_armas_receivable a
          on trim(coalesce(a."ACCTNO", '')) = trim(coalesce(s."ACCTNO", ''))
        where trim(coalesce(s."BILLNO", '')) = :billno
          and upper(trim(coalesce(s."BRANCH", ''))) = :branch
          and coalesce(s."CANCELED", '') <> 'Y'
        order by s."BCODE"
        limit 200
        """
    )
    with get_engine().connect() as conn:
        rows = [_clean_row(dict(r)) for r in conn.execute(
            sql, {"billno": billno, "branch": branch}
        ).mappings()]
    for row in rows:
        qty = _num(row.get("qty"))
        cost = _num(row.get("cost"))
        amount = _num(row.get("amount"))
        if qty is not None and cost is not None and amount is not None:
            row["profit"] = amount - (cost * qty)
    head = rows[0] if rows else {}
    return {
        "kind": "sales",
        "site": "syp" if branch == "SYP" else "hq",
        "billno": billno,
        "focus_bcode": str(bcode or "").strip(),
        "billdate": head.get("billdate") or "",
        "acctno": head.get("acctno") or "",
        "acctname": head.get("acctname") or "",
        "lines": rows,
    }


def _purchase_parts9(bcode: str, *, site: str, months: int) -> dict[str, Any]:
    since = _since(months)
    try:
        rows = _purchase_live(bcode, site, since, None, _ROW_LIMIT)
    except Exception as exc:
        raise HqPoError("vendor_mismatch", "อ่านประวัติซื้อไม่ได้") from exc
    annotate_purchase_bill_labels(rows)
    attach_unit_cost(rows, site=site)
    return {
        "kind": "purchase",
        "site": site,
        "bcode": bcode,
        "months": months,
        "rows": rows,
        "total": len(rows),
    }


def _day(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _live_where(
    col: str, since: str | None, before: datetime | None
) -> tuple[str, dict[str, Any]]:
    clause, params = "", {}
    since_dt = _day(since)
    if since_dt is not None:
        clause += f" AND {col} >= :since"
        params["since"] = since_dt
    if before is not None:
        clause += f" AND {col} < :before"
        params["before"] = before
    return clause, params


def _purchase_live(
    bcode: str, site: str, since: str | None, before: datetime | None, lim: int
) -> list[dict[str, Any]]:
    """Purchase lines (PIDET) read live from PARTS9; newest first."""
    from src.parts9_explorer.db import get_site_engine

    extra, params = _live_where("d.BILLDATE", since, before)
    sql = text(
        f"""
        SELECT TOP {int(lim)}
          d.BILLDATE AS billdate,
          LTRIM(RTRIM(CONVERT(nvarchar(40), d.BILLNO))) AS billno,
          LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(h.NOTENO, '')))) AS noteno,
          LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(h.ACCTNO, '')))) AS acctno,
          LTRIM(RTRIM(CONVERT(nvarchar(120), COALESCE(h.ACCTNAME, '')))) AS acctname,
          CONVERT(float, d.QTY) AS qty,
          CONVERT(float, d.PRICE) AS price,
          CONVERT(float, d.AMOUNT) AS amount,
          LTRIM(RTRIM(CONVERT(nvarchar(5), COALESCE(d.TAXIC, '')))) AS taxic
        FROM dbo.PIDET d WITH (NOLOCK)
        LEFT JOIN dbo.PIMAS h WITH (NOLOCK)
          ON d.BILLNO = h.BILLNO
         AND d.BILLDATE = h.BILLDATE
         AND d.BILLTYPE = h.BILLTYPE
         AND d.JOURMODE = h.JOURMODE
        WHERE LTRIM(RTRIM(d.BCODE)) = :bcode
          AND UPPER(LTRIM(RTRIM(COALESCE(d.CANCELED, '')))) <> 'Y'
          AND LTRIM(RTRIM(COALESCE(d.JOURMODE, ''))) <> '0'{extra}
        ORDER BY d.BILLDATE DESC, d.BILLNO DESC
        """
    )
    with get_site_engine(site).connect() as conn:
        rows = [_clean_row(dict(r)) for r in conn.execute(
            sql, {"bcode": bcode, **params}
        ).mappings()]
    return annotate_purchase_bill_labels(rows)


def _sales_live(
    bcode: str, site: str, since: str | None, before: datetime | None, lim: int
) -> list[dict[str, Any]]:
    """Sales lines (SIDET) read live from PARTS9; no cost, newest first."""
    from src.parts9_explorer.db import get_site_engine

    extra, params = _live_where("m.BILLDATE", since, before)
    skip = "".join(
        f" AND LTRIM(RTRIM(m.BILLNO)) NOT LIKE '{p}%'" for p in _NON_SALE_PREFIXES
    )
    sql = text(
        f"""
        SELECT TOP {int(lim)}
          m.BILLDATE AS billdate,
          LTRIM(RTRIM(CONVERT(nvarchar(40), m.BILLNO))) AS billno,
          LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(m.ACCTNO, '')))) AS acctno,
          LTRIM(RTRIM(CONVERT(nvarchar(120), COALESCE(m.ACCTNAME, '')))) AS acctname,
          CONVERT(float, d.QTY) AS qty,
          CONVERT(float, d.PRICE) AS price,
          CONVERT(float, d.AMOUNT) AS amount
        FROM dbo.SIDET d WITH (NOLOCK)
        INNER JOIN dbo.SIMAS m WITH (NOLOCK)
          ON d.BILLNO = m.BILLNO
         AND d.BILLDATE = m.BILLDATE
         AND d.BILLTYPE = m.BILLTYPE
         AND d.JOURMODE = m.JOURMODE
        WHERE LTRIM(RTRIM(d.BCODE)) = :bcode
          AND UPPER(LTRIM(RTRIM(COALESCE(m.CANCELED, '')))) <> 'Y'
          AND LTRIM(RTRIM(COALESCE(m.JOURMODE, ''))) <> '0'{skip}{extra}
        ORDER BY m.BILLDATE DESC, m.BILLNO DESC
        """
    )
    with get_site_engine(site).connect() as conn:
        return [_clean_row(dict(r)) for r in conn.execute(
            sql, {"bcode": bcode, **params}
        ).mappings()]


def _warehouse_floor(key: str, floor_sql: Any, params: dict[str, Any] | None) -> str | None:
    """Oldest BILLDATE the warehouse holds for this feed (cached)."""
    now = time.monotonic()
    hit = _floor_cache.get(key)
    if hit and now - hit[0] < _FLOOR_TTL_SEC:
        return hit[1]
    with get_engine().connect() as conn:
        value = conn.execute(floor_sql, params or {}).scalar()
    floor = str(value or "").strip()[:10] or None
    _floor_cache[key] = (now, floor)
    return floor


def _backfill_live(
    rows: list[dict[str, Any]],
    *,
    floor_key: str,
    floor_sql: Any,
    since: str | None,
    fetch: Any,
    floor_params: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Append lines older than the warehouse window from live PARTS9.

    Only runs when the warehouse did not already fill the row limit; a failing or
    unreachable PARTS9 leaves the warehouse rows untouched.
    """
    if len(rows) >= _ROW_LIMIT:
        return rows
    try:
        floor = _warehouse_floor(floor_key, floor_sql, floor_params)
        before = _day(floor)
        if before is None:
            return rows
        if since and since >= floor:
            return rows
        older = fetch(before, _ROW_LIMIT - len(rows))
    except Exception:
        _log.warning("live history backfill failed (%s)", floor_key, exc_info=True)
        return rows
    return rows + older


def _purchase_bill_parts9(billno: str, *, site: str, bcode: str = "") -> dict[str, Any]:
    from src.parts9_explorer.db import get_site_engine

    sql = text(
        """
        SELECT TOP 200
          CONVERT(varchar(10), d.BILLDATE, 23) AS billdate,
          LTRIM(RTRIM(CONVERT(nvarchar(40), d.BILLNO))) AS billno,
          LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(h.NOTENO, '')))) AS noteno,
          LTRIM(RTRIM(CONVERT(nvarchar(40), COALESCE(h.ACCTNO, '')))) AS acctno,
          LTRIM(RTRIM(CONVERT(nvarchar(120), COALESCE(h.ACCTNAME, '')))) AS acctname,
          LTRIM(RTRIM(CONVERT(nvarchar(40), d.BCODE))) AS bcode,
          LTRIM(RTRIM(CONVERT(nvarchar(200), COALESCE(d.DETAIL, '')))) AS detail,
          CONVERT(float, d.QTY) AS qty,
          CONVERT(float, d.PRICE) AS price,
          CONVERT(float, d.AMOUNT) AS amount,
          LTRIM(RTRIM(CONVERT(nvarchar(5), COALESCE(d.TAXIC, '')))) AS taxic,
          LTRIM(RTRIM(CONVERT(nvarchar(20), COALESCE(d.UI, '')))) AS ui
        FROM dbo.PIDET d
        LEFT JOIN dbo.PIMAS h
          ON LTRIM(RTRIM(h.BILLNO)) = LTRIM(RTRIM(d.BILLNO))
        WHERE LTRIM(RTRIM(d.BILLNO)) = :billno
        ORDER BY d.LINE
        """
    )
    try:
        with get_site_engine(site).connect() as conn:
            rows = [_clean_row(dict(r)) for r in conn.execute(
                sql, {"billno": billno}
            ).mappings()]
    except Exception as exc:
        raise HqPoError("vendor_mismatch", "อ่านรายละเอียดบิลไม่ได้") from exc
    annotate_purchase_bill_labels(rows)
    attach_unit_cost(rows, site=site)
    head = rows[0] if rows else {}
    return {
        "kind": "purchase",
        "site": site,
        "billno": billno,
        "bill_label": head.get("bill_label") or billno,
        "vendor_billno": head.get("vendor_billno") or "",
        "noteno": head.get("noteno") or "",
        "focus_bcode": str(bcode or "").strip(),
        "billdate": head.get("billdate") or "",
        "acctno": head.get("acctno") or "",
        "acctname": head.get("acctname") or "",
        "lines": rows,
    }
