from __future__ import annotations

from datetime import date, datetime


def buddhist_yymm(when: date | datetime | None = None) -> str:
    when = when or date.today()
    if isinstance(when, datetime):
        when = when.date()
    yy = when.year + 543
    return f"{yy % 100:02d}{when.month:02d}"


def bn_prefix(when: date | datetime | None = None) -> str:
    """KCW-only purchase bill prefix (KBN + Buddhist YYMM) for Supabase ``kcw_billno``.

    Distinct from vendor invoices that may start with ``BN``; legacy overlay rows
    may still hold ``BN…`` ids allocated before this prefix change.
    """
    return f"KBN{buddhist_yymm(when)}"


def format_bn(seq: int, when: date | datetime | None = None) -> str:
    """KBN691200001 style — 5-digit sequence (Supabase ``kcw_billno``; max 15 chars)."""
    n = max(1, int(seq))
    return f"{bn_prefix(when)}{n:05d}"


def cn_prefix(*, is_vat: bool, when: date | datetime | None = None) -> str:
    """Purchase credit-note prefix: KCCN (non-VAT) or 7KCCN (VAT temp)."""
    head = "7KCCN" if is_vat else "KCCN"
    return f"{head}{buddhist_yymm(when)}-"


def format_cn(seq: int, *, is_vat: bool, when: date | datetime | None = None) -> str:
    """KCCN6911-003 / 7KCCN6911-001 — 3-digit monthly sequence."""
    n = max(1, int(seq))
    return f"{cn_prefix(is_vat=is_vat, when=when)}{n:03d}"


def wn_prefix(*, is_vat: bool, when: date | datetime | None = None) -> str:
    """Claim stock-out prefix: KCWN (non-VAT) or 7KCWN (VAT)."""
    head = "7KCWN" if is_vat else "KCWN"
    return f"{head}{buddhist_yymm(when)}-"


def format_wn(seq: int, *, is_vat: bool, when: date | datetime | None = None) -> str:
    """KCWN6911-003 / 7KCWN6911-001 — 3-digit monthly sequence."""
    n = max(1, int(seq))
    return f"{wn_prefix(is_vat=is_vat, when=when)}{n:03d}"


def dn_prefix(*, is_vat: bool, when: date | datetime | None = None) -> str:
    """Claim replacement stock-in prefix: KCDN (non-VAT) or 7KCDN (VAT)."""
    head = "7KCDN" if is_vat else "KCDN"
    return f"{head}{buddhist_yymm(when)}-"


def format_dn(seq: int, *, is_vat: bool, when: date | datetime | None = None) -> str:
    """KCDN6911-003 / 7KCDN6911-001 — 3-digit monthly sequence."""
    n = max(1, int(seq))
    return f"{dn_prefix(is_vat=is_vat, when=when)}{n:03d}"
