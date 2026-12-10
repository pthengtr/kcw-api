"""Make text safe for legacy PARTS9 (KSS) nvarchar columns.

SQL Server error 8152 ("String or binary data would be truncated") is raised when a
value is longer than the column. Python ``[:n]`` counts code points, but nvarchar
counts UTF-16 units, so fancy LINE display names (math script / emoji) overflow.
"""

from __future__ import annotations

import re
import unicodedata

from src.db.nvarchar import truncate_sql_nvarchar, truncate_sql_nvarchar_right

# Columns on dbo.PIMAS written by goods receive.
SALE_LEN = 15
RE_LEN = 10
ACCTNAME_LEN = 60
# Actual dbo.PIMAS.NOTENO nvarchar width (used to match already-stored values).
NOTENO_COL_LEN = 15
# Product / Kacc9-facing vendor bill limit — keep trailing digits (significant).
# DB allows 15; Kacc9 entry behaves as 13 (e.g. ID-O-261200113 → D-O-261200113).
VENDOR_BILLNO_LEN = 13
NOTENO_LEN = VENDOR_BILLNO_LEN  # alias for vendor-bill writes
PO_LEN = 15
# dbo.ICLOW.RCVDNO is nvarchar(12); native Kacc9 stores left-12 of BILLNO.
RCVDNO_LEN = 12


def rcvdno_for_billno(billno: object) -> str:
    """PARTS9 ICLOW.RCVDNO value for a purchase ``BILLNO`` (left-12)."""
    return clean_text(billno, RCVDNO_LEN)

_CTRL = re.compile(r"[\x00-\x1f\x7f]+")
# Leading/trailing Thai vowels, punctuation, etc. (e.g. OCR ``ิBV6912…``).
_INVOICE_JUNK_EDGE = re.compile(r"^[^A-Za-z0-9]+|[^A-Za-z0-9]+$")


def clean_text(value: object, max_len: int) -> str:
    """Strip control chars, collapse spaces, then truncate to ``max_len`` UTF-16 units."""
    raw = unicodedata.normalize("NFC", str(value or ""))
    raw = " ".join(_CTRL.sub(" ", raw).split())
    return truncate_sql_nvarchar(raw, max_len)


def clean_vendor_billno(value: object) -> str:
    """Normalize vendor invoice no. for PARTS9 ``BILLNO`` / overlay (max 13, keep the end).

    Example: ``ID-O-261200113`` → ``D-O-261200113`` so the running number is kept.
    New HQ-receive posts use this value as ``PIMAS.BILLNO``. Do not use it to
    re-derive an already-stored legacy ``PIMAS.NOTENO`` for matching — use
    ``clean_text(..., NOTENO_COL_LEN)`` so pre-change left-fitted values still match.
    """
    raw = unicodedata.normalize("NFC", str(value or ""))
    raw = " ".join(_CTRL.sub(" ", raw).split())
    raw = _INVOICE_JUNK_EDGE.sub("", raw)
    return truncate_sql_nvarchar_right(raw, VENDOR_BILLNO_LEN)


def _is_legacy_safe_char(ch: str) -> bool:
    o = ord(ch)
    return (0x20 <= o < 0x7F) or (0x0E01 <= o <= 0x0E5B)  # ASCII or Thai


def legacy_staff_name(operator: object, max_len: int) -> str:
    """Name for PIMAS.SALE / PIMAS.RE that the old system can store.

    Plain Thai/ASCII names are kept. Names with special characters (emoji, math
    script, symbols) resolve to the staff nickname from the roster, otherwise the
    safe characters only, otherwise ``HQ``.
    """
    name = " ".join(str(operator or "").split())
    if name and all(_is_legacy_safe_char(c) for c in name):
        return truncate_sql_nvarchar(name, max_len)
    try:
        from src.online_sale.staff import match_staff

        hit = match_staff(name)
    except Exception:  # noqa: BLE001 - roster is a convenience only
        hit = None
    if hit:
        for cand in (hit.get("nick"), hit.get("full_name")):
            cand = " ".join(str(cand or "").split())
            if cand and len(cand) <= max_len and all(_is_legacy_safe_char(c) for c in cand):
                return cand
    # NFKD turns math-script letters into plain ASCII where possible.
    folded = unicodedata.normalize("NFKD", name)
    safe = " ".join("".join(c for c in folded if _is_legacy_safe_char(c)).split())
    return truncate_sql_nvarchar(safe, max_len) or "HQ"
