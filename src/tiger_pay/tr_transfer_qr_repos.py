from __future__ import annotations

import logging
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

logger = logging.getLogger("kcw.tiger_pay.tr_transfer_qr")

STATUS_PENDING = "pending"
STATUS_PAID = "paid"
STATUS_CANCELLED = "cancelled"


def _row(row: Any) -> dict[str, Any]:
    out = dict(row._mapping)
    for key, value in out.items():
        if isinstance(value, Decimal):
            out[key] = float(value)
        elif isinstance(value, datetime):
            out[key] = value.isoformat()
    return out


def create_tr_qr(
    engine: Engine,
    *,
    qr_id: str,
    pos_bill_id: str,
    pos_bill_number: str,
    amount: Decimal,
    qr_payload: str,
    submitted_by: str | None,
    submitted_by_name: str | None,
) -> dict[str, Any]:
    sql = text(
        """
        insert into tiger_pay.tr_transfer_qr (
            id, pos_bill_id, pos_bill_number, amount, qr_payload,
            submitted_by, submitted_by_name
        )
        values (:id, :pos_bill_id, :pos_bill_number, :amount, :qr_payload,
                :submitted_by, :submitted_by_name)
        returning *
        """
    )
    with engine.begin() as conn:
        row = conn.execute(
            sql,
            {
                "id": qr_id,
                "pos_bill_id": pos_bill_id,
                "pos_bill_number": pos_bill_number,
                "amount": str(amount),
                "qr_payload": qr_payload,
                "submitted_by": submitted_by,
                "submitted_by_name": submitted_by_name,
            },
        ).one()
    return _row(row)


def get_tr_qr(engine: Engine, qr_id: str) -> dict[str, Any] | None:
    with engine.connect() as conn:
        row = conn.execute(
            text("select * from tiger_pay.tr_transfer_qr where id = :id"),
            {"id": qr_id},
        ).first()
    return _row(row) if row else None


def get_pending_tr_qr_for_bill(engine: Engine, pos_bill_id: str) -> dict[str, Any] | None:
    with engine.connect() as conn:
        row = conn.execute(
            text(
                """
                select * from tiger_pay.tr_transfer_qr
                where pos_bill_id = :pos_bill_id and status = 'pending'
                limit 1
                """
            ),
            {"pos_bill_id": pos_bill_id},
        ).first()
    return _row(row) if row else None


def list_pending_by_bill_ids(engine: Engine, bill_ids: list[str]) -> dict[str, dict[str, Any]]:
    if not bill_ids:
        return {}
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                select * from tiger_pay.tr_transfer_qr
                where pos_bill_id = any(:bill_ids) and status = 'pending'
                """
            ),
            {"bill_ids": list(bill_ids)},
        ).fetchall()
    return {str(r._mapping["pos_bill_id"]): _row(r) for r in rows}


def list_pending_bill_ids(engine: Engine, limit: int = 50) -> list[str]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                select pos_bill_id from tiger_pay.tr_transfer_qr
                where status = 'pending'
                order by created_at desc limit :limit
                """
            ),
            {"limit": limit},
        ).fetchall()
    return [str(r[0]) for r in rows]


def cancel_pending_tr_qr(
    engine: Engine,
    qr_id: str,
    *,
    reason: str,
    cancelled_by: str | None,
    cancelled_by_name: str | None,
) -> dict[str, Any] | None:
    with engine.begin() as conn:
        row = conn.execute(
            text(
                """
                update tiger_pay.tr_transfer_qr
                set status = 'cancelled', cancelled_at = now(),
                    cancelled_by = :cancelled_by,
                    cancelled_by_name = :cancelled_by_name,
                    cancel_reason = :reason
                where id = :id and status = 'pending'
                returning *
                """
            ),
            {
                "id": qr_id,
                "reason": reason,
                "cancelled_by": cancelled_by,
                "cancelled_by_name": cancelled_by_name,
            },
        ).first()
    return _row(row) if row else None


def has_pending_tr_qr(engine: Engine, pos_bill_id: str) -> bool:
    """Guard for other payment paths. Fails open like the transfer guard."""
    try:
        return get_pending_tr_qr_for_bill(engine, pos_bill_id) is not None
    except Exception:
        logger.exception("TR QR guard lookup failed bill=%s", pos_bill_id)
        return False
