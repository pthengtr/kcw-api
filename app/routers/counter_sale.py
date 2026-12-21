"""Counter sale HTTP routes: /sale-cash /sale-credit /sale-special /sale-backorder."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field, field_validator

from src.counter_sale import APP, SESSION_COOKIE, db, service
from src.counter_sale.access import can_override_price, can_unlock_below_cost
from src.counter_sale.config import get_counter_sale_settings
from src.counter_sale.errors import CounterSaleError
from src.counter_sale.ui_backorder import page as backorder_page
from src.counter_sale.ui_cash import page as cash_page
from src.counter_sale.ui_credit import page as credit_page
from src.counter_sale.ui_special import page as special_page
from src.counter_sale.ui_special_products import page as special_products_page
from src.online_sale.net import is_private_lan
from src.staff_shell.auth import STAFF_COOKIE, identity_from_staff_cookie_for_app
from src.staff_shell.wiring import entry_source, shell_page, stamp_staff_session, wire_shell
from src.stock_check.auth import TokenError, mint_access_token, verify_access_token
from src.stock_check.net import is_tailscale_cg_nat

router = APIRouter(tags=["kcw-counter-sale"])

_SERVICE_PREFIXES = (
    ("sale-cash", "/sale-cash"),
    ("sale-credit", "/sale-credit"),
    ("sale-special", "/sale-special"),
    ("sale-backorder", "/sale-backorder"),
)


def _service_for_path(path: str) -> tuple[str, str]:
    """Return (service_id, path_prefix) for a counter-sale URL path."""
    p = path or ""
    for service_id, prefix in _SERVICE_PREFIXES:
        if p == prefix or p.startswith(prefix + "/") or p.startswith(prefix + "?"):
            return service_id, prefix
    return "sale-cash", "/sale-cash"


class CalcBody(BaseModel):
    vat_mode: str = "inclusive"
    atprice: int = 1
    lines: list[dict[str, Any]] = Field(default_factory=list)
    unlocked_line_ids: list[str] = Field(default_factory=list)


class PostBody(BaseModel):
    vat_mode: str = "inclusive"
    atprice: int = 1
    bookno: str = ""
    prefix: str = ""
    acctno: str = ""
    acctname: str = ""
    remarks: str = ""
    draft_id: str = ""
    idempotency_key: str = ""
    allow_oversell: bool = False
    lines: list[dict[str, Any]] = Field(default_factory=list)
    unlocked_line_ids: list[str] = Field(default_factory=list)

    @field_validator(
        "bookno",
        "prefix",
        "acctno",
        "acctname",
        "remarks",
        "draft_id",
        "idempotency_key",
        mode="before",
    )
    @classmethod
    def _none_to_empty(cls, value: Any) -> Any:
        # POS may post without a draft; JS null must not 422.
        return "" if value is None else value


class UnlockBody(BaseModel):
    draft_id: str = ""
    line_id: str = ""
    reason: str = ""

    @field_validator("draft_id", "line_id", "reason", mode="before")
    @classmethod
    def _none_to_empty(cls, value: Any) -> Any:
        return "" if value is None else value


class HoldBody(BaseModel):
    bcode: str = ""
    qty: float = 1
    price: float | None = None
    acctno: str = ""
    customer_name: str = ""
    acctname: str = ""
    fulfill: str = "pickup"
    notes: str = ""
    source: str = "manual"
    po_ref: str = ""
    eta: str | None = None
    deposit: float = 0


class SpecialOrderBody(BaseModel):
    product_id: str = ""
    descr: str = ""
    qty: float = 1
    price: float | None = None
    acctno: str = ""
    customer_name: str = ""
    vat_intent: str = "non_vat"
    sale_kind: str = "cash"
    supplier: str = ""
    po_ref: str = ""
    eta: str | None = None
    deposit: float = 0
    notes: str = ""
    status: str = "pending"


class SoftProductBody(BaseModel):
    id: str = ""
    descr: str = ""
    supplier_hint: str = ""
    last_quote: float | None = None


class PromoteBody(BaseModel):
    bcode: str = ""


def _settings():
    return get_counter_sale_settings()


def _client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return ""


def _named(line_user_id: str, display_name: str, branch: str):
    from src.stock_check.auth import StockCheckIdentity

    return StockCheckIdentity(
        line_user_id=line_user_id,
        display_name=display_name,
        branch=branch,
        app=APP,
    )


def _verify_token(token: str, branch: str):
    settings = _settings()
    return verify_access_token(
        token,
        secret=settings.token_secret,
        expected_branch=branch,
        expected_app=APP,
    )


def _tokens(request: Request) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for raw in (request.query_params.get("t"), request.cookies.get(SESSION_COOKIE)):
        token = (raw or "").strip()
        if token and token not in seen:
            seen.add(token)
            out.append(token)
    return out


def _identity(request: Request):
    settings = _settings()
    branch = settings.branch
    for token in _tokens(request):
        try:
            return _verify_token(token, branch)
        except TokenError:
            # Token may be minted for the other branch when dual-host; try both.
            for alt in ("HQ", "SYP"):
                if alt == branch:
                    continue
                try:
                    return _verify_token(token, alt)
                except TokenError:
                    continue
    staff = identity_from_staff_cookie_for_app(
        request.cookies,
        secret=settings.token_secret,
        app=APP,
        expected_branch=None,
    )
    if staff is not None:
        return staff
    ip = _client_ip(request)
    if is_tailscale_cg_nat(ip):
        return _named("tailscale", "tailnet", branch)
    if is_private_lan(ip):
        return _named("lan", "LAN", branch)
    return None


def _require(request: Request):
    ident = _identity(request)
    if ident is None:
        return None, JSONResponse({"error": "unauthorized"}, status_code=401)
    return ident, None


def _require_api(request: Request):
    return _require(request)


def _branch(ident) -> str:
    return (getattr(ident, "branch", None) or _settings().branch or "HQ").upper()


def _write_enabled() -> bool:
    return bool(_settings().counter_sale_write_enabled)


def _set_session(
    resp,
    identity,
    *,
    request: Request | None = None,
    has_entry_token: bool = False,
    service_id: str = "sale-cash",
    path_prefix: str = "/sale-cash",
):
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
        path="/",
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
        path=f"{path_prefix}/",
        log_open=log_open,
    )


def _actor(identity) -> str:
    name = (getattr(identity, "display_name", None) or getattr(identity, "line_user_id", None) or "").strip()
    return name[:80] or "unknown"


def _html_page(request: Request, html: str, identity):
    settings = _settings()
    service_id, path_prefix = _service_for_path(request.url.path)
    body = shell_page(
        html,
        service_id=service_id,
        api_base=f"{path_prefix}/_shell",
        user_name=_actor(identity),
        branch=_branch(identity),
    )
    resp = HTMLResponse(body)
    _set_session(
        resp,
        identity,
        request=request,
        has_entry_token=bool((request.query_params.get("t") or "").strip()),
        service_id=service_id,
        path_prefix=path_prefix,
    )
    return resp


def _shell_identity(request: Request):
    return _identity(request)


def _err(exc: Exception) -> JSONResponse:
    if isinstance(exc, CounterSaleError):
        code = 403 if exc.code == "forbidden" else 400
        if exc.code in {"write_disabled", "permission_denied"}:
            code = 503
        return JSONResponse(exc.as_dict(), status_code=code)
    return JSONResponse({"error": "server", "message": str(exc)}, status_code=500)


# ---- page mounts ------------------------------------------------------------

@router.get("/")
def root():
    return RedirectResponse(url="/sale-cash/", status_code=307)


def _mount_sale_ui(mode: str, page_fn):
    prefix = f"/sale-{mode}"

    @router.get(f"{prefix}/")
    def _page(request: Request, _mode=mode, _page=page_fn):
        ident, err = _require(request)
        if err:
            return err
        html = _page(
            user_name=ident.display_name,
            branch=_branch(ident),
            write_enabled=_write_enabled(),
            can_unlock=can_unlock_below_cost(ident.line_user_id),
        )
        return _html_page(request, html, ident)

    @router.get(f"{prefix}/api/meta")
    def _meta(request: Request, _mode=mode):
        ident, err = _require_api(request)
        if err:
            return err
        return service.meta_payload(
            _branch(ident),
            sale_kind="credit" if _mode == "credit" else "cash",
            write_enabled=_write_enabled(),
            can_unlock=can_unlock_below_cost(ident.line_user_id),
        )

    @router.get(f"{prefix}/api/product")
    def _product(request: Request, bcode: str = "", q: str = ""):
        ident, err = _require_api(request)
        if err:
            return err
        br = _branch(ident)
        if bcode:
            hit = service.lookup_product(br, bcode)
            return hit or JSONResponse({"error": "not_found"}, status_code=404)
        return {"items": service.search_products(br, q)}

    @router.get(f"{prefix}/api/customers")
    def _customers(request: Request, q: str = ""):
        ident, err = _require_api(request)
        if err:
            return err
        return {"items": service.search_customers(_branch(ident), q)}

    @router.post(f"{prefix}/api/calc")
    def _calc(request: Request, body: CalcBody):
        ident, err = _require_api(request)
        if err:
            return err
        try:
            return service.calc_payload(
                _branch(ident),
                vat_mode=body.vat_mode,  # type: ignore[arg-type]
                atprice=body.atprice,
                lines=body.lines,
                unlocked_line_ids=body.unlocked_line_ids,
                allow_price_override=can_override_price(ident.line_user_id),
            )
        except Exception as exc:
            return _err(exc)

    @router.post(f"{prefix}/api/post")
    def _post(request: Request, body: PostBody, _mode=mode):
        ident, err = _require_api(request)
        if err:
            return err
        sale_kind = "credit" if _mode == "credit" else "cash"
        try:
            return service.post_payload(
                _branch(ident),
                sale_kind=sale_kind,
                vat_mode=body.vat_mode,  # type: ignore[arg-type]
                bookno=body.bookno or None,
                prefix=body.prefix or None,
                acctno=body.acctno,
                acctname=body.acctname,
                operator=ident.display_name or ident.line_user_id,
                lines=body.lines,
                atprice=body.atprice,
                unlocked_line_ids=body.unlocked_line_ids,
                idempotency_key=body.idempotency_key,
                draft_id=body.draft_id,
                remarks=body.remarks,
                allow_oversell=body.allow_oversell,
                write_enabled=_write_enabled(),
                allow_price_override=can_override_price(ident.line_user_id),
            )
        except Exception as exc:
            return _err(exc)

    @router.post(f"{prefix}/api/unlock-below-cost")
    def _unlock(request: Request, body: UnlockBody):
        ident, err = _require_api(request)
        if err:
            return err
        try:
            return service.unlock_below_cost(
                line_user_id=ident.line_user_id,
                draft_id=body.draft_id,
                line_id=body.line_id,
                reason=body.reason,
            )
        except Exception as exc:
            return _err(exc)

    @router.post(f"{prefix}/api/holds")
    def _holds(request: Request, body: HoldBody, _mode=mode):
        ident, err = _require_api(request)
        if err:
            return err
        try:
            payload = body.model_dump()
            payload["branch"] = _branch(ident)
            payload["source"] = f"pos_{_mode}"
            return service.create_hold(payload, owner=ident.line_user_id)
        except Exception as exc:
            return _err(exc)


_mount_sale_ui("cash", cash_page)
_mount_sale_ui("credit", credit_page)


# ---- special ----------------------------------------------------------------

@router.get("/sale-special/")
def special_ui(request: Request):
    ident, err = _require(request)
    if err:
        return err
    html = special_page(
        user_name=ident.display_name,
        branch=_branch(ident),
        write_enabled=_write_enabled(),
        can_unlock=can_unlock_below_cost(ident.line_user_id),
    )
    return _html_page(request, html, ident)


@router.get("/sale-special/products/")
def special_products_ui(request: Request):
    ident, err = _require(request)
    if err:
        return err
    html = special_products_page(
        user_name=ident.display_name,
        branch=_branch(ident),
        write_enabled=_write_enabled(),
        can_unlock=can_unlock_below_cost(ident.line_user_id),
    )
    return _html_page(request, html, ident)


@router.get("/sale-special/api/orders")
def special_orders(request: Request, status: str = ""):
    ident, err = _require_api(request)
    if err:
        return err
    return {"items": db.list_special_orders(branch=_branch(ident), status=status or None)}


@router.post("/sale-special/api/orders")
def special_orders_create(request: Request, body: SpecialOrderBody):
    ident, err = _require_api(request)
    if err:
        return err
    try:
        payload = body.model_dump()
        payload["branch"] = _branch(ident)
        return service.create_special_order(payload, owner=ident.line_user_id)
    except Exception as exc:
        return _err(exc)


@router.post("/sale-special/api/orders/{order_id}/status")
def special_order_status(request: Request, order_id: str, status: str = ""):
    ident, err = _require_api(request)
    if err:
        return err
    try:
        return service.update_special_status(order_id, status)
    except Exception as exc:
        return _err(exc)


@router.post("/sale-special/api/orders/{order_id}/post")
def special_order_post(request: Request, order_id: str):
    ident, err = _require_api(request)
    if err:
        return err
    try:
        return service.post_special_sale(
            order_id,
            operator=ident.display_name or ident.line_user_id,
            write_enabled=_write_enabled(),
        )
    except Exception as exc:
        return _err(exc)


@router.get("/sale-special/api/products")
def soft_products(request: Request):
    ident, err = _require_api(request)
    if err:
        return err
    return {"items": db.list_soft_products(active_only=False)}


@router.post("/sale-special/api/products")
def soft_products_upsert(request: Request, body: SoftProductBody):
    ident, err = _require_api(request)
    if err:
        return err
    try:
        return db.upsert_soft_product(body.model_dump(exclude_none=True))
    except Exception as exc:
        return _err(exc)


@router.post("/sale-special/api/products/{product_id}/promote")
def soft_promote(request: Request, product_id: str, body: PromoteBody):
    ident, err = _require_api(request)
    if err:
        return err
    if not can_unlock_below_cost(ident.line_user_id):
        return JSONResponse({"error": "forbidden", "message": "ต้องเป็นแอดมิน/ผู้บริหาร"}, status_code=403)
    try:
        return db.promote_soft_product(
            product_id, body.bcode, promoted_by=ident.display_name or ident.line_user_id
        )
    except Exception as exc:
        return _err(exc)


# ---- backorder --------------------------------------------------------------

@router.get("/sale-backorder/")
def backorder_ui(request: Request):
    ident, err = _require(request)
    if err:
        return err
    html = backorder_page(
        user_name=ident.display_name,
        branch=_branch(ident),
        write_enabled=_write_enabled(),
        can_unlock=can_unlock_below_cost(ident.line_user_id),
    )
    return _html_page(request, html, ident)


@router.get("/sale-backorder/api/holds")
def backorder_list(request: Request, bcode: str = "", status: str = ""):
    ident, err = _require_api(request)
    if err:
        return err
    return {
        "items": db.list_holds(
            branch=_branch(ident),
            bcode=bcode or None,
            status=status or None,
        )
    }


@router.post("/sale-backorder/api/holds")
def backorder_create(request: Request, body: HoldBody):
    ident, err = _require_api(request)
    if err:
        return err
    try:
        payload = body.model_dump()
        payload["branch"] = _branch(ident)
        return service.create_hold(payload, owner=ident.line_user_id)
    except Exception as exc:
        return _err(exc)


@router.post("/sale-backorder/api/holds/{hold_id}/arrived")
def backorder_arrived(request: Request, hold_id: str):
    ident, err = _require_api(request)
    if err:
        return err
    try:
        settings = _settings()
        base = (settings.counter_sale_public_base_url or "").rstrip("/")
        link = f"{base}/sale-backorder/?hold={hold_id}" if base else ""
        return service.mark_hold_arrived(hold_id, deep_link=link)
    except Exception as exc:
        return _err(exc)


@router.get("/sale-backorder/api/waiting-count")
def backorder_waiting_count(request: Request, bcode: str = ""):
    ident, err = _require_api(request)
    if err:
        return err
    return {
        "bcode": bcode,
        "count": db.open_hold_count_for_bcode(bcode, branch=_branch(ident)),
    }


# Staff launcher shell under each sale prefix (shared app cookie).
for _service_id, _prefix in _SERVICE_PREFIXES:
    _shell_router = APIRouter(prefix=_prefix)
    wire_shell(
        _shell_router,
        current_service_id=_service_id,
        session_cookie=SESSION_COOKIE,
        session_cookie_path="/",
        get_secret=lambda: _settings().token_secret,
        get_ttl=lambda: max(_settings().stock_check_token_ttl_seconds, 86400),
        get_site=lambda: (_settings().branch or "HQ").upper(),
        get_app_identity=_shell_identity,
    )
    router.include_router(_shell_router)
