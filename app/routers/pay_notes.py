from __future__ import annotations

import logging
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from src.pay_notes.ai_vision import (
    extract_bill_lines_from_images,
    match_bill_lines,
    verify_payment_from_image,
)
from src.pay_notes.config import get_pay_notes_settings
from src.pay_notes.db import (
    cash_bill_date_shifts,
    clear_other_default_banks,
    delete_reminder,
    get_pay_notes_supabase_client,
    get_reminder,
    get_vendor_bank,
    insert_payment_cancel,
    insert_reminder,
    insert_vendor_bank,
    list_board_reminders,
    list_payment_cancels,
    list_pending_reminders,
    list_reminders,
    list_vendor_banks,
    patch_reminder,
    update_vendor_bank,
    vendor_bank_payload,
    vendor_bill_dates,
    vendor_cn_dates,
)
from src.pay_notes.matched_vat import MatchedVatError, note_bills_as_billed, with_matched_vat
from src.pay_notes.net import is_tailscale_cg_nat
from src.pay_notes.baht_text import baht_text
from src.pay_notes.noteno import display_noteno, noteno_meta
from src.pay_notes.pay_discount import (
    amount_matches,
    paid_total,
    resolve_pay_discount,
    split_voucher_discount,
)
from src.pay_notes.remark import resolve_remark_fields
from src.pay_notes.parts9 import (
    attach_voucher_payment,
    bpdet_pay_info_map,
    filter_vouchered_rows,
    get_note_by_voucno,
    get_note_header,
    list_bills_for_edit,
    list_cash_buy_bills,
    list_cash_buy_history,
    list_note_bills_with_lines,
    list_pending_notes,
    list_pickable_bills,
    list_voucher_payments,
    parse_iso_date,
    list_vouchered_notes,
    note_exists,
    open_unvouchered_note_exists,
    search_vendors,
)
from src.pay_notes.storage import (
    bill_image_prefix,
    list_folder,
    list_payment_proof_prefixes,
    payment_image_prefix,
    public_url,
    relocate_bill_images,
    remove_paths,
    safe_storage_filename,
    upload_bytes,
)
from src.pay_notes.ui import APP, SESSION_COOKIE, page
from src.staff_shell.auth import STAFF_COOKIE, identity_from_staff_cookie_for_app
from src.staff_shell.wiring import entry_source, shell_page, stamp_staff_session, wire_shell
from src.pay_notes.company_banks import (
    DEFAULT_PAY_BANK_KEY,
    bpdet_line_from_payment,
    default_pay_bank_key_for_acctno,
    list_company_pay_accounts,
    resolve_company_pay_account,
)
from src.pay_notes.writer import (
    PayNoteWriteError,
    allocate_cash_buy_noteno,
    cancel_awaiting_proof_payment,
    cancel_unvouchered_pay_note,
    create_pay_note,
    create_voucher,
    update_pay_note,
)
from src.stock_check.auth import TokenError, mint_access_token, verify_access_token

router = APIRouter(prefix="/pay-notes", tags=["pay-notes"])
_BKK = ZoneInfo("Asia/Bangkok")
logger = logging.getLogger(__name__)


def _settings():
    return get_pay_notes_settings()


def _client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return ""


def _verify_token(token: str):
    settings = _settings()
    try:
        return verify_access_token(
            token,
            secret=settings.token_secret,
            expected_branch=settings.site,
            expected_app=APP,
        )
    except TokenError:
        other = "SYP" if settings.site.upper() != "SYP" else "HQ"
        return verify_access_token(
            token,
            secret=settings.token_secret,
            expected_branch=other,
            expected_app=APP,
        )


def _identity_from_request(request: Request):
    token = request.cookies.get(SESSION_COOKIE) or request.query_params.get("t")
    if token:
        try:
            return _verify_token(token)
        except TokenError:
            pass
    settings = _settings()
    staff = identity_from_staff_cookie_for_app(
        request.cookies,
        secret=settings.token_secret,
        app=APP,
        expected_branch="HQ",
    )
    if staff is not None:
        return staff
    if is_tailscale_cg_nat(_client_ip(request)):
        return None
    return False



def _tailscale_identity():
    from src.stock_check.auth import StockCheckIdentity

    settings = _settings()
    return StockCheckIdentity(
        line_user_id="tailscale",
        display_name="tailnet",
        branch=settings.site,
        app=APP,
    )


def _set_session(resp, identity, *, request: Request | None = None, has_entry_token: bool = False) -> None:
    settings = _settings()
    ttl = max(settings.stock_check_token_ttl_seconds, 86400)
    token = mint_access_token(
        secret=settings.token_secret,
        line_user_id=identity.line_user_id,
        display_name=identity.display_name,
        branch=identity.branch,
        ttl_seconds=ttl,
        app=APP,
    )
    resp.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        samesite="lax",
        max_age=86400 * 7,
        path="/pay-notes",
    )
    had_staff = bool(request and request.cookies.get(STAFF_COOKIE)) if request else False
    source, log_open = entry_source(had_staff_cookie=had_staff, has_entry_token=has_entry_token)
    stamp_staff_session(
        resp,
        identity,
        secret=settings.token_secret,
        ttl_seconds=ttl,
        service_id="pay-notes",
        source=source,
        path="/pay-notes/",
        log_open=log_open,
    )


def _shell_identity(request: Request):
    ident = _identity_from_request(request)
    if ident is False:
        return None
    if ident is None:
        return _tailscale_identity()
    return ident


def _require(request: Request):
    settings = _settings()
    if not settings.pay_notes_enabled:
        return None, HTMLResponse("pay-notes disabled", status_code=404)
    if not settings.token_secret:
        return None, HTMLResponse("token secret missing", status_code=500)
    ident = _identity_from_request(request)
    if ident is False:
        return None, HTMLResponse(
            "<h1>ต้องเปิดลิงก์จาก LINE</h1><p>พิมพ์ ชำระเจ้าหนี้ ในแชท</p>",
            status_code=401,
        )
    if ident is None:
        ident = _tailscale_identity()
    return ident, None


def _require_api(request: Request):
    ident, err = _require(request)
    if err:
        return None, JSONResponse({"error": "unauthorized"}, status_code=401)
    return ident, None


class BankCreate(BaseModel):
    acctno: str
    bank_name: str
    bank_account_name: str
    bank_account_number: str
    bank_branch: str | None = None
    account_type: str = "OTHER"
    is_default: bool = False


class BankUpdate(BaseModel):
    acctno: str
    bank_name: str
    bank_account_name: str
    bank_account_number: str
    bank_branch: str | None = None
    account_type: str = "OTHER"
    is_default: bool = False


NOTE_PAY_METHODS = ("transfer", "cheque")


class NoteCreate(BaseModel):
    acctno: str
    acctname: str
    noteno: str
    due_date: str
    bank_id: str
    billnos: list[str] = Field(default_factory=list)
    discount_mode: str = "amount"  # amount | percent
    discount_input: float = 0.0
    remark: str = ""
    bill_month: str | None = None
    remark_extra: str | None = None
    kbiz_datetime: str | None = None
    settle_method: str = "transfer"  # transfer | cheque — intended payout
    confirm_unmapped: bool = False


class NoteUpdate(BaseModel):
    billnos: list[str] = Field(default_factory=list)
    due_date: str | None = None
    bank_id: str | None = None
    remark: str | None = None
    bill_month: str | None = None
    remark_extra: str | None = None
    discount_mode: str | None = None
    discount_input: float | None = None
    kbiz_datetime: str | None = None
    settle_method: str | None = None


class ReminderPatch(BaseModel):
    due_date: str | None = None
    bank_id: str | None = None
    remark: str | None = None
    bill_month: str | None = None
    remark_extra: str | None = None
    kbiz_datetime: str | None = None
    settle_method: str | None = None


class VoucherCreate(BaseModel):
    acctno: str
    noteno: str
    # transfer | cheque | cash — drives CHKNO defaults; discount stays on reminder
    settle_method: str = "transfer"
    chkno: str = ""
    chkamt: float
    chkdate: str | None = None
    pay_bank: str = DEFAULT_PAY_BANK_KEY
    bank_gl: str | None = None  # legacy; prefer pay_bank
    # Extra discount agreed on payment day; the note keeps its own discount_amount.
    pay_discount: float = 0.0


class VoucherCancel(BaseModel):
    acctno: str
    noteno: str
    reason: str


class CashBuySettle(BaseModel):
    """One-shot ซื้อสด: create note + voucher (both banks + transfer date)."""

    acctno: str
    acctname: str = ""
    billnos: list[str] = Field(default_factory=list)
    bank_id: str  # vendor destination
    pay_bank: str = DEFAULT_PAY_BANK_KEY  # company source
    chkdate: str  # transfer date → BPDET.CHKDATE
    settle_method: str = "transfer"
    chkno: str = "โอน"
    bill_month: str | None = None
    remark_extra: str | None = None
    remark: str = ""
    confirm_unmapped: bool = False


def _parse_due(raw: str) -> str:
    """Calendar due date as YYYY-MM-DD (no timezone)."""
    text = (raw or "").strip()
    if not text:
        raise ValueError("due_date required")
    # Accept ISO datetime from old clients; use the calendar date the user picked.
    if "T" in text:
        text = text.split("T", 1)[0]
    return datetime.strptime(text[:10], "%Y-%m-%d").date().isoformat()


def _normalize_note_pay_method(raw: str | None, *, default: str = "transfer") -> str:
    """Intended payout on a billing note: transfer | cheque (cash is voucher-only)."""
    text = (raw if raw is not None else default) or default
    method = text.strip().lower()
    if method not in NOTE_PAY_METHODS:
        raise ValueError("settle_method must be transfer or cheque")
    return method


def _parse_kbiz_datetime(raw: str | None) -> str | None:
    """Optional KBIZ reminder as ISO timestamptz (Asia/Bangkok when no offset)."""
    text = (raw or "").strip()
    if not text:
        return None
    if "T" in text:
        normalized = text.replace("Z", "+00:00")
        if len(normalized) == 16:
            normalized = f"{normalized}:00"
        dt = datetime.fromisoformat(normalized)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=_BKK)
        else:
            dt = dt.astimezone(_BKK)
        return dt.isoformat()
    return datetime.strptime(text[:10], "%Y-%m-%d").replace(tzinfo=_BKK).isoformat()


def _resolve_discount(billamt: float, mode: str, raw_input: float) -> tuple[str, float, float]:
    m = (mode or "amount").strip().lower()
    if m not in ("amount", "percent"):
        m = "amount"
    # Negative discount is allowed (acts as a surcharge, e.g. -0.01).
    val = float(raw_input or 0)
    bill = float(billamt or 0)
    if m == "percent":
        if val > 100:
            raise ValueError("discount percent cannot exceed 100")
        amount = round(bill * val / 100.0, 2)
    else:
        amount = round(val, 2)
    if amount - bill > 1e-9:
        raise ValueError("discount exceeds bill total")
    return m, val, amount


def _workflow_meta(*, voucno: str = "", has_proof: bool = False) -> dict[str, Any]:
    vo = (voucno or "").strip()
    if not vo:
        return {
            "stage": "pending",
            "workflow_status": "รอชำระ",
            "is_editable": True,
        }
    if not has_proof:
        return {
            "stage": "await_proof",
            "workflow_status": "รอแนบหลักฐาน",
            "is_editable": False,
        }
    return {
        "stage": "voucher",
        "workflow_status": "ใบสำคัญจ่าย",
        "is_editable": False,
    }


def _with_workflow(row: dict[str, Any], *, has_proof: bool = False) -> dict[str, Any]:
    voucno = (row.get("voucno") or row.get("VOUCNO") or "").strip()
    stored = (row.get("noteno") or row.get("NOTENO") or "").strip()
    return {**row, **_workflow_meta(voucno=voucno, has_proof=has_proof), **noteno_meta(stored)}


@router.get("/", response_class=HTMLResponse)
def home(request: Request, t: str | None = None):
    settings = _settings()
    ident, err = _require(request)
    if err and t:
        try:
            ident = _verify_token(t)
            err = None
        except TokenError:
            # Expired/invalid ?t= — allow staff session / Tailscale to admit.
            pass
    if err and is_tailscale_cg_nat(_client_ip(request)):
        ident = _tailscale_identity()
        err = None
    if err:
        return err
    name = ident.display_name if ident else "operator"
    html = shell_page(
        page(
            user_name=name,
            site=settings.site,
            write_enabled=settings.pay_notes_write_enabled,
            ai_enabled=settings.ai_available,
        ),
        service_id="pay-notes",
        api_base="/pay-notes/_shell",
        user_name=name,
        branch=settings.site,
    )
    resp = HTMLResponse(html)
    if ident and ident.line_user_id != "tailscale":
        _set_session(resp, ident, request=request, has_entry_token=bool(t))
    return resp


wire_shell(
    router,
    current_service_id="pay-notes",
    session_cookie=SESSION_COOKIE,
    session_cookie_path="/pay-notes",
    get_secret=lambda: _settings().token_secret,
    get_ttl=lambda: max(_settings().stock_check_token_ttl_seconds, 86400),
    get_site=lambda: _settings().site,
    get_app_identity=_shell_identity,
)


@router.get("/api/vendors")
def api_vendors(request: Request, q: str = ""):
    _, err = _require_api(request)
    if err:
        return err
    settings = _settings()
    try:
        rows = search_vendors(settings.site, q)
    except RuntimeError as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)
    return rows


def _show_vendor_bill_dates(
    bills: list[dict[str, Any]], acctno: str = ""
) -> list[dict[str, Any]]:
    """Show the supplier's document date as BILLDATE, order unchanged. Display only.

    ``acctno`` is the vendor of every bill; omit it to use each row's ACCTNO.
    Purchase bills use ``hq_receive.receipts.vendor_bill_date``. Credit notes use
    ``hq_receive.credit_notes.vendor_cn_date``. A bill or credit note with no
    keyed supplier date keeps ``PIMAS.BILLDATE``.
    """
    if not bills:
        return bills
    keys = [
        (str(acctno or b.get("ACCTNO") or "").strip(), str(b.get("BILLNO") or "").strip())
        for b in bills
    ]
    dates: dict[tuple[str, str], str] = {}
    client = None
    try:
        client = get_pay_notes_supabase_client()
        dates.update(vendor_bill_dates(client, keys))
    except Exception:
        logger.exception(
            "vendor bill dates unavailable for %s; showing PIMAS.BILLDATE", acctno or "cash bills"
        )
    try:
        if client is None:
            client = get_pay_notes_supabase_client()
        dates.update(vendor_cn_dates(client, keys))
    except Exception:
        logger.exception(
            "vendor credit-note dates unavailable for %s; showing PIMAS.BILLDATE",
            acctno or "bills",
        )
    if not dates:
        return bills
    return [{**b, "BILLDATE": dates.get(k) or b.get("BILLDATE")} for k, b in zip(keys, bills)]


def _with_vendor_bill_dates(
    acctno: str, bills: list[dict[str, Any]], *, newest_first: bool = False
) -> list[dict[str, Any]]:
    """One vendor's bills with the supplier's document date, re-sorted by it."""
    out = _show_vendor_bill_dates(bills, acctno)
    if out is bills:
        return bills
    out.sort(
        key=lambda b: (str(b.get("BILLDATE") or ""), str(b.get("BILLNO") or "")),
        reverse=newest_first,
    )
    return out


@router.get("/api/bills")
def api_bills(request: Request, acctno: str = "", noteno: str = ""):
    _, err = _require_api(request)
    if err:
        return err
    settings = _settings()
    acct = (acctno or "").strip()
    note = (noteno or "").strip()
    if not acct:
        return []
    try:
        if note:
            rows = list_bills_for_edit(settings.site, acct, note)
        else:
            rows = list_pickable_bills(settings.site, acct)
        rows = with_matched_vat(rows, acct)
    except RuntimeError as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)
    rows = _with_vendor_bill_dates(acct, rows, newest_first=True)
    # Edit list: bills already on the note stay on top.
    rows.sort(key=lambda b: not b.get("attached"))
    return rows


@router.get("/api/banks")
def api_banks(request: Request, acctno: str = ""):
    _, err = _require_api(request)
    if err:
        return err
    client = get_pay_notes_supabase_client()
    return list_vendor_banks(client, acctno)


@router.get("/api/company-pay-accounts")
def api_company_pay_accounts(request: Request):
    _, err = _require_api(request)
    if err:
        return err
    return list_company_pay_accounts()


@router.get("/api/cash-buy/bills")
def api_cash_buy_bills(request: Request, acctno: str = ""):
    """Unpaid cash / COD purchase bills pending ซื้อสด settle."""
    _, err = _require_api(request)
    if err:
        return err
    settings = _settings()
    acct = (acctno or "").strip() or None
    try:
        rows = with_matched_vat(list_cash_buy_bills(settings.site, acctno=acct))
    except RuntimeError as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)
    out = _show_vendor_bill_dates(rows)
    if out is not rows:
        # Same order as the SQL (date desc, vendor, bill desc), by the date shown.
        out.sort(key=lambda b: str(b.get("BILLNO") or ""), reverse=True)
        out.sort(key=lambda b: str(b.get("ACCTNO") or ""))
        out.sort(key=lambda b: str(b.get("BILLDATE") or ""), reverse=True)
    return out


def _cash_buy_history_status(*, voucno: str, has_proof: bool) -> str:
    vo = (voucno or "").strip()
    if not vo:
        return "ชำระแล้ว · ไม่มีใบสำคัญจ่าย"
    if has_proof:
        return "ชำระแล้ว"
    return "ชำระแล้ว · รอหลักฐาน"


@router.get("/api/cash-buy/history")
def api_cash_buy_history(
    request: Request,
    q: str = "",
    date_from: str = "",
    date_to: str = "",
    page: int = 1,
    page_size: int = 25,
):
    """Paid cash / COD bills from PARTS9 (and new-system vouchers), paginated."""
    _, err = _require_api(request)
    if err:
        return err
    settings = _settings()
    client = get_pay_notes_supabase_client()
    # Filter by the bill date shown. If that lookup fails, filter and show
    # PIMAS.BILLDATE so the two still agree.
    missed: list[tuple[str, str]] = []
    extra: list[tuple[str, str]] = []
    show_vendor_dates = True
    d_from, d_to = parse_iso_date(date_from), parse_iso_date(date_to)
    if d_from or d_to:
        try:
            missed, extra = cash_bill_date_shifts(client, d_from, d_to)
        except Exception:
            logger.exception("cash bill date shifts unavailable; filtering by PIMAS.BILLDATE")
            show_vendor_dates = False
    try:
        board = list_cash_buy_history(
            settings.site,
            q=q,
            date_from=date_from or None,
            date_to=date_to or None,
            page=page,
            page_size=page_size,
            missed=missed,
            extra=extra,
        )
    except RuntimeError as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)

    items = list(board.get("items") or [])
    if show_vendor_dates:
        items = _show_vendor_bill_dates(items)
    reminders = list_reminders(client, acctnos=[str(r.get("ACCTNO") or "") for r in items])
    rem_by_key = {
        (str(r.get("acctno") or "").strip(), str(r.get("noteno") or "").strip()): r
        for r in reminders
        if r.get("acctno") and r.get("noteno")
    }
    voucnums = [str(r.get("VOUCNO2") or "").strip() for r in items if str(r.get("VOUCNO2") or "").strip()]
    pay_info = bpdet_pay_info_map(settings.site, voucnums)

    out_rows: list[dict[str, Any]] = []
    for row in items:
        acct = str(row.get("ACCTNO") or "").strip()
        note = str(row.get("NOTENO") or "").strip()
        voucno = str(row.get("VOUCNO2") or "").strip()
        rem = rem_by_key.get((acct, note)) if acct and note else None
        proofs = list_folder(client, payment_image_prefix(voucno)) if voucno else []
        has_proof = bool(proofs)
        bp = pay_info.get(voucno) or {}
        pay_bank_key = str((rem or {}).get("pay_bank") or "").strip()
        pay_bank_label = ""
        if pay_bank_key:
            pay_bank_label = resolve_company_pay_account(pay_bank_key).get("label") or pay_bank_key
        elif bp.get("bankname"):
            pay_bank_label = str(bp.get("bankname") or "")
        pay_date = (
            str(bp.get("chkdate") or "").strip()
            or str(row.get("VOUCDATE2") or "").strip()
            or str((rem or {}).get("due_date") or "").strip()
        )
        issuer = ""
        if rem:
            rem = _enrich_reminder_issuer(rem)
            issuer = str(rem.get("issuer_label") or "").strip()
        status = _cash_buy_history_status(voucno=voucno, has_proof=has_proof)
        out_rows.append(
            {
                **row,
                "voucno": voucno,
                "pay_date": pay_date or None,
                "issuer_label": issuer or None,
                "pay_bank": pay_bank_key or None,
                "pay_bank_label": pay_bank_label or None,
                "has_proof": has_proof,
                "payment_images": proofs,
                "reminder": rem,
                "chkno": bp.get("chkno") or None,
                "settle_method": bp.get("settle_method")
                or (str((rem or {}).get("settle_method") or "").strip().lower() or None),
                "pay_status": status,
                "pay_status_code": (
                    "paid_no_voucher"
                    if not voucno
                    else ("paid" if has_proof else "paid_await_proof")
                ),
            }
        )

    return {
        **board,
        "items": out_rows,
    }


@router.post("/api/cash-buy/settle")
def api_cash_buy_settle(request: Request, body: CashBuySettle):
    """One-shot ซื้อสด: note + voucher with vendor + company banks and transfer date."""
    ident, err = _require_api(request)
    if err:
        return err
    settings = _settings()
    acct = body.acctno.strip()
    billnos = [b.strip() for b in body.billnos if (b or "").strip()]
    if not acct:
        return JSONResponse({"error": "acctno required", "code": "validation"}, status_code=400)
    if not billnos:
        return JSONResponse({"error": "select at least one bill", "code": "validation"}, status_code=400)
    if not (body.bank_id or "").strip():
        return JSONResponse({"error": "vendor bank required", "code": "validation"}, status_code=400)

    method = (body.settle_method or "transfer").strip().lower()
    if method not in ("transfer", "cheque", "cash"):
        method = "transfer"
    chkno = (body.chkno or "").strip()
    if method == "transfer" and not chkno:
        chkno = "โอน"
    if method == "cheque" and not chkno:
        return JSONResponse({"error": "cheque number (CHKNO) required", "code": "validation"}, status_code=400)

    try:
        chkdate = _parse_due(body.chkdate)
    except ValueError:
        return JSONResponse({"error": "chkdate required (YYYY-MM-DD)", "code": "validation"}, status_code=400)

    issuer_label = _issuer_label_for_identity(
        ident, confirm_unmapped=bool(body.confirm_unmapped)
    )
    if isinstance(issuer_label, JSONResponse):
        return issuer_label

    client = get_pay_notes_supabase_client()
    bank = get_vendor_bank(client, body.bank_id)
    if not bank or bank.get("acctno", "").strip() != acct:
        return JSONResponse({"error": "invalid bank for vendor", "code": "validation"}, status_code=400)

    pay_bank_key = (body.pay_bank or "").strip() or default_pay_bank_key_for_acctno(acct)
    pay_acct = resolve_company_pay_account(pay_bank_key)

    try:
        bare = allocate_cash_buy_noteno(settings=settings)
    except PayNoteWriteError as exc:
        status = 403 if exc.code == "write_disabled" else 400
        if exc.code == "writer_not_configured":
            status = 503
        return JSONResponse({"error": str(exc), "code": exc.code}, status_code=status)

    acctname = (body.acctname or "").strip()
    if not acctname:
        try:
            preview = list_cash_buy_bills(settings.site, acctno=acct)
        except RuntimeError as exc:
            return JSONResponse({"error": str(exc)}, status_code=502)
        wanted = set(billnos)
        for row in preview:
            if str(row.get("BILLNO") or "").strip() in wanted:
                acctname = str(row.get("ACCTNAME") or "").strip()
                if acctname:
                    break
        if not acctname:
            acctname = acct

    try:
        kss = create_pay_note(
            settings=settings,
            acctno=acct,
            acctname=acctname,
            noteno=bare,
            billnos=billnos,
            operator=ident.display_name if ident else None,
            pay_kind="cash",
        )
    except PayNoteWriteError as exc:
        return JSONResponse({"error": str(exc), "code": exc.code}, status_code=400)

    note = str(kss.get("noteno") or bare).strip()
    billamt = float(kss.get("billamt") or 0)
    rem_fields = resolve_remark_fields(
        acct,
        bill_month=body.bill_month,
        remark_extra=body.remark_extra,
        remark=body.remark,
    )
    rem_row: dict[str, Any] = {
        "acctno": acct,
        "noteno": note,
        "due_date": chkdate,
        "bank_id": body.bank_id,
        "discount_mode": "amount",
        "discount_input": 0.0,
        "discount_amount": 0.0,
        "settle_method": "transfer" if method == "cash" else method,
        "pay_bank": pay_acct["key"],
        **rem_fields,
        "created_by": ident.line_user_id if ident else None,
        "issuer_label": issuer_label or None,
    }
    try:
        rem = insert_reminder(client, rem_row)
    except Exception as exc:
        rolled_back = False
        rollback_error = None
        try:
            cancel_unvouchered_pay_note(settings=settings, acctno=acct, noteno=note)
            rolled_back = True
        except Exception as cancel_exc:
            rollback_error = str(cancel_exc)
        payload = {
            "error": f"reminder failed: {exc}",
            "code": "reminder_failed",
            "noteno": note,
            "kss_rolled_back": rolled_back,
        }
        if rollback_error:
            payload["kss_rollback_error"] = rollback_error
        return JSONResponse(payload, status_code=500)

    bpdet_lines = [
        bpdet_line_from_payment(
            settle_method=method,
            chkno=chkno,
            chkamt=billamt,
            chkdate=chkdate,
            pay_bank_key=pay_acct["key"],
        )
    ]
    try:
        voucher = create_voucher(
            settings=settings,
            acctno=acct,
            noteno=note,
            discount=0.0,
            bpdet_lines=bpdet_lines,
            operator=ident.display_name if ident else None,
        )
    except PayNoteWriteError as exc:
        # Note + reminder exist — operator can finish from รอชำระ.
        return JSONResponse(
            {
                "error": str(exc),
                "code": exc.code,
                "note_created": True,
                "acctno": acct,
                "noteno": note,
                "reminder": rem,
                **noteno_meta(note),
            },
            status_code=400,
        )

    rem = patch_reminder(
        client,
        acct,
        note,
        {
            "settle_method": method,
            "pay_bank": pay_acct["key"],
            "updated_at": datetime.now(_BKK).isoformat(),
        },
    )
    return {
        **kss,
        **voucher,
        "reminder": rem,
        "settle_method": method,
        "pay_bank": pay_acct["key"],
        "chkdate": chkdate,
        "vendor_bank": bank,
        "company_bank": pay_acct,
        "stage": "await_proof",
        "has_proof": False,
        **noteno_meta(note),
        **_workflow_meta(voucno=str(voucher.get("voucno") or ""), has_proof=False),
    }


def _bank_row_or_error(body: BankCreate | BankUpdate):
    try:
        return vendor_bank_payload(
            acctno=body.acctno,
            bank_name=body.bank_name,
            bank_account_name=body.bank_account_name,
            bank_account_number=body.bank_account_number,
            bank_branch=body.bank_branch,
            account_type=body.account_type,
            is_default=body.is_default,
        )
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@router.post("/api/banks")
def api_bank_create(request: Request, body: BankCreate):
    _, err = _require_api(request)
    if err:
        return err
    row = _bank_row_or_error(body)
    if isinstance(row, JSONResponse):
        return row
    client = get_pay_notes_supabase_client()
    saved = insert_vendor_bank(client, row)
    bank_id = str(saved.get("bank_id") or "")
    if row.get("is_default") and bank_id:
        clear_other_default_banks(client, row["acctno"], bank_id)
        saved["is_default"] = True
    return saved


@router.patch("/api/banks")
def api_bank_patch(request: Request, body: BankUpdate, bank_id: str = ""):
    _, err = _require_api(request)
    if err:
        return err
    bank_id = (bank_id or "").strip()
    if not bank_id:
        return JSONResponse({"error": "bank_id required"}, status_code=400)
    row = _bank_row_or_error(body)
    if isinstance(row, JSONResponse):
        return row
    client = get_pay_notes_supabase_client()
    existing = get_vendor_bank(client, bank_id)
    if not existing or (existing.get("acctno") or "").strip() != row["acctno"]:
        return JSONResponse({"error": "invalid bank for vendor"}, status_code=400)
    saved = update_vendor_bank(client, bank_id, row)
    if not saved:
        return JSONResponse({"error": "invalid bank for vendor"}, status_code=400)
    if row.get("is_default"):
        clear_other_default_banks(client, row["acctno"], bank_id)
        saved["is_default"] = True
    return saved


@router.get("/api/pending")
def api_pending(request: Request):
    _, err = _require_api(request)
    if err:
        return err
    settings = _settings()
    client = get_pay_notes_supabase_client()
    try:
        rows = list_pending_notes(settings.site, list_pending_reminders(client))
    except RuntimeError as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)
    out = []
    for row in rows:
        out.append(_with_workflow({**row, "stage": "pending"}))
    return out


@router.patch("/api/reminder")
def api_reminder_patch(request: Request, acctno: str, noteno: str, body: ReminderPatch):
    _, err = _require_api(request)
    if err:
        return err
    client = get_pay_notes_supabase_client()
    patch: dict[str, Any] = {"updated_at": datetime.now(_BKK).isoformat()}
    if body.due_date:
        patch["due_date"] = _parse_due(body.due_date)
    if body.bank_id:
        patch["bank_id"] = body.bank_id
    if body.remark is not None or body.bill_month is not None or body.remark_extra is not None:
        existing = get_reminder(client, acctno, noteno) or {}
        rem_fields = resolve_remark_fields(
            acctno,
            bill_month=body.bill_month,
            remark_extra=body.remark_extra,
            remark=body.remark,
            existing=existing,
        )
        patch.update(rem_fields)
    if body.kbiz_datetime is not None:
        patch["kbiz_datetime"] = _parse_kbiz_datetime(body.kbiz_datetime)
    if body.settle_method is not None:
        try:
            method = _normalize_note_pay_method(body.settle_method)
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        patch["settle_method"] = method
        if method == "cheque" and body.kbiz_datetime is None:
            patch["kbiz_datetime"] = None
    row = patch_reminder(client, acctno, noteno, patch)
    return row


@router.post("/api/images/bill")
async def api_upload_bill_image(
    request: Request,
    acctno: str = Form(...),
    noteno: str = Form(...),
    file: UploadFile = File(...),
):
    _, err = _require_api(request)
    if err:
        return err
    data = await file.read()
    if not data:
        return JSONResponse({"error": "empty file"}, status_code=400)
    acct = acctno.strip()
    note = noteno.strip()
    if not acct or not note:
        return JSONResponse({"error": "acctno and noteno required"}, status_code=400)
    prefix = bill_image_prefix(acct, note)
    name = safe_storage_filename(file.filename, default="upload.jpg")
    path = f"{prefix}/{name}"
    client = get_pay_notes_supabase_client()
    try:
        upload_bytes(client, path, data, content_type=file.content_type or "image/jpeg")
    except Exception as exc:
        return JSONResponse({"error": "upload failed", "detail": str(exc)}, status_code=400)
    return {"path": path, "url": public_url(path)}


@router.get("/api/images/bill")
def api_list_bill_images(request: Request, acctno: str = "", noteno: str = ""):
    _, err = _require_api(request)
    if err:
        return err
    client = get_pay_notes_supabase_client()
    return list_folder(client, bill_image_prefix(acctno, noteno))


@router.delete("/api/images/bill")
def api_delete_bill_image(
    request: Request,
    acctno: str = "",
    noteno: str = "",
    path: str = "",
):
    """Remove one bill image. Allowed before the note is vouchered, including the last image."""
    _, err = _require_api(request)
    if err:
        return err
    acct = (acctno or "").strip()
    note = (noteno or "").strip()
    rel = (path or "").strip().lstrip("/")
    if not acct or not note:
        return JSONResponse({"error": "acctno and noteno required"}, status_code=400)
    if not rel:
        return JSONResponse({"error": "path required"}, status_code=400)
    prefix = bill_image_prefix(acct, note).strip("/")
    if not rel.startswith(prefix + "/"):
        return JSONResponse({"error": "path not under this note"}, status_code=400)
    settings = _settings()
    try:
        header = get_note_header(settings.site, acct, note)
    except RuntimeError as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)
    if header:
        voucno = (header.get("voucno") or header.get("VOUCNO") or "").strip()
        vouced = str(header.get("VOUCED") or "N").strip().upper() == "Y"
        if voucno or vouced:
            return JSONResponse(
                {
                    "error": "cannot remove bill image after payment is recorded",
                    "code": "already_vouchered",
                },
                status_code=409,
            )
    client = get_pay_notes_supabase_client()
    existing = list_folder(client, prefix)
    if not any((item.get("path") or "").lstrip("/") == rel for item in existing):
        return JSONResponse({"error": "image not found"}, status_code=404)
    remove_paths(client, [rel])
    remaining = list_folder(client, prefix)
    return {"deleted": rel, "remaining": remaining}


def _issuer_label_for_identity(ident, *, confirm_unmapped: bool = False) -> str | JSONResponse:
    """Resolve printable preparer name; 409 when staff profile is missing."""
    from src.staff.errors import StaffMappingError
    from src.staff.profiles import issuer_label_for_actor, require_staff_mapping

    line_uid = (ident.line_user_id if ident else "") or ""
    display = (ident.display_name if ident else "") or ""
    try:
        mapped = require_staff_mapping(line_uid, display)
        if mapped.get("issuer_label"):
            return str(mapped["issuer_label"])
    except StaffMappingError as exc:
        if not confirm_unmapped:
            return JSONResponse(
                {"error": exc.message, "code": exc.code},
                status_code=exc.status,
            )
    return issuer_label_for_actor(line_user_id=line_uid, display_name=display)


def _enrich_reminder_issuer(rem: dict[str, Any] | None) -> dict[str, Any] | None:
    """Prefer snapshotted issuer_label; fall back via created_by LINE user id."""
    if not rem:
        return rem
    out = dict(rem)
    if str(out.get("issuer_label") or "").strip():
        return out
    from src.staff.profiles import issuer_label_for_actor

    label = issuer_label_for_actor(line_user_id=str(out.get("created_by") or ""))
    if label:
        out["issuer_label"] = label
    return out


@router.post("/api/notes")
def api_create_note(request: Request, body: NoteCreate):
    ident, err = _require_api(request)
    if err:
        return err
    settings = _settings()
    acct = body.acctno.strip()
    bare = display_noteno(body.noteno.strip())
    if not bare:
        return JSONResponse({"error": "noteno required"}, status_code=400)
    if len(bare) > 15:
        return JSONResponse({"error": "NOTENO max 15 chars"}, status_code=400)
    if not body.billnos:
        return JSONResponse({"error": "select at least one bill"}, status_code=400)
    try:
        settle_method = _normalize_note_pay_method(body.settle_method)
    except ValueError as exc:
        return JSONResponse({"error": str(exc), "code": "validation"}, status_code=400)

    issuer_label = _issuer_label_for_identity(
        ident, confirm_unmapped=bool(body.confirm_unmapped)
    )
    if isinstance(issuer_label, JSONResponse):
        return issuer_label

    client = get_pay_notes_supabase_client()
    bank = get_vendor_bank(client, body.bank_id)
    if not bank or bank.get("acctno", "").strip() != acct:
        return JSONResponse({"error": "invalid bank for vendor"}, status_code=400)

    images = list_folder(client, bill_image_prefix(acct, bare))
    if not images:
        return JSONResponse({"error": "upload at least one bill image first"}, status_code=400)

    # KSS + Supabase cannot share one ACID tx. Write KSS first, then reminder;
    # if reminder fails, compensate by canceling the unvouchered KSS note.
    recovered = False
    stored = bare
    if open_unvouchered_note_exists(settings.site, acct, bare):
        # Legacy orphan from before compensate: attach reminder only.
        if get_reminder(client, acct, bare):
            return JSONResponse({"error": "note already exists in KSS"}, status_code=409)
        header = get_note_header(settings.site, acct, bare)
        if not header:
            return JSONResponse({"error": "note already exists in KSS"}, status_code=409)
        stored = bare
        kss = {
            "acctno": acct,
            "noteno": stored,
            "noteno_display": display_noteno(stored),
            "billcnt": int(header.get("BILLCNT") or 0),
            "billamt": float(header.get("BILLAMT") or 0),
            "notedate": header.get("NOTEDATE"),
            "jourmode": str(header.get("JOURMODE") or "1").strip() or "1",
            "recovered": True,
        }
        recovered = True
    else:
        try:
            kss = create_pay_note(
                settings=settings,
                acctno=acct,
                acctname=body.acctname.strip(),
                noteno=bare,
                billnos=body.billnos,
                operator=ident.display_name if ident else None,
                pay_kind="credit",
            )
            stored = str(kss.get("noteno") or bare).strip()
            if stored != bare:
                relocate_bill_images(client, acct, bare, stored)
        except PayNoteWriteError as exc:
            return JSONResponse({"error": str(exc), "code": exc.code}, status_code=400)

    note = stored

    billamt = float(kss.get("billamt") or 0)
    try:
        discount_mode, discount_input, discount_amount = _resolve_discount(
            billamt, body.discount_mode, body.discount_input
        )
    except ValueError as exc:
        if not recovered:
            try:
                cancel_unvouchered_pay_note(settings=settings, acctno=acct, noteno=note)
            except Exception:
                pass
        return JSONResponse({"error": str(exc), "code": "validation"}, status_code=400)

    due = _parse_due(body.due_date)
    rem_fields = resolve_remark_fields(
        acct,
        bill_month=body.bill_month,
        remark_extra=body.remark_extra,
        remark=body.remark,
    )
    kbiz_dt = None if settle_method == "cheque" else _parse_kbiz_datetime(body.kbiz_datetime)
    rem_row: dict[str, Any] = {
        "acctno": acct,
        "noteno": note,
        "due_date": due,
        "bank_id": body.bank_id,
        "discount_mode": discount_mode,
        "discount_input": discount_input,
        "discount_amount": discount_amount,
        "settle_method": settle_method,
        **rem_fields,
        "created_by": ident.line_user_id if ident else None,
        "issuer_label": issuer_label or None,
    }
    if kbiz_dt:
        rem_row["kbiz_datetime"] = kbiz_dt
    try:
        rem = insert_reminder(client, rem_row)
    except Exception as exc:
        rolled_back = False
        rollback_error = None
        if not recovered:
            try:
                cancel_unvouchered_pay_note(settings=settings, acctno=acct, noteno=note)
                rolled_back = True
            except Exception as cancel_exc:
                rollback_error = str(cancel_exc)
        payload = {
            "error": f"reminder failed: {exc}",
            "code": "reminder_failed",
            "noteno": note,
            "kss_rolled_back": rolled_back,
        }
        if rollback_error:
            payload["kss_rollback_error"] = rollback_error
        return JSONResponse(payload, status_code=500)
    return {**kss, "reminder": rem, **noteno_meta(stored)}


@router.get("/api/notes")
def api_list_notes(request: Request, acctno: str = "", noteno: str = ""):
    _, err = _require_api(request)
    if err:
        return err
    if (noteno or "").strip():
        acct = (acctno or "").strip()
        if not acct:
            return JSONResponse({"error": "acctno required with noteno"}, status_code=400)
        settings = _settings()
        return _note_detail_response(settings, acct, noteno.strip())
    settings = _settings()
    client = get_pay_notes_supabase_client()
    acct = acctno.strip()
    reminders = list_reminders(client, acctnos=[acct] if acct else None)
    try:
        pending = list_pending_notes(settings.site, reminders)
        vouchered = list_vouchered_notes(settings.site, reminders)
    except RuntimeError as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)
    try:
        proof_prefixes = list_payment_proof_prefixes(client) if vouchered else set()
    except Exception as exc:
        return JSONResponse({"error": f"proof lookup failed: {exc}"}, status_code=502)

    out: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for row in pending:
        key = (row.get("acctno", "").strip(), row.get("noteno", "").strip())
        seen.add(key)
        out.append(_with_workflow(row))
    for row in vouchered:
        key = (row.get("acctno", "").strip(), row.get("noteno", "").strip())
        if key in seen:
            continue
        has_proof = payment_image_prefix(str(row.get("voucno") or "")) in proof_prefixes
        out.append(_with_workflow({**row, "has_proof": has_proof}, has_proof=has_proof))
    out.sort(
        key=lambda x: (
            (x.get("reminder") or {}).get("due_date") or "",
            x.get("noteno") or "",
        )
    )
    return out


@router.patch("/api/notes")
def api_update_note(request: Request, acctno: str, noteno: str, body: NoteUpdate):
    ident, err = _require_api(request)
    if err:
        return err
    settings = _settings()
    acct = acctno.strip()
    note = noteno.strip()
    if not body.billnos:
        return JSONResponse({"error": "select at least one bill"}, status_code=400)

    client = get_pay_notes_supabase_client()
    rem = get_reminder(client, acct, note)
    if not rem:
        return JSONResponse({"error": "reminder not found"}, status_code=404)

    header = get_note_header(settings.site, acct, note)
    if not header:
        return JSONResponse({"error": "note not found in KSS"}, status_code=404)
    if (header.get("voucno") or "").strip() or str(header.get("VOUCED") or "N").strip().upper() == "Y":
        return JSONResponse({"error": "note is not editable", "code": "not_editable"}, status_code=409)

    try:
        kss = update_pay_note(
            settings=settings,
            acctno=acct,
            noteno=note,
            billnos=body.billnos,
            operator=ident.display_name if ident else None,
        )
    except PayNoteWriteError as exc:
        status = 409 if exc.code == "not_editable" else 400
        return JSONResponse({"error": str(exc), "code": exc.code}, status_code=status)

    billamt = float(kss.get("billamt") or 0)
    patch: dict[str, Any] = {"updated_at": datetime.now(_BKK).isoformat()}
    if body.due_date:
        patch["due_date"] = _parse_due(body.due_date)
    if body.bank_id:
        bank = get_vendor_bank(client, body.bank_id)
        if not bank or bank.get("acctno", "").strip() != acct:
            return JSONResponse({"error": "invalid bank for vendor"}, status_code=400)
        patch["bank_id"] = body.bank_id
    if body.remark is not None or body.bill_month is not None or body.remark_extra is not None:
        rem_fields = resolve_remark_fields(
            acct,
            bill_month=body.bill_month,
            remark_extra=body.remark_extra,
            remark=body.remark,
            existing=rem,
        )
        patch.update(rem_fields)
    if body.settle_method is not None:
        try:
            method = _normalize_note_pay_method(body.settle_method)
        except ValueError as exc:
            return JSONResponse({"error": str(exc), "code": "validation"}, status_code=400)
        patch["settle_method"] = method
        if method == "cheque" and body.kbiz_datetime is None:
            patch["kbiz_datetime"] = None
    if body.kbiz_datetime is not None:
        patch["kbiz_datetime"] = _parse_kbiz_datetime(body.kbiz_datetime)
        if patch.get("settle_method") == "cheque" or (
            "settle_method" not in patch and (rem.get("settle_method") or "") == "cheque"
        ):
            patch["kbiz_datetime"] = None
    if body.discount_mode is not None or body.discount_input is not None:
        mode = body.discount_mode if body.discount_mode is not None else rem.get("discount_mode", "amount")
        raw = body.discount_input if body.discount_input is not None else rem.get("discount_input", 0)
        try:
            discount_mode, discount_input, discount_amount = _resolve_discount(billamt, mode, float(raw or 0))
        except ValueError as exc:
            return JSONResponse({"error": str(exc), "code": "validation"}, status_code=400)
        patch["discount_mode"] = discount_mode
        patch["discount_input"] = discount_input
        patch["discount_amount"] = discount_amount

    updated = patch_reminder(client, acct, note, patch)
    return {**kss, "reminder": updated, **_workflow_meta()}


@router.delete("/api/notes")
def api_cancel_note(request: Request, acctno: str = "", noteno: str = ""):
    """Soft-cancel an unpaid (unvouchered) note: CANCELED='Y' + free bills + drop reminder."""
    _, err = _require_api(request)
    if err:
        return err
    settings = _settings()
    acct = (acctno or "").strip()
    note = (noteno or "").strip()
    if not acct or not note:
        return JSONResponse({"error": "acctno and noteno required"}, status_code=400)

    client = get_pay_notes_supabase_client()
    rem = get_reminder(client, acct, note)
    header = get_note_header(settings.site, acct, note)

    if header:
        if (header.get("voucno") or "").strip() or str(header.get("VOUCED") or "N").strip().upper() == "Y":
            return JSONResponse(
                {"error": "cannot cancel vouchered note", "code": "already_vouchered"},
                status_code=409,
            )
    elif not rem:
        return JSONResponse({"error": "note not found"}, status_code=404)

    kss_result: dict[str, Any] = {"canceled": False, "reason": "not_in_kss"}
    if header:
        try:
            kss_result = cancel_unvouchered_pay_note(
                settings=settings, acctno=acct, noteno=note
            )
        except PayNoteWriteError as exc:
            status = 409 if exc.code in ("already_vouchered", "not_editable") else 400
            if exc.code == "write_disabled":
                status = 403
            return JSONResponse({"error": str(exc), "code": exc.code}, status_code=status)

    reminder_deleted = False
    try:
        reminder_deleted = delete_reminder(client, acct, note)
    except Exception as exc:
        return JSONResponse(
            {
                "error": f"KSS canceled but reminder delete failed: {exc}",
                "code": "reminder_delete_failed",
                "acctno": acct,
                "noteno": note,
                "kss": kss_result,
            },
            status_code=500,
        )

    images_removed: list[str] = []
    try:
        images = list_folder(client, bill_image_prefix(acct, note))
        paths = [str(x.get("path") or "") for x in images if x.get("path")]
        if paths:
            images_removed = remove_paths(client, paths)
    except Exception:
        images_removed = []

    return {
        "acctno": acct,
        "noteno": note,
        "canceled": bool(kss_result.get("canceled")) or not header,
        "kss": kss_result,
        "reminder_deleted": reminder_deleted,
        "images_removed": len(images_removed),
    }


def _note_totals(header: dict[str, Any], reminder: dict[str, Any] | None) -> dict[str, Any]:
    billamt = float(header.get("BILLAMT") or 0)
    voucno = (header.get("voucno") or header.get("VOUCNO") or "").strip()
    rem = reminder or {}
    if voucno:
        disc = float(header.get("DISCOUNT") or rem.get("discount_amount") or 0)
        # KSS stores a zero total as NULL, e.g. note surcharge offset by a pay discount.
        if not header.get("DISCOUNT") and disc < 0 and abs(float(header.get("NETAMT") or 0) - billamt) < 0.005:
            disc = 0.0
        net = float(header.get("NETAMT") or 0) or round(billamt - disc, 2)
        split = split_voucher_discount(disc, rem, netamt=net)
    else:
        disc = float(rem.get("discount_amount") or 0)
        net = round(billamt - disc, 2)
        split = {"note_discount": disc, "pay_discount": 0.0}
    return {
        "billcnt": int(header.get("BILLCNT") or 0),
        "billamt": billamt,
        "discount": disc,
        **split,
        "netamt": net,
        "net_text": baht_text(net),
    }


def _note_detail_response(settings, acctno: str, noteno: str):
    header = get_note_header(settings.site, acctno, noteno)
    if not header:
        return JSONResponse({"error": "not found"}, status_code=404)
    client = get_pay_notes_supabase_client()
    images = list_folder(client, bill_image_prefix(acctno, noteno))
    proofs: list[dict[str, Any]] = []
    voucno = (header.get("voucno") or "").strip()
    if voucno:
        proofs = list_folder(client, payment_image_prefix(voucno))
    banks = list_vendor_banks(client, acctno)
    rem = get_reminder(client, acctno, noteno)
    rem = _enrich_reminder_issuer(rem)
    if rem and rem.get("bank_id"):
        bank = get_vendor_bank(client, str(rem.get("bank_id") or ""))
        if bank:
            rem["vendor_bank"] = bank
    try:
        vouced = str(header.get("VOUCED") or "N").strip().upper() == "Y"
        bills = list_note_bills_with_lines(
            settings.site,
            acctno,
            noteno,
            unvouchered_only=not voucno and not vouced,
        )
        payments = list_voucher_payments(settings.site, voucno) if voucno else []
    except RuntimeError as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)
    try:
        bills = note_bills_as_billed(bills, acctno, float(header.get("BILLAMT") or 0))
    except MatchedVatError:
        # The note total is already stored; only the per-bill amounts lack VAT.
        logger.exception("matched VAT unavailable for note %s/%s", acctno, noteno)
    bills = _with_vendor_bill_dates(acctno, bills)
    totals = _note_totals(header, rem)
    if voucno:
        totals["paid_amt"] = paid_total(payments)
    return {
        "header": header,
        "bills": bills,
        "payments": payments,
        "reminder": rem,
        "totals": totals,
        "bill_images": images,
        "payment_images": proofs,
        "banks": banks,
        **noteno_meta(noteno),
    }


@router.post("/api/vouchers")
def api_create_voucher(request: Request, body: VoucherCreate):
    """Record voucher: discount from reminder; operator enters CHKNO/CHKAMT (settle method)."""
    ident, err = _require_api(request)
    if err:
        return err
    settings = _settings()
    acct = body.acctno.strip()
    note = body.noteno.strip()
    client = get_pay_notes_supabase_client()
    rem = get_reminder(client, acct, note)
    if not rem:
        return JSONResponse({"error": "reminder not found for this note"}, status_code=404)
    bank = get_vendor_bank(client, rem.get("bank_id") or "")
    if not bank:
        return JSONResponse({"error": "vendor bank missing on reminder"}, status_code=400)

    header = get_note_header(settings.site, acct, note)
    if not header:
        return JSONResponse({"error": "note not found in KSS"}, status_code=404)
    billamt = float(header.get("BILLAMT") or 0)
    disc = float(rem.get("discount_amount") or 0)
    # Negative discount is a surcharge so the payable net can match the vendor bill (e.g. -0.01).
    if disc - billamt > 1e-9:
        return JSONResponse({"error": "stored discount invalid"}, status_code=400)
    try:
        pay_disc, disc, net = resolve_pay_discount(billamt, disc, body.pay_discount)
    except ValueError as exc:
        return JSONResponse({"error": str(exc), "code": "validation"}, status_code=400)

    method = (body.settle_method or "transfer").strip().lower()
    if method not in ("transfer", "cheque", "cash"):
        method = "transfer"
    chkno = (body.chkno or "").strip()
    if method == "transfer" and not chkno:
        chkno = "โอน"
    if method == "cheque" and not chkno:
        return JSONResponse({"error": "cheque number (CHKNO) required"}, status_code=400)
    # cash: legacy often leaves CHKNO blank (or rare labels like จ่ายสด) — allow blank

    try:
        chkamt = float(body.chkamt)
    except (TypeError, ValueError):
        return JSONResponse({"error": "CHKAMT required"}, status_code=400)
    if chkamt <= 0 and net > 1e-9:
        return JSONResponse({"error": "CHKAMT must be > 0"}, status_code=400)
    if not amount_matches(chkamt, net, tolerance=0.01):
        return JSONResponse(
            {
                "error": f"ยอดจ่ายจริง ({chkamt:,.2f}) ไม่ตรงกับยอดสุทธิ ({net:,.2f}) — ยังไม่ปิดหนี้",
                "code": "channel_mismatch",
            },
            status_code=400,
        )

    pay_bank_key = (body.pay_bank or "").strip() or default_pay_bank_key_for_acctno(acct)
    if body.bank_gl and not (body.pay_bank or "").strip():
        gl = (body.bank_gl or "").strip()
        for acct_row in list_company_pay_accounts():
            if acct_row.get("gl") == gl:
                pay_bank_key = acct_row["key"]
                break

    chkdate = (body.chkdate or "").strip() or datetime.now(_BKK).date().isoformat()
    bpdet_lines: list[dict[str, Any]] = []
    if chkamt > 1e-9:
        bpdet_lines = [
            bpdet_line_from_payment(
                settle_method=method,
                chkno=chkno,
                chkamt=chkamt,
                chkdate=chkdate,
                pay_bank_key=pay_bank_key,
            )
        ]
    try:
        result = create_voucher(
            settings=settings,
            acctno=acct,
            noteno=note,
            discount=disc,
            bpdet_lines=bpdet_lines,
            operator=ident.display_name if ident else None,
        )
    except PayNoteWriteError as exc:
        return JSONResponse({"error": str(exc), "code": exc.code}, status_code=400)
    pay_acct = resolve_company_pay_account(pay_bank_key)
    rem = patch_reminder(
        client,
        acct,
        note,
        {
            "settle_method": method,
            "pay_bank": pay_acct["key"],
            "updated_at": datetime.now(_BKK).isoformat(),
        },
    )
    return {
        **result,
        "note_discount": round(disc - pay_disc, 2),
        "pay_discount": pay_disc,
        "reminder": rem,
        "settle_method": method,
        "pay_bank": pay_acct["key"],
    }


@router.post("/api/vouchers/cancel")
def api_cancel_voucher(request: Request, body: VoucherCancel):
    """Cancel an await-proof payment: soft-cancel BPDET, restore note to รอชำระ."""
    ident, err = _require_api(request)
    if err:
        return err
    settings = _settings()
    acct = (body.acctno or "").strip()
    note = (body.noteno or "").strip()
    reason = (body.reason or "").strip()
    if not acct or not note:
        return JSONResponse({"error": "acctno and noteno required"}, status_code=400)
    if not reason:
        return JSONResponse(
            {"error": "reason required", "code": "reason_required"},
            status_code=400,
        )
    if len(reason) > 500:
        return JSONResponse(
            {"error": "reason too long (max 500)", "code": "validation"},
            status_code=400,
        )

    client = get_pay_notes_supabase_client()
    rem = get_reminder(client, acct, note)
    if not rem:
        return JSONResponse({"error": "reminder not found for this note"}, status_code=404)

    header = get_note_header(settings.site, acct, note)
    if not header:
        return JSONResponse({"error": "note not found in KSS"}, status_code=404)
    voucno = (header.get("voucno") or header.get("VOUCNO") or "").strip()
    if not voucno or str(header.get("VOUCED") or "N").strip().upper() != "Y":
        return JSONResponse(
            {"error": "note is not vouchered", "code": "not_vouchered"},
            status_code=409,
        )

    proofs = list_folder(client, payment_image_prefix(voucno))
    if proofs:
        return JSONResponse(
            {
                "error": "cannot cancel after proof is attached — remove from ใบสำคัญจ่าย only via support",
                "code": "has_proof",
            },
            status_code=409,
        )

    try:
        kss = cancel_awaiting_proof_payment(
            settings=settings,
            acctno=acct,
            noteno=note,
        )
    except PayNoteWriteError as exc:
        status = 409 if exc.code in (
            "not_vouchered",
            "already_done",
            "already_posted",
            "not_editable",
        ) else 400
        if exc.code == "write_disabled":
            status = 403
        if exc.code == "not_found":
            status = 404
        return JSONResponse({"error": str(exc), "code": exc.code}, status_code=status)

    canceled_voucno = str(kss.get("voucno") or voucno).strip()
    history: dict[str, Any] | None = None
    history_error: str | None = None
    try:
        history = insert_payment_cancel(
            client,
            {
                "acctno": acct,
                "noteno": note,
                "voucno": canceled_voucno,
                "reason": reason,
                "canceled_by": (ident.display_name if ident else None),
                "canceled_at": datetime.now(_BKK).isoformat(),
                "snapshot": {
                    "billamt": kss.get("billamt"),
                    "discount": kss.get("discount"),
                    **split_voucher_discount(kss.get("discount"), rem, netamt=kss.get("netamt")),
                    "netamt": kss.get("netamt"),
                    "voucdate": kss.get("voucdate"),
                    "settle_method": rem.get("settle_method"),
                    "pay_bank": rem.get("pay_bank"),
                    "bpdet_canceled": kss.get("bpdet_canceled"),
                },
            },
        )
    except Exception as exc:
        history_error = str(exc)

    # Drop voucher-time payout stamp; intended settle_method from note create stays.
    rem_patch: dict[str, Any] = {
        "pay_bank": None,
        "updated_at": datetime.now(_BKK).isoformat(),
    }
    # Keep intended transfer|cheque; clear cash-only voucher confirmation.
    if str(rem.get("settle_method") or "").strip().lower() == "cash":
        rem_patch["settle_method"] = "transfer"
    try:
        rem = patch_reminder(client, acct, note, rem_patch) or rem
    except Exception:
        pass

    payload: dict[str, Any] = {
        **kss,
        "reason": reason,
        "reminder": rem,
        "history": history,
        **_workflow_meta(),
    }
    if history_error:
        payload["history_error"] = history_error
        return JSONResponse(payload, status_code=500)
    return payload


@router.get("/api/vouchers/cancel-history")
def api_voucher_cancel_history(
    request: Request,
    acctno: str = "",
    noteno: str = "",
):
    """Cancellation history for a pay note (audit)."""
    _, err = _require_api(request)
    if err:
        return err
    acct = (acctno or "").strip()
    note = (noteno or "").strip()
    if not acct or not note:
        return JSONResponse({"error": "acctno and noteno required"}, status_code=400)
    client = get_pay_notes_supabase_client()
    return {"items": list_payment_cancels(client, acctno=acct, noteno=note)}


@router.get("/api/vouchered")
def api_vouchered(
    request: Request,
    proof: str = "all",
    q: str = "",
    bill_month: str = "",
    date_from: str = "",
    date_to: str = "",
    method: str = "",
    page: int = 1,
    page_size: int = 10,
):
    """One page of vouchered notes, newest payment first. proof=awaiting|done|all.

    ``total`` counts rows matching the filters; ``total_all`` ignores them.
    Proof images are not listed here — the note detail returns them.
    """
    _, err = _require_api(request)
    if err:
        return err
    settings = _settings()
    client = get_pay_notes_supabase_client()
    try:
        rows = list_vouchered_notes(
            settings.site, list_board_reminders(client), with_payment=False
        )
    except RuntimeError as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)
    try:
        proof_prefixes = list_payment_proof_prefixes(client)
    except Exception as exc:
        return JSONResponse({"error": f"proof lookup failed: {exc}"}, status_code=502)

    for row in rows:
        row["has_proof"] = payment_image_prefix(str(row.get("voucno") or "")) in proof_prefixes
    mode = (proof or "all").strip().lower()
    if mode in ("awaiting", "done"):
        rows = [r for r in rows if r["has_proof"] == (mode == "done")]

    matched = filter_vouchered_rows(
        rows, q=q, bill_month=bill_month, date_from=date_from, date_to=date_to
    )
    # BPDET is only needed for the visible page, unless the method itself is the filter.
    wanted_method = (method or "").strip().lower()
    if wanted_method:
        attach_voucher_payment(settings.site, matched)
        matched = [r for r in matched if r.get("settle_method") == wanted_method]

    size = max(1, min(page_size, 100))
    pages = max(1, -(-len(matched) // size))
    current = max(1, min(page, pages))
    items = matched[(current - 1) * size : current * size]
    if not wanted_method:
        attach_voucher_payment(settings.site, items)
    return {
        "items": [_with_workflow(r, has_proof=r["has_proof"]) for r in items],
        "total": len(matched),
        "total_all": len(rows),
        "page": current,
        "page_size": size,
        "pages": pages,
    }


@router.post("/api/images/payment")
async def api_upload_payment_image(
    request: Request,
    voucno: str = Form(...),
    file: UploadFile = File(...),
):
    _, err = _require_api(request)
    if err:
        return err
    data = await file.read()
    if not data:
        return JSONResponse({"error": "empty file"}, status_code=400)
    vo = voucno.strip()
    if not vo:
        return JSONResponse({"error": "voucno required"}, status_code=400)
    prefix = payment_image_prefix(vo)
    name = safe_storage_filename(file.filename, default="proof.jpg")
    path = f"{prefix}/{name}"
    client = get_pay_notes_supabase_client()
    try:
        upload_bytes(client, path, data, content_type=file.content_type or "image/jpeg")
    except Exception as exc:
        return JSONResponse({"error": "upload failed", "detail": str(exc)}, status_code=400)
    return {"path": path, "url": public_url(path)}


@router.delete("/api/images/payment")
def api_delete_payment_image(request: Request, voucno: str = "", path: str = ""):
    """Remove one payment proof image. Refuses if it would leave the voucher with no image."""
    _, err = _require_api(request)
    if err:
        return err
    vo = (voucno or "").strip()
    rel = (path or "").strip().lstrip("/")
    if not vo:
        return JSONResponse({"error": "voucno required"}, status_code=400)
    if not rel:
        return JSONResponse({"error": "path required"}, status_code=400)
    prefix = payment_image_prefix(vo).strip("/")
    if not (rel == prefix or rel.startswith(prefix + "/")):
        return JSONResponse({"error": "path not under this voucher"}, status_code=400)
    client = get_pay_notes_supabase_client()
    existing = list_folder(client, prefix)
    if not any((item.get("path") or "").lstrip("/") == rel for item in existing):
        return JSONResponse({"error": "image not found"}, status_code=404)
    if len(existing) <= 1:
        return JSONResponse(
            {"error": "cannot remove last payment image", "code": "last_image"},
            status_code=400,
        )
    remove_paths(client, [rel])
    remaining = list_folder(client, prefix)
    return {"deleted": rel, "remaining": remaining, "has_proof": bool(remaining)}


@router.get("/api/images/payment")
def api_list_payment_images(request: Request, voucno: str = ""):
    _, err = _require_api(request)
    if err:
        return err
    client = get_pay_notes_supabase_client()
    return list_folder(client, payment_image_prefix(voucno))


def _ai_settings_ok():
    settings = _settings()
    if not settings.ai_available:
        return None, JSONResponse({"error": "ai_disabled", "code": "ai_disabled"}, status_code=503)
    return settings, None


@router.post("/api/ai/scan-bills")
async def api_ai_scan_bills(
    request: Request,
    acctno: str = Form(...),
    files: list[UploadFile] = File(...),
):
    _, err = _require_api(request)
    if err:
        return err
    settings, ai_err = _ai_settings_ok()
    if ai_err:
        return ai_err

    acct = acctno.strip()
    if not acct:
        return JSONResponse({"error": "acctno required"}, status_code=400)

    # Validate files
    if not files:
        return JSONResponse({"error": "at least one file required"}, status_code=400)
    
    if len(files) > 5:
        return JSONResponse({"error": "maximum 5 files allowed"}, status_code=400)
        
    # Read all file contents
    image_data = []
    for i, file in enumerate(files):
        data = await file.read()
        if not data:
            return JSONResponse({"error": f"empty file {i+1}"}, status_code=400)
        
        if len(data) > 10 * 1024 * 1024:  # 10MB limit
            return JSONResponse({"error": f"file {i+1} too large (max 10MB)"}, status_code=400)
            
        image_data.append((data, file.content_type))

    try:
        pickable = with_matched_vat(list_pickable_bills(settings.site, acct), acct)
    except RuntimeError as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)

    try:
        extracted = extract_bill_lines_from_images(
            image_data,
            model=settings.pay_notes_ai_model,
            timeout=settings.pay_notes_ai_timeout_seconds,
        )
    except Exception as exc:
        logger_msg = str(exc)
        return JSONResponse({"error": f"scan failed: {logger_msg}", "code": "ai_error"}, status_code=502)

    matched = match_bill_lines(extracted.get("lines") or [], pickable)
    doc_total = float(extracted.get("total_amount") or 0)
    if doc_total > 0:
        matched["document_total"] = round(doc_total, 2)
        matched["document_total_match"] = abs(doc_total - matched["selected_total"]) <= 0.01
    matched["extraction_warnings"] = list(extracted.get("warnings") or [])
    matched["image_count"] = len(files)
    if extracted.get("usage"):
        matched["usage"] = extracted["usage"]
    return matched


@router.post("/api/ai/verify-payment")
async def api_ai_verify_payment(
    request: Request,
    voucno: str = Form(...),
    file: UploadFile = File(...),
):
    _, err = _require_api(request)
    if err:
        return err
    settings, ai_err = _ai_settings_ok()
    if ai_err:
        return ai_err

    vo = voucno.strip()
    if not vo:
        return JSONResponse({"error": "voucno required"}, status_code=400)

    try:
        header = get_note_by_voucno(settings.site, vo)
    except RuntimeError as exc:
        return JSONResponse({"error": str(exc)}, status_code=502)
    if not header:
        return JSONResponse({"error": "voucher not found"}, status_code=404)

    acct = str(header.get("acctno") or "").strip()
    note = str(header.get("noteno") or "").strip()
    client = get_pay_notes_supabase_client()
    rem = get_reminder(client, acct, note) if acct and note else None
    totals = _note_totals(header, rem)
    expected = float(totals.get("netamt") or 0)

    data = await file.read()
    if not data:
        return JSONResponse({"error": "empty file"}, status_code=400)

    try:
        result = verify_payment_from_image(
            data,
            file.content_type,
            expected_amount=expected,
            model=settings.pay_notes_ai_model,
            timeout=settings.pay_notes_ai_timeout_seconds,
        )
    except Exception as exc:
        return JSONResponse({"error": f"verify failed: {exc}", "code": "ai_error"}, status_code=502)

    return {**result, "voucno": vo, "acctno": acct, "noteno": note}
