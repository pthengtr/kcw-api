from __future__ import annotations

import logging
import re
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

import pandas as pd

from src.companion.bills import PosBill

logger = logging.getLogger("kcw.companion.bill_mapping")

BANGKOK_TZ = ZoneInfo("Asia/Bangkok")

REQUIRED_COLUMNS = (
    "ID",
    "BILLNO",
    "AFTERTAX",
    "BILLDATE",
    "BILLTIME",
    "PAID",
    "CASHED",
)

# Optional Part9 tender columns (SIMAS). Not required so older CSV dumps still load.
OPTIONAL_TENDER_COLUMNS = (
    "CASHAMT",
    "CHKAMT",
)

# Part9 void flag (SIMAS.CANCELED). Optional so older CSV dumps still load.
OPTIONAL_STATUS_COLUMNS = ("CANCELED",)


def normalize_flag(value: object) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value).strip().upper()


def blank(value: object) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value).strip()


def is_excluded_bill_number(bill_number: object) -> bool:
    """Exclude transfers (TF/TFV) and stock-check adjustments (SA/3SA)."""
    text = blank(bill_number).upper()
    if text.startswith("TFV") or text.startswith("TF"):
        return True
    return bool(re.match(r"^(3)?SA", text))


def is_cn_payout_bill_number(bill_number: object) -> bool:
    """True for shop credit-note numbers (``KCN*``).

    Cashed bills with a negative ``AFTERTAX`` are also payouts, including
    normal sale numbers such as ``6K`` / ``5K`` / ``8K``. That check lives
    in ``row_to_bill`` because it depends on the amount, not the prefix.
    """
    text = blank(bill_number).upper()
    return text.startswith("KCN")


def is_blocked_cn_subtype_bill_number(bill_number: object) -> bool:
    """Transfer/online CN subtypes that must not create Tiger vouchers."""
    text = blank(bill_number).upper()
    if not text:
        return False
    return bool(re.match(r"^(3)?CNTF", text) or re.match(r"^(3)?CNTAD", text))


def parse_bill_datetime(bill_date: object, bill_time: object) -> datetime:
    date_text = blank(bill_date)
    time_text = blank(bill_time)
    if not date_text:
        raise ValueError("empty BILLDATE")

    # SQL Server / pandas may already give date/datetime objects.
    if isinstance(bill_date, datetime):
        parsed_date = bill_date.date()
    elif isinstance(bill_date, date):
        parsed_date = bill_date
    else:
        parsed_date = None
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y/%m/%d", "%d-%m-%Y", "%Y%m%d"):
            try:
                candidate = date_text
                if fmt == "%Y%m%d":
                    candidate = date_text.replace("-", "").replace("/", "")[:8]
                elif len(candidate) > 10:
                    candidate = candidate[:10]
                parsed_date = datetime.strptime(candidate, fmt).date()
                break
            except ValueError:
                continue
        if parsed_date is None:
            parsed = pd.to_datetime(date_text, errors="raise", dayfirst=True)
            parsed_date = parsed.date()

    if isinstance(bill_time, datetime):
        parsed_time = bill_time.time()
    elif isinstance(bill_time, time):
        parsed_time = bill_time
    else:
        parsed_time = time(0, 0, 0)
        if time_text:
            for fmt in ("%H:%M:%S", "%H:%M", "%H%M%S", "%H%M"):
                try:
                    parsed_time = datetime.strptime(time_text, fmt).time()
                    break
                except ValueError:
                    continue

    return datetime.combine(parsed_date, parsed_time, tzinfo=BANGKOK_TZ)


def _parse_aftertax(value: object) -> Decimal | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, Decimal):
        amount = value
    else:
        text = blank(value)
        if not text:
            return None
        try:
            amount = Decimal(text)
        except (InvalidOperation, AttributeError, TypeError, ValueError):
            return None
    if not amount.is_finite():
        return None
    return amount


def _parse_tender_amount(value: object) -> Decimal | None:
    """Parse Part9 CASHAMT/CHKAMT; blank/missing → None (unknown, not zero)."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, Decimal):
        amount = value
    else:
        text = blank(value)
        if not text:
            return None
        try:
            amount = Decimal(text)
        except (InvalidOperation, AttributeError, TypeError, ValueError):
            return None
    if not amount.is_finite():
        return None
    return amount


def row_to_bill(row: pd.Series, *, kind: str | None = None) -> PosBill | None:
    amount = _parse_aftertax(row.get("AFTERTAX"))
    if amount is None:
        logger.warning(
            "Skipping bill with invalid AFTERTAX id=%s value=%r",
            row.get("ID"),
            row.get("AFTERTAX"),
        )
        return None

    bill_id = blank(row["ID"])
    bill_number = blank(row["BILLNO"])
    if not bill_id or not bill_number:
        return None
    if is_excluded_bill_number(bill_number):
        return None
    if is_blocked_cn_subtype_bill_number(bill_number):
        return None

    resolved_kind = kind
    if resolved_kind is None:
        resolved_kind = (
            "payout"
            if amount < 0 or is_cn_payout_bill_number(bill_number)
            else "collect"
        )
    if resolved_kind == "collect":
        if amount <= 0:
            return None
    else:
        # Negative cashed bills are cash returns, including 6K/5K/8K.
        if amount > 0 and not is_cn_payout_bill_number(bill_number):
            return None
        amount = abs(amount)
        resolved_kind = "payout"

    try:
        created_at = parse_bill_datetime(row.get("BILLDATE"), row.get("BILLTIME"))
    except Exception:
        logger.warning("Skipping bill with invalid date/time id=%s", bill_id)
        return None

    pos_status = blank(row.get("PAID")) or "unknown"
    salesperson_raw = blank(row.get("SALE"))
    salesperson = salesperson_raw or None
    cash_amt = _parse_tender_amount(row.get("CASHAMT"))
    chk_amt = _parse_tender_amount(row.get("CHKAMT"))

    return PosBill(
        id=bill_id,
        bill_number=bill_number,
        amount=amount,
        created_at=created_at,
        pos_status=pos_status,
        salesperson=salesperson,
        kind=resolved_kind,
        cash_amt=cash_amt,
        chk_amt=chk_amt,
        canceled=normalize_flag(row.get("CANCELED")) == "Y",
    )


def frames_to_bills(
    frame: pd.DataFrame,
    *,
    kind: str | None = None,
    include_canceled: bool = False,
) -> list[PosBill]:
    bills: list[PosBill] = []
    for _, row in frame.iterrows():
        bill = row_to_bill(row, kind=kind)
        if bill is None:
            continue
        # Voided in Part9 — never list as unsent.
        if bill.canceled and not include_canceled:
            continue
        bills.append(bill)
    return bills
