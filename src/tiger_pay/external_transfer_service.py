"""Companion โอนนอกระบบ: bill paid by transfer outside Tiger box / cloud QR.

Ops attach a bank slip image. AI reads the transferred amount and compares it
with the POS bill amount. A mismatch (or an unreadable / unavailable AI) is
**warn only**: the record is still saved and carries a flag that the Companion,
the daily report and search all show.
"""

from __future__ import annotations

import hashlib
import logging
import os
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from src.companion.bill_mapping import BANGKOK_TZ
from src.companion.bills import get_open_bill
from src.tiger_pay import bill_lock, cloud_qr_repos, external_transfer_repos, repos, tr_transfer_qr_repos
from src.tiger_pay.submitter import normalize_submitter

logger = logging.getLogger("kcw.tiger_pay.external_transfer")

EXTERNAL_TRANSFER_PAYMENT_TYPE = "external_transfer"
EXTERNAL_TRANSFER_STATUS_RECORDED = external_transfer_repos.STATUS_RECORDED

MAX_SLIP_BYTES = 10 * 1024 * 1024
_ALLOWED_TYPES = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
_STORAGE_PREFIX = "public/tiger_pay/external_transfer"


class ExternalTransferError(Exception):
    def __init__(
        self,
        message: str,
        *,
        code: str = "external_transfer_error",
        details: dict[str, Any] | None = None,
    ) -> None:
        self.message = message
        self.code = code
        self.details = details or {}
        super().__init__(message)


def transfer_eligible_tender(tender: str | None) -> bool:
    """Which Part9 tenders may be recorded as an external transfer.

    Transition: everything (cash, chk, mixed, unknown). Tighten here later;
    the Companion UI mirrors this in ``transferEligibleTender()``.
    """
    return True


def new_external_transfer_id() -> str:
    return uuid.uuid4().hex[:20]


def is_admin_confirmed(row: dict[str, Any] | None) -> bool:
    return bool(row and row.get("admin_confirmed_at"))


def is_flagged(row: dict[str, Any] | None) -> bool:
    """True when ops/finance should look at this record again."""
    if not row or row.get("status") != EXTERNAL_TRANSFER_STATUS_RECORDED:
        return False
    if is_admin_confirmed(row):
        return False
    return (not row.get("amount_match")) or str(row.get("ai_status") or "ok") != "ok"


def slip_public_url(path: str | None) -> str | None:
    if not path:
        return None
    from src.pay_notes.storage import public_url

    return public_url(path)


def public_external_transfer(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    out = dict(row)
    out["slip_url"] = slip_public_url(out.get("slip_path"))
    out["admin_confirmed"] = is_admin_confirmed(out)
    out["flagged"] = is_flagged(out)
    return out


def _verify_slip(
    image_bytes: bytes,
    content_type: str,
    *,
    expected_amount: float,
) -> dict[str, Any]:
    """Run the slip AI; never raises. Returns normalized verification dict."""
    from src.pay_notes.ai_vision import verify_payment_from_image
    from src.pay_notes.config import get_pay_notes_settings

    settings = get_pay_notes_settings()
    if not settings.ai_available:
        return {
            "ai_status": "unavailable",
            "slip_amount": None,
            "amount_match": False,
            "amount_diff": None,
            "confidence": None,
            "transfer_date": None,
            "reference": None,
            "warnings": ["AI ตรวจสลิปไม่พร้อมใช้งาน"],
        }
    model = (
        os.getenv("TIGER_EXTERNAL_TRANSFER_AI_MODEL") or settings.pay_notes_ai_model
    ).strip()
    try:
        result = verify_payment_from_image(
            image_bytes,
            content_type,
            expected_amount=expected_amount,
            model=model or None,
            timeout=settings.pay_notes_ai_timeout_seconds,
        )
    except Exception:
        logger.exception("external transfer slip AI failed")
        return {
            "ai_status": "unavailable",
            "slip_amount": None,
            "amount_match": False,
            "amount_diff": None,
            "confidence": None,
            "transfer_date": None,
            "reference": None,
            "warnings": ["AI ตรวจสลิปไม่สำเร็จ"],
        }

    extracted = float(result.get("extracted_amount") or 0)
    warnings = [str(w) for w in (result.get("warnings") or []) if str(w).strip()]
    if extracted <= 0:
        return {
            "ai_status": "unreadable",
            "slip_amount": None,
            "amount_match": False,
            "amount_diff": None,
            "confidence": result.get("confidence") or "low",
            "transfer_date": result.get("transfer_date") or None,
            "reference": result.get("reference") or None,
            "warnings": warnings or ["อ่านยอดจากสลิปไม่ได้"],
        }
    match = bool(result.get("match"))
    if not match:
        warnings.append(
            f"ยอดสลิป {extracted:,.2f} ไม่ตรงกับยอดบิล {expected_amount:,.2f}"
        )
    return {
        "ai_status": "ok",
        "slip_amount": extracted,
        "amount_match": match,
        "amount_diff": float(result.get("difference") or 0),
        "confidence": result.get("confidence"),
        "transfer_date": result.get("transfer_date") or None,
        "reference": result.get("reference") or None,
        "warnings": warnings,
    }


def _upload_slip(
    transfer_id: str,
    image_bytes: bytes,
    content_type: str,
) -> str:
    from src.pay_notes.db import get_pay_notes_supabase_client
    from src.pay_notes.storage import upload_bytes

    ext = _ALLOWED_TYPES.get(content_type, ".jpg")
    day = datetime.now(BANGKOK_TZ).date().isoformat()
    path = f"{_STORAGE_PREFIX}/{day}/{transfer_id}{ext}"
    try:
        client = get_pay_notes_supabase_client()
        return upload_bytes(client, path, image_bytes, content_type=content_type)
    except Exception as exc:
        logger.exception("external transfer slip upload failed")
        raise ExternalTransferError(
            "อัปโหลดสลิปไม่สำเร็จ",
            code="slip_upload_failed",
        ) from exc


def _assert_bill_open_for_transfer(
    engine: Engine, pos_bill_id: str, *, allow_pending_tr_qr: bool = False
) -> None:
    if external_transfer_repos.get_recorded_external_transfer_for_bill(
        engine, pos_bill_id
    ):
        raise ExternalTransferError(
            "บิลนี้บันทึกโอนนอกระบบแล้ว",
            code="payment_already_completed",
        )
    if repos.get_successful_attempt_for_bill(engine, pos_bill_id):
        raise ExternalTransferError(
            "บิลนี้ชำระผ่าน Tiger แล้ว",
            code="payment_already_completed",
        )
    if repos.get_active_attempt_for_bill(engine, pos_bill_id):
        raise ExternalTransferError(
            "บิลนี้มีรายการชำระที่ตู้ Tiger ค้างอยู่",
            code="active_attempt_exists",
        )
    if cloud_qr_repos.get_blocking_cloud_qr_for_bill(engine, pos_bill_id):
        raise ExternalTransferError(
            "บิลนี้มี QR ออนไลน์อยู่แล้ว",
            code="payment_already_completed",
        )
    if not allow_pending_tr_qr and tr_transfer_qr_repos.has_pending_tr_qr(
        engine, pos_bill_id
    ):
        raise ExternalTransferError(
            "บิลนี้มี QR โอนบิล TR รอหลักฐานการชำระ กรุณายกเลิก QR ก่อน",
            code="active_attempt_exists",
        )


def record_external_transfer(
    engine: Engine,
    pos_bill_id: str,
    *,
    image_bytes: bytes,
    content_type: str | None,
    note: str | None = None,
    submitted_by: str | None = None,
    submitted_by_name: str | None = None,
    tr_qr: dict[str, Any] | None = None,
) -> dict[str, Any]:
    submitted_by, submitted_by_name = normalize_submitter(
        line_user_id=submitted_by,
        display_name=submitted_by_name,
    )

    mime = (content_type or "").split(";")[0].strip().lower()
    if mime not in _ALLOWED_TYPES:
        raise ExternalTransferError(
            "ต้องเป็นรูป JPG, PNG หรือ WebP", code="invalid_image"
        )
    if not image_bytes:
        raise ExternalTransferError("ไฟล์รูปว่าง", code="invalid_image")
    if len(image_bytes) > MAX_SLIP_BYTES:
        raise ExternalTransferError(
            "รูปใหญ่เกิน 10 MB", code="invalid_image"
        )

    try:
        lock_token = bill_lock.acquire_bill_process_lock(
            engine,
            pos_bill_id,
            action="external_transfer",
            submitted_by=submitted_by,
            submitted_by_name=submitted_by_name,
        )
    except bill_lock.BillProcessBusy as exc:
        raise ExternalTransferError(
            exc.message, code="bill_processing", details=exc.holder
        ) from exc

    try:
        return _record_external_transfer_locked(
            engine,
            pos_bill_id,
            image_bytes=image_bytes,
            mime=mime,
            note=note,
            submitted_by=submitted_by,
            submitted_by_name=submitted_by_name,
            tr_qr=tr_qr,
        )
    finally:
        bill_lock.release_bill_process_lock(engine, pos_bill_id, lock_token)


def _record_external_transfer_locked(
    engine: Engine,
    pos_bill_id: str,
    *,
    image_bytes: bytes,
    mime: str,
    note: str | None,
    submitted_by: str | None,
    submitted_by_name: str | None,
    tr_qr: dict[str, Any] | None = None,
) -> dict[str, Any]:
    bill = get_open_bill(pos_bill_id)
    if bill is None:
        raise ExternalTransferError("ไม่พบบิล POS", code="bill_not_found")
    if bill.canceled:
        raise ExternalTransferError(
            "บิลนี้ถูกยกเลิกใน PARTS9 แล้ว ห้ามบันทึกโอนนอกระบบ",
            code="bill_canceled",
        )
    if bill.kind == "payout":
        raise ExternalTransferError(
            "CN payout bills use voucher cash-return, not payment",
            code="not_collect_bill",
        )
    if tr_qr is None and not transfer_eligible_tender(bill.pos_tender()):
        raise ExternalTransferError(
            "Bill tender is not eligible for external transfer",
            code="tender_not_eligible",
        )
    guard = {"allow_pending_tr_qr": True} if tr_qr else {}
    _assert_bill_open_for_transfer(engine, pos_bill_id, **guard)
    # Evidence is checked against the amount printed on the QR.
    expected = Decimal(str(tr_qr["amount"] if tr_qr else bill.amount))

    sha = hashlib.sha256(image_bytes).hexdigest()
    verification = _verify_slip(
        image_bytes, mime, expected_amount=float(expected)
    )
    warnings = list(verification["warnings"])
    duplicate = external_transfer_repos.find_by_slip_sha256(engine, sha)
    if duplicate:
        warnings.append(
            f"สลิปนี้เคยใช้กับบิล {duplicate.get('pos_bill_number')} แล้ว"
        )

    transfer_id = new_external_transfer_id()
    slip_path = _upload_slip(transfer_id, image_bytes, mime)

    clean_note = (note or "").strip()[:500] or None
    # Slip AI and upload take seconds. A cash send can finish its free-bill
    # check in that window, so re-check immediately before the durable insert.
    _assert_bill_open_for_transfer(engine, pos_bill_id, **guard)
    try:
        row = external_transfer_repos.create_external_transfer(
            engine,
            transfer_id=transfer_id,
            pos_bill_id=bill.id,
            pos_bill_number=bill.bill_number,
            bill_amount=expected,
            slip_amount=verification["slip_amount"],
            amount_match=verification["amount_match"],
            amount_diff=verification["amount_diff"],
            ai_status=verification["ai_status"],
            ai_confidence=verification["confidence"],
            ai_transfer_date=verification["transfer_date"],
            ai_reference=verification["reference"],
            ai_warnings=warnings,
            slip_path=slip_path,
            slip_sha256=sha,
            note=clean_note,
            submitted_by=submitted_by,
            submitted_by_name=submitted_by_name,
            **({"tr_qr_id": tr_qr["id"]} if tr_qr else {}),
        )
    except external_transfer_repos.TrQrNotPending as exc:
        raise ExternalTransferError(
            "QR นี้ถูกบันทึกหรือยกเลิกไปแล้ว", code="not_active"
        ) from exc
    except IntegrityError as exc:
        raise ExternalTransferError(
            "บิลนี้บันทึกโอนนอกระบบแล้ว",
            code="payment_already_completed",
        ) from exc

    return {
        "external_transfer": public_external_transfer(row),
        "verification": {
            "ai_status": verification["ai_status"],
            "slip_amount": verification["slip_amount"],
            "bill_amount": float(expected),
            "amount_match": verification["amount_match"],
            "amount_diff": verification["amount_diff"],
            "warnings": warnings,
        },
    }


def get_external_transfer_detail(engine: Engine, transfer_id: str) -> dict[str, Any]:
    row = external_transfer_repos.get_external_transfer(engine, transfer_id)
    if not row:
        raise ExternalTransferError(
            "External transfer not found", code="not_found"
        )
    return {"external_transfer": public_external_transfer(row)}


def cancel_external_transfer(
    engine: Engine,
    transfer_id: str,
    *,
    reason: str | None,
    submitted_by: str | None = None,
    submitted_by_name: str | None = None,
) -> dict[str, Any]:
    cleaned = (reason or "").strip()
    if not cleaned:
        raise ExternalTransferError("ต้องระบุเหตุผลที่ยกเลิก", code="reason_required")
    submitted_by, submitted_by_name = normalize_submitter(
        line_user_id=submitted_by,
        display_name=submitted_by_name,
    )
    existing = external_transfer_repos.get_external_transfer(engine, transfer_id)
    if not existing:
        raise ExternalTransferError(
            "External transfer not found", code="not_found"
        )
    updated = external_transfer_repos.cancel_external_transfer_row(
        engine,
        transfer_id,
        reason=cleaned[:500],
        cancelled_by=submitted_by,
        cancelled_by_name=submitted_by_name,
    )
    if updated is None:
        raise ExternalTransferError(
            "External transfer already cancelled", code="already_cancelled"
        )
    return {"external_transfer": public_external_transfer(updated)}


def confirm_external_transfer(
    engine: Engine,
    transfer_id: str,
    *,
    note: str | None,
    submitted_by: str | None = None,
    submitted_by_name: str | None = None,
) -> dict[str, Any]:
    """Admin confirms a flagged transfer after checking the bank account.

    Does not attach a new slip, create a payment row, or change bill_amount.
    Original slip evidence and the AI result stay on the same recorded row.
    """
    cleaned = (note or "").strip()
    if not cleaned:
        raise ExternalTransferError(
            "ต้องระบุหมายเหตุในการยืนยัน", code="note_required"
        )
    submitted_by, submitted_by_name = normalize_submitter(
        line_user_id=submitted_by,
        display_name=submitted_by_name,
    )
    existing = external_transfer_repos.get_external_transfer(engine, transfer_id)
    if not existing:
        raise ExternalTransferError(
            "External transfer not found", code="not_found"
        )
    if existing.get("status") != EXTERNAL_TRANSFER_STATUS_RECORDED:
        raise ExternalTransferError(
            "รายการโอนนี้ถูกยกเลิกแล้ว", code="already_cancelled"
        )
    if is_admin_confirmed(existing):
        raise ExternalTransferError(
            "รายการนี้แอดมินตรวจสอบแล้ว", code="already_confirmed"
        )
    if not is_flagged(existing):
        raise ExternalTransferError(
            "รายการนี้ไม่ได้อยู่ในคิวรอตรวจ", code="not_flagged"
        )
    updated = external_transfer_repos.confirm_external_transfer_row(
        engine,
        transfer_id,
        note=cleaned[:500],
        confirmed_by=submitted_by,
        confirmed_by_name=submitted_by_name,
    )
    if updated is None:
        raise ExternalTransferError(
            "รายการนี้แอดมินตรวจสอบแล้ว", code="already_confirmed"
        )
    return {"external_transfer": public_external_transfer(updated)}


def search_external_transfers(
    engine: Engine,
    *,
    query: str | None = None,
    from_day=None,
    to_day=None,
    flagged_only: bool = False,
    page: int = 1,
    page_size: int = 50,
    category: str | None = None,
) -> dict[str, Any]:
    result = external_transfer_repos.search_external_transfers(
        engine,
        query=query,
        from_day=from_day,
        to_day=to_day,
        flagged_only=flagged_only,
        page=page,
        page_size=page_size,
        **({"category": category} if category else {}),
    )
    result["items"] = [public_external_transfer(row) for row in result["items"]]
    return result
