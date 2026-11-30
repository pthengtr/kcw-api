"""LINE flow: คืนเงินเบิก → Tiger cash deposit."""

from __future__ import annotations

import re
from typing import Any

from src.expense_cash import copy, notify, sessions
from src.expense_cash.return_service import (
    create_pending_return,
    parse_return_amount,
    prepare_return_preview,
    send_return_to_tiger,
)
from src.expense_cash.service import ExpenseCashError

INTENT_ALIASES = {
    "คืนเงินเบิก",
    "คืนเบิก",
    "คืนเงินเบิกสด",
    "returnadvance",
    "cashreturn",
}

POSTBACK_PREFIX = "expense_cash_return:"
SHORT_CODE_RE = re.compile(r"^\s*#?\s*(\d+)\s*$")


def _norm(text: str) -> str:
    t = (text or "").strip().lower()
    return re.sub(r"\s+", "", t)


def is_expense_cash_return_intent(text: str) -> bool:
    return _norm(text) in INTENT_ALIASES


def is_expense_cash_return_postback(data: str) -> bool:
    return (data or "").startswith(POSTBACK_PREFIX)


def _display_name(access: dict | None, line_user_id: str | None) -> str | None:
    access = access or {}
    return (
        access.get("display_name")
        or access.get("line_display_name")
        or line_user_id
    )


def handle_expense_cash_return_intent(
    *,
    line_user_id: str,
    access: dict | None = None,
) -> dict:
    _ = access
    existing = sessions.get_session(line_user_id)
    if existing and existing.get("kind") == "return":
        return {"type": "text", "text": copy.return_session_busy()}
    if existing and existing.get("kind") == "request":
        return {"type": "text", "text": copy.session_busy_other()}
    sessions.start_return_session(line_user_id)
    return {"type": "text", "text": copy.ask_return_short_code()}


def handle_expense_cash_return_session_text(
    engine,
    line_user_id: str | None,
    text: str,
    *,
    access: dict | None = None,
) -> dict | None:
    if not line_user_id:
        return None
    session = sessions.get_session(line_user_id)
    if not session or session.get("kind") != "return":
        return None

    raw = (text or "").strip()
    if _norm(raw) in sessions.END_WORDS:
        sessions.clear_session(line_user_id)
        return {"type": "text", "text": copy.return_cancelled()}

    step = session.get("step")
    if step == "await_short_code":
        return _handle_short_code(
            engine, line_user_id, raw, session, access=access
        )
    if step == "await_amount":
        return _handle_amount(
            engine, line_user_id, raw, session, access=access
        )

    sessions.clear_session(line_user_id)
    return {"type": "text", "text": copy.return_cancelled()}


def _handle_short_code(
    engine,
    line_user_id: str,
    raw: str,
    session: dict[str, Any],
    *,
    access: dict | None,
) -> dict:
    m = SHORT_CODE_RE.match(raw or "")
    if not m:
        return {"type": "text", "text": copy.ask_return_short_code()}
    code = int(m.group(1))
    try:
        preview = prepare_return_preview(
            engine,
            short_code=code,
            line_user_id=line_user_id,
            access=access,
        )
    except ExpenseCashError as exc:
        return _preview_err(exc, code)

    request = preview["request"]
    remaining = int(preview["remaining"])
    session["step"] = "await_amount"
    session["request_id"] = str(request["id"])
    session["short_code"] = int(request["short_code"])
    session["remaining"] = remaining
    session["reason"] = str(request.get("reason") or "")
    session["original_amount"] = int(float(request.get("amount") or 0))
    sessions.touch(session)
    return {
        "type": "text",
        "text": copy.ask_return_amount(
            short_code=int(request["short_code"]),
            reason=str(request.get("reason") or ""),
            amount=int(float(request.get("amount") or 0)),
            remaining=remaining,
        ),
    }


def _handle_amount(
    engine,
    line_user_id: str,
    raw: str,
    session: dict[str, Any],
    *,
    access: dict | None,
) -> dict:
    remaining = int(session.get("remaining") or 0)
    amount = parse_return_amount(raw)
    if amount is None:
        return {
            "type": "text",
            "text": copy.return_amount_invalid(remaining=remaining),
        }
    if amount > remaining:
        return {
            "type": "text",
            "text": copy.return_over_amount(remaining=remaining),
        }

    request_id = str(session.get("request_id") or "")
    try:
        ret, request, _left = create_pending_return(
            engine,
            source_request_id=request_id,
            amount=amount,
            line_user_id=line_user_id,
            display_name=_display_name(access, line_user_id),
            access=access,
        )
    except ExpenseCashError as exc:
        sessions.clear_session(line_user_id)
        return _preview_err(exc, int(session.get("short_code") or 0))

    sessions.clear_session(line_user_id)
    return notify.return_summary_flex(
        return_id=str(ret["id"]),
        source_short_code=int(request["short_code"]),
        amount=amount,
        reason=str(request.get("reason") or ""),
    )


def handle_expense_cash_return_postback(
    engine,
    data: str,
    *,
    line_user_id: str,
    access: dict | None = None,
) -> dict:
    parts = (data or "").split(":")
    # expense_cash_return:send:{uuid}
    if len(parts) < 3 or parts[1] != "send":
        return {"type": "text", "text": "โพสต์แบ็กไม่ถูกต้องครับ"}
    return_id = parts[2]
    try:
        result = send_return_to_tiger(
            engine,
            return_id=return_id,
            line_user_id=line_user_id,
            display_name=_display_name(access, line_user_id),
            access=access,
        )
    except ExpenseCashError as exc:
        return _send_err(exc)

    request = result["request"]
    ret = result["return"]
    source_short = int(request["short_code"])
    amount = int(float(ret.get("amount") or 0))
    if result.get("already_sent"):
        return {
            "type": "text",
            "text": copy.return_already_sent(source_short_code=source_short),
        }
    return {
        "type": "text",
        "text": copy.return_sent_to_tiger(
            source_short_code=source_short,
            amount=amount,
        ),
    }


def _preview_err(exc: ExpenseCashError, code: int) -> dict:
    if exc.code == "not_found":
        return {"type": "text", "text": copy.not_found(code=str(code))}
    if exc.code == "no_permission":
        return {"type": "text", "text": copy.no_permission()}
    if exc.code == "fully_returned":
        return {
            "type": "text",
            "text": copy.return_fully_done(short_code=code),
        }
    if exc.code == "bad_state":
        status = (exc.message or "").replace("status ", "", 1)
        return {
            "type": "text",
            "text": copy.return_not_paid(short_code=code, status=status),
        }
    if exc.code == "over_return":
        # message like "max 50"
        try:
            rem = int((exc.message or "").replace("max ", "").strip())
        except ValueError:
            rem = 0
        return {"type": "text", "text": copy.return_over_amount(remaining=rem)}
    return {"type": "text", "text": exc.message}


def _send_err(exc: ExpenseCashError) -> dict:
    if exc.code == "not_found":
        return {"type": "text", "text": copy.not_found(code="?")}
    if exc.code == "no_permission":
        return {"type": "text", "text": copy.no_permission()}
    if exc.code in {"already_returned", "already_completed"}:
        return {"type": "text", "text": "รายการนี้คืนเงินสำเร็จแล้วครับ"}
    if exc.code == "tiger_busy":
        return {"type": "text", "text": copy.return_tiger_busy()}
    if exc.code in {
        "tiger_create_failed",
        "tiger_api",
        "active_attempt",
        "tiger_error",
    }:
        return {
            "type": "text",
            "text": copy.return_tiger_failed(err=exc.message),
        }
    if exc.code == "over_return":
        return {
            "type": "text",
            "text": "ยอดคืนเกินยอดที่เหลือแล้วครับ — ยังไม่ส่งไปตู้",
        }
    return {"type": "text", "text": exc.message}
