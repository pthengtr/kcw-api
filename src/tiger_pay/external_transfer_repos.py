from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

STATUS_RECORDED = "recorded"
STATUS_CANCELLED = "cancelled"
CATEGORY_EXTERNAL = "external"
CATEGORY_TR_QR = "tr_qr"


class TrQrNotPending(Exception):
    """The TR QR was paid or cancelled before evidence was saved."""


def is_tr_qr(row: dict[str, Any] | None) -> bool:
    return bool(row) and row.get("category") == CATEGORY_TR_QR

_MONEY_KEYS = ("bill_amount", "slip_amount", "amount_diff")
_TS_KEYS = ("created_at", "cancelled_at", "admin_confirmed_at")


def _row_to_transfer(row: Any) -> dict[str, Any]:
    mapping = dict(row._mapping)
    for key in _MONEY_KEYS:
        value = mapping.get(key)
        if isinstance(value, Decimal):
            mapping[key] = float(value)
    for key in _TS_KEYS:
        value = mapping.get(key)
        if isinstance(value, datetime):
            mapping[key] = value.isoformat()
    if mapping.get("id") is not None:
        mapping["id"] = str(mapping["id"])
    warnings = mapping.get("ai_warnings")
    if isinstance(warnings, str):
        try:
            mapping["ai_warnings"] = json.loads(warnings)
        except ValueError:
            mapping["ai_warnings"] = []
    if mapping.get("ai_warnings") is None:
        mapping["ai_warnings"] = []
    return mapping


def create_external_transfer(
    engine: Engine,
    *,
    transfer_id: str,
    pos_bill_id: str,
    pos_bill_number: str,
    bill_amount: Decimal | float | int | str,
    slip_amount: Decimal | float | int | str | None,
    amount_match: bool,
    amount_diff: Decimal | float | int | str | None,
    ai_status: str,
    ai_confidence: str | None,
    ai_transfer_date: str | None,
    ai_reference: str | None,
    ai_warnings: list[str],
    slip_path: str | None,
    slip_sha256: str | None,
    note: str | None,
    submitted_by: str | None,
    submitted_by_name: str | None,
    tr_qr_id: str | None = None,
) -> dict[str, Any]:
    extra_cols = ", category, tr_qr_id" if tr_qr_id else ""
    extra_vals = ", 'tr_qr', :tr_qr_id" if tr_qr_id else ""
    sql = text(
        f"""
        insert into tiger_pay.external_transfer (
            id, pos_bill_id, pos_bill_number, bill_amount, slip_amount,
            amount_match, amount_diff, ai_status, ai_confidence,
            ai_transfer_date, ai_reference, ai_warnings, slip_path,
            slip_sha256, note, submitted_by, submitted_by_name{extra_cols}
        )
        values (
            :id, :pos_bill_id, :pos_bill_number, :bill_amount, :slip_amount,
            :amount_match, :amount_diff, :ai_status, :ai_confidence,
            :ai_transfer_date, :ai_reference, cast(:ai_warnings as jsonb),
            :slip_path, :slip_sha256, :note, :submitted_by, :submitted_by_name{extra_vals}
        )
        returning *
        """
    )
    params = {
        "id": transfer_id,
        "pos_bill_id": pos_bill_id,
        "pos_bill_number": pos_bill_number,
        "bill_amount": str(bill_amount),
        "slip_amount": str(slip_amount) if slip_amount is not None else None,
        "amount_match": bool(amount_match),
        "amount_diff": str(amount_diff) if amount_diff is not None else None,
        "ai_status": ai_status,
        "ai_confidence": ai_confidence,
        "ai_transfer_date": ai_transfer_date,
        "ai_reference": ai_reference,
        "ai_warnings": json.dumps(list(ai_warnings or []), ensure_ascii=False),
        "slip_path": slip_path,
        "slip_sha256": slip_sha256,
        "note": note,
        "submitted_by": submitted_by,
        "submitted_by_name": submitted_by_name,
    }
    if tr_qr_id:
        params["tr_qr_id"] = tr_qr_id
    with engine.begin() as conn:
        if tr_qr_id:
            # Same transaction: evidence and QR status commit together.
            closed = conn.execute(
                text(
                    """
                    update tiger_pay.tr_transfer_qr
                    set status = 'paid', paid_at = now(), external_transfer_id = :id
                    where id = :tr_qr_id and status = 'pending'
                    returning id
                    """
                ),
                {"id": transfer_id, "tr_qr_id": tr_qr_id},
            ).first()
            if closed is None:
                raise TrQrNotPending(tr_qr_id)
        row = conn.execute(sql, params).one()
    return _row_to_transfer(row)


def get_external_transfer(engine: Engine, transfer_id: str) -> dict[str, Any] | None:
    sql = text("select * from tiger_pay.external_transfer where id = :id")
    with engine.connect() as conn:
        row = conn.execute(sql, {"id": transfer_id}).first()
    return _row_to_transfer(row) if row else None


def get_recorded_external_transfer_for_bill(
    engine: Engine, pos_bill_id: str
) -> dict[str, Any] | None:
    sql = text(
        """
        select *
        from tiger_pay.external_transfer
        where pos_bill_id = :pos_bill_id
          and status = 'recorded'
        order by created_at desc
        limit 1
        """
    )
    with engine.connect() as conn:
        row = conn.execute(sql, {"pos_bill_id": pos_bill_id}).first()
    return _row_to_transfer(row) if row else None


def list_latest_by_bill_ids(
    engine: Engine, bill_ids: list[str]
) -> dict[str, dict[str, Any]]:
    """Recorded transfer per bill id (cancelled rows are ignored)."""
    if not bill_ids:
        return {}
    sql = text(
        """
        select distinct on (pos_bill_id) *
        from tiger_pay.external_transfer
        where pos_bill_id = any(:bill_ids)
          and status = 'recorded'
        order by pos_bill_id, created_at desc
        """
    )
    with engine.connect() as conn:
        rows = conn.execute(sql, {"bill_ids": list(bill_ids)}).fetchall()
    return {str(row._mapping["pos_bill_id"]): _row_to_transfer(row) for row in rows}


def find_by_slip_sha256(
    engine: Engine, slip_sha256: str
) -> dict[str, Any] | None:
    sql = text(
        """
        select *
        from tiger_pay.external_transfer
        where slip_sha256 = :sha
          and status = 'recorded'
        order by created_at desc
        limit 1
        """
    )
    with engine.connect() as conn:
        row = conn.execute(sql, {"sha": slip_sha256}).first()
    return _row_to_transfer(row) if row else None


def cancel_external_transfer_row(
    engine: Engine,
    transfer_id: str,
    *,
    reason: str,
    cancelled_by: str | None,
    cancelled_by_name: str | None,
) -> dict[str, Any] | None:
    sql = text(
        """
        update tiger_pay.external_transfer
        set status = 'cancelled',
            cancelled_at = now(),
            cancelled_by = :cancelled_by,
            cancelled_by_name = :cancelled_by_name,
            cancel_reason = :reason
        where id = :id
          and status = 'recorded'
        returning *
        """
    )
    with engine.begin() as conn:
        row = conn.execute(
            sql,
            {
                "id": transfer_id,
                "reason": reason,
                "cancelled_by": cancelled_by,
                "cancelled_by_name": cancelled_by_name,
            },
        ).first()
        tr_qr_id = row._mapping.get("tr_qr_id") if row else None
        if tr_qr_id:
            conn.execute(
                text(
                    """
                    update tiger_pay.tr_transfer_qr
                    set status = 'cancelled', cancelled_at = now(),
                        cancelled_by = :cancelled_by,
                        cancelled_by_name = :cancelled_by_name,
                        cancel_reason = :reason
                    where id = :id
                    """
                ),
                {
                    "id": tr_qr_id,
                    "reason": reason,
                    "cancelled_by": cancelled_by,
                    "cancelled_by_name": cancelled_by_name,
                },
            )
    return _row_to_transfer(row) if row else None


def confirm_external_transfer_row(
    engine: Engine,
    transfer_id: str,
    *,
    note: str,
    confirmed_by: str | None,
    confirmed_by_name: str | None,
) -> dict[str, Any] | None:
    """Stamp admin confirmation. Does not change bill_amount, slip, or AI fields."""
    sql = text(
        """
        update tiger_pay.external_transfer
        set admin_confirmed_at = now(),
            admin_confirmed_by = :confirmed_by,
            admin_confirmed_by_name = :confirmed_by_name,
            admin_confirm_note = :note
        where id = :id
          and status = 'recorded'
          and admin_confirmed_at is null
        returning *
        """
    )
    with engine.begin() as conn:
        row = conn.execute(
            sql,
            {
                "id": transfer_id,
                "note": note,
                "confirmed_by": confirmed_by,
                "confirmed_by_name": confirmed_by_name,
            },
        ).first()
    return _row_to_transfer(row) if row else None


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search_external_transfers(
    engine: Engine,
    *,
    query: str | None = None,
    from_day: date | None = None,
    to_day: date | None = None,
    flagged_only: bool = False,
    include_cancelled: bool = True,
    category: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    """Historical search by bill number, amount, reference, submitter, note.

    ``from_day`` / ``to_day`` are inclusive Bangkok business days.
    """
    page = max(1, int(page))
    page_size = min(200, max(1, int(page_size)))
    where: list[str] = ["true"]
    params: dict[str, Any] = {}

    term = (query or "").strip()
    if term:
        params["like"] = f"%{_escape_like(term)}%"
        clauses = [
            "pos_bill_number ilike :like escape '\\'",
            "coalesce(ai_reference, '') ilike :like escape '\\'",
            "coalesce(submitted_by_name, '') ilike :like escape '\\'",
            "coalesce(note, '') ilike :like escape '\\'",
            "coalesce(admin_confirm_note, '') ilike :like escape '\\'",
            "coalesce(admin_confirmed_by_name, '') ilike :like escape '\\'",
        ]
        cleaned = term.replace(",", "").replace("฿", "").strip()
        try:
            params["amount"] = str(Decimal(cleaned))
            clauses.append("bill_amount = :amount")
            clauses.append("slip_amount = :amount")
        except Exception:
            pass
        where.append("(" + " or ".join(clauses) + ")")
    if from_day is not None:
        params["from_day"] = from_day
        where.append("(created_at at time zone 'Asia/Bangkok')::date >= :from_day")
    if to_day is not None:
        params["to_day"] = to_day
        where.append("(created_at at time zone 'Asia/Bangkok')::date <= :to_day")
    if flagged_only:
        where.append(
            "(status = 'recorded' and admin_confirmed_at is null"
            " and (amount_match = false or ai_status <> 'ok'))"
        )
    if category:
        params["category"] = category
        where.append("category = :category")
    if not include_cancelled:
        where.append("status = 'recorded'")

    where_sql = " and ".join(where)
    count_sql = text(
        f"select count(*) from tiger_pay.external_transfer where {where_sql}"
    )
    rows_sql = text(
        f"""
        select *
        from tiger_pay.external_transfer
        where {where_sql}
        order by created_at desc
        limit :limit offset :offset
        """
    )
    with engine.connect() as conn:
        total = int(conn.execute(count_sql, params).scalar() or 0)
        rows = conn.execute(
            rows_sql,
            {**params, "limit": page_size, "offset": (page - 1) * page_size},
        ).fetchall()
    return {
        "items": [_row_to_transfer(row) for row in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


def list_external_transfers_for_day(
    engine: Engine, *, biz_day: date
) -> list[dict[str, Any]]:
    """Recorded transfers whose Bangkok created day matches ``biz_day``."""
    sql = text(
        """
        select *
        from tiger_pay.external_transfer
        where status = 'recorded'
          and (created_at at time zone 'Asia/Bangkok')::date = :biz_day
        order by created_at asc
        """
    )
    with engine.connect() as conn:
        rows = conn.execute(sql, {"biz_day": biz_day}).fetchall()
    return [_row_to_transfer(row) for row in rows]


def has_recorded_external_transfer(engine: Engine, pos_bill_id: str) -> bool:
    """Guard for cash / QR sends. Fails open if the table is not migrated yet."""
    import logging

    try:
        return (
            get_recorded_external_transfer_for_bill(engine, pos_bill_id) is not None
        )
    except Exception:
        logging.getLogger("kcw.tiger_pay.external_transfer").exception(
            "external transfer guard lookup failed bill=%s", pos_bill_id
        )
        return False
