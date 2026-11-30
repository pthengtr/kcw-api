"""Business logic for คืนเงินเบิก (return unused cash advance via Tiger)."""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy.engine import Engine

from src.expense_cash import copy, notify, repos, return_repos
from src.expense_cash.approvers import is_cash_approver
from src.expense_cash.return_tiger import (
    ExpenseCashReturnTigerError,
    open_api_configured,
    start_expense_cash_return_cash_attempt,
)
from src.expense_cash.service import ExpenseCashError, parse_amount

logger = logging.getLogger("kcw.expense_cash.return")

_MISSING_RETURN_TABLE_MSG = (
    "ระบบคืนเงินเบิกยังไม่พร้อมใช้งานชั่วคราว "
    "(ตารางคืนเงินยังไม่ได้สร้าง) — แจ้งแอดมินให้รัน migration"
)


def _raise_if_missing_return_table(exc: Exception) -> None:
    """Map undeployed expense_cash_return to ExpenseCashError (not generic ROUTE ERROR)."""
    detail = str(exc).lower()
    if "expense_cash_return" in detail and (
        "does not exist" in detail
        or "undefinedtable" in detail
        or "42p01" in detail
    ):
        raise ExpenseCashError(
            _MISSING_RETURN_TABLE_MSG,
            code="db_unavailable",
        ) from exc


def can_return_request(
    request_row: dict[str, Any],
    *,
    line_user_id: str | None,
    access: dict[str, Any] | None,
) -> bool:
    """Requester of the paid advance, or a cash approver."""
    uid = (line_user_id or "").strip()
    if not uid:
        return False
    if is_cash_approver(access):
        return True
    return str(request_row.get("requester_line_user_id") or "").strip() == uid


def prepare_return_preview(
    engine: Engine,
    *,
    short_code: int,
    line_user_id: str,
    access: dict[str, Any] | None,
) -> dict[str, Any]:
    """Validate paid request + permission; return request + remaining."""
    row = repos.get_by_short_code(engine, int(short_code))
    if not row:
        raise ExpenseCashError("not found", code="not_found")
    if str(row.get("status") or "") != return_repos.RETURNABLE_REQUEST_STATUS:
        raise ExpenseCashError(
            f"status {row.get('status')}",
            code="bad_state",
        )
    if not can_return_request(row, line_user_id=line_user_id, access=access):
        raise ExpenseCashError("no permission", code="no_permission")
    try:
        remaining = return_repos.remaining_returnable(engine, row)
    except Exception as exc:
        _raise_if_missing_return_table(exc)
        raise
    if remaining <= 0:
        raise ExpenseCashError("nothing left to return", code="fully_returned")
    return {"request": row, "remaining": remaining}


def create_pending_return(
    engine: Engine,
    *,
    source_request_id: str,
    amount: int,
    line_user_id: str,
    display_name: str | None,
    access: dict[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any], int]:
    """Create pending return after amount validation. Returns (return, request, remaining_after)."""
    request = repos.get_by_id(engine, source_request_id)
    if not request:
        raise ExpenseCashError("not found", code="not_found")
    if str(request.get("status") or "") != return_repos.RETURNABLE_REQUEST_STATUS:
        raise ExpenseCashError(
            f"status {request.get('status')}",
            code="bad_state",
        )
    if not can_return_request(
        request, line_user_id=line_user_id, access=access
    ):
        raise ExpenseCashError("no permission", code="no_permission")
    try:
        remaining = return_repos.remaining_returnable(engine, request)
    except Exception as exc:
        _raise_if_missing_return_table(exc)
        raise
    if amount <= 0:
        raise ExpenseCashError("invalid amount", code="invalid_amount")
    if amount > remaining:
        raise ExpenseCashError(
            f"max {remaining}",
            code="over_return",
        )
    try:
        ret = return_repos.create_return(
            engine,
            source_request_id=str(request["id"]),
            amount=amount,
            returner_line_user_id=line_user_id,
            returner_name=display_name,
        )
        left_after = return_repos.remaining_returnable(engine, request)
    except ExpenseCashError:
        raise
    except Exception as exc:
        _raise_if_missing_return_table(exc)
        raise
    return ret, request, left_after


def send_return_to_tiger(
    engine: Engine,
    *,
    return_id: str,
    line_user_id: str,
    display_name: str | None,
    access: dict[str, Any] | None,
) -> dict[str, Any]:
    """Send pending return to Tiger cashbox. Idempotent for same return."""
    ret = return_repos.get_by_id(engine, return_id)
    if not ret:
        raise ExpenseCashError("not found", code="not_found")
    request = repos.get_by_id(engine, str(ret["source_request_id"]))
    if not request:
        raise ExpenseCashError("not found", code="not_found")
    if not can_return_request(
        request, line_user_id=line_user_id, access=access
    ):
        # Allow the original returner to finish even if not requester/approver
        # when they created the pending row.
        if str(ret.get("returner_line_user_id") or "") != (line_user_id or "").strip():
            raise ExpenseCashError("no permission", code="no_permission")

    if str(ret.get("status") or "") == "returned":
        raise ExpenseCashError("already returned", code="already_returned")

    amount = int(float(ret.get("amount") or 0))
    try:
        claimed = return_repos.claim_return_for_send(
            engine,
            return_id,
            source_request_id=str(ret["source_request_id"]),
            amount=amount,
        )
    except ValueError as exc:
        code = str(exc)
        raise ExpenseCashError(code, code=code) from exc

    if str(claimed.get("status") or "") == "awaiting_tiger":
        pid = claimed.get("payment_attempt_id")
        return {
            "return": claimed,
            "request": request,
            "attempt": {"id": pid} if pid else {},
            "already_sent": True,
            "queued": not bool(pid),
        }

    # Railway LINE has no LAN Open API — queue for HQ tiger-pay poller.
    if not open_api_configured():
        queued = return_repos.mark_send_queued(engine, str(ret["id"]))
        return {
            "return": queued or claimed,
            "request": request,
            "attempt": {},
            "already_sent": False,
            "queued": True,
        }

    try:
        attempt = start_expense_cash_return_cash_attempt(
            engine,
            return_id=str(ret["id"]),
            return_short_code=int(ret["short_code"]),
            source_short_code=int(request["short_code"]),
            amount=amount,
            submitted_by=line_user_id,
            submitted_by_name=display_name,
        )
    except ExpenseCashReturnTigerError as exc:
        if exc.code == "tiger_busy":
            # Leave pending so staff can tap the button again when free.
            raise ExpenseCashError(exc.message, code="tiger_busy") from exc
        if exc.code == "already_completed":
            raise ExpenseCashError(exc.message, code="already_completed") from exc
        if exc.code == "active_attempt":
            raise ExpenseCashError(exc.message, code="active_attempt") from exc
        # Missing Open API on this host → queue for HQ (do not burn the return).
        if "TIGER_PAY_CLIENT_ID is not configured" in (exc.message or "") or (
            "TIGER_PAY_API_HOST is not configured" in (exc.message or "")
        ):
            queued = return_repos.mark_send_queued(engine, str(ret["id"]))
            return {
                "return": queued or claimed,
                "request": request,
                "attempt": {},
                "already_sent": False,
                "queued": True,
            }
        return_repos.mark_pending_failed(engine, str(ret["id"]))
        raise ExpenseCashError(exc.message, code=exc.code) from exc

    attempt_id = str(attempt.get("id") or "")
    attached = return_repos.attach_payment_attempt(
        engine, str(ret["id"]), payment_attempt_id=attempt_id
    )
    if not attached:
        # Race: another worker attached; re-read.
        attached = return_repos.get_by_id(engine, return_id)
    return {
        "return": attached or ret,
        "request": request,
        "attempt": attempt,
        "already_sent": False,
        "queued": False,
    }


def process_queued_tiger_sends(engine: Engine, *, limit: int = 20) -> int:
    """HQ poller: create Open API cash-in for returns queued by Railway LINE."""
    if not open_api_configured():
        return 0
    queued = return_repos.list_queued_for_tiger_send(engine, limit=limit)
    sent = 0
    for row in queued:
        request = repos.get_by_id(engine, str(row["source_request_id"]))
        if not request:
            return_repos.mark_queued_failed(engine, str(row["id"]))
            continue
        amount = int(float(row.get("amount") or 0))
        try:
            attempt = start_expense_cash_return_cash_attempt(
                engine,
                return_id=str(row["id"]),
                return_short_code=int(row["short_code"]),
                source_short_code=int(request["short_code"]),
                amount=amount,
                submitted_by=str(row.get("returner_line_user_id") or "") or None,
                submitted_by_name=str(row.get("returner_name") or "") or None,
            )
        except ExpenseCashReturnTigerError as exc:
            if exc.code == "tiger_busy":
                logger.info(
                    "expense cash return %s waiting; Tiger busy",
                    row.get("short_code"),
                )
                continue
            if exc.code in {"already_completed", "active_attempt"}:
                logger.warning(
                    "expense cash return %s tiger state=%s",
                    row.get("short_code"),
                    exc.code,
                )
                continue
            logger.exception(
                "expense cash return %s Open API send failed: %s",
                row.get("short_code"),
                exc.message,
            )
            return_repos.mark_queued_failed(engine, str(row["id"]))
            uid = str(row.get("returner_line_user_id") or "")
            if uid:
                notify.notify_requester_text(
                    uid,
                    copy.return_tiger_failed(err=exc.message),
                )
            continue
        attempt_id = str(attempt.get("id") or "")
        if not attempt_id:
            return_repos.mark_queued_failed(engine, str(row["id"]))
            continue
        return_repos.attach_payment_attempt(
            engine, str(row["id"]), payment_attempt_id=attempt_id
        )
        sent += 1
    return sent


def finalize_return_from_tiger_success(
    attempt: dict[str, Any],
) -> dict[str, Any] | None:
    """Mark return returned + push LINE success. Idempotent."""
    from src.db import get_engine

    attempt_id = str(attempt.get("id") or "")
    if not attempt_id:
        return None
    engine = get_engine()
    tiger_payment_id = attempt.get("tiger_payment_id")
    try:
        tiger_payment_id_int = (
            int(tiger_payment_id) if tiger_payment_id is not None else None
        )
    except (TypeError, ValueError):
        tiger_payment_id_int = None
    row = return_repos.mark_returned_by_payment_attempt(
        engine,
        attempt_id,
        tiger_payment_id=tiger_payment_id_int,
        tiger_payment_no=(
            str(attempt.get("tiger_payment_no"))
            if attempt.get("tiger_payment_no")
            else None
        ),
    )
    if not row:
        return None
    request = repos.get_by_id(engine, str(row["source_request_id"]))
    source_short = int(request["short_code"]) if request else 0
    amount = int(float(row.get("amount") or 0))
    uid = str(row.get("returner_line_user_id") or "")
    if uid:
        notify.notify_requester_text(
            uid,
            copy.return_success(
                source_short_code=source_short,
                amount=amount,
            ),
        )
    return row


def release_return_from_tiger_terminal(
    attempt: dict[str, Any],
    *,
    status: str,
) -> dict[str, Any] | None:
    """On Tiger cancel/fail, release reserved return amount."""
    from src.db import get_engine

    attempt_id = str(attempt.get("id") or "")
    if not attempt_id:
        return None
    if status not in {"cancelled", "failed"}:
        return None
    engine = get_engine()
    return return_repos.mark_failed_or_cancelled(
        engine, attempt_id, status=status
    )


def parse_return_amount(text: str) -> int | None:
    return parse_amount(text)
