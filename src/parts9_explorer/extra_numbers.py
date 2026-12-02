"""Extra part numbers (เบอร์เพิ่มเติม) per product, stored in Supabase.

ICMAS keeps only PCODE (เบอร์แท้) and MCODE (เบอร์โรงงาน). Additional numbers have no
type and live in ``catalog.product_extra_numbers`` (unique per BCODE + normalized number)
so the POS schema stays untouched. Search matches them like PCODE/MCODE.
"""

from __future__ import annotations

import re
from typing import Any

from src.substitutes.db import CATALOG_SCHEMA, get_substitutes_supabase_client

TABLE = "product_extra_numbers"
MAX_NUMBERS = 20
MAX_LEN = 60
SEARCH_BCODE_LIMIT = 50


class ExtraNumbersError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def normalize_part_no(value: Any) -> str:
    """Upper-case and drop hyphens/spaces so ``ab-12`` and ``AB 12`` are the same number."""
    return re.sub(r"[-\s]+", "", str(value or "")).upper()


def clean_numbers(
    values: list[Any] | None,
    *,
    reserved: list[Any] | None = None,
) -> list[str]:
    """Trim, drop blanks, and reject duplicates (case/dash/space-insensitive).

    ``reserved`` are numbers already on the product (PCODE / MCODE) that extras may not repeat.
    """
    seen: dict[str, str] = {}
    for raw in reserved or []:
        norm = normalize_part_no(raw)
        if norm:
            seen[norm] = str(raw).strip()
    out: list[str] = []
    for raw in values or []:
        text = re.sub(r"\s+", " ", str(raw or "")).strip()
        if not text:
            continue
        if len(text) > MAX_LEN:
            raise ExtraNumbersError("part_no_too_long", f"เบอร์ยาวเกิน {MAX_LEN} ตัวอักษร: {text[:20]}…")
        norm = normalize_part_no(text)
        if norm in seen:
            raise ExtraNumbersError("duplicate_part_no", f"เบอร์ซ้ำในรหัสสินค้าเดียวกัน: {text}")
        seen[norm] = text
        out.append(text)
    if len(out) > MAX_NUMBERS:
        raise ExtraNumbersError("too_many_part_nos", f"เพิ่มเบอร์ได้ไม่เกิน {MAX_NUMBERS} เบอร์")
    return out


def _client():
    return get_substitutes_supabase_client()


def _table(client):
    return client.schema(CATALOG_SCHEMA).from_(TABLE)


def _rows(resp) -> list[dict[str, Any]]:
    return [dict(r) for r in (resp.data or [])]


def list_extra_numbers(bcode: str, *, client=None) -> list[str]:
    code = (bcode or "").strip()
    if not code:
        return []
    resp = (
        _table(client or _client())
        .select("part_no,sort_rank,id")
        .eq("bcode", code)
        .order("sort_rank")
        .order("id")
        .execute()
    )
    return [str(r.get("part_no") or "").strip() for r in _rows(resp) if r.get("part_no")]


def search_bcodes(term: str, *, client=None, limit: int = SEARCH_BCODE_LIMIT) -> list[str]:
    """BCODEs whose extra numbers contain ``term`` (dash/space/case-insensitive)."""
    norm = normalize_part_no(term)
    if len(norm) < 2:
        return []
    norm = norm.replace("%", "").replace("_", r"\_")
    resp = (
        _table(client or _client())
        .select("bcode")
        .ilike("part_norm", f"%{norm}%")
        .limit(max(1, min(int(limit), 200)))
        .execute()
    )
    seen: list[str] = []
    for row in _rows(resp):
        code = str(row.get("bcode") or "").strip()
        if code and code not in seen:
            seen.append(code)
    return seen


def search_bcodes_safe(term: str) -> list[str]:
    """Search helper that never breaks product search when Supabase is unavailable."""
    try:
        return search_bcodes(term)
    except Exception:
        return []


def list_extra_numbers_safe(bcode: str) -> list[str] | None:
    try:
        return list_extra_numbers(bcode)
    except Exception:
        return None


def replace_extra_numbers(
    bcode: str,
    numbers: list[str],
    *,
    actor: str = "",
    client=None,
) -> list[str]:
    """Make the stored numbers for ``bcode`` equal ``numbers`` (already cleaned, ordered)."""
    code = (bcode or "").strip()
    if not code:
        raise ExtraNumbersError("missing_bcode", "ไม่มีรหัสสินค้า")
    cli = client or _client()
    existing = _rows(
        _table(cli).select("id,part_no,part_norm").eq("bcode", code).execute()
    )
    by_norm = {str(r.get("part_norm") or ""): r for r in existing}
    wanted = {normalize_part_no(n): n for n in numbers}

    stale = [r["id"] for norm, r in by_norm.items() if norm not in wanted]
    if stale:
        _table(cli).delete().in_("id", stale).execute()
    for rank, number in enumerate(numbers):
        norm = normalize_part_no(number)
        row = by_norm.get(norm)
        if row:
            _table(cli).update({"part_no": number, "sort_rank": rank}).eq("id", row["id"]).execute()
        else:
            _table(cli).insert(
                {
                    "bcode": code,
                    "part_no": number,
                    "part_norm": norm,
                    "sort_rank": rank,
                    "created_by": (actor or "")[:80] or None,
                }
            ).execute()
    return list_extra_numbers(code, client=cli)
