"""Bill number formatting for counter-sale prefixes."""

from __future__ import annotations

from datetime import datetime


def buddhist_yymm(when: datetime | None = None) -> str:
    now = when or datetime.now()
    yy = (now.year + 543) % 100
    return f"{yy:02d}{now.month:02d}"


def format_vat_billno(prefix: str, seq: int, when: datetime | None = None) -> str:
    """TR6912-040 / TD6912-092 / 3TR6912-003 style."""
    stem = f"{prefix}{buddhist_yymm(when)}"
    return f"{stem}-{int(seq):03d}"


def format_nonvat_billno(prefix: str, seq: int, when: datetime | None = None) -> str:
    """0K69-0001677 / 0C69-0001584 / 3K69-0008773 style."""
    yy = (when or datetime.now()).year + 543
    yy2 = yy % 100
    # Prefix already embeds channel (0K, 0C, 3K, 3C).
    return f"{prefix}{yy2:02d}-{int(seq):07d}"


def vat_stem(prefix: str, when: datetime | None = None) -> str:
    return f"{prefix}{buddhist_yymm(when)}-"


def nonvat_stem(prefix: str, when: datetime | None = None) -> str:
    yy2 = ((when or datetime.now()).year + 543) % 100
    return f"{prefix}{yy2:02d}-"
