from unittest.mock import MagicMock

import pytest

from src.tiger_pay.bill_lock import (
    BillProcessBusy,
    acquire_bill_process_lock,
    release_bill_process_lock,
)
from src.tiger_pay.external_transfer_service import ExternalTransferError, record_external_transfer
from src.tiger_pay.payment_service import PaymentServiceError, send_payment_for_bill
from tests.test_tiger_pay_companion import MOCK_OPEN_BILL
from tests.test_tiger_pay_external_transfer import JPEG, _ok_verification, _patches


class _Result:
    def __init__(self, row):
        self._row = row

    def first(self):
        return self._row


class _Conn:
    def __init__(self, inserted, holder=None):
        self.inserted = inserted
        self.holder = holder
        self.statements: list[str] = []

    def execute(self, statement, params=None):
        sql = str(statement)
        self.statements.append(sql)
        if "insert into tiger_pay.bill_process_lock" in sql:
            return _Result(self.inserted)
        if "select action" in sql:
            return _Result(self.holder)
        return _Result(None)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_acquire_returns_token_when_insert_wins():
    conn = _Conn(inserted=MagicMock())
    engine = MagicMock()
    engine.begin.return_value = conn
    token = acquire_bill_process_lock(engine, "bill-1001", action="cash")
    assert token
    assert any("insert into tiger_pay.bill_process_lock" in sql for sql in conn.statements)


def test_acquire_raises_when_bill_already_locked():
    holder = MagicMock()
    holder._mapping = {"action": "external_transfer", "locked_by_name": "M"}
    conn = _Conn(inserted=None, holder=holder)
    engine = MagicMock()
    engine.begin.return_value = conn
    with pytest.raises(BillProcessBusy) as exc:
        acquire_bill_process_lock(engine, "bill-1001", action="cash")
    assert exc.value.holder["locked_by_name"] == "M"


def test_acquire_fails_open_when_lock_table_missing():
    engine = MagicMock()
    engine.begin.side_effect = RuntimeError("relation does not exist")
    assert acquire_bill_process_lock(engine, "bill-1001", action="cash") is None


def test_release_skips_when_no_token():
    engine = MagicMock()
    release_bill_process_lock(engine, "bill-1001", None)
    engine.begin.assert_not_called()


def test_send_payment_rejects_when_bill_is_being_processed(monkeypatch):
    monkeypatch.setattr(
        "src.tiger_pay.payment_service.bill_lock.acquire_bill_process_lock",
        lambda *args, **kwargs: (_ for _ in ()).throw(BillProcessBusy()),
    )
    with pytest.raises(PaymentServiceError) as exc:
        send_payment_for_bill(MagicMock(), "bill-1001", open_api=MagicMock())
    assert exc.value.code == "bill_processing"


def test_record_transfer_rejects_when_bill_is_being_processed(monkeypatch):
    monkeypatch.setattr(
        "src.tiger_pay.external_transfer_service.bill_lock.acquire_bill_process_lock",
        lambda *args, **kwargs: (_ for _ in ()).throw(BillProcessBusy()),
    )
    with pytest.raises(ExternalTransferError) as exc:
        record_external_transfer(
            MagicMock(), "bill-1001", image_bytes=JPEG, content_type="image/jpeg"
        )
    assert exc.value.code == "bill_processing"


def test_record_transfer_rechecks_after_slip_ai(monkeypatch):
    monkeypatch.setattr(
        "src.tiger_pay.external_transfer_service.bill_lock.acquire_bill_process_lock",
        lambda *args, **kwargs: "tok",
    )
    monkeypatch.setattr(
        "src.tiger_pay.external_transfer_service.bill_lock.release_bill_process_lock",
        lambda *args, **kwargs: None,
    )
    patches = _patches(_ok_verification())
    for item in patches:
        item.start()
    try:
        from src.tiger_pay.external_transfer_service import repos

        # First check sees a free bill; the check after AI sees the cash attempt.
        repos.get_active_attempt_for_bill.side_effect = [
            None,
            {"id": "cash", "status": "sending"},
        ]
        with pytest.raises(ExternalTransferError) as exc:
            record_external_transfer(
                MagicMock(),
                MOCK_OPEN_BILL.id,
                image_bytes=JPEG,
                content_type="image/jpeg",
            )
        assert exc.value.code == "active_attempt_exists"
        from src.tiger_pay.external_transfer_service import external_transfer_repos

        external_transfer_repos.create_external_transfer.assert_not_called()
    finally:
        for item in patches:
            item.stop()
