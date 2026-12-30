from __future__ import annotations

from datetime import date, datetime
from functools import lru_cache
from typing import Any
from zoneinfo import ZoneInfo

from supabase import Client, create_client

from src.pay_notes.config import get_pay_notes_settings

PAY_NOTE_SCHEMA = "pay_note"
ACCOUNT_TYPES = ("CHECKING", "SAVINGS", "OTHER")
_BKK = ZoneInfo("Asia/Bangkok")


@lru_cache
def get_pay_notes_supabase_client() -> Client:
    settings = get_pay_notes_settings()
    return create_client(settings.supabase_url, settings.supabase_service_role_key)


def _table(client: Client, name: str):
    return client.schema(PAY_NOTE_SCHEMA).from_(name)


def _first_row(resp) -> dict[str, Any]:
    """supabase-py 2.x: insert/update().select() returns a list, not .single()."""
    data = resp.data
    if data is None:
        return {}
    if isinstance(data, list):
        return dict(data[0]) if data else {}
    return dict(data)


def list_vendor_banks(client: Client, acctno: str) -> list[dict[str, Any]]:
    acct = (acctno or "").strip()
    resp = (
        _table(client, "vendor_bank")
        .select("*")
        .eq("acctno", acct)
        .order("is_default", desc=True)
        .order("bank_name")
        .execute()
    )
    return list(resp.data or [])


def normalize_account_type(raw: str | None) -> str:
    text = (raw or "").strip().upper()
    if not text:
        return "OTHER"
    if text not in ACCOUNT_TYPES:
        raise ValueError("account_type must be CHECKING, SAVINGS, or OTHER")
    return text


def vendor_bank_payload(
    *,
    acctno: str,
    bank_name: str,
    bank_account_name: str,
    bank_account_number: str,
    bank_branch: str | None = None,
    account_type: str = "OTHER",
    is_default: bool = False,
) -> dict[str, Any]:
    acct = (acctno or "").strip()
    name = (bank_name or "").strip()
    holder = (bank_account_name or "").strip()
    number = (bank_account_number or "").strip()
    if not acct:
        raise ValueError("acctno required")
    if not name or not holder or not number:
        raise ValueError("bank name, account name, and account number are required")
    return {
        "acctno": acct,
        "bank_name": name,
        "bank_account_name": holder,
        "bank_account_number": number,
        "bank_branch": (bank_branch or "").strip() or None,
        "account_type": normalize_account_type(account_type),
        "is_default": bool(is_default),
        "updated_at": datetime.now(_BKK).isoformat(),
    }


def insert_vendor_bank(client: Client, row: dict[str, Any]) -> dict[str, Any]:
    resp = _table(client, "vendor_bank").insert(row).select("*").execute()
    return _first_row(resp)


def update_vendor_bank(client: Client, bank_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    resp = (
        _table(client, "vendor_bank")
        .update(patch)
        .eq("bank_id", bank_id)
        .select("*")
        .execute()
    )
    return _first_row(resp)


def clear_other_default_banks(client: Client, acctno: str, keep_bank_id: str) -> None:
    """Leave at most one default account for this AP."""
    acct = (acctno or "").strip()
    keep = (keep_bank_id or "").strip()
    if not acct or not keep:
        return
    (
        _table(client, "vendor_bank")
        .update({"is_default": False, "updated_at": datetime.now(_BKK).isoformat()})
        .eq("acctno", acct)
        .eq("is_default", True)
        .neq("bank_id", keep)
        .execute()
    )


def get_vendor_bank(client: Client, bank_id: str) -> dict[str, Any] | None:
    resp = _table(client, "vendor_bank").select("*").eq("bank_id", bank_id).maybe_single().execute()
    if not resp or not resp.data:
        return None
    return dict(resp.data)


def get_reminder(client: Client, acctno: str, noteno: str) -> dict[str, Any] | None:
    resp = (
        _table(client, "reminder")
        .select("*")
        .eq("acctno", acctno.strip())
        .eq("noteno", noteno.strip())
        .maybe_single()
        .execute()
    )
    if not resp or not resp.data:
        return None
    return dict(resp.data)


def insert_reminder(client: Client, row: dict[str, Any]) -> dict[str, Any]:
    resp = _table(client, "reminder").insert(row).select("*").execute()
    return _first_row(resp)


def patch_reminder(
    client: Client,
    acctno: str,
    noteno: str,
    patch: dict[str, Any],
) -> dict[str, Any]:
    resp = (
        _table(client, "reminder")
        .update(patch)
        .eq("acctno", acctno.strip())
        .eq("noteno", noteno.strip())
        .select("*")
        .execute()
    )
    return _first_row(resp)


def delete_reminder(client: Client, acctno: str, noteno: str) -> bool:
    """Remove pay_note.reminder for a canceled unpaid note. Returns True if a row was deleted."""
    acct = (acctno or "").strip()
    note = (noteno or "").strip()
    if not acct or not note:
        return False
    before = get_reminder(client, acct, note)
    if not before:
        return False
    (
        _table(client, "reminder")
        .delete()
        .eq("acctno", acct)
        .eq("noteno", note)
        .execute()
    )
    return True


def rename_reminder(
    client: Client,
    acctno: str,
    from_noteno: str,
    to_noteno: str,
) -> dict[str, Any] | None:
    """Change reminder PK noteno (acctno, noteno) when KSS gains _N suffix."""
    acct = acctno.strip()
    src = from_noteno.strip()
    dst = to_noteno.strip()
    if not acct or not src or not dst or src == dst:
        return None
    row = get_reminder(client, acct, src)
    if not row:
        return None
    new_row = {k: v for k, v in row.items() if k not in ("created_at", "updated_at")}
    new_row["noteno"] = dst
    (
        _table(client, "reminder")
        .delete()
        .eq("acctno", acct)
        .eq("noteno", src)
        .execute()
    )
    return insert_reminder(client, new_row)


def _read_reminders(
    client: Client,
    columns: str,
    *,
    acctnos: list[str] | None = None,
    batch_size: int = 1000,
) -> list[dict[str, Any]]:
    """All matching reminders, read past PostgREST's row cap (it truncates silently)."""
    out: list[dict[str, Any]] = []
    while True:
        query = _table(client, "reminder").select(columns)
        if acctnos is not None:
            query = query.in_("acctno", acctnos)
        resp = (
            query.order("acctno")
            .order("noteno")
            .range(len(out), len(out) + batch_size - 1)
            .execute()
        )
        # Stop on empty, not on a short batch: the server may cap below batch_size.
        if not resp.data:
            return out
        out.extend(resp.data)


def list_reminders(client: Client, *, acctnos: list[str] | None = None) -> list[dict[str, Any]]:
    """Full reminders with their vendor bank; ``acctnos`` limits them to those vendors."""
    if acctnos is not None:
        acctnos = sorted({a.strip() for a in acctnos if (a or "").strip()})
        if not acctnos:
            return []
    return _read_reminders(client, "*, vendor_bank(*)", acctnos=acctnos)


# Reminder fields the vouchered boards show or search; the detail view loads the rest.
_BOARD_REMINDER_COLS = (
    "acctno, noteno, due_date, kbiz_datetime, settle_method, bill_month, remark, remark_extra"
)
# รอชำระ also shows the net amount and opens the edit / pay forms from the row.
_PENDING_REMINDER_COLS = (
    f"{_BOARD_REMINDER_COLS}, bank_id, discount_mode, discount_input, discount_amount, "
    "vendor_bank(bank_name, bank_account_name, bank_account_number)"
)


def list_board_reminders(client: Client) -> list[dict[str, Any]]:
    """Slim reminders for the vouchered boards."""
    return _read_reminders(client, _BOARD_REMINDER_COLS)


def list_pending_reminders(client: Client) -> list[dict[str, Any]]:
    """Slim reminders for the รอชำระ board."""
    return _read_reminders(client, _PENDING_REMINDER_COLS)


# Keep the PostgREST ``in`` filter well inside URL length limits.
_BILLNOS_PER_QUERY = 100
_VENDORS_PER_QUERY = 50
_CN_PAGE = 1000
_LIVE_RECEIPT_STATUSES = ["confirmed", "confirming", "editing"]
_LIVE_CN_STATUSES = ["awaiting_vendor_doc", "completed"]


def vendor_bill_dates(
    client: Client, keys: list[tuple[str, str]]
) -> dict[tuple[str, str], str]:
    """Map ``(ACCTNO, PIMAS.BILLNO)`` to the supplier's bill date keyed in HQ receive.

    HQ receive posts ``PIMAS.BILLDATE`` from the goods receive date; the date on
    the supplier's own bill lives only in ``hq_receive.receipts.vendor_bill_date``.
    Bills not received through HQ receive are absent from the result.
    """
    wanted = {(str(a or "").strip(), str(b or "").strip()) for a, b in keys}
    wanted = {(a, b) for a, b in wanted if a and b}
    nums = sorted({b for _, b in wanted})
    out: dict[tuple[str, str], str] = {}
    for start in range(0, len(nums), _BILLNOS_PER_QUERY):
        resp = (
            client.schema("hq_receive")
            .from_("receipts")
            .select("vendor_acctno,pimas_billno,vendor_bill_date")
            .in_("pimas_billno", nums[start : start + _BILLNOS_PER_QUERY])
            .in_("status", _LIVE_RECEIPT_STATUSES)
            .execute()
        )
        for row in resp.data or []:
            key = (
                str(row.get("vendor_acctno") or "").strip(),
                str(row.get("pimas_billno") or "").strip(),
            )
            day = str(row.get("vendor_bill_date") or "").strip()[:10]
            if day and key in wanted:
                out[key] = day
    return out


def _cn_parts9_billnos(row: dict[str, Any]) -> list[str]:
    """PARTS9 ``BILLNO`` values that can identify this credit note."""
    from src.hq_receive.legacy_text import clean_vendor_billno

    out: list[str] = []
    cn = str(row.get("cn_billno") or "").strip()
    vendor = str(row.get("vendor_cn_no") or "").strip()
    if cn:
        out.append(cn)
    if vendor:
        out.append(vendor)
        # HQ receive stamps the right-truncated vendor number as PIMAS.BILLNO.
        stamped = clean_vendor_billno(vendor)
        if stamped and stamped not in out:
            out.append(stamped)
    return out


def _take_cn_date(
    out: dict[tuple[str, str], str],
    wanted: set[tuple[str, str]],
    row: dict[str, Any],
) -> None:
    day = str(row.get("vendor_cn_date") or "").strip()[:10]
    acct = str(row.get("vendor_acctno") or "").strip()
    if not (day and acct):
        return
    for billno in _cn_parts9_billnos(row):
        key = (acct, billno)
        if key in wanted:
            out[key] = day


def vendor_cn_dates(
    client: Client, keys: list[tuple[str, str]]
) -> dict[tuple[str, str], str]:
    """Map ``(ACCTNO, PIMAS.BILLNO)`` to the vendor credit-note date.

    HQ receive posts the credit note with ``PIMAS.BILLDATE`` set to the day it
    was recorded. The date on the supplier's own credit note lives only in
    ``hq_receive.credit_notes.vendor_cn_date``. After the vendor number is
    filled, PARTS9 ``BILLNO`` is that number (truncated); until then it is the
    internal ``cn_billno``. Notes with no vendor date are absent, so the caller
    keeps ``PIMAS.BILLDATE``.
    """
    wanted = {(str(a or "").strip(), str(b or "").strip()) for a, b in keys}
    wanted = {(a, b) for a, b in wanted if a and b}
    if not wanted:
        return {}
    nums = sorted({b for _, b in wanted})
    vendors = sorted({a for a, _ in wanted})
    out: dict[tuple[str, str], str] = {}
    cols = "vendor_acctno,cn_billno,vendor_cn_no,vendor_cn_date"

    def read(query):
        for row in query.execute().data or []:
            _take_cn_date(out, wanted, row)

    # Exact PARTS9 numbers, including a vendor code stored with padding.
    for col in ("cn_billno", "vendor_cn_no"):
        for start in range(0, len(nums), _BILLNOS_PER_QUERY):
            read(
                client.schema("hq_receive")
                .from_("credit_notes")
                .select(cols)
                .in_(col, nums[start : start + _BILLNOS_PER_QUERY])
                .in_("status", _LIVE_CN_STATUSES)
            )
    # Overlay may keep the full vendor number while PARTS9 holds the truncated one.
    for start in range(0, len(vendors), _VENDORS_PER_QUERY):
        batch = vendors[start : start + _VENDORS_PER_QUERY]
        offset = 0
        while True:
            resp = (
                client.schema("hq_receive")
                .from_("credit_notes")
                .select(cols)
                .in_("vendor_acctno", batch)
                .in_("status", _LIVE_CN_STATUSES)
                .order("credit_note_id")
                .range(offset, offset + _CN_PAGE - 1)
                .execute()
            )
            rows = list(resp.data or [])
            if not rows:
                break
            offset += len(rows)
            for row in rows:
                _take_cn_date(out, wanted, row)
    return out


def matched_delivery_note_vat(
    client: Client, keys: list[tuple[str, str]]
) -> dict[tuple[str, str], float]:
    """Map ``(ACCTNO, PIMAS.BILLNO)`` to its VAT, for fully invoiced delivery notes.

    A delivery note with any balance still waiting for a tax invoice is absent.
    """
    wanted = {(str(a or "").strip(), str(b or "").strip()) for a, b in keys}
    wanted = {(a, b) for a, b in wanted if a and b}
    nums = sorted({b for _, b in wanted})
    receipts: dict[str, dict[str, Any]] = {}
    for start in range(0, len(nums), _BILLNOS_PER_QUERY):
        resp = (
            client.schema("hq_receive")
            .from_("receipts")
            .select("receipt_id,vendor_acctno,pimas_billno,vat,net")
            .eq("doc_type", "delivery_note")
            .in_("pimas_billno", nums[start : start + _BILLNOS_PER_QUERY])
            .in_("status", _LIVE_RECEIPT_STATUSES)
            .execute()
        )
        for row in resp.data or []:
            receipts[str(row["receipt_id"])] = row

    invoiced: dict[str, float] = {}
    ids = sorted(receipts)
    for start in range(0, len(ids), _BILLNOS_PER_QUERY):
        resp = (
            client.schema("hq_receive")
            .from_("tax_invoice_allocations")
            .select("receipt_id,allocated_net")
            .in_("receipt_id", ids[start : start + _BILLNOS_PER_QUERY])
            .execute()
        )
        for row in resp.data or []:
            rid = str(row["receipt_id"])
            invoiced[rid] = invoiced.get(rid, 0.0) + float(row.get("allocated_net") or 0)

    out: dict[tuple[str, str], float] = {}
    for rid, total in invoiced.items():
        row = receipts[rid]
        key = (str(row["vendor_acctno"] or "").strip(), str(row["pimas_billno"] or "").strip())
        vat = round(float(row.get("vat") or 0), 2)
        # Same "nothing left to invoice" cut-off as HQ receive's รอใบกำกับ list.
        if key in wanted and vat > 0 and float(row.get("net") or 0) - total <= 0.005:
            out[key] = vat
    return out


def cash_bill_date_shifts(
    client: Client, date_from: date | None, date_to: date | None, *, batch_size: int = 1000
) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """Cash bills a ``PIMAS.BILLDATE`` range filter gets wrong: ``(missed, extra)``.

    ``PIMAS.BILLDATE`` is the goods receive date, so the two dates of a bill can
    fall on opposite sides of the range. *missed* are in range by supplier bill
    date only, *extra* by receive date only. Keys are ``(ACCTNO, BILLNO)``.
    """
    lo = date_from.isoformat() if date_from else ""
    hi = date_to.isoformat() if date_to else ""

    def in_range(day: str) -> bool:
        return (not lo or day >= lo) and (not hi or day <= hi)

    missed: list[tuple[str, str]] = []
    extra: list[tuple[str, str]] = []
    offset = 0
    while True:
        resp = (
            client.schema("hq_receive")
            .from_("receipts")
            .select("vendor_acctno,pimas_billno,vendor_bill_date,receive_date")
            .eq("pay_method", "cash")
            .in_("status", _LIVE_RECEIPT_STATUSES)
            .order("receipt_id")
            .range(offset, offset + batch_size - 1)
            .execute()
        )
        # Stop on empty, not on a short batch: the server may cap below batch_size.
        if not resp.data:
            return missed, extra
        offset += len(resp.data)
        for row in resp.data:
            key = (
                str(row.get("vendor_acctno") or "").strip(),
                str(row.get("pimas_billno") or "").strip(),
            )
            billed = str(row.get("vendor_bill_date") or "").strip()[:10]
            received = str(row.get("receive_date") or "").strip()[:10]
            if not (all(key) and billed and received):
                continue
            if in_range(billed) and not in_range(received):
                missed.append(key)
            elif in_range(received) and not in_range(billed):
                extra.append(key)


def insert_payment_cancel(client: Client, row: dict[str, Any]) -> dict[str, Any]:
    """Record a canceled await-proof payment voucher for audit history."""
    resp = _table(client, "payment_cancel").insert(row).select("*").execute()
    return _first_row(resp)


def list_payment_cancels(
    client: Client,
    *,
    acctno: str,
    noteno: str,
    limit: int = 20,
) -> list[dict[str, Any]]:
    acct = (acctno or "").strip()
    note = (noteno or "").strip()
    if not acct or not note:
        return []
    resp = (
        _table(client, "payment_cancel")
        .select("*")
        .eq("acctno", acct)
        .eq("noteno", note)
        .order("canceled_at", desc=True)
        .limit(max(1, min(int(limit or 20), 100)))
        .execute()
    )
    return list(resp.data or [])
