from __future__ import annotations

import logging
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from decimal import Decimal

from src.companion.config import get_companion_bill_settings

logger = logging.getLogger("kcw.companion.bills")

_HQ_TR_BILL = re.compile(r"^TR[0-9]")


@dataclass(frozen=True)
class PosBill:
    id: str
    bill_number: str
    amount: Decimal
    created_at: datetime
    pos_status: str = "open"
    salesperson: str | None = None
    kind: str = "collect"  # collect | payout
    # Part9 SIMAS tenders — Companion cash vs QR lists split on these.
    cash_amt: Decimal | None = None
    chk_amt: Decimal | None = None
    # Part9 SIMAS.CANCELED = 'Y' (bill voided after it was cashed).
    canceled: bool = False

    def pos_tender(self) -> str:
        """Classify Part9 tender: cash | chk | mixed | unknown."""
        cash = self.cash_amt is not None and self.cash_amt > 0
        chk = self.chk_amt is not None and self.chk_amt > 0
        if cash and chk:
            return "mixed"
        if cash:
            return "cash"
        if chk:
            return "chk"
        return "unknown"

    def is_tr_transfer(self) -> bool:
        """HQ TR bill keyed as transfer (CHKAMT) in Part9. Excludes SYP 3TR."""
        return (
            self.kind == "collect"
            and not self.canceled
            and self.amount > 0
            and self.chk_amt is not None
            and self.chk_amt > 0
            and bool(_HQ_TR_BILL.match((self.bill_number or "").strip().upper()))
        )

    def to_dict(self) -> dict[str, object]:
        payload = asdict(self)
        payload["amount"] = float(self.amount)
        payload["created_at"] = self.created_at.isoformat()
        payload["cash_amt"] = (
            float(self.cash_amt) if self.cash_amt is not None else None
        )
        payload["chk_amt"] = (
            float(self.chk_amt) if self.chk_amt is not None else None
        )
        payload["pos_tender"] = self.pos_tender()
        payload["tr_transfer_eligible"] = self.is_tr_transfer()
        return payload


_MOCK_BILLS: tuple[PosBill, ...] = (
    PosBill(
        id="bill-1001",
        bill_number="B2607140001",
        amount=Decimal("250.00"),
        created_at=datetime(2026, 7, 14, 9, 15, tzinfo=timezone.utc),
        pos_status="N",
        salesperson="mock.user",
        kind="collect",
    ),
    PosBill(
        id="bill-1002",
        bill_number="B2607140002",
        amount=Decimal("89.50"),
        created_at=datetime(2026, 7, 14, 10, 2, tzinfo=timezone.utc),
        pos_status="N",
        salesperson="mock.user",
        kind="collect",
    ),
    PosBill(
        id="bill-1003",
        bill_number="B2607140003",
        amount=Decimal("1250.00"),
        created_at=datetime(2026, 7, 14, 11, 40, tzinfo=timezone.utc),
        pos_status="Y",
        salesperson="mock.user",
        kind="collect",
    ),
    PosBill(
        id="bill-cn-2001",
        bill_number="KCN2607140001",
        amount=Decimal("150.00"),
        created_at=datetime(2026, 7, 14, 12, 5, tzinfo=timezone.utc),
        pos_status="N",
        salesperson="mock.user",
        kind="payout",
    ),
)


# Practical ceiling when the UI asks for "all" bills.
_ALL_BILLS_LIMIT = 1_000_000


def _settings_with_overrides(
    *,
    mode: str | None = None,
    limit: int | str | None = None,
):
    settings = get_companion_bill_settings()
    updates: dict[str, object] = {}

    if mode is not None:
        normalized_mode = mode.strip().lower()
        if normalized_mode not in {"latest", "today"}:
            raise ValueError("mode must be 'latest' or 'today'")
        if normalized_mode != settings.pos_bills_mode:
            updates["pos_bills_mode"] = normalized_mode

    if limit is not None:
        if isinstance(limit, str) and limit.strip().lower() == "all":
            updates["pos_bills_limit"] = _ALL_BILLS_LIMIT
        else:
            try:
                parsed_limit = int(limit)
            except (TypeError, ValueError) as exc:
                raise ValueError("limit must be 10, 20, 50, 100, or all") from exc
            if parsed_limit <= 0:
                raise ValueError("limit must be greater than zero")
            if parsed_limit != settings.pos_bills_limit:
                updates["pos_bills_limit"] = parsed_limit

    if not updates:
        return settings
    return settings.model_copy(update=updates)


def _filter_mock_bills(mode: str, *, limit: int, kind: str | None = None) -> list[PosBill]:
    bills = list(_MOCK_BILLS)
    if kind is not None:
        bills = [bill for bill in bills if bill.kind == kind]
    if mode == "today":
        from src.companion.bill_mapping import BANGKOK_TZ

        today = datetime.now(BANGKOK_TZ).date()
        bills = [
            bill
            for bill in bills
            if bill.created_at.astimezone(BANGKOK_TZ).date() == today
        ]
    return bills[:limit]


def list_open_bills(
    *,
    mode: str | None = None,
    limit: int | str | None = None,
) -> list[PosBill]:
    settings = _settings_with_overrides(mode=mode, limit=limit)
    source = settings.pos_bill_source

    if source == "csv":
        from src.companion.csv_bills import list_csv_bills

        try:
            return [
                bill
                for bill in list_csv_bills(settings)
                if bill.kind == "collect"
            ]
        except Exception:
            logger.exception("Failed to load POS bills from CSV; returning empty list")
            return []

    if source == "mssql":
        from src.companion.mssql_bills import list_mssql_bills

        try:
            return list_mssql_bills(settings)
        except Exception:
            logger.exception("Failed to load POS bills from MSSQL; returning empty list")
            return []

    return _filter_mock_bills(
        settings.pos_bills_mode,
        limit=int(settings.pos_bills_limit),
        kind="collect",
    )


def list_cn_bills(
    *,
    mode: str | None = None,
    limit: int | str | None = None,
) -> list[PosBill]:
    settings = _settings_with_overrides(mode=mode, limit=limit)
    source = settings.pos_bill_source

    if source == "csv":
        from src.companion.csv_bills import list_csv_bills

        try:
            return [
                bill
                for bill in list_csv_bills(settings)
                if bill.kind == "payout"
            ][: int(settings.pos_bills_limit)]
        except Exception:
            logger.exception("Failed to load CN bills from CSV; returning empty list")
            return []

    if source == "mssql":
        from src.companion.mssql_bills import list_mssql_cn_bills

        try:
            return list_mssql_cn_bills(settings)
        except Exception:
            logger.exception("Failed to load CN bills from MSSQL; returning empty list")
            return []

    return _filter_mock_bills(
        settings.pos_bills_mode,
        limit=int(settings.pos_bills_limit),
        kind="payout",
    )


def get_open_bill(pos_bill_id: str) -> PosBill | None:
    settings = get_companion_bill_settings()
    source = settings.pos_bill_source

    if source == "csv":
        from src.companion.csv_bills import get_csv_bill

        try:
            return get_csv_bill(pos_bill_id, settings)
        except Exception:
            logger.exception("Failed to load POS bill %s from CSV", pos_bill_id)
            return None

    if source == "mssql":
        from src.companion.mssql_bills import get_mssql_bill

        try:
            return get_mssql_bill(pos_bill_id, settings)
        except Exception:
            logger.exception("Failed to load POS bill %s from MSSQL", pos_bill_id)
            return None

    for bill in _MOCK_BILLS:
        if bill.id == pos_bill_id:
            return bill
    return None


def list_canceled_bill_ids(pos_bill_ids: list[str]) -> set[str]:
    """Ids (of ``pos_bill_ids``) whose Part9 bill is now canceled.

    Used to re-check bills that already have a Tiger payment row. Raises on
    lookup failure so callers can decide (we do not guess "not canceled").
    """
    ids = [str(i).strip() for i in pos_bill_ids if str(i).strip()]
    if not ids:
        return set()
    settings = get_companion_bill_settings()
    if settings.pos_bill_source == "mssql":
        from src.companion.mssql_bills import list_mssql_canceled_bill_ids

        return list_mssql_canceled_bill_ids(ids, settings)

    canceled: set[str] = set()
    for bill_id in ids:
        bill = get_open_bill(bill_id)
        if bill is not None and bill.canceled:
            canceled.add(bill_id)
    return canceled


def list_tr_transfer_bills(
    *,
    mode: str | None = None,
    limit: int | str | None = None,
) -> list[PosBill]:
    """TR transfer bills, filtered before the limit so they are not crowded out."""
    settings = _settings_with_overrides(mode=mode, limit=limit)
    cap = int(settings.pos_bills_limit)
    source = settings.pos_bill_source
    try:
        if source == "mssql":
            from src.companion.mssql_bills import list_mssql_tr_transfer_bills

            return list_mssql_tr_transfer_bills(settings)
        if source == "csv":
            from src.companion.csv_bills import list_csv_bills

            bills = list_csv_bills(settings.model_copy(update={"pos_bills_limit": _ALL_BILLS_LIMIT}))
        else:
            bills = _filter_mock_bills(
                settings.pos_bills_mode, limit=_ALL_BILLS_LIMIT, kind="collect"
            )
    except Exception:
        logger.exception("Failed to load TR transfer bills; returning empty list")
        return []
    return [bill for bill in bills if bill.is_tr_transfer()][:cap]
