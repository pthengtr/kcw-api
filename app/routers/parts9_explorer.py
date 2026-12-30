from __future__ import annotations

from typing import Any

from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel

from src.parts9_explorer.config import get_explorer_settings
from src.parts9_explorer.net import is_tailscale_cg_nat
from src.parts9_explorer.query import maybe_document_query, parse_query
from src.parts9_explorer.search import (
    get_product,
    iclow_summary,
    lookup_documents,
    probe_sites,
    product_image_urls,
    recent_for_product,
    search_products,
)
from src.parts9_explorer.ap_reorder import ap_detail, search_ap
from src.parts9_explorer.bcode import list_categories
from src.parts9_explorer.cost_access import (
    can_delete_explorer_product,
    can_see_explorer_cost,
    redact_ap,
    redact_documents,
    redact_iclow_summary,
    redact_insight,
    redact_movement,
    redact_trade_history,
)
from src.hq_po.guards import HqPoError
from src.hq_po.service import (
    product_bill_detail_payload,
    product_purchase_history_payload,
    product_sales_history_payload,
)
from src.parts9_explorer.fifo import fifo_for_product, insight_avg_buy
from src.parts9_explorer.insights import lookup_insight
from src.parts9_explorer.ui import APP, SESSION_COOKIE, page
from src.staff_shell.auth import STAFF_COOKIE, identity_from_staff_cookie_for_app
from src.staff_shell.wiring import entry_source, shell_page, stamp_staff_session, wire_shell
from src.parts9_explorer.writes import (
    ExplorerWriteError,
    bcode_exists,
    create_product_from_explorer,
    delete_product_from_explorer,
    delete_product_image,
    probe_product_delete,
    put_in_waiting,
    update_product_from_explorer,
    update_qtyget,
    update_qtymin_from_explorer,
    update_waiting_qty,
    upload_product_image_bytes,
)
from src.stock_check.auth import TokenError, mint_access_token, verify_access_token

router = APIRouter(prefix="/parts9", tags=["parts9-explorer"])


class ProductCreateBody(BaseModel):
    bcode: str = ""  # ignored: the backend allocates BCODE from ``category``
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
    main: int | None = None
    price2: float | None = None
    price3: float | None = None
    price4: float | None = None
    price5: float | None = None
    remarks: str = ""
    extra_numbers: list[str] = []


class ProductUpdateBody(BaseModel):
    # Branch being edited (hq / syp). Required by the writer: it is never defaulted to HQ.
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


class QtygetBody(BaseModel):
    site: str | None = None
    qtyget: float | None = None


class WaitingBody(BaseModel):
    site: str | None = None
    qty: float | None = None


class WaitingQtyBody(BaseModel):
    site: str | None = None
    qty: float | None = None


class ImageDeleteBody(BaseModel):
    path: str | None = None
    slot: int | None = None


def _settings():
    return get_explorer_settings()


def _client_ip(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return ""


def _identity_from_request(request: Request):
    settings = _settings()
    token = request.cookies.get(SESSION_COOKIE) or request.query_params.get("t")
    if token:
        try:
            return verify_access_token(
                token,
                secret=settings.token_secret,
                expected_branch=settings.site,
                expected_app=APP,
            )
        except TokenError:
            pass
    staff = identity_from_staff_cookie_for_app(
        request.cookies,
        secret=settings.token_secret,
        app=APP,
        expected_branch=settings.site,
    )
    if staff is not None:
        return staff
    if is_tailscale_cg_nat(_client_ip(request)):
        return None
    return False



def _tailscale_identity():
    settings = _settings()
    from src.stock_check.auth import StockCheckIdentity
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
    resp.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax", max_age=86400 * 7, path="/parts9")
    had_staff = bool(request and request.cookies.get(STAFF_COOKIE)) if request else False
    source, log_open = entry_source(had_staff_cookie=had_staff, has_entry_token=has_entry_token)
    stamp_staff_session(
        resp,
        identity,
        secret=settings.token_secret,
        ttl_seconds=ttl,
        service_id="parts9-explorer",
        source=source,
        path="/parts9/",
        log_open=log_open,
    )


def _shell_identity(request: Request):
    ident = _identity_from_request(request)
    if ident is False:
        return None
    if ident is None:
        return _tailscale_identity()
    return ident


def _see_cost(ident) -> bool:
    return can_see_explorer_cost(getattr(ident, "line_user_id", None))


def _can_delete_product(ident) -> bool:
    return can_delete_explorer_product(getattr(ident, "line_user_id", None))


def _actor(ident) -> str:
    return str(getattr(ident, "display_name", None) or getattr(ident, "line_user_id", "") or "")[:80]


def _write_err(exc: Exception) -> JSONResponse:
    if isinstance(exc, ExplorerWriteError):
        if exc.code in (
            "already_open",
            "already_ordered",
            "already_received",
            "bcode_exists",
            "bcode_busy",
            "delete_blocked",
        ):
            status = 409
        elif exc.code == "not_found":
            status = 404
        else:
            status = 400
        body: dict[str, Any] = {
            "error": exc.code,
            "detail": exc.message,
            "message": exc.message,
        }
        body.update(exc.extra)
        return JSONResponse(body, status_code=status)
    return JSONResponse(
        {"error": "server_error", "detail": str(exc), "message": str(exc)},
        status_code=500,
    )


def _redact_product_cost(product: dict | None) -> dict | None:
    if not product:
        return product
    out = dict(product)
    out.pop("costlast", None)
    return out


def _require(request: Request):
    settings = _settings()
    if not settings.parts9_explorer_enabled:
        return None, HTMLResponse("parts9 explorer disabled", status_code=404)
    if not settings.token_secret:
        return None, HTMLResponse("token secret missing", status_code=500)
    ident = _identity_from_request(request)
    if ident is False:
        return None, HTMLResponse(
            "<h1>ต้องเปิดลิงก์จาก LINE</h1><p>พิมพ์ parts9 หรือ ค้นหา ในแชท</p>",
            status_code=401,
        )
    if ident is None:
        ident = _tailscale_identity()
    return ident, None


@router.get("/", response_class=HTMLResponse)
def home(request: Request, t: str | None = None, site: str | None = None):
    settings = _settings()
    ident, err = _require(request)
    if err and t:
        try:
            ident = verify_access_token(
                t, secret=settings.token_secret, expected_branch=settings.site, expected_app=APP
            )
            err = None
        except TokenError:
            # Expired/invalid ?t= — allow staff session / Tailscale to admit.
            pass
    if err and is_tailscale_cg_nat(_client_ip(request)):
        ident = _tailscale_identity()
        err = None
    if err:
        return err
    html = shell_page(
        page(
            user_name=ident.display_name,
            site=(site or settings.site).lower(),
            probes=probe_sites(),
            can_see_cost=_see_cost(ident),
            can_delete_product=_can_delete_product(ident),
            user_key=ident.line_user_id,
        ),
        service_id="parts9-explorer",
        api_base="/parts9/_shell",
        user_name=ident.display_name,
        branch=settings.site,
    )
    if t:
        redir = RedirectResponse(url="/parts9/", status_code=303)
        _set_session(redir, ident, request=request, has_entry_token=True)
        return redir
    resp = HTMLResponse(html)
    _set_session(resp, ident, request=request, has_entry_token=False)
    return resp


wire_shell(
    router,
    current_service_id="parts9-explorer",
    session_cookie=SESSION_COOKIE,
    session_cookie_path="/parts9",
    get_secret=lambda: _settings().token_secret,
    get_ttl=lambda: max(_settings().stock_check_token_ttl_seconds, 86400),
    get_site=lambda: _settings().site,
    get_app_identity=_shell_identity,
)


@router.get("/api/search")
def api_search(
    request: Request,
    q: str = "",
    site: str = "hq",
    include_skip: str = "0",
    shop_only: str = "1",
    kind: str = "all",
    category: str = "",
    sort: str = "",
):
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    _ = ident
    mode = (kind or "all").strip().lower()
    parsed = parse_query((mode + " " + q).strip() if mode not in ("all", "product", "code_size") and q else q)
    if mode == "product":
        parsed = parse_query("สินค้า " + q) if q else parsed
    products, errp = ([], None)
    documents, errd = ([], None)
    summary, errs = (None, None)
    want_products = mode in ("product", "code_size") or (mode == "all" and parsed.want_product)
    if want_products and q.strip():
        products, errp = search_products(
            q,
            site=site,
            include_skip=include_skip in ("1", "true", "yes"),
            shop_only=shop_only.strip().lower() not in ("0", "false", "no"),
            mode="code_size" if mode == "code_size" else None,
            category=category.strip() or None,
            sort=sort.strip() or None,
        )
    want_docs = mode in ("si", "pi", "po", "pv", "rv", "iclow") or (
        mode == "all" and q.strip() and (parsed.kind == "document" or not parsed.want_product)
    )
    if want_docs and q.strip():
        lookup_kind = None if mode == "all" else mode
        documents, errd = lookup_documents(q, site=site, kind=lookup_kind)
    elif (
        mode == "all"
        and q.strip()
        and parsed.kind == "product"
        and maybe_document_query(q)
    ):
        documents, errd = lookup_documents(q, site=site, kinds=("pi", "pv"))
    if mode == "iclow":
        summary, errs = iclow_summary(site)
    see_cost = _see_cost(ident)
    if not see_cost:
        documents = redact_documents(documents)
        summary = redact_iclow_summary(summary)
        products = [_redact_product_cost(p) or p for p in products]
    document = documents[0] if documents else None
    return {
        "q": q,
        "kind": mode,
        "category": category.strip() or None,
        "sort": sort.strip() or "relevance",
        "parsed": parsed.kind,
        "doc_kind": parsed.doc_kind,
        "products": products,
        "document": document,
        "documents": documents,
        "iclow_summary": summary,
        "can_see_cost": see_cost,
        "error": errp or errd or errs,
    }


@router.get("/api/iclow/summary")
def api_iclow_summary(request: Request, site: str = "hq"):
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    _ = ident
    data, err_s = iclow_summary(site)
    see_cost = _see_cost(ident)
    if not see_cost:
        data = redact_iclow_summary(data)
    if err_s:
        return {"site": site.upper(), "error": err_s, "iclow_summary": None, "can_see_cost": see_cost}
    return {"site": site.upper(), "iclow_summary": data, "error": None, "can_see_cost": see_cost}


@router.get("/api/product/{bcode}")
def api_product(request: Request, bcode: str, site: str = "hq"):
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    _ = ident
    product, errp = get_product(bcode, site=site)
    other = "syp" if site.lower() == "hq" else "hq"
    other_p, _ = get_product(bcode, site=other)
    movement = recent_for_product(bcode, site=site)
    insight = lookup_insight(site, bcode)
    see_cost = _see_cost(ident)
    fifo = None
    if see_cost:
        fifo, fifo_sales = fifo_for_product(
            bcode,
            site=site,
            sales=movement.get("sales") or [],
            insight_avg_buy=insight_avg_buy(insight),
        )
        if fifo and fifo.get("found"):
            movement = {**movement, "sales": fifo_sales}
    else:
        movement = redact_movement(movement)
        insight = redact_insight(insight)
        product = _redact_product_cost(product)
        other_p = _redact_product_cost(other_p)
    return {
        "product": product,
        "other_site": other_p,
        "movement": movement,
        "insight": insight,
        "fifo": fifo,
        "can_see_cost": see_cost,
        "error": errp,
    }


@router.get("/api/products/exists")
def api_product_exists(request: Request, bcode: str = ""):
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    _ = ident
    code = bcode.strip().upper()
    try:
        return {"bcode": code, "exists": bcode_exists(code)}
    except Exception as exc:
        return _write_err(exc)


@router.get("/api/categories")
def api_categories(request: Request):
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    _ = ident
    return {"categories": list_categories()}


@router.post("/api/products")
def api_create_product(request: Request, body: ProductCreateBody):
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    try:
        return create_product_from_explorer(body.model_dump(), actor=_actor(ident))
    except Exception as exc:
        return _write_err(exc)


@router.get("/api/products/{bcode}/delete-check")
def api_delete_product_check(request: Request, bcode: str):
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    if not _can_delete_product(ident):
        return JSONResponse(
            {"error": "forbidden", "detail": "เฉพาะผู้ดูแลระบบเท่านั้นที่ลบรหัสสินค้าได้", "message": "เฉพาะผู้ดูแลระบบเท่านั้นที่ลบรหัสสินค้าได้"},
            status_code=403,
        )
    try:
        return probe_product_delete(bcode)
    except Exception as exc:
        return _write_err(exc)


@router.delete("/api/products/{bcode}")
def api_delete_product(request: Request, bcode: str):
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    if not _can_delete_product(ident):
        return JSONResponse(
            {"error": "forbidden", "detail": "เฉพาะผู้ดูแลระบบเท่านั้นที่ลบรหัสสินค้าได้", "message": "เฉพาะผู้ดูแลระบบเท่านั้นที่ลบรหัสสินค้าได้"},
            status_code=403,
        )
    try:
        return delete_product_from_explorer(bcode, actor=_actor(ident))
    except Exception as exc:
        return _write_err(exc)


@router.put("/api/products/{bcode}")
def api_update_product(request: Request, bcode: str, body: ProductUpdateBody):
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    try:
        fields = body.model_dump(exclude_unset=True)
        fields.pop("site", None)
        return update_product_from_explorer(
            bcode, fields, site=body.site or "", actor=_actor(ident)
        )
    except Exception as exc:
        return _write_err(exc)


@router.post("/api/products/{bcode}/qtymin")
def api_update_qtymin(request: Request, bcode: str, body: QtyminBody):
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    _ = ident
    try:
        return update_qtymin_from_explorer(bcode, body.qtymin, site=body.site or "")
    except Exception as exc:
        return _write_err(exc)


@router.post("/api/products/{bcode}/qtyget")
def api_update_qtyget(request: Request, bcode: str, body: QtygetBody):
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    _ = ident
    try:
        return update_qtyget(bcode, body.qtyget, site=body.site or "")
    except Exception as exc:
        return _write_err(exc)


@router.post("/api/products/{bcode}/waiting")
def api_put_waiting(request: Request, bcode: str, body: WaitingBody):
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    _ = ident
    try:
        return put_in_waiting(bcode, site=body.site or "", qty=body.qty)
    except Exception as exc:
        return _write_err(exc)


@router.patch("/api/waiting/{iclow_id}")
def api_patch_waiting(request: Request, iclow_id: int, body: WaitingQtyBody):
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    _ = ident
    try:
        return update_waiting_qty(iclow_id, body.qty, site=body.site or "")
    except Exception as exc:
        return _write_err(exc)


@router.post("/api/products/{bcode}/images")
async def api_upload_image(
    request: Request,
    bcode: str,
    file: UploadFile = File(...),
):
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    _ = ident
    try:
        raw = await file.read()
        return upload_product_image_bytes(
            bcode, raw, content_type=file.content_type
        )
    except Exception as exc:
        return _write_err(exc)


@router.get("/api/products/{bcode}/photos/{slot}")
def api_product_photo_slot(request: Request, bcode: str, slot: int):
    """Same-origin photo proxy so SYP LAN browsers can show shared catalog images.

    Public Supabase URLs are built the same for HQ and SYP; some SYP clients cannot
    reach supabase.co directly, so the explorer streams the object locally.
    """
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    _ = ident
    code = (bcode or "").strip()
    try:
        slot_n = int(slot)
    except (TypeError, ValueError):
        return JSONResponse({"detail": "bad_slot"}, status_code=400)
    urls = product_image_urls(code)
    if not code or slot_n < 1 or slot_n > len(urls):
        return JSONResponse({"detail": "not_found"}, status_code=404)
    public_url = urls[slot_n - 1]
    import urllib.error
    import urllib.request

    try:
        req = urllib.request.Request(
            public_url,
            headers={"User-Agent": "kcw-parts9-explorer/photo-proxy"},
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = resp.read()
            ctype = (resp.headers.get("Content-Type") or "image/jpeg").split(";")[0].strip()
        if not data or "json" in ctype.lower() or "text" in ctype.lower():
            return JSONResponse({"detail": "not_found"}, status_code=404)
        return Response(
            content=data,
            media_type=ctype or "image/jpeg",
            headers={"Cache-Control": "public, max-age=120"},
        )
    except urllib.error.HTTPError as exc:
        return JSONResponse(
            {"detail": "not_found"},
            status_code=404 if exc.code in (400, 404) else 502,
        )
    except Exception:
        return JSONResponse({"detail": "photo_proxy_failed"}, status_code=502)


@router.delete("/api/products/{bcode}/images")
def api_delete_image(request: Request, bcode: str, body: ImageDeleteBody):
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    _ = ident
    try:
        return delete_product_image(bcode, path=body.path, slot=body.slot)
    except Exception as exc:
        return _write_err(exc)


@router.get("/api/insight/{bcode}")
def api_insight(request: Request, bcode: str, site: str = "hq"):
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    see_cost = _see_cost(ident)
    insight = lookup_insight(site, bcode)
    if not see_cost:
        insight = redact_insight(insight)
    if isinstance(insight, dict):
        insight = {**insight, "can_see_cost": see_cost}
    return insight


def _history_err(exc: Exception, *, fallback: str) -> JSONResponse:
    if isinstance(exc, HqPoError):
        status = 400 if exc.code == "missing" else 502
        return JSONResponse({"error": exc.code, "message": str(exc)}, status_code=status)
    return JSONResponse({"error": fallback, "message": str(exc)}, status_code=502)


@router.get("/api/history/{bcode}/purchases")
def api_purchase_history(
    request: Request, bcode: str, site: str = "hq", months: int = 0
):
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    try:
        data = product_purchase_history_payload(bcode, site=site, months=months)
    except Exception as exc:
        return _history_err(exc, fallback="purchase_history_failed")
    if not _see_cost(ident):
        data = redact_trade_history(data)
    return data


@router.get("/api/history/{bcode}/sales")
def api_sales_history(
    request: Request, bcode: str, site: str = "hq", months: int = 0
):
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    try:
        data = product_sales_history_payload(bcode, site=site, months=months)
    except Exception as exc:
        return _history_err(exc, fallback="sales_history_failed")
    if not _see_cost(ident):
        data = redact_trade_history(data)
    return data


@router.get("/api/history/bills/{kind}/{billno}")
def api_bill_detail(
    request: Request,
    kind: str,
    billno: str,
    site: str = "hq",
    bcode: str = "",
):
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    try:
        data = product_bill_detail_payload(
            kind=kind, billno=billno, site=site, bcode=bcode
        )
    except Exception as exc:
        return _history_err(exc, fallback="bill_detail_failed")
    if not _see_cost(ident):
        data = redact_trade_history(data)
    return data


@router.get("/api/ap/search")
def api_ap_search(request: Request, q: str = "", site: str = "hq"):
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    _ = ident
    accounts, err_a = search_ap(q, site=site)
    return {"q": q, "site": (site or "hq").lower(), "accounts": accounts, "can_see_cost": _see_cost(ident), "error": err_a}


@router.get("/api/ap/{acctno}")
def api_ap_detail(request: Request, acctno: str, site: str = "hq", days: int = 365):
    ident, err = _require(request)
    if err:
        return JSONResponse({"detail": "unauthorized"}, status_code=401)
    _ = ident
    code = (acctno or "").strip()
    if not code:
        return JSONResponse({"detail": "acctno required"}, status_code=400)
    detail = ap_detail(code, site=site, days=max(30, min(int(days or 365), 1825)))
    see_cost = _see_cost(ident)
    if not see_cost:
        detail = redact_ap(detail)
    if isinstance(detail, dict):
        detail = {**detail, "can_see_cost": see_cost}
    return detail


@router.get("/api/health")
def api_health():
    return {"status": "ok", "service": "parts9-explorer", "sites": probe_sites()}
