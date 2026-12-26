from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlalchemy import text

from src.parts9_explorer.config import get_explorer_settings
from src.parts9_explorer.db import format_sql_error, get_site_engine
from src.parts9_explorer.query import (
    CATEGORY_LABELS,
    DOC_KIND_LABELS,
    category_label,
    code1_label,
    code_size_query_valid,
    format_size_line,
    infer_doc_kind,
    parse_code_size_query,
    parse_query,
    size_labels,
)

_PI_HEADER_COLS = (
    "BILLNO, BILLDATE, ACCTNO, ACCTNAME, AFTERTAX, PAID, CASHAMT, CHKAMT, "
    "PO, BILLTYPE, CANCELED, REMARKS, NOTENO, NOTEDATE, VOUCNO1, VOUCNO2"
)
_PV_HEADER_COLS = (
    "JOURTYPE, VOUCED, VOUCDATE, VOUCNO, NOTED, NOTEDATE, NOTENO, RCPTNO, "
    "ACCTNO, ACCTNAME, BILLCNT, BILLAMT, CHKAMT, CASHAMT, NETAMT, PAYAMT, PAID, CANCELED"
)
_RV_HEADER_COLS = (
    "VOUCNO, VOUCDATE, ACCTNO, ACCTNAME, BILLAMT, CHKAMT, CASHAMT, NETAMT, "
    "PAYAMT, PAID, RCPTNO, CANCELED"
)

PRODUCT_COLS = """
  LTRIM(RTRIM(BCODE)) AS BCODE,
  LTRIM(RTRIM(COALESCE(DESCR,''))) AS DESCR,
  LTRIM(RTRIM(COALESCE(PCODE,''))) AS PCODE,
  LTRIM(RTRIM(COALESCE(MCODE,''))) AS MCODE,
  LTRIM(RTRIM(COALESCE(BRAND,''))) AS BRAND,
  LTRIM(RTRIM(COALESCE(MODEL,''))) AS MODEL,
  LTRIM(RTRIM(COALESCE(ACODE,''))) AS ACODE,
  UPPER(LTRIM(RTRIM(COALESCE(CODE1,'')))) AS CODE1,
  LTRIM(RTRIM(COALESCE(CONVERT(varchar(40), SIZE1), ''))) AS SIZE1,
  LTRIM(RTRIM(COALESCE(CONVERT(varchar(40), SIZE2), ''))) AS SIZE2,
  LTRIM(RTRIM(COALESCE(CONVERT(varchar(40), SIZE3), ''))) AS SIZE3,
  LTRIM(RTRIM(COALESCE(UI1,''))) AS UI1,
  LTRIM(RTRIM(COALESCE(UI2,''))) AS UI2,
  MTP2, QTYOH2, QTYMIN, QTYGET,
  PRICE1, PRICE2, PRICE3, PRICE4, PRICE5,
  PRICEM1, PRICEM2, PRICEM3, PRICEM4, PRICEM5,
  COSTLAST, COSTNET,
  LTRIM(RTRIM(COALESCE(VENDOR,''))) AS VENDOR,
  UPPER(LTRIM(RTRIM(COALESCE(OEM,'')))) AS OEM,
  LTRIM(RTRIM(COALESCE(LOCATION1,''))) AS LOCATION1,
  LTRIM(RTRIM(COALESCE(LOCATION2,''))) AS LOCATION2,
  LTRIM(RTRIM(COALESCE(CANCELED,''))) AS CANCELED,
  LTRIM(RTRIM(CONVERT(nvarchar(4000), COALESCE(CONVERT(nvarchar(4000), REMARKS), N'')))) AS REMARKS
"""

# Allowed product-search sort keys (UI + API). "<key>_desc" reverses "<key>".
_SORT_BASE_KEYS = (
    "bcode", "descr", "model", "brand", "pcode", "mcode",
    "price", "qty", "qty_hq", "qty_syp",
)
PRODUCT_SORT_KEYS = frozenset(
    {"relevance"}
    | set(_SORT_BASE_KEYS)
    | {f"{k}_desc" for k in _SORT_BASE_KEYS}
)
# Text columns sorted in SQL (blank values last).
_TEXT_SORT_COLS = {
    "descr": "DESCR",
    "model": "MODEL",
    "brand": "BRAND",
    "pcode": "PCODE",
    "mcode": "MCODE",
}
# Cap on rows pulled when the sort must run after peer-site enrichment.
_PEER_SORT_FETCH_CAP = 5000


def _numeric_sort_expr(col: str, *, missing: str = "NULL") -> str:
    """Older SQL Server–safe float cast (no TRY_CONVERT)."""
    cleaned = f"REPLACE(CONVERT(varchar(50), {col}), ',', '')"
    return (
        f"CASE WHEN ISNUMERIC({cleaned}) = 1 "
        f"THEN CONVERT(float, {cleaned}) ELSE {missing} END"
    )


_PRICE_SORT_EXPR = _numeric_sort_expr("PRICE1", missing="NULL")
_QTY_SORT_EXPR = _numeric_sort_expr("QTYOH2", missing="0")


def _product_order_sql(
    sort: str | None,
    *,
    primary_match_sql: str | None = None,
) -> tuple[str, bool]:
    """Return (ORDER BY clause, needs_relevance_params).

    When primary_match_sql is set, remarks-only hits rank below BCODE/PCODE/MCODE
    and other primary-field matches (ticket: remarks are lower priority).
    """
    key = (sort or "relevance").strip().lower()
    if key not in PRODUCT_SORT_KEYS:
        key = "relevance"
    if key == "bcode":
        return "ORDER BY BCODE ASC", False
    if key == "bcode_desc":
        return "ORDER BY BCODE DESC", False
    if key == "price":
        return (
            "ORDER BY CASE WHEN "
            + _PRICE_SORT_EXPR
            + " IS NULL THEN 1 ELSE 0 END, "
            + _PRICE_SORT_EXPR
            + " ASC, BCODE",
            False,
        )
    if key == "price_desc":
        return (
            "ORDER BY CASE WHEN "
            + _PRICE_SORT_EXPR
            + " IS NULL THEN 1 ELSE 0 END, "
            + _PRICE_SORT_EXPR
            + " DESC, BCODE",
            False,
        )
    base = key[:-5] if key.endswith("_desc") else key
    direction = "DESC" if key.endswith("_desc") else "ASC"
    if base in _TEXT_SORT_COLS:
        col = f"LTRIM(RTRIM(COALESCE({_TEXT_SORT_COLS[base]},'')))"
        return (
            f"ORDER BY CASE WHEN {col} = '' THEN 1 ELSE 0 END, {col} {direction}, BCODE",
            False,
        )
    if base == "qty":
        return "ORDER BY " + _QTY_SORT_EXPR + f" {direction}, BCODE", False
    if primary_match_sql:
        return (
            "ORDER BY CASE WHEN LTRIM(RTRIM(BCODE)) = :exact THEN 0"
            " WHEN LTRIM(RTRIM(COALESCE(PCODE,''))) = :exact THEN 1"
            " WHEN LTRIM(RTRIM(COALESCE(MCODE,''))) = :exact THEN 1"
            " WHEN LTRIM(RTRIM(BCODE)) LIKE :pre THEN 2"
            f" WHEN ({primary_match_sql}) THEN 3 ELSE 4 END, BCODE",
            True,
        )
    return (
        "ORDER BY CASE WHEN LTRIM(RTRIM(BCODE)) = :exact THEN 0"
        " WHEN LTRIM(RTRIM(COALESCE(PCODE,''))) = :exact THEN 1"
        " WHEN LTRIM(RTRIM(COALESCE(MCODE,''))) = :exact THEN 1"
        " WHEN LTRIM(RTRIM(BCODE)) LIKE :pre THEN 2 ELSE 3 END, BCODE",
        True,
    )


def _resolve_sort(sort: str | None, site: str) -> tuple[str, str | None]:
    """Return (sql_sort_key, peer_sort_key).

    qty_hq / qty_syp for the searched site map to the SQL QTYOH2 sort; for the
    other site the sort runs in Python after peer qty enrichment (peer_sort_key).
    """
    key = (sort or "relevance").strip().lower()
    if key not in PRODUCT_SORT_KEYS:
        return "relevance", None
    base = key[:-5] if key.endswith("_desc") else key
    suffix = "_desc" if key.endswith("_desc") else ""
    if base in ("qty_hq", "qty_syp"):
        if base == f"qty_{site}":
            return "qty" + suffix, None
        return "relevance", key
    return key, None


def _sort_by_peer_qty(products: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    base = key[:-5] if key.endswith("_desc") else key
    field = "qtyoh2_hq" if base == "qty_hq" else "qtyoh2_syp"
    desc = key.endswith("_desc")
    have = [p for p in products if p.get(field) is not None]
    missing = [p for p in products if p.get(field) is None]
    have.sort(
        key=lambda p: (
            -float(p[field]) if desc else float(p[field]),
            str(p.get("bcode") or ""),
        )
    )
    return have + missing


def _normalize_part_token(value: str) -> str:
    """Drop hyphens/spaces for part-number flexible match (same idea as OEM search)."""
    return re.sub(r"[-\s]+", "", value or "")


def _remarks_col_sql() -> str:
    """ICMAS.REMARKS is ntext on HQ — CONVERT before LTRIM/RTRIM/COALESCE."""
    return (
        "CONVERT(nvarchar(4000), COALESCE(CONVERT(nvarchar(4000), REMARKS), N''))"
    )


def _remarks_norm_sql() -> str:
    rem = _remarks_col_sql()
    return f"REPLACE(REPLACE({rem}, N'-', N''), N' ', N'')"


def _remarks_match_clauses(key: str) -> list[str]:
    """Partial + dash/space-insensitive REMARKS match. Uses :key and :{key}n."""
    return [
        f"{_remarks_col_sql()} LIKE :{key}",
        f"{_remarks_norm_sql()} LIKE :{key}n",
    ]


def _set_term_like_params(params: dict[str, Any], key: str, term: str) -> None:
    params[key] = f"%{term}%"
    params[f"{key}n"] = f"%{_normalize_part_token(term)}%"


def _sql_fail(site: str, exc: BaseException) -> str:
    return format_sql_error(exc, site=site)


def _num(value: Any) -> float | None:
    if value is None:
        return None
    s = str(value).strip().replace(",", "")
    if not s:
        return None
    try:
        n = float(s)
    except ValueError:
        return None
    if n == 0:
        return None
    return n


def _price_map(row: dict) -> dict[str, float]:
    out: dict[str, float] = {}
    for i in range(1, 6):
        p = _num(row.get(f"PRICE{i}"))
        if p is not None:
            out[f"PRICE{i}"] = p
        m = _num(row.get(f"PRICEM{i}"))
        if m is not None:
            out[f"PRICEM{i}"] = m
    return out


def _supabase_public_root() -> str:
    """HTTPS Supabase API root for public object URLs (shared HQ/SYP photos)."""
    settings = get_explorer_settings()
    root = (settings.supabase_url or "").strip().rstrip("/")
    if root.startswith("http://") or root.startswith("https://"):
        return root
    # SYP boxes sometimes omit SUPABASE_URL but still have an https SUPABASE_DB_URL.
    import os

    for key in ("SUPABASE_URL", "SUPABASE_DB_URL"):
        raw = (os.getenv(key) or "").strip().rstrip("/")
        if raw.startswith("http://") or raw.startswith("https://"):
            return raw
    return ""


def product_image_urls(bcode: str) -> list[str]:
    """Candidate public photo URLs for slots 1..5 (may 404 — UI hides missing).

    Cheap (no storage I/O) so search can attach thumbs for many rows. Prefer
    :func:`existing_product_image_urls` on product detail.
    """
    settings = get_explorer_settings()
    root = _supabase_public_root()
    bucket = settings.supabase_image_bucket or "pictures"
    folder = (settings.supabase_image_base_folder or "product").strip("/")
    code = (bcode or "").strip()
    if not root or not code:
        return []
    names = [f"{code}.jpg"] + [f"{code}_{i}.jpg" for i in range(2, 6)]
    return [f"{root}/storage/v1/object/public/{bucket}/{folder}/{code}/{name}" for name in names]


def existing_product_image_urls(bcode: str) -> list[str]:
    """Public URLs for photos that actually exist (slot order), with cache-bust versions.

    Falls back to candidate URLs when storage listing is unavailable so SYP still
    gets the same shared catalog paths as HQ.
    """
    code = (bcode or "").strip()
    if not code:
        return []
    try:
        from src.handlers.image import (
            SUPABASE_IMAGE_BUCKET,
            _list_expected_image_items,
            build_public_storage_url,
        )

        items = _list_expected_image_items(code)
        if items:
            return [
                build_public_storage_url(
                    SUPABASE_IMAGE_BUCKET,
                    item["path"],
                    version=item.get("version") or None,
                )
                for item in items
            ]
    except Exception:
        pass
    return product_image_urls(code)


def product_thumb_url(bcode: str) -> str:
    """First public product photo URL. Empty string when bcode/settings are missing."""
    urls = product_image_urls(bcode)
    return urls[0] if urls else ""


def _format_location(loc1: Any, loc2: Any) -> str:
    parts = [str(v or "").strip() for v in (loc1, loc2)]
    return " / ".join(p for p in parts if p)


def _peer_site(site: str) -> str:
    return "syp" if (site or "").strip().lower() == "hq" else "hq"


def _qty_keep_zero(value: Any) -> float:
    """Parse numeric including zero (unlike _num which treats 0 as missing)."""
    if value is None:
        return 0.0
    s = str(value).strip().replace(",", "")
    if not s:
        return 0.0
    try:
        return float(s)
    except ValueError:
        return 0.0


def _oem_label(raw: Any) -> str | None:
    """ICMAS.OEM Y/N → แท้ / ไม่แท้. Ignore dirty values."""
    flag = str(raw or "").strip().upper()
    if flag == "Y":
        return "แท้"
    if flag == "N":
        return "ไม่แท้"
    return None


def _serialize_product(row: dict, *, site: str) -> dict[str, Any]:
    bcode = str(row.get("BCODE") or "").strip()
    code1 = str(row.get("CODE1") or "").strip().upper() or None
    s1, s2, s3 = size_labels(code1)
    qtymin = _qty_keep_zero(row.get("QTYMIN"))
    qtyget = _qty_keep_zero(row.get("QTYGET"))
    qty = _num(row.get("QTYOH2"))
    loc1 = str(row.get("LOCATION1") or "").strip()
    loc2 = str(row.get("LOCATION2") or "").strip()
    site_key = (site or "hq").strip().lower()
    cost = _num(row.get("COSTLAST"))
    if cost is None:
        cost = _num(row.get("COSTNET"))
    oem = str(row.get("OEM") or "").strip().upper()
    remarks = str(row.get("REMARKS") or "").strip()
    matched_via_remarks = bool(row.get("_MATCH_VIA_REMARKS"))
    return {
        "site": site_key.upper(),
        "bcode": bcode,
        "descr": str(row.get("DESCR") or "").strip(),
        "pcode": str(row.get("PCODE") or "").strip(),
        "mcode": str(row.get("MCODE") or "").strip(),
        "brand": str(row.get("BRAND") or "").strip(),
        "model": str(row.get("MODEL") or "").strip(),
        "acode": str(row.get("ACODE") or "").strip(),
        "vendor": str(row.get("VENDOR") or "").strip(),
        "vendor_name": "",
        "oem": oem,
        "oem_label": _oem_label(oem),
        "code1": code1,
        "code1_label": code1_label(code1),
        "category": category_label(bcode),
        "size1": str(row.get("SIZE1") or "").strip(),
        "size2": str(row.get("SIZE2") or "").strip(),
        "size3": str(row.get("SIZE3") or "").strip(),
        "size_labels": {"size1": s1, "size2": s2, "size3": s3},
        "size_display": format_size_line(
            code1, row.get("SIZE1"), row.get("SIZE2"), row.get("SIZE3"), compact=True
        ),
        "ui1": str(row.get("UI1") or "").strip(),
        "ui2": str(row.get("UI2") or "").strip(),
        "mtp2": _num(row.get("MTP2")),
        "qtyoh2": qty if qty is not None else 0.0,
        "qtymin": qtymin,
        "qtyget": qtyget,
        "do_not_restock": qtymin < 0,
        "costlast": cost,
        "location1": loc1,
        "location2": loc2,
        "location": _format_location(loc1, loc2),
        "location_hq": _format_location(loc1, loc2) if site_key == "hq" else "",
        "location_syp": _format_location(loc1, loc2) if site_key == "syp" else "",
        "prices": _price_map(row),
        "photos": product_image_urls(bcode),
        "waiting": None,
        # Only surface remarks text when this hit came from REMARKS (UI highlights).
        "remarks": remarks if matched_via_remarks else "",
        "matched_via_remarks": matched_via_remarks,
    }


def _fetch_peer_locations(bcodes: list[str], *, peer: str) -> dict[str, dict[str, Any]]:
    codes = [c.strip() for c in bcodes if (c or "").strip()]
    if not codes:
        return {}
    try:
        engine = get_site_engine(peer)
    except Exception:
        return {}
    out: dict[str, dict[str, Any]] = {}
    chunk_size = 500  # stay well under SQL Server's 2100 parameter limit
    for start in range(0, len(codes), chunk_size):
        chunk = codes[start : start + chunk_size]
        placeholders = ", ".join(f":b{i}" for i in range(len(chunk)))
        params = {f"b{i}": code for i, code in enumerate(chunk)}
        sql = text(
            f"SELECT LTRIM(RTRIM(BCODE)) AS BCODE,"
            f" LTRIM(RTRIM(COALESCE(LOCATION1,''))) AS LOCATION1,"
            f" LTRIM(RTRIM(COALESCE(LOCATION2,''))) AS LOCATION2,"
            f" QTYOH2"
            f" FROM dbo.ICMAS WHERE LTRIM(RTRIM(BCODE)) IN ({placeholders})"
        )
        try:
            with engine.connect() as conn:
                rows = conn.execute(sql, params).mappings().all()
        except Exception:
            return out
        for row in rows:
            code = str(row.get("BCODE") or "").strip()
            if not code:
                continue
            loc = _format_location(row.get("LOCATION1"), row.get("LOCATION2"))
            qty = _num(row.get("QTYOH2"))
            out[code] = {
                "location1": str(row.get("LOCATION1") or "").strip(),
                "location2": str(row.get("LOCATION2") or "").strip(),
                "location": loc,
                "qtyoh2": qty if qty is not None else 0.0,
            }
    return out


def _enrich_with_peer_location(
    products: list[dict[str, Any]], *, site: str, vendor_names: bool = True
) -> list[dict[str, Any]]:
    if not products:
        return products
    site_key = (site or "hq").strip().lower()
    peer = _peer_site(site_key)
    peer_map = _fetch_peer_locations([p.get("bcode", "") for p in products], peer=peer)
    for product in products:
        code = str(product.get("bcode") or "").strip()
        peer_info = peer_map.get(code) or {}
        peer_loc = str(peer_info.get("location") or "")
        if site_key == "hq":
            product["location_hq"] = str(product.get("location") or "")
            product["location_syp"] = peer_loc
            product["qtyoh2_hq"] = product.get("qtyoh2")
            product["qtyoh2_syp"] = peer_info.get("qtyoh2")
        else:
            product["location_syp"] = str(product.get("location") or "")
            product["location_hq"] = peer_loc
            product["qtyoh2_syp"] = product.get("qtyoh2")
            product["qtyoh2_hq"] = peer_info.get("qtyoh2")
    return _enrich_with_vendor_names(products) if vendor_names else products


def _enrich_with_vendor_names(products: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Resolve ICMAS.VENDOR (AP acctno) → APMAS company name on HQ."""
    if not products:
        return products
    try:
        from src.hq_po.iclow_read import fetch_vendor_names
    except Exception:
        return products
    vendors = [str(p.get("vendor") or "").strip() for p in products]
    try:
        names = fetch_vendor_names(vendors)
    except Exception:
        return products
    for product in products:
        code = str(product.get("vendor") or "").strip()
        if not code:
            continue
        name = str(names.get(code) or "").strip()
        # APMAS names sometimes carry trailing junk markers like "#&".
        if name:
            product["vendor_name"] = name.split("#", 1)[0].strip() or name
    return products


def _size_value_sql(slot: int, *, oring_thickness: bool = False) -> str:
    """Trimmed SIZE{slot}.

    O-ring thickness (slot 2 of CODE1=O) is SIZE2; most old rows left it blank
    (or "0") and hold the thickness in SIZE3, so fall back to that for them.
    """
    col = f"LTRIM(RTRIM(COALESCE(CONVERT(varchar(40), SIZE{slot}), '')))"
    if oring_thickness and slot == 2:
        return f"CASE WHEN {col} IN ('', '0') THEN {_size_value_sql(3)} ELSE {col} END"
    return col


def _primary_term_match_parts(
    key: str, *, include_size_slot: int | None = None, oring_thickness: bool = False
) -> list[str]:
    """Match a token against OEM (PCODE), factory (MCODE), codes, name, location, SIZE."""
    parts = [
        f"DESCR LIKE :{key}",
        f"PCODE LIKE :{key}",
        f"MCODE LIKE :{key}",
        f"BRAND LIKE :{key}",
        f"MODEL LIKE :{key}",
        f"ACODE LIKE :{key}",
        f"BCODE LIKE :{key}",
        f"UPPER(LTRIM(RTRIM(COALESCE(CODE1,'')))) LIKE :{key}",
        f"LTRIM(RTRIM(COALESCE(LOCATION1,''))) LIKE :{key}",
        f"LTRIM(RTRIM(COALESCE(LOCATION2,''))) LIKE :{key}",
    ]
    if include_size_slot is not None:
        parts.insert(
            0,
            f"{_size_value_sql(include_size_slot, oring_thickness=oring_thickness)} LIKE :{key}",
        )
    return parts


def _extra_numbers_clause(params: dict[str, Any], key: str, term: str) -> str:
    """BCODE IN (...) for products whose extra part numbers (Supabase) match ``term``."""
    from src.parts9_explorer.extra_numbers import search_bcodes_safe

    codes = search_bcodes_safe(term)
    if not codes:
        return ""
    names = []
    for i, code in enumerate(codes):
        name = f"{key}_xb{i}"
        params[name] = code
        names.append(f":{name}")
    return f"LTRIM(RTRIM(BCODE)) IN ({', '.join(names)})"


def _term_match_sql(
    key: str,
    *,
    include_size_slot: int | None = None,
    include_remarks: bool = True,
    extra_clause: str = "",
    oring_thickness: bool = False,
) -> str:
    """Match a token against primary product fields and optionally ICMAS.REMARKS."""
    parts = _primary_term_match_parts(
        key, include_size_slot=include_size_slot, oring_thickness=oring_thickness
    )
    if extra_clause:
        parts.append(extra_clause)
    if include_remarks:
        parts.extend(_remarks_match_clauses(key))
    return "(" + " OR ".join(parts) + ")"


def _primary_term_match_sql(
    key: str,
    *,
    include_size_slot: int | None = None,
    extra_clause: str = "",
    oring_thickness: bool = False,
) -> str:
    """Primary fields only — used to rank remarks-only hits below code matches."""
    parts = _primary_term_match_parts(
        key, include_size_slot=include_size_slot, oring_thickness=oring_thickness
    )
    if extra_clause:
        parts.append(extra_clause)
    return "(" + " OR ".join(parts) + ")"


def _size_exact_sql(slot: int, key: str, *, oring_thickness: bool = False) -> str:
    return f"{_size_value_sql(slot, oring_thickness=oring_thickness)} = :{key}"


# Internal BCODE is 8 digits, optional letter/digit suffix. Shorter digit
# strings stay prefix / size searches.
_EXACT_BCODE = re.compile(r"^[0-9]{8}[A-Za-z0-9]*$")


def exact_bcode_candidate(raw: str) -> str | None:
    """Return the query when it is a full internal BCODE, else None."""
    compact = re.sub(r"\s+", "", (raw or "").strip())
    if _EXACT_BCODE.fullmatch(compact or ""):
        return compact
    return None


def _lookup_exact_bcode_row(code: str, *, site: str):
    """Exact ICMAS BCODE row, or (None, error). Skips canceled products."""
    site_key = (site or "hq").strip().lower()
    try:
        engine = get_site_engine(site_key)
    except Exception as exc:
        return None, _sql_fail(site_key, exc)
    sql = text(
        f"SELECT {PRODUCT_COLS}, 0 AS _MATCH_VIA_REMARKS FROM dbo.ICMAS "
        "WHERE LTRIM(RTRIM(BCODE)) = :bcode "
        "AND UPPER(LTRIM(RTRIM(COALESCE(CANCELED,'')))) <> 'Y'"
    )
    try:
        with engine.connect() as conn:
            rows = conn.execute(sql, {"bcode": code}).mappings().all()
    except Exception as exc:
        return None, _sql_fail(site_key, exc)
    if not rows:
        return None, None
    return dict(rows[0]), None


def search_products(
    raw: str,
    *,
    site: str,
    include_skip: bool = False,
    shop_only: bool = True,
    limit: int = 50,
    mode: str | None = None,
    category: str | None = None,
    sort: str | None = None,
):
    code_size = (mode or "").strip().lower() == "code_size"
    parsed = parse_code_size_query(raw) if code_size else parse_query(raw)
    site_key = (site or "hq").strip().lower()
    if code_size and not code_size_query_valid(parsed):
        return [], "ระบุประเภทชิ้นส่วน (C/I/ซีล) และขนาดอย่างน้อย 1 มิติ"
    try:
        engine = get_site_engine(site_key)
    except Exception as exc:
        return [], _sql_fail(site_key, exc)
    # Full BCODE: equality lookup only. A hit skips the LIKE / remarks scan.
    if not code_size:
        exact_code = exact_bcode_candidate(raw)
        if exact_code:
            row, exact_err = _lookup_exact_bcode_row(exact_code, site=site_key)
            if exact_err:
                return [], exact_err
            if row:
                products = [_serialize_product(row, site=site_key)]
                return _enrich_with_peer_location(products, site=site_key), None
    where = ["UPPER(LTRIM(RTRIM(COALESCE(CANCELED,'')))) <> 'Y'"]
    params: dict[str, Any] = {}
    # Primary-field predicates (no REMARKS) — used to rank remarks-only hits lower.
    primary_bits: list[str] = []
    if shop_only:
        # Legacy "เฉพาะร้าน": ICMAS.STATUS = 1 are the shop-floor SKUs; STATUS = 8
        # (warehouse/other) only show when the filter is turned off.
        where.append("STATUS = 1")
    if not include_skip:
        where.append(
            "(QTYMIN IS NULL OR ISNUMERIC(REPLACE(CONVERT(varchar(50), QTYMIN), ',', '')) = 0"
            " OR CONVERT(float, REPLACE(CONVERT(varchar(50), QTYMIN), ',', '')) >= 0)"
        )
    if parsed.bcode_prefix:
        bcode_extra = _extra_numbers_clause(params, "bcode_any", parsed.bcode_prefix)
        bcode_primary = (
            "(LTRIM(RTRIM(BCODE)) LIKE :bpre"
            " OR LTRIM(RTRIM(COALESCE(PCODE,''))) LIKE :bcode_any"
            " OR LTRIM(RTRIM(COALESCE(MCODE,''))) LIKE :bcode_any"
            + (f" OR {bcode_extra}" if bcode_extra else "")
            + ")"
        )
        primary_bits.append(bcode_primary)
        # Also match alternate part numbers stored in product REMARKS.
        where.append(
            "("
            + bcode_primary[1:-1]
            + " OR "
            + " OR ".join(_remarks_match_clauses("bcode_any"))
            + ")"
        )
        params["bpre"] = parsed.bcode_prefix + "%"
        _set_term_like_params(params, "bcode_any", parsed.bcode_prefix)
    if parsed.code1:
        where.append("UPPER(LTRIM(RTRIM(COALESCE(CODE1,'')))) = :code1")
        params["code1"] = parsed.code1
    cat = (category or "").strip()
    if cat in CATEGORY_LABELS:
        where.append("LEFT(LTRIM(RTRIM(BCODE)), 2) = :category")
        params["category"] = cat
    # All three sizes given = the user is matching each slot literally.
    oring_thickness = parsed.code1 == "O" and len(parsed.sizes) < 3
    if code_size:
        for slot, val, key in (
            (1, parsed.size1, "sz1"),
            (2, parsed.size2, "sz2"),
            (3, parsed.size3, "sz3"),
        ):
            if val:
                where.append(_size_exact_sql(slot, key, oring_thickness=oring_thickness))
                params[key] = val
        for i, term in enumerate(parsed.text_terms):
            key = f"t{i}"
            where.append(
                "(DESCR LIKE :{k} OR BRAND LIKE :{k} OR MODEL LIKE :{k})".format(k=key)
            )
            params[key] = f"%{term}%"
    else:
        for i, sz in enumerate(parsed.sizes, start=1):
            key = f"sz{i}"
            extra = _extra_numbers_clause(params, key, sz)
            primary_bits.append(
                _primary_term_match_sql(
                    key,
                    include_size_slot=i,
                    extra_clause=extra,
                    oring_thickness=oring_thickness,
                )
            )
            where.append(
                _term_match_sql(
                    key,
                    include_size_slot=i,
                    extra_clause=extra,
                    oring_thickness=oring_thickness,
                )
            )
            _set_term_like_params(params, key, sz)
        for i, term in enumerate(parsed.text_terms):
            key = f"t{i}"
            extra = _extra_numbers_clause(params, key, term)
            primary_bits.append(_primary_term_match_sql(key, extra_clause=extra))
            where.append(_term_match_sql(key, extra_clause=extra))
            _set_term_like_params(params, key, term)
    if not code_size and not parsed.bcode_prefix and not parsed.code1 and not parsed.sizes and not parsed.text_terms:
        if parsed.raw:
            extra = _extra_numbers_clause(params, "q", parsed.raw)
            primary_bits.append(_primary_term_match_sql("q", extra_clause=extra))
            where.append(_term_match_sql("q", extra_clause=extra))
            _set_term_like_params(params, "q", parsed.raw)
        else:
            return [], None
    top_n = max(1, min(int(limit), 50))
    sql_sort, peer_sort = _resolve_sort(sort, site_key)
    fetch_n = _PEER_SORT_FETCH_CAP if peer_sort else top_n
    # Remarks search is for the main product box, not CODE1+size mode.
    primary_match_sql = " AND ".join(primary_bits) if (primary_bits and not code_size) else None
    order_sql, needs_relevance = _product_order_sql(
        sql_sort, primary_match_sql=primary_match_sql
    )
    match_via_remarks_col = (
        f", CASE WHEN ({primary_match_sql}) THEN 0 ELSE 1 END AS _MATCH_VIA_REMARKS"
        if primary_match_sql
        else ", 0 AS _MATCH_VIA_REMARKS"
    )
    sql = text(
        f"SELECT TOP {fetch_n} {PRODUCT_COLS}{match_via_remarks_col} FROM dbo.ICMAS WHERE "
        + " AND ".join(where)
        + " "
        + order_sql
    )
    if needs_relevance:
        params["exact"] = parsed.raw.strip()
        params["pre"] = (parsed.bcode_prefix or parsed.raw.strip()) + "%"
    try:
        with engine.connect() as conn:
            rows = conn.execute(sql, params).mappings().all()
    except Exception as exc:
        return [], _sql_fail(site_key, exc)
    products = [_serialize_product(dict(r), site=site_key) for r in rows]
    if peer_sort:
        # Sort the full match set by the other branch's stock, then apply the limit.
        products = _enrich_with_peer_location(products, site=site_key, vendor_names=False)
        products = _sort_by_peer_qty(products, peer_sort)[:top_n]
        return _enrich_with_vendor_names(products), None
    return _enrich_with_peer_location(products, site=site_key), None


def get_product(bcode: str, *, site: str):
    code = (bcode or "").strip()
    if not code:
        return None, None
    site_key = (site or "hq").strip().lower()
    try:
        from src.db.qtyoh2_ledger import sync_qtyoh2_from_ledger
        from src.parts9_explorer.db import get_site_writer_engine

        writer = get_site_writer_engine(site_key)
        if writer is not None:
            sync_qtyoh2_from_ledger(code, engine=writer)
    except Exception:
        # Sync is best-effort; product read below still runs.
        pass
    try:
        engine = get_site_engine(site_key)
        sql = text(f"SELECT {PRODUCT_COLS} FROM dbo.ICMAS WHERE LTRIM(RTRIM(BCODE)) = :bcode")
        with engine.connect() as conn:
            row = conn.execute(sql, {"bcode": code}).mappings().first()
    except Exception as exc:
        return None, _sql_fail(site_key, exc)
    if not row:
        return None, None
    products = _enrich_with_peer_location(
        [_serialize_product(dict(row), site=site_key)], site=site_key
    )
    product = products[0]
    # Detail: only photos that exist (shared by BCODE across HQ/SYP), versioned for CDN.
    product["photos"] = existing_product_image_urls(code)
    product["remarks_text"] = str(row.get("REMARKS") or "").strip()
    try:
        from src.parts9_explorer.extra_numbers import list_extra_numbers_safe

        product["extra_numbers"] = list_extra_numbers_safe(code) or []
    except Exception:
        product["extra_numbers"] = []
    try:
        from src.parts9_explorer.writes import lookup_open_waiting

        product["waiting"] = lookup_open_waiting(code, site_key)
    except Exception:
        product["waiting"] = None
    return product, None


def _row(mapping) -> dict[str, str]:
    return {k: ("" if v is None else str(v).strip()) for k, v in dict(mapping).items()}


def _rows(mappings, limit: int = 200) -> list[dict[str, str]]:
    return [_row(r) for r in mappings[:limit]]


def _amt_sql(col: str) -> str:
    return (
        f"CASE WHEN ISNUMERIC(REPLACE(CONVERT(varchar(50), {col}), ',', '')) = 1 "
        f"THEN CONVERT(float, REPLACE(CONVERT(varchar(50), {col}), ',', '')) ELSE 0 END"
    )


_DOC_SPECS: dict[str, dict[str, str]] = {
    "si": {
        "header": (
            "SELECT TOP 12 BILLNO, BILLDATE, ACCTNO, ACCTNAME, AFTERTAX, PAID, CASHED, SALE, "
            "CANCELED FROM dbo.SIMAS WHERE LTRIM(RTRIM(BILLNO)) = :q "
            "OR LTRIM(RTRIM(BILLNO)) LIKE :pre ORDER BY CASE WHEN LTRIM(RTRIM(BILLNO)) = :q THEN 0 ELSE 1 END, BILLDATE DESC"
        ),
        "lines": (
            "SELECT TOP 200 LINE, BCODE, DETAIL, QTY, UI, PRICE, AMOUNT FROM dbo.SIDET "
            "WHERE LTRIM(RTRIM(BILLNO)) = :q ORDER BY LINE"
        ),
        "no": "BILLNO",
    },
    "pi": {
        "header": (
            f"SELECT TOP 12 {_PI_HEADER_COLS} FROM dbo.PIMAS WHERE LTRIM(RTRIM(BILLNO)) = :q "
            "OR LTRIM(RTRIM(BILLNO)) LIKE :pre "
            "OR LTRIM(RTRIM(COALESCE(PO,''))) = :q "
            "OR LTRIM(RTRIM(COALESCE(NOTENO,''))) = :q "
            "OR LTRIM(RTRIM(COALESCE(NOTENO,''))) LIKE :pre "
            "OR LTRIM(RTRIM(COALESCE(VOUCNO1,''))) = :q "
            "OR LTRIM(RTRIM(COALESCE(VOUCNO2,''))) = :q "
            "ORDER BY CASE WHEN LTRIM(RTRIM(BILLNO)) = :q THEN 0 "
            "WHEN LTRIM(RTRIM(COALESCE(NOTENO,''))) = :q THEN 1 ELSE 2 END, BILLDATE DESC"
        ),
        "lines": (
            "SELECT TOP 200 LINE, BCODE, DETAIL, QTY, UI, PRICE, AMOUNT, BILLTYPE FROM dbo.PIDET "
            "WHERE LTRIM(RTRIM(BILLNO)) = :q ORDER BY LINE"
        ),
        "no": "BILLNO",
    },
    "po": {
        "header": (
            "SELECT TOP 12 DOCNO, DOCDATE, ACCTNO, ACCTNAME, AFTERTAX, BILLED, BILLNO, BILLDATE, "
            "CANCELED, REMARKS FROM dbo.POMAS WHERE LTRIM(RTRIM(DOCNO)) = :q "
            "OR LTRIM(RTRIM(DOCNO)) LIKE :pre ORDER BY CASE WHEN LTRIM(RTRIM(DOCNO)) = :q THEN 0 ELSE 1 END, DOCDATE DESC"
        ),
        "lines": (
            "SELECT TOP 200 LINE, BCODE, DETAIL, QTY, UI, PRICE, AMOUNT FROM dbo.PODET "
            "WHERE LTRIM(RTRIM(DOCNO)) = :q ORDER BY LINE"
        ),
        "no": "DOCNO",
    },
    "pv": {
        "header": (
            f"SELECT TOP 12 {_PV_HEADER_COLS} FROM dbo.PVMAS WHERE LTRIM(RTRIM(VOUCNO)) = :q "
            "OR LTRIM(RTRIM(VOUCNO)) LIKE :pre OR LTRIM(RTRIM(COALESCE(RCPTNO,''))) = :q "
            "OR LTRIM(RTRIM(COALESCE(NOTENO,''))) = :q "
            "OR LTRIM(RTRIM(COALESCE(NOTENO,''))) LIKE :pre "
            "ORDER BY CASE WHEN LTRIM(RTRIM(VOUCNO)) = :q THEN 0 "
            "WHEN LTRIM(RTRIM(COALESCE(NOTENO,''))) = :q THEN 1 ELSE 2 END, "
            "COALESCE(VOUCDATE, NOTEDATE) DESC"
        ),
        "lines": (
            "SELECT TOP 80 VOUCDATE, VOUCNO, ACCTNO, CHKNO, CHKDATE, CHKAMT, BANKNAME, PAYTYPE, STATUS "
            "FROM dbo.BPDET WHERE LTRIM(RTRIM(VOUCNO)) = :q ORDER BY CHKDATE"
        ),
        "no": "VOUCNO",
    },
    "rv": {
        # Read-uncommitted (NOLOCK): KACC often leaves open RVMAS transactions
        # after voucher form errors; committed reads then time out in explorer.
        # VOUCNO-only here — RCPTNO is a separate NOLOCK fallback in _fetch_rv_headers
        # (OR RCPTNO forces a table scan even worse under locks).
        "header": (
            f"SELECT TOP 12 {_RV_HEADER_COLS} FROM dbo.RVMAS WITH (NOLOCK) "
            "WHERE VOUCNO = :q OR VOUCNO LIKE :pre "
            "ORDER BY CASE WHEN VOUCNO = :qexact THEN 0 ELSE 1 END, VOUCDATE DESC"
        ),
        "lines": (
            "SELECT TOP 80 VOUCDATE, VOUCNO, ACCTNO, CARDNAME, CHKNO, CHKDATE, CHKAMT, BANKNAME, PAYTYPE, STATUS "
            "FROM dbo.BRDET WITH (NOLOCK) WHERE VOUCNO = :q ORDER BY CHKDATE"
        ),
        "no": "VOUCNO",
    },
}


def _pack_doc(kind: str, site: str, header: dict, lines: list[dict], extra: dict | None = None) -> dict[str, Any]:
    no_key = _DOC_SPECS.get(kind, {}).get("no", "DOCNO")
    docno = header.get(no_key) or header.get("BILLNO") or header.get("DOCNO") or header.get("VOUCNO") or ""
    label = DOC_KIND_LABELS.get(kind, kind.upper())
    if kind == "pv" and not (header.get("VOUCNO") or "").strip() and (header.get("NOTENO") or "").strip():
        docno = header.get("NOTENO") or docno
        label = "โน้ตจ่าย NP"
    packed = {
        "kind": kind,
        "kind_label": label,
        "site": site.upper(),
        "docno": docno,
        "header": header,
        "lines": lines,
    }
    if extra:
        packed.update(extra)
    return packed


def _or_equals(col: str, key: str) -> str:
    return f"LTRIM(RTRIM(COALESCE({col},''))) = :{key}"


def _related_pi_headers(conn, *, note: str, vouc: str) -> list[dict[str, str]]:
    note = (note or "").strip()
    vouc = (vouc or "").strip()
    clauses: list[str] = []
    params: dict[str, str] = {}
    if note:
        clauses.append(_or_equals("NOTENO", "note"))
        clauses.append("LTRIM(RTRIM(BILLNO)) = :note")
        params["note"] = note
    if vouc:
        clauses.append(_or_equals("VOUCNO1", "vouc"))
        clauses.append(_or_equals("VOUCNO2", "vouc"))
        params["vouc"] = vouc
    if not clauses:
        return []
    sql = text(
        f"SELECT TOP 80 {_PI_HEADER_COLS} FROM dbo.PIMAS WHERE "
        + " OR ".join(clauses)
        + " ORDER BY BILLDATE DESC"
    )
    return [_row(r) for r in conn.execute(sql, params).mappings().all()]


def _related_pv_headers(conn, *, note: str, voucs: list[str]) -> list[dict[str, str]]:
    note = (note or "").strip()
    voucs = [v.strip() for v in voucs if (v or "").strip()]
    clauses: list[str] = []
    params: dict[str, str] = {}
    if note:
        clauses.append(_or_equals("NOTENO", "note"))
        params["note"] = note
    for i, vouc in enumerate(voucs):
        key = f"vouc{i}"
        clauses.append(_or_equals("VOUCNO", key))
        params[key] = vouc
    if not clauses:
        return []
    sql = text(
        f"SELECT TOP 12 {_PV_HEADER_COLS} FROM dbo.PVMAS WHERE "
        + " OR ".join(clauses)
        + " ORDER BY COALESCE(VOUCDATE, NOTEDATE) DESC"
    )
    return [_row(r) for r in conn.execute(sql, params).mappings().all()]


def _pi_lines(conn, billno: str) -> list[dict[str, str]]:
    if not (billno or "").strip():
        return []
    try:
        return _rows(
            conn.execute(text(_DOC_SPECS["pi"]["lines"]), {"q": billno.strip()}).mappings().all()
        )
    except Exception:
        return []


def _fetch_rv_headers(conn, value: str) -> list:
    """Load RVMAS headers without blocking on locked rows.

    VOUCNO can use IDX_RVMAS_JOURTYPE. RCPTNO is unindexed — a locked KACC
    edit makes ``WHERE RCPTNO=…`` wait forever, so that path uses NOLOCK.
    """
    q = (value or "").strip()
    if not q:
        return []
    params = {"q": q, "pre": q + "%", "qexact": q}
    rows = list(conn.execute(text(_DOC_SPECS["rv"]["header"]), params).mappings().all())
    if rows:
        return rows
    sql_rcpt = text(
        f"SELECT TOP 12 {_RV_HEADER_COLS} FROM dbo.RVMAS WITH (NOLOCK) "
        "WHERE RCPTNO = :q "
        "ORDER BY VOUCDATE DESC"
    )
    return list(conn.execute(sql_rcpt, {"q": q}).mappings().all())


def _fetch_kind(engine, kind: str, value: str, site: str) -> list[dict[str, Any]]:
    spec = _DOC_SPECS[kind]
    params = {"q": value, "pre": value + "%"}
    with engine.connect() as conn:
        if kind == "rv":
            headers = _fetch_rv_headers(conn, value)
        else:
            headers = conn.execute(text(spec["header"]), params).mappings().all()
        if not headers:
            return []
        out = []
        for h in headers:
            header = _row(h)
            docno = header.get(spec["no"]) or value
            line_q = docno
            if kind == "pv":
                line_q = (header.get("VOUCNO") or "").strip()
            try:
                lines = (
                    _rows(conn.execute(text(spec["lines"]), {"q": line_q}).mappings().all())
                    if line_q
                    else []
                )
            except Exception:
                lines = []
            extra: dict[str, Any] = {}
            if kind == "po":
                extra["iclow"] = _iclow_for_docno(conn, docno)
            if kind == "pi":
                if header.get("PO"):
                    extra["po"] = header.get("PO")
                extra["vouchers"] = [
                    _pack_doc("pv", site, pv, [])
                    for pv in _related_pv_headers(
                        conn,
                        note=header.get("NOTENO") or "",
                        voucs=[header.get("VOUCNO1") or "", header.get("VOUCNO2") or ""],
                    )
                ]
            if kind == "pv":
                extra["bills"] = [
                    _pack_doc("pi", site, pi, _pi_lines(conn, pi.get("BILLNO") or ""), {"po": pi.get("PO")} if pi.get("PO") else None)
                    for pi in _related_pi_headers(
                        conn, note=header.get("NOTENO") or "", vouc=header.get("VOUCNO") or ""
                    )
                ]
            out.append(_pack_doc(kind, site, header, lines, extra or None))
        return out


def lookup_documents(
    raw: str,
    *,
    site: str,
    kind: str | None = None,
    kinds: tuple[str, ...] | None = None,
):
    parsed = parse_query(raw)
    docno = (parsed.docno or parsed.raw or "").strip()
    site_key = (site or "hq").strip().lower()
    forced = (kind or parsed.doc_kind or "").strip().lower()
    if forced in ("all", "product", ""):
        forced = parsed.doc_kind or infer_doc_kind(docno) or ""
    if forced == "iclow":
        if not docno:
            return [], None
        try:
            engine = get_site_engine(site_key)
        except Exception as exc:
            return [], _sql_fail(site_key, exc)
        return _lookup_iclow(engine, docno, site_key)
    if not docno:
        return [], None
    try:
        engine = get_site_engine(site_key)
    except Exception as exc:
        return [], _sql_fail(site_key, exc)
    if kinds:
        order = [k for k in kinds if k in _DOC_SPECS]
        stop_first = False
    elif forced in _DOC_SPECS:
        order = [forced]
        stop_first = True
    else:
        order = ["si", "pi", "po", "pv", "rv"]
        stop_first = False
    last_err = None
    found: list[dict[str, Any]] = []
    for k in order:
        try:
            rows = _fetch_kind(engine, k, docno, site_key)
        except Exception as exc:
            last_err = _sql_fail(site_key, exc)
            continue
        found.extend(rows)
        if found and stop_first:
            break
    return found, (None if found else last_err)


def lookup_document(raw: str, *, site: str):
    docs, err = lookup_documents(raw, site=site)
    return (docs[0] if docs else None), err


def _iclow_status(row: dict) -> str:
    if str(row.get("CANCELED") or "").upper() == "Y":
        return "canceled"
    ordered = str(row.get("ORDERED") or "").upper() == "Y"
    received = str(row.get("RECEIVED") or "").upper() == "Y"
    if ordered and not received:
        return "pending"
    if received:
        return "received"
    return "to_order"


def _iclow_for_docno(conn, docno: str) -> dict[str, Any]:
    sql = text(
        "SELECT TOP 200 DOCNO, DOCDATE, VENDOR, BCODE, DESCR, QTY, UI, PRICE, AMOUNT, "
        "ORDERED, RECEIVED, CANCELED, RCVDDATE, RCVDNO FROM dbo.ICLOW "
        "WHERE LTRIM(RTRIM(DOCNO)) = :q ORDER BY BCODE"
    )
    lines = [_row(r) for r in conn.execute(sql, {"q": docno}).mappings().all()]
    counts = {"pending": 0, "received": 0, "canceled": 0, "to_order": 0}
    for line in lines:
        counts[_iclow_status(line)] += 1
        line["status"] = _iclow_status(line)
    return {"counts": counts, "lines": lines}


def _lookup_iclow(engine, q: str, site: str):
    like = f"%{q}%"
    sql = text(
        "SELECT TOP 80 DOCNO, DOCDATE, VENDOR, BCODE, DESCR, QTY, UI, PRICE, AMOUNT, "
        "ORDERED, RECEIVED, CANCELED, RCVDDATE, RCVDNO FROM dbo.ICLOW WHERE "
        "LTRIM(RTRIM(COALESCE(DOCNO,''))) LIKE :like "
        "OR LTRIM(RTRIM(COALESCE(BCODE,''))) LIKE :like "
        "OR LTRIM(RTRIM(COALESCE(VENDOR,''))) LIKE :like "
        "OR LTRIM(RTRIM(COALESCE(DESCR,''))) LIKE :like "
        "OR LTRIM(RTRIM(COALESCE(RCVDNO,''))) LIKE :like "
        "ORDER BY DOCDATE DESC"
    )
    try:
        with engine.connect() as conn:
            lines = [_row(r) for r in conn.execute(sql, {"like": like}).mappings().all()]
    except Exception as exc:
        return [], _sql_fail(site, exc)
    groups: dict[str, dict[str, Any]] = {}
    for line in lines:
        st = _iclow_status(line)
        line["status"] = st
        doc = line.get("DOCNO") or "(ไม่มีเลข PO)"
        g = groups.setdefault(
            doc,
            {
                "kind": "iclow",
                "kind_label": DOC_KIND_LABELS["iclow"],
                "site": site.upper(),
                "docno": doc,
                "header": {
                    "DOCNO": doc,
                    "DOCDATE": line.get("DOCDATE") or "",
                    "VENDOR": line.get("VENDOR") or "",
                },
                "lines": [],
                "iclow": {"counts": {"pending": 0, "received": 0, "canceled": 0, "to_order": 0}, "lines": []},
            },
        )
        g["lines"].append(line)
        g["iclow"]["lines"].append(line)
        g["iclow"]["counts"][st] += 1
    return list(groups.values()), None


def iclow_summary(site: str) -> tuple[dict[str, Any] | None, str | None]:
    site_key = (site or "hq").strip().lower()
    try:
        engine = get_site_engine(site_key)
    except Exception as exc:
        return None, _sql_fail(site_key, exc)
    amt = _amt_sql("AMOUNT")
    pending = "ORDERED = 'Y' AND ISNULL(RECEIVED,'N') = 'N' AND ISNULL(CANCELED,'N') = 'N'"
    totals_sql = text(
        f"""
        SELECT
          COUNT(*) AS total_lines,
          SUM(CASE WHEN {pending} THEN 1 ELSE 0 END) AS pending_lines,
          SUM(CASE WHEN {pending} THEN {amt} ELSE 0 END) AS pending_amount,
          SUM(CASE WHEN UPPER(ISNULL(RECEIVED,'N')) = 'Y' THEN 1 ELSE 0 END) AS received_lines,
          SUM(CASE WHEN UPPER(ISNULL(CANCELED,'N')) = 'Y' THEN 1 ELSE 0 END) AS canceled_lines,
          SUM(CASE WHEN ISNULL(ORDERED,'N') <> 'Y' AND ISNULL(CANCELED,'N') <> 'Y' THEN 1 ELSE 0 END) AS to_order_lines,
          COUNT(DISTINCT CASE WHEN {pending} THEN LTRIM(RTRIM(DOCNO)) END) AS pending_pos
        FROM dbo.ICLOW
        """
    )
    vendors_sql = text(
        f"""
        SELECT TOP 8 LTRIM(RTRIM(i.VENDOR)) AS VENDOR,
               MAX(LTRIM(RTRIM(COALESCE(a.ACCTNAME,'')))) AS ACCTNAME,
               COUNT(*) AS lines,
               SUM({amt}) AS amount
        FROM dbo.ICLOW i
        LEFT JOIN dbo.APMAS a ON LTRIM(RTRIM(a.ACCTNO)) = LTRIM(RTRIM(i.VENDOR))
        WHERE i.ORDERED = 'Y' AND ISNULL(i.RECEIVED,'N') = 'N' AND ISNULL(i.CANCELED,'N') = 'N'
        GROUP BY LTRIM(RTRIM(i.VENDOR))
        ORDER BY COUNT(*) DESC
        """
    )
    recent_sql = text(
        f"""
        SELECT TOP 25 DOCNO, DOCDATE, VENDOR, BCODE, DESCR, QTY, UI, PRICE, AMOUNT
        FROM dbo.ICLOW
        WHERE {pending}
        ORDER BY DOCDATE DESC
        """
    )
    vendors_sql_plain = text(
        f"""
        SELECT TOP 8 LTRIM(RTRIM(VENDOR)) AS VENDOR, '' AS ACCTNAME,
               COUNT(*) AS lines, SUM({amt}) AS amount
        FROM dbo.ICLOW
        WHERE ORDERED = 'Y' AND ISNULL(RECEIVED,'N') = 'N' AND ISNULL(CANCELED,'N') = 'N'
        GROUP BY LTRIM(RTRIM(VENDOR))
        ORDER BY COUNT(*) DESC
        """
    )
    try:
        with engine.connect() as conn:
            totals = _row(conn.execute(totals_sql).mappings().first() or {})
            try:
                vendors = _rows(conn.execute(vendors_sql).mappings().all(), 8)
            except Exception:
                vendors = _rows(conn.execute(vendors_sql_plain).mappings().all(), 8)
            recent = _rows(conn.execute(recent_sql).mappings().all(), 25)
    except Exception as exc:
        return None, _sql_fail(site_key, exc)
    return {
        "site": site_key.upper(),
        "totals": totals,
        "vendors": vendors,
        "recent_pending": recent,
    }, None


def recent_for_product(bcode: str, *, site: str, limit: int = 10) -> dict[str, Any]:
    code = (bcode or "").strip()
    site_key = (site or "hq").strip().lower()
    row_limit = max(1, min(int(limit), 50))
    out: dict[str, Any] = {"sales": [], "pi": [], "iclow": [], "error": None}
    try:
        engine = get_site_engine(site_key)
        queries = {
            "sales": f"SELECT TOP {row_limit} ID, BILLNO, BILLDATE, QTY, UI, PRICE, AMOUNT FROM dbo.SIDET WHERE LTRIM(RTRIM(BCODE)) = :bcode ORDER BY BILLDATE DESC",
            "pi": f"SELECT TOP {row_limit} BILLNO, BILLDATE, QTY, UI, PRICE, AMOUNT FROM dbo.PIDET WHERE LTRIM(RTRIM(BCODE)) = :bcode ORDER BY BILLDATE DESC",
            "iclow": "SELECT TOP 15 DOCNO, DOCDATE, ORDERED, RECEIVED, CANCELED, RCVDNO, QTY, BCODE FROM dbo.ICLOW WHERE LTRIM(RTRIM(BCODE)) = :bcode ORDER BY DOCDATE DESC",
        }
        with engine.connect() as conn:
            for key, sql in queries.items():
                try:
                    rows = conn.execute(text(sql), {"bcode": code}).mappings().all()
                    out[key] = [{k: ("" if v is None else str(v).strip()) for k, v in dict(r).items()} for r in rows]
                except Exception as exc:
                    out[key] = []
                    out["error"] = (out.get("error") or "") + f" {key}:{exc}"
    except Exception as exc:
        out["error"] = _sql_fail(site_key, exc)
    return out


def _probe_one(site: str) -> tuple[str, dict[str, Any]]:
    try:
        engine = get_site_engine(site)
        with engine.connect() as conn:
            row = conn.execute(text("SELECT @@SERVERNAME AS server_name, DB_NAME() AS db_name")).mappings().first()
        return site, {
            "ok": True,
            "server": str(row["server_name"] if row else ""),
            "db": str(row["db_name"] if row else ""),
        }
    except Exception as exc:
        return site, {"ok": False, "error": _sql_fail(site, exc)}


def probe_sites() -> dict[str, Any]:
    with ThreadPoolExecutor(max_workers=2) as pool:
        return dict(pool.map(_probe_one, ("hq", "syp")))
