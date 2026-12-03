"""Sales-system feed for the Tiger Pay daily reconciliation.

Fetching lives here; the maths lives in ``src/tiger_pay/reconciliation.py`` and only
sees ``SalesLine`` rows. To move to sales system V2, add a ``SalesSource`` that
returns the same lines and register it in ``_SOURCES``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Callable, Protocol

from src.companion.config import CompanionBillSettings, get_companion_bill_settings


@dataclass(frozen=True)
class SalesLine:
    """One cashed, non-voided bill. ``amount`` is signed: refunds/CN are negative."""

    bill_id: str
    bill_number: str
    amount: Decimal
    cash_amt: Decimal | None = None
    chk_amt: Decimal | None = None


class SalesSourceError(RuntimeError):
    """The sales system could not be read (reconciliation must show unverified)."""


class SalesSource(Protocol):
    name: str

    def fetch_day(self, day: date) -> list[SalesLine]: ...


class Parts9SalesSource:
    name = "parts9"

    def __init__(self, settings: CompanionBillSettings | None = None) -> None:
        self._settings = settings

    def fetch_day(self, day: date) -> list[SalesLine]:
        from src.companion.mssql_bills import list_mssql_bills_for_day

        try:
            bills = list_mssql_bills_for_day(day, self._settings)
        except Exception as exc:
            raise SalesSourceError(f"อ่านข้อมูล PARTS9 ไม่สำเร็จ: {exc}") from exc
        return [
            SalesLine(
                bill_id=bill.id,
                bill_number=bill.bill_number,
                amount=-bill.amount if bill.kind == "payout" else bill.amount,
                cash_amt=bill.cash_amt,
                chk_amt=bill.chk_amt,
            )
            for bill in bills
        ]


_SOURCES: dict[str, Callable[[], SalesSource]] = {
    "parts9": Parts9SalesSource,
}


def get_sales_source(name: str | None = None) -> SalesSource:
    key = (name or get_companion_bill_settings().recon_sales_source or "parts9").lower()
    factory = _SOURCES.get(key)
    if factory is None:
        raise SalesSourceError(f"ไม่รู้จักแหล่งข้อมูลขาย: {key}")
    return factory()
