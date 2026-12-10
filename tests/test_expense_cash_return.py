"""คืนเงินเบิก — intent, permissions, Tiger hooks, Force Success block."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.expense_cash.approvers import PEUNG_LINE_USER_ID, PHU_LINE_USER_ID
from src.expense_cash.copy import ask_return_amount, ask_return_short_code, return_success
from src.expense_cash.notify import return_summary_flex
from src.expense_cash.return_service import can_return_request, parse_return_amount
from src.expense_cash.return_tiger import (
    expense_cash_return_pos_bill_id,
    is_expense_cash_return_pos_bill_id,
)
from src.expense_cash.sessions import (
    get_session,
    reset_sessions_for_tests,
    start_return_session,
)
from src.handlers.expense_cash_return import (
    handle_expense_cash_return_intent,
    handle_expense_cash_return_postback,
    handle_expense_cash_return_session_text,
    is_expense_cash_return_intent,
    is_expense_cash_return_postback,
)
from src.tiger_pay.payment_service import PaymentServiceError, force_complete_payment_attempt


@pytest.fixture(autouse=True)
def _clear_sessions():
    reset_sessions_for_tests()
    yield
    reset_sessions_for_tests()


def test_intent_aliases():
    assert is_expense_cash_return_intent("คืนเงินเบิก")
    assert is_expense_cash_return_intent("คืน เบิก")
    assert is_expense_cash_return_intent("คืนเบิก")
    assert not is_expense_cash_return_intent("เบิกเงิน")
    assert not is_expense_cash_return_intent("คืนเงิน")


def test_postback_prefix_distinct_from_expense_cash():
    assert is_expense_cash_return_postback(
        "expense_cash_return:send:aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    )
    assert not is_expense_cash_return_postback("expense_cash:approve:x")
    from src.handlers.expense_cash import is_expense_cash_postback

    assert not is_expense_cash_postback("expense_cash_return:send:x")


def test_parse_return_amount_digits_only():
    assert parse_return_amount("100") == 100
    assert parse_return_amount("1,200") == 1200
    assert parse_return_amount("0") is None
    assert parse_return_amount("100.5") is None
    assert parse_return_amount("100 บาท") is None


def test_pos_bill_prefix():
    rid = "11111111-2222-3333-4444-555555555555"
    bill = expense_cash_return_pos_bill_id(rid)
    assert bill == f"expense-cash-return:{rid}"
    assert is_expense_cash_return_pos_bill_id(bill)
    assert not is_expense_cash_return_pos_bill_id(f"expense-cash:{rid}")
    assert not is_expense_cash_return_pos_bill_id(f"ar:{rid}")


def test_can_return_requester_or_approver():
    request = {"requester_line_user_id": PEUNG_LINE_USER_ID}
    assert can_return_request(
        request,
        line_user_id=PEUNG_LINE_USER_ID,
        access={"line_user_id": PEUNG_LINE_USER_ID, "is_allowed": True},
    )
    assert not can_return_request(
        request,
        line_user_id="U_other",
        access={"line_user_id": "U_other", "is_allowed": True, "access_group": "staff"},
    )
    assert can_return_request(
        request,
        line_user_id=PHU_LINE_USER_ID,
        access={"line_user_id": PHU_LINE_USER_ID, "is_allowed": True},
    )


def test_intent_starts_session():
    reply = handle_expense_cash_return_intent(line_user_id="U1")
    assert reply["type"] == "text"
    assert "เลขที่คำขอ" in reply["text"]
    assert ask_return_short_code() in reply["text"] or "เช่น 72" in reply["text"]
    session = get_session("U1")
    assert session and session["kind"] == "return"
    assert session["step"] == "await_short_code"


def test_router_preserves_return_session_for_short_code():
    """Regression: expense_cash session handler must not clear return sessions.

    Before the fix, typing the request number after คืนเงินเบิก fell through
    to free-text routing instead of the return flow.
    """
    from src.handlers.router import route_user_text

    access = {"line_user_id": "U1", "is_allowed": True, "access_group": "staff"}
    start_return_session("U1")
    request = {
        "id": "req-1",
        "short_code": 72,
        "status": "paid",
        "amount": 500,
        "reason": "ค่าน้ำมัน",
        "requester_line_user_id": "U1",
    }
    with patch(
        "src.handlers.expense_cash_return.prepare_return_preview",
        return_value={"request": request, "remaining": 500},
    ):
        reply = route_user_text(
            MagicMock(),
            "72",
            access,
            line_user_id="U1",
        )
    assert reply["type"] == "text"
    assert "ค่าน้ำมัน" in reply["text"]
    assert "ไม่พบสินค้า" not in reply["text"]
    assert get_session("U1")["step"] == "await_amount"


def test_missing_return_table_maps_to_expense_error_not_route_crash():
    """Undeployed expense_cash_return must not become ระบบมีปัญหาชั่วคราว."""
    from src.expense_cash.return_service import prepare_return_preview
    from src.expense_cash.service import ExpenseCashError

    engine = MagicMock()
    request = {
        "id": "req-1",
        "short_code": 72,
        "status": "paid",
        "amount": 500,
        "requester_line_user_id": "U1",
    }
    with (
        patch(
            "src.expense_cash.return_service.repos.get_by_short_code",
            return_value=request,
        ),
        patch(
            "src.expense_cash.return_service.return_repos.remaining_returnable",
            side_effect=Exception(
                'relation "public.expense_cash_return" does not exist'
            ),
        ),
    ):
        with pytest.raises(ExpenseCashError) as exc:
            prepare_return_preview(
                engine,
                short_code=72,
                line_user_id="U1",
                access={"line_user_id": "U1", "is_allowed": True},
            )
    assert exc.value.code == "db_unavailable"
    assert "ตารางคืนเงิน" in exc.value.message

    start_return_session("U1")
    with patch(
        "src.handlers.expense_cash_return.prepare_return_preview",
        side_effect=ExpenseCashError(exc.value.message, code="db_unavailable"),
    ):
        reply = handle_expense_cash_return_session_text(
            engine,
            "U1",
            "72",
            access={"line_user_id": "U1", "is_allowed": True},
        )
    assert reply and reply["type"] == "text"
    assert "ตารางคืนเงิน" in reply["text"]
    assert "ระบบมีปัญหาชั่วคราว" not in reply["text"]


def test_session_short_code_and_amount_flow():
    engine = MagicMock()
    start_return_session("U1")
    request = {
        "id": "req-1",
        "short_code": 72,
        "status": "paid",
        "amount": 500,
        "reason": "ค่าน้ำมัน",
        "requester_line_user_id": "U1",
    }
    with (
        patch(
            "src.handlers.expense_cash_return.prepare_return_preview",
            return_value={"request": request, "remaining": 500},
        ),
    ):
        reply = handle_expense_cash_return_session_text(
            engine,
            "U1",
            "72",
            access={"line_user_id": "U1", "is_allowed": True},
        )
    assert reply and "ค่าน้ำมัน" in reply["text"]
    assert "500" in reply["text"]
    assert get_session("U1")["step"] == "await_amount"

    pending = {
        "id": "ret-1",
        "short_code": 9,
        "amount": 100,
        "source_request_id": "req-1",
        "status": "pending",
    }
    with patch(
        "src.handlers.expense_cash_return.create_pending_return",
        return_value=(pending, request, 400),
    ):
        flex = handle_expense_cash_return_session_text(
            engine,
            "U1",
            "100",
            access={"line_user_id": "U1", "is_allowed": True},
        )
    assert flex and flex["type"] == "flex"
    assert "ส่งไปที่ตู้ Tiger" in str(flex)
    assert "expense_cash_return:send:ret-1" in str(flex)
    assert get_session("U1") is None


def test_return_summary_flex_button():
    card = return_summary_flex(
        return_id="ret-uuid",
        source_short_code=72,
        amount=100,
        reason="ค่าน้ำมัน",
    )
    assert card["type"] == "flex"
    footer = card["contents"]["footer"]["contents"][0]
    assert footer["action"]["label"] == "ส่งไปที่ตู้ Tiger"
    assert footer["action"]["data"] == "expense_cash_return:send:ret-uuid"


def test_ask_return_amount_copy():
    fresh = ask_return_amount(
        short_code=76,
        reason="ซื้อถุงร้อนสำหรับใส่ใบปะหน้าออนไลน์",
        amount=200,
        remaining=200,
    )
    assert fresh == (
        "คำขอเบิก #76\n"
        "ซื้อถุงร้อนสำหรับใส่ใบปะหน้าออนไลน์\n"
        "ยอดเบิก 200 บาท\n"
        "\n"
        "ต้องการคืนเท่าไหร่?\n"
        "พิมพ์เฉพาะตัวเลขมาได้เลย เช่น 100\n"
        "(ไม่ต้องใส่คำว่า “บาท” หรือจุดทศนิยม)"
    )
    assert "เหตุผลการเบิก" not in fresh
    assert "ยอดเบิกเดิม" not in fresh
    assert "ยอดที่คืนได้" not in fresh

    partial = ask_return_amount(
        short_code=76,
        reason="ซื้อถุงร้อนสำหรับใส่ใบปะหน้าออนไลน์",
        amount=200,
        remaining=150,
    )
    assert "ยอดเบิก 200 บาท" in partial
    assert "ยอดที่คืนได้ 150 บาท" in partial


def test_success_copy():
    text = return_success(source_short_code=72, amount=100)
    assert "✅ คืนเงินสำเร็จ" in text
    assert "คำขอเบิก #72" in text
    assert "ยอดเงินที่คืน 100 บาท" in text


def test_postback_send_idempotent_already_sent():
    engine = MagicMock()
    with patch(
        "src.handlers.expense_cash_return.send_return_to_tiger",
        return_value={
            "return": {"amount": 100},
            "request": {"short_code": 72},
            "attempt": {"id": "att1"},
            "already_sent": True,
        },
    ):
        reply = handle_expense_cash_return_postback(
            engine,
            "expense_cash_return:send:ret-1",
            line_user_id="U1",
            access={"line_user_id": "U1", "is_allowed": True},
        )
    assert "ส่งไปตู้" in reply["text"] or "Tiger" in reply["text"]


def test_postback_tiger_busy():
    from src.expense_cash.service import ExpenseCashError

    engine = MagicMock()
    with patch(
        "src.handlers.expense_cash_return.send_return_to_tiger",
        side_effect=ExpenseCashError("busy", code="tiger_busy"),
    ):
        reply = handle_expense_cash_return_postback(
            engine,
            "expense_cash_return:send:ret-1",
            line_user_id="U1",
            access={"line_user_id": "U1"},
        )
    assert "ไม่ว่าง" in reply["text"]


def test_send_queues_when_open_api_missing_on_railway():
    """Railway LINE has no TIGER_PAY_CLIENT_ID — queue for HQ poller, do not fail."""
    from src.expense_cash.return_service import send_return_to_tiger

    engine = MagicMock()
    pending = {
        "id": "ret-1",
        "short_code": 1,
        "amount": 18,
        "status": "pending",
        "source_request_id": "req-1",
        "returner_line_user_id": "U1",
    }
    request = {
        "id": "req-1",
        "short_code": 72,
        "status": "paid",
        "amount": 100,
        "requester_line_user_id": "U1",
    }
    queued = {**pending, "status": "awaiting_tiger", "payment_attempt_id": None}
    with (
        patch(
            "src.expense_cash.return_service.return_repos.get_by_id",
            return_value=pending,
        ),
        patch(
            "src.expense_cash.return_service.repos.get_by_id",
            return_value=request,
        ),
        patch(
            "src.expense_cash.return_service.return_repos.claim_return_for_send",
            return_value=pending,
        ),
        patch(
            "src.expense_cash.return_service.open_api_configured",
            return_value=False,
        ),
        patch(
            "src.expense_cash.return_service.return_repos.mark_send_queued",
            return_value=queued,
        ) as mark_q,
        patch(
            "src.expense_cash.return_service.start_expense_cash_return_cash_attempt"
        ) as start,
    ):
        result = send_return_to_tiger(
            engine,
            return_id="ret-1",
            line_user_id="U1",
            display_name="U1",
            access={"line_user_id": "U1", "is_allowed": True},
        )
    assert result["queued"] is True
    assert result["already_sent"] is False
    mark_q.assert_called_once()
    start.assert_not_called()


def test_process_queued_tiger_sends_on_hq():
    from src.expense_cash.return_service import process_queued_tiger_sends

    engine = MagicMock()
    queued_row = {
        "id": "ret-1",
        "short_code": 1,
        "amount": 18,
        "status": "awaiting_tiger",
        "payment_attempt_id": None,
        "source_request_id": "req-1",
        "returner_line_user_id": "U1",
        "returner_name": "Staff",
    }
    request = {"id": "req-1", "short_code": 72}
    with (
        patch(
            "src.expense_cash.return_service.open_api_configured",
            return_value=True,
        ),
        patch(
            "src.expense_cash.return_service.return_repos.list_queued_for_tiger_send",
            return_value=[queued_row],
        ),
        patch(
            "src.expense_cash.return_service.repos.get_by_id",
            return_value=request,
        ),
        patch(
            "src.expense_cash.return_service.start_expense_cash_return_cash_attempt",
            return_value={"id": "att-1"},
        ) as start,
        patch(
            "src.expense_cash.return_service.return_repos.attach_payment_attempt"
        ) as attach,
    ):
        n = process_queued_tiger_sends(engine)
    assert n == 1
    start.assert_called_once()
    attach.assert_called_once_with(
        engine, "ret-1", payment_attempt_id="att-1"
    )


def test_process_queued_skips_without_open_api():
    from src.expense_cash.return_service import process_queued_tiger_sends

    engine = MagicMock()
    with patch(
        "src.expense_cash.return_service.open_api_configured",
        return_value=False,
    ):
        assert process_queued_tiger_sends(engine) == 0


def test_force_complete_blocked_for_expense_return():
    engine = MagicMock()
    attempt = {
        "id": "att1",
        "status": "pendingapproval",
        "pos_bill_id": expense_cash_return_pos_bill_id("ret-1"),
        "amount": 100,
    }
    with patch(
        "src.tiger_pay.payment_service.repos.get_payment_attempt",
        return_value=attempt,
    ):
        with pytest.raises(PaymentServiceError) as exc:
            force_complete_payment_attempt(engine, "att1", actor_id="admin")
    assert exc.value.code == "force_forbidden_expense_return"


def test_finalize_hook_skips_manual_source():
    from src.tiger_pay.payment_service import _maybe_finalize_expense_cash_return

    attempt = {
        "id": "att1",
        "pos_bill_id": expense_cash_return_pos_bill_id("ret-1"),
    }
    with patch(
        "src.expense_cash.return_service.finalize_return_from_tiger_success"
    ) as fin:
        _maybe_finalize_expense_cash_return(attempt, source="manual")
        fin.assert_not_called()
        _maybe_finalize_expense_cash_return(attempt, source="webhook")
        fin.assert_called_once_with(attempt)


def test_apply_status_update_releases_on_cancel():
    from src.tiger_pay import payment_service as ps

    engine = MagicMock()
    attempt = {
        "id": "att1",
        "pos_bill_id": expense_cash_return_pos_bill_id("ret-1"),
        "status": "cancelled",
    }
    with (
        patch.object(ps.repos, "insert_payment_event"),
        patch.object(ps.repos, "update_payment_attempt", return_value=attempt),
        patch.object(ps, "_maybe_release_expense_cash_return") as release,
        patch.object(ps, "_maybe_finalize_ar_receive_note"),
        patch.object(ps, "_maybe_finalize_expense_cash_return"),
    ):
        ps.apply_status_update(
            engine,
            attempt_id="att1",
            raw_status="cancelled",
            source="webhook",
        )
        release.assert_called_once()
        assert release.call_args.kwargs["status"] == "cancelled"
