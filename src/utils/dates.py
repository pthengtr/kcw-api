"""Shared keyed-date parser used by HQ services.

Staff may type either พ.ศ. (2569) or ค.ศ. (2026), as ISO ``YYYY-MM-DD`` or
``DD/MM/YYYY``. Storage and PARTS9 writes always use a ค.ศ. calendar date.
Years above 2400 are treated as Buddhist and converted by subtracting 543.
Impossible days and years outside 2000..next year are refused.
"""

from __future__ import annotations

import re
from datetime import date, datetime

BUDDHIST_YEAR_MIN = 2400
CE_YEAR_MIN = 2000

_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})(?:[T ].*)?$")
_DMY = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")


class KeyedDateError(ValueError):
    """Raised when a keyed date cannot be stored as a normal ค.ศ. day."""


def ce_year_max(*, today: date | None = None) -> int:
    return (today or date.today()).year + 1


def to_ce_year(year: int) -> int:
    """Map a keyed year to ค.ศ. พ.ศ. years are > 2400."""
    if year > BUDDHIST_YEAR_MIN:
        return year - 543
    return year


def parse_keyed_ce_date(value: object, *, today: date | None = None) -> date | None:
    """Parse a keyed date to ค.ศ. ``date``. Blank input returns ``None``."""
    if value is None:
        return None
    if isinstance(value, datetime):
        parsed = value.date()
        year = to_ce_year(parsed.year)
        parsed = date(year, parsed.month, parsed.day) if year != parsed.year else parsed
    elif isinstance(value, date):
        year = to_ce_year(value.year)
        parsed = date(year, value.month, value.day) if year != value.year else value
    else:
        raw = str(value).strip()
        if not raw:
            return None
        parsed = _parse_keyed_text(raw)
    if parsed is None or not CE_YEAR_MIN <= parsed.year <= ce_year_max(today=today):
        raise KeyedDateError(str(value).strip() if value is not None else "")
    return parsed


def normalize_keyed_ce_iso(value: object, *, today: date | None = None) -> str | None:
    """Same as ``parse_keyed_ce_date``, returned as ``YYYY-MM-DD``."""
    parsed = parse_keyed_ce_date(value, today=today)
    return None if parsed is None else parsed.isoformat()


def _parse_keyed_text(raw: str) -> date | None:
    iso = _ISO.fullmatch(raw)
    dmy = None if iso else _DMY.fullmatch(raw)
    try:
        if iso:
            year, month, day = (int(iso.group(i)) for i in (1, 2, 3))
        elif dmy:
            day, month, year = (int(dmy.group(i)) for i in (1, 2, 3))
        else:
            return None
        year = to_ce_year(year)
        return date(year, month, day)
    except ValueError:
        return None
