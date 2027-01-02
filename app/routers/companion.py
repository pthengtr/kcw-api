from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Literal

from datetime import date, datetime

from fastapi import APIRouter, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from src.companion.config import get_companion_bill_settings
from src.db import get_engine
from src.stock_check.auth import StockCheckIdentity, TokenError, mint_access_token, verify_access_token
from src.stock_check.net import client_ip, is_tailscale_cg_nat
from src.stock_check.config import get_stock_check_settings
from src.tiger_pay.payment_service import (
    PaymentServiceError,
    cancel_payment_attempt,
    force_complete_payment_attempt,
    get_attempt_detail,
    list_bills_with_payment_status,
    send_payment_for_bill,
)
from src.tiger_pay.voucher_service import (
    VoucherServiceError,
    cancel_voucher_attempt,
    create_voucher_for_bill,
    get_voucher_attempt_detail,
)
from src.tiger_pay import cloud_qr_repos, repos
from src.tiger_pay.external_transfer_service import (
    ExternalTransferError,
    cancel_external_transfer,
    confirm_external_transfer,
    get_external_transfer_detail,
    record_external_transfer,
    search_external_transfers,
)
from src.tiger_pay import tr_transfer_qr_service, voucher_repos
from src.tiger_pay.cash_inventory import cached_or_live_cash
from src.tiger_pay.normalize import BANGKOK_TZ
from src.tiger_pay.reconciliation import build_daily_reconciliation
from src.tiger_pay.force_auth import can_force_complete
from src.tiger_pay.submitter import submitter_from_identity
from src.staff_shell.auth import STAFF_COOKIE
from src.staff_shell.wiring import entry_source, shell_page, stamp_staff_session, wire_shell

router = APIRouter(prefix="/companion", tags=["companion"])

_UI_PATH = Path(__file__).resolve().parents[2] / "src" / "companion" / "static" / "index.html"
SESSION_COOKIE = "kcw_companion_token"
SESSION_COOKIE_PATH = "/companion"


def _line_auth_required() -> bool:
    raw = os.getenv("COMPANION_REQUIRE_LINE_AUTH")
    if raw is None or not str(raw).strip():
        return True
    return str(raw).strip().lower() not in {"0", "false", "no", "off"}


def _http_error(
    exc: PaymentServiceError | VoucherServiceError | ExternalTransferError,
) -> HTTPException:
    status = 400
    if exc.code == "not_found" or exc.code == "bill_not_found":
        status = 404
    elif exc.code in {
        "active_attempt_exists",
        "tiger_busy",
        "not_active",
        "not_collect_bill",
        "not_payout_bill",
        "payment_already_completed",
        "voucher_already_completed",
        "not_pendingapproval",
        "already_cancelled",
        "already_confirmed",
        "not_flagged",
        "bill_canceled",
        "bill_processing",
    }:
        status = 409
    elif exc.code in {
        "invalid_payment_type",
        "missing_voucher_num",
        "missing_tiger_id",
        "invalid_image",
        "reason_required",
        "note_required",
        "tender_not_eligible",
    }:
        status = 400
    elif exc.code == "slip_upload_failed":
        status = 502
    elif exc.code in {"tiger_create_unconfirmed", "tiger_cancel_unconfirmed", "tr_qr_not_configured"}:
        status = 503
    detail: dict = {"message": exc.message, "code": exc.code}
    if exc.details:
        detail["details"] = exc.details
    return HTTPException(status_code=status, detail=detail)


def _verify_companion_token(token: str) -> StockCheckIdentity:
    settings = get_stock_check_settings()
    return verify_access_token(
        token,
        secret=settings.stock_check_token_secret,
        expected_branch=settings.stock_check_branch,
        expected_app="companion",
    )


def _require_companion_user(request: Request) -> StockCheckIdentity | None:
    if not _line_auth_required():
        return None
    token = request.cookies.get(SESSION_COOKIE) or ""
    if not token:
        raise HTTPException(
            status_code=401,
            detail={"message": "ต้องเปิดลิงก์จาก LINE", "code": "line_auth_required"},
        )
    try:
        return _verify_companion_token(token)
    except TokenError as exc:
        raise HTTPException(
            status_code=401,
            detail={"message": str(exc), "code": "line_auth_invalid"},
        ) from exc


def _submitter_kwargs(identity: StockCheckIdentity | None) -> dict[str, str | None]:
    submitted_by, submitted_by_name = submitter_from_identity(identity)
    return {
        "submitted_by": submitted_by,
        "submitted_by_name": submitted_by_name,
    }


def _shell_identity(request: Request) -> StockCheckIdentity | None:
    if not _line_auth_required():
        settings = get_stock_check_settings()
        return StockCheckIdentity(
            line_user_id="local",
            display_name="local",
            branch=settings.stock_check_branch,
            app="companion",
        )
    token = request.cookies.get(SESSION_COOKIE) or ""
    if not token:
        return None
    try:
        return _verify_companion_token(token)
    except TokenError:
        return None


def _stamp_companion_session(
    resp,
    identity: StockCheckIdentity,
    *,
    request: Request,
    has_entry_token: bool,
    token: str,
) -> None:
    settings = get_stock_check_settings()
    ttl = max(settings.stock_check_token_ttl_seconds, 3600)
    resp.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        samesite="lax",
        max_age=ttl,
        path=SESSION_COOKIE_PATH,
    )
    had_staff = bool(request.cookies.get(STAFF_COOKIE))
    source, log_open = entry_source(had_staff_cookie=had_staff, has_entry_token=has_entry_token)
    stamp_staff_session(
        resp,
        identity,
        secret=settings.stock_check_token_secret,
        ttl_seconds=ttl,
        service_id="companion",
        source=source,
        path="/companion/",
        log_open=log_open,
    )


@router.get("", response_class=HTMLResponse)
@router.get("/", response_class=HTMLResponse)
def companion_ui(request: Request, t: str | None = None) -> HTMLResponse:
    if not _UI_PATH.is_file():
        raise HTTPException(status_code=404, detail="Companion UI not found")

    settings = get_stock_check_settings()
    raw_html = _UI_PATH.read_text(encoding="utf-8")

    if _line_auth_required() and t:
        try:
            identity = _verify_companion_token(t)
        except TokenError:
            # Expired/invalid ?t= — allow staff session / Tailscale to admit.
            pass
        resp = RedirectResponse(url="/companion/", status_code=303)
        _stamp_companion_session(
            resp, identity, request=request, has_entry_token=True, token=t
        )
        return resp

    identity: StockCheckIdentity | None = None
    if _line_auth_required():
        token = request.cookies.get(SESSION_COOKIE) or ""
        try:
            if not token:
                raise TokenError("missing token")
            identity = _verify_companion_token(token)
        except TokenError:
            if is_tailscale_cg_nat(client_ip(request)):
                minted = mint_access_token(
                    secret=settings.stock_check_token_secret,
                    line_user_id="tailscale",
                    display_name="Tailscale account",
                    branch=settings.stock_check_branch,
                    ttl_seconds=max(settings.stock_check_token_ttl_seconds, 3600),
                    app="companion",
                )
                identity = StockCheckIdentity(
                    line_user_id="tailscale",
                    display_name="Tailscale account",
                    branch=settings.stock_check_branch,
                    app="companion",
                )
                resp = RedirectResponse(url="/companion/", status_code=303)
                _stamp_companion_session(
                    resp, identity, request=request, has_entry_token=False, token=minted
                )
                return resp
            return HTMLResponse(
                "<h1>ต้องเปิดลิงก์จาก LINE</h1><p>พิมพ์ ไทเกอร์ หรือ tiger pay ในแชทแล้วกดลิงก์สาขา</p>",
                status_code=401,
            )
    else:
        identity = _shell_identity(request)

    html = shell_page(
        raw_html,
        service_id="companion",
        api_base="/companion/_shell",
        user_name=(identity.display_name if identity else ""),
        branch=(identity.branch if identity else settings.stock_check_branch),
    )
    resp = HTMLResponse(content=html)
    if identity is not None and settings.stock_check_token_secret:
        # Refresh staff cookie without spamming open logs on reload.
        stamp_staff_session(
            resp,
            identity,
            secret=settings.stock_check_token_secret,
            ttl_seconds=max(settings.stock_check_token_ttl_seconds, 3600),
            service_id="companion",
            log_open=False,
        )
    return resp


wire_shell(
    router,
    current_service_id="companion",
    session_cookie=SESSION_COOKIE,
    session_cookie_path=SESSION_COOKIE_PATH,
    get_secret=lambda: get_stock_check_settings().stock_check_token_secret,
    get_ttl=lambda: max(get_stock_check_settings().stock_check_token_ttl_seconds, 3600),
    get_site=lambda: get_stock_check_settings().stock_check_branch,
    get_app_identity=_shell_identity,
)


@router.get("/me")
def companion_me(request: Request) -> dict:
    ident = _require_companion_user(request)
    engine = get_engine()
    submitted_by, submitted_by_name = submitter_from_identity(ident)
    return {
        "submitted_by": submitted_by,
        "submitted_by_name": submitted_by_name,
        "can_force_complete": can_force_complete(engine, ident),
    }


@router.get("/bills")
def companion_bills(
    request: Request,
    mode: Literal["latest", "today"] | None = Query(
        default=None,
        description="Override POS_BILLS_MODE for this request (latest or today).",
    ),
    limit: Literal["10", "20", "50", "100", "all"] | None = Query(
        default=None,
        description="Override POS_BILLS_LIMIT for this request (10, 20, 50, 100, or all).",
    ),
) -> dict:
    _require_companion_user(request)
    engine = get_engine()
    try:
        bills = list_bills_with_payment_status(engine, mode=mode, limit=limit)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"message": str(exc), "code": "bad_query"}) from exc
    settings = get_companion_bill_settings()
    effective_mode = mode or settings.pos_bills_mode
    if limit is not None:
        effective_limit: int | str = "all" if limit == "all" else int(limit)
    else:
        effective_limit = int(settings.pos_bills_limit)
    return {"bills": bills, "mode": effective_mode, "limit": effective_limit}


@router.post("/bills/{pos_bill_id}/pay")
async def companion_pay_bill(request: Request, pos_bill_id: str) -> dict:
    ident = _require_companion_user(request)
    payment_type = "cash"
    content_type = (request.headers.get("content-type") or "").lower()
    if "application/json" in content_type:
        try:
            payload = await request.json()
        except Exception:
            payload = None
        if isinstance(payload, dict) and payload.get("payment_type") is not None:
            payment_type = str(payload.get("payment_type") or "").strip().lower()
    engine = get_engine()
    try:
        result = await asyncio.to_thread(
            send_payment_for_bill,
            engine,
            pos_bill_id,
            payment_type=payment_type,
            **_submitter_kwargs(ident),
        )
    except PaymentServiceError as exc:
        raise _http_error(exc) from exc
    return result


@router.post("/bills/{pos_bill_id}/voucher")
async def companion_create_voucher(request: Request, pos_bill_id: str) -> dict:
    ident = _require_companion_user(request)
    engine = get_engine()
    try:
        return await asyncio.to_thread(
            create_voucher_for_bill,
            engine,
            pos_bill_id,
            **_submitter_kwargs(ident),
        )
    except VoucherServiceError as exc:
        raise _http_error(exc) from exc


@router.post("/payments/{attempt_id}/cancel")
async def companion_cancel_payment(request: Request, attempt_id: str) -> dict:
    ident = _require_companion_user(request)
    engine = get_engine()
    try:
        result = await asyncio.to_thread(
            cancel_payment_attempt,
            engine,
            attempt_id,
            **_submitter_kwargs(ident),
        )
    except PaymentServiceError as exc:
        raise _http_error(exc) from exc
    return result


@router.post("/payments/{attempt_id}/force-success")
async def companion_force_success(request: Request, attempt_id: str) -> dict:
    ident = _require_companion_user(request)
    engine = get_engine()
    if not can_force_complete(engine, ident):
        raise HTTPException(
            status_code=403,
            detail={
                "message": "ต้องเป็น Tailscale หรือบัญชี admin/exec",
                "code": "force_forbidden",
            },
        )
    submitted_by, submitted_by_name = submitter_from_identity(ident)
    try:
        result = await asyncio.to_thread(
            force_complete_payment_attempt,
            engine,
            attempt_id,
            actor_id=submitted_by,
            actor_name=submitted_by_name,
            clear_device=True,
        )
    except PaymentServiceError as exc:
        raise _http_error(exc) from exc
    return result


@router.post("/vouchers/{attempt_id}/cancel")
async def companion_cancel_voucher(request: Request, attempt_id: str) -> dict:
    ident = _require_companion_user(request)
    engine = get_engine()
    try:
        return await asyncio.to_thread(
            cancel_voucher_attempt,
            engine,
            attempt_id,
            **_submitter_kwargs(ident),
        )
    except VoucherServiceError as exc:
        raise _http_error(exc) from exc


@router.get("/payments/active")
def companion_active_payments(request: Request) -> dict:
    _require_companion_user(request)
    engine = get_engine()
    attempts = repos.list_active_payment_attempts(engine)
    from src.expense_cash.tiger import is_expense_cash_pos_bill_id

    vouchers = [
        row
        for row in voucher_repos.list_active_voucher_attempts(engine)
        if not is_expense_cash_pos_bill_id(row.get("pos_bill_id"))
    ]
    try:
        cloud_qr = cloud_qr_repos.list_active_cloud_qr_payments(engine)
    except Exception:
        cloud_qr = []
    return {"attempts": attempts, "vouchers": vouchers, "cloud_qr": cloud_qr}


@router.get("/payments/{attempt_id}")
def companion_payment_detail(request: Request, attempt_id: str) -> dict:
    _require_companion_user(request)
    engine = get_engine()
    try:
        result = get_attempt_detail(engine, attempt_id)
    except PaymentServiceError as exc:
        raise _http_error(exc) from exc
    return result


@router.get("/cash")
def companion_cash(
    request: Request,
    live: bool = Query(False, description="Query the cashbox now and persist a snapshot."),
) -> dict:
    _require_companion_user(request)
    engine = get_engine()
    try:
        return cached_or_live_cash(engine, live=live)
    except Exception:
        return {
            "snapshot": None,
            "live": False,
            "error": "อ่านสถานะเงินทอนไม่สำเร็จ",
        }


@router.get("/daily-reconciliation")
async def companion_daily_reconciliation(
    request: Request,
    day: str | None = Query(default=None, description="Bangkok business day, YYYY-MM-DD (default today)."),
) -> dict:
    """Read-only Tiger ↔ sales-system reconciliation for the daily summary."""
    _require_companion_user(request)
    biz_day = _parse_day(day, "day") or datetime.now(BANGKOK_TZ).date()
    engine = get_engine()
    return await asyncio.to_thread(build_daily_reconciliation, engine, biz_day)


@router.get("/vouchers/{attempt_id}")
def companion_voucher_detail(request: Request, attempt_id: str) -> dict:
    _require_companion_user(request)
    engine = get_engine()
    try:
        return get_voucher_attempt_detail(engine, attempt_id)
    except VoucherServiceError as exc:
        raise _http_error(exc) from exc


_MAX_SLIP_READ = 10 * 1024 * 1024 + 1


@router.post("/bills/{pos_bill_id}/external-transfer")
async def companion_record_external_transfer(
    request: Request,
    pos_bill_id: str,
    file: UploadFile = File(...),
    note: str = Form(default=""),
) -> dict:
    ident = _require_companion_user(request)
    engine = get_engine()
    data = await file.read(_MAX_SLIP_READ)
    try:
        return await asyncio.to_thread(
            record_external_transfer,
            engine,
            pos_bill_id,
            image_bytes=data,
            content_type=file.content_type,
            note=note,
            **_submitter_kwargs(ident),
        )
    except ExternalTransferError as exc:
        raise _http_error(exc) from exc


def _parse_day(value: str | None, field: str) -> date | None:
    if not value or not value.strip():
        return None
    try:
        return date.fromisoformat(value.strip()[:10])
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail={"message": f"{field} must be YYYY-MM-DD", "code": "bad_query"},
        ) from exc


@router.get("/external-transfers")
def companion_search_external_transfers(
    request: Request,
    q: str | None = Query(default=None),
    date_from: str | None = Query(default=None, alias="from"),
    date_to: str | None = Query(default=None, alias="to"),
    flagged: bool = Query(default=False),
    category: Literal["external", "tr_qr"] | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
) -> dict:
    _require_companion_user(request)
    engine = get_engine()
    return search_external_transfers(
        engine,
        query=q,
        from_day=_parse_day(date_from, "from"),
        to_day=_parse_day(date_to, "to"),
        flagged_only=flagged,
        page=page,
        page_size=page_size,
        **({"category": category} if category else {}),
    )


@router.get("/external-transfers/{transfer_id}")
def companion_external_transfer_detail(request: Request, transfer_id: str) -> dict:
    _require_companion_user(request)
    engine = get_engine()
    try:
        return get_external_transfer_detail(engine, transfer_id)
    except ExternalTransferError as exc:
        raise _http_error(exc) from exc


@router.post("/external-transfers/{transfer_id}/confirm")
async def companion_confirm_external_transfer(
    request: Request, transfer_id: str
) -> dict:
    ident = _require_companion_user(request)
    engine = get_engine()
    if not can_force_complete(engine, ident):
        raise HTTPException(
            status_code=403,
            detail={
                "message": "ต้องเป็น Tailscale หรือบัญชี admin/exec",
                "code": "force_forbidden",
            },
        )
    note = ""
    if "application/json" in (request.headers.get("content-type") or "").lower():
        try:
            payload = await request.json()
        except Exception:
            payload = None
        if isinstance(payload, dict):
            note = str(payload.get("note") or "")
    try:
        return await asyncio.to_thread(
            confirm_external_transfer,
            engine,
            transfer_id,
            note=note,
            **_submitter_kwargs(ident),
        )
    except ExternalTransferError as exc:
        raise _http_error(exc) from exc


@router.post("/external-transfers/{transfer_id}/cancel")
async def companion_cancel_external_transfer(
    request: Request, transfer_id: str
) -> dict:
    ident = _require_companion_user(request)
    reason = ""
    if "application/json" in (request.headers.get("content-type") or "").lower():
        try:
            payload = await request.json()
        except Exception:
            payload = None
        if isinstance(payload, dict):
            reason = str(payload.get("reason") or "")
    engine = get_engine()
    try:
        return await asyncio.to_thread(
            cancel_external_transfer,
            engine,
            transfer_id,
            reason=reason,
            **_submitter_kwargs(ident),
        )
    except ExternalTransferError as exc:
        raise _http_error(exc) from exc


@router.get("/tr-qr/bills")
def companion_tr_qr_bills(
    request: Request,
    mode: Literal["latest", "today"] | None = Query(default=None),
    limit: Literal["10", "20", "50", "100", "all"] | None = Query(default=None),
) -> dict:
    _require_companion_user(request)
    bills = list_bills_with_payment_status(
        get_engine(), mode=mode, limit=limit, tr_transfer_only=True
    )
    return {"bills": bills}


@router.post("/bills/{pos_bill_id}/tr-qr")
def companion_create_tr_qr(request: Request, pos_bill_id: str) -> dict:
    ident = _require_companion_user(request)
    try:
        return tr_transfer_qr_service.create_tr_qr(
            get_engine(), pos_bill_id, **_submitter_kwargs(ident)
        )
    except ExternalTransferError as exc:
        raise _http_error(exc) from exc


@router.get("/tr-qr/{qr_id}")
def companion_tr_qr_detail(request: Request, qr_id: str) -> dict:
    _require_companion_user(request)
    try:
        return tr_transfer_qr_service.get_tr_qr_detail(get_engine(), qr_id)
    except ExternalTransferError as exc:
        raise _http_error(exc) from exc


@router.get("/tr-qr/{qr_id}/image.png")
def companion_tr_qr_image(
    request: Request, qr_id: str, download: bool = Query(default=False)
) -> Response:
    _require_companion_user(request)
    try:
        png, filename = tr_transfer_qr_service.get_tr_qr_image(get_engine(), qr_id)
    except ExternalTransferError as exc:
        raise _http_error(exc) from exc
    safe = "".join(c for c in filename if c.isascii() and (c.isalnum() or c in "-_."))
    disposition = "attachment" if download else "inline"
    return Response(
        content=png,
        media_type="image/png",
        headers={
            "Content-Disposition": f'{disposition}; filename="{safe}"',
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/tr-qr/{qr_id}/evidence")
async def companion_tr_qr_evidence(
    request: Request,
    qr_id: str,
    file: UploadFile = File(...),
    note: str = Form(default=""),
) -> dict:
    ident = _require_companion_user(request)
    data = await file.read(_MAX_SLIP_READ)
    try:
        return await asyncio.to_thread(
            tr_transfer_qr_service.record_tr_qr_evidence,
            get_engine(),
            qr_id,
            image_bytes=data,
            content_type=file.content_type,
            note=note,
            **_submitter_kwargs(ident),
        )
    except ExternalTransferError as exc:
        raise _http_error(exc) from exc


@router.post("/tr-qr/{qr_id}/cancel")
async def companion_cancel_tr_qr(request: Request, qr_id: str) -> dict:
    ident = _require_companion_user(request)
    try:
        payload = await request.json()
    except Exception:
        payload = None
    reason = str(payload.get("reason") or "") if isinstance(payload, dict) else ""
    try:
        return await asyncio.to_thread(
            tr_transfer_qr_service.cancel_tr_qr,
            get_engine(),
            qr_id,
            reason=reason,
            **_submitter_kwargs(ident),
        )
    except ExternalTransferError as exc:
        raise _http_error(exc) from exc
