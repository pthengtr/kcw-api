"""Persistence for expense-cash returns (คืนเงินเบิก)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.engine import Engine

# Amounts in these statuses reserve remaining-return capacity.
# pending is included so two Flex cards cannot both send the full remainder.
RESERVED_STATUSES = ("pending", "awaiting_tiger", "returned")
RETURNABLE_REQUEST_STATUS = "paid"


def _row(row: Any) -> dict[str, Any]:
    mapping = dict(row._mapping)
    amount = mapping.get("amount")
    if isinstance(amount, Decimal):
        mapping["amount"] = float(amount)
    for key in ("id", "source_request_id"):
        if mapping.get(key) is not None:
            mapping[key] = str(mapping[key])
    for key in ("created_at", "updated_at", "returned_at"):
        value = mapping.get(key)
        if isinstance(value, datetime):
            mapping[key] = value.isoformat()
    if mapping.get("short_code") is not None:
        mapping["short_code"] = int(mapping["short_code"])
    return mapping


def create_return(
    engine: Engine,
    *,
    source_request_id: str,
    amount: int | float | Decimal,
    returner_line_user_id: str,
    returner_name: str | None,
) -> dict[str, Any]:
    sql = text(
        """
        insert into public.expense_cash_return (
            source_request_id,
            amount,
            status,
            returner_line_user_id,
            returner_name
        )
        values (
            cast(:source_request_id as uuid),
            :amount,
            'pending',
            :returner_line_user_id,
            :returner_name
        )
        returning *
        """
    )
    with engine.begin() as conn:
        row = conn.execute(
            sql,
            {
                "source_request_id": str(source_request_id),
                "amount": amount,
                "returner_line_user_id": returner_line_user_id,
                "returner_name": returner_name,
            },
        ).fetchone()
    assert row is not None
    return _row(row)


def get_by_id(engine: Engine, return_id: str | UUID) -> dict[str, Any] | None:
    sql = text(
        """
        select * from public.expense_cash_return
        where id = cast(:id as uuid)
        """
    )
    with engine.connect() as conn:
        row = conn.execute(sql, {"id": str(return_id)}).fetchone()
    return _row(row) if row else None


def get_by_payment_attempt_id(
    engine: Engine, payment_attempt_id: str
) -> dict[str, Any] | None:
    sql = text(
        """
        select * from public.expense_cash_return
        where payment_attempt_id = :pid
        order by created_at desc
        limit 1
        """
    )
    with engine.connect() as conn:
        row = conn.execute(sql, {"pid": str(payment_attempt_id)}).fetchone()
    return _row(row) if row else None


def sum_reserved_for_request(
    engine: Engine,
    source_request_id: str,
    *,
    exclude_return_id: str | None = None,
) -> float:
    """Sum of awaiting_tiger + returned amounts for a source advance."""
    if exclude_return_id:
        sql = text(
            """
            select coalesce(sum(amount), 0) as reserved
            from public.expense_cash_return
            where source_request_id = cast(:sid as uuid)
              and status in ('pending', 'awaiting_tiger', 'returned')
              and id <> cast(:exclude_id as uuid)
            """
        )
        params: dict[str, Any] = {
            "sid": str(source_request_id),
            "exclude_id": str(exclude_return_id),
        }
    else:
        sql = text(
            """
            select coalesce(sum(amount), 0) as reserved
            from public.expense_cash_return
            where source_request_id = cast(:sid as uuid)
              and status in ('pending', 'awaiting_tiger', 'returned')
            """
        )
        params = {"sid": str(source_request_id)}
    with engine.connect() as conn:
        row = conn.execute(sql, params).fetchone()
    if not row:
        return 0.0
    value = row[0]
    return float(value) if value is not None else 0.0


def remaining_returnable(
    engine: Engine,
    request_row: dict[str, Any],
    *,
    exclude_return_id: str | None = None,
) -> int:
    try:
        original = int(float(request_row.get("amount") or 0))
    except (TypeError, ValueError):
        original = 0
    reserved = sum_reserved_for_request(
        engine,
        str(request_row["id"]),
        exclude_return_id=exclude_return_id,
    )
    left = original - int(reserved)
    return left if left > 0 else 0


def list_returns_for_request(
    engine: Engine, source_request_id: str, *, limit: int = 50
) -> list[dict[str, Any]]:
    sql = text(
        """
        select * from public.expense_cash_return
        where source_request_id = cast(:sid as uuid)
        order by created_at asc
        limit :limit
        """
    )
    with engine.connect() as conn:
        rows = conn.execute(
            sql, {"sid": str(source_request_id), "limit": limit}
        ).fetchall()
    return [_row(r) for r in rows]


def attach_payment_attempt(
    engine: Engine,
    return_id: str,
    *,
    payment_attempt_id: str,
    expected_status: str = "pending",
) -> dict[str, Any] | None:
    """pending/queued → awaiting_tiger with payment_attempt_id (idempotent if same attempt).

    Queued rows are ``awaiting_tiger`` with ``payment_attempt_id`` null (Railway
    LINE cannot reach LAN Open API; HQ poller attaches the real attempt).
    """
    _ = expected_status  # kept for call-site compatibility
    sql = text(
        """
        update public.expense_cash_return
        set status = 'awaiting_tiger',
            payment_attempt_id = :pid,
            updated_at = now()
        where id = cast(:id as uuid)
          and (
            (
              status in ('pending', 'awaiting_tiger')
              and payment_attempt_id is null
            )
            or (status = 'awaiting_tiger' and payment_attempt_id = :pid)
          )
        returning *
        """
    )
    with engine.begin() as conn:
        row = conn.execute(
            sql,
            {
                "id": str(return_id),
                "pid": payment_attempt_id,
            },
        ).fetchone()
    return _row(row) if row else None


def mark_send_queued(engine: Engine, return_id: str) -> dict[str, Any] | None:
    """pending → awaiting_tiger without payment_attempt_id (HQ poller will Open-API send)."""
    sql = text(
        """
        update public.expense_cash_return
        set status = 'awaiting_tiger',
            updated_at = now()
        where id = cast(:id as uuid)
          and status = 'pending'
          and payment_attempt_id is null
        returning *
        """
    )
    with engine.begin() as conn:
        row = conn.execute(sql, {"id": str(return_id)}).fetchone()
    return _row(row) if row else None


def list_queued_for_tiger_send(
    engine: Engine, *, limit: int = 20
) -> list[dict[str, Any]]:
    """Returns awaiting HQ Open API send (awaiting_tiger, no payment_attempt_id yet)."""
    sql = text(
        """
        select * from public.expense_cash_return
        where status = 'awaiting_tiger'
          and payment_attempt_id is null
        order by updated_at asc
        limit :limit
        """
    )
    with engine.connect() as conn:
        rows = conn.execute(sql, {"limit": int(limit)}).fetchall()
    return [_row(r) for r in rows]


def mark_queued_failed(engine: Engine, return_id: str) -> dict[str, Any] | None:
    """Release a queued send that never got a payment_attempt_id."""
    sql = text(
        """
        update public.expense_cash_return
        set status = 'failed',
            updated_at = now()
        where id = cast(:id as uuid)
          and status = 'awaiting_tiger'
          and payment_attempt_id is null
        returning *
        """
    )
    with engine.begin() as conn:
        row = conn.execute(sql, {"id": str(return_id)}).fetchone()
    return _row(row) if row else None


def mark_returned_by_payment_attempt(
    engine: Engine,
    payment_attempt_id: str,
    *,
    tiger_payment_id: int | None = None,
    tiger_payment_no: str | None = None,
) -> dict[str, Any] | None:
    """Idempotent: awaiting_tiger → returned; already-returned is a no-op fetch."""
    sql = text(
        """
        update public.expense_cash_return
        set status = 'returned',
            returned_at = coalesce(returned_at, now()),
            tiger_payment_id = coalesce(:tiger_payment_id, tiger_payment_id),
            tiger_payment_no = coalesce(:tiger_payment_no, tiger_payment_no),
            updated_at = now()
        where payment_attempt_id = :pid
          and status = 'awaiting_tiger'
        returning *
        """
    )
    with engine.begin() as conn:
        row = conn.execute(
            sql,
            {
                "pid": str(payment_attempt_id),
                "tiger_payment_id": tiger_payment_id,
                "tiger_payment_no": tiger_payment_no,
            },
        ).fetchone()
        if row:
            return _row(row)
        existing = conn.execute(
            text(
                """
                select * from public.expense_cash_return
                where payment_attempt_id = :pid
                order by created_at desc
                limit 1
                """
            ),
            {"pid": str(payment_attempt_id)},
        ).fetchone()
    if existing and str(existing._mapping.get("status") or "") == "returned":
        return _row(existing)
    return None


def mark_failed_or_cancelled(
    engine: Engine,
    payment_attempt_id: str,
    *,
    status: str,
) -> dict[str, Any] | None:
    """Release reserved amount when Tiger cancel/fail (only from awaiting_tiger)."""
    if status not in {"cancelled", "failed"}:
        raise ValueError(f"unsupported release status: {status}")
    sql = text(
        """
        update public.expense_cash_return
        set status = :status,
            updated_at = now()
        where payment_attempt_id = :pid
          and status = 'awaiting_tiger'
        returning *
        """
    )
    with engine.begin() as conn:
        row = conn.execute(
            sql, {"pid": str(payment_attempt_id), "status": status}
        ).fetchone()
    return _row(row) if row else None


def cancel_pending(engine: Engine, return_id: str) -> dict[str, Any] | None:
    sql = text(
        """
        update public.expense_cash_return
        set status = 'cancelled',
            updated_at = now()
        where id = cast(:id as uuid)
          and status = 'pending'
        returning *
        """
    )
    with engine.begin() as conn:
        row = conn.execute(sql, {"id": str(return_id)}).fetchone()
    return _row(row) if row else None


def mark_pending_failed(engine: Engine, return_id: str) -> dict[str, Any] | None:
    sql = text(
        """
        update public.expense_cash_return
        set status = 'failed',
            updated_at = now()
        where id = cast(:id as uuid)
          and status = 'pending'
        returning *
        """
    )
    with engine.begin() as conn:
        row = conn.execute(sql, {"id": str(return_id)}).fetchone()
    return _row(row) if row else None


def claim_return_for_send(
    engine: Engine,
    return_id: str,
    *,
    source_request_id: str,
    amount: int,
) -> dict[str, Any]:
    """Lock source request, re-check remaining, keep row pending until attempt id known.

    Raises ValueError with code-like message keys used by the service layer.
    """
    with engine.begin() as conn:
        req = conn.execute(
            text(
                """
                select * from public.expense_cash_request
                where id = cast(:id as uuid)
                for update
                """
            ),
            {"id": str(source_request_id)},
        ).fetchone()
        if not req:
            raise ValueError("not_found")
        req_map = dict(req._mapping)
        if str(req_map.get("status") or "") != RETURNABLE_REQUEST_STATUS:
            raise ValueError("bad_request_state")

        ret = conn.execute(
            text(
                """
                select * from public.expense_cash_return
                where id = cast(:id as uuid)
                for update
                """
            ),
            {"id": str(return_id)},
        ).fetchone()
        if not ret:
            raise ValueError("not_found")
        ret_map = dict(ret._mapping)
        status = str(ret_map.get("status") or "")
        if status == "returned":
            raise ValueError("already_returned")
        if status == "awaiting_tiger":
            # Already queued for HQ Open API and/or has a live Tiger attempt.
            return _row(ret)
        if status not in {"pending", "awaiting_tiger"}:
            raise ValueError("bad_return_state")

        reserved = conn.execute(
            text(
                """
                select coalesce(sum(amount), 0)
                from public.expense_cash_return
                where source_request_id = cast(:sid as uuid)
                  and status in ('pending', 'awaiting_tiger', 'returned')
                  and id <> cast(:rid as uuid)
                """
            ),
            {
                "sid": str(source_request_id),
                "rid": str(return_id),
            },
        ).scalar()
        original = int(float(req_map.get("amount") or 0))
        remaining = original - int(float(reserved or 0))
        if int(amount) > remaining:
            raise ValueError("over_return")

        return _row(ret)
