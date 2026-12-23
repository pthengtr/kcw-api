"""Per-bill processing lock for Companion cash, QR, cloud QR, and slip transfer.

Cash/QR send and slip recording both check that a bill is free, then spend
seconds on Tiger or slip AI before they write the durable row. Without a lock,
two operators can pass that check together and both payments land on one bill.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

logger = logging.getLogger("kcw.tiger_pay.bill_lock")

# Slip AI defaults to 45s; keep the lease longer than one Companion request.
LOCK_TTL_SECONDS = 180

BUSY_MESSAGE = "บิลนี้กำลังถูกทำรายการอยู่ กรุณารอสักครู่"


class BillProcessBusy(Exception):
    def __init__(self, message: str = BUSY_MESSAGE, *, holder: dict[str, Any] | None = None) -> None:
        self.message = message
        self.holder = holder or {}
        super().__init__(message)


def acquire_bill_process_lock(
    engine: Engine,
    pos_bill_id: str,
    *,
    action: str,
    submitted_by: str | None = None,
    submitted_by_name: str | None = None,
) -> str | None:
    """Take the bill lock. Returns a token, or None if the lock table is unavailable.

    Raises BillProcessBusy when another request already holds the bill.
    """
    token = uuid.uuid4().hex
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    delete from tiger_pay.bill_process_lock
                    where pos_bill_id = :pos_bill_id
                      and expires_at < now()
                    """
                ),
                {"pos_bill_id": pos_bill_id},
            )
            inserted = conn.execute(
                text(
                    """
                    insert into tiger_pay.bill_process_lock (
                        pos_bill_id, lock_token, action,
                        locked_by, locked_by_name, expires_at
                    )
                    values (
                        :pos_bill_id, :lock_token, :action,
                        :locked_by, :locked_by_name,
                        now() + (:ttl_seconds * interval '1 second')
                    )
                    on conflict (pos_bill_id) do nothing
                    returning lock_token
                    """
                ),
                {
                    "pos_bill_id": pos_bill_id,
                    "lock_token": token,
                    "action": action,
                    "locked_by": submitted_by,
                    "locked_by_name": submitted_by_name,
                    "ttl_seconds": LOCK_TTL_SECONDS,
                },
            ).first()
            if inserted is not None:
                return token
            holder_row = conn.execute(
                text(
                    """
                    select action, locked_by_name, created_at
                    from tiger_pay.bill_process_lock
                    where pos_bill_id = :pos_bill_id
                    """
                ),
                {"pos_bill_id": pos_bill_id},
            ).first()
    except BillProcessBusy:
        raise
    except Exception:
        # Keep the till usable if the lock table is not migrated yet.
        logger.exception("bill process lock unavailable bill=%s", pos_bill_id)
        return None

    holder: dict[str, Any] = {}
    if holder_row is not None:
        mapping = holder_row._mapping
        holder = {
            "action": mapping.get("action"),
            "locked_by_name": mapping.get("locked_by_name"),
        }
    raise BillProcessBusy(holder=holder)


def release_bill_process_lock(
    engine: Engine, pos_bill_id: str, lock_token: str | None
) -> None:
    if not lock_token:
        return
    try:
        with engine.begin() as conn:
            conn.execute(
                text(
                    """
                    delete from tiger_pay.bill_process_lock
                    where pos_bill_id = :pos_bill_id
                      and lock_token = :lock_token
                    """
                ),
                {"pos_bill_id": pos_bill_id, "lock_token": lock_token},
            )
    except Exception:
        logger.exception("bill process lock release failed bill=%s", pos_bill_id)
