from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pandas as pd
import pytest

from src.companion.bill_mapping import frames_to_bills, row_to_bill
from src.companion.bills import PosBill
from src.companion.mssql_bills import _base_where_sql, _select_columns_sql
from src.tiger_pay import payment_service
from src.tiger_pay.cloud_qr_service import CloudQrServiceError, send_cloud_qr_for_bill
from src.tiger_pay.payment_service import (
    PaymentServiceError,
    reconcile_canceled_pos_bills,
    send_payment_for_bill,
)


def _row(canceled: str | None = "Y") -> pd.Series:
    data = {
        "ID": "1",
        "BILLNO": "6K69-0014403",
        "AFTERTAX": "1750.00",
        "BILLDATE": "2026-12-03",
        "BILLTIME": "10:00:00",
        "PAID": "N",
        "CASHED": "Y",
    }
    if canceled is not None:
        data["CANCELED"] = canceled
    return pd.Series(data)


def _bill(canceled: bool) -> PosBill:
    return PosBill(
        id="1",
        bill_number="6K69-0014403",
        amount=Decimal("1750.00"),
        created_at=datetime(2026, 12, 3, 3, 0, tzinfo=timezone.utc),
        canceled=canceled,
    )


def test_row_to_bill_reads_canceled_flag():
    assert row_to_bill(_row("Y")).canceled is True
    assert row_to_bill(_row("N")).canceled is False
    assert row_to_bill(_row(None)).canceled is False


def test_frames_to_bills_hides_canceled_by_default():
    frame = pd.DataFrame([_row("Y"), _row("N")])
    assert len(frames_to_bills(frame)) == 1
    assert len(frames_to_bills(frame, include_canceled=True)) == 2


def test_mssql_list_sql_excludes_canceled():
    assert "[CANCELED]" in _select_columns_sql()
    for payout in (False, True):
        where = _base_where_sql(today_only=False, payout=payout)
        assert "[CANCELED]" in where and "<> 'Y'" in where


def test_send_cash_and_qr_blocked_for_canceled_bill():
    engine = MagicMock()
    open_api = MagicMock()
    open_api.get_current.return_value = None
    with patch("src.tiger_pay.payment_service.get_open_bill", return_value=_bill(True)):
        for payment_type in ("cash", "qr"):
            with pytest.raises(PaymentServiceError) as exc:
                send_payment_for_bill(
                    engine, "1", payment_type=payment_type, open_api=open_api
                )
            assert exc.value.code == "bill_canceled"
    open_api.create_payment.assert_not_called()


def test_cloud_qr_blocked_for_canceled_bill():
    bo = MagicMock()
    with patch("src.tiger_pay.cloud_qr_service.get_open_bill", return_value=_bill(True)):
        with pytest.raises(CloudQrServiceError) as exc:
            send_cloud_qr_for_bill(MagicMock(), "1", client=bo)
    assert exc.value.code == "bill_canceled"
    bo.create_qr.assert_not_called()


def _attempt(attempt_id: str, status: str, bill_id: str = "1") -> dict:
    return {
        "id": attempt_id,
        "pos_bill_id": bill_id,
        "pos_bill_number": "6K69-0014403",
        "amount": 1750.0,
        "status": status,
        "created_at": "2026-12-03T10:00:00+07:00",
        "tiger_payment_id": 5,
    }


def _patch_repos(*, paid=(), active=(), cloud_paid=(), cloud_active=()):
    return (
        patch.object(payment_service.repos, "list_successful_attempts_for_biz_day", return_value=list(paid)),
        patch.object(payment_service.repos, "list_active_payment_attempts", return_value=list(active)),
        patch.object(payment_service.cloud_qr_repos, "list_successful_cloud_qr_for_biz_day", return_value=list(cloud_paid)),
        patch.object(payment_service.cloud_qr_repos, "list_active_cloud_qr_payments", return_value=list(cloud_active)),
    )


def test_reconcile_cancels_unpaid_cash_and_cloud_qr():
    patches = _patch_repos(
        active=[_attempt("a1", "pending")],
        cloud_active=[{**_attempt("c1", "I"), "ref1": "r"}],
    )
    with (
        patches[0], patches[1], patches[2], patches[3],
        patch.object(payment_service, "list_canceled_bill_ids", return_value={"1"}),
        patch.object(payment_service, "cancel_payment_attempt") as cancel_cash,
        patch.object(payment_service, "cancel_cloud_qr_payment") as cancel_cloud,
    ):
        rows = reconcile_canceled_pos_bills(MagicMock())
    assert rows == []
    cancel_cash.assert_called_once()
    cancel_cloud.assert_called_once()


def test_reconcile_keeps_paid_history_and_flags_for_review():
    payment_service._warned_canceled_bills.clear()
    patches = _patch_repos(paid=[_attempt("a1", "success")])
    with (
        patches[0], patches[1], patches[2], patches[3],
        patch.object(payment_service, "list_canceled_bill_ids", return_value={"1"}),
        patch.object(payment_service, "cancel_payment_attempt") as cancel_cash,
        patch.object(payment_service.repos, "insert_payment_event") as event,
    ):
        rows = reconcile_canceled_pos_bills(MagicMock())
    cancel_cash.assert_not_called()
    event.assert_called_once()
    assert len(rows) == 1
    assert rows[0]["canceled"] is True
    assert rows[0]["tiger_payment_status"] == "success"
    assert "ตรวจสอบ" in rows[0]["cancel_warning"]


def test_reconcile_flags_when_cancel_fails():
    patches = _patch_repos(active=[_attempt("a1", "pending")])
    with (
        patches[0], patches[1], patches[2], patches[3],
        patch.object(payment_service, "list_canceled_bill_ids", return_value={"1"}),
        patch.object(
            payment_service,
            "cancel_payment_attempt",
            side_effect=PaymentServiceError("boom"),
        ),
    ):
        rows = reconcile_canceled_pos_bills(MagicMock())
    assert len(rows) == 1
    assert rows[0]["payment_attempt_active"] is True
    assert rows[0]["canceled"] is True


def test_reconcile_ignores_non_canceled_bills():
    patches = _patch_repos(active=[_attempt("a1", "pending")])
    with (
        patches[0], patches[1], patches[2], patches[3],
        patch.object(payment_service, "list_canceled_bill_ids", return_value=set()),
        patch.object(payment_service, "cancel_payment_attempt") as cancel_cash,
    ):
        assert reconcile_canceled_pos_bills(MagicMock()) == []
    cancel_cash.assert_not_called()
