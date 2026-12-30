"""Persist TAR transfer confirmations and reminder sends."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import text

BRANCHES = ("hq", "syp")


def _amount(value) -> Decimal:
    if value is None:
        return Decimal("0")
    return Decimal(str(value))


def _row(mapping) -> dict:
    bill_date = mapping["bill_date"]
    if isinstance(bill_date, datetime):
        bill_date = bill_date.date()
    return {
        "bill_date": bill_date,
        "branch": mapping["branch"],
        "amount": _amount(mapping["amount"]),
        "confirmed_at": mapping["confirmed_at"],
        "confirmed_by_line_user_id": mapping["confirmed_by_line_user_id"],
        "confirmed_by_name": mapping["confirmed_by_name"],
    }


def ensure_day(engine, bill_date: date, hq_amount, syp_amount) -> None:
    """Insert HQ/SYP rows for a bill date. Existing snapshots stay unchanged."""
    amounts = {"hq": _amount(hq_amount), "syp": _amount(syp_amount)}
    with engine.begin() as conn:
        for branch in BRANCHES:
            conn.execute(
                text(
                    """
                    insert into ops.tar_transfer_confirm (bill_date, branch, amount)
                    values (:bill_date, :branch, :amount)
                    on conflict (bill_date, branch) do nothing
                    """
                ),
                {
                    "bill_date": bill_date,
                    "branch": branch,
                    "amount": amounts[branch],
                },
            )


def list_day(engine, bill_date: date) -> list[dict]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                select bill_date, branch, amount, confirmed_at,
                       confirmed_by_line_user_id, confirmed_by_name
                from ops.tar_transfer_confirm
                where bill_date = :bill_date
                order by branch
                """
            ),
            {"bill_date": bill_date},
        ).mappings().all()
    return [_row(row) for row in rows]


def list_pending(engine) -> list[dict]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                select bill_date, branch, amount, confirmed_at,
                       confirmed_by_line_user_id, confirmed_by_name
                from ops.tar_transfer_confirm
                where confirmed_at is null
                order by bill_date, branch
                """
            )
        ).mappings().all()
    return [_row(row) for row in rows]


def get_item(engine, bill_date: date, branch: str) -> dict | None:
    with engine.connect() as conn:
        row = conn.execute(
            text(
                """
                select bill_date, branch, amount, confirmed_at,
                       confirmed_by_line_user_id, confirmed_by_name
                from ops.tar_transfer_confirm
                where bill_date = :bill_date and branch = :branch
                """
            ),
            {"bill_date": bill_date, "branch": branch},
        ).mappings().first()
    return _row(row) if row else None


def confirm_item(
    engine,
    bill_date: date,
    branch: str,
    *,
    line_user_id: str,
    display_name: str,
    confirmed_at: datetime,
) -> dict | None:
    """Mark one branch confirmed. Returns the row, or None if it does not exist."""
    with engine.begin() as conn:
        row = conn.execute(
            text(
                """
                update ops.tar_transfer_confirm
                set confirmed_at = :confirmed_at,
                    confirmed_by_line_user_id = :line_user_id,
                    confirmed_by_name = :display_name
                where bill_date = :bill_date
                  and branch = :branch
                  and confirmed_at is null
                returning bill_date, branch, amount, confirmed_at,
                          confirmed_by_line_user_id, confirmed_by_name
                """
            ),
            {
                "bill_date": bill_date,
                "branch": branch,
                "confirmed_at": confirmed_at,
                "line_user_id": line_user_id,
                "display_name": display_name,
            },
        ).mappings().first()
        if row:
            return _row(row)
        existing = conn.execute(
            text(
                """
                select bill_date, branch, amount, confirmed_at,
                       confirmed_by_line_user_id, confirmed_by_name
                from ops.tar_transfer_confirm
                where bill_date = :bill_date and branch = :branch
                """
            ),
            {"bill_date": bill_date, "branch": branch},
        ).mappings().first()
    return _row(existing) if existing else None


def notice_sent(engine, send_day: date, kind: str) -> bool:
    with engine.connect() as conn:
        row = conn.execute(
            text(
                """
                select 1
                from ops.tar_transfer_notice
                where send_day = :send_day and kind = :kind
                """
            ),
            {"send_day": send_day, "kind": kind},
        ).first()
    return row is not None


def mark_notice(engine, send_day: date, kind: str) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                insert into ops.tar_transfer_notice (send_day, kind)
                values (:send_day, :kind)
                on conflict (send_day, kind) do nothing
                """
            ),
            {"send_day": send_day, "kind": kind},
        )
