from __future__ import annotations

import logging
import threading
import time
import uuid
from decimal import Decimal, ROUND_CEILING, InvalidOperation
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.engine import Engine

from src.companion.bills import get_open_bill
from src.tiger_pay import voucher_repos
from src.tiger_pay.voucher_api import (
    TigerVoucherApiClient,
    TigerVoucherApiError,
    _looks_like_voucher_num,
    extract_voucher_display,
    extract_voucher_num,
    get_voucher_api_client,
    normalize_voucher_status,
)
from src.tiger_pay.qr import render_qr_image_data_uri
from src.tiger_pay.submitter import normalize_submitter, submitter_payload


logger = logging.getLogger("kcw.tiger_pay.voucher_service")

TIGER_REF_NO2_MAX_LEN = 20


class VoucherServiceError(Exception):
    def __init__(
        self,
        message: str,
        *,
        code: str = "voucher_error",
        details: dict[str, Any] | None = None,
    ) -> None:
        self.message = message
        self.code = code
        self.details = details or {}
        super().__init__(message)


def tiger_voucher_create_amount(amount: Decimal | float | int | str) -> int:
    """Whole-baht amount sent to Tiger voucher create.

    Cashboxes cannot dispense satang. Round **up** so the customer is not
    shorted (``460.10`` → ``461``; whole baht stays unchanged).
    """
    try:
        value = Decimal(str(amount))
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise VoucherServiceError(
            "Invalid voucher amount",
            code="invalid_voucher_amount",
            details={"amount": str(amount)},
        ) from exc
    if not value.is_finite() or value <= 0:
        raise VoucherServiceError(
            "Voucher amount must be positive",
            code="invalid_voucher_amount",
            details={"amount": str(amount)},
        )
    ceiled = int(value.to_integral_value(rounding=ROUND_CEILING))
    if ceiled <= 0:
        raise VoucherServiceError(
            "Voucher amount must be at least 1 baht after rounding up",
            code="invalid_voucher_amount",
            details={"amount": str(amount), "ceiled": ceiled},
        )
    return ceiled


def new_voucher_attempt_id() -> str:
    return uuid.uuid4().hex[:TIGER_REF_NO2_MAX_LEN]


def _public_attempt(attempt: dict[str, Any]) -> dict[str, Any]:
    return dict(attempt)


def companion_voucher_from_attempt(attempt: dict[str, Any] | None) -> dict[str, Any] | None:
    if not attempt:
        return None
    display = extract_voucher_display(attempt.get("raw_create_response") or {})
    show = extract_voucher_display(attempt.get("raw_last_show") or {})
    # Evaluate each candidate with _looks_like_voucher_num — "false" is truthy in Python.
    voucher_num = (
        _looks_like_voucher_num(attempt.get("voucher_num"))
        or _looks_like_voucher_num(show.get("voucher_num"))
        or _looks_like_voucher_num(display.get("voucher_num"))
        or extract_voucher_num(attempt.get("raw_create_response") or {})
        or extract_voucher_num(attempt.get("raw_last_show") or {})
    )
    code = (
        _looks_like_voucher_num(show.get("code"))
        or _looks_like_voucher_num(display.get("code"))
        or voucher_num
    )
    qr_image = show.get("qr_image") or display.get("qr_image")
    qr_raw = (
        _looks_like_voucher_num(show.get("qr_raw"))
        or _looks_like_voucher_num(display.get("qr_raw"))
        or voucher_num
    )
    # Tiger cloud create/show do not return a QR image — render one from the code
    # so Companion can show both a scannable QR and the numeric code.
    if not qr_image and voucher_num:
        try:
            qr_image = render_qr_image_data_uri(str(voucher_num))
        except Exception:
            logger.exception("Failed rendering voucher QR for %s", voucher_num)
            qr_image = None
    return {
        "voucher_num": voucher_num,
        "code": code,
        "qr_image": qr_image,
        "qr_raw": qr_raw,
        "status": attempt.get("status"),
        "raw_status": attempt.get("raw_status"),
    }


def _voucher_polled_recently(
    attempt: dict[str, Any],
    *,
    max_age_seconds: float = 8.0,
) -> bool:
    """True when last_polled_at is within max_age (skip redundant cloud show)."""
    raw = attempt.get("last_polled_at")
    if raw is None:
        return False
    try:
        if hasattr(raw, "timestamp"):
            polled_ts = float(raw.timestamp())
        else:
            text = str(raw).strip().replace("Z", "+00:00")
            from datetime import datetime

            polled_ts = datetime.fromisoformat(text).timestamp()
    except Exception:
        return False
    return (time.time() - polled_ts) < max_age_seconds


def get_voucher_attempt_detail(engine: Engine, attempt_id: str) -> dict[str, Any]:
    attempt = voucher_repos.get_voucher_attempt(engine, attempt_id)
    if not attempt:
        raise VoucherServiceError("Voucher attempt not found", code="not_found")
    if voucher_repos.is_voucher_active_status(str(attempt.get("status"))):
        # Companion polls timeline every ~1.5s; Tiger cloud show is multi-second.
        # Reuse a recent poll (from list refresh or a prior detail) instead.
        if not _voucher_polled_recently(attempt):
            attempt = refresh_voucher_attempt(engine, attempt_id) or attempt
    events = voucher_repos.list_voucher_events(engine, attempt_id)
    return {
        "attempt": _public_attempt(attempt),
        "events": events,
        "voucher": companion_voucher_from_attempt(attempt),
    }


def create_voucher_for_bill(
    engine: Engine,
    pos_bill_id: str,
    *,
    voucher_api: TigerVoucherApiClient | None = None,
    submitted_by: str | None = None,
    submitted_by_name: str | None = None,
) -> dict[str, Any]:
    bill = get_open_bill(pos_bill_id)
    if bill is None:
        raise VoucherServiceError("POS bill not found", code="bill_not_found")
    if bill.canceled:
        raise VoucherServiceError(
            "บิลนี้ถูกยกเลิกใน PARTS9 แล้ว ห้ามสร้าง voucher",
            code="bill_canceled",
        )
    if bill.kind != "payout":
        raise VoucherServiceError(
            "Only cash-return bills can create vouchers",
            code="not_payout_bill",
        )

    submitted_by, submitted_by_name = normalize_submitter(
        line_user_id=submitted_by,
        display_name=submitted_by_name,
    )
    submitter = submitter_payload(
        submitted_by=submitted_by,
        submitted_by_name=submitted_by_name,
    )

    existing = voucher_repos.get_active_voucher_for_bill(engine, pos_bill_id)
    if existing:
        raise VoucherServiceError(
            "Bill already has an active voucher attempt",
            code="active_attempt_exists",
        )

    completed = voucher_repos.get_used_voucher_for_bill(engine, pos_bill_id)
    if completed:
        raise VoucherServiceError(
            "Bill already has a completed voucher",
            code="voucher_already_completed",
        )

    amount_value = tiger_voucher_create_amount(bill.amount)
    attempt_id = new_voucher_attempt_id()
    try:
        attempt = voucher_repos.create_voucher_attempt(
            engine,
            attempt_id=attempt_id,
            pos_bill_id=bill.id,
            pos_bill_number=bill.bill_number,
            amount=amount_value,
            status="creating",
            raw_status="creating",
            ref_num=bill.bill_number,
            submitted_by=submitted_by,
            submitted_by_name=submitted_by_name,
        )
    except IntegrityError as exc:
        if voucher_repos.get_used_voucher_for_bill(engine, pos_bill_id):
            raise VoucherServiceError(
                "Bill already has a completed voucher",
                code="voucher_already_completed",
            ) from exc
        raise VoucherServiceError(
            "Bill already has an active voucher attempt",
            code="active_attempt_exists",
        ) from exc

    voucher_repos.insert_voucher_event(
        engine,
        voucher_attempt_id=attempt_id,
        source="api",
        status="creating",
        payload={
            "action": "voucher_created",
            "pos_bill_id": bill.id,
            "pos_amount": str(bill.amount),
            "tiger_amount": amount_value,
            **submitter,
        },
        event_key=f"api:created:{attempt_id}",
    )

    client = voucher_api or get_voucher_api_client()
    try:
        create_result = client.create_voucher(
            amount=amount_value,
            ref_num=bill.bill_number,
            note=f"CN bill {bill.bill_number}",
            category="CN",
        )
    except TigerVoucherApiError as exc:
        voucher_repos.update_voucher_attempt(
            engine,
            attempt_id,
            status="failed",
            raw_status="failed",
            error_message=exc.message,
            raw_create_response={
                "error": exc.message,
                "status_code": exc.status_code,
                "payload": exc.payload,
            },
        )
        voucher_repos.insert_voucher_event(
            engine,
            voucher_attempt_id=attempt_id,
            source="api",
            status="failed",
            payload={
                "action": "create_failed",
                "error": exc.message,
                "status_code": exc.status_code,
                "payload": exc.payload,
            },
            event_key=f"api:create_failed:{attempt_id}",
        )
        raise VoucherServiceError(
            f"Tiger create voucher failed: {exc.message}",
            code="tiger_create_failed",
            details={"status_code": exc.status_code, "tiger": exc.payload},
        ) from exc

    raw = create_result.get("raw") or create_result
    voucher_num = extract_voucher_num(raw)
    display = extract_voucher_display(raw)
    raw_status = str(display.get("raw_status") or "pending")
    status = normalize_voucher_status(raw_status)
    if status == "unknown":
        status = "pending"

    updated = voucher_repos.update_voucher_attempt(
        engine,
        attempt_id,
        status=status,
        raw_status=raw_status,
        voucher_num=voucher_num,
        ref_num=bill.bill_number,
        raw_create_response=raw if isinstance(raw, dict) else {"raw": raw},
        clear_error=True,
    )
    voucher_repos.insert_voucher_event(
        engine,
        voucher_attempt_id=attempt_id,
        source="api",
        status=status,
        payload={
            "action": "api_response_received",
            "create_response": raw,
            "voucher_num": voucher_num,
        },
        event_key=f"api:create_response:{attempt_id}:{voucher_num or raw_status}",
    )

    stored = updated or attempt
    return {
        "attempt": _public_attempt(stored),
        "create_response": create_result,
        "voucher": companion_voucher_from_attempt(stored),
    }


def refresh_voucher_attempt(
    engine: Engine,
    attempt_id: str,
    *,
    voucher_api: TigerVoucherApiClient | None = None,
) -> dict[str, Any] | None:
    attempt = voucher_repos.get_voucher_attempt(engine, attempt_id)
    if not attempt:
        return None
    if not voucher_repos.is_voucher_active_status(str(attempt.get("status"))):
        return attempt

    voucher_num = attempt.get("voucher_num")
    if not _looks_like_voucher_num(voucher_num):
        # Recover from older create payloads that stored success:"true"/false.
        recovered = extract_voucher_num(attempt.get("raw_create_response") or {})
        if recovered:
            voucher_repos.update_voucher_attempt(
                engine,
                attempt_id,
                voucher_num=recovered,
            )
            voucher_num = recovered
        else:
            return attempt

    client = voucher_api or get_voucher_api_client()
    try:
        show_result = client.show_voucher(str(voucher_num))
    except TigerVoucherApiError as exc:
        logger.warning(
            "voucher show failed attempt_id=%s voucher_num=%s error=%s",
            attempt_id,
            voucher_num,
            exc.message,
        )
        voucher_repos.update_voucher_attempt(
            engine,
            attempt_id,
            touch_last_polled=True,
            error_message=exc.message,
        )
        return voucher_repos.get_voucher_attempt(engine, attempt_id)

    raw = show_result.get("raw") or show_result
    display = extract_voucher_display(raw)
    raw_status = str(display.get("raw_status") or attempt.get("raw_status") or "pending")
    status = normalize_voucher_status(raw_status)
    if status == "unknown":
        status = "pending"

    next_num = display.get("voucher_num") or voucher_num
    if not _looks_like_voucher_num(next_num):
        next_num = voucher_num

    updated = voucher_repos.update_voucher_attempt(
        engine,
        attempt_id,
        status=status,
        raw_status=raw_status,
        voucher_num=next_num,
        raw_last_show=raw if isinstance(raw, dict) else {"raw": raw},
        touch_last_polled=True,
        clear_error=True,
    )
    if status != str(attempt.get("status")):
        voucher_repos.insert_voucher_event(
            engine,
            voucher_attempt_id=attempt_id,
            source="polling",
            status=status,
            payload={"action": "show_polled", "show_response": raw},
            event_key=f"poll:show:{attempt_id}:{status}:{raw_status}",
        )
    if status == "used":
        try:
            from src.expense_cash import repos as expense_cash_repos

            expense_cash_repos.mark_paid_by_voucher_attempt(engine, attempt_id)
        except Exception:
            logger.exception(
                "Failed marking expense_cash_request paid for voucher %s",
                attempt_id,
            )
    return updated or attempt


# Tiger voucher cloud show/login is often multi-second; keep list/poll paths
# from stacking overlapping refreshes (UI polls when anything is active).
_VOUCHER_REFRESH_MIN_INTERVAL_SECONDS = 15.0
_refresh_lock = threading.Lock()
_last_refresh_mono = 0.0
_refresh_in_progress = False
# Shared across uvicorn workers so concurrent tills don't each login+show.
_CROSS_PROCESS_GATE_PATH = "/tmp/kcw-tiger-voucher-refresh.gate"


def reset_voucher_refresh_gate_for_tests() -> None:
    global _last_refresh_mono, _refresh_in_progress
    with _refresh_lock:
        _last_refresh_mono = 0.0
        _refresh_in_progress = False
    try:
        import os

        os.unlink(_CROSS_PROCESS_GATE_PATH)
    except FileNotFoundError:
        pass
    except OSError:
        logger.debug("Could not clear voucher refresh gate file", exc_info=True)


def _try_acquire_cross_process_gate(interval: float) -> object | None:
    """Non-blocking flock + mtime throttle shared by all workers.

    Returns an open file object holding LOCK_EX, or None if another worker
    owns the refresh / interval has not elapsed.
    """
    import fcntl
    import os

    try:
        fd = open(_CROSS_PROCESS_GATE_PATH, "a+", encoding="utf-8")
    except OSError:
        logger.debug("voucher refresh gate file unavailable", exc_info=True)
        return object()  # sentinel: proceed with in-process gate only

    try:
        fcntl.flock(fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        fd.close()
        return None
    except OSError:
        fd.close()
        return object()

    try:
        fd.seek(0)
        raw = (fd.read() or "").strip()
        last = float(raw) if raw else 0.0
    except ValueError:
        last = 0.0
    now = time.time()
    if interval > 0 and last > 0 and (now - last) < interval:
        try:
            fcntl.flock(fd.fileno(), fcntl.LOCK_UN)
        finally:
            fd.close()
        return None
    try:
        fd.seek(0)
        fd.truncate()
        fd.write(f"{now:.3f}\n")
        fd.flush()
        os.fsync(fd.fileno())
    except OSError:
        logger.debug("voucher refresh gate write failed", exc_info=True)
    return fd


def _release_cross_process_gate(handle: object | None) -> None:
    if handle is None or type(handle) is object:
        return
    import fcntl

    fd = handle  # open file
    try:
        fcntl.flock(fd.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass
    try:
        fd.close()
    except OSError:
        pass


def schedule_refresh_active_vouchers(engine: Engine) -> None:
    """Kick off a throttled voucher show-poll without blocking the caller."""

    def _run() -> None:
        try:
            refresh_active_vouchers(engine)
        except Exception:
            logger.exception("Background active-voucher refresh failed")

    threading.Thread(
        target=_run,
        daemon=True,
        name="tiger-voucher-refresh",
    ).start()


def refresh_active_vouchers(
    engine: Engine,
    *,
    min_interval_seconds: float | None = None,
) -> None:
    """Show-poll active CN vouchers, at most once per interval across callers.

    Overlapping calls are skipped while a refresh is already running so slow
    Tiger cloud responses cannot pile up behind companion bill polling.
    """
    global _last_refresh_mono, _refresh_in_progress
    interval = (
        _VOUCHER_REFRESH_MIN_INTERVAL_SECONDS
        if min_interval_seconds is None
        else float(min_interval_seconds)
    )
    cross_handle: object | None = None
    with _refresh_lock:
        now = time.monotonic()
        if _refresh_in_progress:
            return
        if interval > 0 and (now - _last_refresh_mono) < interval:
            return
        cross_handle = _try_acquire_cross_process_gate(interval)
        if cross_handle is None:
            return
        _refresh_in_progress = True
        _last_refresh_mono = now
    try:
        attempts = voucher_repos.list_active_voucher_attempts(engine)
        # Reuse one HTTP client/token for the whole batch (login alone can be seconds).
        client = get_voucher_api_client()
        for attempt in attempts:
            try:
                refresh_voucher_attempt(
                    engine,
                    str(attempt["id"]),
                    voucher_api=client,
                )
            except Exception:
                logger.exception(
                    "Failed refreshing voucher attempt %s", attempt.get("id")
                )
    finally:
        _release_cross_process_gate(cross_handle)
        with _refresh_lock:
            _refresh_in_progress = False


def cancel_voucher_attempt(
    engine: Engine,
    attempt_id: str,
    *,
    voucher_api: TigerVoucherApiClient | None = None,
    submitted_by: str | None = None,
    submitted_by_name: str | None = None,
) -> dict[str, Any]:
    attempt = voucher_repos.get_voucher_attempt(engine, attempt_id)
    if not attempt:
        raise VoucherServiceError("Voucher attempt not found", code="not_found")
    if not voucher_repos.is_voucher_active_status(str(attempt.get("status"))):
        raise VoucherServiceError("Voucher attempt is not active", code="not_active")

    voucher_num = attempt.get("voucher_num")
    if not _looks_like_voucher_num(voucher_num):
        voucher_num = extract_voucher_num(attempt.get("raw_create_response") or {})
    if not _looks_like_voucher_num(voucher_num):
        raise VoucherServiceError(
            "Voucher number is missing; cannot cancel yet",
            code="missing_voucher_num",
        )

    actor_by, actor_name = normalize_submitter(
        line_user_id=submitted_by,
        display_name=submitted_by_name,
    )
    actor = submitter_payload(
        submitted_by=actor_by,
        submitted_by_name=actor_name,
    )

    voucher_repos.insert_voucher_event(
        engine,
        voucher_attempt_id=attempt_id,
        source="api",
        status="pending",
        payload={"action": "cancellation_requested", **actor},
        event_key=f"api:cancel_requested:{attempt_id}",
    )

    client = voucher_api or get_voucher_api_client()
    try:
        cancel_result = client.cancel_voucher(str(voucher_num))
    except TigerVoucherApiError as exc:
        voucher_repos.update_voucher_attempt(
            engine,
            attempt_id,
            error_message=exc.message,
        )
        voucher_repos.insert_voucher_event(
            engine,
            voucher_attempt_id=attempt_id,
            source="api",
            status="failed",
            payload={
                "action": "cancel_api_failed",
                "error": exc.message,
                "status_code": exc.status_code,
                "payload": exc.payload,
            },
            event_key=f"api:cancel_failed:{attempt_id}",
        )
        raise VoucherServiceError(
            f"Tiger cancel voucher failed: {exc.message}",
            code="tiger_cancel_failed",
            details={"status_code": exc.status_code, "tiger": exc.payload},
        ) from exc

    raw = cancel_result.get("raw") or cancel_result
    show_raw: Any = raw
    show_status = "cancelled"
    try:
        show_result = client.show_voucher(str(voucher_num))
        show_raw = show_result.get("raw") or show_result
        display = extract_voucher_display(show_raw)
        show_status = normalize_voucher_status(display.get("raw_status"))
        if show_status == "unknown":
            show_status = "cancelled"
    except TigerVoucherApiError as exc:
        logger.warning(
            "voucher cancel show failed attempt_id=%s voucher_num=%s error=%s",
            attempt_id,
            voucher_num,
            exc.message,
        )
        voucher_repos.update_voucher_attempt(
            engine,
            attempt_id,
            error_message=exc.message,
            raw_last_show=raw if isinstance(raw, dict) else {"raw": raw},
        )
        voucher_repos.insert_voucher_event(
            engine,
            voucher_attempt_id=attempt_id,
            source="api",
            status=str(attempt.get("status") or "pending"),
            payload={
                "action": "cancel_unconfirmed",
                "cancel_response": raw,
                "error": exc.message,
            },
            event_key=f"api:cancel_unconfirmed:{attempt_id}",
        )
        raise VoucherServiceError(
            "Tiger cancel returned but voucher show failed; not marking cancelled",
            code="tiger_cancel_unconfirmed",
            details={"status_code": exc.status_code, "tiger": exc.payload},
        ) from exc

    if show_status == "used":
        updated = voucher_repos.update_voucher_attempt(
            engine,
            attempt_id,
            status="used",
            raw_status="used",
            raw_last_show=show_raw if isinstance(show_raw, dict) else {"raw": show_raw},
            clear_error=True,
        )
        voucher_repos.insert_voucher_event(
            engine,
            voucher_attempt_id=attempt_id,
            source="api",
            status="used",
            payload={"action": "cancel_show_used", "show_response": show_raw},
            event_key=f"api:cancel_show_used:{attempt_id}",
        )
        return {
            "attempt": _public_attempt(updated or attempt),
            "cancel_response": cancel_result,
            "voucher": companion_voucher_from_attempt(updated or attempt),
        }

    if show_status not in {"cancelled", "expired", "failed"}:
        voucher_repos.update_voucher_attempt(
            engine,
            attempt_id,
            error_message="Tiger cancel did not confirm cancelled status",
            raw_last_show=show_raw if isinstance(show_raw, dict) else {"raw": show_raw},
        )
        voucher_repos.insert_voucher_event(
            engine,
            voucher_attempt_id=attempt_id,
            source="api",
            status=str(attempt.get("status") or "pending"),
            payload={
                "action": "cancel_unconfirmed",
                "cancel_response": raw,
                "show_response": show_raw,
                "show_status": show_status,
            },
            event_key=f"api:cancel_unconfirmed:{attempt_id}",
        )
        raise VoucherServiceError(
            "Tiger cancel did not confirm cancelled status",
            code="tiger_cancel_unconfirmed",
            details={"show_status": show_status},
        )

    updated = voucher_repos.update_voucher_attempt(
        engine,
        attempt_id,
        status="cancelled",
        raw_status="cancelled",
        raw_last_show=show_raw if isinstance(show_raw, dict) else {"raw": show_raw},
        clear_error=True,
    )
    voucher_repos.insert_voucher_event(
        engine,
        voucher_attempt_id=attempt_id,
        source="api",
        status="cancelled",
        payload={"action": "cancel_api_response", "cancel_response": raw},
        event_key=f"api:cancel_response:{attempt_id}",
    )
    return {
        "attempt": _public_attempt(updated or attempt),
        "cancel_response": cancel_result,
        "voucher": companion_voucher_from_attempt(updated or attempt),
    }
