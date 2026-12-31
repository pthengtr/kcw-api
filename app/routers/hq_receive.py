from __future__ import annotations

import base64
from typing import Any

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

from src.hq_receive.config import get_hq_receive_settings
from src.hq_receive.guards import HqReceiveError
from src.hq_receive.net import is_private_lan
from src.hq_receive.product_lookup import (
    categories_payload,
    create_payload,
    product_payload,
    qtymin_payload,
    search_payload,
    update_payload,
)
from src.hq_receive.access import (
    can_adopt_legacy_bill,
    can_amend_paid_bill,
    can_cancel_credit_note,
    can_unlock_receipt,
)
from src.hq_receive.service import (
    adopt_legacy_bill,
    amend_receipt,
    change_vendor_billno,
    change_vendor_credit_note,
    calc_payload,
    cancel_credit_note,
    cancel_receipt,
    confirm_receipt,
    create_draft,
    create_product_payload,
    claim_detail_payload,
    claim_goods,
    claims_payload,
    credit_note_detail_payload,
    credit_notes_payload,
    discrepancies_payload,
    ensure_claim_receive_barcode_receipt,
    extract_invoice,
    fill_vendor_claim_dn,
    fill_vendor_credit_note,
    get_draft,
    history_detail_payload,
    history_payload,
    lock_receipt,
    match_invoice,
    meta_payload,
    open_lines_payload,
    open_pos_payload,
    open_vendors_payload,
    print_claim_html,
    print_credit_note_html,
    convert_return_to_claim,
    credit_claim_goods,
    receive_claim_goods,
    recover_confirming_receipt,
    return_goods,
    save_draft,
    search_legacy_bills_payload,
    sticker_config,
    sticker_jobs,
    sticker_pending_payload,
    sticker_preview,
    sticker_print,
    unlock_receipt,
    vendors_payload,
)
from src.hq_receive.service_v2 import (  # noqa: E402
    close_po_lines_payload,
    list_sticker_prefs_payload,
    open_do_payload,
    queue_payload,
    resolve_follow_up_payload,
    save_sticker_pref_payload,
    save_vendor_pref_payload,
    scan_product_payload,
    sticker_pref_payload,
    tax_doc_create_payload,
    tax_doc_list_payload,
    vendor_pref_payload,
)
from src.hq_receive.ui import APP, SESSION_COOKIE, page
from src.staff_shell.auth import STAFF_COOKIE, identity_from_staff_cookie_for_app
from src.staff_shell.wiring import entry_source, shell_page, stamp_staff_session, wire_shell
from src.stock_check.auth import TokenError, mint_access_token, verify_access_token
from src.stock_check.net import is_tailscale_cg_nat

router = APIRouter(prefix="/hq-receive", tags=["kcw-hq-receive"])


class ReceiptBody(BaseModel):
    vendor_acctno: str = ""
    vendor_name: str | None = None
    vendor_billno: str = ""
    vendor_bill_date: str | None = None
    receive_date: str | None = None
    pay_method: str = "credit"
    receiver: str = ""
    discount: float = 0
    tax: float = 0
    vat_rate: int | float | None = None
    net: float = 0
    notes: str | None = None
    extraction_id: str | None = None
    po_docnos: list[str] = Field(default_factory=list)
    lines: list[dict[str, Any]] = Field(default_factory=list)
    doc_type: str | None = None
    doc_no: str | None = None
    doc_date: str | None = None
    vat_mode: str | None = None
    calc_mode: str | None = None
    header_discount_type: str | None = None
    header_discount_value: float | None = None
    header_discounts: list[dict[str, Any]] | None = None
    bill_net: float | None = None
    accept_rounding: bool = False


class AmendBody(ReceiptBody):
    """Edit of an unlocked (editing) receipt: the keyed bill again plus the reason."""

    reason: str = ""


class UnlockBody(BaseModel):
    reason: str = ""


class VendorBillnoBody(BaseModel):
    vendor_billno: str = ""
    vendor_bill_date: str = ""
    reason: str = ""


class AdoptBody(BaseModel):
    pimas_billno: str = ""
    vendor_acctno: str = ""


class ReturnLineBody(BaseModel):
    line_no: int
    qty: float = 0
    # Not an override: the credit always uses the purchase line. Accepted only so a
    # page opened before the price was locked is refused when it sends another price.
    cost: float | None = None


class ReturnBody(BaseModel):
    """Post-confirm goods return against a confirmed BN (new KCCN/7KCCN; BN unchanged)."""

    lines: list[ReturnLineBody] = Field(default_factory=list)
    reason: str = ""
    reopen_po: bool = False


class ClaimBody(BaseModel):
    """Post-confirm warranty claim (KCWN/7KCWN stock-out; expect replacement)."""

    lines: list[ReturnLineBody] = Field(default_factory=list)
    reason: str = ""


class ClaimReceiveLineBody(BaseModel):
    line_no: int
    qty: float
    bcode: str = ""


class ClaimReceiveBody(BaseModel):
    """Receive replacement against an open claim (KCDN/7KCDN; same SKU)."""

    lines: list[ClaimReceiveLineBody] = Field(default_factory=list)


class ClaimCreditBody(BaseModel):
    """Settle open claim qty with a credit note. Stock already left on KCWN."""

    lines: list[ReturnLineBody] = Field(default_factory=list)
    reason: str = ""


class UndoPutawayBody(BaseModel):
    line_nos: list[int] = Field(default_factory=list)
    reason: str = ""


class MatchBody(BaseModel):
    vendor_acctno: str = ""


class StickerLine(BaseModel):
    bcode: str = ""
    qty: float = 1
    descr: str = ""


class StickerBody(BaseModel):
    lines: list[dict[str, Any]] = Field(default_factory=list)
    printer_model: str = ""
    printer_host: str = ""
    action: str = "download"
    receipt_id: str | None = None
    pimas_billno: str | None = None
    all_previews: bool = False


class VendorCnBody(BaseModel):
    vendor_cn_no: str = ""
    vendor_cn_date: str | None = None


class EditVendorCnBody(VendorCnBody):
    reason: str = ""


class ReturnToClaimBody(BaseModel):
    """Turn a mistaken goods return into a claim. Reason defaults to the return reason."""

    reason: str = ""


class CancelCreditNoteBody(BaseModel):
    """Admin/exec cancel of an unpaid credit note that still has no vendor number."""

    reason: str = ""


class VendorDnBody(BaseModel):
    dn_billno: str = ""
    vendor_dn_no: str = ""
    vendor_dn_date: str | None = None


class ClaimBarcodeEnsureBody(BaseModel):
    """Create/link overlay receipt for a past claim-receive round (barcode only)."""

    dn_billno: str = ""


class ProductBody(BaseModel):
    bcode: str = ""
    descr: str = ""
    ui: str = "ชิ้น"
    vendor: str = ""
    vendor_acctno: str = ""
    brand: str = ""
    model: str = ""
    pcode: str = ""
    mcode: str = ""
    location1: str = ""
    code1: str = ""
    cost: float = 0
    price1: float = 0
    qtymin: float = 0
    main: int | None = None


class ProductCreateBody(BaseModel):
    """Central PARTS9 product form: BCODE is allocated server-side from ``category``."""

    bcode: str = ""  # ignored
    category: str = ""
    descr: str = ""
    ui: str = "ชิ้น"
    vendor: str = ""
    vendor_acctno: str = ""
    brand: str = ""
    model: str = ""
    pcode: str = ""
    mcode: str = ""
    location1: str = ""
    code1: str = ""
    size1: str = ""
    size2: str = ""
    size3: str = ""
    cost: float = 0
    price1: float = 0
    qtymin: float = 0
    price2: float | None = None
    price3: float | None = None
    price4: float | None = None
    price5: float | None = None
    remarks: str = ""
    extra_numbers: list[str] = Field(default_factory=list)


class ProductUpdateBody(BaseModel):
    """Same fields as PARTS9 จัดการสินค้า — only changed keys are sent."""

    site: str | None = None
    descr: str | None = None
    brand: str | None = None
    model: str | None = None
    pcode: str | None = None
    mcode: str | None = None
    location1: str | None = None
    code1: str | None = None
    size1: str | None = None
    size2: str | None = None
    size3: str | None = None
    cost: float | None = None
    price1: float | None = None
    # Explicit null clears the slot; omit the key to leave it unchanged.
    price2: float | None = None
    price3: float | None = None
    price4: float | None = None
    price5: float | None = None
    remarks: str | None = None
    extra_numbers: list[str] | None = None


class QtyminBody(BaseModel):
    site: str | None = None
    qtymin: float | None = None


def _settings():
    return get_hq_receive_settings()


def _client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return ""


def _verify_token(token: str):
    settings = _settings()
    return verify_access_token(
        token,
        secret=settings.token_secret,
        expected_branch="HQ",
        expected_app=APP,
    )


def _named(line_user_id: str, display_name: str):
    from src.stock_check.auth import StockCheckIdentity

    return StockCheckIdentity(
        line_user_id=line_user_id,
        display_name=display_name,
        branch="HQ",
        app=APP,
    )


def _tokens_from_request(request: Request) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in (request.query_params.get("t"), request.cookies.get(SESSION_COOKIE)):
        token = (raw or "").strip()
        if token and token not in seen:
            seen.add(token)
            out.append(token)
    return out


def _identity_from_request(request: Request):
    for token in _tokens_from_request(request):
        try:
            return _verify_token(token)
        except TokenError:
            continue
    settings = _settings()
    staff = identity_from_staff_cookie_for_app(
        request.cookies,
        secret=settings.token_secret,
        app=APP,
        expected_branch="HQ",
    )
    if staff is not None:
        return staff
    ip = _client_ip(request)
    if is_tailscale_cg_nat(ip):
        return _named("tailscale", "tailnet")
    if is_private_lan(ip):
        return _named("lan", "LAN")
    return None



def _set_session(
    resp,
    identity,
    *,
    request: Request | None = None,
    has_entry_token: bool = False,
    cookie_path: str = "/hq-receive",
    service_id: str = "hq-receive",
    shell_path: str = "/hq-receive/",
) -> None:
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
        max_age=ttl,
        path=cookie_path,
    )
    had_staff = bool(request and request.cookies.get(STAFF_COOKIE)) if request else False
    source, log_open = entry_source(had_staff_cookie=had_staff, has_entry_token=has_entry_token)
    stamp_staff_session(
        resp,
        identity,
        secret=settings.token_secret,
        ttl_seconds=ttl,
        service_id=service_id,
        source=source,
        path=shell_path,
        log_open=log_open,
    )


def _shell_identity(request: Request):
    return _identity_from_request(request)


def _actor(identity) -> str:
    name = (identity.display_name or identity.line_user_id or "").strip()
    return name[:80] or "unknown"


def _require(request: Request):
    settings = _settings()
    if not settings.hq_receive_enabled:
        return None, HTMLResponse("hq receive disabled", status_code=404)
    if not settings.token_secret:
        return None, HTMLResponse("token secret missing", status_code=500)
    ident = _identity_from_request(request)
    if ident is None:
        return None, HTMLResponse(
            "<h1>ต้องเปิดลิงก์จาก LINE</h1><p>พิมพ์ รับสินค้า ในแชท หรือเปิดจากเครือข่ายสำนักงานใหญ่</p>",
            status_code=401,
        )
    return ident, None


def _require_api(request: Request):
    ident, err = _require(request)
    if err is not None:
        if isinstance(err, HTMLResponse):
            return None, JSONResponse(
                {"error": "unauthorized", "message": "ต้องเปิดจาก LINE หรือ LAN สำนักงานใหญ่"},
                status_code=err.status_code,
            )
        return None, err
    return ident, None


def _err(exc: Exception) -> JSONResponse:
    if isinstance(exc, HqReceiveError):
        return JSONResponse(
            {**exc.extra, "error": exc.code, "message": exc.message, "detail": exc.message},
            status_code=400,
        )
    return JSONResponse(
        {"error": "server_error", "message": str(exc), "detail": str(exc)},
        status_code=500,
    )


@router.get("/")
def ui_home(request: Request):
    ident, err = _require(request)
    if err is not None:
        return err
    settings = _settings()
    has_t = bool((request.query_params.get("t") or "").strip())
    elevated = can_unlock_receipt(getattr(ident, "line_user_id", None))
    resp = HTMLResponse(
        shell_page(
            page(
                user_name=_actor(ident),
                write_enabled=settings.write_enabled,
                can_unlock=elevated,
            ),
            service_id="hq-receive",
            api_base="/hq-receive/_shell",
            user_name=_actor(ident),
            branch="HQ",
        )
    )
    _set_session(resp, ident, request=request, has_entry_token=has_t)
    return resp


wire_shell(
    router,
    current_service_id="hq-receive",
    session_cookie=SESSION_COOKIE,
    session_cookie_path="/hq-receive",
    get_secret=lambda: _settings().token_secret,
    get_ttl=lambda: max(_settings().stock_check_token_ttl_seconds, 86400),
    get_site=lambda: "HQ",
    get_app_identity=_shell_identity,
)


@router.get("/api/meta")
def api_meta(request: Request):
    ident, err = _require_api(request)
    if err is not None:
        return err
    return meta_payload()


@router.get("/api/vendors")
def api_vendors(request: Request, q: str = ""):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        if (q or "").strip():
            return vendors_payload(q=q)
        return open_vendors_payload()
    except Exception as exc:
        return _err(exc)


@router.get("/api/open-pos")
def api_open_pos(request: Request, acctno: str = ""):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return open_pos_payload(acctno=acctno)
    except Exception as exc:
        return _err(exc)


@router.get("/api/open-lines")
def api_open_lines(request: Request, acctno: str = "", q: str = "", po: str = ""):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        po_docnos = [p.strip() for p in (po or "").split(",") if p.strip()]
        return open_lines_payload(acctno=acctno, q=q, po_docnos=po_docnos or None)
    except Exception as exc:
        return _err(exc)


@router.get("/api/product-search")
def api_product_search(request: Request, q: str = "", acctno: str = "", limit: int = 30):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return search_payload(q=q, acctno=acctno, limit=max(1, min(int(limit or 30), 50)))
    except Exception as exc:
        return _err(exc)


@router.get("/api/categories")
def api_categories(request: Request):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return categories_payload()
    except Exception as exc:
        return _err(exc)


@router.get("/api/product/{bcode}")
def api_product_detail(request: Request, bcode: str, site: str = "hq"):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return product_payload(bcode)
    except Exception as exc:
        return _err(exc)


@router.post("/api/products/new")
def api_create_product_auto(request: Request, body: ProductCreateBody):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return create_payload(body.model_dump(), actor=_actor(ident))
    except Exception as exc:
        return _err(exc)


@router.post("/api/products")
def api_create_product(request: Request, body: ProductBody):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return create_product_payload(body.model_dump(), actor=_actor(ident))
    except Exception as exc:
        return _err(exc)


@router.put("/api/products/{bcode}")
def api_update_product(request: Request, bcode: str, body: ProductUpdateBody):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        fields = body.model_dump(exclude_unset=True)
        site = fields.pop("site", None) or "hq"
        return update_payload(bcode, fields, site=site, actor=_actor(ident))
    except Exception as exc:
        return _err(exc)


@router.post("/api/products/{bcode}/qtymin")
def api_update_qtymin(request: Request, bcode: str, body: QtyminBody):
    ident, err = _require_api(request)
    if err is not None:
        return err
    _ = ident
    try:
        return qtymin_payload(bcode, body.qtymin, site=body.site or "hq")
    except Exception as exc:
        return _err(exc)


@router.post("/api/invoices/extract")
async def api_invoice_extract(
    request: Request,
    file: UploadFile = File(...),
    vendor_acctno: str = Form(""),
):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        raw = await file.read()
        return extract_invoice(
            image_bytes=raw,
            content_type=file.content_type,
            vendor_acctno=vendor_acctno,
            file_name=file.filename or "",
            actor=_actor(ident),
        )
    except Exception as exc:
        return _err(exc)


@router.post("/api/invoices/{extraction_id}/match")
def api_invoice_match(request: Request, extraction_id: str, body: MatchBody | None = None):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        vendor = (body.vendor_acctno if body else "") or ""
        return match_invoice(extraction_id, vendor_acctno=vendor, actor=_actor(ident))
    except Exception as exc:
        return _err(exc)


@router.get("/api/discrepancies")
def api_discrepancies(request: Request, status: str = "open", limit: int = 80):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return discrepancies_payload(status=status, limit=max(1, min(int(limit or 80), 200)))
    except Exception as exc:
        return _err(exc)


@router.get("/api/credit-notes")
def api_credit_notes(
    request: Request, status: str = "", kind: str = "", limit: int = 80
):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return credit_notes_payload(
            status=status,
            kind=kind,
            limit=max(1, min(int(limit or 80), 200)),
        )
    except Exception as exc:
        return _err(exc)


@router.get("/api/claims")
def api_claims(request: Request, status: str = "open", limit: int = 80):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return claims_payload(
            status=status, limit=max(1, min(int(limit or 80), 200))
        )
    except Exception as exc:
        return _err(exc)


@router.get("/api/claims/{claim_id}")
def api_claim_detail(request: Request, claim_id: str):
    """Claim detail for รับของเคลม / ดูเอกสาร — read-only (no stock/AP/status side effects)."""
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return claim_detail_payload(claim_id)
    except Exception as exc:
        return _err(exc)


@router.post("/api/claims/{claim_id}/receive")
def api_claim_receive(request: Request, claim_id: str, body: ClaimReceiveBody):
    """รับของเคลม — KCDN/7KCDN ทุนจากบิลซื้อเดิม (สต็อกเข้า / ไม่กระทบเจ้าหนี้)."""
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return receive_claim_goods(claim_id, body.model_dump(), actor=_actor(ident))
    except Exception as exc:
        return _err(exc)


@router.post("/api/claims/{claim_id}/credit-note")
def api_claim_credit(request: Request, claim_id: str, body: ClaimCreditBody):
    """ปิดเคลมด้วยใบลดหนี้ — KCCN/7KCCN ลดหนี้เจ้าหนี้ โดยไม่ตัดสต็อกซ้ำ."""
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return credit_claim_goods(claim_id, body.model_dump(), actor=_actor(ident))
    except Exception as exc:
        return _err(exc)


@router.get("/api/credit-notes/{credit_note_id}")
def api_credit_note_detail(request: Request, credit_note_id: str):
    """Lazy CN detail for รอจัดการ — read-only (no bill/status/stock/AP side effects)."""
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return credit_note_detail_payload(credit_note_id)
    except Exception as exc:
        return _err(exc)


@router.get("/print/credit-note/{credit_note_id}", response_class=HTMLResponse)
def print_credit_note(request: Request, credit_note_id: str, autoprint: int = 1):
    """Print KCCN/7KCCN HTML. Does not create bills or change CN/receipt status.

    Pass ``autoprint=0`` for modal preview (same sheet, no print dialog).
    """
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return HTMLResponse(
            print_credit_note_html(credit_note_id, autoprint=bool(autoprint))
        )
    except Exception as exc:
        if isinstance(exc, HqReceiveError):
            return HTMLResponse(f"<h1>{exc.message}</h1>", status_code=400)
        return HTMLResponse(f"<h1>{exc}</h1>", status_code=500)


@router.get("/print/claim/{claim_id}", response_class=HTMLResponse)
def print_claim(request: Request, claim_id: str, autoprint: int = 1):
    """Print KCWN/7KCWN claim HTML. Does not touch stock, AP, or claim status.

    Pass ``autoprint=0`` for modal preview (same sheet, no print dialog).
    """
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return HTMLResponse(print_claim_html(claim_id, autoprint=bool(autoprint)))
    except Exception as exc:
        if isinstance(exc, HqReceiveError):
            return HTMLResponse(f"<h1>{exc.message}</h1>", status_code=400)
        return HTMLResponse(f"<h1>{exc}</h1>", status_code=500)


@router.post("/api/credit-notes/{credit_note_id}/claim")
def api_credit_note_to_claim(
    request: Request, credit_note_id: str, body: ReturnToClaimBody
):
    """เปลี่ยนใบคืนสินค้าเป็นเคลม — ยกเลิก KCCN แล้วเปิด KCWN. สต็อกสุทธิเท่าเดิม."""
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return convert_return_to_claim(
            credit_note_id, body.model_dump(), actor=_actor(ident)
        )
    except Exception as exc:
        return _err(exc)


@router.post("/api/credit-notes/{credit_note_id}/cancel")
def api_credit_note_cancel(
    request: Request, credit_note_id: str, body: CancelCreditNoteBody
):
    """Admin/exec: soft-cancel an unpaid KCCN so the source purchase bill can be amended."""
    ident, err = _require_api(request)
    if err is not None:
        return err
    if not can_cancel_credit_note(getattr(ident, "line_user_id", None)):
        return JSONResponse(
            {
                "error": "ยกเลิกใบลดหนี้ได้เฉพาะ admin, exec หรือ Tailscale",
                "code": "forbidden",
                "message": "ยกเลิกใบลดหนี้ได้เฉพาะ admin, exec หรือ Tailscale",
            },
            status_code=403,
        )
    try:
        return cancel_credit_note(
            credit_note_id, body.model_dump(), actor=_actor(ident)
        )
    except Exception as exc:
        return _err(exc)


@router.post("/api/credit-notes/{credit_note_id}/vendor-doc")
def api_credit_note_vendor_doc(
    request: Request, credit_note_id: str, body: VendorCnBody
):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return fill_vendor_credit_note(
            credit_note_id,
            vendor_cn_no=body.vendor_cn_no,
            vendor_cn_date=body.vendor_cn_date,
            actor=_actor(ident),
        )
    except Exception as exc:
        return _err(exc)


@router.post("/api/credit-notes/{credit_note_id}/vendor-doc/edit")
def api_change_vendor_credit_note(
    request: Request, credit_note_id: str, body: EditVendorCnBody
):
    """Correct a saved vendor credit-note number/date — any signed-in user."""
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return change_vendor_credit_note(
            credit_note_id,
            vendor_cn_no=body.vendor_cn_no,
            vendor_cn_date=body.vendor_cn_date,
            actor=_actor(ident),
            reason=body.reason,
        )
    except Exception as exc:
        return _err(exc)


@router.post("/api/claims/{claim_id}/vendor-dn")
def api_claim_vendor_dn(request: Request, claim_id: str, body: VendorDnBody):
    """Fill vendor DN number onto a claim receive — renames PARTS9 BILLNO only."""
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return fill_vendor_claim_dn(
            claim_id,
            dn_billno=body.dn_billno,
            vendor_dn_no=body.vendor_dn_no,
            vendor_dn_date=body.vendor_dn_date,
            actor=_actor(ident),
        )
    except Exception as exc:
        return _err(exc)


@router.post("/api/claims/{claim_id}/ensure-barcode")
def api_claim_ensure_barcode(
    request: Request, claim_id: str, body: ClaimBarcodeEnsureBody
):
    """Ensure overlay receipt for one claim-receive round (print/putaway only).

    Safe for receives that predate the barcode feature: creates/links a
    ``claim_receive`` receipt without re-posting stock or claim outstanding.
    """
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return ensure_claim_receive_barcode_receipt(
            claim_id,
            dn_billno=body.dn_billno,
            actor=_actor(ident),
        )
    except Exception as exc:
        return _err(exc)


@router.post("/api/receipts")
def api_create_receipt(request: Request, body: ReceiptBody):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return create_draft(body.model_dump(), actor=_actor(ident))
    except Exception as exc:
        return _err(exc)


@router.post("/api/calc")
def api_calc(request: Request, body: ReceiptBody):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return calc_payload(body.model_dump())
    except Exception as exc:
        return _err(exc)


@router.get("/api/receipts/{receipt_id}")
def api_get_receipt(request: Request, receipt_id: str):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return get_draft(receipt_id)
    except Exception as exc:
        return _err(exc)


@router.get("/api/receipts/{receipt_id}/detail")
def api_receipt_detail(request: Request, receipt_id: str):
    """Read-only bill detail for the history tab."""
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        data = history_detail_payload(receipt_id)
        elevated = can_unlock_receipt(getattr(ident, "line_user_id", None))
        data["can_unlock"] = bool(data.get("can_unlock")) and elevated
        # Anyone may resume an already-unlocked bill; only elevated may lock/abandon.
        data["can_lock"] = bool(data.get("can_lock")) and elevated
        return data
    except Exception as exc:
        return _err(exc)


@router.put("/api/receipts/{receipt_id}")
def api_put_receipt(request: Request, receipt_id: str, body: ReceiptBody):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return save_draft(receipt_id, body.model_dump(), actor=_actor(ident))
    except Exception as exc:
        return _err(exc)


@router.post("/api/receipts/{receipt_id}/confirm")
def api_confirm(request: Request, receipt_id: str):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return confirm_receipt(receipt_id, actor=_actor(ident))
    except Exception as exc:
        return _err(exc)


@router.post("/api/receipts/{receipt_id}/recover")
def api_recover_confirming(request: Request, receipt_id: str):
    """Unstick confirming without double-post: sync if PARTS9 has the bill, else draft."""
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return recover_confirming_receipt(receipt_id, actor=_actor(ident))
    except Exception as exc:
        return _err(exc)


@router.post("/api/receipts/{receipt_id}/unlock")
def api_unlock(request: Request, receipt_id: str, body: UnlockBody):
    """Admin/exec/Tailscale soft-unlock confirmed → editing (PARTS9 unchanged until amend save)."""
    ident, err = _require_api(request)
    if err is not None:
        return err
    if not can_unlock_receipt(getattr(ident, "line_user_id", None)):
        return JSONResponse(
            {
                "error": "ปลดล็อกบิลได้เฉพาะ admin, exec หรือ Tailscale",
                "code": "forbidden",
                "message": "ปลดล็อกบิลได้เฉพาะ admin, exec หรือ Tailscale",
            },
            status_code=403,
        )
    try:
        return unlock_receipt(receipt_id, actor=_actor(ident), reason=body.reason)
    except Exception as exc:
        return _err(exc)


@router.post("/api/receipts/{receipt_id}/lock")
def api_lock(request: Request, receipt_id: str):
    """Abandon soft unlock: editing → confirmed without PARTS9 writes."""
    ident, err = _require_api(request)
    if err is not None:
        return err
    if not can_unlock_receipt(getattr(ident, "line_user_id", None)):
        return JSONResponse(
            {
                "error": "ล็อกบิลกลับได้เฉพาะ admin, exec หรือ Tailscale",
                "code": "forbidden",
                "message": "ล็อกบิลกลับได้เฉพาะ admin, exec หรือ Tailscale",
            },
            status_code=403,
        )
    try:
        return lock_receipt(receipt_id, actor=_actor(ident))
    except Exception as exc:
        return _err(exc)


@router.get("/api/legacy-bills")
def api_legacy_bills(
    request: Request,
    q: str = "",
    acctno: str = "",
    kind: str | None = None,
    page: int = 1,
    page_size: int = 30,
    limit: int | None = None,
):
    """Admin/exec: search PARTS9 purchase / claim / return bills not yet in overlay."""
    ident, err = _require_api(request)
    if err is not None:
        return err
    if not can_adopt_legacy_bill(getattr(ident, "line_user_id", None)):
        return JSONResponse(
            {
                "error": "ดึงบิลเก่าได้เฉพาะ admin, exec หรือ Tailscale",
                "code": "forbidden",
                "message": "ดึงบิลเก่าได้เฉพาะ admin, exec หรือ Tailscale",
            },
            status_code=403,
        )
    try:
        return search_legacy_bills_payload(
            q=q,
            acctno=acctno,
            kind=kind,
            page=page,
            page_size=page_size,
            limit=limit,
        )
    except Exception as exc:
        return _err(exc)


@router.post("/api/legacy-bills/adopt")
def api_adopt_legacy(request: Request, body: AdoptBody):
    """Admin/exec: import one selected PARTS9 purchase / claim / return into overlay.

    Claim/return adopt keeps PARTS9 bill nos and does not re-cut stock or recreate AP/tax.
    """
    ident, err = _require_api(request)
    if err is not None:
        return err
    if not can_adopt_legacy_bill(getattr(ident, "line_user_id", None)):
        return JSONResponse(
            {
                "error": "ดึงบิลเก่าได้เฉพาะ admin, exec หรือ Tailscale",
                "code": "forbidden",
                "message": "ดึงบิลเก่าได้เฉพาะ admin, exec หรือ Tailscale",
            },
            status_code=403,
        )
    try:
        return adopt_legacy_bill(
            body.pimas_billno,
            actor=_actor(ident),
            vendor_acctno=body.vendor_acctno,
        )
    except Exception as exc:
        return _err(exc)


@router.post("/api/receipts/{receipt_id}/amend")
def api_amend(request: Request, receipt_id: str, body: AmendBody):
    """Edit an unlocked bill (same PARTS9 bill; stock/AP/PO applied as a difference)."""
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return amend_receipt(
            receipt_id,
            body.model_dump(),
            actor=_actor(ident),
            allow_paid=can_amend_paid_bill(getattr(ident, "line_user_id", None)),
        )
    except Exception as exc:
        return _err(exc)


@router.post("/api/receipts/{receipt_id}/vendor-billno")
def api_change_vendor_billno(request: Request, receipt_id: str, body: VendorBillnoBody):
    """Correct vendor bill number and/or date — any signed-in user, no unlock."""
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return change_vendor_billno(
            receipt_id,
            body.vendor_billno,
            actor=_actor(ident),
            reason=body.reason,
            vendor_bill_date=body.vendor_bill_date,
        )
    except Exception as exc:
        return _err(exc)


@router.post("/api/receipts/{receipt_id}/return")
def api_return_goods(request: Request, receipt_id: str, body: ReturnBody):
    """คืนสินค้าหลังยืนยันรับเข้า — ตัดสต็อก + KCCN/7KCCN อ้างอิง BN เดิม (ไม่แก้บิลเดิม)."""
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return return_goods(receipt_id, body.model_dump(), actor=_actor(ident))
    except Exception as exc:
        return _err(exc)


@router.post("/api/receipts/{receipt_id}/claim")
def api_claim_goods(request: Request, receipt_id: str, body: ClaimBody):
    """เคลมหลังยืนยันรับเข้า — ตัดสต็อก + KCWN/7KCWN (ไม่ลดหนี้) รอรับของแทน."""
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return claim_goods(receipt_id, body.model_dump(), actor=_actor(ident))
    except Exception as exc:
        return _err(exc)


@router.post("/api/receipts/{receipt_id}/putaway/undo")
def api_undo_putaway(request: Request, receipt_id: str, body: UndoPutawayBody):
    """Undo stored lines of a confirmed bill so it can be amended (putaway logs only)."""
    from src.hq_receive.putaway import undo_putaway

    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return undo_putaway(
            receipt_id=receipt_id, line_nos=body.line_nos, reason=body.reason, undone_by=_actor(ident)
        )
    except Exception as exc:
        return _err(exc)


@router.post("/api/receipts/{receipt_id}/cancel")
def api_cancel(request: Request, receipt_id: str):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return cancel_receipt(receipt_id, actor=_actor(ident))
    except Exception as exc:
        return _err(exc)


@router.get("/api/history")
@router.get("/api/receipts/history")
def api_history(
    request: Request,
    page: int = 1,
    page_size: int = 30,
    limit: int | None = None,
    q: str = "",
):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        # One page at a time; ``q`` searches the full receipts table (not just the open page).
        size = int(limit) if limit is not None else int(page_size or 30)
        return history_payload(
            page=max(1, int(page or 1)),
            page_size=max(1, min(size, 100)),
            q=q or "",
        )
    except Exception as exc:
        return _err(exc)


@router.get("/api/stickers/config")
def api_sticker_config(request: Request):
    ident, err = _require_api(request)
    if err is not None:
        return err
    return sticker_config()


@router.post("/api/stickers/preview")
def api_sticker_preview(request: Request, body: StickerBody):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return sticker_preview(body.model_dump())
    except Exception as exc:
        return _err(exc)


@router.post("/api/stickers/print")
def api_sticker_print(request: Request, body: StickerBody):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        result = sticker_print(body.model_dump(), actor=_actor(ident))
        if result.get("download") and result.get("prn_b64"):
            raw = base64.standard_b64decode(result["prn_b64"])
            filename = result.get("filename") or "kcw-hq-receive-stickers.prn"
            return Response(
                content=raw,
                media_type="application/octet-stream",
                headers={"Content-Disposition": f'attachment; filename="{filename}"'},
            )
        return result
    except Exception as exc:
        return _err(exc)


@router.get("/api/stickers/jobs")
def api_sticker_jobs(request: Request, receipt_id: str = "", limit: int = 40):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return sticker_jobs(receipt_id=receipt_id or None, limit=max(1, min(int(limit or 40), 100)))
    except Exception as exc:
        return _err(exc)


@router.get("/api/stickers/pending")
def api_sticker_pending(request: Request):
    """Receipts waiting for a barcode print (same rule as the top "รอพิมพ์" count)."""
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return sticker_pending_payload()
    except Exception as exc:
        return _err(exc)


class ClosePoBody(BaseModel):
    iclow_ids: list[int] = Field(default_factory=list)
    reason: str = ""


class TaxDocLineAlloc(BaseModel):
    receipt_id: str = ""
    line_no: int = 0
    qty: float = 0


class TaxDocBody(BaseModel):
    vendor_acctno: str = ""
    tax_inv_no: str = ""
    tax_inv_date: str | None = None
    received_date: str | None = None
    doc_base: float = 0
    doc_vat: float = 0
    doc_net: float = 0
    receipt_ids: list[str] = Field(default_factory=list)
    proof_paths: list[str] = Field(default_factory=list)
    tax_month: str | None = None
    # Optional per-line qty (partial invoice). When empty, qty is scaled from DO lines by net.
    line_allocations: list[TaxDocLineAlloc] = Field(default_factory=list)
    # Operator confirmed that the invoice total differs from the matched DO value.
    accept_variance: bool = False


class StickerPrefBody(BaseModel):
    label_size: str = ""


class VendorPrefBody(BaseModel):
    default_vat_mode: str = "inclusive"
    default_credit_days: int | None = None


ReceiptBodyV2 = ReceiptBody


@router.get("/api/scan")
def api_scan(request: Request, bcode: str = ""):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return scan_product_payload(bcode)
    except Exception as exc:
        return _err(exc)


@router.post("/api/po/close")
def api_close_po(request: Request, body: ClosePoBody):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return close_po_lines_payload(body.iclow_ids, actor=_actor(ident), reason=body.reason)
    except Exception as exc:
        return _err(exc)


@router.get("/api/vendors/{acctno}/pref")
def api_vendor_pref(request: Request, acctno: str):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return vendor_pref_payload(acctno)
    except Exception as exc:
        return _err(exc)


@router.put("/api/vendors/{acctno}/pref")
def api_save_vendor_pref(request: Request, acctno: str, body: VendorPrefBody):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return save_vendor_pref_payload({"vendor_acctno": acctno, **body.model_dump()}, actor=_actor(ident))
    except Exception as exc:
        return _err(exc)


@router.get("/api/stickers/prefs")
def api_list_sticker_prefs(request: Request):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return list_sticker_prefs_payload()
    except Exception as exc:
        return _err(exc)


@router.get("/api/products/{bcode}/sticker-pref")
def api_sticker_pref(request: Request, bcode: str):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return sticker_pref_payload(bcode)
    except Exception as exc:
        return _err(exc)


@router.put("/api/products/{bcode}/sticker-pref")
def api_save_sticker_pref(request: Request, bcode: str, body: StickerPrefBody):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return save_sticker_pref_payload({"bcode": bcode, "label_size": body.label_size}, actor=_actor(ident))
    except Exception as exc:
        return _err(exc)


@router.get("/api/tax-invoices")
def api_tax_docs(request: Request, vendor_acctno: str = ""):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return tax_doc_list_payload(vendor_acctno=vendor_acctno)
    except Exception as exc:
        return _err(exc)


@router.post("/api/tax-invoices")
def api_create_tax_doc(request: Request, body: TaxDocBody):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return tax_doc_create_payload(body.model_dump(), actor=_actor(ident))
    except Exception as exc:
        return _err(exc)


@router.get("/api/docs/open-do")
def api_open_do(request: Request, vendor_acctno: str = ""):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return open_do_payload(vendor_acctno=vendor_acctno)
    except Exception as exc:
        return _err(exc)


@router.get("/api/queue")
def api_queue(
    request: Request,
    status: str = "open",
    kind: str = "",
    q: str = "",
    page: int = 1,
    page_size: int = 30,
):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return queue_payload(
            status=status,
            kind=kind,
            q=q,
            page=max(1, int(page or 1)),
            page_size=max(1, min(int(page_size or 30), 100)),
        )
    except Exception as exc:
        return _err(exc)


@router.post("/api/queue/{fid}/resolve")
def api_resolve_queue(request: Request, fid: str):
    ident, err = _require_api(request)
    if err is not None:
        return err
    try:
        return resolve_follow_up_payload(fid, actor=_actor(ident))
    except Exception as exc:
        return _err(exc)


@router.get("", include_in_schema=False)
def ui_redirect():
    return RedirectResponse(url="/hq-receive/", status_code=307)
