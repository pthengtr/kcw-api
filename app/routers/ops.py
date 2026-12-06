from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from src.ops.config import get_ops_settings
from src.ops.net import is_tailscale_cg_nat
from src.ops.account import get_account_detail
from src.ops.iclow import list_iclow
from src.ops.pi import get_pi_detail
from src.ops.po import get_po_lines, health_probes, list_purchase_orders
from src.ops.po_pdf import build_po_sheet_pdf
from src.ops.tf_prepare import attach_header_prepare, attach_line_prepare
from src.ops.ui import APP, obsolete_page, SESSION_COOKIE
from src.hq_po.guards import HqPoError
from src.hq_po.pdf import ensure_share_token, revoke_sheet_pdf
from src.stock_check.auth import TokenError, mint_access_token, verify_access_token
router = APIRouter(prefix="/ops", tags=["kcw-ops"])


def _settings():
    return get_ops_settings()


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


def _set_session(resp, identity) -> None:
    settings = _settings()
    token = mint_access_token(
        secret=settings.token_secret,
        line_user_id=identity.line_user_id,
        display_name=identity.display_name,
        branch=identity.branch,
        ttl_seconds=max(settings.stock_check_token_ttl_seconds, 86400),
        app=APP,
    )
    resp.set_cookie(
        SESSION_COOKIE,
        token,
        httponly=True,
        samesite="lax",
        max_age=86400 * 7,
        path="/ops",
    )


def _require(request: Request):
    settings = _settings()
    if not settings.kcw_ops_enabled:
        return None, HTMLResponse("kcw-ops disabled", status_code=404)
    if not settings.token_secret:
        return None, HTMLResponse("token secret missing", status_code=500)
    ident = _identity_from_request(request)
    if ident is False:
        return None, HTMLResponse(
            "<h1>ต้องเปิดลิงก์จาก LINE</h1><p>พิมพ์ โอนสินค้า ในแชท</p>",
            status_code=401,
        )
    if ident is None:
        ident = _tailscale_identity()
    return ident, None


@router.get("/", response_class=HTMLResponse)
def home(request: Request, t: str | None = None, site: str | None = None):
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
    _ = site
    html = obsolete_page()
    if t:
        redir = RedirectResponse(url="/ops/", status_code=303)
        redir.headers["Cache-Control"] = "no-store"
        _set_session(redir, ident)
        return redir
    resp = HTMLResponse(html)
    resp.headers["Cache-Control"] = "no-store"
    _set_session(resp, ident)
    return resp


@router.get("/api/health")
def api_health():
    return {"status": "ok", "service": "kcw-ops", "sites": health_probes()}


def _auth_json(request: Request):
    ident, err = _require(request)
    if err:
        return None, JSONResponse({"detail": "unauthorized"}, status_code=401)
    return ident, None


def _attach_prepare(data: dict, prepare_filter: str = "all", *, limit: int = 50, offset: int = 0) -> dict:
    if (data.get("site") or "").upper() != "SYP" or not data.get("rows"):
        return data
    attach_header_prepare(data["rows"])
    wanted = (prepare_filter or "all").strip().lower()
    rows = data["rows"]
    if wanted in ("prepared", "partially_prepared", "not_prepared"):
        rows = [r for r in rows if (r.get("prepare_status") or "not_prepared") == wanted]
        data["count"] = len(rows)
        data["rows"] = rows[max(0, offset) : max(0, offset) + max(1, limit)]
    return data


@router.get("/api/po")
def api_po_list(
    request: Request,
    site: str = "hq",
    status: str = "all",
    q: str = "",
    limit: int = 50,
    offset: int = 0,
):
    ident, err = _auth_json(request)
    if err:
        return err
    _ = ident
    prepare = request.query_params.get("prepare") or "all"
    scan = 2000 if site.lower() == "syp" and prepare not in ("", "all") else None
    try:
        data = list_purchase_orders(
            site=site,
            status=status,
            q=q or None,
            dfrom=request.query_params.get("from"),
            dto=request.query_params.get("to"),
            limit=limit,
            offset=0 if scan else offset,
            scan_limit=scan,
        )
        return _attach_prepare(data, prepare, limit=limit, offset=offset if scan else 0)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": str(exc)}, status_code=500)


@router.get("/api/po/pending")
def api_po_pending(
    request: Request,
    site: str = "hq",
    status: str = "pending_receive",
    q: str = "",
    limit: int = 50,
    offset: int = 0,
):
    ident, err = _auth_json(request)
    if err:
        return err
    _ = ident
    try:
        return list_iclow(
            site=site,
            status=status,
            q=q or None,
            dfrom=request.query_params.get("from"),
            dto=request.query_params.get("to"),
            prepare=request.query_params.get("prepare") or "all",
            limit=limit,
            offset=offset,
        )
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": str(exc)}, status_code=500)


@router.get("/api/po/account/{acctno}")
def api_po_account(request: Request, acctno: str, site: str = "hq", docno: str | None = None):
    ident, err = _auth_json(request)
    if err:
        return err
    _ = ident
    try:
        account = get_account_detail(acctno=acctno, site=site, docno=docno)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": str(exc)}, status_code=500)
    return {"account": account, "live": True}


@router.get("/api/po/pi/{billno}")
def api_po_pi(request: Request, billno: str):
    ident, err = _auth_json(request)
    if err:
        return err
    _ = ident
    try:
        data = get_pi_detail(billno_or_rcvdno=billno)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": str(exc)}, status_code=500)
    if not data:
        return JSONResponse({"error": "ไม่พบใบ PIMAS สำหรับเลขนี้"}, status_code=404)
    return data


@router.get("/api/po/{docno}")
def api_po_detail(request: Request, docno: str, site: str = "hq"):
    ident, err = _auth_json(request)
    if err:
        return err
    _ = ident
    try:
        data = get_po_lines(site=site, docno=docno)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": str(exc)}, status_code=500)
    if site.lower() == "syp":
        info = attach_line_prepare(data.get("docno") or docno, data.get("lines") or [])
        data["prepare_status"] = info.get("prepare_status") or "not_prepared"
        data["prepared"] = bool(info.get("prepared"))
        data["tf_billnos"] = info.get("tf_billnos")
        data["prepared_line_count"] = info.get("prepared_line_count")
        data["prepare_line_count"] = info.get("line_count")
    return data


@router.post("/api/po/{docno}/share-pdf")
def api_po_share_pdf(docno: str, request: Request, variant: str = "simple", site: str = ""):
    """Ensure a shareable SYP PO PDF; reuse stored bytes and rotate token when live."""
    ident, err = _auth_json(request)
    if err:
        return err
    _ = ident
    import os

    key = (site or _settings().site or "").strip() or _settings().site
    site_key = (key or "SYP").strip().upper()
    doc = (docno or "").strip()
    var = variant or "simple"

    def _build():
        try:
            data = get_po_lines(site=key, docno=doc)
        except Exception as exc:  # noqa: BLE001
            raise HqPoError("po_load_failed", str(exc)) from exc
        if not data.get("header") or not data.get("lines"):
            raise HqPoError("empty", "ไม่มีรายการสำหรับใบสั่งซื้อ")
        return build_po_sheet_pdf(data, var)

    try:
        token, filename = ensure_share_token(
            doc_kind="syp_po",
            site=site_key,
            variant=var,
            docno=doc,
            build=_build,
            created_by=str(getattr(ident, "display_name", "") or ""),
        )
    except HqPoError as exc:
        status = 400 if exc.code in {"empty", "pdf_unavailable", "po_load_failed"} else 502
        if exc.code == "po_load_failed":
            status = 500
        return JSONResponse({"error": exc.code, "message": str(exc)}, status_code=status)
    except Exception as exc:  # noqa: BLE001
        return JSONResponse({"error": str(exc)}, status_code=502)
    public_base = (
        os.getenv("KCW_API_PUBLIC_URL", "").strip()
        or "https://kcw-api-production.up.railway.app"
    ).rstrip("/")
    return {
        "url": f"{public_base}/share/syp-po/{token}",
        "share_url": f"{public_base}/share/syp-po/{token}",
        "filename": filename,
        "expires_in_seconds": 604800,
    }


@router.post("/api/po/share-pdf/{token}/revoke")
def api_po_share_pdf_revoke(token: str, request: Request):
    ident, err = _auth_json(request)
    if err:
        return err
    _ = ident
    ok = revoke_sheet_pdf(token)
    return {"ok": ok, "message": "ลิงก์ถูกยกเลิกแล้ว"}


@router.post("/api/po/{docno}/prepare")
async def api_po_prepare(request: Request, docno: str, site: str = "syp"):
    ident, err = _auth_json(request)
    if err:
        return err
    _ = ident
    return JSONResponse(
        {
            "error": "prepare status comes from HQ TF/TFV bills (SIMas.REMARKS), not a manual overlay",
            "docno": docno,
            "site": site,
        },
        status_code=409,
    )
