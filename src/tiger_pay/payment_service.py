from __future__ import annotations

import logging
import threading
import uuid
from datetime import datetime, timezone
from decimal import Decimal, ROUND_FLOOR, InvalidOperation
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.engine import Engine

from src.companion.bill_mapping import BANGKOK_TZ
from src.companion.bills import (
    get_open_bill,
    list_canceled_bill_ids,
    list_cn_bills,
    list_open_bills,
)
from src.tiger_pay import bill_lock, cloud_qr_repos, external_transfer_repos, repos, tr_transfer_qr_repos
from src.tiger_pay import voucher_repos
from src.tiger_pay.cloud_qr_service import (
    CLOUD_QR_PAYMENT_TYPE,
    CloudQrServiceError,
    cancel_cloud_qr_payment,
    companion_qr_from_cloud_row,
    get_cloud_qr_detail,
    send_cloud_qr_for_bill,
)
from src.tiger_pay.config import get_tiger_pay_settings, parse_payment_id_epoch
from src.tiger_pay.external_transfer_service import (
    EXTERNAL_TRANSFER_PAYMENT_TYPE,
    EXTERNAL_TRANSFER_STATUS_RECORDED,
    public_external_transfer,
)
from src.tiger_pay.open_api import TigerPayOpenApiClient, TigerPayOpenApiError, get_open_api_client
from src.tiger_pay.payload import omit_qr_images
from src.tiger_pay.qr import (
    companion_qr_from_attempt,
    dynamic_qr_is_paid,
    extract_companion_qr,
    has_displayable_qr,
    merge_qr_payload_into_payment,
    paid_qr_settled,
    payment_type_from_attempt,
    should_confirm_qr_payment,
)
from src.tiger_pay.status import can_replace_status, is_active_status, normalize_status
from src.tiger_pay.submitter import normalize_submitter, submitter_payload
from src.tiger_pay.voucher_repos import is_voucher_active_status
from src.tiger_pay.voucher_service import (
    companion_voucher_from_attempt,
    schedule_refresh_active_vouchers,
)

logger = logging.getLogger("kcw.tiger_pay.payment_service")

# Tiger Open API: RefNo2 max length is 20.
TIGER_REF_NO2_MAX_LEN = 20
ALLOWED_PAYMENT_TYPES = frozenset({"cash", "qr", CLOUD_QR_PAYMENT_TYPE})


def new_payment_attempt_id() -> str:
    """Generate an internal attempt id that fits Tiger RefNo2 (<=20)."""
    return uuid.uuid4().hex[:TIGER_REF_NO2_MAX_LEN]


def tiger_create_amount(
    amount: Decimal | float | int | str,
    *,
    payment_type: str,
) -> int | float:
    """Amount sent to Tiger create-payment.

    Cash Open API rejects fractional baht (``value.amount`` 400). Floor cash
    to a whole baht; keep QR decimals when present.
    """
    value = Decimal(str(amount))
    if payment_type == "cash":
        floored = int(value.to_integral_value(rounding=ROUND_FLOOR))
        if floored <= 0:
            raise PaymentServiceError(
                "Cash amount must be at least 1 baht after rounding down",
                code="invalid_cash_amount",
                details={"amount": str(amount), "floored": floored},
            )
        return floored
    amount_value: float | int = float(value)
    if float(amount_value).is_integer():
        return int(amount_value)
    return amount_value


def tiger_amount_compatible(attempt: dict[str, Any], payment: dict[str, Any]) -> bool:
    """True when a Tiger success may be applied to this attempt.

    Cash satang is floored on create (vendor limit, accepted). QR must match
    the POS amount to 2 decimals. Missing amounts skip the check.
    """
    raw_tiger = payment.get("amount")
    raw_pos = attempt.get("amount")
    if raw_tiger is None or raw_tiger == "" or raw_pos is None or raw_pos == "":
        return True
    try:
        tiger = Decimal(str(raw_tiger))
        pos = Decimal(str(raw_pos))
    except (InvalidOperation, TypeError, ValueError):
        return True

    pay_type = str(
        payment.get("type") or payment.get("payment_type") or payment_type_from_attempt(attempt) or "cash"
    ).strip().lower()
    if pay_type in {"qr", "promptpay"}:
        quantum = Decimal("0.01")
        return tiger.quantize(quantum) == pos.quantize(quantum)

    floored = pos.to_integral_value(rounding=ROUND_FLOOR)
    return tiger == floored or tiger == pos


class PaymentServiceError(Exception):
    def __init__(
        self,
        message: str,
        *,
        code: str = "payment_error",
        details: dict[str, Any] | None = None,
    ) -> None:
        self.message = message
        self.code = code
        self.details = details or {}
        super().__init__(message)


class _ThreadResult:
    """Run ``fn`` on a worker thread; ``result()`` joins and returns or raises."""

    def __init__(self, fn) -> None:
        self._error: BaseException | None = None
        self._value: Any = None
        self._thread = threading.Thread(target=self._run, args=(fn,), daemon=True)
        self._thread.start()

    def _run(self, fn) -> None:
        try:
            self._value = fn()
        except BaseException as exc:
            self._error = exc

    def result(self) -> Any:
        self._thread.join()
        if self._error is not None:
            raise self._error
        return self._value


def _join_ignored(job: _ThreadResult | None) -> None:
    if job is None:
        return
    try:
        job.result()
    except Exception:
        logger.debug("background Tiger get_current finished with error", exc_info=True)


def list_bills_with_payment_status(
    engine: Engine,
    *,
    mode: str | None = None,
    limit: int | str | None = None,
    tr_transfer_only: bool = False,
) -> list[dict[str, Any]]:
    # Refresh pending CN vouchers in the background. Tiger cloud show/login is
    # often multi-second; blocking here made /companion/bills feel stuck while
    # the UI polls every ~1.5s with an active attempt.
    try:
        schedule_refresh_active_vouchers(engine)
    except Exception:
        logger.exception("Failed scheduling active voucher refresh before bill list")

    if tr_transfer_only:
        collect_bills = _tr_transfer_bills_with_pending(engine, mode=mode, limit=limit)
        payout_bills = []
    else:
        collect_bills = list_open_bills(mode=mode, limit=limit)
        payout_bills = list_cn_bills(mode=mode, limit=limit)
    bills = [*collect_bills, *payout_bills]

    collect_ids = [bill.id for bill in collect_bills]
    try:
        latest_by_bill = repos.list_latest_attempts_by_bill_ids(engine, collect_ids)
    except Exception:
        # POS rows still have to list when Supabase session slots are full.
        # A failed attempt lookup used to 500 the whole /companion/bills call,
        # which left the till on "ไม่มีบิลที่แสดง" until someone refreshed.
        logger.exception("Failed loading payment attempts for bill list")
        latest_by_bill = {}
    try:
        latest_cloud_qr = cloud_qr_repos.list_latest_cloud_qr_by_bill_ids(
            engine, collect_ids
        )
    except Exception:
        logger.exception("Failed loading cloud QR payments for bill list")
        latest_cloud_qr = {}
    try:
        latest_external = external_transfer_repos.list_latest_by_bill_ids(
            engine, collect_ids
        )
    except Exception:
        # Keep the till usable if the external_transfer table is not migrated.
        logger.exception("Failed loading external transfers for bill list")
        latest_external = {}
    try:
        pending_tr_qr = tr_transfer_qr_repos.list_pending_by_bill_ids(
            engine, collect_ids
        )
    except Exception:
        logger.exception("Failed loading TR transfer QRs for bill list")
        pending_tr_qr = {}
    try:
        latest_vouchers = voucher_repos.list_latest_vouchers_by_bill_ids(
            engine,
            [bill.id for bill in payout_bills],
        )
    except Exception:
        # Keep collect bills usable if voucher tables are not migrated yet.
        logger.exception("Failed loading voucher attempts for bill list")
        latest_vouchers = {}
    results: list[dict[str, Any]] = []
    for bill in bills:
        item = bill.to_dict()
        if bill.kind == "payout":
            attempt = latest_vouchers.get(bill.id)
            item["tiger_payment_status"] = attempt["status"] if attempt else None
            item["tiger_payment_no"] = attempt.get("voucher_num") if attempt else None
            item["tiger_payment_id"] = None
            item["payment_attempt_id"] = attempt["id"] if attempt else None
            item["payment_attempt_active"] = bool(
                attempt and is_voucher_active_status(str(attempt["status"]))
            )
            item["payment_type"] = "voucher"
            item["voucher"] = companion_voucher_from_attempt(attempt)
            item["submitted_by"] = attempt.get("submitted_by") if attempt else None
            item["submitted_by_name"] = attempt.get("submitted_by_name") if attempt else None
        else:
            attempt = latest_by_bill.get(bill.id)
            cloud = latest_cloud_qr.get(bill.id)
            external = latest_external.get(bill.id)
            preferred = _prefer_collect_payment_row(attempt, cloud)
            if external is not None:
                public = public_external_transfer(external)
                item["tiger_payment_status"] = EXTERNAL_TRANSFER_STATUS_RECORDED
                item["tiger_payment_no"] = None
                item["tiger_payment_id"] = None
                item["payment_attempt_id"] = external.get("id")
                item["payment_attempt_active"] = False
                item["payment_type"] = EXTERNAL_TRANSFER_PAYMENT_TYPE
                item["voucher"] = None
                item["external_transfer"] = public
                item["submitted_by"] = external.get("submitted_by")
                item["submitted_by_name"] = external.get("submitted_by_name")
            elif bill.id in pending_tr_qr:
                from src.tiger_pay.tr_transfer_qr_service import (
                    TR_QR_PAYMENT_TYPE,
                    public_tr_qr,
                )

                tr_qr = pending_tr_qr[bill.id]
                item["tiger_payment_status"] = "pending"
                item["tiger_payment_no"] = None
                item["tiger_payment_id"] = None
                item["payment_attempt_id"] = tr_qr.get("id")
                item["payment_attempt_active"] = True
                item["payment_type"] = TR_QR_PAYMENT_TYPE
                item["voucher"] = None
                item["tr_qr"] = public_tr_qr(tr_qr)
                item["submitted_by"] = tr_qr.get("submitted_by")
                item["submitted_by_name"] = tr_qr.get("submitted_by_name")
            elif preferred and preferred.get("_source") == "cloud_qr":
                item["tiger_payment_status"] = preferred.get("status")
                item["tiger_payment_no"] = preferred.get("ref1")
                item["tiger_payment_id"] = None
                item["payment_attempt_id"] = preferred.get("id")
                item["payment_attempt_active"] = cloud_qr_repos.is_cloud_qr_active_status(
                    str(preferred.get("status"))
                )
                item["payment_type"] = CLOUD_QR_PAYMENT_TYPE
                item["voucher"] = None
                item["submitted_by"] = preferred.get("submitted_by")
                item["submitted_by_name"] = preferred.get("submitted_by_name")
            else:
                item["tiger_payment_status"] = attempt["status"] if attempt else None
                item["tiger_payment_no"] = attempt["tiger_payment_no"] if attempt else None
                item["tiger_payment_id"] = attempt["tiger_payment_id"] if attempt else None
                item["payment_attempt_id"] = attempt["id"] if attempt else None
                item["payment_attempt_active"] = bool(
                    attempt and is_active_status(str(attempt["status"]))
                )
                item["payment_type"] = payment_type_from_attempt(attempt) if attempt else None
                item["voucher"] = None
                item["submitted_by"] = attempt.get("submitted_by") if attempt else None
                item["submitted_by_name"] = attempt.get("submitted_by_name") if attempt else None
        results.append(item)

    if tr_transfer_only:
        results.sort(key=lambda row: str(row.get("created_at") or ""), reverse=True)
        return results

    # Paid returns on 6K/8K (and any non-KCN number) drop off the CN query.
    # Keep those voucher rows on the till so the day's cash-out still lists them.
    seen_ids = {str(row.get("id")) for row in results}
    orphan_vouchers = _orphan_voucher_bill_rows(engine, seen_ids)
    results.extend(orphan_vouchers)

    # Part9-canceled bills drop off the list above; cancel their unpaid Tiger
    # requests and keep paid ones visible (flagged) for review.
    seen_ids = {str(row.get("id")) for row in results}
    canceled_review = [
        row
        for row in reconcile_canceled_pos_bills(engine)
        if str(row.get("id")) not in seen_ids
    ]
    results.extend(canceled_review)

    results.sort(key=lambda row: str(row.get("created_at") or ""), reverse=True)
    # Collect + CN each use TOP(limit); without a combined cap the UI dropdown
    # (e.g. 10) can show ~2× that many rows. Paid non-KCN vouchers stay visible
    # even when that cap would hide them.
    cap = _combined_bills_cap(limit)
    if cap is not None:
        kept = results[:cap]
        kept_ids = {str(row.get("id")) for row in kept}
        for row in [*orphan_vouchers, *canceled_review]:
            if str(row.get("id")) not in kept_ids:
                kept.append(row)
        results = kept
    return results


def _tr_transfer_bills_with_pending(
    engine: Engine, *, mode: str | None, limit: int | str | None
) -> list[Any]:
    """TR transfer bills plus any bill still holding a pending QR."""
    from src.companion.bills import list_tr_transfer_bills

    bills = list(list_tr_transfer_bills(mode=mode, limit=limit))
    seen = {bill.id for bill in bills}
    try:
        pending_ids = tr_transfer_qr_repos.list_pending_bill_ids(engine)
    except Exception:
        logger.exception("Failed loading pending TR transfer QRs")
        pending_ids = []
    for bill_id in pending_ids:
        if bill_id in seen:
            continue
        bill = get_open_bill(bill_id)
        if bill is not None:
            bills.append(bill)
    return bills


def _orphan_voucher_bill_rows(
    engine: Engine,
    seen_bill_ids: set[str],
) -> list[dict[str, Any]]:
    try:
        attempts = voucher_repos.list_voucher_attempts_for_biz_day(
            engine,
            datetime.now(BANGKOK_TZ).date(),
        )
    except Exception:
        logger.exception("Failed loading today's voucher attempts outside the CN list")
        return []

    rows: list[dict[str, Any]] = []
    from src.expense_cash.tiger import is_expense_cash_pos_bill_id

    for attempt in attempts:
        bill_id = str(attempt.get("pos_bill_id") or "")
        if not bill_id or bill_id in seen_bill_ids:
            continue
        # LINE expense-cash reuses tiger_pay.voucher_attempt with a synthetic
        # bill id; keep those off the till CN list (orphan path is for POS
        # non-KCN returns only).
        if is_expense_cash_pos_bill_id(bill_id):
            continue
        seen_bill_ids.add(bill_id)
        status = str(attempt.get("status") or "")
        rows.append(
            {
                "id": bill_id,
                "bill_number": attempt.get("pos_bill_number"),
                "amount": float(attempt.get("amount") or 0),
                "created_at": attempt.get("created_at"),
                "pos_status": "Y",
                "salesperson": attempt.get("submitted_by_name"),
                "kind": "payout",
                "tiger_payment_status": status or None,
                "tiger_payment_no": attempt.get("voucher_num"),
                "tiger_payment_id": None,
                "payment_attempt_id": attempt.get("id"),
                "payment_attempt_active": is_voucher_active_status(status),
                "payment_type": "voucher",
                "voucher": companion_voucher_from_attempt(attempt),
                "submitted_by": attempt.get("submitted_by"),
                "submitted_by_name": attempt.get("submitted_by_name"),
            }
        )
    return rows


POS_BILL_CANCELED_PAID_WARNING = (
    "บิลถูกยกเลิกใน PARTS9 แต่มีการชำระเงินแล้ว — กรุณาตรวจสอบ/คืนเงิน"
)
POS_BILL_CANCELED_CANCEL_FAILED_WARNING = (
    "บิลถูกยกเลิกใน PARTS9 แต่ยกเลิกคำขอชำระเงินไม่สำเร็จ — กรุณาตรวจสอบที่ตู้ Tiger"
)
_warned_canceled_bills: set[str] = set()


def _canceled_bill_review_row(
    *,
    bill_id: str,
    source: str,
    row: dict[str, Any],
    warning: str,
) -> dict[str, Any]:
    """History row for a Part9-canceled bill that still has a Tiger payment."""
    status = str(row.get("status") or "")
    if source == "cloud_qr":
        payment_type = CLOUD_QR_PAYMENT_TYPE
        active = cloud_qr_repos.is_cloud_qr_active_status(status)
        payment_no = row.get("ref1")
        payment_id = None
    else:
        payment_type = payment_type_from_attempt(row)
        active = is_active_status(status)
        payment_no = row.get("tiger_payment_no")
        payment_id = row.get("tiger_payment_id")
    return {
        "id": bill_id,
        "bill_number": row.get("pos_bill_number"),
        "amount": float(row.get("amount") or 0),
        "created_at": row.get("created_at"),
        "pos_status": "canceled",
        "salesperson": row.get("submitted_by_name"),
        "kind": "collect",
        "canceled": True,
        "cancel_warning": warning,
        "tiger_payment_status": status or None,
        "tiger_payment_no": payment_no,
        "tiger_payment_id": payment_id,
        "payment_attempt_id": row.get("id"),
        "payment_attempt_active": active,
        "payment_type": payment_type,
        "voucher": None,
        "submitted_by": row.get("submitted_by"),
        "submitted_by_name": row.get("submitted_by_name"),
    }


def reconcile_canceled_pos_bills(
    engine: Engine,
    *,
    open_api: TigerPayOpenApiClient | None = None,
) -> list[dict[str, Any]]:
    """Re-check Part9 status for bills that already have a Tiger payment row.

    * Unpaid (active) cash/QR requests on a canceled bill are cancelled.
    * Paid (success) payments stay in history and are returned as flagged rows
      so staff verify the refund.
    * Requests that could not be cancelled are returned flagged too, so the
      till does not lose sight of an open payment.

    Returns the rows to merge into the companion bill list. Never raises.
    """
    try:
        today = datetime.now(BANGKOK_TZ).date()
        candidates: list[tuple[str, dict[str, Any]]] = []
        candidates += [
            ("attempt", r) for r in repos.list_successful_attempts_for_biz_day(engine, today)
        ]
        candidates += [
            ("cloud_qr", r)
            for r in cloud_qr_repos.list_successful_cloud_qr_for_biz_day(engine, today)
        ]
        candidates += [
            ("attempt", r)
            for r in repos.list_active_payment_attempts(engine)
            if str(r.get("status")) != "cancelling"
        ]
        candidates += [
            ("cloud_qr", r) for r in cloud_qr_repos.list_active_cloud_qr_payments(engine)
        ]
        bill_ids = sorted({str(r.get("pos_bill_id") or "") for _, r in candidates} - {""})
        if not bill_ids:
            return []
        canceled_ids = list_canceled_bill_ids(bill_ids)
    except Exception:
        logger.exception("Failed re-checking Part9 canceled bills for Tiger payments")
        return []
    if not canceled_ids:
        return []

    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for source, row in candidates:
        bill_id = str(row.get("pos_bill_id") or "")
        if bill_id not in canceled_ids or bill_id in seen:
            continue
        status = str(row.get("status") or "")
        paid = status in {"success", "C"}
        warning = POS_BILL_CANCELED_PAID_WARNING
        if not paid:
            try:
                if source == "cloud_qr":
                    cancel_cloud_qr_payment(engine, str(row["id"]))
                else:
                    cancel_payment_attempt(
                        engine,
                        str(row["id"]),
                        open_api=open_api,
                        submitted_by=None,
                        submitted_by_name=None,
                    )
                logger.warning(
                    "cancelled unpaid Tiger payment for Part9-canceled bill %s (%s)",
                    row.get("pos_bill_number"),
                    row.get("id"),
                )
                continue
            except Exception:
                logger.exception(
                    "failed cancelling Tiger payment %s for canceled bill %s",
                    row.get("id"),
                    row.get("pos_bill_number"),
                )
                warning = POS_BILL_CANCELED_CANCEL_FAILED_WARNING
        elif bill_id not in _warned_canceled_bills:
            _warned_canceled_bills.add(bill_id)
            logger.warning(
                "PAID Tiger payment on Part9-canceled bill %s (%s, amount=%s) — needs review",
                row.get("pos_bill_number"),
                row.get("id"),
                row.get("amount"),
            )
            if source == "attempt":
                try:
                    repos.insert_payment_event(
                        engine,
                        payment_attempt_id=str(row["id"]),
                        source="api",
                        status=status,
                        payload={"action": "pos_bill_canceled_after_paid"},
                        event_key=f"api:pos_bill_canceled_after_paid:{row['id']}",
                    )
                except Exception:
                    logger.exception("failed recording canceled-after-paid event")
        seen.add(bill_id)
        rows.append(
            _canceled_bill_review_row(
                bill_id=bill_id, source=source, row=row, warning=warning
            )
        )
    return rows


def _row_created_at_key(row: dict[str, Any] | None) -> str:
    if not row:
        return ""
    return str(row.get("created_at") or "")


def _prefer_collect_payment_row(
    attempt: dict[str, Any] | None,
    cloud: dict[str, Any] | None,
) -> dict[str, Any] | None:
    """Pick box attempt vs cloud QR for companion bill display.

    Prefer an active row; else a successful/blocking cloud or box success;
    else the newest row.
    """
    cloud_active = bool(
        cloud and cloud_qr_repos.is_cloud_qr_active_status(str(cloud.get("status")))
    )
    attempt_active = bool(attempt and is_active_status(str(attempt.get("status"))))
    if cloud_active and not attempt_active:
        return {**cloud, "_source": "cloud_qr"}
    if attempt_active and not cloud_active:
        return {**attempt, "_source": "attempt"}
    if cloud_active and attempt_active:
        if _row_created_at_key(cloud) >= _row_created_at_key(attempt):
            return {**cloud, "_source": "cloud_qr"}
        return {**attempt, "_source": "attempt"}

    cloud_success = bool(cloud and str(cloud.get("status")) == "C")
    attempt_success = bool(attempt and str(attempt.get("status")) == "success")
    if cloud_success and not attempt_success:
        return {**cloud, "_source": "cloud_qr"}
    if attempt_success and not cloud_success:
        return {**attempt, "_source": "attempt"}
    if cloud_success and attempt_success:
        if _row_created_at_key(cloud) >= _row_created_at_key(attempt):
            return {**cloud, "_source": "cloud_qr"}
        return {**attempt, "_source": "attempt"}

    if cloud and (not attempt or _row_created_at_key(cloud) >= _row_created_at_key(attempt)):
        return {**cloud, "_source": "cloud_qr"}
    if attempt:
        return {**attempt, "_source": "attempt"}
    return None


def _combined_bills_cap(limit: int | str | None) -> int | None:
    """Max rows for the merged companion list, or None when unlimited."""
    if limit is None:
        from src.companion.config import get_companion_bill_settings

        return max(1, int(get_companion_bill_settings().pos_bills_limit))
    if isinstance(limit, str) and limit.strip().lower() == "all":
        return None
    try:
        parsed = int(limit)
    except (TypeError, ValueError):
        return None
    return parsed if parsed > 0 else None


def _public_attempt(attempt: dict[str, Any]) -> dict[str, Any]:
    attempt_out = dict(attempt)
    if attempt_out.get("raw_create_response") is not None:
        attempt_out["raw_create_response"] = omit_qr_images(attempt_out["raw_create_response"])
    return attempt_out


def get_attempt_detail(engine: Engine, attempt_id: str) -> dict[str, Any]:
    attempt = repos.get_payment_attempt(engine, attempt_id)
    if attempt:
        events = repos.list_payment_events(engine, attempt_id)
        return {
            "attempt": _public_attempt(attempt),
            "events": events,
            "qr": companion_qr_from_attempt(attempt),
            "payment_type": payment_type_from_attempt(attempt),
        }
    try:
        return get_cloud_qr_detail(engine, attempt_id)
    except CloudQrServiceError as exc:
        if exc.code == "not_found":
            raise PaymentServiceError("Payment attempt not found", code="not_found") from exc
        raise PaymentServiceError(exc.message, code=exc.code, details=exc.details) from exc


def _attempt_amount(attempt: dict[str, Any]) -> float:
    try:
        return float(attempt.get("amount") or 0)
    except (TypeError, ValueError):
        return 0.0


def _write_manual_success_records(
    engine: Engine,
    *,
    attempt: dict[str, Any],
    payment: dict[str, Any] | None,
    actor_id: str | None,
    actor_name: str | None,
    branch: str,
    remark: str,
) -> dict[str, Any]:
    """Mark attempt + transaction success with POS amount as total_pay."""
    attempt_id = str(attempt["id"])
    amount = _attempt_amount(attempt)
    tiger_payment_id = attempt.get("tiger_payment_id")
    if tiger_payment_id is None and isinstance(payment, dict):
        tiger_payment_id = payment.get("id")
    try:
        tiger_payment_id_int = int(tiger_payment_id) if tiger_payment_id is not None else None
    except (TypeError, ValueError):
        tiger_payment_id_int = None

    payment_no = None
    payment_type = payment_type_from_attempt(attempt)
    if isinstance(payment, dict):
        payment_no = payment.get("paymentNo") or payment.get("payment_no")
        payment_type = str(
            payment.get("type") or payment.get("payment_type") or payment_type or "qr"
        ).strip().lower()
    payment_no = payment_no or attempt.get("tiger_payment_no")

    tiger_total = None
    if isinstance(payment, dict):
        try:
            tiger_total = float(payment.get("totalPay"))
        except (TypeError, ValueError):
            tiger_total = None
    total_pay = tiger_total if tiger_total is not None and tiger_total > 0 else amount

    actor = submitter_payload(submitted_by=actor_id, submitted_by_name=actor_name)
    updated = apply_status_update(
        engine,
        attempt_id=attempt_id,
        raw_status="success",
        source="manual",
        payload={
            "action": "manual_force_success",
            "branch": branch,
            "remark": remark,
            "payment": omit_qr_images(payment) if payment else None,
            **actor,
        },
        event_key=f"manual:force_success:{attempt_id}:{branch}",
        tiger_payment_id=tiger_payment_id_int,
        tiger_payment_no=str(payment_no) if payment_no is not None else None,
    )

    if tiger_payment_id_int is not None:
        settings = get_tiger_pay_settings()
        repos.ensure_payment_transaction_success(
            engine,
            tiger_payment_id_int,
            amount=amount,
            total_pay=total_pay,
            payment_no=str(payment_no) if payment_no else None,
            payment_type=payment_type or "qr",
            payment=omit_qr_images(payment) if isinstance(payment, dict) else None,
            remark=remark,
            manual_meta={
                "action": "manual_force_success",
                "branch": branch,
                "attempt_id": attempt_id,
                **actor,
            },
            shop_code=settings.tiger_pay_default_shop_code or None,
            ref_no_1=attempt.get("pos_bill_number"),
            ref_no_2=attempt_id,
        )

    return updated or repos.get_payment_attempt(engine, attempt_id) or attempt


def force_complete_payment_attempt(
    engine: Engine,
    attempt_id: str,
    *,
    actor_id: str | None = None,
    actor_name: str | None = None,
    clear_device: bool = True,
    open_api: TigerPayOpenApiClient | None = None,
) -> dict[str, Any]:
    """Admin force: pendingapproval → success with correct report totals.

    Branch A (QR paid / totalPay covers amount): confirm on Tiger, reconcile,
    then ensure total_pay is positive.

    Branch B (unpaid / stuck): local success using POS attempt amount as
    total_pay; optionally confirm afterward only to clear the cashbox.
    """
    actor_id, actor_name = normalize_submitter(
        line_user_id=actor_id,
        display_name=actor_name,
    )
    attempt = repos.get_payment_attempt(engine, attempt_id)
    if not attempt:
        raise PaymentServiceError("Payment attempt not found", code="not_found")

    # คืนเงินเบิก must book only on real Tiger cash confirm — never Force Success.
    from src.expense_cash.return_tiger import is_expense_cash_return_pos_bill_id

    if is_expense_cash_return_pos_bill_id(attempt.get("pos_bill_id")):
        raise PaymentServiceError(
            "Expense cash returns cannot be force-completed",
            code="force_forbidden_expense_return",
            details={"pos_bill_id": attempt.get("pos_bill_id")},
        )

    current = normalize_status(str(attempt.get("status") or ""))
    if current != "pendingapproval":
        raise PaymentServiceError(
            "Only pendingapproval payments can be force-completed",
            code="not_pendingapproval",
            details={"status": current},
        )

    tiger_payment_id = attempt.get("tiger_payment_id")
    client = open_api or get_open_api_client()
    payment: dict[str, Any] | None = None
    if tiger_payment_id is not None:
        try:
            got = client.get_payment(tiger_payment_id)
            payment = got if isinstance(got, dict) else None
        except TigerPayOpenApiError as exc:
            logger.warning(
                "Force-complete get_payment failed attempt_id=%s tiger_payment_id=%s error=%s",
                attempt_id,
                tiger_payment_id,
                exc.message,
            )

    paid_path = should_confirm_qr_payment(payment) if payment else False
    confirm_error: str | None = None
    branch = "paid_confirm" if paid_path else "unpaid_local"

    if paid_path and tiger_payment_id is not None:
        try:
            confirmed = _confirm_qr_if_paid(
                engine,
                attempt=attempt,
                payment=payment or {},
                client=client,
            )
            if isinstance(confirmed, dict):
                payment = confirmed
            reconcile_from_tiger_payment(
                engine,
                payment or {},
                source="manual",
                event_key=f"manual:force_confirm:{attempt_id}",
                touch_last_polled=True,
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception(
                "Force-complete paid confirm failed attempt_id=%s", attempt_id
            )
            confirm_error = str(exc)
            branch = "unpaid_local"

    # Always ensure local success + correct totals (covers unpaid and paid
    # confirm that left totalPay=0).
    remark = (
        "admin force success (QR paid; totals from Tiger/POS)"
        if branch == "paid_confirm"
        else "admin force success (pendingapproval unpaid/stuck; total_pay from POS)"
    )
    updated = _write_manual_success_records(
        engine,
        attempt=repos.get_payment_attempt(engine, attempt_id) or attempt,
        payment=payment,
        actor_id=actor_id,
        actor_name=actor_name,
        branch=branch,
        remark=remark,
    )

    # Unpaid path: optional confirm to clear device — ignore zero totals.
    if branch == "unpaid_local" and clear_device and tiger_payment_id is not None:
        try:
            confirm_result = client.confirm_payment(tiger_payment_id)
            confirmed = confirm_result.get("data") if isinstance(confirm_result, dict) else None
            repos.insert_payment_event(
                engine,
                payment_attempt_id=attempt_id,
                source="manual",
                status="success",
                payload={
                    "action": "manual_force_clear_device_confirm",
                    "confirm_response": omit_qr_images(
                        confirm_result.get("raw") or confirm_result
                    ),
                    "submitted_by": actor_id,
                    "submitted_by_name": actor_name,
                },
                event_key=f"manual:force_clear_device:{attempt_id}",
            )
            if isinstance(confirmed, dict):
                payment = confirmed
            # Re-apply POS totals so a confirm webhook with totalPay=0 cannot
            # leave the report understated (ingest also protects zeros).
            _write_manual_success_records(
                engine,
                attempt=repos.get_payment_attempt(engine, attempt_id) or updated,
                payment=payment,
                actor_id=actor_id,
                actor_name=actor_name,
                branch="unpaid_local_cleared",
                remark="admin force success after clear-device confirm; total_pay from POS",
            )
            updated = repos.get_payment_attempt(engine, attempt_id) or updated
        except TigerPayOpenApiError as exc:
            confirm_error = exc.message
            logger.warning(
                "Force-complete clear-device confirm failed attempt_id=%s error=%s",
                attempt_id,
                exc.message,
            )
            repos.insert_payment_event(
                engine,
                payment_attempt_id=attempt_id,
                source="manual",
                status="success",
                payload={
                    "action": "manual_force_clear_device_failed",
                    "error": exc.message,
                    "status_code": exc.status_code,
                    "payload": omit_qr_images(exc.payload),
                },
                event_key=f"manual:force_clear_device_failed:{attempt_id}:{exc.status_code}",
            )

    detail = get_attempt_detail(engine, attempt_id)
    detail["force"] = {
        "branch": branch,
        "clear_device": clear_device,
        "confirm_error": confirm_error,
    }
    return detail


def send_payment_for_bill(
    engine: Engine,
    pos_bill_id: str,
    *,
    payment_type: str = "cash",
    open_api: TigerPayOpenApiClient | None = None,
    submitted_by: str | None = None,
    submitted_by_name: str | None = None,
) -> dict[str, Any]:
    cleaned_type = str(payment_type or "cash").strip().lower()
    if cleaned_type not in ALLOWED_PAYMENT_TYPES:
        raise PaymentServiceError(
            "payment_type must be cash, qr, or cloud_qr",
            code="invalid_payment_type",
        )
    if cleaned_type == CLOUD_QR_PAYMENT_TYPE:
        try:
            return send_cloud_qr_for_bill(
                engine,
                pos_bill_id,
                submitted_by=submitted_by,
                submitted_by_name=submitted_by_name,
            )
        except CloudQrServiceError as exc:
            raise PaymentServiceError(
                exc.message, code=exc.code, details=exc.details
            ) from exc

    submitted_by, submitted_by_name = normalize_submitter(
        line_user_id=submitted_by,
        display_name=submitted_by_name,
    )
    submitter = submitter_payload(
        submitted_by=submitted_by,
        submitted_by_name=submitted_by_name,
    )

    try:
        lock_token = bill_lock.acquire_bill_process_lock(
            engine,
            pos_bill_id,
            action=cleaned_type,
            submitted_by=submitted_by,
            submitted_by_name=submitted_by_name,
        )
    except bill_lock.BillProcessBusy as exc:
        raise PaymentServiceError(
            exc.message, code="bill_processing", details=exc.holder
        ) from exc

    try:
        client = open_api or get_open_api_client()
        current_job = _ThreadResult(client.get_current)
        try:
            bill = get_open_bill(pos_bill_id)
            if bill is None:
                raise PaymentServiceError("POS bill not found", code="bill_not_found")
            if bill.canceled:
                raise PaymentServiceError(
                    "บิลนี้ถูกยกเลิกใน PARTS9 แล้ว ห้ามส่งยอดหรือสร้าง QR",
                    code="bill_canceled",
                )
            if bill.kind == "payout":
                raise PaymentServiceError(
                    "CN payout bills use voucher cash-return, not payment",
                    code="not_collect_bill",
                )
            # Legacy POS PAID is display-only — Tiger payment_attempt is the source of truth.
            completed = repos.get_successful_attempt_for_bill(engine, pos_bill_id)
            if completed:
                raise PaymentServiceError(
                    "Bill already has a completed payment",
                    code="payment_already_completed",
                )
            if cloud_qr_repos.get_successful_cloud_qr_for_bill(engine, pos_bill_id):
                raise PaymentServiceError(
                    "Bill already has a completed cloud QR payment",
                    code="payment_already_completed",
                )
            if external_transfer_repos.has_recorded_external_transfer(engine, pos_bill_id):
                raise PaymentServiceError(
                    "Bill already has a recorded external transfer",
                    code="payment_already_completed",
                )
            if tr_transfer_qr_repos.has_pending_tr_qr(engine, pos_bill_id):
                raise PaymentServiceError(
                    "บิลนี้มี QR โอนบิล TR รอหลักฐานการชำระ กรุณายกเลิก QR ก่อน",
                    code="active_attempt_exists",
                )

            existing = repos.get_active_attempt_for_bill(engine, pos_bill_id)
            if existing:
                raise PaymentServiceError(
                    "Bill already has an active payment attempt",
                    code="active_attempt_exists",
                )
            if cloud_qr_repos.get_active_cloud_qr_for_bill(engine, pos_bill_id):
                raise PaymentServiceError(
                    "Bill already has an active cloud QR payment",
                    code="active_attempt_exists",
                )

            try:
                current = current_job.result()
            except TigerPayOpenApiError as exc:
                raise PaymentServiceError(
                    f"Unable to check Tiger current payment: {exc.message}",
                    code="tiger_current_failed",
                ) from exc
            current_job = None

            if current is not None:
                raise PaymentServiceError(
                    "Tiger Pay already has an active payment",
                    code="tiger_busy",
                )
        finally:
            _join_ignored(current_job)

        # Validate/normalize Tiger amount before opening an attempt row.
        amount_value = tiger_create_amount(bill.amount, payment_type=cleaned_type)

        # Slip recording can finish between the first guard and this insert.
        if external_transfer_repos.has_recorded_external_transfer(engine, pos_bill_id):
            raise PaymentServiceError(
                "Bill already has a recorded external transfer",
                code="payment_already_completed",
            )
        if tr_transfer_qr_repos.has_pending_tr_qr(engine, pos_bill_id):
            raise PaymentServiceError(
                "บิลนี้มี QR โอนบิล TR รอหลักฐานการชำระ กรุณายกเลิก QR ก่อน",
                code="active_attempt_exists",
            )

        attempt_id = new_payment_attempt_id()
        try:
            attempt = repos.create_payment_attempt(
                engine,
                attempt_id=attempt_id,
                pos_bill_id=bill.id,
                pos_bill_number=bill.bill_number,
                amount=bill.amount,
                status="sending",
                raw_status="sending",
                submitted_by=submitted_by,
                submitted_by_name=submitted_by_name,
            )
        except IntegrityError as exc:
            if repos.get_successful_attempt_for_bill(engine, pos_bill_id):
                raise PaymentServiceError(
                    "Bill already has a completed payment",
                    code="payment_already_completed",
                ) from exc
            raise PaymentServiceError(
                "Bill already has an active payment attempt",
                code="active_attempt_exists",
            ) from exc

        repos.insert_payment_event(
            engine,
            payment_attempt_id=attempt_id,
            source="api",
            status="sending",
            payload={
                "action": "payment_created",
                "pos_bill_id": bill.id,
                "tiger_amount": amount_value,
                **submitter,
            },
            event_key=f"api:created:{attempt_id}",
        )

        note = f"POS bill {bill.bill_number}"
        try:
            create_kwargs: dict[str, Any] = {
                "amount": amount_value,
                "ref_no_1": bill.bill_number,
                "ref_no_2": str(attempt_id),
                "note": note,
                "payment_type": cleaned_type,
            }
            # Device defaults type=qr to SCB; SCB is disabled — force KBANK.
            if cleaned_type == "qr":
                create_kwargs["payment_gateway"] = get_tiger_pay_settings().tiger_pay_qr_gateway
            create_result = client.create_payment(**create_kwargs)
            create_result = _ensure_qr_on_create(
                client,
                create_result,
                payment_type=cleaned_type,
            )
        except TigerPayOpenApiError as exc:
            if exc.no_response:
                repos.insert_payment_event(
                    engine,
                    payment_attempt_id=attempt_id,
                    source="api",
                    status="sending",
                    payload={
                        "action": "create_unconfirmed",
                        "error": exc.message,
                        "status_code": exc.status_code,
                        "payload": exc.payload,
                    },
                    event_key=f"api:create_unconfirmed:{attempt_id}",
                )
                raise PaymentServiceError(
                    f"Tiger create payment unconfirmed: {exc.message}",
                    code="tiger_create_unconfirmed",
                    details={"status_code": exc.status_code, "tiger": exc.payload},
                ) from exc
            repos.update_payment_attempt(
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
            repos.insert_payment_event(
                engine,
                payment_attempt_id=attempt_id,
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
            raise PaymentServiceError(
                f"Tiger create payment failed: {exc.message}",
                code="tiger_create_failed",
                details={"status_code": exc.status_code, "tiger": exc.payload},
            ) from exc

        data = create_result.get("data") or {}
        raw_status = str(data.get("status") or "pending")
        status = normalize_status(raw_status)
        tiger_payment_id = data.get("id")
        tiger_payment_no = data.get("paymentNo")

        updated = repos.update_payment_attempt(
            engine,
            attempt_id,
            status=status,
            raw_status=raw_status,
            tiger_payment_id=int(tiger_payment_id) if tiger_payment_id is not None else None,
            tiger_payment_no=str(tiger_payment_no) if tiger_payment_no is not None else None,
            raw_create_response=create_result.get("raw") or create_result,
            clear_error=True,
        )
        repos.insert_payment_event(
            engine,
            payment_attempt_id=attempt_id,
            source="api",
            status=status,
            payload={
                "action": "api_response_received",
                "create_response": omit_qr_images(create_result.get("raw") or create_result),
                "payment_type": cleaned_type,
            },
            event_key=f"api:create_response:{attempt_id}:{raw_status}",
        )

        stored = updated or attempt
        return {
            "attempt": _public_attempt(stored),
            "create_response": omit_qr_images(create_result),
            "qr": extract_companion_qr(create_result.get("raw") or create_result),
            "payment_type": cleaned_type,
        }
    finally:
        bill_lock.release_bill_process_lock(engine, pos_bill_id, lock_token)


def cancel_payment_attempt(
    engine: Engine,
    attempt_id: str,
    *,
    open_api: TigerPayOpenApiClient | None = None,
    submitted_by: str | None = None,
    submitted_by_name: str | None = None,
) -> dict[str, Any]:
    attempt = repos.get_payment_attempt(engine, attempt_id)
    if not attempt:
        cloud = cloud_qr_repos.get_cloud_qr_payment(engine, attempt_id)
        if cloud:
            try:
                return cancel_cloud_qr_payment(
                    engine,
                    attempt_id,
                    submitted_by=submitted_by,
                    submitted_by_name=submitted_by_name,
                )
            except CloudQrServiceError as exc:
                raise PaymentServiceError(
                    exc.message, code=exc.code, details=exc.details
                ) from exc
        raise PaymentServiceError("Payment attempt not found", code="not_found")

    if not is_active_status(str(attempt["status"])):
        raise PaymentServiceError(
            "Payment attempt is not active",
            code="not_active",
        )

    tiger_payment_id = attempt.get("tiger_payment_id")
    if tiger_payment_id is None:
        raise PaymentServiceError(
            "Tiger payment id is missing; cannot cancel yet",
            code="missing_tiger_id",
        )

    actor_by, actor_name = normalize_submitter(
        line_user_id=submitted_by,
        display_name=submitted_by_name,
    )
    actor = submitter_payload(
        submitted_by=actor_by,
        submitted_by_name=actor_name,
    )

    updated = repos.update_payment_attempt(
        engine,
        attempt_id,
        status="cancelling",
        raw_status="cancelling",
    )
    repos.insert_payment_event(
        engine,
        payment_attempt_id=attempt_id,
        source="api",
        status="cancelling",
        payload={"action": "cancellation_requested", **actor},
        event_key=f"api:cancel_requested:{attempt_id}",
    )

    client = open_api or get_open_api_client()
    try:
        cancel_result = client.cancel_payment(tiger_payment_id)
    except TigerPayOpenApiError as exc:
        repos.update_payment_attempt(
            engine,
            attempt_id,
            error_message=exc.message,
        )
        repos.insert_payment_event(
            engine,
            payment_attempt_id=attempt_id,
            source="api",
            status="cancelling",
            payload={
                "action": "cancel_api_failed",
                "error": exc.message,
                "status_code": exc.status_code,
                "payload": exc.payload,
            },
            event_key=f"api:cancel_failed:{attempt_id}:{exc.status_code}",
        )
        raise PaymentServiceError(
            f"Tiger cancel failed: {exc.message}",
            code="tiger_cancel_failed",
        ) from exc

    # Keep local status as cancelling until webhook or polling confirms.
    repos.insert_payment_event(
        engine,
        payment_attempt_id=attempt_id,
        source="api",
        status="cancelling",
        payload={
            "action": "cancel_api_response",
            "cancel_response": cancel_result.get("raw") or cancel_result,
        },
        event_key=f"api:cancel_response:{attempt_id}",
    )
    repos.update_payment_attempt(
        engine,
        attempt_id,
        status="cancelling",
        raw_status="cancelling",
        clear_error=True,
    )

    return {
        "attempt": repos.get_payment_attempt(engine, attempt_id) or updated or attempt,
        "cancel_response": cancel_result,
        "events": repos.list_payment_events(engine, attempt_id),
    }


def apply_status_update(
    engine: Engine,
    *,
    attempt_id: str,
    raw_status: str,
    source: str,
    payload: dict[str, Any] | None = None,
    event_key: str | None = None,
    tiger_payment_id: int | None = None,
    tiger_payment_no: str | None = None,
    touch_last_polled: bool = False,
    recover_failed_success: bool = False,
) -> dict[str, Any] | None:
    status = normalize_status(raw_status)
    repos.insert_payment_event(
        engine,
        payment_attempt_id=attempt_id,
        source=source,
        status=status,
        payload=payload or {"raw_status": raw_status},
        event_key=event_key,
    )
    # Duplicate event_key: still refresh status from source of truth.
    updated = repos.update_payment_attempt(
        engine,
        attempt_id,
        status=status,
        raw_status=raw_status,
        tiger_payment_id=tiger_payment_id,
        tiger_payment_no=tiger_payment_no,
        touch_last_polled=touch_last_polled,
        clear_error=True,
        recover_failed_success=recover_failed_success,
    )
    if status == "success":
        _maybe_finalize_ar_receive_note(updated)
        _maybe_finalize_expense_cash_return(updated, source=source)
    elif status in {"cancelled", "failed"}:
        _maybe_release_expense_cash_return(updated, status=status)
    return updated


def _maybe_finalize_ar_receive_note(attempt: dict[str, Any] | None) -> None:
    """When an ``ar:`` Tiger attempt succeeds, cut AR + issue receipt (no proof)."""
    if not attempt:
        return
    pos_bill_id = str(attempt.get("pos_bill_id") or "")
    if not pos_bill_id.startswith("ar:"):
        return
    try:
        from src.receive_notes.service import complete_tiger_receipt_for_pos_bill

        complete_tiger_receipt_for_pos_bill(
            pos_bill_id=pos_bill_id,
            operator=attempt.get("submitted_by_name") or attempt.get("submitted_by"),
        )
    except Exception:
        logger.exception(
            "AR receive-note finalize after Tiger success failed attempt_id=%s pos=%s",
            attempt.get("id"),
            pos_bill_id,
        )


def _maybe_finalize_expense_cash_return(
    attempt: dict[str, Any] | None,
    *,
    source: str,
) -> None:
    """Book คืนเงินเบิก only on real device confirm (not Companion Force Success)."""
    if not attempt:
        return
    from src.expense_cash.return_tiger import is_expense_cash_return_pos_bill_id

    if not is_expense_cash_return_pos_bill_id(attempt.get("pos_bill_id")):
        return
    # Defense in depth: force path is also rejected earlier, but never book
    # returns from manual/force status writes.
    if str(source or "").lower() in {"manual", "force", "force_success"}:
        logger.warning(
            "Skip expense-cash-return finalize for non-device source=%s attempt_id=%s",
            source,
            attempt.get("id"),
        )
        return
    try:
        from src.expense_cash.return_service import finalize_return_from_tiger_success

        finalize_return_from_tiger_success(attempt)
    except Exception:
        logger.exception(
            "Expense cash return finalize after Tiger success failed attempt_id=%s",
            attempt.get("id"),
        )


def _maybe_release_expense_cash_return(
    attempt: dict[str, Any] | None,
    *,
    status: str,
) -> None:
    if not attempt:
        return
    from src.expense_cash.return_tiger import is_expense_cash_return_pos_bill_id

    if not is_expense_cash_return_pos_bill_id(attempt.get("pos_bill_id")):
        return
    try:
        from src.expense_cash.return_service import release_return_from_tiger_terminal

        release_return_from_tiger_terminal(attempt, status=status)
    except Exception:
        logger.exception(
            "Expense cash return release after Tiger %s failed attempt_id=%s",
            status,
            attempt.get("id"),
        )


def reconcile_from_tiger_payment(
    engine: Engine,
    payment: dict[str, Any],
    *,
    source: str,
    event_key: str | None = None,
    touch_last_polled: bool = False,
) -> dict[str, Any] | None:
    tiger_payment_id_raw = payment.get("id") or payment.get("tiger_payment_id")
    tiger_payment_id: int | None
    try:
        tiger_payment_id = int(tiger_payment_id_raw) if tiger_payment_id_raw is not None else None
    except (TypeError, ValueError):
        tiger_payment_id = None

    ref_no_2 = payment.get("refNo2") or payment.get("ref_no_2")
    if ref_no_2 is not None:
        ref_no_2 = str(ref_no_2).strip() or None

    attempt = repos.find_attempt_by_tiger_or_ref(
        engine,
        tiger_payment_id=tiger_payment_id,
        ref_no_2=ref_no_2,
        created_after=parse_payment_id_epoch(get_tiger_pay_settings().tiger_pay_id_epoch),
    )
    if not attempt:
        logger.info(
            "No payment attempt matched tiger_payment_id=%s ref_no_2=%s source=%s",
            tiger_payment_id,
            ref_no_2,
            source,
        )
        return None

    raw_status = str(payment.get("status") or payment.get("raw_status") or "unknown")
    incoming = normalize_status(raw_status)
    # A confirm-mismatch fail webhook can arrive after the QR is already paid.
    # Keep the attempt on success so Companion does not open a second payment.
    if incoming == "failed" and paid_qr_settled(payment):
        incoming = "success"
        raw_status = "success"
    payment_no = payment.get("paymentNo") or payment.get("payment_no") or attempt.get(
        "tiger_payment_no"
    )
    key = event_key or f"{source}:{attempt['id']}:{tiger_payment_id}:{raw_status}"
    current_status = str(attempt.get("status") or "")
    recover_failed_success = (
        normalize_status(current_status) == "failed"
        and incoming == "success"
        and paid_qr_settled(payment)
    )

    if not can_replace_status(current_status, incoming) and not recover_failed_success:
        logger.warning(
            "Ignoring %s status downgrade attempt_id=%s current=%s incoming=%s",
            source,
            attempt["id"],
            current_status,
            incoming,
        )
        repos.insert_payment_event(
            engine,
            payment_attempt_id=str(attempt["id"]),
            source=source,
            status=current_status,
            payload={
                "action": f"{source}_ignored_downgrade",
                "current_status": current_status,
                "incoming_status": incoming,
                "payment": omit_qr_images(payment),
            },
            event_key=f"{key}:ignored",
        )
        return repos.update_payment_attempt(
            engine,
            str(attempt["id"]),
            tiger_payment_id=None,
            touch_last_polled=touch_last_polled,
        )

    if incoming == "success" and not tiger_amount_compatible(attempt, payment):
        logger.warning(
            "Ignoring %s success amount mismatch attempt_id=%s pos=%s tiger=%s type=%s",
            source,
            attempt["id"],
            attempt.get("amount"),
            payment.get("amount"),
            payment.get("type") or payment.get("payment_type"),
        )
        repos.insert_payment_event(
            engine,
            payment_attempt_id=str(attempt["id"]),
            source=source,
            status=current_status,
            payload={
                "action": f"{source}_amount_mismatch",
                "pos_amount": str(attempt.get("amount")),
                "tiger_amount": payment.get("amount"),
                "payment": omit_qr_images(payment),
            },
            event_key=f"{key}:amount_mismatch",
        )
        return repos.update_payment_attempt(
            engine,
            str(attempt["id"]),
            error_message="tiger amount mismatch; success not applied",
            touch_last_polled=touch_last_polled,
        )

    updated = apply_status_update(
        engine,
        attempt_id=str(attempt["id"]),
        raw_status=raw_status,
        source=source,
        payload={"action": f"{source}_update", "payment": omit_qr_images(payment)},
        event_key=key,
        tiger_payment_id=tiger_payment_id,
        tiger_payment_no=str(payment_no) if payment_no is not None else None,
        touch_last_polled=touch_last_polled,
        recover_failed_success=recover_failed_success,
    )
    # Poller/webhook success must also land on payment_transaction or the
    # Bangkok Z-report (cash_in) stays short when the success webhook is missing
    # or an earlier pending ingest was skipped (truncated updatedAt).
    if incoming == "success" and tiger_payment_id is not None:
        _sync_payment_transaction_on_success(
            engine,
            attempt=updated or attempt,
            payment=payment,
            tiger_payment_id=tiger_payment_id,
            payment_no=str(payment_no) if payment_no is not None else None,
            source=source,
        )
    return updated


def _sync_payment_transaction_on_success(
    engine: Engine,
    *,
    attempt: dict[str, Any],
    payment: dict[str, Any],
    tiger_payment_id: int,
    payment_no: str | None,
    source: str,
) -> None:
    """Mirror companion success onto payment_transaction for Z-report totals."""
    amount = _attempt_amount(attempt)
    raw_tiger_amount = payment.get("amount")
    try:
        if raw_tiger_amount is not None and raw_tiger_amount != "":
            amount = float(raw_tiger_amount)
    except (TypeError, ValueError):
        pass

    raw_total = (
        payment.get("totalPay")
        if payment.get("totalPay") is not None
        else payment.get("total_pay")
    )
    total_pay: float
    try:
        total_pay = float(raw_total) if raw_total is not None and raw_total != "" else 0.0
    except (TypeError, ValueError):
        total_pay = 0.0
    if total_pay <= 0:
        total_pay = amount

    payment_type = str(
        payment.get("type")
        or payment.get("payment_type")
        or payment_type_from_attempt(attempt)
        or "cash"
    ).strip().lower()
    settings = get_tiger_pay_settings()
    try:
        repos.ensure_payment_transaction_success(
            engine,
            tiger_payment_id,
            amount=amount,
            total_pay=total_pay,
            payment_no=payment_no or attempt.get("tiger_payment_no"),
            payment_type=payment_type,
            payment=omit_qr_images(payment),
            remark=f"{source} success sync to payment_transaction",
            manual_meta={
                "action": f"{source}_success_transaction_sync",
                "attempt_id": str(attempt.get("id") or ""),
            },
            shop_code=settings.tiger_pay_default_shop_code or None,
            ref_no_1=attempt.get("pos_bill_number") or payment.get("refNo1"),
            ref_no_2=str(attempt.get("id") or "") or payment.get("refNo2"),
        )
    except Exception:
        logger.exception(
            "Failed syncing payment_transaction on %s success "
            "tiger_payment_id=%s attempt_id=%s",
            source,
            tiger_payment_id,
            attempt.get("id"),
        )


def reconcile_from_webhook_transaction(
    engine: Engine,
    transaction: dict[str, Any],
    *,
    event_key: str | None = None,
) -> dict[str, Any] | None:
    payment = {
        "id": transaction.get("tiger_payment_id"),
        "tiger_payment_id": transaction.get("tiger_payment_id"),
        "paymentNo": transaction.get("payment_no"),
        "status": transaction.get("status"),
        "refNo2": transaction.get("ref_no_2"),
        "ref_no_2": transaction.get("ref_no_2"),
        "amount": transaction.get("amount"),
        "totalPay": transaction.get("total_pay"),
        "type": transaction.get("payment_type"),
        "payment_type": transaction.get("payment_type"),
    }
    return reconcile_from_tiger_payment(
        engine,
        payment,
        source="webhook",
        event_key=event_key,
    )


def _ensure_qr_on_create(
    client: TigerPayOpenApiClient,
    create_result: dict[str, Any],
    *,
    payment_type: str,
) -> dict[str, Any]:
    if payment_type != "qr":
        return create_result
    data = create_result.get("data") or {}
    if not isinstance(data, dict):
        data = {}
    if has_displayable_qr(data) or has_displayable_qr(create_result.get("raw") or create_result):
        return create_result

    tiger_payment_id = data.get("id")
    if tiger_payment_id is None:
        return create_result

    settings = get_tiger_pay_settings()
    try:
        qr_result = client.create_qr(
            tiger_payment_id,
            payment_gateway=settings.tiger_pay_qr_gateway,
        )
    except TigerPayOpenApiError as exc:
        logger.warning(
            "QR create fallback failed tiger_payment_id=%s error=%s",
            tiger_payment_id,
            exc.message,
        )
        return create_result
    merged = merge_qr_payload_into_payment(data, qr_result)
    updated = dict(create_result)
    updated["data"] = merged
    raw = create_result.get("raw")
    if isinstance(raw, dict):
        updated_raw = dict(raw)
        updated_raw["data"] = merged
        updated["raw"] = updated_raw
    else:
        updated["raw"] = {"data": merged, "message": qr_result.get("message")}
    return updated


def _confirm_mismatch_already_paid(payment: dict[str, Any] | None) -> bool:
    """True when Tiger rejected confirm because the QR was already settled.

    Race: webhook flips payment to success while we still PUT /confirm on a
    pending snapshot. Tiger returns 400 \"status does not match\" and may even
    emit a late fail webhook — but dynamicQR is already paid (C) and totalPay
    covers the amount.
    """
    if not isinstance(payment, dict):
        return False
    status = normalize_status(str(payment.get("status") or ""))
    if status == "success":
        return True
    remark = str(payment.get("remark") or "").lower()
    if "does not match the expected value" not in remark:
        return False
    qr = payment.get("dynamicQR") if isinstance(payment.get("dynamicQR"), dict) else None
    if not dynamic_qr_is_paid(qr):
        return False
    return status in {"failed", "pending", "pendingapproval", "unknown"}


def _payment_as_success(payment: dict[str, Any]) -> dict[str, Any]:
    fixed = dict(payment)
    fixed["status"] = "success"
    if fixed.get("remark") and "does not match the expected value" in str(fixed["remark"]).lower():
        fixed["remark"] = None
    return fixed


def _confirm_qr_if_paid(
    engine: Engine,
    *,
    attempt: dict[str, Any],
    payment: dict[str, Any],
    client: TigerPayOpenApiClient,
) -> dict[str, Any]:
    if not should_confirm_qr_payment(payment):
        return payment

    tiger_payment_id = attempt.get("tiger_payment_id") or payment.get("id")
    if tiger_payment_id is None:
        return payment

    attempt_id = str(attempt["id"])
    repos.insert_payment_event(
        engine,
        payment_attempt_id=attempt_id,
        source="api",
        status=str(attempt.get("status") or "pending"),
        payload={"action": "confirm_requested", "tiger_payment_id": tiger_payment_id},
        event_key=f"api:confirm_requested:{attempt_id}",
    )
    try:
        confirm_result = client.confirm_payment(tiger_payment_id)
    except TigerPayOpenApiError as exc:
        refreshed: dict[str, Any] | None
        try:
            got = client.get_payment(tiger_payment_id)
            refreshed = got if isinstance(got, dict) else None
        except TigerPayOpenApiError:
            refreshed = None

        if _confirm_mismatch_already_paid(refreshed):
            logger.info(
                "QR confirm race recovered attempt_id=%s tiger_payment_id=%s "
                "confirm_error=%s refreshed_status=%s",
                attempt_id,
                tiger_payment_id,
                exc.message,
                refreshed.get("status") if refreshed else None,
            )
            assert refreshed is not None
            recovered = _payment_as_success(refreshed)
            payment_no = recovered.get("paymentNo") or recovered.get("payment_no")
            # Commit success before returning so a late fail webhook sees a
            # terminal attempt and cannot reopen the bill.
            apply_status_update(
                engine,
                attempt_id=attempt_id,
                raw_status="success",
                source="api",
                payload={
                    "action": "confirm_race_recovered",
                    "error": exc.message,
                    "status_code": exc.status_code,
                    "confirm_payload": omit_qr_images(exc.payload),
                    "payment": omit_qr_images(recovered),
                },
                event_key=f"api:confirm_race_recovered:{attempt_id}",
                tiger_payment_id=int(tiger_payment_id),
                tiger_payment_no=str(payment_no) if payment_no is not None else None,
                touch_last_polled=True,
                recover_failed_success=True,
            )
            try:
                repos.force_payment_transaction_success(
                    engine,
                    int(tiger_payment_id),
                    payment=recovered,
                )
            except Exception:
                logger.exception(
                    "QR confirm race tx repair failed tiger_payment_id=%s",
                    tiger_payment_id,
                )
            return recovered

        logger.warning(
            "QR confirm failed attempt_id=%s tiger_payment_id=%s error=%s",
            attempt_id,
            tiger_payment_id,
            exc.message,
        )
        repos.insert_payment_event(
            engine,
            payment_attempt_id=attempt_id,
            source="api",
            status=str(attempt.get("status") or "pending"),
            payload={
                "action": "confirm_api_failed",
                "error": exc.message,
                "status_code": exc.status_code,
                "payload": omit_qr_images(exc.payload),
                "refreshed_payment": omit_qr_images(refreshed) if refreshed else None,
            },
            event_key=f"api:confirm_failed:{attempt_id}:{exc.status_code}",
        )
        repos.update_payment_attempt(
            engine,
            attempt_id,
            error_message=exc.message,
            touch_last_polled=True,
        )
        return payment

    repos.insert_payment_event(
        engine,
        payment_attempt_id=attempt_id,
        source="api",
        status=normalize_status(str((confirm_result.get("data") or {}).get("status") or "pending")),
        payload={
            "action": "confirm_api_response",
            "confirm_response": omit_qr_images(confirm_result.get("raw") or confirm_result),
        },
        event_key=f"api:confirm_response:{attempt_id}",
    )

    confirmed = confirm_result.get("data")
    if isinstance(confirmed, dict) and (confirmed.get("status") or confirmed.get("id")):
        return confirmed
    try:
        return client.get_payment(tiger_payment_id)
    except TigerPayOpenApiError:
        return payment


def poll_attempt_once(
    engine: Engine,
    attempt: dict[str, Any],
    *,
    open_api: TigerPayOpenApiClient | None = None,
) -> dict[str, Any] | None:
    tiger_payment_id = attempt.get("tiger_payment_id")
    if tiger_payment_id is None:
        return None

    client = open_api or get_open_api_client()
    try:
        payment = client.get_payment(tiger_payment_id)
    except TigerPayOpenApiError as exc:
        logger.warning(
            "Poll failed attempt_id=%s tiger_payment_id=%s error=%s",
            attempt.get("id"),
            tiger_payment_id,
            exc.message,
        )
        repos.update_payment_attempt(
            engine,
            str(attempt["id"]),
            error_message=exc.message,
            touch_last_polled=True,
        )
        return None

    payment = _confirm_qr_if_paid(
        engine,
        attempt=attempt,
        payment=payment,
        client=client,
    )
    return reconcile_from_tiger_payment(
        engine,
        payment,
        source="polling",
        event_key=f"polling:{attempt['id']}:{tiger_payment_id}:{payment.get('status')}:{payment.get('updatedAt')}",
        touch_last_polled=True,
    )


def recover_sending_attempts(
    engine: Engine,
    *,
    open_api: TigerPayOpenApiClient | None = None,
) -> list[dict[str, Any]]:
    """Attach or fail `sending` rows that never got a Tiger payment id."""
    settings = get_tiger_pay_settings()
    stale_after = float(settings.tiger_pay_sending_stale_seconds)
    client = open_api or get_open_api_client()
    recovered: list[dict[str, Any]] = []
    now = datetime.now(timezone.utc)

    for attempt in repos.list_sending_without_tiger_id(engine):
        attempt_id = str(attempt.get("id") or "")
        if not attempt_id:
            continue
        payment: dict[str, Any] | None = None
        try:
            payment = client.find_payment_by_ref_no_2(attempt_id)
        except TigerPayOpenApiError as exc:
            logger.warning(
                "Sending recovery lookup failed attempt_id=%s error=%s",
                attempt_id,
                exc.message,
            )
        if payment:
            updated = reconcile_from_tiger_payment(
                engine,
                payment,
                source="polling",
                event_key=f"polling:recover:{attempt_id}:{payment.get('id')}:{payment.get('status')}",
                touch_last_polled=True,
            )
            recovered.append(updated or attempt)
            continue

        created_raw = attempt.get("created_at")
        created_at: datetime | None = None
        if isinstance(created_raw, datetime):
            created_at = created_raw
        elif isinstance(created_raw, str):
            try:
                created_at = datetime.fromisoformat(created_raw)
            except ValueError:
                created_at = None
        if created_at is not None and created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        age = (now - created_at).total_seconds() if created_at is not None else 0.0
        if age < stale_after:
            recovered.append(attempt)
            continue

        repos.update_payment_attempt(
            engine,
            attempt_id,
            status="failed",
            raw_status="failed",
            error_message="create unconfirmed; marked failed after stale timeout",
            touch_last_polled=True,
        )
        repos.insert_payment_event(
            engine,
            payment_attempt_id=attempt_id,
            source="polling",
            status="failed",
            payload={"action": "create_unconfirmed_expired", "age_seconds": age},
            event_key=f"polling:create_unconfirmed_expired:{attempt_id}",
        )
        recovered.append(repos.get_payment_attempt(engine, attempt_id) or attempt)
    return recovered


def recover_active_attempts(
    engine: Engine,
    *,
    open_api: TigerPayOpenApiClient | None = None,
) -> list[dict[str, Any]]:
    epoch = parse_payment_id_epoch(get_tiger_pay_settings().tiger_pay_id_epoch)
    to_poll = [
        *repos.list_active_payment_attempts(engine),
        *repos.list_unknown_attempts_with_tiger_id(engine, created_after=epoch),
    ]
    seen: set[str] = set()
    recovered: list[dict[str, Any]] = []
    for attempt in to_poll:
        attempt_id = str(attempt.get("id") or "")
        if not attempt_id or attempt_id in seen:
            continue
        seen.add(attempt_id)
        updated = poll_attempt_once(engine, attempt, open_api=open_api)
        recovered.append(updated or attempt)
    recovered.extend(recover_sending_attempts(engine, open_api=open_api))
    return recovered
