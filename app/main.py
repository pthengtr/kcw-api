from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, HTTPException, UploadFile, File
from fastapi.responses import HTMLResponse, RedirectResponse

import json
import os
import time
import logging

import anyio

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)

from app.routers.companion import router as companion_router
from app.routers.expense_cash import router as expense_cash_router
from app.routers.health import router as health_router
from app.routers.hq_po_share import router as hq_po_share_router
from app.routers.tiger_pay import router as tiger_pay_router
from app.routers.windows_remote import router as windows_remote_router
from src.tiger_pay.config import get_tiger_pay_settings
from src.tiger_pay.poller import (
    payment_status_poller,
    release_poller_leadership,
    try_acquire_poller_leadership,
)

from src.db import get_engine
from src.bot.line_bot import (
    resolve_line_channel,
    reply_line_message,
    reply_line_response,
    use_line_channel,
)
from src.handlers.router import route_user_text
from src.handlers.product import (
    handle_product_search_next_postback,
    is_product_search_next_postback,
)
from src.handlers.expense_cash import (
    handle_expense_cash_postback,
    is_expense_cash_postback,
)
from src.handlers.expense_cash_return import (
    handle_expense_cash_return_postback,
    is_expense_cash_return_postback,
)
from src.handlers.tar_transfer import (
    handle_tar_confirm_postback,
    is_tar_confirm_postback,
)
from src.handlers.image import handle_line_image_message
from src.handlers.table_printout import (
    handle_table_printout_image,
    build_printout_page,
)
from src.ai.table_extractor import extract_table_from_image
from src.printout.store import save_printout
from src.printout.enrich import enrich_printout_rows
from src.access.helper import get_line_user_id
from src.access.helper import get_or_create_line_access
from src.access.helper import build_access_denied_message
from src.ai.openai_kb import handle_kb_select_postback, openai_result_to_line_response


def _env_flag(name: str, *, default: bool = False) -> bool:
    raw = (os.getenv(name) or "").strip().lower()
    if not raw:
        return default
    return raw in {"1", "true", "yes", "on"}


_ENABLE_DOCS = _env_flag("KCW_ENABLE_DOCS", default=False)
_EXPOSE_INTERNAL_ROUTES = _env_flag("KCW_EXPOSE_INTERNAL_ROUTES", default=False)


@asynccontextmanager
async def lifespan(_: FastAPI):
    limiter = anyio.to_thread.current_default_thread_limiter()
    if limiter.total_tokens < 64:
        limiter.total_tokens = 64
    settings = get_tiger_pay_settings()
    acquired_lock = False
    poller_owned = False
    if settings.tiger_pay_api_host and settings.tiger_pay_client_id:
        if try_acquire_poller_leadership():
            acquired_lock = True
            await payment_status_poller.start()
            poller_owned = True
        else:
            logging.getLogger("kcw.tiger_pay.poller").info(
                "Tiger Pay payment poller skipped; another worker holds the lock"
            )
    try:
        yield
    finally:
        if poller_owned:
            await payment_status_poller.stop()
        if acquired_lock:
            release_poller_leadership()


app = FastAPI(
    lifespan=lifespan,
    docs_url="/docs" if _ENABLE_DOCS else None,
    redoc_url="/redoc" if _ENABLE_DOCS else None,
    openapi_url="/openapi.json" if _ENABLE_DOCS else None,
)
app.include_router(health_router)
app.include_router(tiger_pay_router)
app.include_router(companion_router)
app.include_router(windows_remote_router)
app.include_router(expense_cash_router)
app.include_router(hq_po_share_router)


@app.get("/")
def root():
    return RedirectResponse(url="/companion/", status_code=307)



@app.get("/printout/{token}")
async def view_printout(token: str):
    html = build_printout_page(token)
    if not html:
        raise HTTPException(status_code=404, detail="Printout not found or expired")
    return HTMLResponse(content=html)


async def extract_table_printout(file: UploadFile = File(...)):
    try:
        image_bytes = await file.read()
        content_type = file.content_type
        extracted = extract_table_from_image(image_bytes, content_type=content_type)
        if not extracted.get("error"):
            extracted = enrich_printout_rows(get_engine(), extracted)
        token = save_printout(extracted, source="api")
        return {
            "status": "ok",
            "token": token,
            "printout_url": f"/printout/{token}",
            "extracted": extracted,
        }
    except Exception as e:
        print("TABLE PRINTOUT API ERROR:", e)
        raise HTTPException(status_code=400, detail="Could not extract table from image")


async def kcw_peak_sync(request: Request):
    try:
        body = await request.json()

        print("========== KCW PEAK ==========")
        print("payload:", body)
        print("==============================")

        return {
            "status": "ok",
            "received": True,
        }

    except Exception as e:
        print("KCW PEAK ERROR:", e)
        raise HTTPException(status_code=400, detail="Invalid payload")


if _EXPOSE_INTERNAL_ROUTES:
    app.add_api_route(
        "/table-printout/extract",
        extract_table_printout,
        methods=["POST"],
    )
    app.add_api_route("/kcw-peak/sync", kcw_peak_sync, methods=["POST"])


@app.post("/line-webhook")
async def line_webhook(request: Request):
    body = await request.body()
    signature = request.headers.get("x-line-signature", "")

    channel = resolve_line_channel(body, signature)
    if channel is None:
        raise HTTPException(status_code=400, detail="Invalid signature")

    payload = json.loads(body.decode("utf-8"))
    events = payload.get("events", [])

    if not events:
        return {"ok": True}

    engine = get_engine()

    with use_line_channel(channel):
        print(f"LINE CHANNEL: {channel.name}")
        for event in events:
            print("LINE EVENT:", event)

            reply_token = event.get("replyToken")
            event_type = event.get("type")

            # =========================
            # ACCESS CHECK
            # =========================
            try:
                line_user_id = get_line_user_id(event)
                access = get_or_create_line_access(engine, line_user_id)

                if not access["is_allowed"]:
                    reply_text = build_access_denied_message(access)
                    reply_line_message(reply_token, reply_text)
                    continue

            except Exception as e:
                print("ACCESS CHECK ERROR:", e)

                try:
                    reply_line_message(
                        reply_token,
                        "ระบบตรวจสอบสิทธิ์มีปัญหาชั่วคราว กรุณาลองใหม่อีกครั้ง",
                    )
                except Exception as reply_err:
                    print("LINE REPLY ERROR:", reply_err)

                continue

            # =========================
            # ROUTING
            # =========================
            try:
                t_route_0 = time.perf_counter()

                if event_type == "postback":
                    postback = event.get("postback", {}) or {}
                    data = (postback.get("data") or "").strip()

                    if data.startswith("kb_select:"):
                        result = handle_kb_select_postback(data)
                        reply_payload = openai_result_to_line_response(result)
                    elif is_product_search_next_postback(data):
                        reply_payload = handle_product_search_next_postback(
                            engine,
                            data,
                            access=access,
                        )
                    elif is_expense_cash_return_postback(data):
                        reply_payload = handle_expense_cash_return_postback(
                            engine,
                            data,
                            line_user_id=line_user_id,
                            access=access,
                        )
                    elif is_expense_cash_postback(data):
                        reply_payload = handle_expense_cash_postback(
                            engine,
                            data,
                            line_user_id=line_user_id,
                            access=access,
                        )
                    elif is_tar_confirm_postback(data):
                        reply_payload = handle_tar_confirm_postback(
                            engine,
                            data,
                            line_user_id=line_user_id,
                            access=access,
                        )
                    else:
                        # ignore unknown postback for now
                        continue

                elif event_type == "message":
                    message = event.get("message", {}) or {}
                    message_type = message.get("type")

                    if message_type == "text":
                        user_text = (message.get("text") or "").strip()
                        reply_payload = route_user_text(
                            engine,
                            user_text,
                            access=access,
                            line_user_id=line_user_id,
                        )

                    elif message_type == "image":
                        message_id = message.get("id")
                        reply_payload = handle_table_printout_image(
                            line_user_id=line_user_id,
                            message_id=message_id,
                            engine=engine,
                        )
                        if reply_payload is None:
                            reply_payload = handle_line_image_message(
                                line_user_id=line_user_id,
                                message_id=message_id,
                                access=access,
                                engine=engine,
                            )

                    else:
                        continue

                else:
                    continue

                t_route_1 = time.perf_counter()
                print(f"LATENCY route_ms={(t_route_1 - t_route_0) * 1000:.1f}")

                # backward compatibility
                if isinstance(reply_payload, str):
                    reply_payload = {"type": "text", "text": reply_payload}

                if not isinstance(reply_payload, dict):
                    raise ValueError(
                        f"Unexpected reply_payload type: {type(reply_payload)}"
                    )

            except Exception as e:
                print("ROUTE ERROR:", e)
                reply_payload = {
                    "type": "text",
                    "text": "ระบบมีปัญหาชั่วคราว กรุณาลองใหม่อีกครั้ง",
                }

            try:
                print("DEBUG reply_payload:", reply_payload)

                t_reply_0 = time.perf_counter()
                reply_line_response(reply_token, reply_payload)
                t_reply_1 = time.perf_counter()

                print(f"LATENCY line_reply_ms={(t_reply_1 - t_reply_0) * 1000:.1f}")

            except Exception as e:
                print("LINE REPLY ERROR:", e)

    return {"ok": True}