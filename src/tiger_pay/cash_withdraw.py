"""Tiger manager withdrawals and the daily-report treatment of reversed cash.

A successful ``type=withdraw`` leaves the hopper. It is not a payment, so it
never lands in ``payment_transaction``. When ``ref_no`` names a successful cash
payment and the amounts match, that payment's cash was returned: keep the
machine cash-in and change, drop the sale from billed totals, and subtract the
withdrawal from machine net.

A cancelled payment can leave inserted cash that the success-only cash-in total
never counted. If a later withdrawal returns that same cash, add the inserted
amount back before subtracting the withdrawal so machine net stays unchanged.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from src.tiger_pay.normalize import BANGKOK_TZ
from src.tiger_pay.open_api import TigerPayOpenApiClient, TigerPayOpenApiError, get_open_api_client

logger = logging.getLogger("kcw.tiger_pay.cash_withdraw")

_DENOMS = (
    (1000, "dispense1000", "banknote1000"),
    (500, "dispense500", "banknote500"),
    (100, "dispense100", "banknote100"),
    (50, "dispense50", "banknote50"),
    (20, "dispense20", "banknote20"),
    (10, "dispense10", "coin10"),
    (5, "dispense5", "coin5"),
    (2, "dispense2", "coin2"),
    (1, "dispense1", "coin1"),
)

SYNC_LOOKBACK_DAYS = 21
SYNC_PAGE_SIZE = 100
SYNC_MAX_PAGES = 20
SYNC_INTERVAL_SECONDS = 30.0


def _dec(value: Any) -> Decimal:
    if value is None or value == "":
        return Decimal("0")
    return Decimal(str(value))


def _int(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def parse_tiger_local(value: Any) -> datetime | None:
    """Tiger device timestamps are naive Asia/Bangkok unless an offset is present."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=BANGKOK_TZ)
        return value
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=BANGKOK_TZ)
    return parsed


def withdraw_denoms(payload: dict[str, Any] | None) -> dict[str, int]:
    """Pieces that left the hopper for one withdrawal."""
    if not isinstance(payload, dict):
        return {}
    dispensed: dict[str, int] = {}
    requested: dict[str, int] = {}
    dispensed_total = 0
    for value, dispense_key, request_key in _DENOMS:
        out_count = _int(payload.get(dispense_key))
        req_count = _int(payload.get(request_key))
        if out_count:
            dispensed[str(value)] = out_count
            dispensed_total += value * out_count
        if req_count:
            requested[str(value)] = req_count
    amount = _dec(payload.get("dispenseAmount") or payload.get("amount"))
    if dispensed and (amount <= 0 or abs(Decimal(dispensed_total) - amount) <= Decimal("0.01")):
        return dispensed
    return requested or dispensed


def _user_name(item: dict[str, Any]) -> str | None:
    user = item.get("user")
    if isinstance(user, dict):
        for key in ("name", "fullName", "displayName", "username"):
            raw = user.get(key)
            if isinstance(raw, str) and raw.strip():
                return raw.strip()
    username = item.get("username")
    if isinstance(username, str) and username.strip():
        return username.strip()
    return None


def normalize_withdraw(item: dict[str, Any], *, shop_code: str) -> dict[str, Any] | None:
    if str(item.get("type") or "").strip().lower() != "withdraw":
        return None
    tiger_id = item.get("id")
    transaction_no = str(item.get("transactionNo") or "").strip()
    if tiger_id is None or not transaction_no:
        return None
    ref = item.get("refNo")
    note = item.get("note")
    username = item.get("username")
    return {
        "tiger_transaction_id": int(tiger_id),
        "transaction_no": transaction_no,
        "shop_code": shop_code,
        "amount": _dec(item.get("amount")),
        "status": str(item.get("status") or "").strip().lower() or "unknown",
        "ref_no": str(ref).strip() if ref else None,
        "note": str(note).strip() if note else None,
        "username": str(username).strip() if username else None,
        "submitted_by_name": _user_name(item),
        "tiger_created_at": parse_tiger_local(item.get("createdAt")),
        "tiger_updated_at": parse_tiger_local(item.get("updatedAt")),
        "payload": item,
    }


def upsert_cash_withdraw(engine: Engine, row: dict[str, Any]) -> None:
    sql = text(
        """
        insert into tiger_pay.cash_withdraw (
            tiger_transaction_id, transaction_no, shop_code, amount, status,
            ref_no, note, username, submitted_by_name,
            tiger_created_at, tiger_updated_at, payload, last_synced_at
        ) values (
            :tiger_transaction_id, :transaction_no, :shop_code, :amount, :status,
            :ref_no, :note, :username, :submitted_by_name,
            :tiger_created_at, :tiger_updated_at, cast(:payload as jsonb), now()
        )
        on conflict (tiger_transaction_id) do update set
            transaction_no = excluded.transaction_no,
            shop_code = excluded.shop_code,
            amount = excluded.amount,
            status = excluded.status,
            ref_no = excluded.ref_no,
            note = excluded.note,
            username = excluded.username,
            submitted_by_name = excluded.submitted_by_name,
            tiger_created_at = excluded.tiger_created_at,
            tiger_updated_at = excluded.tiger_updated_at,
            payload = excluded.payload,
            last_synced_at = now()
        """
    )
    params = dict(row)
    params["amount"] = str(row["amount"])
    params["payload"] = json.dumps(row.get("payload") or {}, ensure_ascii=False, default=str)
    with engine.begin() as conn:
        conn.execute(sql, params)


def list_device_transactions(
    client: TigerPayOpenApiClient, *, page: int, limit: int
) -> list[dict[str, Any]]:
    token = client.login_device_admin()
    path = f"api/transaction?page={page}&limit={limit}"
    status_code, payload = client._raw_request(
        "GET", path, authorization=f"Bearer {token}"
    )
    if status_code == 401:
        token = client.login_device_admin(force=True)
        status_code, payload = client._raw_request(
            "GET", path, authorization=f"Bearer {token}"
        )
    if status_code >= 400:
        raise TigerPayOpenApiError(
            "Failed to list Tiger transactions",
            status_code=status_code,
            payload=payload,
        )
    data = payload.get("data") if isinstance(payload, dict) else None
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    return [item for item in items if isinstance(item, dict)]


def sync_cash_withdrawals(
    engine: Engine,
    *,
    client: TigerPayOpenApiClient | None = None,
    shop_code: str | None = None,
    lookback_days: int = SYNC_LOOKBACK_DAYS,
) -> int:
    """Pull recent device transactions and store successful or other withdrawals."""
    from src.tiger_pay.config import get_tiger_pay_settings

    shop = (shop_code or get_tiger_pay_settings().tiger_pay_default_shop_code or "1").strip() or "1"
    api = client or get_open_api_client()
    cutoff = datetime.now(BANGKOK_TZ) - timedelta(days=max(1, lookback_days))
    stored = 0
    for page in range(1, SYNC_MAX_PAGES + 1):
        items = list_device_transactions(api, page=page, limit=SYNC_PAGE_SIZE)
        if not items:
            break
        oldest: datetime | None = None
        for item in items:
            created = parse_tiger_local(item.get("createdAt"))
            if created is not None and (oldest is None or created < oldest):
                oldest = created
            row = normalize_withdraw(item, shop_code=shop)
            if row is None:
                continue
            upsert_cash_withdraw(engine, row)
            stored += 1
        if oldest is not None and oldest < cutoff:
            break
        if len(items) < SYNC_PAGE_SIZE:
            break
    return stored


def list_cash_withdrawals_for_day(
    engine: Engine, *, biz_day: date, shop_code: str
) -> list[dict[str, Any]]:
    sql = text(
        """
        select
            tiger_transaction_id,
            transaction_no,
            shop_code,
            amount,
            status,
            ref_no,
            note,
            username,
            submitted_by_name,
            tiger_created_at,
            tiger_updated_at,
            payload
        from tiger_pay.cash_withdraw
        where shop_code = :shop_code
          and (timezone('Asia/Bangkok', tiger_created_at))::date = :biz_day
        order by tiger_created_at asc
        """
    )
    with engine.connect() as conn:
        rows = conn.execute(sql, {"biz_day": biz_day, "shop_code": shop_code}).all()
    out: list[dict[str, Any]] = []
    for row in rows:
        mapping = dict(row._mapping)
        for key, value in list(mapping.items()):
            if isinstance(value, Decimal):
                mapping[key] = float(value)
            elif isinstance(value, datetime):
                mapping[key] = value.isoformat()
        out.append(mapping)
    return out


def successful_withdrawals(rows: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    return [
        row
        for row in (rows or [])
        if str(row.get("status") or "").strip().lower() == "success"
    ]


def _payment_no(row: dict[str, Any]) -> str:
    return str(row.get("payment_no") or "").strip()


def reversed_success_payment_nos(
    txns: list[dict[str, Any]], withdrawals: list[dict[str, Any]] | None
) -> set[str]:
    """Successful cash payments whose net amount was withdrawn again."""
    by_no = {_payment_no(row): row for row in txns if _payment_no(row)}
    reversed_nos: set[str] = set()
    for withdraw in successful_withdrawals(withdrawals):
        ref = str(withdraw.get("ref_no") or "").strip()
        payment = by_no.get(ref)
        if payment is None:
            continue
        if str(payment.get("status") or "").strip().lower() != "success":
            continue
        if str(payment.get("payment_type") or "").strip().lower() != "cash":
            continue
        if abs(_dec(withdraw.get("amount")) - _dec(payment.get("amount"))) > Decimal("0.009"):
            continue
        reversed_nos.add(ref)
    return reversed_nos


def uncounted_cash_in(
    txns: list[dict[str, Any]], withdrawals: list[dict[str, Any]] | None
) -> Decimal:
    """Inserted cash from a non-success payment that a withdrawal later returned."""
    by_no = {_payment_no(row): row for row in txns if _payment_no(row)}
    seen: set[str] = set()
    total = Decimal("0")
    for withdraw in successful_withdrawals(withdrawals):
        ref = str(withdraw.get("ref_no") or "").strip()
        if not ref or ref in seen:
            continue
        payment = by_no.get(ref)
        if payment is None:
            continue
        status = str(payment.get("status") or "").strip().lower()
        if status == "success":
            continue
        if str(payment.get("payment_type") or "").strip().lower() != "cash":
            continue
        inserted = _dec(payment.get("total_pay"))
        if inserted <= 0:
            continue
        if abs(_dec(withdraw.get("amount")) - inserted) > Decimal("0.009"):
            continue
        seen.add(ref)
        total += inserted
    return total


def withdraw_out_amount(withdrawals: list[dict[str, Any]] | None) -> Decimal:
    total = Decimal("0")
    for row in successful_withdrawals(withdrawals):
        total += _dec(row.get("amount"))
    return total
