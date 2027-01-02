"""Companion QR โอนบิล TR (K SHOP).

A generated QR stays pending and holds the bill. It becomes paid only when
staff attach payment evidence, stored as an external_transfer row.
"""

from __future__ import annotations

import logging
import uuid
from contextlib import contextmanager
from typing import Any

from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError

from src.companion.bills import get_open_bill
from src.companion.config import get_companion_bill_settings
from src.tiger_pay import bill_lock, external_transfer_repos, tr_transfer_qr_repos
from src.tiger_pay import external_transfer_service as ext
from src.tiger_pay.external_transfer_service import ExternalTransferError
from src.tiger_pay.kshop_qr import build_kshop_payload, quantize_amount, render_kshop_card
from src.tiger_pay.submitter import normalize_submitter

logger = logging.getLogger("kcw.tiger_pay.tr_transfer_qr")

TR_QR_PAYMENT_TYPE = "tr_qr"
TR_QR_PENDING_MESSAGE = "บิลนี้มี QR โอนบิล TR รอหลักฐานการชำระ กรุณายกเลิก QR ก่อน"


def public_tr_qr(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    out = {k: v for k, v in row.items() if k != "qr_payload"}
    out["payee_name"] = get_companion_bill_settings().kshop_qr_payee_name
    out["image_url"] = (
        f"/companion/tr-qr/{row['id']}/image.png"
        if row.get("status") == tr_transfer_qr_repos.STATUS_PENDING
        else None
    )
    return out


@contextmanager
def _locked(engine, pos_bill_id, submitted_by, submitted_by_name):
    try:
        token = bill_lock.acquire_bill_process_lock(
            engine,
            pos_bill_id,
            action="tr_qr",
            submitted_by=submitted_by,
            submitted_by_name=submitted_by_name,
        )
    except bill_lock.BillProcessBusy as exc:
        raise ExternalTransferError(
            exc.message, code="bill_processing", details=exc.holder
        ) from exc
    try:
        yield
    finally:
        bill_lock.release_bill_process_lock(engine, pos_bill_id, token)


def _require(engine: Engine, qr_id: str) -> dict[str, Any]:
    row = tr_transfer_qr_repos.get_tr_qr(engine, qr_id)
    if not row:
        raise ExternalTransferError("ไม่พบ QR นี้", code="not_found")
    return row


def _require_pending(row: dict[str, Any]) -> None:
    if row.get("status") == tr_transfer_qr_repos.STATUS_PAID:
        raise ExternalTransferError(
            "QR นี้บันทึกชำระแล้ว", code="payment_already_completed"
        )
    if row.get("status") != tr_transfer_qr_repos.STATUS_PENDING:
        raise ExternalTransferError("QR นี้ถูกยกเลิกแล้ว", code="already_cancelled")


def create_tr_qr(
    engine: Engine,
    pos_bill_id: str,
    *,
    submitted_by: str | None = None,
    submitted_by_name: str | None = None,
) -> dict[str, Any]:
    submitted_by, submitted_by_name = normalize_submitter(
        line_user_id=submitted_by, display_name=submitted_by_name
    )
    with _locked(engine, pos_bill_id, submitted_by, submitted_by_name):
        bill = get_open_bill(pos_bill_id)
        if bill is None:
            raise ExternalTransferError("ไม่พบบิล POS", code="bill_not_found")
        if bill.canceled:
            raise ExternalTransferError(
                "บิลนี้ถูกยกเลิกใน PARTS9 แล้ว", code="bill_canceled"
            )
        existing = tr_transfer_qr_repos.get_pending_tr_qr_for_bill(engine, bill.id)
        if existing:
            return {"tr_qr": public_tr_qr(existing)}
        if not bill.is_tr_transfer():
            raise ExternalTransferError(
                "ใช้ได้เฉพาะบิล TR ที่บันทึกเป็นเงินโอน (CHKAMT) ใน PARTS9",
                code="tender_not_eligible",
            )
        ext._assert_bill_open_for_transfer(engine, bill.id)
        amount = quantize_amount(bill.chk_amt)
        try:
            payload = build_kshop_payload(amount)
        except ValueError as exc:
            logger.exception("K SHOP QR build failed")
            raise ExternalTransferError(
                "สร้าง QR ไม่สำเร็จ กรุณาตรวจสอบการตั้งค่า K SHOP QR",
                code="tr_qr_not_configured",
            ) from exc
        try:
            row = tr_transfer_qr_repos.create_tr_qr(
                engine,
                qr_id=uuid.uuid4().hex[:20],
                pos_bill_id=bill.id,
                pos_bill_number=bill.bill_number,
                amount=amount,
                qr_payload=payload,
                submitted_by=submitted_by,
                submitted_by_name=submitted_by_name,
            )
        except IntegrityError as exc:
            raise ExternalTransferError(
                "บิลนี้มี QR โอนบิล TR อยู่แล้ว", code="active_attempt_exists"
            ) from exc
    return {"tr_qr": public_tr_qr(row)}


def get_tr_qr_detail(engine: Engine, qr_id: str) -> dict[str, Any]:
    row = _require(engine, qr_id)
    transfer = None
    if row.get("external_transfer_id"):
        transfer = external_transfer_repos.get_external_transfer(
            engine, row["external_transfer_id"]
        )
    return {
        "tr_qr": public_tr_qr(row),
        "external_transfer": ext.public_external_transfer(transfer),
    }


def get_tr_qr_image(engine: Engine, qr_id: str) -> tuple[bytes, str]:
    row = _require(engine, qr_id)
    _require_pending(row)
    png = render_kshop_card(
        row["qr_payload"], bill_number=row["pos_bill_number"], amount=row["amount"]
    )
    return png, f"QR-{row['pos_bill_number']}.png"


def record_tr_qr_evidence(
    engine: Engine,
    qr_id: str,
    *,
    image_bytes: bytes,
    content_type: str | None,
    note: str | None = None,
    submitted_by: str | None = None,
    submitted_by_name: str | None = None,
) -> dict[str, Any]:
    row = _require(engine, qr_id)
    _require_pending(row)
    result = ext.record_external_transfer(
        engine,
        row["pos_bill_id"],
        image_bytes=image_bytes,
        content_type=content_type,
        note=note,
        submitted_by=submitted_by,
        submitted_by_name=submitted_by_name,
        tr_qr=row,
    )
    result["tr_qr"] = public_tr_qr(tr_transfer_qr_repos.get_tr_qr(engine, qr_id))
    return result


def cancel_tr_qr(
    engine: Engine,
    qr_id: str,
    *,
    reason: str | None,
    submitted_by: str | None = None,
    submitted_by_name: str | None = None,
) -> dict[str, Any]:
    cleaned = (reason or "").strip()
    if not cleaned:
        raise ExternalTransferError("ต้องระบุเหตุผลที่ยกเลิก", code="reason_required")
    submitted_by, submitted_by_name = normalize_submitter(
        line_user_id=submitted_by, display_name=submitted_by_name
    )
    row = _require(engine, qr_id)
    _require_pending(row)
    with _locked(engine, row["pos_bill_id"], submitted_by, submitted_by_name):
        updated = tr_transfer_qr_repos.cancel_pending_tr_qr(
            engine,
            qr_id,
            reason=cleaned[:500],
            cancelled_by=submitted_by,
            cancelled_by_name=submitted_by_name,
        )
        if updated is None:
            _require_pending(_require(engine, qr_id))
            raise ExternalTransferError("ยกเลิก QR ไม่สำเร็จ", code="not_active")
    return {"tr_qr": public_tr_qr(updated)}
