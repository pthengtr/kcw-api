"""Tiger cash-in for คืนเงินเบิก — payment_attempt with expense-cash-return: prefix."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy.engine import Engine

from src.tiger_pay import repos
from src.tiger_pay.config import get_tiger_pay_settings
from src.tiger_pay.open_api import TigerPayOpenApiClient, TigerPayOpenApiError
from src.tiger_pay.payment_service import new_payment_attempt_id, tiger_create_amount
from src.tiger_pay.submitter import normalize_submitter

EXPENSE_CASH_RETURN_POS_BILL_PREFIX = "expense-cash-return:"


class ExpenseCashReturnTigerError(RuntimeError):
    def __init__(self, message: str, *, code: str = "tiger_error") -> None:
        super().__init__(message)
        self.message = message
        self.code = code


def open_api_configured() -> bool:
    """True when this host can call the Tiger cashbox Open API (HQ companion).

    LINE webhook on Railway typically has voucher creds only; cash-in must run on
    HQ where ``TIGER_PAY_CLIENT_ID`` + ``TIGER_PAY_API_HOST`` reach the LAN box.
    """
    try:
        settings = get_tiger_pay_settings()
    except Exception:
        return False
    return bool(
        (settings.tiger_pay_client_id or "").strip()
        and (settings.tiger_pay_api_host or "").strip()
        and (settings.tiger_pay_client_secret or "").strip()
    )


def expense_cash_return_pos_bill_id(return_id: str) -> str:
    return f"{EXPENSE_CASH_RETURN_POS_BILL_PREFIX}{return_id}"


def is_expense_cash_return_pos_bill_id(pos_bill_id: str | None) -> bool:
    return str(pos_bill_id or "").startswith(EXPENSE_CASH_RETURN_POS_BILL_PREFIX)


def return_id_from_pos_bill_id(pos_bill_id: str | None) -> str | None:
    raw = str(pos_bill_id or "")
    if not raw.startswith(EXPENSE_CASH_RETURN_POS_BILL_PREFIX):
        return None
    return raw[len(EXPENSE_CASH_RETURN_POS_BILL_PREFIX) :] or None


def start_expense_cash_return_cash_attempt(
    engine: Engine,
    *,
    return_id: str,
    return_short_code: int,
    source_short_code: int,
    amount: float | int,
    submitted_by: str | None = None,
    submitted_by_name: str | None = None,
) -> dict[str, Any]:
    """Create Tiger cash deposit for one return. One attempt per return uuid."""
    pos_bill_id = expense_cash_return_pos_bill_id(return_id)
    bill_number = f"EXR{int(return_short_code)}"[:40]

    completed = repos.get_successful_attempt_for_bill(engine, pos_bill_id)
    if completed:
        raise ExpenseCashReturnTigerError(
            "Tiger already succeeded for this return",
            code="already_completed",
        )

    existing = repos.get_active_attempt_for_bill(engine, pos_bill_id)
    if existing:
        raise ExpenseCashReturnTigerError(
            "Tiger attempt already active for this return",
            code="active_attempt",
        )

    client = TigerPayOpenApiClient()
    try:
        current = client.get_current()
    except TigerPayOpenApiError as exc:
        raise ExpenseCashReturnTigerError(str(exc), code="tiger_api") from exc
    if current and str(current.get("status") or "").lower() not in (
        "success",
        "fail",
        "cancelled",
        "canceled",
        "",
    ):
        if current.get("id") or current.get("paymentId"):
            raise ExpenseCashReturnTigerError(
                "Tiger machine is busy", code="tiger_busy"
            )

    floored = tiger_create_amount(amount, payment_type="cash")
    submitted_by, submitted_by_name = normalize_submitter(
        line_user_id=submitted_by,
        display_name=submitted_by_name,
    )
    attempt_id = new_payment_attempt_id()
    attempt = repos.create_payment_attempt(
        engine,
        attempt_id=attempt_id,
        pos_bill_id=pos_bill_id,
        pos_bill_number=bill_number,
        amount=Decimal(str(floored)),
        status="sending",
        submitted_by=submitted_by,
        submitted_by_name=submitted_by_name,
    )

    note = f"คืนเงินเบิก #{int(source_short_code)} EXR{int(return_short_code)}"[:100]
    try:
        created = client.create_payment(
            payment_type="cash",
            amount=floored,
            note=note,
            ref_no_1=bill_number,
            ref_no_2=attempt_id,
        )
    except Exception as exc:
        repos.update_payment_attempt(
            engine,
            attempt_id,
            status="failed",
            error_message=str(exc)[:500],
        )
        raise ExpenseCashReturnTigerError(
            str(exc), code="tiger_create_failed"
        ) from exc

    tiger_payment_id = created.get("id") or created.get("paymentId")
    tiger_payment_no = created.get("paymentNo") or created.get("payment_no")
    raw_status = str(created.get("status") or "pending")
    status = (
        "pending"
        if raw_status.lower() in ("pending", "paying", "changing")
        else raw_status.lower()
    )
    updated = repos.update_payment_attempt(
        engine,
        attempt_id,
        status=status,
        raw_status=raw_status,
        tiger_payment_id=int(tiger_payment_id) if tiger_payment_id is not None else None,
        tiger_payment_no=str(tiger_payment_no) if tiger_payment_no else None,
        raw_create_response=created,
    )
    return updated or attempt
